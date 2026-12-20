# SPDX-License-Identifier: Apache-2.0
"""Thin application coordinator for Core, Vision, behavior, and display."""

from __future__ import annotations

import asyncio
from copy import deepcopy
import os
import subprocess
import shutil
from dataclasses import asdict, is_dataclass, replace
import logging
from pathlib import Path
import time
from typing import Callable, Optional

from robot.config import RuntimeConfig
from robot.hardware.environmental import environmental_provider_type
from robot.hardware.mpu6050 import MPU6050Provider
from robot.hardware.ws2812b import LEDRingProvider, LEDRingSocketProvider
from robot.hardware.serial_controller import ControllerService
from robot.hardware.native_provider import NativeSerialPhysicalProvider, NATIVE_MEASUREMENTS
from robot.physical import PHYSICAL_OBSERVATION, ObservationKind, ObservationStatus, register_physical_provider
from robot.motion import MotionSettings
from robot.motion import MotionState
from robot.sensors import (EnvironmentalSensorProvider, EnvironmentalSensorService,
                           AirQualitySensorProvider, AirQualitySensorService,
                           IMUSensorProvider, IMUSensorService, IMUReading)
from robot.core import (BehaviorEngine, EnvironmentalInterpreter, EnvironmentalSettings, Event, EventBus,
                        RobotCore, RobotState, STATE_CHANGED, PresenceInterpreter, AttentionManager,
                        SemanticOverlayService)
from robot.core.behavior_engine import ENVIRONMENTAL_STATE_CHANGED, IMU_MOTION_STATE
from robot.core.semantic_led import SemanticLedService
from robot.core.agent_visual_state import AgentVisualStateLeaseManager
from robot.core.touch import TOUCH_EVENT, TOUCH_EVENT_NAMES, TouchStatus
from robot.core.expression_reaction import ExpressionReactionPolicy
from robot.core.startup import StartupReadiness, StartupState
from robot.ui import (CameraPreviewSettings, CameraPreviewView, EyeDisplay, EyeRenderer, LEDRingController,
                      LEDRingSettings, MemoryEyeDisplay, TkEyeDisplay)
from robot.ui.display_detection import graphical_environment_available
from robot.ui.backgrounds import BackgroundResolver
from robot.ui.eye_safe import EyeSafeResolver
from robot.ui.state_effects import StateEffectResolver
from robot.ui.runtime import EyeRenderLoop
from robot.secrets import SecretsError, SecretsService
from robot.voice import (AudioOutputProviderFactory, PyAudioCaptureProvider,
                         ResamplingAudioCaptureProvider, TTSBusyError, TTSConfigurationError,
                         TTSProviderError, TTSProviderFactory, TTSUnavailableError, TTSError, VoiceCaptureSession,
                         STTProviderFactory, STTError, UnavailableSTTProvider)
from robot.voice.tts import speech_log, speech_request_id
from robot.interaction import (CommandExecutor, CommandRouter, InteractionCoordinator,
                               InteractionSpeechCoordinator, IntentResolverError, IntentResolverFactory)
from robot.vision import (
    ExpressionSmoother,
    OpenCVExpressionProvider,
    OpenCVFaceDetector,
    VisionPipeline,
)
from robot.vision.camera import CameraProviderUnavailable
from robot.vision.camera_factory import create_camera_provider, require_camera_provider_dependencies
from robot.vision.nanodet import NanoDetDetector
from robot.vision.object_awareness import ObjectAwarenessCoordinator

from robot.vision.aws_expression import AWSExpressionProvider
from robot.admin_access import AdminOverlayState, NetworkInfoService, QRMatrixCache
from robot.services.temporal_history import TemporalHistoryService

logger = logging.getLogger(__name__)
CAMERA_PREVIEW_APPLY_TIMEOUT_SECONDS = 7.0


def _configured_eye_display(backend: str, *, fullscreen: bool = True) -> EyeDisplay:
    """Resolve output backend from display configuration and GUI availability."""
    if backend == "memory":
        # MemoryEyeDisplay keeps histories for tests by default. A long-running
        # headless runtime retains only current data, including admin overlays.
        logger.info("PHOS display backend selected: memory")
        return MemoryEyeDisplay(history_limit=1)
    if backend == "auto":
        if not graphical_environment_available(fullscreen=fullscreen):
            logger.info("PHOS display backend selected: memory (no usable graphical session)")
            return MemoryEyeDisplay(history_limit=1)
        logger.info("PHOS display backend selected: tk")
        return TkEyeDisplay()
    if backend == "tk":
        logger.info("PHOS display backend selected: tk (explicit configuration)")
        return TkEyeDisplay()
    raise ValueError(f"Unsupported display backend: {backend}")


def _esphome_authorization_only(current, replacement):
    """Whether a provider can retain its session while mapping approval changes."""
    if not isinstance(current, dict) or not isinstance(replacement, dict):
        return False
    current_mappings, replacement_mappings = current.get("mappings"), replacement.get("mappings")
    if not isinstance(current_mappings, list) or not isinstance(replacement_mappings, list):
        return False
    if {key: value for key, value in current.items() if key != "mappings"} != {key: value for key, value in replacement.items() if key != "mappings"}:
        return False
    if {item.get("id") for item in current_mappings} != {item.get("id") for item in replacement_mappings}:
        return False
    previous = {item["id"]: item for item in current_mappings}
    for item in replacement_mappings:
        before = previous[item["id"]]
        if {key: value for key, value in before.items() if key != "enabled"} != {key: value for key, value in item.items() if key != "enabled"}:
            return False
    return True


