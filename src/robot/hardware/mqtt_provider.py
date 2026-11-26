# SPDX-License-Identifier: Apache-2.0
"""Optional, observation-only MQTT provider; no broker is required by PHOS."""

from __future__ import annotations

import asyncio
import json
import logging
import random
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path

from robot.physical import (
    MEASUREMENT_UNITS,
    ObservationKind,
    ObservationStatus,
    PhysicalConnection,
    PhysicalObservation,
    PhysicalProviderError,
    PhysicalProviderStatus,
    PhysicalSource,
)

_MAX_PAYLOAD = 4096
_MAX_QUEUE = 128


def _field(document, path):
    value = document
    for part in path.split("."):
        if not isinstance(value, dict) or part not in value:
            raise ValueError("missing_field")
        value = value[part]
    return value


def _optional_field(document, path):
    try:
        return _field(document, path)
    except ValueError:
        return None


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key] = value
    return result


class MqttPhysicalProvider:
    """One broker; all live observations pass through the supplied ingress sink."""

    def __init__(
        self,
        core,
        settings,
        *,
        secrets_factory,
        base_dir,
        client_factory=None,
        clock=time.monotonic,
        jitter=random.uniform,
    ):
        self._core, self._settings = core, settings
        self._provider_id = settings["id"]
        self._secrets_factory, self._base_dir = secrets_factory, Path(base_dir)
        self._factory, self._clock, self._jitter = client_factory, clock, jitter
        self._task = None
        self._sink = None
        self._connection = PhysicalConnection.DISCONNECTED
        self._error = None
        self._sources = {
            item["id"]: {"mapping": item, "last": None, "availability": "unknown"}
            for item in settings["sources"]
        }
        self._connected_at = None
        self._attempts = self._accepted = self._rejected = self._retained = 0
        self._active_topics = ()

    @property
    def provider_id(self):
        return self._provider_id

    async def start(self, sink):
        if self._task is not None and not self._task.done():
            return
        self._sink = sink
        self._task = self._core.tasks.create(
            self._run(), name=f"mqtt:{self.provider_id}"
        )

    async def stop(self):
        if self._task is not None:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        self._connection, self._active_topics, self._sink = (
            PhysicalConnection.DISCONNECTED,
            (),
            None,
        )
        for source in self._sources.values():
            source["availability"] = "unknown"

    def _source_status(self, source):
        if self._connection is not PhysicalConnection.CONNECTED:
            return "unavailable"
        if source["availability"] == "offline":
            return "unavailable"
        if source["last"] is None:
            return "unknown"
        if self._clock() - source["last"] >= source["mapping"]["stale_after_seconds"]:
            return "stale"
        return "available"

    def snapshot(self):
        sources = tuple(
            PhysicalSource(
                f"{self.provider_id}/{source['mapping']['id']}",
                (source["mapping"]["quantity"],),
                (
                    None
                    if self._source_status(source) == "unknown"
                    else self._source_status(source) == "available"
                ),
            )
            for source in self._sources.values()
        )
        return PhysicalProviderStatus(
            self.provider_id,
            self._connection,
            self._connection is PhysicalConnection.CONNECTED,
            generation=1,
            capabilities=tuple(x.quantities[0] for x in sources),
            sources=sources,
            error=self._error,
        )

    def diagnostics(self):
        return {
            "connection": self._connection.value,
            "last_connected_at": self._connected_at,
            "reconnection_attempts": self._attempts,
            "active_subscription_count": len(self._active_topics),
            "approved_source_count": len(self._sources),
            "accepted": self._accepted,
            "rejected": self._rejected,
            "retained_withheld": self._retained,
            "last_error": self._error.code if self._error else None,
            "sources": {
                sid: self._source_status(source)
                for sid, source in self._sources.items()
            },
        }

    def _prepare_security(self):
        refs = (self._settings["username_ref"], self._settings["password_ref"])
        username = password = None
        if any(refs):
            service = self._secrets_factory()
            username, password = (
                service.get_secret(ref) if ref else None for ref in refs
            )
            if any(
                ref and value is None for ref, value in zip(refs, (username, password))
            ):
                raise RuntimeError("missing_credential")
        tls_settings = self._settings["tls"]
        context = None
        if tls_settings["enabled"]:
            ca = tls_settings["ca_file"]
            path = (self._base_dir / ca).resolve() if ca else None
            context = ssl.create_default_context(cafile=str(path) if path else None)
        return username, password, context

    async def _client(self):
        if self._factory is not None:
            return self._factory(self._settings)
        try:
            import aiomqtt
        except ImportError:
            raise RuntimeError("missing_dependency") from None
        username, password, context = await asyncio.to_thread(self._prepare_security)
        # The MQTT library may include broker-provided text in its logs.
        # Suppress it at the adapter and expose only our bounded error codes.
        logger = logging.Logger("robot.mqtt.client", level=logging.CRITICAL + 1)
        logger.addHandler(logging.NullHandler())
        logger.propagate = False
        protocol = (
            aiomqtt.ProtocolVersion.V5
            if self._settings["protocol"] == "5"
            else aiomqtt.ProtocolVersion.V311
        )
        return aiomqtt.Client(
            self._settings["host"],
            self._settings["port"],
            username=username,
            password=password,
            identifier=self._settings["client_id"],
            protocol=protocol,
            tls_context=context,
            keepalive=self._settings["keepalive"],
            timeout=self._settings["timeout_seconds"],
            max_queued_incoming_messages=_MAX_QUEUE,
            logger=logger,
        )

    async def _run(self):
        delay = self._settings["retry_initial_seconds"]
        while True:
            self._connection = PhysicalConnection.CONNECTING
            try:
                client = await self._client()
                async with client:
                    topics = {
                        source["mapping"]["topic"] for source in self._sources.values()
                    }
                    topics.update(
                        source["mapping"]["availability_topic"]
                        for source in self._sources.values()
                        if source["mapping"].get("availability_topic")
                    )
                    for topic in sorted(topics):
                        result = await client.subscribe(
                            topic, qos=self._settings["qos"]
                        )
                        if result and any(
                            getattr(code, "is_failure", False)
                            or (type(code) is int and code >= 128)
                            for code in result
                        ):
                            raise RuntimeError("subscription_rejected")
                    self._active_topics = tuple(sorted(topics))
                    self._connection = PhysicalConnection.CONNECTED
                    self._connected_at = datetime.now(timezone.utc).isoformat()
                    self._error = None
                    async for message in client.messages:
                        previous_count = self._accepted
                        await self._message(message)
                        if self._accepted > previous_count:
                            delay = self._settings["retry_initial_seconds"]
                    raise OSError("connection ended")
            except asyncio.CancelledError:
                raise
            except Exception as error:
                was_connected = self._connection is PhysicalConnection.CONNECTED
                category = (
                    str(error)
                    if isinstance(error, RuntimeError)
                    and str(error)
                    in {
                        "missing_dependency",
                        "missing_credential",
                        "subscription_rejected",
                    }
                    else "connection_failed"
                )
                if isinstance(error, ssl.SSLError):
                    category = "tls_failed"
                elif type(error).__name__ == "MqttConnectError":
                    rc = getattr(error, "rc", None)
                    code = getattr(rc, "value", rc)
                    if code in (4, 5, 134, 135):
                        category = "authentication_failed"
                self._error = PhysicalProviderError(
                    category,
                    retryable=category
                    not in {"missing_dependency", "missing_credential"},
                )
                self._attempts += 1
                self._connection = PhysicalConnection.DISCONNECTED
                if was_connected:
                    for source in self._sources.values():
                        try:
                            await self._availability(
                                source["mapping"], ObservationStatus.UNAVAILABLE
                            )
                        except Exception:
                            # An observer must not prevent this provider from reconnecting.
                            pass
            finally:
                self._connection = PhysicalConnection.DISCONNECTED
                self._active_topics = ()
                for source in self._sources.values():
                    source["availability"] = "unknown"
                    source["last"] = None
            if self._error is not None and not self._error.retryable:
                await asyncio.Event().wait()
            await asyncio.sleep(
                min(self._settings["retry_max_seconds"], delay * self._jitter(0.8, 1.2))
            )
            delay = min(self._settings["retry_max_seconds"], delay * 2)

    async def _message(self, message):
        topic, payload, retained = (
            str(message.topic),
            message.payload,
            bool(message.retain),
        )
        if not isinstance(payload, bytes) or len(payload) > _MAX_PAYLOAD:
            self._rejected += 1
            return
        try:
            text = payload.decode("utf-8")
        except UnicodeDecodeError:
            self._rejected += 1
            return
        for source in self._sources.values():
            mapping = source["mapping"]
            if topic == mapping.get("availability_topic"):
                if text == mapping["unavailable_payload"]:
                    source["availability"], source["last"] = "offline", None
                    await self._availability(mapping, ObservationStatus.UNAVAILABLE)
                elif text == mapping["available_payload"]:
                    source["availability"] = "unknown" if retained else "online"
                else:
                    self._rejected += 1
                continue
            if topic != mapping["topic"]:
                continue
            if retained:
                self._retained += 1
                continue
            if source["availability"] == "offline":
                self._rejected += 1
                continue
            try:
                if mapping["format"] == "json":
                    data = json.loads(
                        text,
                        object_pairs_hook=_unique_object,
                        parse_constant=lambda _value: (_ for _ in ()).throw(
                            ValueError("nonfinite")
                        ),
                    )
                    if not isinstance(data, dict):
                        raise ValueError("not_object")
                    raw = _field(data, mapping["field"])
                else:
                    data, raw = None, text.strip()
                quantity = mapping["quantity"]
                if quantity in MEASUREMENT_UNITS:
                    if isinstance(raw, bool) or not isinstance(raw, (str, int, float)):
                        raise ValueError("not_numeric")
                    value = float(raw)
                else:
                    key = str(raw).lower() if isinstance(raw, bool) else str(raw)
                    value = mapping["value_map"][key]
                upstream = (
                    _optional_field(data, mapping["upstream_id_field"])
                    if mapping.get("upstream_id_field")
                    else None
                )
                observed = (
                    _optional_field(data, mapping["timestamp_field"])
                    if mapping.get("timestamp_field")
                    else None
                )
                if upstream is not None and not isinstance(upstream, str):
                    raise ValueError("invalid_identity")
                if observed is not None and not isinstance(observed, str):
                    raise ValueError("invalid_timestamp")
                clock_domain = (
                    mapping.get("clock_domain") if observed is not None else None
                )
                item = PhysicalObservation(
                    self.provider_id,
                    f"{self.provider_id}/{mapping['id']}",
                    1,
                    ObservationKind.MEASUREMENT,
                    {"quantity": quantity, "value": value, "unit": mapping["unit"]},
                    device_id=mapping.get("device_id"),
                    entity_id=mapping.get("entity_id"),
                    zone=mapping.get("zone"),
                    status=ObservationStatus.AVAILABLE,
                    observed_at=observed,
                    clock_domain=clock_domain,
                    source_time_reliable=clock_domain is not None,
                    upstream_id=upstream,
                    provenance=("mqtt",),
                    limitations=(() if upstream else ("no_upstream_identity",)),
                )
                result = await self._sink(item)
                if result.accepted:
                    self._accepted += 1
                    source["last"], source["availability"] = self._clock(), "online"
                else:
                    self._rejected += 1
            except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
                self._rejected += 1

    async def _availability(self, mapping, status):
        item = PhysicalObservation(
            self.provider_id,
            f"{self.provider_id}/{mapping['id']}",
            1,
            ObservationKind.MEASUREMENT,
            {
                "quantity": mapping["quantity"],
                "value": None,
                "unit": MEASUREMENT_UNITS.get(mapping["quantity"]),
            },
            device_id=mapping.get("device_id"),
            entity_id=mapping.get("entity_id"),
            zone=mapping.get("zone"),
            status=status,
            provenance=("mqtt",),
        )
        await self._sink(item)
