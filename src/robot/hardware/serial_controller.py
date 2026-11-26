# SPDX-License-Identifier: Apache-2.0
"""Reconnectable USB/serial transport for the controller-neutral phos-hw v1 protocol."""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import math
import threading
import time
from collections import deque
from collections.abc import Awaitable
from datetime import datetime, timezone
from enum import Enum
from typing import Callable

from robot.core.behaviors import Behavior
from robot.hardware.controller_protocol import (ControllerMessage, JsonLinesDecoder, ProtocolError,
                                                safe_frame_repr)
from robot.ui.touch import TouchEvent, TouchKind

logger = logging.getLogger(__name__)
imu_logger = logging.getLogger(f"{__name__}.imu")

OPEN_SETTLE_SECONDS = .5
DIAGNOSTIC_INTERVAL_SECONDS = 5.0


class ControllerConnection(str, Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"


class SerialTransportError(OSError):
    """Serial failure annotated with the I/O operation and configured device."""
    def __init__(self, operation: str, device: str, error: BaseException):
        super().__init__(str(error))
        self.operation, self.device = operation, device
        self.original_type = type(error).__name__


class SerialControllerTransport:
    """Small blocking-pyserial adapter; callers own its asyncio lifecycle."""
    def __init__(self, device: str, baud_rate: int, *, dtr: bool = False, rts: bool = False,
                 serial_factory=None) -> None:
        self.device, self.baud_rate = device, baud_rate
        self._dtr, self._rts = dtr, rts
        self._serial_factory = serial_factory
        self._serial = None
        self._write_lock = asyncio.Lock()

    def open(self) -> None:
        if self._serial_factory is None:
            try:
                import serial
            except ImportError as error:
                raise RuntimeError("pyserial is not installed") from error
            # Construct closed so DTR/RTS are established before pySerial
            # opens the ESP32 USB-UART device and its auto-reset circuit sees
            # line transitions.
            try:
                serial_port = serial.Serial(port=None, baudrate=self.baud_rate,
                                            timeout=.25, write_timeout=1)
                serial_port.dtr, serial_port.rts = self._dtr, self._rts
                serial_port.port = self.device
                serial_port.open()
                self._serial = serial_port
            except OSError as error:
                self._serial = None
                raise SerialTransportError("open", self.device, error) from error
        try:
            if self._serial is None:
                # Test/custom factories retain their historic construction
                # contract. Production pySerial uses the closed-port path
                # above, so control lines are set before opening.
                self._serial = self._serial_factory(self.device, self.baud_rate, timeout=.25, write_timeout=1)
                self._serial.dtr, self._serial.rts = self._dtr, self._rts
            # A new PHOS process can inherit incomplete bytes already queued by
            # the USB adapter.  Discard input only once at the session boundary,
            # not while a session is running; valid frames are never discarded.
            # A newly opened transport has no PHOS output to discard.
            reset_input = getattr(self._serial, "reset_input_buffer", None)
            queued = getattr(self._serial, "in_waiting", None)
            if callable(reset_input):
                reset_input()
            logger.debug("PHOS CONTROLLER DIAG: transport_open device=%s baud=%s read_timeout_s=0.25 "
                         "write_timeout_s=1 dtr=%s rts=%s queued_input_bytes=%s reset_input=%s",
                         self.device, self.baud_rate, getattr(self._serial, "dtr", None),
                         getattr(self._serial, "rts", None), queued, callable(reset_input))
        except OSError as error:
            self._serial = None
            raise SerialTransportError("open", self.device, error) from error

    def read(self, size=1024) -> bytes:
        if self._serial is None:
            raise OSError("serial transport is closed")
        try:
            # pyserial's read(size) waits for *size* bytes or its timeout.
            # JSONL telemetry frames are much smaller than this adapter's
            # bounded read size, so waiting for 1024 bytes adds up to 250 ms
            # of avoidable motion-status latency.  Block only until the first
            # byte, then immediately drain bytes already buffered by the OS.
            first = self._serial.read(1)
            if not first or size <= 1:
                return first
            waiting = getattr(self._serial, "in_waiting", 0)
            waiting = int(waiting) if isinstance(waiting, (int, float)) else 0
            return first + (self._serial.read(min(size - 1, waiting)) if waiting > 0 else b"")
        except OSError as error:
            raise SerialTransportError("read", self.device, error) from error

    async def write(self, data: bytes) -> int | None:
        if self._serial is None:
            raise OSError("serial transport is closed")
        async with self._write_lock:
            try:
                written = await asyncio.to_thread(self._serial.write, data)
                await asyncio.to_thread(self._serial.flush)
                return written
            except OSError as error:
                raise SerialTransportError("write", self.device, error) from error

    def close(self) -> None:
        serial, self._serial = self._serial, None
        if serial is not None:
            serial.close()


class ControllerService(Behavior):
    """Own a controller connection and translate supported pushed sensors semantically."""
    name = "hardware-controller"

    def __init__(self, core, *, enabled: bool, device: str, baud_rate: int,
                 reconnect_delay_seconds: float, heartbeat_interval_seconds: float,
                 heartbeat_timeout_seconds: float, touch_sink: Callable[[TouchEvent], None],
                 serial_dtr: bool = False, serial_rts: bool = False,
                 sensor_update_sink: Callable[[str, int | float], None] = lambda _name, _value: None,
                 sensor_status_sink: Callable[[dict], None] = lambda _payload: None,
                 session_activated_sink: Callable[[int], None] = lambda _generation: None,
                 session_retired_sink: Callable[[int], None] = lambda _generation: None,
                 imu_update_sink: Callable[[ControllerMessage], None] = lambda _message: None,
                 provider_disconnected_sink: Callable[[], None] = lambda: None,
                 led_capabilities_sink: Callable[[], None] = lambda: None,
                 transport_factory=SerialControllerTransport, clock=time.monotonic, read_operation=None) -> None:
        self._core, self._enabled = core, enabled
        self._device, self._baud_rate = device, baud_rate
        self._serial_dtr, self._serial_rts = serial_dtr, serial_rts
        self._reconnect_delay, self._heartbeat_interval, self._heartbeat_timeout = reconnect_delay_seconds, heartbeat_interval_seconds, heartbeat_timeout_seconds
        self._touch_sink = touch_sink
        self._sensor_update_sink = sensor_update_sink if len(inspect.signature(sensor_update_sink).parameters) >= 3 else lambda name, value, _generation: sensor_update_sink(name, value)
        self._sensor_status_sink = sensor_status_sink if len(inspect.signature(sensor_status_sink).parameters) >= 2 else lambda payload, _generation: sensor_status_sink(payload)
        # Adapt legacy one-argument IMU sinks once at registration.  Never
        # catch TypeError around execution: an integration error in a callback
        # must remain observable and must not result in a duplicate delivery.
        self._imu_update_sink = (imu_update_sink if len(inspect.signature(imu_update_sink).parameters) >= 2
                                 else lambda message, _generation: imu_update_sink(message))
        self._session_activated_sink, self._session_retired_sink = session_activated_sink, session_retired_sink
        self._provider_disconnected_sink, self._led_capabilities_sink, self._factory = provider_disconnected_sink, led_capabilities_sink, transport_factory
        self._state = ControllerConnection.DISCONNECTED
        self._task = None
        self._transport = None
        self._last_peer_activity = 0.0
        self._last_activity = None
        self._last_heartbeat = None
        self._protocol = None
        self._capabilities = None
        self._active_capabilities = None
        self._session_generation = 0
        self._last_led_availability = None
        # Read-only, bounded evidence for the most recent semantic LED
        # dispatch.  phos-hw v1 does not acknowledge animation application,
        # so a successful write is deliberately not represented as an ACK.
        self._last_led_dispatch = None
        self._capabilities_request_attempt = 0
        self._open_settle_seconds = OPEN_SETTLE_SECONDS
        self._sleep = asyncio.sleep
        self._clock = clock
        self._read_operation = read_operation or (lambda transport, started: asyncio.to_thread(self._read_once, started, transport))
        self._messages = deque(maxlen=100)
        self._reconfigure_lock = None
        self._diagnostic_started_at = 0.0
        self._diagnostic_last_at = 0.0
        self._diagnostic_read_bytes = 0
        self._diagnostic_read_count = 0
        self._diagnostic_decoded_count = 0
        self._diagnostic_rejected_count = 0
        self._diagnostic_types = {}
        self._telemetry_sink: Callable[[str, dict, int], Awaitable[None]] | None = None
        self._connection_failed = False

    @property
    def state(self) -> ControllerConnection: return self._state

    @property
    def enabled(self) -> bool: return self._enabled

    @property
    def connection_failed(self) -> bool: return self._connection_failed

    def set_telemetry_sink(self, sink: Callable[[str, dict, int], Awaitable[None]]) -> None:
        """Install the awaited physical-provider ingress; legacy sinks remain compatible."""
        self._telemetry_sink = sink

    @staticmethod
    def serial_ports() -> list[dict]:
        """Return optional pyserial metadata without opening any device."""
        try:
            from serial.tools import list_ports
            ports = list_ports.comports()
        except (ImportError, OSError):
            return []
        return [{"device": port.device, "description": port.description or None,
                 "manufacturer": getattr(port, "manufacturer", None), "product": getattr(port, "product", None),
                 "vid": getattr(port, "vid", None), "pid": getattr(port, "pid", None),
                 "serial_number": getattr(port, "serial_number", None)} for port in ports]

    def status(self) -> dict:
        return {"state": self._state.value, "configured_device": self._device,
                "active_device": self._transport.device if self._transport is not None else None,
                "protocol": self._protocol, "last_activity": self._last_activity,
                "last_heartbeat": self._last_heartbeat, "capabilities": self._capabilities,
                "active_capabilities": self._active_capabilities,
                "led_output": self.led_output_status(),
                "last_led_dispatch": self._last_led_dispatch,
                "session_generation": self._session_generation}

    def recent_messages(self) -> list[dict]: return list(self._messages)
    def clear_recent_messages(self) -> None: self._messages.clear()

    def led_output_status(self) -> dict:
        capabilities = self._active_capabilities or {}
        led = capabilities.get("led") if isinstance(capabilities, dict) else None
        advertised = bool(isinstance(capabilities, dict) and (
            capabilities.get("led_count") or (isinstance(led, dict) and led.get("count"))
            or (isinstance(capabilities.get("capabilities"), list) and "led" in capabilities["capabilities"])))
        connected = self._state is ControllerConnection.CONNECTED
        return {"available": connected and advertised, "connected": connected,
                "session_generation": self._session_generation, "led_advertised": advertised,
                "active_capabilities_present": isinstance(self._active_capabilities, dict),
                "active_capabilities": self._active_capabilities,
                "last_known_capabilities": self._capabilities}

    def led_output_available(self) -> bool:
        return self.led_output_status()["available"]

    def _log_led_availability(self, reason: str) -> None:
        details = self.led_output_status()
        fingerprint = (details["available"], details["connected"], details["session_generation"],
                       details["led_advertised"], details["active_capabilities_present"])
        if fingerprint == self._last_led_availability:
            return
        self._last_led_availability = fingerprint
        logger.info("PHOS CONTROLLER LED OUTPUT: available=%s connected=%s led_advertised=%s reason=%s",
                    details["available"], details["connected"], details["led_advertised"], reason)

    async def set_led_animation(self, payload: dict) -> bool:
        """Transport boundary for the semantic arbiter; never exposes a UI command."""
        color = payload.get("color") if isinstance(payload, dict) else None
        dispatch = {"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "color": color, "animation": payload.get("animation") if isinstance(payload, dict) else None,
                    "session_generation": self._session_generation, "acknowledged": None}
        if not self.led_output_available() or self._transport is None:
            self._last_led_dispatch = {**dispatch, "state": "unavailable"}
            self._log_led_availability("set_led_animation_unavailable")
            return False
        try:
            await self._send("set_led_animation", payload)
        except Exception as error:
            self._last_led_dispatch = {**dispatch, "state": "write_failed",
                                       "error": type(error).__name__}
            raise
        self._last_led_dispatch = {**dispatch, "state": "written"}
        logger.debug("PHOS CONTROLLER LED OUTPUT: dispatch=written color=%s animation=%s generation=%s",
                     color, dispatch["animation"], self._session_generation)
        return True

    def _record(self, direction: str, message_type: str, summary: str, raw: bytes | None = None) -> None:
        raw_text = safe_frame_repr(raw or b"", limit=8192) if raw is not None else None
        self._messages.append({"timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                               "direction": direction, "type": message_type, "summary": summary[:240],
                               "raw": raw_text})

    def _record_rejected_frame(self, error: ProtocolError) -> None:
        """Keep bounded, opt-in-safe evidence without retaining raw input."""
        frame = error.frame or b""
        prefix = frame[:24].hex()
        category = error.parse_category or "validation"
        summary = (f"category={category} length={len(frame)} prefix_hex={prefix or '-'} "
                   f"generation={self._session_generation}")
        self._record("RX", "rejected_frame", summary)
        self._diagnostic_rejected_count += 1
        # Debug logging is opt-in through the existing logging-level setting;
        # never emit complete untrusted frames at warning level.
        logger.debug("PHOS CONTROLLER: rejected frame diagnostics %s", summary)

    def _diagnostic(self, reason: str, *, force: bool = False) -> None:
        """Emit bounded transition evidence only while debug logging is enabled."""
        if not logger.isEnabledFor(logging.DEBUG):
            return
        now = self._clock()
        if not force and now - self._diagnostic_last_at < DIAGNOSTIC_INTERVAL_SECONDS:
            return
        activity_age = max(0.0, now - self._last_peer_activity)
        session_age = max(0.0, now - self._diagnostic_started_at)
        types = ",".join(f"{name}:{count}" for name, count in sorted(self._diagnostic_types.items())) or "-"
        logger.debug("PHOS CONTROLLER DIAG: reason=%s generation=%s session_age_s=%.3f "
                     "peer_activity_age_s=%.3f reads=%s bytes=%s decoded=%s rejected=%s types=%s "
                     "capabilities_active=%s",
                     reason, self._session_generation, session_age, activity_age,
                     self._diagnostic_read_count, self._diagnostic_read_bytes,
                     self._diagnostic_decoded_count, self._diagnostic_rejected_count,
                     types, self._active_capabilities is not None)
        self._diagnostic_last_at = now

    def _accept_peer_message(self, message: ControllerMessage) -> None:
        """Record liveness only after JSON Lines and protocol validation succeed."""
        self._last_peer_activity = self._clock()
        self._diagnostic_decoded_count += 1
        self._diagnostic_types[message.type] = self._diagnostic_types.get(message.type, 0) + 1

    async def start(self) -> None:
        if self._enabled and (self._task is None or self._task.done()):
            self._task = self._core.tasks.create(self._run(), name="hardware-controller")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        if self._transport is not None:
            await self._close_transport(self._transport)
            self._transport = None
        self._deactivate_session_capabilities()
        self._state = ControllerConnection.DISCONNECTED

    async def reconfigure(self, *, enabled: bool, device: str, baud_rate: int,
                          reconnect_delay_seconds: float, heartbeat_interval_seconds: float,
                          heartbeat_timeout_seconds: float, serial_dtr: bool = False,
                          serial_rts: bool = False) -> bool:
        """Apply controller settings without ever running two serial sessions.

        Device, baud rate, and enabled state define a transport session.  A
        change to one cancels and drains its task before the replacement task
        is created.  Timing-only changes are read by the existing loop and do
        not reopen a healthy serial device.
        """
        if self._reconfigure_lock is None:
            self._reconfigure_lock = asyncio.Lock()
        async with self._reconfigure_lock:
            reopen = ((self._enabled != enabled) or self._device != device or self._baud_rate != baud_rate
                      or self._serial_dtr != serial_dtr or self._serial_rts != serial_rts)
            self._enabled, self._device, self._baud_rate = enabled, device, baud_rate
            self._serial_dtr, self._serial_rts = serial_dtr, serial_rts
            self._reconnect_delay = reconnect_delay_seconds
            self._heartbeat_interval, self._heartbeat_timeout = heartbeat_interval_seconds, heartbeat_timeout_seconds
            if not reopen:
                return False
            await self.stop()
            self._reset_connection_state()
            self._provider_disconnected_sink()
            if self._enabled:
                await self.start()
            return True

    def _reset_connection_state(self) -> None:
        """Discard state that belongs to the previous physical controller."""
        self._last_peer_activity = 0.0
        self._last_activity = self._last_heartbeat = None
        self._protocol = self._capabilities = self._active_capabilities = None

    def _deactivate_session_capabilities(self) -> None:
        """Keep diagnostics, but never assume LED output after a disconnect."""
        self._active_capabilities = None

    async def _close_transport(self, transport) -> None:
        try:
            await asyncio.to_thread(transport.close)
        except OSError as error:
            logger.warning("PHOS CONTROLLER: close failed device=%s exception=%s message=%s",
                           getattr(transport, "device", self._device), type(error).__name__,
                           self._safe_error_message(error))

    async def _run(self) -> None:
        while True:
            self._state = ControllerConnection.CONNECTING
            transport = None
            try:
                transport = (self._factory(self._device, self._baud_rate, dtr=self._serial_dtr, rts=self._serial_rts)
                             if self._factory is SerialControllerTransport else self._factory(self._device, self._baud_rate))
                opening = asyncio.create_task(asyncio.to_thread(transport.open))
                try:
                    await asyncio.shield(opening)
                except asyncio.CancelledError:
                    # A worker cannot be killed: close only after open has
                    # finished, so a late open cannot leak a serial handle.
                    await asyncio.gather(opening, return_exceptions=True)
                    raise
                self._connection_failed = False
                self._transport, self._state = transport, ControllerConnection.CONNECTED
                decoder, next_heartbeat = self._new_session()
                logger.info("PHOS CONTROLLER: connected device=%s", self._device)
                reader_ready, initial_handshake_sent = asyncio.Event(), asyncio.Event()
                reader_task = asyncio.create_task(
                    self._read_connected(decoder, next_heartbeat, reader_ready=reader_ready,
                                         initial_handshake_sent=initial_handshake_sent),
                    name="hardware-controller-reader")
                settle_task = asyncio.create_task(self._await_reader_and_settle(reader_ready))
                try:
                    # A reader can fail before readiness. Do not wait forever
                    # for an event a completed task can no longer produce.
                    await asyncio.wait((reader_task, settle_task), return_when=asyncio.FIRST_COMPLETED)
                    if reader_task.done():
                        await reader_task
                    await settle_task
                    logger.debug("PHOS CONTROLLER: requesting capabilities generation=%s", self._session_generation)
                    await self._request_capabilities()
                    initial_handshake_sent.set()
                    await reader_task
                finally:
                    settle_task.cancel()
                    if not reader_task.done():
                        reader_task.cancel()
                    await asyncio.gather(settle_task, reader_task, return_exceptions=True)
            except asyncio.CancelledError:
                raise
            except Exception as error:
                self._connection_failed = True
                try:
                    self._provider_disconnected_sink()
                except Exception:
                    logger.warning("PHOS CONTROLLER: disconnect observer failed")
                logger.warning("PHOS CONTROLLER: disconnected device=%s operation=%s exception=%s message=%s",
                               getattr(error, "device", self._device), getattr(error, "operation", "lifecycle"),
                               getattr(error, "original_type", type(error).__name__), self._safe_error_message(error))
            finally:
                try:
                    self._session_retired_sink(self._session_generation)
                except Exception:
                    logger.warning("PHOS CONTROLLER: session retirement observer failed")
                if self._transport is transport:
                    self._transport = None
                self._deactivate_session_capabilities()
                self._state = ControllerConnection.DISCONNECTED
                self._log_led_availability("disconnected")
                if transport is not None:
                    await self._close_transport(transport)
            await self._sleep(self._reconnect_delay)

    def _new_session(self) -> tuple[JsonLinesDecoder, float]:
        """Reset only connection-local protocol state after a successful open."""
        self._session_generation += 1
        self._session_activated_sink(self._session_generation)
        self._protocol = None
        self._active_capabilities = None
        self._capabilities_request_attempt = 0
        self._log_led_availability("session_opened")
        self._last_peer_activity = self._clock()
        self._diagnostic_started_at = self._last_peer_activity
        self._diagnostic_last_at = self._last_peer_activity
        self._diagnostic_read_bytes = self._diagnostic_read_count = 0
        self._diagnostic_decoded_count = self._diagnostic_rejected_count = 0
        self._diagnostic_types = {}
        logger.debug("PHOS CONTROLLER: serial session opened generation=%s", self._session_generation)
        return JsonLinesDecoder(), self._last_peer_activity + self._heartbeat_interval

    def _read_once(self, started: threading.Event, transport=None) -> bytes:
        """Mark the session reader active immediately before its blocking read."""
        started.set()
        active_transport = transport if transport is not None else self._transport
        if active_transport is None:
            raise OSError("serial transport is closed")
        return active_transport.read()

    async def _await_reader_and_settle(self, reader_ready: asyncio.Event) -> None:
        """Apply the bounded open settle once, after a session reader is active."""
        await reader_ready.wait()
        logger.debug("PHOS CONTROLLER: settling generation=%s duration_ms=%s",
                     self._session_generation, int(self._open_settle_seconds * 1000))
        await self._sleep(self._open_settle_seconds)

    async def _read_connected(self, decoder: JsonLinesDecoder, next_heartbeat: float,
                              *, reader_ready: asyncio.Event | None = None,
                              initial_handshake_sent: asyncio.Event | None = None) -> None:
        # A live controller can keep sending heartbeat or telemetry belonging
        # to its previous host session.  That proves the wire is alive, but it
        # does not prove that it received this process's session-start request.
        # Keep requesting capabilities until a capabilities report confirms
        # discovery for this serial session.
        capabilities_seen = False
        retry_interval = min(2.0, max(.25, self._heartbeat_timeout / 5))
        next_handshake_retry = self._clock() + retry_interval if initial_handshake_sent is None else None
        while True:
            now = self._clock()
            if initial_handshake_sent is not None and initial_handshake_sent.is_set() and next_handshake_retry is None:
                next_handshake_retry = now + retry_interval
            if not capabilities_seen and next_handshake_retry is not None and now >= next_handshake_retry:
                logger.debug("PHOS CONTROLLER: retrying capabilities request generation=%s", self._session_generation)
                await self._request_capabilities()
                next_handshake_retry = now + retry_interval
            if now >= next_heartbeat:
                await self._send("ping", {})
                next_heartbeat = now + self._heartbeat_interval
            read_started = threading.Event()
            read_task = asyncio.create_task(self._read_operation(self._transport, read_started))
            try:
                if reader_ready is not None and not reader_ready.is_set():
                    # Poll only initial thread readiness; cancellation never
                    # leaves an uninterruptible Event.wait worker behind.
                    while not read_started.is_set() and not read_task.done():
                        await asyncio.sleep(.001)
                    if read_started.is_set():
                        reader_ready.set()
                        logger.debug("PHOS CONTROLLER: reader started generation=%s", self._session_generation)
                data = await read_task
            finally:
                if not read_task.done():
                    read_task.cancel()
                await asyncio.gather(read_task, return_exceptions=True)
            if not data:
                # Give queued complete protocol frames a chance to establish
                # liveness before declaring a peer dead.  This matters after
                # event-loop scheduling delays or a PHOS process restart: the
                # serial driver may already hold valid telemetry.
                if self._clock() - self._last_peer_activity > self._heartbeat_timeout:
                    self._diagnostic("heartbeat_timeout_empty_read", force=True)
                    raise OSError("controller heartbeat timed out")
                continue
            self._diagnostic_read_count += 1
            self._diagnostic_read_bytes += len(data)
            try:
                messages = decoder.feed(data)
            except ProtocolError as error:
                self._record_rejected_frame(error)
                logger.warning("PHOS CONTROLLER: rejected input code=%s type=%s reason=%s",
                               error.code, error.message_type or "unparseable", self._safe_error_message(error))
                for message in getattr(error, "recovered_messages", ()):
                    self._accept_peer_message(message)
                    capabilities_seen = capabilities_seen or message.type == "capabilities"
                    await self._message(message)
                if self._clock() - self._last_peer_activity > self._heartbeat_timeout:
                    self._diagnostic("heartbeat_timeout_rejected_input", force=True)
                    raise OSError("controller heartbeat timed out")
                self._diagnostic("rejected_input")
                continue
            for message in messages:
                self._accept_peer_message(message)
                capabilities_seen = capabilities_seen or message.type == "capabilities"
                await self._message(message)
            # Invalid/blank complete frames must not keep a dead peer alive.
            # Valid frames above refresh the monotonic activity timestamp.
            if self._clock() - self._last_peer_activity > self._heartbeat_timeout:
                self._diagnostic("heartbeat_timeout_after_input", force=True)
                raise OSError("controller heartbeat timed out")
            self._diagnostic("valid_input")

    async def _request_capabilities(self) -> None:
        """Use the v1 optional ID, matching the known-working test client."""
        self._capabilities_request_attempt += 1
        await self._send("request_capabilities", {},
                         message_id=f"phos-{self._session_generation}-cap-{self._capabilities_request_attempt}")

    async def _send(self, kind: str, payload: dict, *, message_id: str | None = None) -> None:
        message = ControllerMessage(kind, payload, message_id=message_id).document()
        raw = json.dumps(message, separators=(",", ":")).encode("utf-8") + b"\n"
        self._record("TX", kind, kind.replace("_", " "), raw)
        if kind == "ping":
            logger.debug("PHOS CONTROLLER DIAG: heartbeat_requested generation=%s", self._session_generation)
        await self._transport.write(raw)

    async def _message(self, message: ControllerMessage) -> None:
        payload = message.payload
        received_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._protocol, self._last_activity = "phos-hw v1", received_at
        if message.type == "heartbeat": self._last_heartbeat = received_at
        if message.type == "heartbeat":
            logger.debug("PHOS CONTROLLER DIAG: heartbeat_received generation=%s", self._session_generation)
        if message.type == "capabilities":
            self._capabilities = payload
            self._active_capabilities = payload
            led_available = self.led_output_available()
            self._log_led_availability("capabilities_accepted")
            logger.debug("PHOS CONTROLLER: capabilities received generation=%s led_available=%s",
                         self._session_generation, led_available)
            self._diagnostic("capabilities_received", force=True)
            if led_available:
                try:
                    logger.debug("PHOS CONTROLLER: scheduling semantic LED reapply generation=%s",
                                 self._session_generation)
                    self._led_capabilities_sink()
                except Exception as error:
                    logger.warning("PHOS CONTROLLER: LED capability callback failed generation=%s exception=%s message=%s",
                                   self._session_generation, type(error).__name__, self._safe_error_message(error))
        summary = (f"{payload.get('sensor')}={payload.get('value')} {payload.get('unit', '')}" if message.type == "sensor_update"
                   else f"{payload.get('state')} / {payload.get('intensity')}" if message.type == "motion_update"
                   else "accel + gyro" if message.type == "orientation_update" else message.type.replace("_", " "))
        self._record("RX", message.type, summary, message.raw_frame)
        if message.type in {"motion_update", "orientation_update"}:
            # IMU frames can arrive at high frequency.  Do not format raw
            # telemetry merely because malformed-frame diagnostics are enabled.
            if imu_logger.isEnabledFor(logging.DEBUG):
                imu_logger.debug("PHOS CONTROLLER RX IMU raw=%s",
                                 safe_frame_repr(message.raw_frame or b"", limit=8192))
            try:
                if self._telemetry_sink is not None:
                    await self._telemetry_sink(message.type, dict(payload), self._session_generation)
                else:
                    self._imu_update_sink(message, self._session_generation)
            except Exception as error:
                logger.warning("PHOS CONTROLLER: IMU integration failure type=%s exception=%s message=%s",
                               message.type, type(error).__name__, self._safe_error_message(error))
            return
        if message.type != "sensor_update":
            if message.type == "sensor_status":
                payload = message.payload
                if (payload.get("sensor") != "ens160" or type(payload.get("validity")) is not int
                        or payload["validity"] not in {0, 1, 2, 3}
                        or payload.get("compensation_active") not in {True, False, None}):
                    self._invalid_sensor_update(message, "invalid ENS160 status")
                    return
                if self._telemetry_sink is not None:
                    await self._telemetry_sink(message.type, dict(payload), self._session_generation)
                else:
                    self._sensor_status_sink(dict(payload), self._session_generation)
            return
        if message.payload.get("sensor") == "push":
            if message.payload.get("event") != "pressed":
                return
            now = time.monotonic()
            event = TouchEvent(TouchKind.TAP, 0, 0, .5, .5, now, now, 0, 0, 0, source="external_controller")
            self._touch_sink(event)
            return
        sensor = message.payload.get("sensor")
        expected_units = {"temperature": "c", "pressure": "hpa", "humidity": "%rh",
                          "aht21_temperature": "c", "eco2": "ppm", "tvoc": "ppb", "aqi": "index"}
        if sensor not in expected_units:
            self._invalid_sensor_update(message, "unsupported semantic sensor")
            return
        value, unit = message.payload.get("value"), message.payload.get("unit")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            self._invalid_sensor_update(message, "value must be a finite number")
            return
        if unit != expected_units[sensor]:
            self._invalid_sensor_update(message, f"unit must be {expected_units[sensor]!r}")
            return
        if sensor in {"eco2", "tvoc", "aqi"} and type(value) is not int:
            self._invalid_sensor_update(message, "value must be an integer")
            return
        if sensor == "aqi" and not 1 <= value <= 5:
            self._invalid_sensor_update(message, "AQI-UBA must be from 1 to 5")
            return
        if sensor == "humidity" and not 0 <= value <= 100:
            self._invalid_sensor_update(message, "humidity must be from 0 to 100")
            return
        try:
            if self._telemetry_sink is not None:
                await self._telemetry_sink(message.type, dict(payload), self._session_generation)
            else:
                self._sensor_update_sink(sensor, value, self._session_generation)
        except Exception as error:
            logger.warning("PHOS CONTROLLER: sensor integration failure sensor=%s value=%r unit=%r exception=%s message=%s raw=%s",
                           sensor, value, unit, type(error).__name__, self._safe_error_message(error),
                           safe_frame_repr(message.raw_frame or b"", limit=8192))
            logger.debug("PHOS CONTROLLER: sensor integration traceback", exc_info=True)

    @staticmethod
    def _invalid_sensor_update(message: ControllerMessage, reason: str) -> None:
        payload = message.payload
        raw = safe_frame_repr(message.raw_frame or b"", limit=8192)
        logger.warning("PHOS CONTROLLER: invalid sensor update raw=%s sensor=%r value=%r unit=%r reason=%s",
                       raw, payload.get("sensor"), payload.get("value"), payload.get("unit"), reason)

    @staticmethod
    def _safe_error_message(error: BaseException, *, limit: int = 240) -> str:
        message = str(error).replace("\n", " ").replace("\r", " ")
        return message[:limit] + ("..." if len(message) > limit else "")
