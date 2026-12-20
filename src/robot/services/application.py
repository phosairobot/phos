# SPDX-License-Identifier: Apache-2.0
"""Semantic PHOS commands and read models.

This module deliberately knows only Core, BehaviorEngine, lifecycle and the
runtime's read-only snapshot boundary.  HTTP, WebSocket, voice and MCP adapters
must use this service instead of reaching into device providers or renderers.
"""
from __future__ import annotations

import asyncio
from enum import Enum
import logging
import math
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime, timezone
import platform
import time
import os
import tempfile
import re
from threading import RLock
from typing import Any, Callable
from pathlib import Path

from robot.core import Event, RobotState
from robot.core.state import InvalidStateTransition, allowed_next_states, transition_graph, writable_states
from robot.semantics import VisualSource
from robot.core.environmental import AirQualityOverlay, EnvironmentalState, TemperatureOverlay
from robot.core.runtime import STATE_CHANGED
from robot.core.behavior_engine import ENVIRONMENTAL_STATE_CHANGED, IMU_MOTION_STATE
from robot.core.agent_visual_state import EyeIntent
from robot.core.presence import PRESENCE_CHANGED, PERSON_ENTERED, PERSON_LEFT
from robot.core.attention import (ATTENTION_CHANGED, ATTENTION_TARGET_ACQUIRED,
                                  ATTENTION_TARGET_CHANGED, ATTENTION_TARGET_LOST)
from robot.vision.pipeline import CameraSnapshot, OBSERVED_EXPRESSION_CHANGED
from robot.vision.object_awareness import (ObjectAwarenessBusy, ObjectAwarenessFailure,
                                           ObjectAwarenessTimeout, ObjectAwarenessUnavailable)
from robot.core.expression_reaction import (EXPRESSION_REACTION_STARTED, EXPRESSION_REACTION_COMPLETED,
                                            EXPRESSION_REACTION_SUPPRESSED)
from robot.core.touch import TOUCH_EVENT_NAMES
from robot.voice.session import (VOICE_ERROR, VOICE_LISTENING_STARTED, VOICE_SESSION_CANCELLED, VOICE_SPEECH_ENDED,
                                 VOICE_SPEECH_STARTED, VOICE_TRANSCRIPTION_COMPLETED, VOICE_TRANSCRIPTION_STARTED, VOICE_EMPTY_UTTERANCE)
from robot.interaction import (INTERACTION_INTENT_RESOLVED, INTERACTION_INTENT_UNRESOLVED,
                               INTERACTION_RESOLUTION_FAILED)
from robot.voice.capture import CaptureDeviceUnavailable, UnsupportedCaptureRate
from robot.voice.normalization import SpeechTextNormalizer
from robot.voice.tts import TTSBusyError, TTSConfigurationError, TTSProviderError, TTSError
from robot.voice import AudioOutputProviderFactory, STTProviderFactory, TTSProviderFactory
from robot.config import ConfigurationError, RuntimeConfig
from robot.lifecycle import changed_fields
from robot.admin_access import RecoveryState
from robot.services.physical_context import SemanticPhysicalContextService
from robot.services.external_physical import ExternalPhysicalObservationService
from robot.services.physical_assessment import PhysicalContextAssessmentService
from robot.services.current_physical_assessments import build_current_assessments
from robot.services.semantic_events import SemanticEvent, SemanticEventPublisher, SemanticSubscription
from robot.services.temporal_history import TemporalHistoryService
from robot.services.agent_permissions import AgentApplicationService
from robot.motion import MotionState
from robot.ui.state import FaceExpression
from robot.ui.skins import (SkinRepository, appearance_snapshot, apply_appearance_snapshot,
                            appearance_semantically_matches, available_appearance_snapshot,
                            validate_appearance_snapshot)
from robot.physical import PHYSICAL_OBSERVATION, PhysicalObservation

logger = logging.getLogger(__name__)

_MAX_BACKGROUND_DIMENSIONS = (1920, 1080)


def _header_image_details(content: bytes) -> tuple[str, int, int] | None:
    """Return a conservatively parsed PNG/JPEG header when OpenCV is absent."""
    if content.startswith(b"\x89PNG\r\n\x1a\n") and len(content) >= 24 and content[12:16] == b"IHDR":
        width, height = int.from_bytes(content[16:20], "big"), int.from_bytes(content[20:24], "big")
        return (".png", width, height) if width and height else None
    if not content.startswith(b"\xff\xd8"):
        return None
    offset = 2
    while offset + 9 <= len(content):
        if content[offset] != 0xFF:
            return None
        while offset < len(content) and content[offset] == 0xFF:
            offset += 1
        marker = content[offset]
        offset += 1
        if marker in {0xD8, 0xD9}:
            continue
        if offset + 2 > len(content):
            return None
        length = int.from_bytes(content[offset:offset + 2], "big")
        if length < 2 or offset + length > len(content):
            return None
        if marker in {*range(0xC0, 0xC4), *range(0xC5, 0xC8), *range(0xC9, 0xCC), *range(0xCD, 0xD0)}:
            height, width = int.from_bytes(content[offset + 3:offset + 5], "big"), int.from_bytes(content[offset + 5:offset + 7], "big")
            return (".jpg", width, height) if width and height else None
        offset += length
    return None

_speech_text_normalizer = SpeechTextNormalizer()

STATE_COMMAND_TIMEOUT_SECONDS = 2.0


# These are enum members, not duplicated wire values. ERROR is lifecycle-only;
# the current visual-event command deliberately supports only reactions that the
# BehaviorEngine maps from a semantic expression event.
WRITABLE_ROBOT_STATES = writable_states()
WRITABLE_EXPRESSIONS = (FaceExpression.NEUTRAL, FaceExpression.HAPPY, FaceExpression.CURIOUS,
                        FaceExpression.SURPRISED, FaceExpression.SAD, FaceExpression.ANGRY,
                        FaceExpression.FOCUSED, FaceExpression.TIRED, FaceExpression.CONFUSED,
                        FaceExpression.SCARED, FaceExpression.SKEPTICAL)
WRITABLE_VISUAL_SOURCES = tuple(VisualSource)


@dataclass(frozen=True)
class CommandDefinition:
    """The canonical validation and transport contract for one semantic command."""

    method: str
    endpoint: str
    field: str
    allowed_members: tuple[Enum, ...]

    @property
    def allowed_values(self) -> list[str]:
        return [item.value for item in self.allowed_members]


# This registry is the sole application-level rule for semantic command input.
# The web capabilities document is projected from it and command handlers
# validate against it; adapters therefore do not maintain parallel enum lists.
COMMANDS = {
    "set_robot_state": CommandDefinition("POST", "/api/v1/state", "state", WRITABLE_ROBOT_STATES),
    "set_expression": CommandDefinition("POST", "/api/v1/expression", "expression", WRITABLE_EXPRESSIONS),
    "set_visual_source": CommandDefinition("POST", "/api/v1/visual-source", "source", WRITABLE_VISUAL_SOURCES),
}

OVERLAY_COMMANDS = {
    "set_overlay": {"method": "POST", "endpoint": "/api/v1/overlay", "fields": {
        "temperature": {"allowed_values": [item.value for item in TemperatureOverlay]},
        "air_quality": {"allowed_values": [item.value for item in AirQualityOverlay]},
        "duration_ms": {"type": "integer", "optional": True},
    }},
    "clear_overlay": {"method": "DELETE", "endpoint": "/api/v1/overlay"},
}

# Canonical semantic LED signal vocabulary. Adapters must reuse this rather
# than inferring hardware animations or maintaining a second enum.
USER_SIGNAL_INTENTS = frozenset({"success", "warning", "error", "attention"})


