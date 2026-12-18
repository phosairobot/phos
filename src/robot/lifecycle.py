# SPDX-License-Identifier: Apache-2.0
"""Shared validated reload and supervisor-owned restart operations."""
from __future__ import annotations

from copy import deepcopy
from contextlib import nullcontext
from datetime import datetime, timezone
import logging
from pathlib import Path
from threading import RLock
import time

from robot.config import ConfigRepository, ConfigurationError, RuntimeConfig

logger = logging.getLogger(__name__)

RESTART_EXIT_CODE = 75
PREVIEW_RELOADABLE = frozenset({
    "vision.camera_preview.enabled", "vision.camera_preview.position", "vision.camera_preview.scale",
    "vision.camera_preview.max_fps", "vision.camera_preview.show_face_box",
    "vision.camera_preview.show_expression", "vision.camera_preview.show_confidence",
})
IMU_MOTION_RELOADABLE = frozenset({
    "sensors.imu.motion.tilt_exit_threshold_m_s2",
    "sensors.imu.motion.lateral_axis",
    "sensors.imu.motion.forward_axis",
    "sensors.imu.motion.movement_threshold_m_s2", "sensors.imu.motion.tilt_threshold_m_s2",
    "sensors.imu.motion.shake_threshold_deg_s", "sensors.imu.motion.impact_threshold_m_s2",
    "sensors.imu.motion.confirmation_seconds", "sensors.imu.motion.cooldown_seconds",
})
IMU_BEHAVIOR_RELOADABLE = frozenset({
    "behavior.imu_reaction_strength", "behavior.imu_tilt_gaze_strength",
    "behavior.imu_tilt_eye_asymmetry_strength",
    "behavior.imu_shake_reaction_strength", "behavior.imu_impact_reaction_strength",
    "behavior.imu_shake_reaction_duration_seconds", "behavior.imu_impact_reaction_duration_seconds",
    "behavior.imu_reaction_cooldown_seconds",
})
LED_RING_RELOADABLE = frozenset({
    "led_ring.enabled", "led_ring.brightness", "led_ring.base_color", "led_ring.follow_visual_state",
    "led_ring.update_rate_hz", "led_ring.imu_reactions_enabled", "led_ring.directional_strength",
    "led_ring.directional_sector_size", "led_ring.shake_strength", "led_ring.impact_strength",
    "led_ring.imu_animation_color",
    "led_ring.directional_animation_speed", "led_ring.bottom_led_index",
    "led_ring.forward_led_index", "led_ring.clockwise",
})
ENVIRONMENTAL_BEHAVIOR_RELOADABLE = frozenset({
    "behavior.environmental.enabled", "behavior.environmental.cold_enter_temperature",
    "behavior.environmental.cold_exit_temperature", "behavior.environmental.warm_enter_temperature",
    "behavior.environmental.warm_exit_temperature", "behavior.environmental.air_quality_warning_eco2",
    "behavior.environmental.air_quality_warning_tvoc", "behavior.environmental.air_quality_bad_eco2",
    "behavior.environmental.air_quality_bad_tvoc", "behavior.environmental.confirmation_seconds",
    "behavior.environmental.recovery_seconds",
})
HARDWARE_CONTROLLER_RELOADABLE = frozenset({
    "hardware_controller.enabled", "hardware_controller.transport",
    "hardware_controller.serial.device", "hardware_controller.serial.baud_rate",
    "hardware_controller.serial.dtr", "hardware_controller.serial.rts",
    "hardware_controller.reconnect.delay_seconds", "hardware_controller.heartbeat.interval_seconds",
    "hardware_controller.heartbeat.timeout_seconds",
})
RELOADABLE = frozenset({"mqtt.enabled", "mqtt.brokers", "esphome.enabled", "esphome.devices", "logging.level", "display.iris_color", "display.eye_shape", "display.base_visual_source", "display.environment_overlays_enabled", *PREVIEW_RELOADABLE, *IMU_MOTION_RELOADABLE,
                        "display.backgrounds.enabled", "display.backgrounds.idle", "display.backgrounds.listening",
                        "display.backgrounds.thinking", "display.backgrounds.speaking", "display.backgrounds.sleeping",
                        "display.backgrounds.error", "display.eye_safe_layer.enabled", "display.eye_safe_layer.mode", "display.state_effects.enabled", "display.state_effects.preset", "display.state_effects.palette", "display.state_effects.reduce_motion", *IMU_BEHAVIOR_RELOADABLE, *LED_RING_RELOADABLE, *ENVIRONMENTAL_BEHAVIOR_RELOADABLE, *HARDWARE_CONTROLLER_RELOADABLE})


def changed_fields(active, saved, prefix=""):
    result = []
    for key, value in saved.items():
        name = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            result.extend(changed_fields(active[key], value, name))
        elif active[key] != value:
            result.append(name)
    return result


def apply_log_level(level):
    logging.getLogger().setLevel(level)
    # Changing PHOS verbosity must never enable AWS SDK request/credential logs.
    logging.getLogger("boto3").setLevel(logging.WARNING)
    logging.getLogger("botocore").setLevel(logging.WARNING)