class PhosRuntime:
    """Own application lifecycle without embedding Vision or UI implementation."""

    def __init__(
        self,
        core: RobotCore,
        behavior_engine: BehaviorEngine,
        eye_render_loop: EyeRenderLoop,
        *,
        vision_pipeline: Optional[VisionPipeline] = None,
        config: Optional[RuntimeConfig] = None,
        vision_forced: bool = False,
        sensor_service: Optional[EnvironmentalSensorService] = None,
        air_quality_service: Optional[AirQualitySensorService] = None,
        imu_service: Optional[IMUSensorService] = None,
        led_ring_controller: Optional[LEDRingController] = None,
        presence_interpreter: Optional[PresenceInterpreter] = None,
        attention_manager: Optional[AttentionManager] = None,
        startup: Optional[StartupReadiness] = None,
        voice_session: Optional[VoiceCaptureSession] = None,
        interaction_coordinator: Optional[InteractionCoordinator] = None,
        controller: Optional[ControllerService] = None, semantic_led: Optional[SemanticLedService] = None,
        semantic_overlay: Optional[SemanticOverlayService] = None,
        agent_visual_state: Optional[AgentVisualStateLeaseManager] = None,
        tts_provider=None, audio_output=None, tts_status=None,
        object_awareness: Optional[ObjectAwarenessCoordinator] = None,
    ) -> None:
        self.core = core
        self._behavior_engine = behavior_engine
        self._eye_render_loop = eye_render_loop
        self._admin_network = NetworkInfoService(config.web_port) if config is not None else None
        self._admin_qr = QRMatrixCache()
        self._vision_pipeline = vision_pipeline
        self._config = config
        self._state_effects = StateEffectResolver(config) if config is not None else None
        self._eye_safe = EyeSafeResolver(config) if config is not None else None
        self._vision_forced = vision_forced
        self._sensor_service = sensor_service
        self._air_quality_service = air_quality_service
        self._imu_service = imu_service
        self._led_ring_controller = led_ring_controller
        self._presence_interpreter = presence_interpreter
        self._attention_manager = attention_manager
        self._startup = startup or StartupReadiness()
        self._ready_sound_played = False
        self._voice_session = voice_session
        self._interaction_coordinator = interaction_coordinator
        self._controller = controller
        self._semantic_led = semantic_led
        self._pending_semantic_led_palette = None
        self._semantic_led_palette_metadata = {"state": "global", "skin_id": None, "colors": {}}
        self._semantic_overlay = semantic_overlay
        self._agent_visual_state = agent_visual_state
        self._tts_provider, self._audio_output = tts_provider, audio_output
        self._object_awareness = object_awareness
        self._mqtt_reconcile_lock = asyncio.Lock()
        self._mqtt_providers = ()
        self._mqtt_generation = 1
        self._mqtt_applying = False
        self._mqtt_errors = {}
        self._esphome_reconcile_lock = asyncio.Lock()
        self._esphome_providers = ()
        self._esphome_generation = 1
        self._esphome_errors = {}
        self._object_awareness_lock = asyncio.Lock()
        self._object_awareness_tasks = set()
        self._stt_enabled = bool(config.voice_enabled) if config else bool(voice_session)
        self._tts_enabled = bool(config.tts_enabled) if config else bool(tts_provider and audio_output)
        self._tts_status = tts_status or {"enabled": False, "configured_provider": None,
                                          "available": False, "reason": "disabled"}
        self._tts_lock = asyncio.Lock()
        self._speech_task: asyncio.Task | None = None
        self._sensor_freshness_task: asyncio.Task | None = None
        self._touch_voice_task: asyncio.Task | None = None
        self._next_speech_request_id = 0
        self._touch_status = TouchStatus(enabled=bool(config and config.touch_enabled))
        self._environmental_interpreter = None
        self._loop = None
        self._vision_changed: Optional[asyncio.Event] = None
        self._vision_lock = asyncio.Lock()
        self._preview_tasks = set()
        self._stopping = False
        self._unsubscribers: list[Callable[[], None]] = []
        self._physical_observation_handler: Callable[[Event], None] | None = None
        self._started_callbacks: list[Callable[[], None]] = []
        self._started = False
        self._vision_started = False

    def publish_motion_state(self, state: MotionState) -> None:
        loop = self._loop
        if loop is None or self._stopping:
            return
        def publish():
            task = asyncio.create_task(self.core.events.publish(Event(IMU_MOTION_STATE, {"state": state.value})))
            task.add_done_callback(_log_motion_publish_failure)
        loop.call_soon_threadsafe(publish)

    def publish_environmental_state(self, state, reason, temperature_overlay=None, air_quality_overlay=None) -> None:
        loop = self._loop
        if loop is None or self._stopping:
            return
        def publish():
            task = asyncio.create_task(self.core.events.publish(Event(ENVIRONMENTAL_STATE_CHANGED,
                {"state": state.value, "reason": reason,
                 "temperature_overlay": getattr(temperature_overlay, "value", "none"),
                 "air_quality_overlay": getattr(air_quality_overlay, "value", "none")})))
            task.add_done_callback(_log_motion_publish_failure)
        loop.call_soon_threadsafe(publish)

    def publish_sensor_status(self) -> None:
        if self._loop is None or self._stopping:
            return
        self._loop.call_soon_threadsafe(lambda: asyncio.create_task(
            self.core.events.publish(Event("sensor_status_changed", {}))))

    def _sensor_freshness_interval(self) -> float:
        if self._config is None:
            return 5.0
        thresholds = (self._config.environmental_stale_after_seconds,
                      self._config.ens160_stale_after_seconds,
                      self._config.imu_stale_after_seconds)
        return min(5.0, max(.1, min(thresholds) / 2))

    async def _monitor_sensor_freshness(self) -> None:
        """Re-evaluate the existing snapshot freshness state on the runtime loop."""
        try:
            while not self._stopping:
                await asyncio.sleep(self._sensor_freshness_interval())
                if not self._stopping:
                    await self._check_sensor_freshness()
        except asyncio.CancelledError:
            raise

    async def _check_sensor_freshness(self) -> None:
        """Publish one runtime-owned semantic status re-evaluation."""
        if not self._stopping:
            await self.core.events.publish(Event("sensor_status_changed", {}))

    def apply_appearance(self, config: RuntimeConfig) -> None:
        """Apply validated appearance through the display runtime boundary."""
        self._eye_render_loop.request_appearance(iris_color=config.iris_color, shape=config.eye_shape)

    def eye_output_mode(self) -> str:
        return "memory" if isinstance(self._eye_render_loop._display, MemoryEyeDisplay) else "graphical"

    def admin_overlay_available(self) -> bool:
        """Return whether the physical display can safely receive local secrets."""
        return self._eye_render_loop.admin_overlay_available

    def show_recovery_code(self, code: str, expires_at: float) -> None:
        """Show a recovery code locally, through the display-loop handoff only."""
        if not self.admin_overlay_available():
            raise RuntimeError("Recovery display is unavailable.")
        self._eye_render_loop.request_admin_overlay(AdminOverlayState.recovery(code, expires_at))

    def clear_admin_overlay(self) -> None:
        """Remove any local administrative layer; safe when already hidden."""
        self._eye_render_loop.clear_admin_overlay()

    async def request_transient_overlay(self, intent: str, source: str, *, message: str | None = None,
                                        duration_seconds: float | None = None) -> dict:
        if self._semantic_overlay is None:
            raise RuntimeError("Transient overlay service is unavailable.")
        state = await self._semantic_overlay.request(source, intent, message=message, duration_seconds=duration_seconds)
        return {"visible": state.visible, "intent": state.intent.value if state.intent else None, "message": state.message}

    async def clear_transient_overlay(self, source: str) -> dict:
        if self._semantic_overlay is None:
            raise RuntimeError("Transient overlay service is unavailable.")
        state = await self._semantic_overlay.clear(source)
        return {"visible": state.visible, "intent": state.intent.value if state.intent else None, "message": state.message}

    def admin_network_info(self) -> dict:
        """Read the cached local-LAN address without exposing device internals."""
        if self._admin_network is None:
            return {"hostname": None, "ip_address": None, "interface": None, "port": None,
                    "admin_url": None, "status": "unavailable"}
        return self._admin_network.info().document()

    def show_admin_access_overlay(self) -> None:
        """Render the LAN-only Admin URL and its QR representation locally."""
        if not self.admin_overlay_available():
            raise RuntimeError("Admin display is unavailable.")
        info = self._admin_network.info() if self._admin_network is not None else None
        if info is None or not info.connected or info.admin_url is None:
            raise RuntimeError("Admin network is unavailable.")
        matrix = self._admin_qr.matrix(info.admin_url)
        self._eye_render_loop.request_admin_overlay(AdminOverlayState.admin_access(info.admin_url, matrix))
        logger.info("PHOS ADMIN: access overlay opened")

    def handle_admin_touch(self, event) -> bool:
        """Handle the local-only administrative gesture without semantic state changes."""
        overlay = self._eye_render_loop.admin_overlay
        if overlay.mode != "hidden":
            if overlay.mode == "admin_access" and event.kind.value == "tap":
                self.clear_admin_overlay()
                logger.info("PHOS ADMIN: access overlay closed")
            return True
        if (event.kind.value == "double_tap"
                and event.normalized_x >= .80 and event.normalized_y <= .20):
            logger.info("PHOS ADMIN: top-right double-tap recognized")
            try:
                self.show_admin_access_overlay()
            except RuntimeError as error:
                logger.info("PHOS ADMIN: access overlay rejected reason=%s", str(error))
                return False
            except Exception:
                logger.exception("PHOS ADMIN: access overlay failed")
                return False
            return True
        return False

    def handle_voice_touch(self, event) -> bool:
        """Queue the one supported physical voice toggle through VoiceCaptureSession."""
        if event.kind.value != "tap" or event.normalized_x > .20 or event.normalized_y > .20:
            return False
        if self._eye_render_loop.admin_overlay.mode != "hidden":
            return True
        if getattr(self, "_touch_voice_task", None) is not None and not self._touch_voice_task.done():
            logger.debug("PHOS VOICE: top-left tap ignored reason=operation_pending")
            return True
        state = self.core.state
        if state is RobotState.IDLE:
            operation = self.start_listening
            label = "start"
        elif state is RobotState.LISTENING:
            operation = lambda: self.stop_listening(cancelled=True)
            label = "stop"
        else:
            logger.debug("PHOS VOICE: top-left tap ignored state=%s", state.value)
            return True
        logger.debug("PHOS VOICE: top-left tap recognized operation=%s", label)
        self._touch_voice_task = asyncio.create_task(self._run_touch_voice_operation(operation, label),
                                                      name=f"touch-voice-{label}")
        return True

    async def _run_touch_voice_operation(self, operation, label: str) -> None:
        try:
            await operation()
        except Exception as error:
            logger.debug("PHOS VOICE: top-left operation=%s failed type=%s", label, type(error).__name__)

    def apply_backgrounds(self, config: RuntimeConfig) -> None:
        """Apply an already-validated state-background configuration live."""
        self._eye_render_loop.request_backgrounds(BackgroundResolver(config))

    def apply_state_effects(self, config: RuntimeConfig) -> None:
        self._state_effects = StateEffectResolver(config)
        self._eye_render_loop.request_state_effects(self._state_effects)

    def visual_configuration_barrier(self):
        """Acknowledge queued display appearance changes without polling."""
        return self._eye_render_loop.visual_configuration_barrier()

    def apply_eye_safe_layer(self, config: RuntimeConfig) -> None:
        self._eye_safe = EyeSafeResolver(config)
        self._eye_render_loop.request_eye_safe_layer(self._eye_safe)

    def apply_imu_behavior(self, config: RuntimeConfig) -> None:
        self._behavior_engine.configure_imu_reactions(
            config.imu_reaction_strength, config.imu_tilt_gaze_strength, config.imu_tilt_eye_asymmetry_strength,
            config.imu_shake_reaction_strength, config.imu_impact_reaction_strength,
            config.imu_shake_reaction_duration_seconds, config.imu_impact_reaction_duration_seconds,
            config.imu_reaction_cooldown_seconds)

    def apply_environmental_behavior(self, config: RuntimeConfig) -> None:
        if self._environmental_interpreter is None:
            raise RuntimeError("Environmental behavior service is not configured")
        self._environmental_interpreter.configure(_environmental_settings(config))

    def apply_base_visual_source(self, config: RuntimeConfig) -> None:
        self._behavior_engine.configure_base_visual_source(config.base_visual_source)

    def apply_physical_personality(self, preset: str) -> None:
        self._behavior_engine.configure_physical_personality(preset)

    def apply_environment_overlays(self, config: RuntimeConfig) -> None:
        self._behavior_engine.configure_environment_overlays(config.environment_overlays_enabled)

    def apply_led_ring(self, config: RuntimeConfig) -> None:
        if self._led_ring_controller is None:
            raise RuntimeError("LED ring service is not configured")
        # Pin/count changes remain pending restart, so never pass saved hardware
        # values to an already-open provider during a visual-only reload.
        active = self._config
        settings = _led_settings(config)
        if active is not None:
            settings = replace(settings, led_count=active.led_ring_led_count, gpio_pin=active.led_ring_gpio_pin)
        self._led_ring_controller.configure(settings)

    def _bind_mqtt_invalidation(self, provider):
        provider.set_invalidation_handler(lambda provider_id, candidate_id, revision:
            self._application_service.invalidate_mqtt_approval(
                provider_id, candidate_id, revision, provider=provider))
        provider.set_esphome_announcement_handler(lambda broker_id, topic, payload, retained:
            None if provider.retired or provider not in self._mqtt_providers else
            self._application_service.ingest_esphome_mqtt_announcement(broker_id, topic, payload, retained))

    async def _reconcile_mqtt(self, config):
        """Reconcile only MQTT instances in Core's existing behavior registry."""
        from robot.hardware.mqtt_provider import MqttPhysicalProvider
        from robot.mqtt_config import mqtt_settings_equal, preserve_mqtt_authorization
        from robot.physical import PhysicalProviderBehavior, ClockTrustPolicy
        from robot.secrets import SecretsService

        desired = config.to_dict()["mqtt"]
        async with self._mqtt_reconcile_lock:
            if self._stopping or not self._started:
                raise RuntimeError("runtime_stopping")
            self._mqtt_applying = True
            self._mqtt_errors = {}
            wanted = {b["id"]: b for b in desired["brokers"]} if desired["enabled"] else {}
            try:
                for provider in tuple(self._mqtt_providers):
                    error = provider.snapshot().error
                    unavailable = error is not None and not error.retryable
                    if (mqtt_settings_equal(provider.configuration, wanted.get(provider.provider_id))
                            and not provider.retired and not unavailable):
                        continue
                    broker = wanted.get(provider.provider_id)
                    if broker is not None:
                        fenced = preserve_mqtt_authorization({"brokers": [broker]},
                            {"brokers": [broker]}, reviewed=True,
                            runtime=[provider.retirement_configuration()])["brokers"][0]
                        broker.clear()
                        broker.update(fenced)
                    provider.retire()
                    behavior = self.core.behaviors.get("physical-provider:" + provider.provider_id)
                    try:
                        await self.core.behaviors.retire_provider(behavior)
                    except Exception:
                        self._mqtt_errors[provider.provider_id] = "provider_stop_failed"
                        continue
                    self._mqtt_providers = tuple(p for p in self._mqtt_providers if p is not provider)
                for broker_id, broker in wanted.items():
                    if self._stopping:
                        self._mqtt_errors[broker_id] = "runtime_stopping"
                        continue
                    if any(p.provider_id == broker_id for p in self._mqtt_providers):
                        continue
                    self._mqtt_generation += 1
                    provider = MqttPhysicalProvider(self.core, broker,
                        secrets_factory=lambda: (self._secrets_service or SecretsService(
                            config.resolve_path(Path(".")) / ".phos-secrets")),
                        base_dir=config.resolve_path(Path(".")), generation=self._mqtt_generation,
                        require_review_token=True)
                    self._bind_mqtt_invalidation(provider)
                    behavior = PhysicalProviderBehavior(self.core, provider,
                        clock_policy=ClockTrustPolicy(tuple(broker.get("trusted_clock_domains", ())),
                                                      broker.get("max_clock_skew_seconds", 300)))
                    # Publish ownership before start: invalidation callbacks must
                    # be able to prove which live instance owns their approval.
                    self._mqtt_providers = (*self._mqtt_providers, provider)
                    try:
                        await self.core.behaviors.activate_provider(behavior)
                        if behavior.snapshot().error and behavior.snapshot().error.code == "provider_start_failed":
                            raise RuntimeError("provider_start_failed")
                    except BaseException as error:
                        provider.retire()
                        try:
                            if self.core.behaviors.get(behavior.name) is behavior:
                                await self.core.behaviors.retire_provider(behavior)
                            self._mqtt_providers = tuple(p for p in self._mqtt_providers if p is not provider)
                        except Exception:
                            pass  # Retain ownership for cleanup retry/shutdown.
                        self._mqtt_errors[broker_id] = "provider_start_failed"
                        if isinstance(error, asyncio.CancelledError):
                            raise
                ok = not self._mqtt_errors
                active = deepcopy(desired) if ok else {
                    "enabled": bool(self._mqtt_providers),
                    "brokers": [p.configuration for p in self._mqtt_providers]}
                return {"ok": ok, "active": active, "fenced": desired, "errors": dict(self._mqtt_errors)}
            finally:
                self._mqtt_applying = False

    def apply_mqtt(self, config):
        """Lifecycle-thread handoff; connection success is reported separately."""
        if self._loop is None or not self._started or self._stopping:
            raise RuntimeError("runtime_unavailable")
        try:
            caller_loop = asyncio.get_running_loop()
        except RuntimeError:
            caller_loop = None
        if caller_loop is self._loop:
            raise RuntimeError("MQTT changes must use the lifecycle thread")
        future = asyncio.run_coroutine_threadsafe(self._reconcile_mqtt(config), self._loop)
        try:
            return future.result(timeout=25)
        except BaseException:
            future.cancel()
            raise

    async def _reconcile_esphome(self, config):
        """Reconcile explicit ESPHome providers without disturbing MQTT/native."""
        from robot.esphome_config import esphome_settings_equal
        from robot.hardware.esphome_provider import ESPHomeNativeAPIProvider
        from robot.physical import PhysicalProviderBehavior
        from robot.secrets import SecretsService
        desired = config.to_dict()["esphome"]
        async with self._esphome_reconcile_lock:
            if self._stopping or not self._started: raise RuntimeError("runtime_stopping")
            self._esphome_errors = {}
            wanted = {d["id"]: d for d in desired["devices"] if d["enabled"]} if desired["enabled"] else {}
            for provider in tuple(self._esphome_providers):
                replacement = wanted.get(provider.provider_id)
                if not provider.retired and esphome_settings_equal(provider.configuration, replacement):
                    continue
                if not provider.retired and _esphome_authorization_only(provider.configuration, replacement):
                    for mapping in replacement["mappings"]:
                        provider.set_mapping_enabled(mapping["id"], mapping["enabled"])
                    continue
                provider.retire()
                behavior = self.core.behaviors.get("physical-provider:" + provider.provider_id)
                try: await self.core.behaviors.retire_provider(behavior)
                except Exception: self._esphome_errors[provider.provider_id] = "provider_stop_failed"; continue
                self._esphome_providers = tuple(p for p in self._esphome_providers if p is not provider)
            for identifier, device in wanted.items():
                if any(p.provider_id == identifier for p in self._esphome_providers): continue
                self._esphome_generation += 1
                provider = ESPHomeNativeAPIProvider(self.core, device,
                    secrets_factory=lambda: self._secrets_service or SecretsService(config.resolve_path(Path(".")) / ".phos-secrets"),
                    generation=self._esphome_generation)
                behavior = PhysicalProviderBehavior(self.core, provider)
                self._esphome_providers = (*self._esphome_providers, provider)
                try: await self.core.behaviors.activate_provider(behavior)
                except Exception:
                    provider.retire(); self._esphome_providers = tuple(p for p in self._esphome_providers if p is not provider)
                    self._esphome_errors[identifier] = "provider_start_failed"
            return {"ok": not self._esphome_errors, "active": deepcopy(desired), "errors": dict(self._esphome_errors)}

    def apply_esphome(self, config):
        if self._loop is None or not self._started or self._stopping: raise RuntimeError("runtime_unavailable")
        future = asyncio.run_coroutine_threadsafe(self._reconcile_esphome(config), self._loop)
        try: return future.result(timeout=25)
        except BaseException: future.cancel(); raise

    def refresh_esphome_credentials(self, config, provider_ids):
        async def refresh():
            for provider in self._esphome_providers:
                if provider.provider_id in provider_ids:
                    provider.retire()
            return await self._reconcile_esphome(config)
        if self._loop is None or not self._started or self._stopping: raise RuntimeError("runtime_unavailable")
        future = asyncio.run_coroutine_threadsafe(refresh(), self._loop)
        try: return future.result(timeout=25)
        except BaseException: future.cancel(); raise

    def apply_hardware_controller(self, config: RuntimeConfig) -> None:
        """Hand validated connection changes to the one running controller service."""
        if self._controller is None:
            raise RuntimeError("Hardware controller service is not configured")
        loop = self._loop
        if loop is None or not self._started or self._stopping:
            raise RuntimeError("Hardware controller service is not running")
        try:
            caller_loop = asyncio.get_running_loop()
        except RuntimeError:
            caller_loop = None
        if caller_loop is loop:
            raise RuntimeError("Hardware controller reload must use the lifecycle thread")
        future = asyncio.run_coroutine_threadsafe(self._controller.reconfigure(
            enabled=config.hardware_controller_enabled,
            device=config.hardware_controller_serial_device,
            baud_rate=config.hardware_controller_serial_baud_rate,
            serial_dtr=config.hardware_controller_serial_dtr,
            serial_rts=config.hardware_controller_serial_rts,
            reconnect_delay_seconds=config.hardware_controller_reconnect_delay_seconds,
            heartbeat_interval_seconds=config.hardware_controller_heartbeat_interval_seconds,
            heartbeat_timeout_seconds=config.hardware_controller_heartbeat_timeout_seconds,
        ), loop)
        future.result()

    def sensor_status(self) -> dict:
        """Read-only application boundary, safe for the lifecycle thread."""
        state = {"environmental": self._sensor_service.snapshot()} if self._sensor_service is not None else {}
        if self._air_quality_service is not None:
            air = self._air_quality_service.snapshot()
            values = air.get("measurements") or {}
            state["ens160"] = {**air, "measurements": {key: values.get(key) for key in ("eco2_ppm", "tvoc_ppb", "aqi_uba")},
                               "aqi_scale": "uba_1_to_5"}
            aht_fields = {"temperature_c": "aht21_temperature_c",
                          "humidity_percent": "aht21_humidity_percent"}
            usable = air.get("measurement_usable") or {}
            fresh = air.get("measurement_fresh") or {}
            ages = air.get("measurement_age_seconds") or {}
            aht_usable = {field: bool(usable.get(source)) for field, source in aht_fields.items()}
            aht_values = {field: values.get(source) for field, source in aht_fields.items()}
            aht_has_history = any(value is not None for value in aht_values.values())
            state["aht21"] = {
                "status": "available" if any(aht_usable.values()) else "stale" if aht_has_history else "unavailable",
                "available": any(aht_usable.values()), "measurements": aht_values,
                "measurement_usable": aht_usable,
                "measurement_fresh": {field: bool(fresh.get(source)) for field, source in aht_fields.items()},
                "measurement_age_seconds": {field: ages.get(source) for field, source in aht_fields.items()},
                "source": "controller",
            }
        if self._imu_service is not None:
            state["imu"] = self._imu_service.snapshot()
        if self._led_ring_controller is not None:
            state["led_ring"] = self._led_ring_controller.snapshot()
        if self._environmental_interpreter is not None:
            state["environmental_behavior"] = {"state": self._environmental_interpreter.state.value,
                                                "reason": self._environmental_interpreter.reason,
                                                "temperature_overlay": self._environmental_interpreter.temperature_overlay.value,
                                                "air_quality_overlay": self._environmental_interpreter.air_quality_overlay.value}
        return state

    def controller_status(self) -> dict:
        return self._controller.status() if self._controller is not None else {"state": "disabled", "configured_device": None,
                                                                                "active_device": None, "protocol": None,
                                                                                "last_activity": None, "last_heartbeat": None, "capabilities": None,
                                                                                "active_capabilities": None,
                                                                                "session_generation": 0}

    def led_status(self) -> dict:
        status = self._semantic_led.status() if self._semantic_led is not None else {"active_intent": None, "winning_source": None, "resolved_animation": None}
        status["available"] = bool(self._controller and self._controller.led_output_available())
        status["effective_skin_palette"] = dict(self._semantic_led_palette_metadata)
        return status

    def apply_semantic_led_palette(self, palette: dict) -> None:
        """Queue lifecycle-resolved skin colors on the runtime event loop."""
        colors = dict(palette.get("colors", {})) if isinstance(palette, dict) and palette.get("state") == "configured" else {}
        self._semantic_led_palette_metadata = dict(palette) if isinstance(palette, dict) else {"state": "global", "skin_id": None, "colors": {}}
        self._pending_semantic_led_palette = colors
        if self._semantic_led is None or self._loop is None or self._stopping:
            return
        self._loop.call_soon_threadsafe(lambda: asyncio.create_task(self._semantic_led.set_palette(colors)))

    async def signal_user(self, signal: str) -> dict:
        if self._semantic_led is None: raise RuntimeError("Semantic LED service is unavailable")
        await self._semantic_led.signal_user(signal)
        return self.led_status()

    def controller_serial_ports(self) -> list[dict]:
        return ControllerService.serial_ports()

    def controller_recent_messages(self) -> list[dict]:
        return self._controller.recent_messages() if self._controller is not None else []

    def clear_controller_recent_messages(self) -> None:
        if self._controller is not None:
            self._controller.clear_recent_messages()

    def application_status(self) -> dict:
        """Read-only semantic status boundary for local adapters.

        This snapshots existing in-memory application state only. It never
        opens a device or invokes a provider, so web/API polling cannot affect
        the render loop or sensor workers.
        """
        def plain(value):
            if is_dataclass(value):
                return {key: plain(item) for key, item in asdict(value).items()}
            if hasattr(value, "value"):
                return value.value
            if isinstance(value, dict):
                return {key: plain(item) for key, item in value.items()}
            return value
        sensors = self.sensor_status()
        object_awareness = self.object_awareness_status()
        return {
            "robot": {"state": self.core.state.value, "running": self.core.is_running},
            "visual": plain(self._behavior_engine.face_state),
            "backgrounds": self._eye_render_loop.background_status(),
            "active_visual_source": self._behavior_engine.base_visual_source,
            "environment": sensors.get("environmental", {"status": "unavailable", "available": False}),
            "motion": sensors.get("imu", {"status": "unavailable", "available": False}),
            "controller": self.controller_status(),
            "semantic_led": self.led_status(),
            "startup": self._startup.document(),
            "touch": self.touch_status(),
            "voice": self.voice_status(),
            "interaction": self.interaction_status(),
            "tts": dict(self._tts_status),
            "speech": {
                "stt": {"enabled": self._stt_enabled, "configured_provider": self._config.voice_stt_provider if self._config else None,
                        "active_provider": getattr(getattr(self._voice_session, "_stt", None), "name", None),
                        "available": bool(self._voice_session and self._voice_session.status().get("stt_available")),
                        "last_activation_error": None},
                "tts": {"enabled": self._tts_enabled, "configured_provider": self._config.tts_provider if self._config else None,
                        "active_provider": getattr(self._tts_provider, "name", None),
                        "available": bool(self._tts_enabled and self._tts_provider and self._audio_output),
                        "last_activation_error": None},
                "audio_output": {"configured_provider": self._config.tts_audio_output_player if self._config else None,
                                 "active_provider": getattr(self._audio_output, "name", None),
                                 "configured_device": self._config.tts_audio_output_device if self._config else None,
                                 "active_device": getattr(self._audio_output, "device", None),
                                 "available": self._audio_output is not None, "last_activation_error": None},
            },
            "object_awareness": object_awareness,
        }

    def object_awareness_status(self) -> dict:
        """Return a non-invasive, sanitized object-recognition health view."""
        configured = bool(self._config and self._config.object_awareness_enabled)
        coordinator = self._object_awareness
        if not configured:
            return {"state": "disabled", "enabled": False, "model": "not_configured",
                    "backend": None, "reason": None}
        if coordinator is None:
            return {"state": "unavailable", "enabled": False, "model": "unavailable",
                    "backend": None, "reason": "Vision is unavailable."}
        detail = coordinator.status()
        if detail["closed"]:
            return {"state": "unavailable", "enabled": False, "model": "unavailable",
                    "backend": "OpenCV DNN / NanoDet", "reason": "Object Recognition is stopping."}
        return {"state": "busy" if detail["busy"] else "ready", "enabled": True,
                "model": "initialized" if detail["detector_initialized"] else "configured",
                "backend": "OpenCV DNN / NanoDet", "reason": detail["last_error"]}

    def apply_object_awareness(self, config: RuntimeConfig) -> None:
        """Apply only Object Recognition enablement from the lifecycle thread."""
        loop = self._loop
        if loop is None or not self._started or self._stopping:
            raise RuntimeError("PHOS runtime is not ready for Object Recognition changes")
        try:
            caller_loop = asyncio.get_running_loop()
        except RuntimeError:
            caller_loop = None
        if caller_loop is loop:
            raise RuntimeError("Object Recognition changes must use the lifecycle thread")
        started = time.monotonic()
        logger.info("Object Awareness lifecycle apply entered")
        future = asyncio.run_coroutine_threadsafe(self._apply_object_awareness(config), loop)
        try:
            future.result()
        except Exception:
            logger.warning("Object Awareness lifecycle apply failed duration_seconds=%.3f",
                           time.monotonic() - started)
            raise
        logger.info("Object Awareness lifecycle apply completed duration_seconds=%.3f",
                    time.monotonic() - started)

    def _new_object_awareness(self, config: RuntimeConfig) -> ObjectAwarenessCoordinator:
        if self._vision_pipeline is None:
            raise RuntimeError("Vision is unavailable")
        model_path = config.resolve_path(config.object_awareness_model_path)
        return ObjectAwarenessCoordinator(
            self._vision_pipeline,
            lambda: NanoDetDetector(model_path, confidence=config.object_awareness_confidence,
                                    max_detections=config.object_awareness_max_detections),
            timeout_seconds=config.object_awareness_timeout_seconds,
        )

    def _updated_object_awareness_config(self, config: RuntimeConfig, *, enabled_only: bool) -> RuntimeConfig:
        """Update the in-memory config without invoking RuntimeConfig.__init__.

        RuntimeConfig has a compatibility constructor that loads the default
        repository.  ``dataclasses.replace`` therefore is not safe for live
        runtime updates: it can resolve a deployment-default path rather than
        the active configuration already owned by this runtime.
        """
        names = ("object_awareness_enabled",) if enabled_only else (
            "object_awareness_enabled", "object_awareness_model_path",
            "object_awareness_confidence", "object_awareness_max_detections",
            "object_awareness_timeout_seconds",
        )
        return RuntimeConfig.from_dict(
            self._config.to_dict(), base_dir=self._config._base_dir,
            overrides={name: getattr(config, name) for name in names},
        )

    async def _apply_object_awareness(self, config: RuntimeConfig) -> None:
        task = asyncio.current_task()
        self._object_awareness_tasks.add(task)
        try:
            async with self._object_awareness_lock:
                if self._stopping or not self._started:
                    raise RuntimeError("PHOS runtime is stopping")
                if config.object_awareness_enabled:
                    if self._object_awareness is None:
                        started = time.monotonic()
                        candidate = self._new_object_awareness(config)
                        # The coordinator deliberately initializes NanoDet on
                        # the first authorized on-demand observation. Keeping
                        # model loading out of this lifecycle transaction makes
                        # enablement bounded and matches the documented lazy
                        # model-loading contract.
                        if self._stopping:
                            await candidate.close()
                            raise RuntimeError("PHOS runtime is stopping")
                        self._object_awareness = candidate
                        logger.info("Object Awareness coordinator published model_initialization=deferred duration_seconds=%.3f",
                                    time.monotonic() - started)
                    self._config = self._updated_object_awareness_config(config, enabled_only=False)
                    return
                previous = self._object_awareness
                # Withdraw first so concurrent MCP calls cannot begin new work.
                self._object_awareness = None
                self._config = self._updated_object_awareness_config(config, enabled_only=True)
                if previous is not None:
                    await previous.close()
        finally:
            self._object_awareness_tasks.discard(task)

    def touch_status(self) -> dict:
        """Read-only completed-gesture state for application adapters."""
        return self._touch_status.document()

    def register_started_callback(self, callback: Callable[[], None]) -> None:
        """Call ``callback`` after the runtime command loop is usable."""
        if not callable(callback):
            raise TypeError("Runtime startup callback must be callable")
        self._started_callbacks.append(callback)

    def voice_status(self) -> dict:
        return self._voice_session.status() if self._voice_session else {"enabled": False, "state": "idle", "listening": False, "speech_detected": False, "stt_provider": None, "stt_available": False, "last_transcript": None, "last_confidence": None, "language": None, "last_transcription_at": None, "last_transcription_duration_ms": None, "last_error": None}

    def interaction_status(self) -> dict:
        if self._interaction_coordinator is not None:
            return self._interaction_coordinator.status()
        return {"enabled": False, "execution_enabled": False, "response_tts_enabled": False, "configured_resolver": None, "active_resolver": None,
                "available": False, "default_language": None, "supported_languages": [],
                "last_resolution": {"status": None, "intent": None, "source_language": None},
                "last_execution": {"status": None, "intent": None, "command": None, "source_language": None},
                "last_outcome": {"status": None, "intent": None, "source_language": None},
                "last_response": {"status": None, "intent": None, "language": None, "text": None},
                "last_speech": {"status": None, "intent": None, "language": None},
                "unavailable_reason": "unconfigured"}

    async def start_listening(self):
        if self._voice_session is None: raise RuntimeError("Voice is unavailable")
        if not self._stt_enabled: raise RuntimeError("Voice is disabled")
        return await self._voice_session.start()

    async def stop_listening(self, *, cancelled=False):
        return self.voice_status() if self._voice_session is None else await self._voice_session.stop(cancelled=cancelled)

    async def speak(self, text: str, *, request_id: int | None = None) -> None:
        """Serialize local synthesis/playback through the semantic state boundary."""
        if not getattr(self, "_tts_enabled", True) or self._tts_provider is None or self._audio_output is None:
            raise TTSUnavailableError("Text-to-speech is currently unavailable.")
        if self._tts_lock.locked():
            raise TTSBusyError("PHOS is already speaking.")
        async with self._tts_lock:
            provider, audio_output = self._tts_provider, self._audio_output
            audio = None
            total_started = time.monotonic()
            token = speech_request_id.set(request_id)
            try:
                try:
                    await self.core.transition_to(RobotState.SPEAKING, reason="tts")
                    synthesis_started = time.monotonic()
                    speech_log("synthesis_start")
                    audio = await asyncio.to_thread(provider.synthesize, text)
                    speech_log("synthesis_complete", duration_ms=round((time.monotonic() - synthesis_started) * 1000))
                    logger.debug("PHOS SPEECH: audio_output provider=%s retain_final_wav=%s",
                                getattr(audio_output, "name", "unknown"),
                                str(bool(getattr(audio_output, "debug_retain_final_wav", False))).lower())
                    await asyncio.to_thread(audio_output.play, audio)
                    speech_log("total_complete", duration_ms=round((time.monotonic() - total_started) * 1000))
                except TTSProviderError:
                    # The provider has already emitted its one sanitized warning.
                    # This is an expected remote-service outcome, not a runtime fault.
                    raise
                except Exception:
                    logger.exception("TTS provider/runtime error")
                    raise
                finally:
                    if audio is not None:
                        audio.path.unlink(missing_ok=True)
                    if self.core.state is RobotState.SPEAKING:
                        await self.core.transition_to(RobotState.IDLE, reason="tts_completed")
            finally:
                speech_request_id.reset(token)

    async def accept_speech(self, text: str) -> None:
        """Atomically accept one utterance without waiting for playback.

        This runs on the runtime event loop, so checking and assigning the task
        cannot race with another application-service request.
        """
        if not getattr(self, "_tts_enabled", True) or self._tts_provider is None or self._audio_output is None:
            raise TTSUnavailableError("Text-to-speech is currently unavailable.")
        if self._speech_task is not None and not self._speech_task.done():
            raise TTSBusyError("PHOS is already speaking.")
        self._next_speech_request_id += 1
        request_id = self._next_speech_request_id
        task = asyncio.create_task(self.speak(text, request_id=request_id), name=f"phos-speech-{request_id}")
        self._speech_task = task
        task.add_done_callback(lambda completed: self._speech_finished(completed, request_id))
        logger.debug("PHOS SPEECH[%s]: accepted", request_id)

    def replace_stt_provider(self, provider) -> None:
        if provider is None or not callable(getattr(provider, "available", None)):
            raise ValueError("Invalid STT provider candidate.")
        if self._voice_session is None: raise RuntimeError("Voice is unavailable")
        self._voice_session.replace_stt_provider(provider)

    def replace_tts_provider(self, provider) -> None:
        if provider is None or not callable(getattr(provider, "synthesize", None)):
            raise TTSConfigurationError("Invalid TTS provider candidate.")
        self._tts_provider = provider

    def replace_audio_output(self, output, *, config: RuntimeConfig | None = None) -> None:
        if output is None or not callable(getattr(output, "play", None)):
            raise TTSConfigurationError("Invalid audio output candidate.")
        self._audio_output = output
        if config is not None:
            self._config = config

    def set_stt_enabled(self, enabled: bool) -> None:
        self._stt_enabled = bool(enabled)
        if self._voice_session is not None: self._voice_session.set_enabled(enabled)

    def set_tts_enabled(self, enabled: bool) -> None:
        self._tts_enabled = bool(enabled)

    def _speech_finished(self, task: asyncio.Task, request_id: int) -> None:
        if self._speech_task is task:
            self._speech_task = None
        if task.cancelled():
            logger.debug("PHOS SPEECH[%s]: task_cleanup cancelled", request_id)
            return
        try:
            task.result()
        except Exception as error:
            logger.error("PHOS SPEECH[%s]: task_cleanup failed exception_type=%s", request_id, type(error).__name__)
        else:
            logger.debug("PHOS SPEECH[%s]: task_cleanup complete", request_id)

    def apply_imu_motion(self, config: RuntimeConfig) -> None:
        """Apply validated interpretation settings without reopening the IMU."""
        if self._imu_service is None:
            raise RuntimeError("IMU service is not configured")
        self._imu_service.configure_motion(_motion_settings(config))

    def apply_camera_preview(self, config: RuntimeConfig) -> None:
        """Apply from the lifecycle thread and acknowledge runtime acceptance."""
        # Reject an explicitly selected Pi-only provider before dispatching to
        # the runtime loop. Also reject a missing optional workstation SDK
        # before any camera lifecycle operation begins.
        if config.camera_preview_enabled and self._config is not None:
            require_camera_provider_dependencies(self._config.camera_provider)
        loop = self._loop
        if loop is None or not self._started or self._stopping:
            raise RuntimeError("PHOS runtime is not ready for preview reload")
        try:
            caller_loop = asyncio.get_running_loop()
        except RuntimeError:
            caller_loop = None
        if caller_loop is loop:
            raise RuntimeError("Preview reload must use the lifecycle thread")
        future = asyncio.run_coroutine_threadsafe(self._apply_camera_preview(config), loop)
        # A camera backend can stall despite running on its own worker. Bound
        # this synchronous lifecycle bridge below the Web/API request deadline;
        # cancellation makes the runtime coroutine roll back and stop the
        # provider rather than leaving the caller waiting on an in-flight task.
        try:
            future.result(timeout=CAMERA_PREVIEW_APPLY_TIMEOUT_SECONDS)
        except TimeoutError as error:
            future.cancel()
            raise RuntimeError(
                "Camera Preview activation timed out. PHOS remains available; check camera support and permissions."
            ) from error

    async def _apply_camera_preview(self, config):
        task = asyncio.current_task()
        self._preview_tasks.add(task)
        try:
            async with self._vision_lock:
                if self._stopping or not self._started:
                    raise RuntimeError("PHOS runtime is stopping")
                names = ("camera_preview_enabled", "camera_preview_position", "camera_preview_scale",
                         "camera_preview_max_fps", "camera_preview_show_face_box",
                         "camera_preview_show_expression", "camera_preview_show_confidence")
                previous = self._config
                updated = RuntimeConfig.from_dict(previous.to_dict(), base_dir=previous._base_dir,
                    overrides={name: getattr(config, name) for name in names})
                # Validate the effective configuration, retaining pending restart fields.
                self._config = updated
                try:
                    await self._reconcile_vision_preview()
                    self._eye_render_loop.request_preview_settings(_preview_settings(updated))
                except BaseException:
                    self._config = previous
                    if self._vision_pipeline is not None:
                        self._vision_pipeline.configure_preview(previous.camera_preview_enabled)
                    raise
        finally:
            self._preview_tasks.discard(task)

    async def _supervise_vision(self):
        while True:
            if not self._vision_started or self._vision_pipeline is None:
                if self._vision_changed is None:
                    return
                await self._vision_changed.wait()
                self._vision_changed.clear()
                continue
            wait_task = asyncio.create_task(self._vision_pipeline.wait())
            change_task = asyncio.create_task(self._vision_changed.wait())
            try:
                done, _ = await asyncio.wait((wait_task, change_task), return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in (wait_task, change_task):
                    if not task.done():
                        task.cancel()
                await asyncio.gather(wait_task, change_task, return_exceptions=True)
            if change_task in done:
                self._vision_changed.clear()
                if not self._vision_started:
                    try:
                        await wait_task
                    except asyncio.CancelledError:
                        pass
                    continue
            if wait_task in done:
                try:
                    wait_task.result()
                    if self._vision_started:
                        raise RuntimeError("Vision pipeline stopped unexpectedly.")
                except CameraProviderUnavailable as error:
                    # Camera loss is an optional-provider failure. Keep the
                    # application services alive and expose the degraded state.
                    self._vision_started = False
                    self._vision_changed.set()
                    self._startup.set("vision", StartupState.DEGRADED, str(error))
                    try:
                        await self._vision_pipeline.stop()
                    except Exception:
                        logger.exception("Vision cleanup failed after camera loss")
                    logger.warning("PHOS Vision became unavailable: %s", error)
                    continue
                except asyncio.CancelledError:
                    if self._vision_started:
                        raise RuntimeError("Vision pipeline was cancelled unexpectedly.")

    async def _reconcile_vision_preview(self) -> None:
        if self._vision_pipeline is None or self._config is None:
            return
        configure_preview = getattr(self._vision_pipeline, "configure_preview", None)
        if configure_preview is not None:
            configure_preview(self._config.camera_preview_enabled)
        wanted = self._config.vision_enabled or self._vision_forced
        if wanted and not self._vision_started:
            self._vision_started = True
            try:
                await self._vision_pipeline.start()
                self._startup.set("vision", StartupState.READY)
                logger.info("PHOS vision pipeline started for camera preview")
                if self._config.camera_preview_enabled and isinstance(
                        getattr(self._eye_render_loop, "_display", None), MemoryEyeDisplay):
                    logger.warning(
                        "Camera Preview is enabled but the selected display backend is memory; "
                        "camera capture can run, but no visible preview can be rendered."
                    )
            except CameraProviderUnavailable as error:
                # Camera ownership may already have been acquired before failure.
                try:
                    await self._vision_pipeline.stop()
                except Exception:
                    logger.exception("Vision cleanup failed after camera initialization failure")
                self._vision_started = False
                self._startup.set("vision", StartupState.DEGRADED, str(error))
                raise
            except BaseException:
                # Preserve cancellation and programming-error behavior.
                try:
                    await self._vision_pipeline.stop()
                finally:
                    self._vision_started = False
                raise
            finally:
                self._vision_changed.set()
        elif not wanted and self._vision_started:
            # Tell the supervisor before awaiting stop, which completes wait().
            self._vision_started = False
            self._vision_changed.set()
            try:
                await self._vision_pipeline.stop()
            except BaseException:
                # Retain ownership so final shutdown retries cleanup.
                self._vision_started = True
                self._vision_changed.set()
                raise
            self._startup.set("vision", StartupState.UNAVAILABLE, "optional vision disabled")
            logger.info("PHOS vision pipeline stopped after preview was disabled")

    async def start(self) -> None:
        if self._started:
            raise RuntimeError("PHOS runtime is already running.")
        self._unsubscribers = [self.core.events.subscribe(STATE_CHANGED, self._log_state_transition)]
        if self._physical_observation_handler is not None:
            self._unsubscribers.append(self.core.events.subscribe(PHYSICAL_OBSERVATION,
                                                                 self._physical_observation_handler))
        self._stopping = False
        self._loop = asyncio.get_running_loop()
        if self._semantic_led is not None and self._pending_semantic_led_palette is not None:
            await self._semantic_led.set_palette(self._pending_semantic_led_palette)
        self._vision_changed = asyncio.Event()
        splash = self._config.resolve_startup_splash_image() if self._config else None
        sound = self._config.resolve_startup_ready_sound() if self._config else None
        splash_configured = (self._config.startup_splash_image if self._config and self._config.startup_splash_image is not None
                             else "package:robot.assets/images/neon_phos_logo-startup-800x600.png")
        sound_configured = (self._config.startup_ready_sound_file if self._config and self._config.startup_ready_sound_file is not None
                            else "package:robot.assets/audio/phos-startup.wav")
        player = self._config.startup_ready_sound_player if self._config else None
        player_resolved = shutil.which(player) if player else None
        logger.debug(
            "PHOS STARTUP ASSETS: splash.configured=%s splash.resolved=%s splash.exists=%s splash.readable=%s; "
            "sound.configured=%s sound.resolved=%s sound.exists=%s sound.readable=%s sound.player=%s sound.player_resolved=%s sound.device=%s",
            splash_configured, splash,
            bool(splash and splash.is_file()), bool(splash and splash.is_file() and os.access(splash, os.R_OK)),
            sound_configured, sound,
            bool(sound and sound.is_file()), bool(sound and sound.is_file() and os.access(sound, os.R_OK)),
            player, player_resolved, self._config.startup_ready_sound_device if self._config else None,
        )
        self._startup.begin("display", required=True)
        self._startup.begin("core", required=True)
        self._startup.begin("vision")
        self._startup.begin("sensors")
        self._startup.begin("led_ring")
        try:
            await self.core.start()
            self._startup.set("display", StartupState.READY)
            self._startup.set("core", StartupState.READY)
            if self._sensor_service is not None:
                await self._sensor_service.start()
            self._startup.set("sensors", StartupState.READY if self._config and (self._config.environmental_enabled or self._config.ens160_enabled or self._config.imu_enabled) else StartupState.UNAVAILABLE, "optional sensors disabled" if self._config and not (self._config.environmental_enabled or self._config.ens160_enabled or self._config.imu_enabled) else None)
            if self._air_quality_service is not None:
                await self._air_quality_service.start()
            if self._imu_service is not None:
                await self._imu_service.start()
            if self._led_ring_controller is not None:
                self._led_ring_controller.start()
            self._startup.set("led_ring", StartupState.READY if self._config and self._config.led_ring_enabled else StartupState.UNAVAILABLE, "optional LED ring disabled" if self._config and not self._config.led_ring_enabled else None)
            logger.info("PHOS core, behavior engine, and renderer started")
            if self._vision_pipeline is not None and self._config is not None and (self._config.vision_enabled or self._vision_forced):
                # Stop must also release a partially started camera/pipeline.
                self._vision_started = True
                try:
                    await self._vision_pipeline.start()
                except CameraProviderUnavailable as error:
                    try:
                        await self._vision_pipeline.stop()
                    except Exception:
                        logger.exception("Vision cleanup failed after startup camera failure")
                    self._vision_started = False
                    self._startup.set("vision", StartupState.DEGRADED, str(error))
                    self._vision_changed.set()
                    logger.warning("PHOS started with Vision unavailable: %s", error)
                else:
                    logger.info("PHOS vision pipeline and camera started")
                    self._startup.set("vision", StartupState.READY)
            else:
                self._startup.set("vision", StartupState.UNAVAILABLE, "optional vision disabled")
            self._started = True
            for callback in tuple(self._started_callbacks):
                callback()
            self._sensor_freshness_task = asyncio.create_task(
                self._monitor_sensor_freshness(), name="sensor-freshness-monitor")
            logger.info("STARTUP: %s", self._startup.overall_state.value)
            self._play_ready_sound()
            logger.info("PHOS runtime started")
        except asyncio.CancelledError:
            await self.stop()
            raise
        except Exception:
            self._startup.set("core", StartupState.FAILED, "runtime startup failure")
            logger.exception("PHOS runtime failed during startup")
            await self._transition_to_error("runtime startup failure")
            await self.stop()
            raise

    def _play_ready_sound(self) -> None:
        if self._ready_sound_played or self._config is None:
            return
        logger.debug("STARTUP SOUND: enabled=%s configured_path=%s device=%s", self._config.startup_ready_sound_enabled, self._config.startup_ready_sound_file, self._config.startup_ready_sound_device)
        if not self._config.startup_ready_sound_enabled:
            return
        sound = self._config.resolve_startup_ready_sound()
        logger.debug("STARTUP SOUND: resolved_path=%s exists=%s readable=%s", sound, bool(sound and sound.is_file()), bool(sound and sound.is_file() and os.access(sound, os.R_OK)))
        if not sound.is_file() or not os.access(sound, os.R_OK):
            logger.warning("STARTUP SOUND FAILED: reason=file_not_found path=%s", sound)
            return
        command = [self._config.startup_ready_sound_player, "-q"]
        player = shutil.which(command[0])
        logger.debug("STARTUP SOUND PLAYER: configured=%s resolved=%s", command[0], player)
        if player is None:
            logger.warning("STARTUP SOUND FAILED: reason=player_not_found player=%s", command[0])
            return
        command[0] = player
        if self._config.startup_ready_sound_device is not None:
            command.extend(("-D", self._config.startup_ready_sound_device))
        command.append(str(sound))
        logger.debug("STARTUP SOUND COMMAND: %r", command)
        try:
            logger.debug("READY SOUND: playback_started")
            result = subprocess.run(command, capture_output=True, text=True, check=False)
            logger.debug("STARTUP SOUND RESULT: returncode=%s stdout=%s stderr=%s", result.returncode, result.stdout.strip(), result.stderr.strip())
            if result.returncode:
                logger.warning("READY SOUND: playback_failed")
                return
            self._ready_sound_played = True
            logger.debug("READY SOUND: playback_success")
        except OSError as error:
            logger.warning("READY SOUND: playback_failed reason=%s", error)

    async def run(self, stop_event: asyncio.Event) -> None:
        """Run until requested to stop or a supervised subsystem fails."""
        await self.start()
        stop_task = asyncio.create_task(stop_event.wait(), name="runtime-stop-request")
        supervisors = [
            asyncio.create_task(self._behavior_engine.wait(), name="behavior-engine-supervisor"),
            asyncio.create_task(self._eye_render_loop.wait(), name="eye-render-supervisor"),
        ]
        if self._vision_pipeline is not None:
            supervisors.append(asyncio.create_task(self._supervise_vision(), name="vision-supervisor"))
        try:
            done, _pending = await asyncio.wait([stop_task, *supervisors], return_when=asyncio.FIRST_COMPLETED)
            if stop_task not in done:
                failed = next(task for task in done if task in supervisors)
                try:
                    failed.result()
                    raise RuntimeError("A PHOS subsystem stopped unexpectedly.")
                except asyncio.CancelledError:
                    raise RuntimeError("A PHOS subsystem was cancelled unexpectedly.")
                except Exception as error:
                    logger.exception("PHOS subsystem failed", exc_info=error)
                    await self._transition_to_error(type(error).__name__)
                    # The failure is represented by Core's ERROR state and
                    # clean shutdown below; callers must not receive a second
                    # exception while the failing subsystem is being released.
                    return
        finally:
            for task in [stop_task, *supervisors]:
                if not task.done():
                    task.cancel()
            await asyncio.gather(stop_task, *supervisors, return_exceptions=True)
            await self.stop()

    async def stop(self) -> None:
        self._stopping = True
        # Wait for the current MQTT registry mutation before Core drains tasks
        # and behaviors. New reconciliations observe _stopping and are rejected.
        async with self._mqtt_reconcile_lock:
            for provider in self._mqtt_providers:
                provider.retire()
        async with self._esphome_reconcile_lock:
            for provider in self._esphome_providers:
                provider.retire()
        freshness_task = self._sensor_freshness_task
        if freshness_task is not None and not freshness_task.done():
            freshness_task.cancel()
            await asyncio.gather(freshness_task, return_exceptions=True)
        self._sensor_freshness_task = None
        if self._interaction_coordinator is not None:
            self._interaction_coordinator.close()
        if self._voice_session is not None and self._voice_session.status().get("listening"):
            await self._voice_session.stop(cancelled=True)
        speech_task = self._speech_task
        if speech_task is not None and not speech_task.done():
            speech_task.cancel()
            await asyncio.gather(speech_task, return_exceptions=True)
        self._speech_task = None
        tasks = tuple(self._preview_tasks)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        object_tasks = tuple(task for task in self._object_awareness_tasks if task is not asyncio.current_task())
        for task in object_tasks:
            task.cancel()
        await asyncio.gather(*object_tasks, return_exceptions=True)
        self._loop = None
        if self._led_ring_controller is not None:
            self._led_ring_controller.stop()
        if self._air_quality_service is not None:
            await self._air_quality_service.stop()
        if self._imu_service is not None:
            await self._imu_service.stop()
        if self._sensor_service is not None:
            await self._sensor_service.stop()
        if self._object_awareness is not None:
            try:
                await self._object_awareness.close()
            except Exception:
                logger.exception("PHOS object-awareness shutdown failed")
            self._object_awareness = None
        if self._vision_started and self._vision_pipeline is not None:
            try:
                await self._vision_pipeline.stop()
            except Exception:
                logger.exception("PHOS vision shutdown failed")
            self._vision_started = False
            logger.info("PHOS vision pipeline stopped")
        if self.core.is_running:
            try:
                await self.core.stop()
            except Exception:
                logger.exception("PHOS core shutdown failed")
            logger.info("PHOS core, renderer, and behavior engine stopped")
        # The render loop reads the lease manager at frame cadence.  Close it
        # only after Core has stopped that loop, so shutdown cannot turn a
        # final frame into a presentation exception.
        if self._agent_visual_state is not None:
            self._agent_visual_state.shutdown()
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers = []
        history = getattr(self, "_temporal_history", None)
        if history is not None:
            history.close()
        self._started = False
        logger.info("PHOS runtime stopped")

    async def _transition_to_error(self, reason: str) -> None:
        if self.core.is_running and self.core.state is not RobotState.ERROR:
            try:
                await self.core.transition_to(RobotState.ERROR, reason=reason)
            except Exception:
                logger.exception("Could not transition PHOS core to ERROR")

    @staticmethod
    def _log_state_transition(event: Event) -> None:
        logger.info("PHOS state changed to %s", event.data.get("current"))


def build_runtime(
    *,
    config: Optional[RuntimeConfig] = None,
    eye_display: Optional[EyeDisplay] = None,
    vision_pipeline: Optional[VisionPipeline] = None,
    vision_factory: Optional[Callable[[EventBus], VisionPipeline]] = None,
    sensor_provider_factory: Optional[Callable[[], EnvironmentalSensorProvider]] = None,
    air_quality_provider_factory: Optional[Callable[[], AirQualitySensorProvider]] = None,
    imu_provider_factory: Optional[Callable[[], IMUSensorProvider]] = None,
    led_ring_provider_factory: Optional[Callable[[LEDRingSettings], LEDRingProvider]] = None,
    secrets_service: Optional[SecretsService] = None,
    agent_visual_state: Optional[AgentVisualStateLeaseManager] = None,
) -> PhosRuntime:
    """Compose a runtime; tests may inject Vision, display and sensor providers."""
    if vision_pipeline is not None and vision_factory is not None:
        raise ValueError("Provide either vision_pipeline or vision_factory, not both.")
    config = RuntimeConfig.from_file() if config is None else config
    config.validate()
    config.validate_paths()
    core = RobotCore()
    agent_visual_state = agent_visual_state or AgentVisualStateLeaseManager()
    temporal_history = TemporalHistoryService()
    def record_history(metric, value, unit, source):
        try:
            temporal_history.record_measurement(metric, value, unit, source=source)
        except Exception:
            logger.warning("PHOS HISTORY: measurement was not retained", exc_info=True)
    behavior_engine = BehaviorEngine(
        core.events, blink_interval=config.blink_interval_seconds,
        gaze_interval=config.gaze_interval_seconds, face_gaze_smoothing=config.face_gaze_smoothing,
        reaction_decay_per_second=config.reaction_decay_per_second,
        imu_reaction_strength=config.imu_reaction_strength, imu_tilt_gaze_strength=config.imu_tilt_gaze_strength,
        imu_tilt_eye_asymmetry_strength=config.imu_tilt_eye_asymmetry_strength,
        imu_shake_reaction_strength=config.imu_shake_reaction_strength,
        imu_impact_reaction_strength=config.imu_impact_reaction_strength,
        imu_shake_reaction_duration_seconds=config.imu_shake_reaction_duration_seconds,
        imu_impact_reaction_duration_seconds=config.imu_impact_reaction_duration_seconds,
        imu_reaction_cooldown_seconds=config.imu_reaction_cooldown_seconds,
        presence_led_reactions_enabled=config.presence_led_reactions_enabled,
        presence_led_entered_duration_seconds=config.presence_led_entered_duration_ms / 1000,
        presence_led_left_duration_seconds=config.presence_led_left_duration_ms / 1000,
        presence_led_entered_direction=config.presence_led_entered_direction,
        presence_led_left_direction=config.presence_led_left_direction,
        visual_state_supplier=lambda: agent_visual_state.resolve(core.state),
        eye_request_guard=lambda: (
            "core_state" if core.state is not RobotState.IDLE else
            "administrative_overlay" if eye_render_loop.admin_overlay.mode != "hidden" else
            "semantic_overlay" if semantic_overlay.view_state().visible else None),
    )
    behavior_engine.configure_base_visual_source(config.base_visual_source)
    behavior_engine.configure_environment_overlays(config.environment_overlays_enabled)
    presence = PresenceInterpreter(core.events)
    attention = AttentionManager(core.events, lost_hold_seconds=config.attention_lost_hold_ms / 1000)
    vision_holder = {"pipeline": vision_pipeline}
    startup = StartupReadiness()
    async def voice_transition(target, reason):
        if core.state is not target:
            await core.transition_to(target, reason=reason)
    try:
        if config.voice_stt_provider == "cartesia" and secrets_service is None:
            # Cartesia STT and TTS share one account credential. Retain the
            # lazily created service for later live TTS activation as well.
            secrets_service = SecretsService(config.resolve_path(Path(".")) / ".phos-secrets")
        stt_provider = STTProviderFactory.create(config, secrets_service)
    except (STTError, SecretsError) as error:
        logger.warning("PHOS STT: provider=%s unavailable reason=%s", config.voice_stt_provider,
                       "missing_credential" if "credential" in str(error).lower() else "initialization_failed")
        stt_provider = UnavailableSTTProvider(config.voice_stt_provider)
    interaction_resolver = None
    interaction_reason = "disabled" if not config.interaction_enabled else None
    if config.interaction_enabled:
        try:
            interaction_resolver = IntentResolverFactory.create(config)
        except (IntentResolverError, ValueError) as error:
            interaction_reason = "initialization_failed"
            logger.warning("PHOS INTERACTION: resolver=%s unavailable reason=%s",
                           config.interaction_resolver, interaction_reason)
    interaction = InteractionCoordinator(
        core.events, enabled=config.interaction_enabled,
        configured_resolver=config.interaction_resolver,
        default_language=config.interaction_default_language,
        supported_languages=config.interaction_supported_languages,
        resolver=interaction_resolver, unavailable_reason=interaction_reason,
        execution_enabled=config.interaction_execution_enabled,
        response_tts_enabled=config.interaction_response_tts_enabled, router=CommandRouter(),
    )
    voice = VoiceCaptureSession(
        ResamplingAudioCaptureProvider(PyAudioCaptureProvider(config.voice_input_device, config.voice_input_device_index,
            config.voice_capture_sample_rate, config.voice_channels, config.voice_chunk_ms,
            debug_native_wav=config.voice_debug_dump_utterance_wav), config.voice_processing_sample_rate),
        stt_provider, core.events, voice_transition,
        enabled=config.voice_enabled, sample_rate=config.voice_processing_sample_rate, channels=config.voice_channels, chunk_ms=config.voice_chunk_ms,
        speech_start_ms=config.voice_speech_start_ms, silence_end_ms=config.voice_silence_end_ms,
        min_utterance_ms=config.voice_min_utterance_ms, max_utterance_ms=config.voice_max_utterance_ms,
        pre_roll_ms=config.voice_pre_roll_ms, threshold=config.voice_vad_threshold,
        debug_dump_utterance_wav=config.voice_debug_dump_utterance_wav,
        debug_utterance_wav_path=config.resolve_path(config.voice_debug_utterance_wav_path))
    tts_provider = None
    audio_output = None
    tts_status = {"enabled": bool(config.tts_enabled), "configured_provider": config.tts_provider,
                  "available": False, "reason": "disabled" if not config.tts_enabled else "initializing"}
    if config.tts_enabled:
        logger.info("PHOS TTS: provider=%s selected", config.tts_provider)
        try:
            secrets_service = (secrets_service or SecretsService(config.resolve_path(Path(".")) / ".phos-secrets")
                               if config.tts_provider in {"elevenlabs", "cartesia"} else secrets_service)
            tts_provider = TTSProviderFactory.create(config, secrets_service)
            audio_output = AudioOutputProviderFactory.create(config)
            tts_status.update(available=True, reason=None)
        except (TTSError, SecretsError) as error:
            cause = error.__cause__
            reason = "missing_dependency" if isinstance(cause, (ImportError, ModuleNotFoundError)) else "initialization_failed"
            if "credential" in str(error).lower():
                reason = "missing_credential"
            tts_status["reason"] = reason
            logger.warning("PHOS TTS: provider=%s unavailable reason=%s", config.tts_provider, reason)
    def publish_touch(event) -> None:
        runtime = runtime_holder.get("runtime")
        if not config.touch_enabled or runtime is None or not runtime._started:
            return
        if runtime.handle_admin_touch(event):
            return
        if runtime.handle_voice_touch(event):
            return
        payload = {"kind": event.kind.value, "x": event.x, "y": event.y,
                   "normalized_x": event.normalized_x, "normalized_y": event.normalized_y,
                   "duration_ms": event.duration_ms}
        runtime._touch_status = runtime._touch_status.record(event)
        logger.debug("TOUCH EVENT kind=%s x=%s y=%s duration_ms=%s", event.kind.value, event.x, event.y, event.duration_ms)
        asyncio.create_task(core.events.publish(Event(TOUCH_EVENT, payload)))
        asyncio.create_task(core.events.publish(Event(TOUCH_EVENT_NAMES[event.kind.value], payload)))

    controller_sensors = {}
    def accept_controller_sensor(name, value, generation=None):
        # Canonical measurement normalization represents numbers as floats.
        # ENS160 wire values are deliberately integer-only and its established
        # aggregate reading contract retains that constraint.
        if name in {"eco2", "tvoc", "aqi"} and isinstance(value, float) and value.is_integer():
            value = int(value)
        if name in {"temperature", "pressure", "humidity"}:
            if config.environmental_provider == "controller":
                controller_sensors["environmental"].accept_controller_update(name, value)
        if name in {"humidity", "aht21_temperature"} and config.ens160_provider == "controller":
            controller_sensors["air_quality"].accept_controller_update(name, value, generation=generation)
        elif name in {"eco2", "tvoc", "aqi"} and config.ens160_provider == "controller":
            controller_sensors["air_quality"].accept_controller_update(name, value, generation=generation)

    def accept_controller_sensor_status(payload, generation=None):
        if config.ens160_provider == "controller":
            controller_sensors["air_quality"].accept_controller_status(payload, generation=generation)

    def controller_provider_disconnected():
        if config.environmental_provider == "controller":
            controller_sensors["environmental"].mark_external_unavailable()
        if config.ens160_provider == "controller":
            controller_sensors["air_quality"].mark_external_unavailable()
        if config.imu_provider == "controller":
            controller_sensors["imu"].mark_external_unavailable()

    def controller_session_activated(generation):
        if config.ens160_provider == "controller": controller_sensors["air_quality"].activate_controller_generation(generation)
        if config.imu_provider == "controller": controller_sensors["imu"].activate_controller_generation(generation)

    def controller_session_retired(generation):
        if config.ens160_provider == "controller": controller_sensors["air_quality"].retire_controller_generation(generation)
        if config.imu_provider == "controller": controller_sensors["imu"].retire_controller_generation(generation)

    def accept_controller_imu(message, generation):
        if config.imu_provider != "controller":
            return
        imu = controller_sensors["imu"]
        if message.type == "motion_update":
            states = {"stationary": MotionState.STILL, "moving": MotionState.MOVING,
                      "tilt_left": MotionState.TILT_LEFT, "tilt_right": MotionState.TILT_RIGHT,
                      "tilt_forward": MotionState.TILT_FORWARD, "tilt_backward": MotionState.TILT_BACK,
                      "shake": MotionState.SHAKE, "impact": MotionState.IMPACT}
            imu.accept_controller_motion(states[message.payload["state"]], message.payload["intensity"], generation=generation)
        elif message.type == "orientation_update":
            acceleration, angular = message.payload["acceleration_m_s2"], message.payload["angular_velocity_dps"]
            imu.accept_controller_orientation(IMUReading(acceleration["x"], acceleration["y"], acceleration["z"],
                                                         angular["x"], angular["y"], angular["z"]), generation=generation)

    semantic_led_holder = {}
    def controller_led_capabilities_changed():
        service = semantic_led_holder.get("service")
        if service is not None:
            logger.debug("PHOS SEMANTIC LED: capability callback scheduling reapply")
            asyncio.create_task(service.reapply(reason="controller_capabilities"))

    controller = ControllerService(
        core, enabled=config.hardware_controller_enabled,
        device=config.hardware_controller_serial_device,
        baud_rate=config.hardware_controller_serial_baud_rate,
        serial_dtr=config.hardware_controller_serial_dtr,
        serial_rts=config.hardware_controller_serial_rts,
        reconnect_delay_seconds=config.hardware_controller_reconnect_delay_seconds,
        heartbeat_interval_seconds=config.hardware_controller_heartbeat_interval_seconds,
        heartbeat_timeout_seconds=config.hardware_controller_heartbeat_timeout_seconds,
        touch_sink=publish_touch, sensor_update_sink=accept_controller_sensor, sensor_status_sink=accept_controller_sensor_status,
        session_activated_sink=controller_session_activated, session_retired_sink=controller_session_retired,
        imu_update_sink=accept_controller_imu,
        provider_disconnected_sink=controller_provider_disconnected,
        led_capabilities_sink=controller_led_capabilities_changed,
    )
    semantic_led = SemanticLedService(core.events, controller.set_led_animation,
                                      lambda: behavior_engine.robot_state)
    semantic_led_holder["service"] = semantic_led
    semantic_overlay = SemanticOverlayService(core.events)

    def startup_view() -> dict:
        view = startup.document()
        splash_image = config.resolve_startup_splash_image()
        view["splash"] = {"image": str(splash_image),
                          "title": config.startup_splash_title, "subtitle": config.startup_splash_subtitle}
        return view
    background_resolver = BackgroundResolver(config)
    eye_safe_resolver = EyeSafeResolver(config)
    state_effect_resolver = StateEffectResolver(config)
    eye_render_loop = EyeRenderLoop(
        EyeRenderer(width=config.display_width, height=config.display_height,
                    transition_seconds=config.display_transition_seconds, iris_color=config.iris_color,
                    shape=config.eye_shape),
        eye_display if eye_display is not None else _configured_eye_display(
            config.display_backend, fullscreen=config.fullscreen),
        lambda: behavior_engine.face_state,
        fps=config.display_fps,
        fullscreen=config.fullscreen,
        preview_supplier=lambda: _preview_view(vision_holder["pipeline"]),
        preview_settings=_preview_settings(config),
        startup_supplier=startup_view if config.startup_splash_enabled else None,
        touch_handler=publish_touch,
        touch_settings={"tap_max_duration_ms": config.touch_tap_max_duration_ms, "tap_max_movement_px": config.touch_tap_max_movement_px, "long_press_min_duration_ms": config.touch_long_press_min_duration_ms, "long_press_max_movement_px": config.touch_long_press_max_movement_px, "swipe_min_distance_px": config.touch_swipe_min_distance_px, "swipe_max_vertical_drift_px": config.touch_swipe_max_vertical_drift_px, "swipe_max_duration_ms": config.touch_swipe_max_duration_ms},
        background_resolver=background_resolver,
        robot_state_supplier=lambda: behavior_engine.visual_state,
        state_effect_resolver=state_effect_resolver,
        eye_safe_resolver=eye_safe_resolver,
        transient_overlay_supplier=semantic_overlay.view_state,
        frame_state_supplier=behavior_engine.visual_frame,
        actual_robot_state_supplier=lambda: behavior_engine.robot_state,
    )
    core.add_behavior(presence)
    core.add_behavior(attention)
    core.add_behavior(behavior_engine)
    core.add_behavior(semantic_led)
    core.add_behavior(semantic_overlay)
    native_provider = NativeSerialPhysicalProvider(controller)
    register_physical_provider(core, native_provider)
    mqtt_providers = []
    if config.mqtt_enabled:
        from robot.hardware.mqtt_provider import MqttPhysicalProvider
        from robot.physical import ClockTrustPolicy
        def mqtt_secret_store():
            return secrets_service or SecretsService(config.resolve_path(Path(".")) / ".phos-secrets")
        for broker in config.mqtt_brokers:
            provider = MqttPhysicalProvider(core, broker, secrets_factory=mqtt_secret_store,
                                            base_dir=config.resolve_path(Path(".")))
            mqtt_providers.append(provider)
            policy = ClockTrustPolicy(tuple(broker.get("trusted_clock_domains", ())),
                                      broker.get("max_clock_skew_seconds", 300))
            register_physical_provider(core, provider, clock_policy=policy)
    esphome_providers = []
    if config.esphome_enabled:
        from robot.hardware.esphome_provider import ESPHomeNativeAPIProvider
        def esphome_secret_store():
            return secrets_service or SecretsService(config.resolve_path(Path(".")) / ".phos-secrets")
        for device in config.esphome_devices:
            if not device["enabled"]: continue
            provider = ESPHomeNativeAPIProvider(core, device, secrets_factory=esphome_secret_store)
            esphome_providers.append(provider)
            register_physical_provider(core, provider)
    simulation_providers = []
    if config.simulation_enabled:
        from robot.simulation import SimulationPhysicalProvider
        provider = SimulationPhysicalProvider(config.resolve_path(config.simulation_scenario_file))
        simulation_providers.append(provider)
        register_physical_provider(core, provider)
    # Provider lifecycle may yield during activation. Start rendering after
    # those boundaries so its first frame sees completed Core startup.
    core.add_behavior(eye_render_loop)
    runtime_holder = {}
    environmental_interpreter = EnvironmentalInterpreter(
        _environmental_settings(config),
        sink=lambda state, reason, temperature_overlay, air_quality_overlay: runtime_holder["runtime"].publish_environmental_state(
            state, reason, temperature_overlay, air_quality_overlay),
    )
    injected_vision = vision_pipeline is not None or vision_factory is not None
    resolved_vision = vision_pipeline or (
        vision_factory(core.events) if vision_factory is not None else _build_configured_vision(config, core.events)
    )
    vision_holder["pipeline"] = resolved_vision
    object_awareness = None
    if config.object_awareness_enabled and resolved_vision is not None:
        model_path = config.resolve_path(config.object_awareness_model_path)
        object_awareness = ObjectAwarenessCoordinator(
            resolved_vision,
            lambda: NanoDetDetector(model_path, confidence=config.object_awareness_confidence,
                                    max_detections=config.object_awareness_max_detections),
            timeout_seconds=config.object_awareness_timeout_seconds,
        )
    provider_type = environmental_provider_type(config.environmental_type)
    sensors = EnvironmentalSensorService(
        sensor_provider_factory if sensor_provider_factory is not None else
        lambda: provider_type(address=int(config.environmental_i2c_address, 16)),
        sensor_type=config.environmental_type,
        available_measurements=provider_type.available_measurements,
        enabled=config.environmental_enabled,
        poll_interval_seconds=config.environmental_poll_interval_seconds,
        stale_after_seconds=config.environmental_stale_after_seconds,
        reading_sink=lambda reading, now: (record_history("temperature_c", reading.temperature_c, "c", "environmental"),
                                           record_history("pressure_hpa", reading.pressure_hpa, "hpa", "environmental"),
                                           record_history("humidity_percent", reading.humidity_percent, "%rh", "environmental") if reading.humidity_percent is not None else None,
                                           environmental_interpreter.observe_environmental(reading.temperature_c, now=now)),
        unavailable_sink=lambda status: environmental_interpreter.unavailable(now=time.monotonic(),
            source="environmental", status=status),
        status_sink=lambda: runtime_holder["runtime"].publish_sensor_status(),
        externally_managed=config.environmental_provider == "controller",
    )
    if config.environmental_enabled and config.environmental_provider == "local":
        logger.info("%s enabled: I2C bus 1, address %s, polling every %s seconds",
                    config.environmental_type.upper(), config.environmental_i2c_address, config.environmental_poll_interval_seconds)
    air_quality = AirQualitySensorService(
        air_quality_provider_factory if air_quality_provider_factory is not None else
        lambda: (_ for _ in ()).throw(RuntimeError("ENS160 is controller-backed; local Raspberry Pi I2C is unsupported")),
        enabled=config.ens160_enabled, poll_interval_seconds=config.ens160_poll_interval_seconds,
        stale_after_seconds=config.ens160_stale_after_seconds, compensation_supplier=sensors.compensation,
        reading_sink=lambda reading, now: (record_history("eco2_ppm", reading.eco2_ppm, "ppm", "air_quality"),
            record_history("tvoc_ppb", reading.tvoc_ppb, "ppb", "air_quality"),
            record_history("aqi_uba", reading.aqi_uba, "index", "air_quality") if reading.aqi_uba is not None else None,
            environmental_interpreter.observe_air_quality(reading.eco2_ppm, reading.tvoc_ppb, now=now)
            if all(air_quality.snapshot().get("measurement_usable", {}).get(field, False)
                   for field in ("eco2_ppm", "tvoc_ppb")) else None),
        unavailable_sink=lambda status: environmental_interpreter.unavailable(now=time.monotonic(),
            source="air_quality", status=status),
        status_sink=lambda: runtime_holder["runtime"].publish_sensor_status(),
        externally_managed=config.ens160_provider == "controller",
    )
    if config.ens160_enabled and config.ens160_provider != "controller":
        raise ValueError("ENS160 requires sensors.ens160.provider=controller")
    imu = IMUSensorService(
        imu_provider_factory if imu_provider_factory is not None else
        lambda: MPU6050Provider(address=int(config.imu_i2c_address, 16)),
        enabled=config.imu_enabled, poll_interval_seconds=config.imu_poll_interval_seconds,
        stale_after_seconds=config.imu_stale_after_seconds,
        motion_settings=_motion_settings(config),
        motion_state_sink=lambda state: runtime_holder["runtime"].publish_motion_state(state),
        status_sink=lambda: runtime_holder["runtime"].publish_sensor_status(),
        externally_managed=config.imu_provider == "controller",
    )
    if config.imu_enabled and config.imu_provider == "local":
        logger.info("MPU-6050 enabled: I2C bus 1, address %s, polling every %s seconds",
                    config.imu_i2c_address, config.imu_poll_interval_seconds)
    controller_sensors.update(environmental=sensors, air_quality=air_quality, imu=imu)
    led_ring = LEDRingController(
        _led_settings(config), lambda: behavior_engine.face_state,
        led_ring_provider_factory if led_ring_provider_factory is not None else
        lambda settings: LEDRingSocketProvider(led_count=settings.led_count),
    )
    runtime = PhosRuntime(core, behavior_engine, eye_render_loop, vision_pipeline=resolved_vision,
                       config=config, vision_forced=injected_vision, sensor_service=sensors,
                       air_quality_service=air_quality, imu_service=imu, led_ring_controller=led_ring,
                       presence_interpreter=presence, attention_manager=attention, startup=startup, voice_session=voice,
                       interaction_coordinator=interaction, controller=controller, semantic_led=semantic_led,
                       semantic_overlay=semantic_overlay,
                       agent_visual_state=agent_visual_state,
                       tts_provider=tts_provider, audio_output=audio_output, tts_status=tts_status,
                       object_awareness=object_awareness)
    runtime._temporal_history = temporal_history
    runtime._mqtt_providers = tuple(mqtt_providers)
    runtime._esphome_providers = tuple(esphome_providers)
    runtime._simulation_providers = tuple(simulation_providers)
    runtime._native_provider_id = native_provider.provider_id
    native_quantities = {metric: name for name, (metric, _unit) in NATIVE_MEASUREMENTS.items()}

    def accept_physical_observation(event: Event) -> None:
        observation = event.data["observation"]
        # Existing public snapshots have one canonical native source. Other
        # registered instances must never overwrite it without an explicit
        # source binding in a later configuration milestone.
        if observation.provider_id != native_provider.provider_id:
            return
        if observation.generation != controller.status()["session_generation"]:
            return
        values, generation = observation.values, observation.generation
        if observation.kind is ObservationKind.MEASUREMENT:
            if observation.status is not ObservationStatus.AVAILABLE:
                return
            accept_controller_sensor(native_quantities[values["quantity"]], values["value"], generation)
        elif observation.kind is ObservationKind.AVAILABILITY:
            accept_controller_sensor_status({"sensor": "ens160", **values}, generation)
        elif config.imu_provider == "controller" and observation.status is ObservationStatus.AVAILABLE:
            imu = controller_sensors["imu"]
            if observation.kind is ObservationKind.MOTION:
                states = {"stationary": MotionState.STILL, "moving": MotionState.MOVING,
                          "tilt_left": MotionState.TILT_LEFT, "tilt_right": MotionState.TILT_RIGHT,
                          "tilt_forward": MotionState.TILT_FORWARD, "tilt_backward": MotionState.TILT_BACK,
                          "shake": MotionState.SHAKE, "impact": MotionState.IMPACT}
                imu.accept_controller_motion(states[values["state"]], values["intensity"], generation=generation)
            elif observation.kind is ObservationKind.ORIENTATION:
                imu.accept_controller_orientation(IMUReading(*values["acceleration_m_s2"],
                                                             *values["angular_velocity_dps"]), generation=generation)

    runtime._physical_observation_handler = accept_physical_observation
    runtime._secrets_service = secrets_service
    # Compose one canonical application service after the runtime exists.  It
    # owns the semantic Core-event observers as well as the permitted
    # state/expression operations; main, MCP, lifecycle, and interaction must
    # reuse this instance so a semantic transition reaches history once.
    from robot.services.application import PhosApplicationService
    runtime._application_service = PhosApplicationService(runtime)
    for mqtt_provider in mqtt_providers:
        runtime._bind_mqtt_invalidation(mqtt_provider)
    # Retain the private interaction attribute while callers migrate to the
    # canonical runtime-owned service.
    runtime._interaction_application_service = runtime._application_service
    runtime._interaction_executor = CommandExecutor(runtime._application_service)
    interaction.set_executor(runtime._interaction_executor)
    interaction.set_speech_coordinator(InteractionSpeechCoordinator(runtime._application_service))
    runtime_holder["runtime"] = runtime
    runtime._environmental_interpreter = environmental_interpreter
    return runtime


def _motion_settings(config: RuntimeConfig) -> MotionSettings:
    return MotionSettings(config.imu_motion_movement_threshold_m_s2,
                          config.imu_motion_tilt_threshold_m_s2,
                          config.imu_motion_shake_threshold_deg_s,
                          config.imu_motion_impact_threshold_m_s2,
                          config.imu_motion_confirmation_seconds,
                          config.imu_motion_cooldown_seconds,
                          config.imu_motion_tilt_exit_threshold_m_s2,
                          config.imu_motion_lateral_axis, config.imu_motion_forward_axis)


def _environmental_settings(config: RuntimeConfig) -> EnvironmentalSettings:
    return EnvironmentalSettings(config.environmental_behavior_enabled, config.cold_enter_temperature,
        config.cold_exit_temperature, config.warm_enter_temperature, config.warm_exit_temperature,
        config.air_quality_warning_eco2, config.air_quality_warning_tvoc,
        config.air_quality_bad_eco2, config.air_quality_bad_tvoc,
        config.environmental_confirmation_seconds, config.environmental_recovery_seconds)


def _led_settings(config: RuntimeConfig) -> LEDRingSettings:
    return LEDRingSettings(config.led_ring_enabled, config.led_ring_led_count, config.led_ring_gpio_pin,
                           config.led_ring_brightness, config.led_ring_base_color,
                           config.led_ring_follow_visual_state, config.led_ring_update_rate_hz,
                           config.led_ring_imu_reactions_enabled, config.led_ring_directional_strength,
                           config.led_ring_directional_sector_size, config.led_ring_shake_strength,
                           config.led_ring_impact_strength, config.led_ring_imu_animation_color, config.led_ring_directional_animation_speed,
                           config.led_ring_bottom_led_index, config.led_ring_forward_led_index,
                           config.led_ring_clockwise)


def _log_motion_publish_failure(task):
    if not task.cancelled() and task.exception() is not None:
        logger.exception("IMU motion event handling failed", exc_info=task.exception())


def _build_configured_vision(config: RuntimeConfig, events: EventBus) -> Optional[VisionPipeline]:
    # Construct a dormant owner for later preview reload; constructors do not
    # import camera/OpenCV dependencies or acquire hardware.
    expression_provider = None
    smoother = None
    if config.expression_enabled and config.expression_provider == "aws":
        expression_provider = AWSExpressionProvider(config.cloud_expression, diagnostics=config.expression_diagnostics)
        smoother = ExpressionSmoother(
            minimum_confidence=config.expression_minimum_confidence,
            minimum_observations=config.expression_minimum_observations,
            neutral_enabled=config.expression_neutral_enabled,
            maximum_gap_seconds=config.cloud_expression.cache_ttl_seconds,
        )
    elif config.expression_enabled:
        expression_provider = OpenCVExpressionProvider(
            config.resolve_path(config.expression_model_path),
            config.expression_labels,
            input_size=config.expression_input_size,
            scale=config.expression_scale,
            mean=config.expression_mean,
            swap_rb=config.expression_swap_rb,
            grayscale=config.expression_grayscale,
            diagnostics=config.expression_diagnostics,
        )
        smoother = ExpressionSmoother(
            minimum_confidence=config.expression_minimum_confidence,
            minimum_observations=config.expression_minimum_observations,
            maximum_gap_seconds=config.expression_local_maximum_gap_seconds,
            neutral_enabled=config.expression_neutral_enabled,
        )
    logger.info("Expression provider: %s", config.expression_provider if expression_provider else "disabled")
    camera_provider = create_camera_provider(
        config.camera_provider, config.camera_resolution, capture_fps=config.vision_capture_fps,
    )
    logger.info("Camera provider selected: %s", type(camera_provider).__name__)
    return VisionPipeline(
        camera_provider,
        OpenCVFaceDetector(
            config.resolve_path(config.cascade_path), scale_factor=config.detector_scale_factor,
            min_neighbors=config.detector_min_neighbors, min_size=config.detector_min_size,
        ),
        expression_provider,
        smoother,
        events=events,
        capture_interval_seconds=1.0 / config.vision_capture_fps,
        detection_interval_seconds=1.0 / config.face_detection_fps,
        expression_interval_seconds=1.0 / config.expression_inference_fps,
        diagnostics=config.expression_diagnostics,
        crop_margin=config.expression_crop_margin,
        preview_enabled=config.camera_preview_enabled,
        publish_face_position=config.face_tracking_enabled or config.expression_enabled,
        observed_expression_provider=config.expression_provider if config.expression_enabled else None,
        observed_expression_model=(config.resolve_path(config.expression_model_path).name
                                   if config.expression_enabled and config.expression_provider == "local"
                                   and config.expression_model_path is not None else None),
        expression_reaction_policy=ExpressionReactionPolicy(
            enabled=config.expression_reactions_enabled,
            min_confidence=config.expression_reactions_min_confidence,
            confirmation_ms=config.expression_reactions_confirmation_ms,
            cooldown_ms=config.expression_reactions_cooldown_ms,
            reaction_duration_ms=config.expression_reactions_duration_ms,
        ),
    )


def _preview_settings(config):
    return CameraPreviewSettings(config.camera_preview_enabled, config.camera_preview_position,
        config.camera_preview_scale, config.camera_preview_max_fps,
        config.camera_preview_show_face_box, config.camera_preview_show_expression,
        config.camera_preview_show_confidence)


def _preview_view(pipeline):
    snapshot = getattr(pipeline, "preview_snapshot", None) if pipeline is not None else None
    if snapshot is None:
        return None
    face = snapshot.face
    return CameraPreviewView(snapshot.frame,
        None if face is None else (face.x, face.y, face.width, face.height),
        snapshot.raw_expression, snapshot.confidence, snapshot.semantic_expression)