class ApplicationError(Exception):
    """A stable adapter-safe error."""
    def __init__(self, code: str, message: str, details: dict | None = None, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.details, self.status = code, message, details or {}, status

    def document(self) -> dict:
        return {"error": {"code": self.code, "message": self.message, "details": self.details}}


@dataclass(frozen=True)
class SpeechConfigurationResult:
    configured_provider: str | None
    active_provider: str | None
    enabled: bool
    available: bool
    def document(self): return asdict(self)


class RemoteApplicationService:
    """Web-worker proxy for the parent-owned application service."""
    def __init__(self, lifecycle):
        self._lifecycle = lifecycle
        self._listeners, self._last = [], {}

    def _call(self, name, payload=None):
        response = self._lifecycle.execute(f"application.{name}", payload)
        if response.get("ok"):
            # Lifecycle transport can carry a provider snapshot containing a
            # non-finite float.  JSON has no representation for it; expose it
            # as unavailable rather than emitting invalid browser JSON.
            return PhosApplicationService._plain(response["result"])
        error = response.get("error", {})
        if name in {"presence", "attention"}:
            logger.debug("%s API: available=%s service=%s state=%s reason=%s", name.upper(), False,
                         type(self._lifecycle).__name__, None, error)
        if isinstance(error, dict):
            raise ApplicationError(error.get("code", "runtime_error"), error.get("message", "PHOS request failed."),
                                   error.get("details", {}), response.get("status", 400))
        raise ApplicationError("service_unavailable", error, status=response.get("status", 503))

    def status(self): return self._call("status")
    def robot_state(self): return self._call("state")
    def environment(self): return self._call("environment")
    def motion(self): return self._call("motion")
    def presence(self): return self._call("presence")
    def attention(self): return self._call("attention")
    def voice(self): return self._call("voice")
    def start_listening(self): return self._call("start_listening")
    def stop_listening(self): return self._call("stop_listening")
    def cancel_voice_session(self): return self._call("cancel_voice_session")
    def speak(self, text): return self._call("speak", {"text": text})
    def observed_expression(self): return self._call("observed_expression")
    def health(self): return self._call("health")
    def capabilities(self): return self._call("capabilities")
    def config(self): return self._call("config")
    def mqtt_explorer(self, value): return self._call("mqtt_explorer", value)
    def configure_mqtt(self, value): return self._call("configure_mqtt", value)
    def mqtt_test_connection(self, value): return self._call("mqtt_test_connection", value)
    def mqtt_diagnostics(self): return self._call("mqtt_diagnostics")
    def mqtt_discovery_candidates(self): return self._call("mqtt_discovery_candidates")
    def mqtt_discovery_action(self, value): return self._call("mqtt_discovery_action", value)
    def esphome_devices(self): return self._call("esphome_devices")
    def esphome_mapping_options(self): return self._call("esphome_mapping_options")
    def configure_esphome(self, value): return self._call("configure_esphome", value)
    def esphome_mapping_action(self, value): return self._call("esphome_mapping_action", value)
    def esphome_mapping_batch(self, value): return self._call("esphome_mapping_batch", value)
    def esphome_device_action(self, value): return self._call("esphome_device_action", value)
    def esphome_device_location_action(self, value): return self._call("esphome_device_location_action", value)
    def esphome_credentials(self): return self._call("esphome_credentials")
    def set_esphome_credential(self, value): return self._call("set_esphome_credential", value)
    def esphome_credential_impact(self, provider_id): return self._call("esphome_credential_impact", {"provider_id": provider_id})
    def remove_esphome_credential(self, value): return self._call("remove_esphome_credential", value)
    def esphome_candidates(self): return self._call("esphome_candidates")
    def esphome_discovery_action(self, value): return self._call("esphome_discovery_action", value)
    def esphome_candidate_proposal(self, value): return self._call("esphome_candidate_proposal", value)
    def esphome_test_connection(self, value): return self._call("esphome_test_connection", value)
    def configure_esphome_candidate(self, value): return self._call("configure_esphome_candidate", value)
    def update_config(self, value): return self._call("update_config", value)
    def configure_runtime(self, value): return self._call("configure_runtime", value)
    def configure_stt(self, value): return self._call("configure_stt", value)
    def configure_tts(self, value): return self._call("configure_tts", value)
    def configure_audio_output(self, value): return self._call("configure_audio_output", value)
    def configure_backgrounds(self, value): return self._call("configure_backgrounds", value)
    def configure_eyes(self, value): return self._call("configure_eyes", value)
    def mcp_settings(self): return self._call("mcp_settings")
    def configure_mcp(self, value): return self._call("configure_mcp", value)
    def controller_status(self): return self._call("controller_status")
    def controller_serial_ports(self): return self._call("controller_serial_ports")
    def controller_recent_messages(self): return self._call("controller_recent_messages")
    def clear_controller_recent_messages(self): return self._call("clear_controller_recent_messages")
    def request_admin_password_recovery(self): return self._call("request_admin_password_recovery")
    def verify_admin_recovery_code(self, value): return self._call("verify_admin_recovery_code", {"code": value})
    def clear_admin_overlay(self): return self._call("clear_admin_overlay")
    def get_admin_network_info(self): return self._call("get_admin_network_info")
    def show_admin_access_overlay(self): return self._call("show_admin_access_overlay")
    def configure_eye_safe_layer(self, value): return self._call("configure_eye_safe_layer", value)
    def skins(self): return self._call("skins")
    def create_skin(self, value): return self._call("create_skin", value)
    def delete_skin(self, value): return self._call("delete_skin", {"id": value})
    def preview_skin(self, value): return self._call("preview_skin", {"id": value})
    def apply_skin(self, value): return self._call("apply_skin", {"id": value})
    def import_skin(self, value): return self._call("import_skin", value)
    def export_skin(self, value): return self._call("export_skin", {"id": value})
    def appearance_preview(self, value): return self._call("appearance_preview", value)
    def configure_state_effects(self, value): return self._call("configure_state_effects", value)
    def background_assets(self): return self._call("background_assets")
    def upload_background(self, value): return self._call("upload_background", value)
    def delete_background(self, value): return self._call("delete_background", {"name": value})
    def set_expression(self, value): return self._call("expression", {"expression": value})
    def set_state(self, value):
        started_at = time.monotonic()
        logger.debug("PHOS COMMAND: state target=%s request_received", value)
        logger.debug("PHOS COMMAND: state target=%s submitted_ms=0.0", value)
        result = self._call("set_state", {"state": value})
        logger.debug("PHOS COMMAND: state target=%s response_ms=%.1f", value,
                    (time.monotonic() - started_at) * 1000)
        return result
    def set_visual_source(self, value): return self._call("visual_source", {"source": value})
    def signal_user(self, value): return self._call("signal_user", {"signal": value})
    def overlay(self): return self._call("overlay")
    def set_overlay(self, value): return self._call("set_overlay", value)
    def clear_overlay(self): return self._call("clear_overlay")
    def subscribe(self, listener):
        self._listeners.append(listener)
        def unsubscribe():
            if listener in self._listeners:
                self._listeners.remove(listener)
        return unsubscribe

    def emit_snapshot_changes(self):
        """Bridge the parent snapshot into bounded events for a WSGI worker.

        The process channel cannot carry a permanently subscribed callback. The
        SSE endpoint invokes this at its 15-second keepalive boundary, so a
        connected browser gets only changed semantic snapshots, never raw
        provider readings or a second high-rate polling loop.
        """
        try:
            current = self.status()
            payloads = {
                "robot_state_changed": current.get("robot", {}),
                "visual_state_changed": current.get("visual", {}),
                "environmental_state_changed": current.get("environment", {}),
                "sensors_changed": current.get("sensors", {}),
                "motion_state_changed": current.get("motion", {}),
                "health_changed": current.get("health", {}),
                "overlay_changed": current.get("overlay", {}),
                "presence_changed": current.get("presence", {}),
                "attention_changed": current.get("attention", {}),
                "observed_expression_changed": current.get("observed_expression", {}),
                "expression_reaction_changed": current.get("expression_reaction", {}),
                "voice_changed": current.get("voice", {}),
            }
        except ApplicationError:
            return
        for event_type, payload in payloads.items():
            frozen = repr(payload)
            if self._last.get(event_type) == frozen:
                continue
            self._last[event_type] = frozen
            if event_type == "observed_expression_changed":
                logger.debug("EXPR SSE SNAPSHOT: available=%s label=%s confidence=%s",
                            payload.get("available"), payload.get("label"), payload.get("confidence"))
            if event_type == "expression_reaction_changed":
                logger.debug("SSE OUT: type=%s payload=%s", event_type, payload)
            event = {"type": event_type,
                     "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                     "payload": payload}
            for listener in tuple(self._listeners):
                listener(event)
        # A separate WSGI worker receives snapshots over the bounded lifecycle
        # channel.  Convert only a newly observed completed gesture into the
        # same edge event emitted by an in-process application service.
        touch = current.get("touch", {})
        touch_key = touch.get("last_event_at")
        kind = touch.get("last_event")
        if touch_key is not None and kind in TOUCH_EVENT_NAMES and self._last.get("touch_gesture") != touch_key:
            self._last["touch_gesture"] = touch_key
            payload = {key: touch.get(key) for key in ("x", "y", "normalized_x", "normalized_y", "duration_ms")}
            payload["kind"] = kind
            event = {"type": TOUCH_EVENT_NAMES[kind],
                     "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"), "payload": payload}
            for listener in tuple(self._listeners):
                listener(event)


class PhosApplicationService:
    """Small provider-neutral command boundary for a running PHOS instance."""

    def invalidate_mqtt_approval(self, provider_id, candidate_id, revision, *, provider=None):
        """Persist a known discovery revision change through canonical configuration."""
        if self._lifecycle is None:
            raise RuntimeError("configuration_unavailable")
        with self._mqtt_review_lock:
            if provider is not None and (provider.retired or provider not in self._runtime._mqtt_providers):
                return
            document = self._lifecycle.config_repository.load().to_dict()
            broker = next((b for b in document["mqtt"]["brokers"] if b["id"] == provider_id), None)
            if broker is None:
                return
            approval = next((a for a in broker.get("discovery_approvals", []) if a["candidate_id"] == candidate_id), None)
            if approval is None or approval["revision"] != revision or approval.get("invalidated"):
                return
            # The provider has already fenced this source before requesting
            # durable invalidation. Remove its latest value immediately so a
            # delayed event or a persistence retry cannot expose it through
            # the external-observation read model.
            self._external_observations.revoke(
                provider_id, f"{provider_id}/discovery-{candidate_id}"
            )
            approval["invalidated"] = True
            config = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
            self._lifecycle.config_repository.save(config)

    def mqtt_discovery_candidates(self):
        """Expose bounded metadata through the administrator application boundary."""
        candidates = [candidate for provider in getattr(self._runtime, "_mqtt_providers", ())
                      for candidate in provider.discovery_candidates()]
        if self._lifecycle is not None:
            brokers = self._lifecycle.config_repository.load().to_dict()["mqtt"]["brokers"]
            approvals = {(b["id"], a["candidate_id"]): a for b in brokers for a in b.get("discovery_approvals", [])}
            for candidate in candidates:
                candidate["approval"] = approvals.get((candidate["provider_id"], candidate["candidate_id"]))
                provider = next((p for p in getattr(self._runtime, "_mqtt_providers", ()) if p.provider_id == candidate["provider_id"]), None)
                runtime_status = provider.discovery_runtime_status(candidate["candidate_id"]) if provider else "pending_activation"
                candidate["runtime_status"] = runtime_status if candidate["approval"] or runtime_status in {"revoked", "reconciliation_pending"} else "pending_review"
                candidate["runtime_info"] = provider.discovery_runtime_info(candidate["candidate_id"]) if provider else {"connection": "disconnected", "availability": "unknown", "freshness": "unknown"}
            present = {(c["provider_id"], c["candidate_id"]) for c in candidates}
            for (provider_id, candidate_id), approval in approvals.items():
                if (provider_id, candidate_id) not in present:
                    candidates.append({"provider_id": provider_id, "candidate_id": candidate_id,
                        "config_topic": approval["config_topic"], "component_id": approval["component_id"],
                        "revision": approval["revision"], "metadata": {"name": approval["display_name"]},
                        "mapping": approval["mapping"], "diagnostic": "not_currently_discovered",
                        "edit": None, "rejected": False, "approval": approval})
                    provider = next((p for p in getattr(self._runtime, "_mqtt_providers", ()) if p.provider_id == provider_id), None)
                    candidates[-1]["runtime_status"] = provider.discovery_runtime_status(candidate_id) if provider else "pending_activation"
                    candidates[-1]["runtime_info"] = provider.discovery_runtime_info(candidate_id) if provider else {"connection": "disconnected", "availability": "unknown", "freshness": "unknown"}
        return candidates

    def mqtt_explorer(self, request):
        """Admin-only adapter calls this through the lifecycle channel, never MCP."""
        from robot.hardware.mqtt_explorer import TopicExplorer, validate_filter
        from robot.hardware.mqtt_provider import MqttPhysicalProvider
        from robot.secrets import SecretsService
        if self._lifecycle is None or not isinstance(request, dict):
            raise ApplicationError("service_unavailable", "Topic Explorer is unavailable.", status=503)
        action = request.get("action")
        if action not in {"start", "stop", "status"}:
            raise ApplicationError("invalid_request", "Invalid Topic Explorer operation.")
        loop = self._runtime._loop
        if loop is None or self._runtime._stopping or not self._runtime._started:
            raise ApplicationError("service_unavailable", "PHOS runtime is unavailable.", status=503)
        async def operation():
            explorer = getattr(self._runtime, "_mqtt_explorer", None)
            if explorer is None:
                base_dir = self._lifecycle.path.parent
                def provider_factory(settings):
                    return MqttPhysicalProvider(self._core, settings,
                        secrets_factory=lambda: (getattr(self._runtime, "_secrets_service", None) or SecretsService(base_dir / ".phos-secrets")),
                        base_dir=base_dir)
                explorer = TopicExplorer(self._core, provider_factory)
                self._runtime._mqtt_explorer = explorer
            if action == "stop":
                return await explorer.stop()
            if action == "status":
                return explorer.status()
            return await explorer.start(broker, request.get("filter"), request.get("confirm_broad") is True)
        try:
            if action == "start":
                validate_filter(request.get("filter"), request.get("confirm_broad") is True)
                document = self._lifecycle.config_repository.load().to_dict()
                broker = next((b for b in document["mqtt"]["brokers"] if b["id"] == request.get("broker_id")), None)
                if broker is None:
                    raise ApplicationError("invalid_broker", "Choose a configured MQTT broker.")
            return asyncio.run_coroutine_threadsafe(operation(), loop).result(timeout=8)
        except ValueError as error:
            raise ApplicationError("invalid_inspection", str(error)) from error

    def mqtt_authorization_settings(self):
        """Snapshot runtime-only invalidation fences, including failed writes."""
        return [provider.configuration for provider in getattr(self._runtime, "_mqtt_providers", ())]

    def configure_mqtt(self, request):
        """Serialize broker saves/reviews in the parent, with optimistic revision."""
        import hashlib
        import json
        from robot.mqtt_config import preserve_mqtt_authorization
        if (self._lifecycle is None or not isinstance(request, dict)
                or set(request) not in ({"mqtt", "revision"}, {"mqtt", "revision", "mapping_locations"})):
            raise ApplicationError("invalid_request", "MQTT configuration and revision are required.")
        if not isinstance(request["mqtt"], dict) or not isinstance(request["mqtt"].get("brokers"), list):
            raise ApplicationError("invalid_request", "MQTT configuration is invalid.")
        # Lifecycle dispatch already takes this lock; direct service callers use
        # the same order. Discovery review never waits for the lifecycle lock.
        with self._lifecycle._lock, self._mqtt_review_lock:
            previous = self._lifecycle.config_repository.load().to_dict()
            revision = hashlib.sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest()
            if request["revision"] != revision:
                raise ApplicationError("stale_configuration", "Configuration changed. Reload before saving.", status=409)
            document = dict(previous, mqtt=request["mqtt"])
            try:
                # Validate the requested broker shape before comparing source
                # selectors; malformed requests must fail before any save.
                document["mqtt"] = RuntimeConfig.from_dict(
                    document, base_dir=self._lifecycle.path.parent).to_dict()["mqtt"]
                old_sources = {(broker["id"], source["id"])
                               for broker in previous["mqtt"]["brokers"]
                               for source in broker["sources"]}
                old_sources.update((broker["id"], approval["mapping"]["id"])
                                   for broker in previous["mqtt"]["brokers"]
                                   for approval in broker.get("discovery_approvals", []))
                new_sources = {(broker["id"], source["id"])
                               for broker in request["mqtt"]["brokers"]
                               for source in broker["sources"]}
                new_sources.update((broker["id"], approval["mapping"]["id"])
                                   for broker in request["mqtt"]["brokers"]
                                   for approval in broker.get("discovery_approvals", []))
                removed_brokers = ({broker["id"] for broker in previous["mqtt"]["brokers"]} -
                                   {broker["id"] for broker in request["mqtt"]["brokers"]})
                spatial = dict(previous["physical_context"])
                spatial["source_locations"] = [item for item in spatial["source_locations"]
                    if item["provider_id"] not in removed_brokers
                    and (item["provider_id"], item["source_key"]) not in (old_sources - new_sources)]
                selection = request.get("mapping_locations")
                if selection is not None:
                    if (not isinstance(selection, dict) or set(selection) != {"provider_id", "assignments"}
                            or not isinstance(selection["provider_id"], str)
                            or not isinstance(selection["assignments"], dict)):
                        raise ApplicationError("invalid_location", "MQTT source locations are invalid.")
                    provider_id = selection["provider_id"]
                    locations = {item["id"] for item in spatial["locations"]}
                    assignments = selection["assignments"]
                    if (any(device["id"] == provider_id for device in previous["esphome"]["devices"])
                            or any(not isinstance(key, str) or (provider_id, key) not in new_sources
                           or not isinstance(value, str) or (value and value not in locations)
                           for key, value in assignments.items())):
                        raise ApplicationError("invalid_location", "Select a configured location or Unassigned.")
                    selected = {(provider_id, key) for key in assignments}
                    spatial["source_locations"] = [item for item in spatial["source_locations"]
                        if (item["provider_id"], item["source_key"]) not in selected]
                    spatial["source_locations"].extend(
                        {"provider_id": provider_id, "source_key": key, "location_id": value}
                        for key, value in assignments.items() if value)
                document["physical_context"] = spatial
                candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
                document["mqtt"] = preserve_mqtt_authorization(previous["mqtt"], candidate.to_dict()["mqtt"],
                    runtime=self.mqtt_authorization_settings())
                candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
                if selection is not None and document["mqtt"] == previous["mqtt"]:
                    self._lifecycle.config_repository.save(candidate)
                    result = {"saved": True, "ok": True}
                else:
                    result = self._lifecycle.apply_mqtt_settings(candidate)
            except ConfigurationError as error:
                raise ApplicationError("invalid_configuration", "MQTT configuration is invalid.") from error
            except OSError as error:
                raise ApplicationError("persistence_failed", "MQTT configuration could not be saved.", status=503) from error
            return {"saved": result.get("saved", False), "applied": result.get("ok", False),
                    "error": result.get("error"), "errors": result.get("errors", {})}

    def esphome_devices(self):
        desired = self._lifecycle.config_repository.load().to_dict()["esphome"] if self._lifecycle else {"enabled": False, "devices": []}
        providers = {item.provider_id: item for item in getattr(self._runtime, "_esphome_providers", ())}
        # Use the same filtered projection exposed as physical context.  It is
        # the authorization and lifecycle fence for accepted observations; the
        # administrator inventory must not read provider callbacks directly.
        observations = self._external_observations.document(
            self._external_source_state_reader(desired.get("devices", ()), esphome_enabled=desired.get("enabled", False)))
        devices = []
        for item in desired["devices"]:
            provider = providers.get(item["id"])
            mappings = []
            for mapping in item["mappings"]:
                entry = {key: mapping[key] for key in ("id", "entity_key", "entity_type", "display_name", "quantity", "unit", "enabled", "stale_after_seconds")}
                pending = (item["id"], mapping["id"]) in self._esphome_pending_authorization
                expected_type = "BinarySensor" if mapping["entity_type"] == "binary_sensor" else "Sensor"
                inventory = provider.inventory() if provider and not provider.retired else ()
                entry["authorization"] = ("pending_reconciliation" if pending else "authorized" if mapping["enabled"] else "unauthorized")
                entry["authorization_eligible"] = bool(item["enabled"] and provider and not provider.retired
                                                        and (provider.diagnostics() or {}).get("connection") == "connected"
                                                        and any(entity.get("key") == mapping["entity_key"]
                                                                and entity.get("entity_type") == expected_type for entity in inventory))
                prefix = f"{item['id']}/{mapping['id']}/"
                observation = next((candidate for candidate in observations
                                    if candidate.get("provider", {}).get("id") == item["id"]
                                    and candidate.get("source_id", "").startswith(prefix)
                                    and candidate.get("entity_id") == str(mapping["entity_key"])), None)
                if observation is not None:
                    # Keep this administrative read model small and detached.
                    # The context projection has already hidden stale or
                    # unavailable values and excluded unauthorized sources.
                    entry["observation"] = {key: observation.get(key) for key in
                                            ("value", "unit", "status", "available", "fresh",
                                             "age_seconds", "received_at", "authorization")}
                mappings.append(entry)
            devices.append({"id": item["id"], "display_name": item["display_name"], "enabled": item["enabled"],
                            "host": item["host"], "port": item["port"], "encryption_key_ref": item["encryption_key_ref"],
                            "configured": True, "applied": bool(provider and not provider.retired),
                            "diagnostics": provider.diagnostics() if provider and not provider.retired else None,
                            "inventory": provider.inventory() if provider and not provider.retired else [],
                            "mappings": mappings})
        return {"enabled": desired["enabled"], "devices": devices}

    def esphome_mapping_options(self):
        """Detached options supported by the canonical ESPHome validator."""
        from robot.esphome_config import _BINARY
        from robot.physical import MEASUREMENT_UNITS
        return {"numeric": {quantity: unit for quantity, unit in MEASUREMENT_UNITS.items()},
                "binary": {quantity: sorted(values) for quantity, values in _BINARY.items()}}

    def configure_esphome(self, request):
        if (self._lifecycle is None or not isinstance(request, dict)
                or set(request) not in ({"esphome", "revision"}, {"esphome", "revision", "mapping_locations"})):
            raise ApplicationError("invalid_request", "ESPHome configuration and revision are required.")
        import hashlib, json
        with self._lifecycle._lock:
            previous = self._lifecycle.config_repository.load().to_dict()
            revision = hashlib.sha256(json.dumps(previous, sort_keys=True).encode()).hexdigest()
            if request["revision"] != revision:
                raise ApplicationError("stale_configuration", "Configuration changed. Reload before saving.", status=409)
            try:
                # Deleting a mapping (or its whole device) retires its stable
                # spatial selector. Keep this in the same validated YAML write
                # as the ESPHome change so a reused ID cannot inherit it.
                old_mappings = {(device["id"], mapping["id"])
                                for device in previous["esphome"]["devices"] for mapping in device["mappings"]}
                new_mappings = {(device["id"], mapping["id"])
                                for device in request["esphome"]["devices"] for mapping in device["mappings"]}
                removed = old_mappings - new_mappings
                updated = dict(previous, esphome=request["esphome"])
                if removed:
                    spatial = dict(previous["physical_context"])
                    spatial["source_locations"] = [assignment for assignment in spatial["source_locations"]
                        if (assignment["provider_id"], assignment["source_key"]) not in removed]
                    updated["physical_context"] = spatial
                selections = request.get("mapping_locations")
                if selections is not None:
                    if (not isinstance(selections, dict) or set(selections) != {"provider_id", "assignments"}
                            or not isinstance(selections["provider_id"], str) or not isinstance(selections["assignments"], dict)):
                        raise ApplicationError("invalid_location", "Mapping locations are invalid.")
                    provider_id = selections["provider_id"]
                    locations = {item["id"] for item in previous["physical_context"]["locations"]}
                    selected = selections["assignments"]
                    if (any(not isinstance(key, str) or (provider_id, key) not in new_mappings
                            or not isinstance(value, str) or (value and value not in locations)
                            for key, value in selected.items())
                            or any(broker["id"] == provider_id for broker in previous["mqtt"]["brokers"])):
                        raise ApplicationError("invalid_location", "Select a configured location for each mapping.")
                    spatial = dict(updated["physical_context"])
                    spatial["source_locations"] = [item for item in spatial["source_locations"]
                        if (item["provider_id"], item["source_key"]) not in {(provider_id, key) for key in selected}]
                    spatial["source_locations"].extend({"provider_id": provider_id, "source_key": key, "location_id": value}
                        for key, value in selected.items() if value)
                    updated["physical_context"] = spatial
                candidate = RuntimeConfig.from_dict(updated, base_dir=self._lifecycle.path.parent)
                self._lifecycle.config_repository.save(candidate)
                result = self._runtime.apply_esphome(candidate)
                if not result.get("ok"):
                    raise ApplicationError("runtime_application_failed", "ESPHome providers could not be applied.", result.get("errors", {}), 503)
                self._lifecycle.active["esphome"] = result["active"]
            except ConfigurationError as error:
                raise ApplicationError("invalid_configuration", "ESPHome configuration is invalid.") from error
            except OSError as error:
                raise ApplicationError("persistence_failed", "ESPHome configuration could not be saved.", status=503) from error
            return {"saved": True, "applied": True, "active": result["active"]}

    def esphome_mapping_action(self, request):
        if not isinstance(request, dict) or not {"provider_id", "mapping_id", "action", "revision"} <= set(request):
            raise ApplicationError("invalid_request", "ESPHome mapping request is invalid.")
        document = self._lifecycle.config_repository.load().to_dict() if self._lifecycle else None
        if document is None:
            raise ApplicationError("service_unavailable", "ESPHome administration requires lifecycle service.", status=503)
        device = next((item for item in document["esphome"]["devices"] if item["id"] == request["provider_id"]), None)
        if device is None: raise ApplicationError("provider_not_found", "ESPHome device is not configured.", status=404)
        mapping = next((item for item in device["mappings"] if item["id"] == request["mapping_id"]), None)
        action = request["action"]
        if action in {"approve", "reapprove", "enable"} and mapping is not None:
            provider = next((item for item in getattr(self._runtime, "_esphome_providers", ())
                             if item.provider_id == request["provider_id"] and not item.retired), None)
            expected_type = "BinarySensor" if mapping["entity_type"] == "binary_sensor" else "Sensor"
            inventory = provider.inventory() if provider is not None else ()
            if (not device["enabled"] or provider is None or provider.diagnostics().get("connection") != "connected"
                    or not any(item.get("key") == mapping["entity_key"] and item.get("entity_type") == expected_type
                               for item in inventory)):
                raise ApplicationError("authorization_ineligible", "ESPHome entity is not available in the authenticated inventory.", status=409)
        if action == "remove" and mapping is not None: device["mappings"].remove(mapping)
        elif action in {"approve", "reapprove", "enable", "revoke", "disable"} and mapping is not None: mapping["enabled"] = action in {"approve", "reapprove", "enable"}
        elif action == "create" and isinstance(request.get("mapping"), dict): device["mappings"].append(request["mapping"])
        elif action == "edit" and mapping is not None and isinstance(request.get("mapping"), dict):
            updated = request["mapping"]
            # Form fields are read-only presentation hints, not an authority
            # boundary.  A mapping remains bound to its original entity and
            # type; changing either requires a distinct mapping review.
            if (updated.get("id") != mapping["id"] or updated.get("entity_key") != mapping["entity_key"]
                    or updated.get("entity_type") != mapping["entity_type"]):
                raise ApplicationError("invalid_mapping", "ESPHome mapping identity is immutable.")
            mapping.clear(); mapping.update(updated); mapping["enabled"] = False
        else: raise ApplicationError("invalid_mapping", "ESPHome mapping action is invalid.")
        key = (request["provider_id"], request["mapping_id"])
        try:
            update = {"esphome": document["esphome"], "revision": request["revision"]}
            if action == "create" and "location_id" in request:
                update["mapping_locations"] = {"provider_id": request["provider_id"],
                                               "assignments": {request["mapping_id"]: request["location_id"]}}
            result = self.configure_esphome(update)
            self._esphome_pending_authorization.discard(key)
            return result
        except ApplicationError:
            # Persistence is intentionally fail-closed.  If runtime
            # reconciliation did not confirm an authorization transition,
            # require a later accepted callback rather than exposing a value
            # retained under an older mapping generation.
            self._external_observations.revoke_mapping(request["provider_id"], request["mapping_id"])
            self._esphome_pending_authorization.add(key)
            raise

    def esphome_mapping_batch(self, request):
        if (not isinstance(request, dict) or set(request) not in
                ({"provider_id", "revision", "mappings"}, {"provider_id", "revision", "mappings", "mapping_locations"})
                or not isinstance(request["mappings"], list)):
            raise ApplicationError("invalid_request", "ESPHome mapping batch is invalid.")
        document = self._lifecycle.config_repository.load().to_dict() if self._lifecycle else None
        if document is None: raise ApplicationError("service_unavailable", "ESPHome administration requires lifecycle service.", status=503)
        device = next((item for item in document["esphome"]["devices"] if item["id"] == request["provider_id"]), None)
        if device is None: raise ApplicationError("provider_not_found", "ESPHome device is not configured.", status=404)
        existing = {item["id"]: item for item in device["mappings"]}; ids = set(); keys = set()
        for item in request["mappings"]:
            if not isinstance(item, dict) or item.get("id") in ids or item.get("entity_key") in keys: raise ApplicationError("invalid_mapping", "Selected mappings contain duplicate identities.")
            ids.add(item.get("id")); keys.add(item.get("entity_key")); prior = existing.get(item.get("id"))
            if prior and (item.get("entity_key") != prior["entity_key"] or item.get("entity_type") != prior["entity_type"]): raise ApplicationError("invalid_mapping", "ESPHome mapping identity is immutable.")
            if not prior and any(old["entity_key"] == item.get("entity_key") for old in device["mappings"]): raise ApplicationError("invalid_mapping", "ESPHome entity already has a mapping.")
        for item in request["mappings"]:
            item = dict(item, enabled=False)
            if item["id"] in existing: existing[item["id"]].clear(); existing[item["id"]].update(item)
            else: device["mappings"].append(item)
        update = {"esphome": document["esphome"], "revision": request["revision"]}
        if "mapping_locations" in request:
            update["mapping_locations"] = {"provider_id": request["provider_id"],
                "assignments": request["mapping_locations"]}
        result = self.configure_esphome(update)
        return {"updated": len(request["mappings"]), **result}

    def esphome_device_action(self, request):
        if not isinstance(request, dict) or not {"provider_id", "action", "revision"} <= set(request):
            raise ApplicationError("invalid_request", "ESPHome device action is invalid.")
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "ESPHome administration requires lifecycle service.", status=503)
        document = self._lifecycle.config_repository.load().to_dict()
        device = next((item for item in document["esphome"]["devices"] if item["id"] == request["provider_id"]), None)
        if device is None:
            raise ApplicationError("provider_not_found", "ESPHome device is not configured.", status=404)
        action = request["action"]
        endpoint_changed = False
        if action == "remove": document["esphome"]["devices"].remove(device)
        elif action in {"enable", "disable"}:
            device["enabled"] = action == "enable"
            if action == "enable":
                # Candidate onboarding deliberately leaves both gates off.
                # Enabling this explicit device must also activate the parent
                # ESPHome block so runtime reconciliation can create it.
                document["esphome"]["enabled"] = True
        elif action == "edit":
            edit = request.get("device")
            if not isinstance(edit, dict) or set(edit) != {"display_name", "host", "port"}:
                raise ApplicationError("invalid_request", "ESPHome device edit is invalid.")
            endpoint_changed = (device["host"], device["port"]) != (edit["host"], edit["port"])
            device.update(edit)
            if endpoint_changed:
                for mapping in device["mappings"]: mapping["enabled"] = False
        else: raise ApplicationError("invalid_action", "ESPHome device action is unsupported.")
        result = self.configure_esphome({"esphome": document["esphome"], "revision": request["revision"]})
        return {"provider_id": request["provider_id"], "action": action,
                "authorization_invalidated": action == "edit" and endpoint_changed, **result}

    def esphome_device_location_action(self, request):
        """Assign all current device mappings in one revision-checked YAML save."""
        if (self._lifecycle is None or not isinstance(request, dict)
                or set(request) != {"provider_id", "location_id", "revision"}):
            raise ApplicationError("invalid_request", "ESPHome location request is invalid.")
        import hashlib, json
        with self._lifecycle._lock:
            document = self._lifecycle.config_repository.load().to_dict()
            revision = hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()
            if request["revision"] != revision:
                raise ApplicationError("stale_configuration", "Configuration changed. Reload before saving.", status=409)
            device = next((item for item in document["esphome"]["devices"] if item["id"] == request["provider_id"]), None)
            if device is None:
                raise ApplicationError("provider_not_found", "ESPHome device is not configured.", status=404)
            if any(broker["id"] == device["id"] for broker in document["mqtt"]["brokers"]):
                raise ApplicationError("ambiguous_provider", "ESPHome device ID conflicts with an MQTT broker ID.")
            mapping_ids = {item["id"] for item in device["mappings"]}
            if not mapping_ids:
                raise ApplicationError("no_mappings", "Configure measurements before assigning a location.")
            location_id = request["location_id"]
            if not isinstance(location_id, str) or (location_id and location_id not in
                    {item["id"] for item in document["physical_context"]["locations"]}):
                raise ApplicationError("invalid_location", "Select a configured location or Unassigned.")
            assignments = document["physical_context"]["source_locations"]
            assignments[:] = [item for item in assignments if not
                (item["provider_id"] == device["id"] and item["source_key"] in mapping_ids)]
            if location_id:
                assignments.extend({"provider_id": device["id"], "source_key": mapping_id,
                                    "location_id": location_id} for mapping_id in sorted(mapping_ids))
            try:
                candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
                self._lifecycle.config_repository.save(candidate)
            except ConfigurationError as error:
                raise ApplicationError("invalid_configuration", "Physical Context configuration is invalid.") from error
            except OSError as error:
                raise ApplicationError("persistence_failed", "Location assignment could not be saved.", status=503) from error
            return {"saved": True, "updated": len(mapping_ids)}

    def esphome_credentials(self):
        document = self._lifecycle.config_repository.load().to_dict() if self._lifecycle else {"esphome": {"devices": []}}
        from robot.secrets import SecretsService
        secrets = getattr(self._runtime, "_secrets_service", None) or SecretsService(self._lifecycle.path.parent / ".phos-secrets")
        return [{"provider_id": item["id"], "secret_ref": item["encryption_key_ref"],
                 "configured": secrets.has_secret(item["encryption_key_ref"])} for item in document["esphome"]["devices"]]

    def set_esphome_credential(self, request):
        if not isinstance(request, dict) or set(request) - {"provider_id", "value", "revision", "confirmed_scope"} or not {"provider_id", "value", "revision"} <= set(request):
            raise ApplicationError("invalid_request", "ESPHome credential request is invalid.")
        from robot.esphome_config import validate_encryption_key
        from robot.secrets import SecretsService, SecretsError
        try: validate_encryption_key(request["value"])
        except ConfigurationError as error: raise ApplicationError("invalid_credential", "ESPHome encryption key is invalid.") from error
        document = self._lifecycle.config_repository.load().to_dict() if self._lifecycle else None
        if document is None or request["revision"] != self._lifecycle.revision(document):
            raise ApplicationError("stale_configuration", "Configuration changed. Reload before saving.", status=409)
        device = next((item for item in document["esphome"]["devices"] if item["id"] == request["provider_id"]), None)
        if device is None: raise ApplicationError("provider_not_found", "ESPHome device is not configured.", status=404)
        secrets = getattr(self._runtime, "_secrets_service", None) or SecretsService(self._lifecycle.path.parent / ".phos-secrets")
        affected = {item["id"] for item in document["esphome"]["devices"]
                    if item["encryption_key_ref"] == device["encryption_key_ref"]}
        import hashlib, json
        scope = hashlib.sha256(json.dumps(sorted(affected) + [request["revision"]]).encode()).hexdigest()
        if len(affected) > 1 and request.get("confirmed_scope") != scope:
            raise ApplicationError("confirmation_required", "Review and confirm every device using this credential.", status=409)
        try:
            secrets.set_secret(device["encryption_key_ref"], request["value"])
            result = self._runtime.refresh_esphome_credentials(RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent), affected)
        except (SecretsError, OSError) as error:
            raise ApplicationError("credential_write_failed", "ESPHome credential could not be stored.", status=503) from error
        except Exception as error:
            raise ApplicationError("runtime_application_failed", "ESPHome credential was stored but could not be applied.", status=503) from error
        if not result.get("ok"):
            raise ApplicationError("runtime_application_failed", "ESPHome credential was stored but provider refresh failed.", result.get("errors", {}), 503)
        return {"provider_id": device["id"], "secret_ref": device["encryption_key_ref"], "configured": True, "applied": True}

    def esphome_credential_impact(self, provider_id):
        document = self._lifecycle.config_repository.load().to_dict() if self._lifecycle else None
        if document is None: raise ApplicationError("service_unavailable", "ESPHome administration requires lifecycle service.", status=503)
        device = next((item for item in document["esphome"]["devices"] if item["id"] == provider_id), None)
        if device is None: raise ApplicationError("provider_not_found", "ESPHome device is not configured.", status=404)
        affected = [item for item in document["esphome"]["devices"] if item["encryption_key_ref"] == device["encryption_key_ref"]]
        import hashlib, json
        revision = self._lifecycle.revision(document)
        return {"count": len(affected), "devices": [{"id": item["id"], "display_name": item["display_name"]} for item in affected],
                "scope": hashlib.sha256(json.dumps(sorted(item["id"] for item in affected) + [revision]).encode()).hexdigest()}

    def remove_esphome_credential(self, request):
        if not isinstance(request, dict) or set(request) != {"provider_id", "revision"}:
            raise ApplicationError("invalid_request", "ESPHome credential request is invalid.")
        from robot.secrets import SecretsService
        document = self._lifecycle.config_repository.load().to_dict() if self._lifecycle else None
        if document is None or request["revision"] != self._lifecycle.revision(document):
            raise ApplicationError("stale_configuration", "Configuration changed. Reload before saving.", status=409)
        device = next((item for item in document["esphome"]["devices"] if item["id"] == request["provider_id"]), None)
        if device is None: raise ApplicationError("provider_not_found", "ESPHome device is not configured.", status=404)
        ref = device["encryption_key_ref"]
        if sum(item["encryption_key_ref"] == ref for item in document["esphome"]["devices"]) > 1:
            raise ApplicationError("credential_in_use", "ESPHome credential is used by another configured device.", status=409)
        secrets = getattr(self._runtime, "_secrets_service", None) or SecretsService(self._lifecycle.path.parent / ".phos-secrets")
        secrets.remove_secret(ref)
        try:
            self._runtime.refresh_esphome_credentials(RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent), {device["id"]})
        except Exception as error:
            raise ApplicationError("runtime_application_failed", "ESPHome credential was removed and the provider was fenced; refresh requires retry.", status=503) from error
        return {"provider_id": device["id"], "secret_ref": ref, "configured": False}

    def esphome_candidates(self):
        return {"session": self._esphome_mdns.status(), "candidates": self._esphome_candidates.list()}

    def esphome_candidate_proposal(self, request):
        if not isinstance(request, dict) or set(request) != {"candidate_id"}:
            raise ApplicationError("invalid_request", "ESPHome candidate identifier is required.")
        candidate = next((item for item in self._esphome_candidates.list()
                          if item["candidate_id"] == request["candidate_id"]), None)
        if candidate is None:
            raise ApplicationError("candidate_not_found", "ESPHome candidate is no longer available.", status=404)
        provider_id = "esphome-" + candidate["candidate_id"][:12]
        display_name = candidate.get("display_name") or "ESPHome device"
        return {"candidate_id": candidate["candidate_id"], "provenance": candidate["mechanism"],
                "candidate_last_seen": candidate["last_seen"],
                "advertised_identity": candidate.get("device_id"),
                "device": {"id": provider_id, "display_name": display_name, "enabled": False,
                           "host": candidate["host"], "port": candidate["port"],
                           "encryption_key_ref": "esphome." + provider_id.replace("-", "_") + "_key",
                           "timeout_seconds": 5, "retry_initial_seconds": 1, "retry_max_seconds": 30,
                           "mappings": []}}

    def _esphome_test_device(self, request):
        if not isinstance(request, dict):
            raise ApplicationError("invalid_request", "ESPHome connection test request is invalid.")
        document = self._lifecycle.config_repository.load().to_dict() if self._lifecycle else None
        device = request.get("device")
        key = request.get("encryption_key")
        if device is None and isinstance(request.get("provider_id"), str) and document is not None:
            device = next((item for item in document["esphome"]["devices"] if item["id"] == request["provider_id"]), None)
            if device is not None:
                from robot.secrets import SecretsService
                secrets = getattr(self._runtime, "_secrets_service", None) or SecretsService(self._lifecycle.path.parent / ".phos-secrets")
                key = secrets.get_secret(device["encryption_key_ref"])
        if not isinstance(device, dict) or not isinstance(key, str):
            raise ApplicationError("invalid_request", "Endpoint and encryption key are required.")
        try:
            from robot.esphome_config import validate_encryption_key, validate_esphome_settings
            validate_encryption_key(key)
            validate_esphome_settings(True, [device])
        except ConfigurationError as error:
            raise ApplicationError("invalid_configuration", "ESPHome endpoint or encryption key is invalid.") from error
        return device, key

    def esphome_test_connection(self, request):
        device, key = self._esphome_test_device(request)
        from robot.hardware.esphome_provider import ESPHomeNativeAPIProvider
        try:
            # Administrative transport handlers are synchronous; serializing
            # diagnostics bounds temporary encrypted client connections.
            with self._esphome_diagnostic_lock:
                result = asyncio.run(ESPHomeNativeAPIProvider.test_connection(
                    device, key, client_factory=getattr(self._runtime, "_esphome_diagnostic_client_factory", None),
                    timeout_seconds=request.get("timeout_seconds", 5)))
        except ValueError as error:
            raise ApplicationError("invalid_request", "ESPHome diagnostic timeout is invalid.") from error
        identity = result.get("device", {}).get("mac_address") if result.get("ok") else None
        advertised = request.get("advertised_identity")
        result["identity"] = {"advertised": advertised if isinstance(advertised, str) else None,
                              "authenticated": identity, "matches_advertised": None if not advertised or not identity else advertised == identity}
        return result

    def configure_esphome_candidate(self, request):
        if not isinstance(request, dict) or not {"candidate_id", "candidate_last_seen", "device", "encryption_key", "revision"} <= set(request):
            raise ApplicationError("invalid_request", "Candidate, device, encryption key and revision are required.")
        candidate = next((item for item in self._esphome_candidates.list() if item["candidate_id"] == request["candidate_id"]), None)
        if candidate is None:
            raise ApplicationError("candidate_not_found", "ESPHome candidate is no longer available.", status=404)
        if request["candidate_last_seen"] != candidate["last_seen"]:
            raise ApplicationError("candidate_changed", "ESPHome candidate changed. Review it again before saving.", status=409)
        device, key = self._esphome_test_device({"device": request["device"], "encryption_key": request["encryption_key"]})
        document = self._lifecycle.config_repository.load().to_dict() if self._lifecycle else None
        if document is None:
            raise ApplicationError("service_unavailable", "ESPHome administration requires lifecycle service.", status=503)
        if any(item["id"] == device["id"] for item in document["esphome"]["devices"]):
            raise ApplicationError("duplicate_provider", "ESPHome provider identifier is already configured.", status=409)
        from robot.secrets import SecretsService, SecretsError
        secrets = getattr(self._runtime, "_secrets_service", None) or SecretsService(self._lifecycle.path.parent / ".phos-secrets")
        try:
            secrets.set_secret(device["encryption_key_ref"], key)
            updated = dict(document["esphome"], devices=[*document["esphome"]["devices"], device])
            result = self.configure_esphome({"esphome": updated, "revision": request["revision"]})
        except (SecretsError, OSError) as error:
            raise ApplicationError("credential_write_failed", "ESPHome credential could not be stored.", status=503) from error
        except Exception:
            # The new reference is dedicated to this device.  Best-effort cleanup
            # avoids leaving a usable orphan secret after failed persistence.
            # Never remove a credential already referenced by durable config.
            persisted = False
            try:
                persisted = any(item["id"] == device["id"] for item in
                                self._lifecycle.config_repository.load().to_dict()["esphome"]["devices"])
            except Exception:
                pass
            if not persisted:
                try: secrets.remove_secret(device["encryption_key_ref"])
                except Exception: pass
            raise
        return {"candidate_id": candidate["candidate_id"], "provider_id": device["id"],
                "configured": True, "enabled": device["enabled"], "mappings": [], **result}

    def esphome_discovery_action(self, request):
        if not isinstance(request, dict) or not isinstance(request.get("action"), str):
            raise ApplicationError("invalid_request", "ESPHome discovery request is invalid.")
        if request["action"] == "manual":
            try: return self._esphome_candidates.manual({key: request.get(key) for key in ("host", "port", "display_name", "device_id")})
            except ValueError as error: raise ApplicationError("invalid_candidate", "ESPHome device candidate is invalid.") from error
        if request["action"] == "mqtt_announcement":
            try: return self._esphome_candidates.mqtt(request.get("topic"), request.get("payload"), broker_id=request.get("broker_id"))
            except ValueError as error: raise ApplicationError("invalid_announcement", "ESPHome announcement is unsupported or invalid.") from error
        if request["action"] == "dismiss":
            return {"dismissed": self._esphome_candidates.dismiss(request.get("candidate_id"))}
        if request["action"] in {"mdns_start", "mdns_stop"}:
            loop = getattr(self._runtime, "_loop", None)
            if loop is None: raise ApplicationError("service_unavailable", "ESPHome discovery runtime is unavailable.", status=503)
            timeout = request.get("timeout_seconds")
            if timeout is not None and (type(timeout) not in (int, float) or not 0 < timeout <= 30):
                raise ApplicationError("invalid_request", "ESPHome discovery timeout is invalid.")
            operation = (self._esphome_mdns.start(timeout_seconds=timeout)
                         if request["action"] == "mdns_start" else self._esphome_mdns.stop())
            asyncio.run_coroutine_threadsafe(operation, loop)
            return self._esphome_mdns.status()
        if request["action"] == "mdns_status": return self._esphome_mdns.status()
        raise ApplicationError("invalid_action", "ESPHome discovery action is unsupported.")

    def ingest_esphome_mqtt_announcement(self, broker_id, topic, payload, retained=False):
        if not isinstance(broker_id, str) or not isinstance(payload, bytes):
            return None
        try: return self._esphome_candidates.mqtt(topic, payload, broker_id=broker_id)
        except ValueError: return None

    def mqtt_test_connection(self, request):
        from robot.hardware.mqtt_provider import MqttPhysicalProvider
        from robot.secrets import SecretsService
        try:
            config = self._lifecycle.config_repository.load()
            broker = next((b for b in config.to_dict()["mqtt"]["brokers"]
                           if b["id"] == request.get("provider_id")), None)
            if broker is None:
                return {"status": "invalid_configuration"}
            provider = MqttPhysicalProvider(
                self._core, broker,
                secrets_factory=lambda: (getattr(self._runtime, "_secrets_service", None) or SecretsService(
                    self._lifecycle.config_repository.active_path.parent / ".phos-secrets")),
                base_dir=self._lifecycle.config_repository.active_path.parent)
            return asyncio.run(provider.test_connection())
        except (ConfigurationError, OSError):
            return {"status": "invalid_configuration"}

    def mqtt_diagnostics(self):
        """Expose provider-owned diagnostics through the application boundary."""
        from robot.mqtt_config import mqtt_settings_equal
        saved = self._lifecycle.config_repository.load().to_dict()["mqtt"] if self._lifecycle else {
            "enabled": True, "brokers": [p.configuration for p in getattr(self._runtime, "_mqtt_providers", ())]}
        providers = {p.provider_id: p for p in getattr(self._runtime, "_mqtt_providers", ())}
        desired = {b["id"]: b for b in saved["brokers"]}
        rows = []
        for broker_id in sorted(set(providers) | set(desired)):
            provider = providers.get(broker_id)
            row = self._plain(provider.diagnostics()) if provider else {}
            configured = provider is not None and not provider.retired and mqtt_settings_equal(provider.configuration, desired.get(broker_id))
            errors = getattr(self._runtime, "_mqtt_errors", {})
            if getattr(self._runtime, "_mqtt_applying", False):
                state = "applying_configuration"
            elif broker_id in errors or (saved["enabled"] and not configured):
                state = "configuration_failed"
            elif not saved["enabled"]:
                state = "disabled"
            elif row.get("last_error") in {"missing_dependency", "missing_credential"}:
                state = "configuration_failed"
            else:
                state = row.get("connection", "disconnected")
                if row.get("reconnection_attempts") and state in {"connecting", "disconnected"}:
                    state = "reconnecting"
            rows.append({**row, "provider_id": broker_id, "state": state,
                         "configuration_applied": configured if saved["enabled"] else provider is None,
                         "configuration_error": errors.get(broker_id)})
        return rows

    def mqtt_discovery_action(self, request):
        """Review and persist MQTT discovery mappings; activation is separate."""
        import copy
        if self._lifecycle is None or not isinstance(request, dict):
            raise ApplicationError("service_unavailable", "Configuration service is unavailable.", status=503)
        action, provider_id, candidate_id = (request.get(k) for k in ("action", "provider_id", "candidate_id"))
        revision = request.get("revision")
        if action not in {"edit", "approve", "reject", "revoke", "delete", "location"} or not all(isinstance(v, str) for v in (provider_id, candidate_id, revision)):
            raise ApplicationError("invalid_request", "Invalid discovery request.")
        if action == "location":
            import hashlib, json
            with self._mqtt_review_lock:
                document = self._lifecycle.config_repository.load().to_dict()
                current = hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()
                if request.get("config_revision") != current:
                    raise ApplicationError("stale_configuration", "Configuration changed. Reload before saving.", status=409)
                broker = next((b for b in document["mqtt"]["brokers"] if b["id"] == provider_id), None)
                approval = next((a for a in broker.get("discovery_approvals", []) if a["candidate_id"] == candidate_id), None) if broker else None
                if approval is None or approval.get("invalidated") or approval["revision"] != revision:
                    raise ApplicationError("stale_review", "Source approval changed. Reload before saving.", status=409)
                location_id = request.get("location_id")
                if not isinstance(location_id, str) or (location_id and location_id not in
                        {item["id"] for item in document["physical_context"]["locations"]}):
                    raise ApplicationError("invalid_location", "Select a configured location or Unassigned.")
                source_key = approval["mapping"]["id"]
                assignments = document["physical_context"]["source_locations"]
                assignments[:] = [item for item in assignments if (item["provider_id"], item["source_key"]) != (provider_id, source_key)]
                if location_id:
                    assignments.append({"provider_id": provider_id, "source_key": source_key, "location_id": location_id})
                try:
                    self._lifecycle.config_repository.save(RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent))
                except (ConfigurationError, OSError) as error:
                    raise ApplicationError("persistence_failed", "Location assignment could not be saved.", status=503) from error
            return {"status": "location_saved", "activation": "unchanged"}
        if action == "revoke":
            with self._mqtt_review_lock:
                document = self._lifecycle.config_repository.load().to_dict()
                broker = next((b for b in document["mqtt"]["brokers"] if b["id"] == provider_id), None)
                if broker is None:
                    raise ApplicationError("provider_not_found", "MQTT provider is not configured.", status=404)
                approvals = broker.get("discovery_approvals", [])
                broker["discovery_approvals"] = [a for a in approvals if a["candidate_id"] != candidate_id]
                try:
                    config = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
                    self._lifecycle.config_repository.save(config)
                except (ConfigurationError, OSError) as error:
                    raise ApplicationError("invalid_configuration", "Discovery configuration could not be saved.") from error
            self._external_observations.revoke(provider_id, f"{provider_id}/discovery-{candidate_id}")
            provider = next((p for p in getattr(self._runtime, "_mqtt_providers", ()) if p.provider_id == provider_id), None)
            if provider is not None:
                try:
                    provider.revoke_discovery_runtime(candidate_id)
                except Exception as error:
                    raise ApplicationError("deactivation_pending", "Approval was removed; broker subscription reconciliation is pending. Check MQTT status and retry Apply MQTT.", status=503) from error
            return {"status": "revoked", "activation": "inactive"}
        providers = [p for p in getattr(self._runtime, "_mqtt_providers", ()) if p.provider_id == provider_id]
        if not providers:
            raise ApplicationError("provider_not_found", "MQTT provider is unavailable.", status=404)
        provider = providers[0]
        try:
            with self._mqtt_review_lock:
                if provider.retired or provider not in self._runtime._mqtt_providers:
                    raise ApplicationError("stale_review", "Broker changed. Reload discovery before reviewing.", status=409)
                if action == "approve" and (provider.requires_review_token or request.get("provider_token")):
                    if request.get("provider_token") != provider.review_token:
                        raise ApplicationError("stale_review", "Broker changed. Reload discovery before approving.", status=409)
                if action == "reject":
                    provider.reject_discovery_candidate(candidate_id, revision)
                    return {"status": "rejected"}
                if action == "delete":
                    def clear_location():
                        document = self._lifecycle.config_repository.load().to_dict()
                        assignments = document["physical_context"]["source_locations"]
                        retained = [item for item in assignments if (item["provider_id"], item["source_key"]) !=
                                    (provider_id, "discovery-" + candidate_id)]
                        if len(retained) != len(assignments):
                            document["physical_context"]["source_locations"] = retained
                            try:
                                self._lifecycle.config_repository.save(RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent))
                            except (ConfigurationError, OSError) as error:
                                raise ApplicationError("persistence_failed", "Discovery location could not be cleared.", status=503) from error
                    provider.delete_discovery_candidate(candidate_id, revision, before_delete=clear_location)
                    return {"status": "deleted", "activation": "inactive"}
                if action == "edit":
                    edit = request.get("edit")
                    if not isinstance(edit, dict) or set(edit) != {"mapping", "display_name"} or not isinstance(edit["mapping"], dict):
                        raise ApplicationError("invalid_mapping", "A complete MQTT mapping and display name are required.")
                    self._validate_discovery_mapping(provider_id, edit["mapping"], candidate_id)
                    if edit["display_name"] is not None and (not isinstance(edit["display_name"], str) or not 1 <= len(edit["display_name"]) <= 128 or any(ord(c) < 32 for c in edit["display_name"])):
                        raise ApplicationError("invalid_mapping", "Invalid display name.")
                    provider.edit_discovery_candidate(candidate_id, revision, copy.deepcopy(edit))
                    return {"status": "edited"}

                def persist(candidate, edit):
                    document = self._lifecycle.config_repository.load().to_dict()
                    if request.get("config_revision"):
                        import hashlib, json
                        current = hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()
                        if request["config_revision"] != current:
                            raise ApplicationError("stale_configuration", "Configuration changed. Reload before reviewing.", status=409)
                    broker = next((b for b in document["mqtt"]["brokers"] if b["id"] == provider_id), None)
                    if broker is None:
                        raise ApplicationError("provider_not_found", "MQTT provider is not configured.", status=404)
                    approvals = broker.setdefault("discovery_approvals", [])
                    previous = next((a for a in approvals if a["candidate_id"] == candidate_id), None)
                    if action == "revoke":
                        approvals[:] = [a for a in approvals if a["candidate_id"] != candidate_id]
                    else:
                        if candidate["mapping"] is None and edit is None:
                            raise ApplicationError("unsupported_candidate", "This candidate cannot be approved.")
                        mapping = copy.deepcopy(edit["mapping"] if edit else candidate["mapping"])
                        if request.get("mapping") != mapping:
                            raise ApplicationError("stale_review", "Review the current proposed mapping before approval.", status=409)
                        if mapping.get("id") != "discovery-" + candidate_id:
                            raise ApplicationError("invalid_mapping", "The source identity must remain stable.")
                        name = edit["display_name"] if edit else candidate["metadata"].get("name")
                        approval = {"candidate_id": candidate_id, "revision": revision, "config_topic": candidate["config_topic"], "component_id": candidate["component_id"], "display_name": name, "mapping": mapping}
                        for existing in broker["sources"]:
                            if existing.get("id") == mapping.get("id") or (existing.get("topic"), existing.get("quantity"), existing.get("field")) == (mapping.get("topic"), mapping.get("quantity"), mapping.get("field")):
                                raise ApplicationError("mapping_conflict", "A manual mapping already uses this source.", status=409)
                        selected_location = request.get("location_id")
                        if selected_location is not None and (not isinstance(selected_location, str) or
                                (selected_location and selected_location not in
                                 {item["id"] for item in document["physical_context"]["locations"]})):
                            raise ApplicationError("invalid_location", "Select a configured location or Unassigned.")
                        old_location = next((item["location_id"] for item in document["physical_context"]["source_locations"]
                                             if (item["provider_id"], item["source_key"]) == (provider_id, mapping["id"])), "")
                        if previous == approval and (selected_location is None or selected_location == old_location):
                            state = provider.discovery_runtime_status(candidate_id)
                            return {"status": "approved", "activation": "active" if state == "active" else "pending",
                                    "_approval": approval}
                        approvals[:] = [a for a in approvals if a["candidate_id"] != candidate_id]
                        approvals.append(approval)
                        if selected_location is not None:
                            assignments = document["physical_context"]["source_locations"]
                            assignments[:] = [item for item in assignments if (item["provider_id"], item["source_key"]) != (provider_id, mapping["id"])]
                            if selected_location:
                                assignments.append({"provider_id": provider_id, "source_key": mapping["id"],
                                                    "location_id": selected_location})
                    try:
                        config = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
                        self._lifecycle.config_repository.save(config)
                    except (ConfigurationError, OSError) as error:
                        raise ApplicationError("invalid_configuration", "Discovery configuration could not be saved.") from error
                    return {"status": "revoked" if action == "revoke" else "approved", "activation": "pending" if action == "approve" else "inactive", "_changed": True, "_approval": approval if action == "approve" else None}
                result = provider.review_discovery_candidate(candidate_id, revision, persist)
            changed = result.pop("_changed", False)
            approval = result.pop("_approval", None)
            if result.get("status") == "approved" and approval is not None:
                try:
                    runtime_status = provider.activate_discovery_runtime(approval)
                    result["activation"] = "active" if runtime_status == "active" else "pending"
                except Exception as error:
                    if changed:
                        raise ApplicationError("activation_pending", "Approval was saved but runtime activation is pending.", status=503) from error
            return result
        except ValueError as error:
            if str(error) in {"stale_revision", "candidate_not_found"}:
                raise ApplicationError(str(error), "Candidate changed or is unavailable.", status=409) from error
            if str(error) == "candidate_approved":
                raise ApplicationError("candidate_approved", "Revoke approval before deleting this candidate.", status=409) from error
            raise

    def _validate_discovery_mapping(self, provider_id, mapping, candidate_id):
        document = self._lifecycle.config_repository.load().to_dict()
        broker = next((b for b in document["mqtt"]["brokers"] if b["id"] == provider_id), None)
        if broker is None:
            raise ApplicationError("provider_not_found", "MQTT provider is not configured.", status=404)
        broker["discovery_approvals"] = [a for a in broker.get("discovery_approvals", []) if a["candidate_id"] != candidate_id]
        broker["sources"].append(mapping)
        try:
            RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
        except ConfigurationError as error:
            raise ApplicationError("invalid_mapping", "The MQTT mapping is invalid.") from error
    def __init__(self, runtime, *, lifecycle=None, clock=time.monotonic):
        self._runtime = runtime
        self._core = runtime.core
        self._behavior = runtime._behavior_engine  # composition-owned semantic collaborator
        self._lifecycle = lifecycle
        self._mcp_manager = None
        self._admin_recovery = RecoveryState(clock=clock)
        self._physical_context = SemanticPhysicalContextService()
        self._external_observations = ExternalPhysicalObservationService(clock=clock)
        self._native_spatial_observations = ExternalPhysicalObservationService(clock=clock)
        self._spatial_marks: dict[tuple[str, str], tuple[str, str | None, int | None, int | None, int,
                                                        tuple[int, int] | None]] = {}
        self._spatial_config_cache = None
        self._esphome_pending_authorization: set[tuple[str, str]] = set()
        self._semantic_events = SemanticEventPublisher()
        history = getattr(runtime, "_temporal_history", None)
        if history is None:
            history = TemporalHistoryService()
            setattr(runtime, "_temporal_history", history)
        self._temporal_history = history
        self._physical_assessment = PhysicalContextAssessmentService(history)
        self._clock = clock
        self._started = clock()
        self._listeners: list[Callable[[dict], None]] = []
        self._last: dict[str, object] = {}
        self._semantic_availability = self._semantic_health = None
        self._lock = RLock()
        self._mqtt_review_lock = RLock()
        self._esphome_diagnostic_lock = RLock()
        from robot.esphome_discovery import CandidateRegistry
        self._esphome_candidates = CandidateRegistry(clock=clock)
        from robot.esphome_mdns import MdnsDiscovery
        self._esphome_mdns = MdnsDiscovery(self._esphome_candidates)
        self._unsubscribers = [
            self._core.events.subscribe(PHYSICAL_OBSERVATION, self._on_physical_observation),
            self._core.events.subscribe(STATE_CHANGED, lambda event: self._emit("robot_state_changed", event.data)),
            self._core.events.subscribe(STATE_CHANGED, self._on_robot_state_changed),
            self._core.events.subscribe(PRESENCE_CHANGED, lambda event: self._emit("presence_changed", event.data)),
            self._core.events.subscribe(PRESENCE_CHANGED, self._on_presence_changed),
            self._core.events.subscribe(PERSON_ENTERED, lambda event: self._emit("person_entered", event.data)),
            self._core.events.subscribe(PERSON_LEFT, lambda event: self._emit("person_left", event.data)),
            self._core.events.subscribe(ATTENTION_CHANGED, lambda event: self._emit("attention_changed", event.data)),
            self._core.events.subscribe(ATTENTION_CHANGED, self._on_attention_changed),
            self._core.events.subscribe(ATTENTION_TARGET_ACQUIRED, lambda event: self._emit("attention_target_acquired", event.data)),
            self._core.events.subscribe(ATTENTION_TARGET_CHANGED, lambda event: self._emit("attention_target_changed", event.data)),
            self._core.events.subscribe(ATTENTION_TARGET_LOST, lambda event: self._emit("attention_target_lost", event.data)),
            self._core.events.subscribe(OBSERVED_EXPRESSION_CHANGED, self._on_observed_expression_changed),
            self._core.events.subscribe(IMU_MOTION_STATE, self._on_motion_state_changed),
            self._core.events.subscribe(ENVIRONMENTAL_STATE_CHANGED, self._on_environmental_state_changed),
            self._core.events.subscribe("sensor_status_changed", self._on_semantic_system_input),
            self._core.events.subscribe(EXPRESSION_REACTION_STARTED, lambda event: self._emit("expression_reaction_changed", self.expression_reaction())),
            self._core.events.subscribe(EXPRESSION_REACTION_COMPLETED, lambda event: self._emit("expression_reaction_changed", self.expression_reaction())),
            self._core.events.subscribe(EXPRESSION_REACTION_SUPPRESSED, lambda event: self._emit("expression_reaction_changed", self.expression_reaction())),
            *[self._core.events.subscribe(name, lambda event, name=name: self._emit(name, dict(event.data), force=True))
              for name in TOUCH_EVENT_NAMES.values()],
            *[self._core.events.subscribe(name, lambda event, name=name: self._emit(name, dict(event.data), force=True))
              for name in (VOICE_LISTENING_STARTED, VOICE_SPEECH_STARTED, VOICE_SPEECH_ENDED, VOICE_TRANSCRIPTION_STARTED, VOICE_TRANSCRIPTION_COMPLETED, VOICE_EMPTY_UTTERANCE, VOICE_SESSION_CANCELLED, VOICE_ERROR)],
            *[self._core.events.subscribe(name, lambda event, name=name: self._emit(name, dict(event.data), force=True))
              for name in (INTERACTION_INTENT_RESOLVED, INTERACTION_INTENT_UNRESOLVED, INTERACTION_RESOLUTION_FAILED)],
            *[self._core.events.subscribe(name, self._on_semantic_system_input)
              for name in (STATE_CHANGED, OBSERVED_EXPRESSION_CHANGED, IMU_MOTION_STATE,
                           ENVIRONMENTAL_STATE_CHANGED, VOICE_ERROR, VOICE_LISTENING_STARTED,
                           VOICE_SPEECH_STARTED, VOICE_SPEECH_ENDED, VOICE_TRANSCRIPTION_STARTED,
                           VOICE_TRANSCRIPTION_COMPLETED, VOICE_EMPTY_UTTERANCE, VOICE_SESSION_CANCELLED)],
        ]
        register_started = getattr(runtime, "register_started_callback", None)
        if callable(register_started):
            register_started(self._establish_semantic_system_baseline)

    def close(self):
        # The application service owns this optional network session.  On the
        # runtime loop, stop it gracefully so its finalizer releases Zeroconf.
        task = self._esphome_mdns._task
        if task is not None and not task.done():
            try:
                if asyncio.get_running_loop() is task.get_loop():
                    asyncio.create_task(self._esphome_mdns.stop())
                else:
                    task.cancel()
            except RuntimeError:
                task.cancel()
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        self._unsubscribers = []

    async def aclose(self):
        """Close application-owned asynchronous resources during runtime shutdown."""
        await self._esphome_mdns.stop()
        self.close()

    def attach_lifecycle(self, lifecycle) -> None:
        """Attach the one lifecycle owner after runtime composition.

        ``build_runtime`` creates the canonical application service because the
        interaction executor needs it during composition.  ``async_main`` owns
        the optional lifecycle service, so it attaches that collaborator later
        instead of constructing a second Core-event observer.
        """
        self._lifecycle = lifecycle

    def query_measurements(self, metric: str, *, start: str | None = None, end: str | None = None, limit: int = 360) -> dict:
        return self._temporal_history.query_measurements(metric, start=start, end=end, limit=limit)

    def list_physical_transitions(self, *, event_type: str | None = None, limit: int = 100) -> dict:
        return self._temporal_history.list_transitions(event_type=event_type, limit=limit)

    def get_physical_assessment(self) -> dict:
        """Read-only temporal evidence assessment; does not poll or retain data."""
        assessment = self._physical_assessment.assess(self.sensors())
        assessment["external_observations"] = {
            "sources": self._external_observations.document(self._external_source_state_reader()),
            "evidence_limitations": "Current external observations are distinct sources, not retained history or independent physical evidence.",
        }
        return assessment

    def subscribe(self, listener: Callable[[dict], None]) -> Callable[[], None]:
        with self._lock:
            self._listeners.append(listener)
        def unsubscribe():
            with self._lock:
                if listener in self._listeners:
                    self._listeners.remove(listener)
        return unsubscribe

    def subscribe_semantic_events(self, listener: Callable[[SemanticEvent], None], *, event_types=None) -> SemanticSubscription:
        """Subscribe to stable semantic transitions, independently of adapters."""
        return self._semantic_events.subscribe(listener, event_types=event_types)

    def _semantic_transition(self, event_type: str, source: str, current, *, previous=None, details=None) -> None:
        payload = {"current": current}
        if previous is not None:
            payload["previous"] = previous
        if details:
            payload.update(details)
        event = self._semantic_events.publish(event_type, source, payload)
        try:
            self._temporal_history.record_semantic_event(event)
        except Exception:
            logger.warning("PHOS HISTORY: semantic transition was not retained", exc_info=True)

    def _establish_semantic_system_baseline(self) -> None:
        """Record ready-state availability without inventing startup transitions."""
        # Lightweight composition/test runtimes may expose Core alone. They
        # establish the baseline on their first semantic input instead.
        if not callable(getattr(self._runtime, "sensor_status", None)):
            return
        self._status(emit_visual_event=False)

    def _on_semantic_system_input(self, _event) -> None:
        """Compare the canonical status snapshot after a semantic source update."""
        self._status(emit_visual_event=False)

    def _observe_semantic_system_state(self, status: dict) -> None:
        """Emit compact capability and health transitions from the shared status model."""
        semantic = AgentApplicationService._semantic_status(status)
        availability = dict(semantic["availability"])
        health = {"degraded": semantic["degraded"],
                  "reasons": sorted(set(semantic["degraded_reasons"]))}
        with self._lock:
            previous_availability = self._semantic_availability
            previous_health = self._semantic_health
            self._semantic_availability = availability
            self._semantic_health = health
        if previous_availability is not None:
            for capability, current in availability.items():
                previous = previous_availability[capability]
                if current != previous:
                    self._semantic_events.publish("capability_changed", "capability", {
                        "capability": capability, "previous": previous, "current": current,
                    })
        if previous_health is not None and health != previous_health:
            self._semantic_transition("system_health_changed", "system", health, previous=previous_health)
        sensors = status.get("sensors") if isinstance(status, dict) else {}
        for key, event_type, source in (("environmental", "environment_availability_changed", "environment"),
                                        ("ens160", "air_quality_availability_changed", "air_quality"),
                                        ("imu", "motion_availability_changed", "motion")):
            snapshot = sensors.get(key) if isinstance(sensors, dict) else {}
            current = snapshot.get("status", "unavailable") if isinstance(snapshot, dict) else "unavailable"
            last_key = f"semantic.{event_type}"
            previous = self._last.get(last_key)
            if previous is None and current == "starting":
                continue
            self._last[last_key] = current
            if previous is not None and current != previous:
                self._semantic_transition(event_type, source, current, previous=previous)

    def _on_robot_state_changed(self, event) -> None:
        self._semantic_transition("robot_state_changed", "robot", event.data.get("current"),
                                  previous=event.data.get("previous"), details={"reason": event.data.get("reason")})

    def _on_presence_changed(self, event) -> None:
        current = event.data.get("state")
        previous = self._last.get("semantic.presence")
        if current != previous:
            self._last["semantic.presence"] = current
            self._semantic_transition("presence_changed", "presence", current, previous=previous,
                                      details={"people_count": event.data.get("people_count")})

    def _on_attention_changed(self, event) -> None:
        current = event.data.get("state")
        previous = self._last.get("semantic.attention")
        if current != previous:
            self._last["semantic.attention"] = current
            self._semantic_transition("attention_changed", "attention", current, previous=previous)

    def _on_motion_state_changed(self, event) -> None:
        current = event.data.get("state")
        # This transition is low-rate semantic input, unlike raw orientation
        # telemetry.  Publish the canonical IMU snapshot so the Dashboard does
        # not retain an older sensors.imu value until its periodic refresh.
        snapshot = self.motion()
        self._emit("motion_state_changed", snapshot)
        previous = self._last.get("semantic.motion")
        if current != previous:
            self._last["semantic.motion"] = current
            self._semantic_transition("motion_state_changed", "motion", current, previous=previous,
                                      details={"intensity": snapshot.get("motion_intensity")})

    def _on_environmental_state_changed(self, event) -> None:
        data = event.data
        for event_type, source, key in (("environment_condition_changed", "environment", "temperature_overlay"),
                                        ("air_quality_condition_changed", "air_quality", "air_quality_overlay")):
            current = data.get(key, "none")
            last_key = f"semantic.{event_type}"
            previous = self._last.get(last_key)
            if current != previous:
                self._last[last_key] = current
                self._semantic_transition(event_type, source, current, previous=previous,
                                          details={"reason": data.get("reason")})

    def _emit(self, event_type: str, payload: dict, *, force: bool = False):
        # State-change events can arrive through more than one runtime path;
        # suppress identical consecutive payloads before crossing adapters.
        frozen = repr(payload)
        with self._lock:
            if not force and self._last.get(event_type) == frozen:
                return
            self._last[event_type] = frozen
            listeners = tuple(self._listeners)
        event = {"type": event_type, "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                 "payload": payload}
        for listener in listeners:
            try:
                listener(event)
            except Exception:
                # A disconnected remote client cannot affect robot behavior.
                continue

    def _on_observed_expression_changed(self, event) -> None:
        """Trace the exact runtime snapshot forwarded to remote adapters."""
        self._emit("observed_expression_changed", event.data)
        current = {key: event.data.get(key) for key in ("available", "label", "unavailable_reason")}
        previous = self._last.get("semantic.observed_expression")
        if current != previous:
            self._last["semantic.observed_expression"] = current
            self._semantic_transition("observed_expression_changed", "observed_expression", current, previous=previous)
        snapshot = self.observed_expression()
        logger.debug("EXPR SNAPSHOT: state_id=%s available=%s label=%s confidence=%s",
                    id(getattr(getattr(self._runtime, "_vision_pipeline", None), "observed_expression", None)),
                    snapshot.get("available"), snapshot.get("label"), snapshot.get("confidence"))

    @staticmethod
    def _plain(value: Any):
        if isinstance(value, float) and not math.isfinite(value):
            return None
        if is_dataclass(value):
            return {key: PhosApplicationService._plain(item) for key, item in asdict(value).items()}
        if hasattr(value, "value"):
            return value.value
        if isinstance(value, dict):
            return {str(key): PhosApplicationService._plain(item) for key, item in value.items()}
        if isinstance(value, (list, tuple)):
            return [PhosApplicationService._plain(item) for item in value]
        return value

    def visual_state(self) -> dict:
        state = self._behavior.face_state
        return self._plain(state)

    def robot_state(self) -> dict:
        current = self._core.state
        return {"state": current.value, "current": current.value, "running": self._core.is_running,
                "writable": [item.value for item in WRITABLE_ROBOT_STATES],
                "allowed_next": [item.value for item in allowed_next_states(current)]}

    def sensors(self) -> dict:
        return self._plain(self._runtime.sensor_status())

    def environment(self) -> dict:
        return self.sensors().get("environmental", {"status": "unavailable", "available": False})

    def motion(self) -> dict:
        return self.sensors().get("imu", {"status": "unavailable", "available": False})

    def presence(self) -> dict:
        interpreter = getattr(self._runtime, "_presence_interpreter", None)
        state = getattr(interpreter, "state", None)
        return self._plain(state) if state is not None else {"state": "no_one", "people_count": 0,
                                                             "primary_candidate_id": None, "visible_since": None,
                                                             "last_seen": None, "confidence": None}

    def attention(self) -> dict:
        manager = getattr(self._runtime, "_attention_manager", None)
        state = getattr(manager, "state", None)
        if state is None:
            return {"state": "idle", "target": None}
        plain = self._plain(state)
        return {"state": plain["state"], "target": {"id": plain["target_id"], "x": plain["target_x"],
                "y": plain["target_y"], "confidence": plain["confidence"]}, "acquired_at": plain["acquired_at"],
                "last_seen": plain["last_seen"]}

    def get_physical_context(self) -> dict:
        """Compact perception context; distinct from operational status/capabilities."""
        from robot.services.request_timing import stage
        revision_before = self._spatial_config_revision()
        with stage("configuration_load"):
            config = self._physical_context_config()
        esphome = config.to_dict()["esphome"] if config is not None else {"devices": (), "enabled": False}
        with stage("external_source_projection"):
            external = self._external_observations.document(self._external_source_state_reader(
                esphome.get("devices", ()), esphome_enabled=esphome.get("enabled", False)), include_identity=True)
        registry = self._physical_source_registry(config)
        spatial_revision = self._spatial_config_revision()
        with stage("sensor_snapshot"):
            sensors = self.sensors()
        sources = []
        visible_locations = {}
        resolved_selectors = set()
        for item in external:
            resolved = registry.resolve(item["provider"]["id"], item["source_id"])
            if resolved is None:
                continue
            item["source"] = {"provider_id": resolved["provider_id"], "source_key": resolved["source_key"]}
            resolved_selectors.add((resolved["provider_id"], resolved["source_key"]))
            item["location"] = resolved["location"]
            if resolved["location"] is not None:
                visible_locations[resolved["location"]["id"]] = resolved["location"]
            sources.append({"provider": dict(item["provider"]), "source_key": resolved["source_key"],
                            "location": resolved["location"], "quantity": item["quantity"],
                            "status": item["status"], "available": item["available"],
                            "authorization": item["authorization"]})
        with stage("native_source_projection"):
            native_evidence = self._native_spatial_observations.document(
                lambda observation: self._native_spatial_source_state(observation, config, sensors), include_identity=True)
        for item in native_evidence:
            resolved = registry.resolve(item["provider"]["id"], item["source_id"])
            item["location"] = resolved["location"] if resolved else None
            item["source"] = ({"provider_id": resolved["provider_id"], "source_key": resolved["source_key"]}
                              if resolved else None)
        native_provider_id = getattr(self._runtime, "_native_provider_id", None)
        for (provider_id, source_key), location_id in registry.assignments.items():
            if provider_id != native_provider_id or (provider_id, source_key) in resolved_selectors:
                continue
            location = dict(registry.locations[location_id])
            visible_locations[location_id] = location
            sources.append({"provider": {"id": provider_id, "type": "native"}, "source_key": source_key,
                            "location": location, "quantity": None, "status": "unknown",
                            "available": False, "authorization": "authorized"})
        logger.debug("PHOS MCP physical context external_observations=%d", len(external))
        # If configuration changed during composition, do not emit a derived
        # result from a mixed authorization/location snapshot.
        with stage("evidence_fencing"):
            assessment_evidence = ([item for item in (*external, *native_evidence)
                                    if self._spatial_evidence_valid(item, config)]
                                   if (self._lifecycle is None or
                                       revision_before is not None and
                                       revision_before == spatial_revision == self._spatial_config_revision()) else [])
        with stage("assessment_calculation"):
            assessments = build_current_assessments(assessment_evidence, list(visible_locations.values()))
        for item in (*external, *native_evidence):
            item.pop("_observation_id", None)
        return self._physical_context.build(robot=self.robot_state(), sensors=sensors,
                                            presence=self.presence(), attention=self.attention(),
                                            observed_expression=self.observed_expression(),
                                            external_observations=external,
                                            locations=tuple(visible_locations.values()),
                                            physical_sources=sources, assessments=assessments).document()

    def _spatial_config_revision(self) -> tuple[int, int] | None:
        """Detect an in-flight atomic YAML replacement during one request."""
        if self._lifecycle is None:
            return None
        try:
            stat = self._lifecycle.config_repository.active_path.stat()
            return stat.st_ino, stat.st_mtime_ns
        except (AttributeError, OSError):
            return None

    def _spatial_config_for_event(self):
        revision = self._spatial_config_revision()
        if self._lifecycle is None:
            return getattr(self._runtime, "_config", None)
        if self._spatial_config_cache is not None and self._spatial_config_cache[0] == revision:
            return self._spatial_config_cache[1]
        config = self._physical_context_config()
        self._spatial_config_cache = (revision, config)
        return config

    def _spatial_evidence_valid(self, item: dict, config) -> bool:
        source = item.get("source")
        if not source or item.get("location") is None:
            return False
        revision = (config.spatial_assignment_revision(source["provider_id"], source["source_key"])
                    if config is not None else None)
        key = (item["provider"]["id"], item["source_id"])
        with self._lock:
            mark = self._spatial_marks.get(key)
        provider = self._spatial_provider(key[0])
        return bool(mark and mark[0] == item.get("_observation_id") and
                    mark[1] == item["location"]["id"] and mark[2] == revision and
                    (revision != 0 or mark[5] == self._spatial_config_revision()) and
                    provider is not None and mark[3] == id(provider) and
                    (getattr(provider, "_generation", mark[4]) == mark[4] or key[0] == getattr(self._runtime, "_native_provider_id", None)))

    def _spatial_provider(self, provider_id):
        if provider_id == getattr(self._runtime, "_native_provider_id", None):
            return getattr(self._runtime, "_controller", None)
        return next((provider for provider in (*getattr(self._runtime, "_mqtt_providers", ()),
                                               *getattr(self._runtime, "_esphome_providers", ()),
                                               *getattr(self._runtime, "_simulation_providers", ()))
                     if provider.provider_id == provider_id), None)

    def _native_spatial_source_state(self, observation, config, sensors):
        from robot.hardware.native_provider import NATIVE_MEASUREMENTS
        if observation.provider_id != getattr(self._runtime, "_native_provider_id", None):
            return None
        try:
            controller = self._runtime.controller_status()
        except (AttributeError, TypeError):
            return None
        if controller.get("state") != "connected" or controller.get("session_generation") != observation.generation:
            return None
        source_key = observation.source_id.removeprefix(observation.provider_id + "/")
        definition = NATIVE_MEASUREMENTS.get(source_key)
        if definition is None or observation.values.get("quantity") != definition[0]:
            return None
        quantity = definition[0]
        if source_key in {"temperature", "pressure", "humidity"}:
            if getattr(config, "environmental_provider", None) != "controller":
                return None
            state = sensors.get("environmental", {})
            stale_after = getattr(config, "environmental_stale_after_seconds", None)
            available = state.get("available") and (state.get("measurements") or {}).get(quantity) is not None
        else:
            state = sensors.get("aht21" if source_key == "aht21_temperature" else "ens160", {})
            stale_after = getattr(config, "ens160_stale_after_seconds", None)
            usable = state.get("measurement_usable") or {}
            field = "temperature_c" if source_key == "aht21_temperature" else quantity
            available = state.get("available") and usable.get(field, False)
        return {"authorized": True, "provider_type": "native", "availability": "online" if available else "offline",
                "stale_after_seconds": stale_after}

    def _physical_context_config(self):
        try:
            return (self._lifecycle.config_repository.load() if self._lifecycle is not None
                    else getattr(self._runtime, "_config", None))
        except Exception:
            return None

    def _physical_source_registry(self, config=None):
        from robot.services.physical_source_registry import PhysicalSourceRegistry
        try:
            return PhysicalSourceRegistry.from_settings(
                getattr(config, "physical_context_locations", ()),
                getattr(config, "physical_context_source_locations", ()))
        except Exception:
            # Invalid/persistently unreadable configuration must not disclose
            # metadata through the authorized context projection.
            return PhysicalSourceRegistry.from_settings()

    def _on_physical_observation(self, event: Event) -> None:
        observation = event.data.get("observation")
        if not isinstance(observation, PhysicalObservation):
            return
        if observation.kind.value == "measurement":
            config = self._spatial_config_for_event()
            location = self._physical_source_registry(config).resolve(observation.provider_id, observation.source_id)
            key = (observation.provider_id, observation.source_id)
            provider = self._spatial_provider(observation.provider_id)
            revision = (config.spatial_assignment_revision(location["provider_id"], location["source_key"])
                        if config is not None and location is not None else None)
            not_before_ns = (config.spatial_assignment_not_before_ns(location["provider_id"], location["source_key"])
                             if config is not None and location is not None else None)
            if not_before_ns:
                try:
                    received_ns = int(datetime.fromisoformat(observation.timestamp.replace("Z", "+00:00")).timestamp() * 1_000_000_000)
                except (TypeError, ValueError, OverflowError):
                    received_ns = -1
                if received_ns < not_before_ns:
                    revision = None
            with self._lock:
                self._spatial_marks[key] = (observation.observation_id,
                                            location["location"]["id"] if location and location["location"] else None,
                                            revision, id(provider) if provider is not None else None,
                                            observation.generation, self._spatial_config_revision())
                if len(self._spatial_marks) > 512:
                    self._spatial_marks.pop(next(iter(self._spatial_marks)))
            if observation.provider_id == getattr(self._runtime, "_native_provider_id", None):
                self._native_spatial_observations.accept(observation, clock_trust=event.data.get("clock_trust"))
        # Native snapshots remain their established context fields.
        if observation.provider_id != getattr(self._runtime, "_native_provider_id", None):
            logger.debug("PHOS external observation event provider=%s source=%s status=%s",
                         observation.provider_id, observation.source_id, observation.status.value)
            self._external_observations.accept(observation, clock_trust=event.data.get("clock_trust"))

    def _external_source_state_reader(self, esphome_devices=None, *, esphome_enabled=None):
        """Snapshot persisted ESPHome authorization once per read."""
        persisted_fence_available = self._lifecycle is not None
        if esphome_devices is None:
            try:
                if self._lifecycle is not None:
                    desired = self._lifecycle.config_repository.load().to_dict()["esphome"]
                    esphome_devices, esphome_enabled = desired.get("devices", ()), desired.get("enabled", False)
                else:
                    esphome_devices, esphome_enabled = (), False
            except Exception:
                esphome_devices, esphome_enabled = (), False
        configured = {item["id"]: item for item in esphome_devices
                      if isinstance(item, dict) and isinstance(item.get("id"), str)}

        def resolve(observation: PhysicalObservation) -> dict | None:
            device = None
            if persisted_fence_available and observation.provider_id.startswith("esphome-"):
                device = configured.get(observation.provider_id)
                # Durable configuration and the active provider must both
                # authorize a source before the projection can expose it.
                if not esphome_enabled or device is None or not device.get("enabled"):
                    return None
                parts = observation.source_id.removeprefix(observation.provider_id + "/").split("/")
                if len(parts) != 2:
                    return None
                mapping_id = parts[0]
                mapping = next((item for item in device.get("mappings", ()) if item.get("id") == mapping_id), None)
                if (mapping is None or not mapping.get("enabled")
                        or (observation.provider_id, mapping_id) in self._esphome_pending_authorization):
                    return None
            for provider in (*getattr(self._runtime, "_mqtt_providers", ()),
                             *getattr(self._runtime, "_esphome_providers", ()),
                             *getattr(self._runtime, "_simulation_providers", ())):
                if provider.provider_id == observation.provider_id:
                    state = provider.external_observation_state(observation.source_id)
                    if state is not None and device is not None:
                        state = {**state, "device_name": device.get("display_name")}
                    return state
            return None

        return resolve

    def touch(self) -> dict:
        reader = getattr(self._runtime, "touch_status", None)
        if reader is not None:
            return self._plain(reader())
        return {"enabled": False, "last_event": None, "last_event_at": None,
                "x": None, "y": None, "normalized_x": None, "normalized_y": None,
                "duration_ms": None}

    def voice(self) -> dict:
        reader = getattr(self._runtime, "voice_status", None)
        return self._plain(reader()) if reader is not None else {"enabled": False, "state": "idle", "listening": False, "speech_detected": False, "stt_provider": None, "stt_available": False, "last_transcript": None, "last_confidence": None, "language": None, "last_transcription_at": None, "last_transcription_duration_ms": None, "last_error": None}

    def observed_expression(self) -> dict:
        pipeline = getattr(self._runtime, "_vision_pipeline", None)
        observation = getattr(pipeline, "observed_expression", None)
        if observation is None:
            logger.debug("OBSERVED STATE READER: pipeline=%s state=%s reason=vision_unavailable",
                         id(pipeline) if pipeline is not None else None, None)
            return {"available": False, "label": None, "confidence": None, "provider": None,
                    "model": None, "observed_at": None, "unavailable_reason": "unavailable"}
        logger.debug("OBSERVED STATE READER: pipeline=%s state=%s available=%s label=%s confidence=%s",
                     id(pipeline), id(observation), observation.available, observation.label, observation.confidence)
        return self._plain(observation)

    async def visible_objects(self) -> dict:
        """Return one bounded semantic object observation, never image content."""
        coordinator = getattr(self._runtime, "_object_awareness", None)
        if coordinator is None:
            raise ApplicationError("object_awareness_disabled", "Object awareness is unavailable.", status=503)
        try:
            observation = await coordinator.observe()
        except ObjectAwarenessBusy as error:
            raise ApplicationError("object_awareness_busy", "Object awareness is busy.", status=429) from error
        except ObjectAwarenessTimeout as error:
            raise ApplicationError("object_awareness_timeout", "Object awareness timed out.", status=504) from error
        except ObjectAwarenessUnavailable as error:
            raise ApplicationError("object_awareness_unavailable", "Object awareness is unavailable.", status=503) from error
        except ObjectAwarenessFailure as error:
            raise ApplicationError("object_awareness_failed", "Object awareness inference failed.", status=503) from error
        return {"captured_at": observation.captured_at_utc.isoformat().replace("+00:00", "Z"),
                "age_ms": observation.age_ms, "freshness": observation.freshness,
                "objects": [{"label": item.label, "confidence": item.confidence} for item in observation.objects],
                "truncated": observation.truncated}

    def object_awareness_status(self) -> dict:
        """Read the runtime-owned, non-invasive Object Recognition status."""
        reader = getattr(self._runtime, "object_awareness_status", None)
        if callable(reader):
            return self._plain(reader())
        return {"state": "unavailable", "enabled": False, "model": "unknown",
                "backend": None, "reason": "Runtime status is unavailable."}

    def get_camera_snapshot(self) -> bytes:
        """Return one bounded JPEG from the latest cached Vision frame."""
        pipeline = getattr(self._runtime, "_vision_pipeline", None)
        reader = getattr(pipeline, "camera_snapshot_jpeg", None)
        if not callable(reader):
            raise ApplicationError("vision_unavailable", "Vision is unavailable.", status=503)
        try:
            image = reader()
        except RuntimeError as error:
            reason = str(error)
            if reason == "no_frame":
                raise ApplicationError("camera_frame_unavailable", "No camera frame is available yet.", status=503) from None
            raise ApplicationError("camera_unavailable", "Camera snapshot is unavailable.", status=503) from None
        self._validate_camera_snapshot_jpeg(image)
        return image

    def get_camera_snapshot_with_metadata(self) -> CameraSnapshot:
        """Return the JPEG and acquisition metadata from one immutable cached frame."""
        pipeline = getattr(self._runtime, "_vision_pipeline", None)
        reader = getattr(pipeline, "camera_snapshot", None)
        if not callable(reader):
            raise ApplicationError("vision_unavailable", "Vision snapshot metadata is unavailable.", status=503)
        try:
            snapshot = reader()
        except RuntimeError as error:
            if str(error) == "no_frame":
                raise ApplicationError("camera_frame_unavailable", "No camera frame is available yet.", status=503) from None
            raise ApplicationError("camera_unavailable", "Camera snapshot is unavailable.", status=503) from None
        if (not isinstance(snapshot, CameraSnapshot) or not isinstance(snapshot.age_ms, int)
                or snapshot.age_ms < 0 or snapshot.freshness not in {"fresh", "stale"}
                or not isinstance(snapshot.captured_at_utc, datetime)
                or snapshot.captured_at_utc.tzinfo is None
                or snapshot.captured_at_utc.utcoffset() is None):
            raise ApplicationError("camera_snapshot_metadata_invalid", "Camera snapshot metadata is unavailable.", status=503)
        self._validate_camera_snapshot_jpeg(snapshot.jpeg)
        return snapshot

    async def capture_camera_snapshot_with_metadata(self) -> CameraSnapshot:
        """Wait for a post-request frame from the existing running pipeline."""
        pipeline = getattr(self._runtime, "_vision_pipeline", None)
        reader = getattr(pipeline, "capture_camera_snapshot", None)
        if not callable(reader):
            raise ApplicationError("vision_unavailable", "Vision capture is unavailable.", status=503)
        try:
            snapshot = await reader()
        except RuntimeError as error:
            reason = str(error)
            if reason in {"pipeline_not_running", "pipeline_stopped"}:
                raise ApplicationError("camera_capture_unavailable", "Vision capture is not running.", status=503) from None
            if reason == "capture_timeout":
                raise ApplicationError("camera_capture_timeout", "No new camera frame arrived in time.", status=504) from None
            if reason == "capture_busy":
                raise ApplicationError("camera_capture_busy", "Camera capture is busy.", status=429) from None
            raise ApplicationError("camera_unavailable", "Camera snapshot is unavailable.", status=503) from None
        if not isinstance(snapshot, CameraSnapshot):
            raise ApplicationError("camera_snapshot_metadata_invalid", "Camera snapshot metadata is unavailable.", status=503)
        self._validate_camera_snapshot_jpeg(snapshot.jpeg)
        return snapshot

    @staticmethod
    def _validate_camera_snapshot_jpeg(image: object) -> None:
        if (not isinstance(image, bytes) or len(image) > 512 * 1024
                or _header_image_details(image) is None
                or not image.startswith(b"\xff\xd8") or not image.endswith(b"\xff\xd9")):
            raise ApplicationError("camera_snapshot_invalid", "Camera snapshot is unavailable.", status=503)

    def expression_reaction(self) -> dict:
        return self._plain(self._behavior.expression_reaction_state())

    def health(self) -> dict:
        snapshots = self.sensors()
        mapping = {"environmental": "environmental", "ens160": "ens160", "aht21": "aht21", "imu": "imu", "led_ring": "led_ring"}
        subsystems = {}
        for name, source in mapping.items():
            item = snapshots.get(source)
            raw = item.get("status", "unavailable") if item else "unavailable"
            state = {"available": "ok", "warming_up": "warming_up", "stale": "stale"}.get(raw, "unavailable")
            subsystems[name] = {"state": state, "detail": raw}
        subsystems["runtime"] = {"state": "ok" if self._core.is_running else "unavailable"}
        return {"uptime_seconds": max(0.0, self._clock() - self._started), "python": platform.python_version(),
                "subsystems": subsystems}

    def capabilities(self) -> dict:
        """Operation-oriented semantic contract derived from domain validation."""
        return {
            # This is the stable writable vocabulary. Current-state transition
            # validation is separate, and observable ERROR remains absent.
            "commands": {**{name: _command(definition) for name, definition in COMMANDS.items()}, **OVERLAY_COMMANDS},
            "observable_states": {
                "robot_state": [item.value for item in RobotState],
                "motion_state": [item.value for item in MotionState],
                "environmental_state": [item.value for item in EnvironmentalState],
                "environmental_overlays": {
                    "temperature": [item.value for item in TemperatureOverlay],
                    "air_quality": [item.value for item in AirQualityOverlay],
                },
            },
            "features": {"vision": getattr(self._runtime, "_vision_pipeline", None) is not None,
                         "presence": getattr(self._runtime, "_presence_interpreter", None) is not None,
                         "attention": getattr(self._runtime, "_attention_manager", None) is not None,
                         "object_awareness": getattr(self._runtime, "_object_awareness", None) is not None},
        }

    def overlay(self) -> dict:
        environmental, override, resolved = self._behavior.overlay_state()
        return {
            "environmental": self._plain(environmental),
            "override": {"active": override is not None,
                         "temperature": None if override is None else override.temperature,
                         "air_quality": None if override is None else override.air_quality,
                         "expires_at": None if override is None else override.expires_at_iso},
            "resolved": self._plain(resolved),
        }

    def set_overlay(self, value: dict) -> dict:
        if not isinstance(value, dict):
            raise ApplicationError("invalid_overlay", "Overlay override must be a JSON object.")
        allowed_keys = {"temperature", "air_quality", "duration_ms"}
        unknown = set(value) - allowed_keys
        if unknown:
            raise ApplicationError("invalid_overlay", "Unsupported overlay field.", {"fields": sorted(unknown)})
        if "temperature" not in value and "air_quality" not in value:
            raise ApplicationError("invalid_overlay", "At least one overlay field is required.")
        temperature = value.get("temperature")
        air_quality = value.get("air_quality")
        if "temperature" in value and temperature not in OVERLAY_COMMANDS["set_overlay"]["fields"]["temperature"]["allowed_values"]:
            raise ApplicationError("invalid_overlay_temperature", "Unsupported temperature overlay.", {"temperature": temperature})
        if "air_quality" in value and air_quality not in OVERLAY_COMMANDS["set_overlay"]["fields"]["air_quality"]["allowed_values"]:
            raise ApplicationError("invalid_overlay_air_quality", "Unsupported air-quality overlay.", {"air_quality": air_quality})
        duration_ms = value.get("duration_ms")
        if duration_ms is not None and (type(duration_ms) is not int or duration_ms <= 0):
            raise ApplicationError("invalid_overlay_duration", "duration_ms must be a positive integer.", {"duration_ms": duration_ms})
        self._behavior.set_overlay_override(temperature=temperature, air_quality=air_quality, duration_ms=duration_ms)
        result = self.overlay()
        self._emit("overlay_changed", result)
        return self._plain(result)

    def clear_overlay(self) -> dict:
        self._behavior.clear_overlay_override()
        result = self.overlay()
        self._emit("overlay_changed", result)
        return result

    def status(self) -> dict:
        return self._status(emit_visual_event=True)

    def _status(self, *, emit_visual_event: bool) -> dict:
        # Runtime supplies this same provider-neutral snapshot to the local
        # lifecycle status service consumed by Web Admin.
        snapshot = getattr(self._runtime, "application_status", None)
        result = snapshot() if snapshot is not None else {
            "robot": self.robot_state(), "visual": self.visual_state(),
            "environment": self.environment(), "motion": self.motion(),
        }
        result["robot"] = self.robot_state()
        result["health"] = self.health()
        result["overlay"] = self.overlay()
        result["presence"] = self.presence()
        result["attention"] = self.attention()
        result["observed_expression"] = self.observed_expression()
        result["expression_reaction"] = self.expression_reaction()
        result["touch"] = self.touch()
        result["voice"] = self.voice()
        interaction = getattr(self._runtime, "interaction_status", None)
        result["interaction"] = self._plain(interaction()) if interaction is not None else {
            "enabled": False, "configured_resolver": None, "active_resolver": None,
            "available": False, "default_language": None, "supported_languages": [],
            "last_resolution": {"status": None, "intent": None, "source_language": None},
            "unavailable_reason": "unconfigured"}
        result.setdefault("sensors", self.sensors())
        if emit_visual_event:
            self._emit("visual_state_changed", result["visual"])
        self._observe_semantic_system_state(result)
        return result

    def controller_status(self) -> dict:
        reader = getattr(self._runtime, "controller_status", None)
        return self._plain(reader()) if reader is not None else {"state": "unavailable"}

    def controller_serial_ports(self) -> list[dict]:
        reader = getattr(self._runtime, "controller_serial_ports", None)
        return self._plain(reader()) if reader is not None else []

    def controller_recent_messages(self) -> list[dict]:
        reader = getattr(self._runtime, "controller_recent_messages", None)
        return self._plain(reader()) if reader is not None else []

    def clear_controller_recent_messages(self) -> dict:
        action = getattr(self._runtime, "clear_controller_recent_messages", None)
        if action is not None:
            action()
        return {"cleared": True}

    def emit_snapshot_changes(self) -> None:
        """Publish bounded semantic snapshots when an adapter asks for one.

        This is intentionally pull-driven: it creates no telemetry thread and
        never streams raw samples.  A WebSocket adapter can call it after a
        state-changing command or its low-rate client heartbeat.
        """
        self._emit("environmental_state_changed", self.environment())
        self._emit("sensors_changed", self.sensors())
        self._emit("motion_state_changed", self.motion())
        self._emit("health_changed", self.health())
        self._emit("presence_changed", self.presence())
        self._emit("attention_changed", self.attention())
        self._emit("observed_expression_changed", self.observed_expression())
        self._emit("expression_reaction_changed", self.expression_reaction())
        self._emit("touch_changed", self.touch())
        self._emit("voice_changed", self.voice())

    def _voice_command(self, method, *, cancelled=False, operation):
        loop = self._runtime._loop
        if loop is None: raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        try:
            return asyncio.run_coroutine_threadsafe(method(cancelled=cancelled) if method.__name__ == "stop_listening" else method(), loop).result(timeout=2)
        except UnsupportedCaptureRate as error:
            logger.exception("VOICE SESSION: failed operation=%s exception_type=%s exception_message=%s",
                             operation, type(error).__name__, error)
            raise ApplicationError("unsupported_capture_rate", "The selected microphone does not support a usable PCM16 capture rate.",
                                   {"requested_rate": error.requested_rate, "device_default_rate": error.device_default_rate}, 503) from error
        except CaptureDeviceUnavailable as error:
            raise ApplicationError("capture_device_unavailable", "The configured microphone is unavailable.",
                                   {"reason": str(error)}, 503) from error
        except Exception as error:
            logger.exception("VOICE SESSION: failed operation=%s exception_type=%s exception_message=%s",
                             operation, type(error).__name__, error)
            raise ApplicationError("voice_unavailable", "Voice session could not be started or stopped.", {"reason": type(error).__name__}, 503) from error

    def start_listening(self): return self._voice_command(self._runtime.start_listening, operation="start")
    def stop_listening(self): return self._voice_command(self._runtime.stop_listening, operation="stop")
    def cancel_voice_session(self): return self._voice_command(self._runtime.stop_listening, cancelled=True, operation="cancel")

    def speak(self, text: str):
        text = self._validated_speech_text(text)
        loop = self._runtime._loop
        if loop is None:
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        try:
            asyncio.run_coroutine_threadsafe(self._runtime.accept_speech(text), loop).result(timeout=2)
            return {"status": "accepted"}
        except TTSBusyError as error:
            raise ApplicationError("tts_busy", "PHOS is already speaking.", status=409) from error
        except TTSProviderError as error:
            # The provider already logged its sanitized stable code.
            raise ApplicationError("tts_unavailable", "Text-to-speech is currently unavailable.", status=503) from error
        except (TTSConfigurationError, TTSError) as error:
            logger.warning("TTS: unavailable exception_type=%s", type(error).__name__)
            raise ApplicationError("tts_unavailable", "Text-to-speech is currently unavailable.", status=503) from error
        except Exception as error:
            logger.exception("TTS: failed exception_type=%s", type(error).__name__)
            raise ApplicationError("internal_error", "PHOS could not process the speech request.", status=500) from error

    async def speak_async(self, text: str):
        """Accept speech without blocking the runtime loop that consumes it."""
        text = self._validated_speech_text(text)
        loop = self._runtime._loop
        if loop is None:
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        if loop is not asyncio.get_running_loop():
            return await asyncio.to_thread(self.speak, text)
        try:
            await self._runtime.accept_speech(text)
            return {"status": "accepted"}
        except TTSBusyError as error:
            raise ApplicationError("tts_busy", "PHOS is already speaking.", status=409) from error
        except TTSProviderError as error:
            raise ApplicationError("tts_unavailable", "Text-to-speech is currently unavailable.", status=503) from error
        except (TTSConfigurationError, TTSError) as error:
            logger.warning("TTS: unavailable exception_type=%s", type(error).__name__)
            raise ApplicationError("tts_unavailable", "Text-to-speech is currently unavailable.", status=503) from error
        except Exception as error:
            logger.exception("TTS: failed exception_type=%s", type(error).__name__)
            raise ApplicationError("internal_error", "PHOS could not process the speech request.", status=500) from error

    @staticmethod
    def _validated_speech_text(text: str) -> str:
        if not isinstance(text, str) or not (text := text.strip()):
            raise ApplicationError("invalid_speech", "Speech text must not be empty.")
        if len(text) > 500:
            raise ApplicationError("invalid_speech", "Speech text exceeds the 500 character limit.")
        return text

    async def speak_interaction_response(self, text: str, language: str, *, intent: str) -> dict:
        """Speak a rendered response through the normal runtime TTS lifecycle.

        Language remains response metadata because the provider-neutral TTS
        contract currently accepts text only.
        """
        text = self._validated_speech_text(text)
        speech_text = _speech_text_normalizer.normalize(text, language)
        try:
            provider = "unknown"
            runtime_status = getattr(self._runtime, "application_status", None)
            if callable(runtime_status):
                speech = runtime_status().get("speech", {})
                provider = speech.get("tts", {}).get("active_provider") or provider
            logger.info("PHOS INTERACTION: response speech started intent=%s language=%s provider=%s",
                        intent, language, provider)
            logger.debug("PHOS TTS NORMALIZATION: language=%s normalizer=%s changed=%s", language,
                         _speech_text_normalizer.normalizer_name(language), str(speech_text != text).lower())
            await self._runtime.speak(speech_text)
            return {"status": "completed", "language": language}
        except TTSBusyError as error:
            raise ApplicationError("tts_busy", "PHOS is already speaking.", status=409) from error
        except TTSProviderError as error:
            raise ApplicationError("tts_unavailable", "Text-to-speech is currently unavailable.", status=503) from error
        except (TTSConfigurationError, TTSError) as error:
            logger.warning("TTS: unavailable exception_type=%s", type(error).__name__)
            raise ApplicationError("tts_unavailable", "Text-to-speech is currently unavailable.", status=503) from error
        except Exception as error:
            logger.exception("TTS: failed exception_type=%s", type(error).__name__)
            raise ApplicationError("internal_error", "PHOS could not process the speech request.", status=500) from error

    def config(self) -> dict:
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "Configuration service is unavailable.", status=503)
        result = self._lifecycle.execute("status")
        if not result.get("ok"):
            raise ApplicationError("service_unavailable", result.get("error", "Configuration service is unavailable."), status=503)
        saved = self._lifecycle.config_repository.load().to_dict()
        return {"saved": saved, "active": result["active"], "pending": result["changed"]}

    def register_mcp_manager(self, manager) -> None:
        self._mcp_manager = manager

    def mcp_settings(self) -> dict:
        if self._lifecycle is None or self._mcp_manager is None:
            raise ApplicationError("service_unavailable", "MCP runtime service is unavailable.", status=503)
        result = self._mcp_manager.status()
        result["authentication"] = self._lifecycle.config_repository.load().to_dict()["mcp"]["authentication"]
        result["authentication_restart_required"] = False
        return result

    def configure_mcp(self, patch: dict) -> dict:
        if (self._lifecycle is None or self._mcp_manager is None or not isinstance(patch, dict)
                or set(patch) - {"enabled", "port", "authentication", "confirm_anonymous_mcp"}):
            raise ApplicationError("invalid_mcp_settings", "MCP settings are invalid.")
        if type(patch.get("enabled")) is not bool or type(patch.get("port")) is not int or not 1 <= patch["port"] <= 65535:
            raise ApplicationError("invalid_mcp_settings", "MCP port must be an integer between 1 and 65535.")
        previous = self._lifecycle.config_repository.load()
        document = previous.to_dict()
        authentication = patch.get("authentication")
        if authentication is not None and (not isinstance(authentication, dict)
                                           or set(authentication) != {"mode", "anonymous_permission_profile"}):
            raise ApplicationError("invalid_mcp_settings", "MCP authentication settings are invalid.")
        if authentication and previous.mcp_authentication_mode == "bearer" and authentication["mode"] in {"none", "mixed"}:
            if patch.get("confirm_anonymous_mcp") is not True:
                raise ApplicationError("anonymous_mcp_confirmation_required", "Confirm anonymous MCP access before saving.", status=400)
        document["mcp"].update({key: value for key, value in patch.items() if key in {"enabled", "port"}})
        if authentication is not None:
            document["mcp"]["authentication"] = authentication
        candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
        listener_changed = (candidate.mcp_enabled != previous.mcp_enabled or candidate.mcp_port != previous.mcp_port)
        if listener_changed:
            try:
                result = self._mcp_manager.apply(enabled=candidate.mcp_enabled, port=candidate.mcp_port)
            except Exception as error:
                current = self._mcp_manager.status()
                message = (f"MCP could not start on port {patch['port']}. "
                           f"MCP remains available on port {current['bound_port']}." if current.get("bound_port")
                           else "MCP could not start on the requested port.")
                raise ApplicationError("port_in_use", message, status=409) from error
        else:
            result = self._mcp_manager.status()
        try:
            self._lifecycle.config_repository.save(candidate)
        except OSError as error:
            # Keep runtime and persistence coherent if storage fails.
            if listener_changed:
                self._mcp_manager.apply(enabled=previous.mcp_enabled, port=previous.mcp_port)
            raise ApplicationError("configuration_unavailable", "MCP settings could not be saved.", status=503) from error
        if authentication is not None:
            try:
                self._mcp_manager.configure_authentication(
                    mode=candidate.mcp_authentication_mode,
                    anonymous_permission_profile=candidate.mcp_anonymous_permission_profile,
                )
            except Exception as error:
                # The candidate was fully validated before persistence; an
                # activation failure is nevertheless surfaced rather than
                # falsely claiming the running policy changed.
                raise ApplicationError("mcp_authentication_unavailable",
                                       "MCP authentication settings were saved but could not be activated.", status=503) from error
        self._lifecycle.active["mcp"] = candidate.to_dict()["mcp"]
        result.update({"authentication": candidate.to_dict()["mcp"]["authentication"],
                       "restart_required": False})
        return result

    def request_admin_password_recovery(self):
        show = getattr(self._runtime, "show_recovery_code", None)
        if not callable(show):
            raise ApplicationError("service_unavailable", "Recovery display is unavailable.", status=503)
        available = getattr(self._runtime, "admin_overlay_available", None)
        if not callable(available) or not available():
            raise ApplicationError("service_unavailable", "Recovery display is unavailable.", status=503)
        code = self._admin_recovery.request()
        try:
            show(code, self._admin_recovery.expires)
        except Exception as error:
            self._admin_recovery.clear()
            raise ApplicationError("service_unavailable", "Recovery display is unavailable.", status=503) from error
        logger.info("PHOS ADMIN: recovery requested")
        return {"status": "requested"}

    def verify_admin_recovery_code(self, code):
        try: self._admin_recovery.verify(code)
        except ValueError as error: raise ApplicationError(str(error), "Recovery code could not be verified.") from error
        return {"status": "verified"}

    def clear_admin_overlay(self):
        clear = getattr(self._runtime, "clear_admin_overlay", None)
        if callable(clear): clear()
        return {"status": "cleared"}

    def get_admin_network_info(self):
        return self._runtime.admin_network_info()

    def show_admin_access_overlay(self):
        if not self._runtime.admin_network_info().get("admin_url"):
            raise ApplicationError("network_unavailable", "Admin network is unavailable.", status=503)
        try:
            self._runtime.show_admin_access_overlay()
        except RuntimeError as error:
            raise ApplicationError("service_unavailable", str(error), status=503) from error
        return {"status": "shown"}

    @staticmethod
    def _speech_configuration_reason(subsystem: str, provider: str | None, error: Exception) -> str:
        """Classify setup failures without exposing exception details or secrets."""
        if subsystem != "tts" or provider != "cartesia":
            return type(error).__name__
        message = str(error).casefold()
        if "credential" in message:
            return "cartesia_credential_missing"
        if "voice id" in message or "voice_id" in message:
            return "cartesia_voice_id_missing"
        if "model" in message:
            return "cartesia_model_missing"
        if "client could not be initialized" in message:
            return "cartesia_client_initialization_failed"
        return "cartesia_invalid_configuration"

    def _speech_transaction(self, patch, *, subsystem):
        """Build first, persist atomically, then publish; publication failure rolls back.

        This is intentionally main-process only.  IPC/Web wiring is a later step.
        """
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "Speech configuration is unavailable.", status=503)
        try:
            previous = self._lifecycle.config_repository.load()
        except (ConfigurationError, OSError) as error:
            raise ApplicationError("service_unavailable", "Speech configuration is unavailable.", status=503) from error
        document = previous.to_dict(); _merge(document, patch)
        provider = (document.get("voice", {}).get("stt", {}).get("provider") if subsystem == "stt"
                    else document.get("tts", {}).get("provider") if subsystem == "tts"
                    else document.get("tts", {}).get("audio_output", {}).get("player"))
        try:
            requested = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
            if subsystem == "stt":
                enabled, provider = requested.voice_enabled, requested.voice_stt_provider
                logger.info("PHOS SPEECH CONFIG: configuring subsystem=%s provider=%s", subsystem, provider)
                candidate = STTProviderFactory.create(requested, getattr(self._runtime, "_secrets_service", None)) if enabled else None
            elif subsystem == "tts":
                enabled, provider = requested.tts_enabled, requested.tts_provider
                logger.info("PHOS SPEECH CONFIG: configuring subsystem=%s provider=%s", subsystem, provider)
                candidate = TTSProviderFactory.create(requested, getattr(self._runtime, "_secrets_service", None)) if enabled else None
            else:
                logger.info("PHOS SPEECH CONFIG: configuring subsystem=%s provider=%s", subsystem, provider)
                candidate = AudioOutputProviderFactory.create(requested)
                enabled = True
        except (ConfigurationError, TTSError, ValueError, ImportError) as error:
            logger.warning("PHOS SPEECH CONFIG: configuration failed subsystem=%s provider=%s reason=%s",
                           subsystem, provider or "unknown",
                           self._speech_configuration_reason(subsystem, provider, error))
            raise ApplicationError("invalid_configuration", "Could not activate requested speech configuration.", status=400) from error
        try:
            self._lifecycle.config_repository.save(requested)
        except OSError as error:
            raise ApplicationError("persistence_failed", "Speech configuration could not be saved.", status=503) from error
        try:
            if subsystem == "stt":
                if candidate is not None: self._runtime.replace_stt_provider(candidate)
                self._runtime.set_stt_enabled(enabled)
            elif subsystem == "tts":
                if candidate is not None: self._runtime.replace_tts_provider(candidate)
                self._runtime.set_tts_enabled(enabled)
            else: self._runtime.replace_audio_output(candidate, config=requested)
        except Exception as error:
            # ConfigRepository uses atomic writes; restore the previous complete snapshot.
            try: self._lifecycle.config_repository.save(previous)
            except OSError: logger.exception("Speech configuration rollback failed")
            logger.warning("PHOS SPEECH CONFIG: configuration failed subsystem=%s provider=%s reason=%s",
                           subsystem, provider or "unknown",
                           self._speech_configuration_reason(subsystem, provider, error))
            raise ApplicationError("activation_failed", "Speech configuration could not be activated.", status=503) from error
        logger.info("PHOS SPEECH CONFIG: configured subsystem=%s provider=%s", subsystem, provider or "audio_output")
        return SpeechConfigurationResult(provider, provider, enabled, candidate is not None).document()

    def configure_stt(self, patch): return self._speech_transaction({"voice": patch}, subsystem="stt")
    def configure_tts(self, patch): return self._speech_transaction({"tts": patch}, subsystem="tts")
    def configure_audio_output(self, patch): return self._speech_transaction({"tts": {"audio_output": patch}}, subsystem="audio")

    def configure_eyes(self, patch: dict) -> dict:
        """Atomically save and apply the canonical Eyes fields."""
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "Eyes configuration is unavailable.", status=503)
        allowed = {"iris_color", "base_visual_source", "environment_overlays_enabled"}
        if not isinstance(patch, dict) or set(patch) != allowed:
            raise ApplicationError("invalid_configuration", "Complete Eyes configuration is required.")
        try:
            previous = self._lifecycle.config_repository.load()
        except (ConfigurationError, OSError) as error:
            raise ApplicationError("service_unavailable", "Eyes configuration is unavailable.", status=503) from error
        document = previous.to_dict()
        _merge(document["display"], patch)
        try:
            candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
        except ConfigurationError as error:
            raise ApplicationError("invalid_configuration", "Eyes configuration was rejected.", {"reason": str(error)}) from error
        try:
            self._lifecycle.config_repository.save(candidate)
            result = self._lifecycle.apply_eyes(candidate)
            if not result.get("ok"):
                raise RuntimeError(result.get("error", "Eyes configuration could not be applied."))
        except Exception as error:
            try:
                self._lifecycle.config_repository.save(previous)
            except OSError:
                logger.exception("PHOS EYES: configuration rollback failed")
            logger.exception("PHOS EYES: operation=appearance_eyes_update failed exception_type=%s message=%s",
                             type(error).__name__, str(error)[:256])
            raise ApplicationError("runtime_unavailable", "Eyes configuration could not be applied.", status=503) from error
        logger.info("PHOS EYES: configured iris_color=%s", candidate.iris_color)
        return {"saved": {name: candidate.to_dict()["display"][name] for name in sorted(allowed)},
                "applied": result.get("applied", [])}

    def configure_backgrounds(self, patch: dict) -> dict:
        """Atomically save and publish the canonical display.backgrounds block."""
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "Configuration service is unavailable.", status=503)
        allowed = {"enabled", "idle", "listening", "thinking", "speaking", "sleeping", "error"}
        if not isinstance(patch, dict) or set(patch) - allowed:
            raise ApplicationError("invalid_configuration", "Unsupported background configuration.")
        previous = self._lifecycle.config_repository.load()
        document = previous.to_dict()
        _merge(document["display"]["backgrounds"], patch)
        try:
            candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
        except ConfigurationError as error:
            raise ApplicationError("invalid_configuration", "Background configuration was rejected.", {"reason": str(error)}) from error
        try:
            self._lifecycle.config_repository.save(candidate)
            result = self._lifecycle.execute("reload")
            if not result.get("ok"):
                raise RuntimeError(result.get("error", "Background configuration could not be applied."))
        except Exception as error:
            try:
                self._lifecycle.config_repository.save(previous)
            except OSError:
                logger.exception("PHOS VISUAL: background configuration rollback failed")
            raise ApplicationError("runtime_unavailable", "Background configuration could not be applied.", status=503) from error
        logger.info("PHOS VISUAL: backgrounds configured enabled=%s", candidate.backgrounds_enabled)
        return {"saved": candidate.to_dict()["display"]["backgrounds"], "applied": result.get("applied", []),
                "status": self._runtime.application_status().get("backgrounds", {})}

    def configure_state_effects(self, patch: dict) -> dict:
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "Configuration service is unavailable.", status=503)
        allowed = {"enabled", "preset", "palette", "reduce_motion"}
        if not isinstance(patch, dict) or set(patch) - allowed:
            raise ApplicationError("invalid_configuration", "Unsupported state effects configuration.")
        previous = self._lifecycle.config_repository.load()
        document = previous.to_dict()
        _merge(document["display"]["state_effects"], patch)
        try:
            candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
        except ConfigurationError as error:
            raise ApplicationError("invalid_configuration", "State effects configuration was rejected.", {"reason": str(error)}) from error
        try:
            self._lifecycle.config_repository.save(candidate)
            result = self._lifecycle.execute("reload")
            if not result.get("ok"):
                raise RuntimeError(result.get("error", "State effects configuration could not be applied."))
        except Exception as error:
            try: self._lifecycle.config_repository.save(previous)
            except OSError: logger.exception("PHOS VISUAL: state effects rollback failed")
            raise ApplicationError("runtime_unavailable", "State effects configuration could not be applied.", status=503) from error
        return {"saved": candidate.to_dict()["display"]["state_effects"], "applied": result.get("applied", [])}

    def configure_eye_safe_layer(self, patch: dict) -> dict:
        if self._lifecycle is None or not isinstance(patch, dict) or set(patch) - {"enabled", "mode"}:
            raise ApplicationError("invalid_configuration", "Unsupported eye safe layer configuration.")
        previous = self._lifecycle.config_repository.load()
        document = previous.to_dict()
        _merge(document["display"]["eye_safe_layer"], patch)
        try:
            candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
            self._lifecycle.config_repository.save(candidate)
            result = self._lifecycle.execute("reload")
            if not result.get("ok"):
                raise RuntimeError(result.get("error", "Eye safe layer could not be applied."))
        except (ConfigurationError, OSError, RuntimeError) as error:
            try: self._lifecycle.config_repository.save(previous)
            except OSError: logger.exception("PHOS VISUAL: eye safe layer rollback failed")
            raise ApplicationError("runtime_unavailable", "Eye safe layer could not be applied.", status=503) from error
        return {"saved": candidate.to_dict()["display"]["eye_safe_layer"], "applied": result.get("applied", [])}

    def appearance_preview(self, options: dict) -> dict:
        if self._lifecycle is None or not isinstance(options, dict):
            raise ApplicationError("invalid_preview", "Preview options are invalid.")
        try:
            from robot.ui.appearance_preview import render_preview
            current = self._lifecycle.config_repository.load()
            skin_id = options.get("skin_id")
            if skin_id is not None:
                skin = SkinRepository(self._lifecycle.path).get(skin_id)
                snapshot, _ = available_appearance_snapshot(skin.appearance, self._lifecycle.path.parent)
                document = apply_appearance_snapshot(current.to_dict(), snapshot)
                current = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
            return {"svg": render_preview(current, options)}
        except (ValueError, ConfigurationError, OSError) as error:
            raise ApplicationError("preview_unavailable", "Appearance preview could not be rendered.", status=400) from error

    def _skins(self) -> SkinRepository:
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "Skin service is unavailable.", status=503)
        config = self._lifecycle.config_repository.load()
        return SkinRepository(self._lifecycle.path, catalog_file=config.resolve_path(config.appearance_catalog_file))

    @staticmethod
    def _owns_live_backgrounds(skin_id: str, backgrounds: dict) -> bool:
        prefix = f"backgrounds/skins/{skin_id}/"
        return any(isinstance(backgrounds.get(state), str) and backgrounds[state].startswith(prefix)
                   for state in ("idle", "listening", "thinking", "speaking", "sleeping", "error"))

    def skins(self) -> list[dict]:
        try:
            document = self._lifecycle.config_repository.load().to_dict()
            current_appearance = appearance_snapshot(document)
            current_backgrounds = document["display"]["backgrounds"]
            result = []
            for skin in self._skins().list():
                item = skin.document()
                _, item["missing_backgrounds"] = available_appearance_snapshot(skin.appearance, self._lifecycle.path.parent)
                item["in_use"] = appearance_semantically_matches(current_appearance, skin.appearance, self._lifecycle.path.parent)
                item["delete_blocked"] = not skin.built_in and self._owns_live_backgrounds(skin.id, current_backgrounds)
                result.append(item)
            return result
        except ConfigurationError as error: raise ApplicationError("invalid_skin", str(error)) from error

    def create_skin(self, payload: dict) -> dict:
        if not isinstance(payload, dict) or set(payload) - {"name", "description"}:
            raise ApplicationError("invalid_skin", "Skin details are invalid.")
        try:
            skin = self._skins().create(payload.get("name", ""), payload.get("description", ""),
                                        appearance_snapshot(self._lifecycle.config_repository.load().to_dict()))
            return skin.document()
        except (ConfigurationError, OSError) as error: raise ApplicationError("invalid_skin", str(error)) from error

    def delete_skin(self, skin_id: str) -> dict:
        try:
            references = getattr(self._lifecycle, "agent_skin_references", lambda _skin_id: ())(skin_id)
            if references:
                raise ApplicationError("skin_in_use", "Skin is assigned to one or more agents. Remove or replace those assignments before deleting it.", status=409)
            current = self._lifecycle.config_repository.load().to_dict()["display"]["backgrounds"]
            if self._owns_live_backgrounds(skin_id, current):
                raise ApplicationError("skin_in_use", "This skin is currently used by PHOS. Apply another skin before deleting it.", status=409)
            self._skins().delete(skin_id)
            # A persisted global identity may now be unavailable.  Reconcile
            # through the same lifecycle boundary so it immediately falls back
            # to legacy global appearance and analytical personality.
            reconcile = getattr(self._lifecycle, "reconcile_effective_appearance", None)
            if callable(reconcile):
                reconcile()
            return {"deleted": skin_id}
        except ApplicationError:
            raise
        except (ConfigurationError, OSError) as error: raise ApplicationError("invalid_skin", str(error)) from error

    def update_skin_led_palette(self, skin_id: str, palette: dict | None) -> dict:
        if not isinstance(skin_id, str):
            raise ApplicationError("invalid_skin", "Skin identifier is invalid.")
        try:
            skin = self._skins().update_led_palette(skin_id, palette)
            # This is safe and transient: reconciliation applies the palette
            # only when this skin is actually the active appearance.
            reconcile = getattr(self._lifecycle, "reconcile_effective_appearance", None)
            if callable(reconcile):
                reconcile()
            return skin.document()
        except (ConfigurationError, OSError) as error:
            raise ApplicationError("invalid_skin", str(error)) from error

    def preview_skin(self, skin_id: str) -> dict:
        """Apply a Skin only to the live display; never save configuration."""
        if not isinstance(skin_id, str): raise ApplicationError("invalid_skin", "Skin identifier is invalid.")
        try:
            current = self._lifecycle.config_repository.load()
            skin = self._skins().get(skin_id)
            snapshot, missing = available_appearance_snapshot(skin.appearance, self._lifecycle.path.parent)
            candidate = RuntimeConfig.from_dict(apply_appearance_snapshot(current.to_dict(), snapshot),
                                                base_dir=self._lifecycle.path.parent)
            result = self._lifecycle.apply_temporary_appearance(candidate)
            if not result.get("ok"): raise RuntimeError(result.get("error", "Skin preview could not be applied."))
        except (ConfigurationError, OSError, RuntimeError) as error:
            raise ApplicationError("skin_preview_failed", "Skin preview could not be applied; saved appearance was unchanged.", status=503) from error
        return {"skin": skin.document(), "applied": result.get("applied", []), "missing_backgrounds": missing}

    def apply_skin(self, skin_id: str) -> dict:
        """Validate the entire skin before one canonical save/reload transaction."""
        if not isinstance(skin_id, str): raise ApplicationError("invalid_skin", "Skin identifier is invalid.")
        previous = self._lifecycle.config_repository.load()
        try:
            skin = self._skins().get(skin_id)
            snapshot, missing_backgrounds = available_appearance_snapshot(skin.appearance, self._lifecycle.path.parent)
            document = apply_appearance_snapshot(previous.to_dict(), snapshot)
            document["appearance"]["global_skin_id"] = skin.id
            candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
            self._lifecycle.config_repository.save(candidate)
            result = self._lifecycle.execute("reload")
            if not result.get("ok"): raise RuntimeError(result.get("error", "Skin could not be applied."))
        except (ConfigurationError, OSError, RuntimeError) as error:
            try: self._lifecycle.config_repository.save(previous)
            except OSError: logger.exception("PHOS SKIN: rollback failed")
            raise ApplicationError("skin_apply_failed", "Skin could not be applied; appearance was unchanged.", {"reason": str(error)}, status=503) from error
        return {"skin": skin.document(), "applied": result.get("applied", []), "missing_backgrounds": missing_backgrounds}

    def import_skin(self, payload: dict) -> dict:
        if (not isinstance(payload, dict) or set(payload) != {"content"}
                or not isinstance(payload["content"], (bytes, bytearray))):
            raise ApplicationError("invalid_skin", "Skin import is invalid.")
        try: return self._skins().import_package(payload["content"]).document()
        except (ConfigurationError, OSError) as error: raise ApplicationError("invalid_skin", str(error)) from error

    def export_skin(self, skin_id: str) -> dict:
        if not isinstance(skin_id, str): raise ApplicationError("invalid_skin", "Skin identifier is invalid.")
        try: return {"content": self._skins().export(skin_id)}
        except (ConfigurationError, OSError) as error: raise ApplicationError("invalid_skin", str(error)) from error

    def background_assets(self) -> list[dict]:
        """List only safe, existing images in the canonical asset directory."""
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "Configuration service is unavailable.", status=503)
        directory = (self._lifecycle.path.parent / "backgrounds").resolve()
        if not directory.is_dir():
            return []
        return [{"name": path.name, "format": path.suffix[1:].lower()}
                for path in sorted(directory.iterdir())
                if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg"}]

    def upload_background(self, upload: dict) -> dict:
        if self._lifecycle is None or not isinstance(upload, dict):
            raise ApplicationError("service_unavailable", "Background upload is unavailable.", status=503)
        content, name = upload.get("content"), upload.get("name")
        if (not isinstance(name, str) or not name or len(name) > 96 or name != Path(name).name
                or ".." in name or any(ord(char) < 32 for char in name)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]*\.(?:png|jpe?g)", name, re.IGNORECASE)):
            raise ApplicationError("invalid_filename", "Choose a safe PNG or JPEG filename.")
        maximum_bytes = self._lifecycle.config_repository.load().background_max_upload_bytes
        if not isinstance(content, (bytes, bytearray)) or not content:
            raise ApplicationError("invalid_image", "Image must not be empty.")
        if len(content) > maximum_bytes:
            raise ApplicationError("file_too_large", f"Image exceeds the {maximum_bytes // (1024 * 1024)} MiB limit.", status=413)
        try:
            import cv2, numpy as np
            image = cv2.imdecode(np.frombuffer(content, dtype=np.uint8), cv2.IMREAD_COLOR)
            if (image is None or not image.shape[0] or not image.shape[1]
                    or image.shape[1] > _MAX_BACKGROUND_DIMENSIONS[0]
                    or image.shape[0] > _MAX_BACKGROUND_DIMENSIONS[1]):
                raise ValueError
            extension = ".png" if content.startswith(b"\x89PNG\r\n\x1a\n") else ".jpg" if content.startswith(b"\xff\xd8") else None
        except ImportError:
            details = _header_image_details(content)
            if details is None:
                extension = None
            else:
                extension, width, height = details
                if width > _MAX_BACKGROUND_DIMENSIONS[0] or height > _MAX_BACKGROUND_DIMENSIONS[1]:
                    extension = None
        except ValueError:
            extension = None
        if extension is None:
            raise ApplicationError("invalid_image", "Upload a valid PNG or JPEG image.")
        directory = (self._lifecycle.path.parent / "backgrounds").resolve()
        directory.mkdir(mode=0o750, exist_ok=True)
        if Path(name).suffix.lower() != extension and not (extension == ".jpg" and Path(name).suffix.lower() == ".jpeg"):
            raise ApplicationError("invalid_image", "Filename extension does not match the decoded image.")
        target = directory / name
        if target.exists():
            raise ApplicationError("asset_exists", f'A background named "{name}" already exists.', status=409)
        fd, temporary = tempfile.mkstemp(prefix=".upload-", dir=directory)
        try:
            with os.fdopen(fd, "wb") as output:
                output.write(content); output.flush(); os.fsync(output.fileno())
            # Refuse a concurrent winner rather than overwriting it.
            if target.exists():
                raise ApplicationError("asset_exists", f'A background named "{name}" already exists.', status=409)
            os.replace(temporary, target)
        finally:
            if os.path.exists(temporary): os.unlink(temporary)
        return {"name": name, "format": extension[1:]}

    def delete_background(self, name: str) -> dict:
        """Clear canonical references before removing one managed asset."""
        if self._lifecycle is None or not isinstance(name, str):
            raise ApplicationError("service_unavailable", "Background deletion is unavailable.", status=503)
        if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]*\.(?:png|jpe?g)", name, re.IGNORECASE)
                or name != Path(name).name or ".." in name):
            raise ApplicationError("invalid_asset", "Invalid background asset name.")
        directory = (self._lifecycle.path.parent / "backgrounds").resolve()
        target = directory / name
        if not target.is_file():
            raise ApplicationError("asset_not_found", "Background asset was not found.", status=404)
        current = self._lifecycle.config_repository.load()
        assignments = {state: None for state in ("idle", "listening", "thinking", "speaking", "sleeping", "error")
                       if getattr(current, f"background_{state}") == Path("backgrounds") / name}
        if assignments:
            self.configure_backgrounds(assignments)
        try:
            target.unlink()
        except OSError as error:
            raise ApplicationError("deletion_failed", "Background assignments were reset, but the file could not be removed.", status=503) from error
        return {"name": name, "reset_states": sorted(assignments), "status": self._runtime.application_status().get("backgrounds", {})}

    def update_config(self, patch: dict) -> dict:
        """Validate and persist a partial canonical-config edit, then reload safely."""
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "Configuration service is unavailable.", status=503)
        if not isinstance(patch, dict):
            raise ApplicationError("invalid_configuration", "Configuration update must be a JSON object.")
        with self._lifecycle._lock, self._mqtt_review_lock:
            document = self._lifecycle.config_repository.load().to_dict()
            from copy import deepcopy
            previous_mqtt = deepcopy(document["mqtt"])
            _merge(document, patch)
            try:
                candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
                if "mqtt" in patch:
                    from robot.mqtt_config import preserve_mqtt_authorization
                    document["mqtt"] = preserve_mqtt_authorization(previous_mqtt, document["mqtt"],
                        runtime=self.mqtt_authorization_settings())
                    candidate = RuntimeConfig.from_dict(document, base_dir=self._lifecycle.path.parent)
                self._lifecycle.config_repository.save(candidate)
            except (ConfigurationError, OSError) as error:
                raise ApplicationError("invalid_configuration", "Configuration update was rejected.", {"reason": str(error)}) from error
            result = self._lifecycle.execute("reload")
            if not result.get("ok"):
                raise ApplicationError("runtime_unavailable", result.get("error", "Configuration was saved but could not be applied."), status=503)
            return {"saved": document, "applied": result.get("applied", []), "pending": result.get("restart_required", [])}

    def configure_runtime(self, candidate: RuntimeConfig) -> dict:
        """Apply Runtime-page changes through the lifecycle reconfiguration boundary."""
        if self._lifecycle is None:
            raise ApplicationError("service_unavailable", "Runtime configuration service is unavailable.", status=503)
        if isinstance(candidate, dict):
            try:
                candidate = RuntimeConfig.from_dict(candidate, base_dir=self._lifecycle.path.parent)
            except ConfigurationError as error:
                raise ApplicationError("invalid_configuration", "Runtime settings are invalid.", {"reason": str(error)}) from error
        # A deliberately standalone administration instance has no PHOS
        # runtime to reconfigure.  It may still repair/persist canonical
        # settings, but must report every changed field as pending rather than
        # pretending a hot update happened.
        if not self._lifecycle._application_ready:
            try:
                self._lifecycle.config_repository.save(candidate)
            except OSError as error:
                raise ApplicationError("configuration_unavailable", "Runtime settings could not be saved.", status=503) from error
            saved = candidate.to_dict()
            return {"saved": saved, "active": self._lifecycle.active,
                    "applied": [], "pending": changed_fields(self._lifecycle.active, saved)}
        result = self._lifecycle.apply_runtime_settings(candidate)
        if not result.get("ok"):
            raise ApplicationError("runtime_unavailable", result.get("error", "Runtime settings could not be applied."), status=503)
        return {"saved": candidate.to_dict(), "active": result["active"],
                "applied": result.get("applied", []), "pending": result.get("restart_required", [])}

    def set_visual_source(self, source: str) -> dict:
        if source not in COMMANDS["set_visual_source"].allowed_values:
            raise ApplicationError("invalid_visual_source", "Unsupported visual source.", {"source": source})
        if self._lifecycle is not None:
            # This is a canonical runtime setting.  Persist and validate it
            # through the existing configuration/lifecycle boundary rather
            # than leaving a browser command to be lost at the next restart.
            self.update_config({"display": {"base_visual_source": source}})
        else:
            # Direct service construction (tests/local embedding) has no
            # canonical persistence boundary, but still uses the runtime's
            # semantic source application service.
            self._runtime.apply_base_visual_source(type("Config", (), {"base_visual_source": source})())
        payload = {"source": source, "active_visual_source": self._behavior.base_visual_source,
                   "visual": self.visual_state()}
        self._emit("visual_state_changed", payload)
        return payload

    def signal_user(self, signal: str) -> dict:
        if signal not in USER_SIGNAL_INTENTS:
            raise ApplicationError("invalid_signal", "Unsupported user signal.", {"signal": signal})
        loop = self._runtime._loop
        if loop is None:
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        try:
            return self._plain(asyncio.run_coroutine_threadsafe(self._runtime.signal_user(signal), loop).result(timeout=2))
        except Exception as error:
            raise ApplicationError("led_unavailable", "PHOS could not apply the semantic LED signal.", status=503) from error

    async def signal_user_async(self, signal: str) -> dict:
        """Apply a semantic signal without synchronously blocking its runtime loop."""
        if signal not in USER_SIGNAL_INTENTS:
            raise ApplicationError("invalid_signal", "Unsupported user signal.", {"signal": signal})
        loop = self._runtime._loop
        if loop is None:
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        if loop is not asyncio.get_running_loop():
            return await asyncio.to_thread(self.signal_user, signal)
        try:
            return self._plain(await self._runtime.signal_user(signal))
        except Exception as error:
            raise ApplicationError("led_unavailable", "PHOS could not apply the semantic LED signal.", status=503) from error

    def request_transient_overlay(self, value: dict) -> dict:
        """Submit semantic presentation context without exposing renderer controls."""
        if not isinstance(value, dict) or set(value) - {"intent", "source", "message", "duration_seconds"}:
            raise ApplicationError("invalid_overlay_request", "Overlay request has unsupported fields.")
        intent, source = value.get("intent"), value.get("source")
        if intent not in {"success", "info", "attention", "warning", "error", "sensor_alert"}:
            raise ApplicationError("invalid_overlay_intent", "Unsupported overlay intent.")
        if not isinstance(source, str) or not source:
            raise ApplicationError("invalid_overlay_source", "Overlay source is required.")
        loop = self._runtime._loop
        if loop is None:
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        try:
            return self._plain(asyncio.run_coroutine_threadsafe(
                self._runtime.request_transient_overlay(intent, source, message=value.get("message"),
                                                        duration_seconds=value.get("duration_seconds")), loop).result(timeout=2))
        except ValueError as error:
            raise ApplicationError("invalid_overlay_request", str(error)) from error
        except Exception as error:
            raise ApplicationError("overlay_unavailable", "PHOS could not apply the semantic overlay.", status=503) from error

    def clear_transient_overlay(self, source: str) -> dict:
        loop = self._runtime._loop
        if loop is None:
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        try:
            return self._plain(asyncio.run_coroutine_threadsafe(self._runtime.clear_transient_overlay(source), loop).result(timeout=2))
        except Exception as error:
            raise ApplicationError("overlay_unavailable", "PHOS could not clear the semantic overlay.", status=503) from error

    def set_expression(self, expression: str) -> dict:
        try:
            target = FaceExpression(expression)
        except (TypeError, ValueError) as error:
            raise ApplicationError("invalid_expression", "Unsupported semantic expression.", {"expression": expression}) from error
        if target not in COMMANDS["set_expression"].allowed_members:
            raise ApplicationError("unsupported_expression_command", "Expression is not writable through this command.",
                                   {"expression": expression})
        self._behavior.set_manual_expression(target)
        payload = {"expression": target.value, "manual_override": self._behavior.manual_expression_state(),
                   "visual": self.visual_state()}
        self._emit("expression_changed", payload)
        return payload

    def request_agent_visual_state(self, agent_id: str, state: str, duration_ms: int | None = None) -> dict:
        """Apply one authenticated agent's temporary presentation lease.

        This deliberately bypasses neither the Agent facade nor the actual
        RobotCore state machine: it addresses only the manager composed by the
        runtime for bounded visual requests.
        """
        manager = getattr(self._runtime, "_agent_visual_state", None)
        if not self._core.is_running or manager is None:
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        # ``idle`` is always a release.  Discard an adapter's optional duration
        # before the manager evaluates thinking-specific duration constraints.
        if state == RobotState.IDLE.value:
            duration_ms = None
        try:
            result = manager.request(agent_id, state, duration_ms=duration_ms,
                                     actual_state=self._core.state)
        except ValueError as error:
            raise ApplicationError("invalid_visual_state_request", str(error), status=400) from error
        except RuntimeError as error:
            raise ApplicationError("runtime_unavailable", "PHOS visual-state service is unavailable.", status=503) from error
        return asdict(result)

    async def request_agent_eye_intent(self, agent_id: str, kind: str, values: dict) -> dict:
        """Validate and submit intent on the runtime loop; never await animation."""
        try:
            intent = EyeIntent.validate(kind, values)
        except ValueError as error:
            raise ApplicationError("invalid_eye_intent", str(error)) from error
        loop = getattr(self._runtime, "_loop", None)
        if not self._core.is_running or loop is None or not loop.is_running():
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)

        async def accept():
            if not self._core.is_running:
                raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
            result = self._behavior.request_eye_intent(agent_id, intent)
            output_mode = getattr(self._runtime, "eye_output_mode", lambda: "unknown")()
            return {**result, "output_mode": output_mode}

        if loop is asyncio.get_running_loop():
            return await accept()
        return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(accept(), loop))

    def clear_agent_eye_intents(self, agent_id: str) -> None:
        """Revoke transient requests on the existing runtime event loop."""
        loop = getattr(self._runtime, "_loop", None)
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(self._behavior.clear_eye_intents, agent_id)

    async def wait_for_agent_visual_appearance(self) -> None:
        """Wait for already-requested appearance work at the display boundary."""
        barrier = getattr(self._runtime, "visual_configuration_barrier", None)
        if not self._core.is_running or not callable(barrier):
            raise ApplicationError("runtime_unavailable", "PHOS visual-state service is unavailable.", status=503)
        try:
            await asyncio.wait_for(asyncio.wrap_future(barrier()), timeout=STATE_COMMAND_TIMEOUT_SECONDS)
        except asyncio.TimeoutError as error:
            raise ApplicationError("runtime_unavailable", "PHOS appearance update timed out.", status=503) from error
        except RuntimeError as error:
            raise ApplicationError("runtime_unavailable", "PHOS appearance update is unavailable.", status=503) from error
        except Exception as error:
            raise ApplicationError("runtime_unavailable", "PHOS appearance update failed.", status=503) from error

    async def _accept_state_command(self, target: RobotState, submitted_at: float):
        """Run on the runtime loop and acknowledge immediately after commit."""
        dequeued_at = time.monotonic()
        logger.debug("PHOS COMMAND: state target=%s dequeued_ms=%.1f", target.value,
                    (dequeued_at - submitted_at) * 1000)
        transition = await self._core.accept_transition_to(target, reason="remote_api")
        logger.debug("PHOS COMMAND: state target=%s applied_ms=%.1f", target.value,
                    (time.monotonic() - submitted_at) * 1000)
        return transition

    def set_state(self, state: str) -> dict:
        try:
            target = RobotState(state)
        except (TypeError, ValueError) as error:
            raise ApplicationError("invalid_robot_state", "Unsupported robot state.", {"state": state}) from error
        if target not in COMMANDS["set_robot_state"].allowed_members:
            raise ApplicationError("unsupported_state_command", "Robot state is runtime-only.", {"state": state})
        loop = self._runtime._loop
        if loop is None:
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        submitted_at = time.monotonic()
        if self._core.state is target:
            logger.info("PHOS COMMAND: state target=%s accepted already_current=true", target.value)
            return self.robot_state()
        future = asyncio.run_coroutine_threadsafe(self._accept_state_command(target, submitted_at), loop)
        try:
            future.result(timeout=STATE_COMMAND_TIMEOUT_SECONDS)
        except InvalidStateTransition as error:
            raise ApplicationError("invalid_state_transition", str(error),
                                   {"current": self._core.state.value, "target": target.value}, status=409) from error
        except TimeoutError as error:
            # A queued coroutine must never execute after its requester was
            # told that PHOS did not accept it. If it is already running, the
            # state commit is synchronous and can be acknowledged truthfully.
            cancelled = future.cancel()
            if not cancelled and self._core.state is target:
                logger.info("PHOS COMMAND: state target=%s accepted after_timeout=true", target.value)
                return self.robot_state()
            phase = "queued_cancelled" if cancelled else "runtime_unresponsive"
            logger.warning("PHOS COMMAND: state timeout target=%s phase=%s elapsed_ms=%.1f", target.value, phase,
                           (time.monotonic() - submitted_at) * 1000)
            raise ApplicationError("runtime_unavailable", "PHOS did not accept the state command in time.", status=503) from error
        logger.info("PHOS COMMAND: state target=%s accepted", target.value)
        return self.robot_state()

    async def set_state_async(self, state: str) -> dict:
        """Apply a state command from the runtime loop without self-deadlock."""
        try:
            target = RobotState(state)
        except (TypeError, ValueError) as error:
            raise ApplicationError("invalid_robot_state", "Unsupported robot state.", {"state": state}) from error
        if target not in COMMANDS["set_robot_state"].allowed_members:
            raise ApplicationError("unsupported_state_command", "Robot state is runtime-only.", {"state": state})
        loop = self._runtime._loop
        if loop is None:
            raise ApplicationError("runtime_unavailable", "PHOS runtime is not running.", status=503)
        if loop is not asyncio.get_running_loop():
            return await asyncio.to_thread(self.set_state, state)
        if self._core.state is target:
            return self.robot_state()
        submitted_at = time.monotonic()
        try:
            await asyncio.wait_for(self._accept_state_command(target, submitted_at), STATE_COMMAND_TIMEOUT_SECONDS)
        except InvalidStateTransition as error:
            raise ApplicationError("invalid_state_transition", str(error),
                                   {"current": self._core.state.value, "target": target.value}, status=409) from error
        except asyncio.TimeoutError as error:
            raise ApplicationError("runtime_unavailable", "PHOS did not accept the state command in time.", status=503) from error
        return self.robot_state()


def _merge(target: dict, patch: dict) -> None:
    for key, value in patch.items():
        if key not in target:
            raise ConfigurationError(f"Unknown configuration field: {key}")
        if isinstance(value, dict):
            if not isinstance(target[key], dict):
                raise ConfigurationError(f"Configuration field is not an object: {key}")
            _merge(target[key], value)
        else:
            target[key] = value


def _command(definition: CommandDefinition) -> dict:
    command = {"method": definition.method, "endpoint": definition.endpoint,
               "field": definition.field, "allowed_values": definition.allowed_values}
    if definition is COMMANDS["set_robot_state"]:
        command["transitions"] = transition_graph()
    return command