class LifecycleService:
    def __init__(self, config_repository, active_config, *, restart_supported=False,
                 log_level_setter=apply_log_level, clock=time.monotonic):
        self.config_repository = (config_repository if isinstance(config_repository, ConfigRepository)
                                  else ConfigRepository(config_repository))
        self.path = self.config_repository.active_path
        self.active = active_config.to_dict()
        self.loaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.restart_supported = restart_supported
        self.restart_at = None
        self._set_log_level = log_level_setter
        self._apply_appearance = None
        self._apply_base_visual_source = None
        self._apply_environment_overlays = None
        self._apply_camera_preview = None
        self._apply_object_awareness = None
        self._apply_imu_motion = None
        self._apply_imu_behavior = None
        self._apply_led_ring = None
        self._apply_environmental_behavior = None
        self._apply_hardware_controller = None
        self._apply_mqtt = None
        self._apply_esphome = None
        self._apply_backgrounds = None
        self._apply_eye_safe_layer = None
        self._apply_state_effects = None
        self._apply_semantic_led_palette = None
        self._apply_physical_personality = None
        self._sensor_status = None
        self._application_status = None
        self._application_service = None
        self._agent_management_service = None
        self._appearance_activity_tracker = None
        self._presentation_activation = {"state": "pending", "message": "Presentation runtime is not ready."}
        self._applied_appearance_key = None
        self._application_ready = False
        self._clock = clock
        self._lock = RLock()

    def register_appearance_applier(self, applier):
        """Register the running application service's renderer update boundary."""
        with self._lock:
            self._apply_appearance = applier

    def register_base_visual_source_applier(self, applier):
        with self._lock:
            self._apply_base_visual_source = applier

    def register_environment_overlays_applier(self, applier):
        with self._lock: self._apply_environment_overlays = applier

    def register_camera_preview_applier(self, applier):
        """Register runtime service for applying validated preview settings."""
        with self._lock:
            self._apply_camera_preview = applier

    def register_object_awareness_applier(self, applier):
        """Register the runtime-owned live Object Recognition toggle."""
        with self._lock:
            self._apply_object_awareness = applier

    def register_imu_motion_applier(self, applier):
        with self._lock:
            self._apply_imu_motion = applier

    def register_imu_behavior_applier(self, applier):
        with self._lock:
            self._apply_imu_behavior = applier

    def register_led_ring_applier(self, applier):
        with self._lock:
            self._apply_led_ring = applier

    def register_environmental_behavior_applier(self, applier):
        with self._lock:
            self._apply_environmental_behavior = applier

    def register_mqtt_applier(self, applier):
        with self._lock: self._apply_mqtt = applier

    def register_esphome_applier(self, applier):
        with self._lock: self._apply_esphome = applier

    def _record_mqtt_application(self, candidate, result):
        self.active["mqtt"] = deepcopy(result["active"])
        from robot.mqtt_config import preserve_mqtt_authorization
        document = candidate.to_dict()
        fenced = preserve_mqtt_authorization(document["mqtt"], document["mqtt"],
            reviewed=True, runtime=result.get("fenced", result["active"])["brokers"])
        if fenced != document["mqtt"]:
            # A discovery invalidation may race the initial save. The runtime
            # carries a stricter fence across cutover; make it durable before
            # acknowledging success, without undoing the in-memory denial.
            document["mqtt"] = fenced
            try:
                self.config_repository.save(RuntimeConfig.from_dict(document, base_dir=self.path.parent))
            except (ConfigurationError, OSError):
                return {**result, "ok": False, "error": "MQTT is fenced safely but authorization persistence failed; retry Apply MQTT."}
        return result

    def apply_mqtt_settings(self, candidate):
        """Persist canonical desired MQTT settings before runtime reconciliation."""
        with self._lock:
            self.config_repository.save(candidate)
            if self._apply_mqtt is None:
                return {"ok": False, "saved": True, "error": "MQTT runtime is unavailable; retry Apply MQTT when PHOS is running."}
            try:
                result = self._apply_mqtt(candidate)
            except Exception:
                return {"ok": False, "saved": True, "error": "MQTT configuration was saved but application failed; retry Apply MQTT."}
            result = self._record_mqtt_application(candidate, result)
            return {**result, "saved": True}

    def register_hardware_controller_applier(self, applier):
        with self._lock: self._apply_hardware_controller = applier

    def register_backgrounds_applier(self, applier):
        with self._lock: self._apply_backgrounds = applier

    def register_eye_safe_layer_applier(self, applier):
        with self._lock: self._apply_eye_safe_layer = applier

    def register_state_effects_applier(self, applier):
        with self._lock: self._apply_state_effects = applier

    def register_semantic_led_palette_applier(self, applier):
        with self._lock: self._apply_semantic_led_palette = applier

    def register_physical_personality_applier(self, applier):
        with self._lock: self._apply_physical_personality = applier

    def apply_temporary_appearance(self, config: RuntimeConfig) -> dict:
        """Apply validated visual settings without changing saved or active config."""
        if not isinstance(config, RuntimeConfig):
            return {"ok": False, "error": "Temporary appearance is invalid."}
        with self._lock:
            appliers = (("appearance", self._apply_appearance), ("backgrounds", self._apply_backgrounds),
                        ("eye safe layer", self._apply_eye_safe_layer), ("state effects", self._apply_state_effects))
            unavailable = next((name for name, applier in appliers if applier is None), None)
            if unavailable is not None:
                return {"ok": False, "state": "unavailable",
                        "error": f"Runtime {unavailable} service is not ready. Try again shortly."}
            try:
                for _, applier in appliers: applier(config)
            except Exception:
                logger.exception("Temporary appearance preview failed")
                baseline = RuntimeConfig.from_dict(self.active, base_dir=self.path.parent)
                for _, applier in appliers:
                    try: applier(baseline)
                    except Exception: logger.exception("Temporary appearance preview rollback failed")
                return {"ok": False, "state": "failed",
                        "error": "The running display could not accept the temporary preview."}
            return {"ok": True, "applied": ["temporary_appearance"]}

    def apply_eyes(self, config: RuntimeConfig) -> dict:
        """Apply validated Eyes settings without reloading unrelated changes."""
        if not isinstance(config, RuntimeConfig):
            return {"ok": False, "error": "Eyes settings are invalid."}
        with self._lock:
            saved = config.to_dict()
            display = self.active["display"]
            changes = (
                ("display.iris_color", self._apply_appearance,
                 (display["iris_color"] != saved["display"]["iris_color"]
                  or display["eye_shape"] != saved["display"]["eye_shape"])),
                ("display.base_visual_source", self._apply_base_visual_source,
                 display["base_visual_source"] != saved["display"]["base_visual_source"]),
                ("display.environment_overlays_enabled", self._apply_environment_overlays,
                 display["environment_overlays_enabled"] != saved["display"]["environment_overlays_enabled"]),
            )
            needed = [(name, applier) for name, applier, changed in changes if changed]
            unavailable = next((name for name, applier in needed if applier is None), None)
            if unavailable is not None:
                return {"ok": False, "error": f"Runtime service for {unavailable} is not ready. No settings were applied; try again shortly."}
            baseline = RuntimeConfig.from_dict(self.active, base_dir=self.path.parent)
            applied = []
            try:
                for name, applier in needed:
                    applier(config)
                    applied.append(name)
            except Exception:
                logger.exception("Eyes update failed")
                for name, applier in needed:
                    if name in applied:
                        try:
                            applier(baseline)
                        except Exception:
                            logger.exception("Eyes update rollback failed")
                return {"ok": False, "error": "The running display could not accept the Eyes update. No active configuration was recorded."}
            for name in applied:
                key = name.rsplit(".", 1)[1]
                display[key] = saved["display"][key]
            if applied:
                self.loaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            return {"ok": True, "applied": applied}

    @property
    def restart_due(self):
        with self._lock:
            return self.restart_at is not None and self._clock() >= self.restart_at

    def register_sensor_status(self, supplier):
        """Register a nonblocking snapshot supplier, never a hardware callback."""
        with self._lock:
            self._sensor_status = supplier

    def register_application_status(self, supplier):
        """Register the runtime's provider-neutral application status model."""
        with self._lock:
            self._application_status = supplier

    def register_application_service(self, service):
        """Register the semantic command/status boundary for remote adapters."""
        with self._lock:
            self._application_service = service
            self._application_ready = False

    def register_agent_management_service(self, service):
        """Register the owner-process boundary for live MCP agent updates."""
        with self._lock:
            self._agent_management_service = service
            service.register_effective_appearance_applier(self.reconcile_effective_appearance)

    def register_appearance_activity_tracker(self, tracker):
        """Attach automatic arbitration without changing renderer behavior."""
        with self._lock:
            self._appearance_activity_tracker = tracker
            tracker.set_change_callback(self._appearance_arbitration_changed)

    def _appearance_arbitration_changed(self, result) -> None:
        """Apply a new automatic intent; the tracker calls this after its lock."""
        from robot.services.request_timing import stage
        with stage("appearance_reconcile"):
            self.reconcile_effective_appearance(arbitration=result, reason="agent_activity_arbitration")

    def appearance_arbitration_status(self) -> dict:
        if self._appearance_activity_tracker is None:
            return {"mode": "global", "selected_agent_id": None,
                    "selection_reason": "activity_tracker_unavailable", "agents": []}
        return self._appearance_activity_tracker.status()

    def reconcile_effective_appearance(self, *, arbitration=None, reason="unspecified") -> dict:
        """Apply mode-authoritative appearance without saving display config."""
        from robot.services.request_timing import stage
        with self._lock:
            if self._agent_management_service is None:
                self._presentation_activation = {"state": "unavailable", "message": "Presentation service is not ready."}
                return {"ok": False, "error": self._presentation_activation["message"]}
            try:
                if arbitration is None:
                    arbitration = self.appearance_arbitration_status()
                with stage("appearance_bundle_resolution"):
                    candidate, resolved, palette = self._agent_management_service.automatic_appearance_bundle(arbitration)
            except (ConfigurationError, OSError):
                self._presentation_activation = {"state": "failed", "message": "Effective appearance could not be resolved."}
                return {"ok": False, "error": self._presentation_activation["message"]}
            key = (resolved.get("mode"), resolved.get("selected_agent_id"), resolved.get("effective_skin_id"),
                   resolved.get("effective_personality"), repr(candidate.to_dict().get("display")), repr(palette))
            if self._applied_appearance_key == key and self._presentation_activation.get("state") in {
                    "global_active", "agent_skin_active", "fallback_active"}:
                logger.debug("PHOS VISUAL CONFIG reconcile reason=%s action=preserve mode=%s selected_agent=%s skin=%s",
                             reason, resolved.get("mode"), resolved.get("selected_agent_id"),
                             resolved.get("effective_skin_id"))
                return {"ok": True, "applied": [], "resolved": resolved}
            logger.debug("PHOS VISUAL CONFIG reconcile reason=%s action=apply mode=%s selected_agent=%s skin=%s",
                         reason, resolved.get("mode"), resolved.get("selected_agent_id"),
                         resolved.get("effective_skin_id"))
            self._presentation_activation = {"state": "applying", "message": "Applying resolved appearance.",
                                             "mode": resolved.get("mode"), "arbitration": arbitration}
            with stage("appearance_apply"):
                result = self.apply_temporary_appearance(candidate)
            if result.get("ok"):
                if self._apply_physical_personality is not None:
                    self._apply_physical_personality(resolved.get("effective_personality", "analytical"))
                if self._apply_semantic_led_palette is not None:
                    self._apply_semantic_led_palette(palette)
                self._applied_appearance_key = key
                state = "agent_skin_active" if resolved.get("state") == "assigned" else (
                    "global_active" if resolved.get("mode") == "global" else "fallback_active")
                self._presentation_activation = {"state": state, "message": "Runtime appearance applied.",
                                                 "mode": resolved.get("mode"), "resolved": resolved,
                                                 "arbitration": arbitration, "led_palette": palette}
            else:
                self._presentation_activation = {"state": result.get("state", "unavailable"),
                                                 "message": result.get("error", "Runtime appearance was not applied."),
                                                 "mode": resolved.get("mode"), "resolved": resolved,
                                                 "arbitration": arbitration}
            return {**result, "resolved": resolved}

    def presentation_activation_status(self) -> dict:
        with self._lock:
            return deepcopy(self._presentation_activation)

    def agent_skin_references(self, skin_id):
        if self._agent_management_service is None:
            return ()
        return self._agent_management_service.skin_references(skin_id)

    def mark_application_ready(self):
        """Publish that the registered service can safely enter the runtime loop."""
        with self._lock:
            if self._application_service is None:
                raise RuntimeError("Cannot mark an unregistered application service ready")
            self._application_ready = True

    def clear_application_ready(self):
        """Withdraw command availability while the runtime is stopping."""
        with self._lock:
            self._application_ready = False

    def _snapshot(self, saved):
        changed = changed_fields(self.active, saved)
        return {"active": deepcopy(self.active), "config_path": str(self.path),
                "loaded_at": self.loaded_at, "changed": changed,
                "reloadable": sorted(set(changed) & RELOADABLE),
                "restart_required": sorted(set(changed) - RELOADABLE),
                "restart_supported": self.restart_supported,
                "restart_requested": self.restart_at is not None,
                "application_ready": self._application_ready,
                "sensors": self._sensor_status() if self._sensor_status is not None else {},
                "runtime": self._application_status() if self._application_status is not None else {}}

    def apply_runtime_settings(self, candidate: RuntimeConfig) -> dict:
        """Atomically persist Runtime-page edits and apply its safe live subset.

        The Runtime page also contains startup-only Vision and expression
        settings.  Those are persisted as pending, while camera-preview and
        logging-level edits use the existing owner-controlled runtime boundary.
        """
        if not isinstance(candidate, RuntimeConfig):
            return {"ok": False, "error": "Runtime settings are invalid."}
        operation_started = time.monotonic()
        with self._lock:
            saved = candidate.to_dict()
            previous = RuntimeConfig.from_dict(self.active, base_dir=self.path.parent)
            preview_paths = changed_fields(self.active["vision"]["camera_preview"],
                                           saved["vision"]["camera_preview"],
                                           "vision.camera_preview")
            level_changed = self.active["logging"]["level"] != saved["logging"]["level"]
            object_paths = changed_fields(self.active["object_awareness"], saved["object_awareness"],
                                          "object_awareness")
            object_enabled_changed = "object_awareness.enabled" in object_paths
            if preview_paths and self._apply_camera_preview is None:
                return {"ok": False, "error": "Runtime camera preview service is not ready. No settings were saved."}
            if object_enabled_changed and self._apply_object_awareness is None:
                return {"ok": False, "error": "Object Recognition runtime service is not ready. No settings were saved."}
            applied = []
            preview_applied = False
            try:
                if object_enabled_changed:
                    logger.info("Object Awareness lifecycle operation started enabled=%s",
                                saved["object_awareness"]["enabled"])
                    self._apply_object_awareness(candidate)
                    logger.info("Object Awareness runtime apply returned duration_seconds=%.3f",
                                time.monotonic() - operation_started)
                    if saved["object_awareness"]["enabled"]:
                        # The coordinator captures the complete section,
                        # including inference settings, for its on-demand use.
                        applied.extend(object_paths)
                    else:
                        applied.append("object_awareness.enabled")
                if preview_paths:
                    self._apply_camera_preview(candidate)
                    preview_applied = True
                    applied.extend(preview_paths)
                if level_changed:
                    self._set_log_level(candidate.log_level)
                    applied.append("logging.level")
                self.config_repository.save(candidate)
                if object_enabled_changed:
                    logger.info("Object Awareness configuration persisted duration_seconds=%.3f",
                                time.monotonic() - operation_started)
            except Exception:
                if object_enabled_changed:
                    logger.warning("Object Awareness lifecycle operation failed; rolling back duration_seconds=%.3f",
                                   time.monotonic() - operation_started)
                # The runtime applier owns rollback when activation itself
                # fails. If activation succeeded but persistence failed later,
                # restore the previous effective settings here.
                if preview_paths and preview_applied:
                    try:
                        self._apply_camera_preview(previous)
                    except Exception:
                        logger.exception("Runtime preview rollback failed")
                if level_changed:
                    self._set_log_level(previous.log_level)
                if object_enabled_changed:
                    try:
                        self._apply_object_awareness(previous)
                    except Exception:
                        logger.exception("Object Recognition rollback failed")
                if preview_paths:
                    return {"ok": False, "error": (
                        "Camera Preview could not be activated. PHOS remains running and the requested settings "
                        "were not saved. Check that the platform and camera are supported, Picamera2 is installed "
                        "on a supported Raspberry Pi, and camera permissions and device availability are correct; "
                        "otherwise disable Camera Preview."
                    )}
                return {"ok": False, "error": "Runtime settings could not be applied and saved. No new active configuration was recorded."}
            if object_enabled_changed:
                if saved["object_awareness"]["enabled"]:
                    self.active["object_awareness"] = deepcopy(saved["object_awareness"])
                else:
                    self.active["object_awareness"]["enabled"] = False
            if preview_paths:
                self.active["vision"]["camera_preview"] = deepcopy(saved["vision"]["camera_preview"])
            if level_changed:
                self.active["logging"]["level"] = saved["logging"]["level"]
            self.loaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            return {"ok": True, **self._snapshot(saved), "applied": applied}

    def execute(self, operation):
        with self._lock:
            guard = (getattr(self._application_service, "_mqtt_review_lock", None)
                     if operation == "reload" else None)
            with guard if guard is not None else nullcontext():
                return self._execute_serialized(operation)

    def _execute_serialized(self, operation):
        """Fixed allowlist; no command/path/config payload is accepted from adapters."""
        with self._lock:
            if isinstance(operation, dict):
                return self._execute_application(operation)
            if not isinstance(operation, str) or operation not in {"status", "reload", "restart"}:
                return {"ok": False, "error": "Unsupported lifecycle operation."}
            try:
                config = self.config_repository.load()
                saved = config.to_dict()
            except (ConfigurationError, OSError):
                # Do not echo arbitrary config contents to adapters or logs.
                return {"ok": False, "error": "Saved configuration is invalid or unavailable. No settings were applied; repair it before reload or restart."}
            if operation == "restart":
                if not self.restart_supported:
                    return {"ok": False, "error": "Restart PHOS requires the documented user systemd service. For a terminal launch, stop PHOS and run the startup command again."}
                logger.info("PHOS LIFECYCLE: restart requested")
                if self.restart_at is None:
                    # Let the worker deliver its HTTP acknowledgement before exit.
                    self.restart_at = self._clock() + 1.0
                return {"ok": True, **self._snapshot(saved), "applied": []}
            applied = []
            if operation == "reload":
                if self.restart_at is not None:
                    return {"ok": False, "error": "Restart is already requested. Wait for PHOS to start again."}
                if ((self.active["display"]["iris_color"] != saved["display"]["iris_color"]
                        or self.active["display"]["eye_shape"] != saved["display"]["eye_shape"])
                        and self._apply_appearance is None):
                    return {"ok": False, "error": "Runtime appearance service is not ready. No settings were applied; retry reload shortly."}
                if (self.active["display"]["base_visual_source"] != saved["display"]["base_visual_source"]
                        and self._apply_base_visual_source is None):
                    return {"ok": False, "error": "Runtime visual source service is not ready. No settings were applied; retry reload shortly."}
                if (self.active["display"]["environment_overlays_enabled"] != saved["display"]["environment_overlays_enabled"] and self._apply_environment_overlays is None):
                    return {"ok": False, "error": "Runtime environmental overlay service is not ready. No settings were applied; retry reload shortly."}
                backgrounds_changed = self.active["display"]["backgrounds"] != saved["display"]["backgrounds"]
                eye_safe_changed = self.active["display"]["eye_safe_layer"] != saved["display"]["eye_safe_layer"]
                eye_safe_paths = (changed_fields(self.active["display"]["eye_safe_layer"], saved["display"]["eye_safe_layer"],
                                                "display.eye_safe_layer") if eye_safe_changed else [])
                if eye_safe_changed and self._apply_eye_safe_layer is None:
                    return {"ok": False, "error": "Runtime eye safe layer service is not ready. No settings were applied; retry reload shortly."}
                effects_changed = self.active["display"]["state_effects"] != saved["display"]["state_effects"]
                effect_paths = (changed_fields(self.active["display"]["state_effects"], saved["display"]["state_effects"],
                                               "display.state_effects") if effects_changed else [])
                if effects_changed and self._apply_state_effects is None:
                    return {"ok": False, "error": "Runtime state effects service is not ready. No settings were applied; retry reload shortly."}
                background_paths = (changed_fields(self.active["display"]["backgrounds"], saved["display"]["backgrounds"],
                                                   "display.backgrounds") if backgrounds_changed else [])
                if backgrounds_changed and self._apply_backgrounds is None:
                    return {"ok": False, "error": "Runtime background service is not ready. No settings were applied; retry reload shortly."}
                preview_paths = changed_fields(self.active["vision"]["camera_preview"],
                    saved["vision"]["camera_preview"], "vision.camera_preview")
                preview_changed = bool(preview_paths)
                if preview_changed and self._apply_camera_preview is None:
                    return {"ok": False, "error": "Runtime camera preview service is not ready. No settings were applied; retry reload shortly."}
                motion_paths = changed_fields(self.active["sensors"]["imu"]["motion"],
                    saved["sensors"]["imu"]["motion"], "sensors.imu.motion")
                if motion_paths and self._apply_imu_motion is None:
                    return {"ok": False, "error": "Runtime IMU motion service is not ready. No settings were applied; retry reload shortly."}
                behavior_paths = [path for path in changed_fields(self.active["behavior"], saved["behavior"], "behavior")
                                  if path in IMU_BEHAVIOR_RELOADABLE]
                if behavior_paths and self._apply_imu_behavior is None:
                    return {"ok": False, "error": "Runtime IMU behavior service is not ready. No settings were applied; retry reload shortly."}
                led_paths = [path for path in changed_fields(self.active["led_ring"], saved["led_ring"], "led_ring")
                             if path in LED_RING_RELOADABLE]
                if led_paths and self._apply_led_ring is None:
                    return {"ok": False, "error": "Runtime LED ring service is not ready. No settings were applied; retry reload shortly."}
                environmental_paths = changed_fields(self.active["behavior"]["environmental"],
                    saved["behavior"]["environmental"], "behavior.environmental")
                if environmental_paths and self._apply_environmental_behavior is None:
                    return {"ok": False, "error": "Runtime environmental behavior service is not ready. No settings were applied; retry reload shortly."}
                controller_paths = changed_fields(self.active["hardware_controller"],
                    saved["hardware_controller"], "hardware_controller")
                if controller_paths and self._apply_hardware_controller is None:
                    return {"ok": False, "error": "Runtime hardware controller service is not ready. No settings were applied; retry reload shortly."}
                if (self.active["display"]["iris_color"] != saved["display"]["iris_color"]
                        or self.active["display"]["eye_shape"] != saved["display"]["eye_shape"]):
                    appearance_paths = [path for path in ("display.iris_color", "display.eye_shape")
                                        if self.active["display"][path.rsplit(".", 1)[1]]
                                        != saved["display"][path.rsplit(".", 1)[1]]]
                    try:
                        self._apply_appearance(config)
                    except Exception:
                        return {"ok": False, "error": "The running display could not accept the appearance update. No active configuration was recorded; retry reload or restart PHOS."}
                    self.active["display"]["iris_color"] = saved["display"]["iris_color"]
                    self.active["display"]["eye_shape"] = saved["display"]["eye_shape"]
                    applied.extend(appearance_paths)
                if self.active["display"]["base_visual_source"] != saved["display"]["base_visual_source"]:
                    self._apply_base_visual_source(config)
                    self.active["display"]["base_visual_source"] = saved["display"]["base_visual_source"]
                    applied.append("display.base_visual_source")
                if self.active["display"]["environment_overlays_enabled"] != saved["display"]["environment_overlays_enabled"]:
                    self._apply_environment_overlays(config)
                    self.active["display"]["environment_overlays_enabled"] = saved["display"]["environment_overlays_enabled"]
                    applied.append("display.environment_overlays_enabled")
                if backgrounds_changed:
                    try:
                        self._apply_backgrounds(config)
                    except Exception:
                        return {"ok": False, "error": "The running display could not accept the background update. No active configuration was recorded; retry reload or restart PHOS."}
                    self.active["display"]["backgrounds"] = deepcopy(saved["display"]["backgrounds"])
                    applied.extend(background_paths)
                if eye_safe_changed:
                    try:
                        self._apply_eye_safe_layer(config)
                    except Exception:
                        return {"ok": False, "error": "The running display could not accept the eye safe layer update. No active configuration was recorded; retry reload or restart PHOS."}
                    self.active["display"]["eye_safe_layer"] = deepcopy(saved["display"]["eye_safe_layer"])
                    applied.extend(eye_safe_paths)
                if effects_changed:
                    try:
                        self._apply_state_effects(config)
                    except Exception:
                        return {"ok": False, "error": "The running display could not accept the state effects update. No active configuration was recorded; retry reload or restart PHOS."}
                    self.active["display"]["state_effects"] = deepcopy(saved["display"]["state_effects"])
                    applied.extend(effect_paths)
                if preview_changed:
                    try:
                        self._apply_camera_preview(config)
                    except Exception:
                        logging.getLogger(__name__).exception("Camera preview reload failed")
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "Camera preview could not be applied. Earlier appearance changes may already be active. Check PHOS logs, then retry reload or restart."}
                    self.active["vision"]["camera_preview"] = deepcopy(saved["vision"]["camera_preview"])
                    applied.extend(preview_paths)
                if motion_paths:
                    try:
                        self._apply_imu_motion(config)
                    except Exception:
                        logging.getLogger(__name__).exception("IMU motion reload failed")
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "IMU motion settings could not be applied. No IMU hardware was reinitialized; retry reload or restart PHOS."}
                    self.active["sensors"]["imu"]["motion"] = deepcopy(saved["sensors"]["imu"]["motion"])
                    applied.extend(motion_paths)
                if behavior_paths:
                    self._apply_imu_behavior(config)
                    for path in behavior_paths:
                        self.active["behavior"][path.rsplit(".", 1)[1]] = saved["behavior"][path.rsplit(".", 1)[1]]
                    applied.extend(behavior_paths)
                if led_paths:
                    try:
                        self._apply_led_ring(config)
                    except Exception:
                        logging.getLogger(__name__).exception("LED ring reload failed")
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "LED ring settings could not be applied. PHOS continues without LED output; retry reload or restart."}
                    for path in led_paths:
                        self.active["led_ring"][path.rsplit(".", 1)[1]] = saved["led_ring"][path.rsplit(".", 1)[1]]
                    applied.extend(led_paths)
                if environmental_paths:
                    self._apply_environmental_behavior(config)
                    self.active["behavior"]["environmental"] = deepcopy(saved["behavior"]["environmental"])
                    applied.extend(environmental_paths)
                if controller_paths:
                    try:
                        self._apply_hardware_controller(config)
                    except Exception:
                        logging.getLogger(__name__).exception("Hardware controller reload failed")
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "Hardware controller settings could not be applied. The saved configuration was retained; retry reload shortly."}
                    self.active["hardware_controller"] = deepcopy(saved["hardware_controller"])
                    applied.extend(controller_paths)
                if self.active["mqtt"] != saved["mqtt"]:
                    from robot.mqtt_config import preserve_mqtt_authorization
                    running = (self._application_service.mqtt_authorization_settings()
                               if self._application_service is not None else ())
                    mqtt = preserve_mqtt_authorization(self.active["mqtt"], saved["mqtt"],
                                                       reviewed=True, runtime=running)
                    if mqtt != saved["mqtt"]:
                        saved["mqtt"] = mqtt
                        config = RuntimeConfig.from_dict(saved, base_dir=self.path.parent)
                        self.config_repository.save(config)
                    if self._apply_mqtt is None:
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "MQTT runtime is unavailable; retry Apply MQTT."}
                    try:
                        mqtt_result = self._apply_mqtt(config)
                    except Exception:
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "MQTT configuration application failed; retry Apply MQTT."}
                    mqtt_result = self._record_mqtt_application(config, mqtt_result)
                    if not mqtt_result["ok"]:
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "Some MQTT provider changes failed; retry Apply MQTT."}
                    saved = self.config_repository.load().to_dict()
                    applied.extend(["mqtt.enabled", "mqtt.brokers"])
                if self.active["esphome"] != saved["esphome"]:
                    if self._apply_esphome is None:
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "ESPHome runtime is unavailable; retry after PHOS is running."}
                    try:
                        esphome_result = self._apply_esphome(config)
                    except Exception:
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "ESPHome configuration application failed; retry reload."}
                    if not esphome_result["ok"]:
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": "Some ESPHome provider changes failed; retry reload."}
                    self.active["esphome"] = deepcopy(esphome_result["active"])
                    applied.extend(["esphome.enabled", "esphome.devices"])
                if self.active["logging"]["level"] != saved["logging"]["level"]:
                    self._set_log_level(saved["logging"]["level"])
                    self.active["logging"]["level"] = saved["logging"]["level"]
                    applied.append("logging.level")
                if self._agent_management_service is not None:
                    presentation = self.reconcile_effective_appearance()
                    if not presentation.get("ok"):
                        return {"ok": False, **self._snapshot(saved), "applied": applied,
                                "error": presentation.get("error", "Effective appearance could not be applied.")}
                if self._appearance_activity_tracker is not None:
                    self._appearance_activity_tracker.recompute()
                self.loaded_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            return {"ok": True, **self._snapshot(saved), "applied": applied}

    def _execute_application(self, request):
        name, payload = request.get("operation"), request.get("payload")
        handlers = {
            "application.agents": lambda: self._agent_management_service.list_agents(),
            "application.agent_skins": lambda: self._agent_management_service.available_skins(),
            "application.create_agent": lambda: self._agent_management_service.create_agent(
                payload.get("agent_id", ""), payload.get("display_name", ""), payload.get("permission_profile", ""),
                skin=payload.get("skin"), appearance=payload.get("appearance")),
            "application.update_agent": lambda: self._agent_management_service.update_agent(
                payload.get("agent_id", ""), payload.get("display_name", ""), payload.get("permission_profile", ""),
                skin=payload.get("skin"), appearance=payload.get("appearance")),
            "application.set_default_agent": lambda: self._agent_management_service.set_default_agent(payload.get("agent_id", "")),
            "application.delete_agent": lambda: self._agent_management_service.delete_agent(payload.get("agent_id", "")),
            "application.create_agent_credential": lambda: self._agent_management_service.create_credential(payload.get("agent_id", "")),
            "application.rotate_agent_credential": lambda: self._agent_management_service.rotate_credential(payload.get("agent_id", "")),
            "application.revoke_agent_credential": lambda: self._agent_management_service.revoke_credential(payload.get("agent_id", "")),
            "application.presentation_owner": lambda: self._agent_management_service.presentation_owner(),
            "application.set_presentation_owner": lambda: self._agent_management_service.set_presentation_owner(payload.get("agent_id", "")),
            "application.clear_presentation_owner": lambda: self._agent_management_service.clear_presentation_owner(),
            "application.effective_skin": lambda: self._agent_management_service.effective_skin(),
            "application.presentation_activation": lambda: self.presentation_activation_status(),
            "application.appearance_arbitration": lambda: self.appearance_arbitration_status(),
            "application.appearance_mode": lambda: self._agent_management_service.appearance_mode(),
            "application.set_appearance_mode": lambda: self._agent_management_service.set_appearance_mode(payload.get("mode")),
            "application.anonymous_mcp_appearance": lambda: self._agent_management_service.anonymous_mcp_appearance(),
            "application.set_anonymous_mcp_appearance": lambda: self._agent_management_service.set_anonymous_mcp_appearance(payload.get("enabled")),
            "application.status": lambda: self._application_service.status(),
            "application.state": lambda: self._application_service.robot_state(),
            "application.environment": lambda: self._application_service.environment(),
            "application.motion": lambda: self._application_service.motion(),
            "application.presence": lambda: self._application_service.presence(),
            "application.attention": lambda: self._application_service.attention(),
            "application.voice": lambda: self._application_service.voice(),
            "application.start_listening": lambda: self._application_service.start_listening(),
            "application.stop_listening": lambda: self._application_service.stop_listening(),
            "application.cancel_voice_session": lambda: self._application_service.cancel_voice_session(),
            "application.speak": lambda: self._application_service.speak(payload.get("text")),
            "application.observed_expression": lambda: self._application_service.observed_expression(),
            "application.health": lambda: self._application_service.health(),
            "application.capabilities": lambda: self._application_service.capabilities(),
            "application.overlay": lambda: self._application_service.overlay(),
            "application.set_overlay": lambda: self._application_service.set_overlay(payload),
            "application.clear_overlay": lambda: self._application_service.clear_overlay(),
            "application.config": lambda: self._application_service.config(),
            "application.mqtt_explorer": lambda: self._application_service.mqtt_explorer(payload),
            "application.configure_mqtt": lambda: self._application_service.configure_mqtt(payload),
            "application.mqtt_test_connection": lambda: self._application_service.mqtt_test_connection(payload),
            "application.mqtt_diagnostics": lambda: self._application_service.mqtt_diagnostics(),
            "application.esphome_devices": lambda: self._application_service.esphome_devices(),
            "application.esphome_mapping_options": lambda: self._application_service.esphome_mapping_options(),
            "application.configure_esphome": lambda: self._application_service.configure_esphome(payload),
            "application.esphome_mapping_action": lambda: self._application_service.esphome_mapping_action(payload),
            "application.esphome_mapping_batch": lambda: self._application_service.esphome_mapping_batch(payload),
            "application.esphome_device_action": lambda: self._application_service.esphome_device_action(payload),
            "application.esphome_device_location_action": lambda: self._application_service.esphome_device_location_action(payload),
            "application.esphome_credentials": lambda: self._application_service.esphome_credentials(),
            "application.set_esphome_credential": lambda: self._application_service.set_esphome_credential(payload),
            "application.esphome_credential_impact": lambda: self._application_service.esphome_credential_impact(payload.get("provider_id", "")),
            "application.remove_esphome_credential": lambda: self._application_service.remove_esphome_credential(payload),
            "application.esphome_candidates": lambda: self._application_service.esphome_candidates(),
            "application.esphome_discovery_action": lambda: self._application_service.esphome_discovery_action(payload),
            "application.esphome_candidate_proposal": lambda: self._application_service.esphome_candidate_proposal(payload),
            "application.esphome_test_connection": lambda: self._application_service.esphome_test_connection(payload),
            "application.configure_esphome_candidate": lambda: self._application_service.configure_esphome_candidate(payload),
            "application.mqtt_discovery_candidates": lambda: self._application_service.mqtt_discovery_candidates(),
            "application.mqtt_discovery_action": lambda: self._application_service.mqtt_discovery_action(payload),
            "application.update_config": lambda: self._application_service.update_config(payload),
            "application.configure_runtime": lambda: self._application_service.configure_runtime(payload),
            "application.configure_stt": lambda: self._application_service.configure_stt(payload),
            "application.configure_tts": lambda: self._application_service.configure_tts(payload),
            "application.configure_audio_output": lambda: self._application_service.configure_audio_output(payload),
            "application.configure_backgrounds": lambda: self._application_service.configure_backgrounds(payload),
            "application.configure_eyes": lambda: self._application_service.configure_eyes(payload),
            "application.mcp_settings": lambda: self._application_service.mcp_settings(),
            "application.configure_mcp": lambda: self._application_service.configure_mcp(payload),
            "application.controller_status": lambda: self._application_service.controller_status(),
            "application.controller_serial_ports": lambda: self._application_service.controller_serial_ports(),
            "application.controller_recent_messages": lambda: self._application_service.controller_recent_messages(),
            "application.clear_controller_recent_messages": lambda: self._application_service.clear_controller_recent_messages(),
            "application.request_admin_password_recovery": lambda: self._application_service.request_admin_password_recovery(),
            "application.verify_admin_recovery_code": lambda: self._application_service.verify_admin_recovery_code(payload.get("code")),
            "application.clear_admin_overlay": lambda: self._application_service.clear_admin_overlay(),
            "application.get_admin_network_info": lambda: self._application_service.get_admin_network_info(),
            "application.show_admin_access_overlay": lambda: self._application_service.show_admin_access_overlay(),
            "application.configure_eye_safe_layer": lambda: self._application_service.configure_eye_safe_layer(payload),
            "application.skins": lambda: self._application_service.skins(),
            "application.create_skin": lambda: self._application_service.create_skin(payload),
            "application.delete_skin": lambda: self._application_service.delete_skin(payload.get("id")),
            "application.preview_skin": lambda: self._application_service.preview_skin(payload.get("id")),
            "application.apply_skin": lambda: self._application_service.apply_skin(payload.get("id")),
            "application.import_skin": lambda: self._application_service.import_skin(payload),
            "application.export_skin": lambda: self._application_service.export_skin(payload.get("id")),
            "application.appearance_preview": lambda: self._application_service.appearance_preview(payload),
            "application.configure_state_effects": lambda: self._application_service.configure_state_effects(payload),
            "application.background_assets": lambda: self._application_service.background_assets(),
            "application.upload_background": lambda: self._application_service.upload_background(payload),
            "application.delete_background": lambda: self._application_service.delete_background(payload.get("name")),
            "application.expression": lambda: self._application_service.set_expression(payload.get("expression")),
            "application.set_state": lambda: self._application_service.set_state(payload.get("state")),
            "application.visual_source": lambda: self._application_service.set_visual_source(payload.get("source")),
            "application.signal_user": lambda: self._application_service.signal_user(payload.get("signal")),
        }
        if name not in handlers or not isinstance(payload, (dict, type(None))):
            return {"ok": False, "error": "Unsupported application operation."}
        agent_operation = name in {"application.agents", "application.agent_skins", "application.create_agent", "application.update_agent", "application.set_default_agent", "application.delete_agent", "application.create_agent_credential", "application.rotate_agent_credential", "application.revoke_agent_credential", "application.presentation_owner", "application.set_presentation_owner", "application.clear_presentation_owner", "application.effective_skin", "application.presentation_activation", "application.appearance_arbitration", "application.appearance_mode", "application.set_appearance_mode", "application.anonymous_mcp_appearance", "application.set_anonymous_mcp_appearance"}
        if (agent_operation and self._agent_management_service is None) or (not agent_operation and (self._application_service is None or not getattr(self, "_application_ready", True))):
            return {"ok": False, "error": {
                "code": "service_unavailable",
                "message": "PHOS runtime command service is starting. Retry shortly.",
                "details": {"reason": "runtime_starting"},
            }, "status": 503}
        try:
            return {"ok": True, "result": handlers[name]()}
        except Exception as error:
            document = getattr(error, "document", None)
            if document is not None:
                return {"ok": False, **document(), "status": getattr(error, "status", 400)}
            logging.getLogger(__name__).exception(
                "PHOS APPLICATION: operation=%s failed exception_type=%s message=%s",
                name, type(error).__name__, str(error)[:256])
            return {"ok": False, "error": {"code": "internal_error",
                    "message": "PHOS could not process the request.",
                    "details": {"operation": name}}, "status": 500}
