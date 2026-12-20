# SPDX-License-Identifier: Apache-2.0
"""A small semantic permission boundary for authenticated agent adapters."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import logging
from types import MappingProxyType
from typing import Any, Mapping


logger = logging.getLogger(__name__)


class AgentPermission(str, Enum):
    """Semantic permissions, intentionally independent of providers or hardware."""

    READ_STATUS = "read_status"
    READ_PHYSICAL_CONTEXT = "read_physical_context"
    READ_PHYSICAL_HISTORY = "read_physical_history"
    READ_PERCEPTION = "read_perception"
    READ_CAMERA_SNAPSHOT = "read_camera_snapshot"
    CONTROL_EXPRESSION = "control_expression"
    CONTROL_VISUAL_STATE = "control_visual_state"
    CONTROL_VOICE = "control_voice"
    CONTROL_SLEEP = "control_sleep"
    SIGNAL_USER = "signal_user"


class AgentOperation(str, Enum):
    """The deliberately small public operation vocabulary for agent adapters."""

    STATUS = "status"
    GET_PHYSICAL_CONTEXT = "get_physical_context"
    GET_PHYSICAL_ASSESSMENT = "get_physical_assessment"
    QUERY_PHYSICAL_HISTORY = "query_physical_history"
    PRESENCE = "presence"
    ATTENTION = "attention"
    OBSERVED_EXPRESSION = "observed_expression"
    VISIBLE_OBJECTS = "visible_objects"
    CAMERA_SNAPSHOT = "camera_snapshot"
    SET_EXPRESSION = "set_expression"
    SET_EYE_GAZE = "set_eye_gaze"
    SET_PUPIL_SIZE = "set_pupil_size"
    BLINK = "blink"
    SET_VISUAL_STATE = "set_visual_state"
    SPEAK = "speak"
    SLEEP = "sleep"
    WAKE = "wake"
    SIGNAL_USER = "signal_user"


OPERATION_PERMISSIONS: Mapping[AgentOperation, AgentPermission] = MappingProxyType({
    AgentOperation.STATUS: AgentPermission.READ_STATUS,
    AgentOperation.GET_PHYSICAL_CONTEXT: AgentPermission.READ_PHYSICAL_CONTEXT,
    AgentOperation.GET_PHYSICAL_ASSESSMENT: AgentPermission.READ_PHYSICAL_HISTORY,
    AgentOperation.QUERY_PHYSICAL_HISTORY: AgentPermission.READ_PHYSICAL_HISTORY,
    AgentOperation.PRESENCE: AgentPermission.READ_PERCEPTION,
    AgentOperation.ATTENTION: AgentPermission.READ_PERCEPTION,
    AgentOperation.OBSERVED_EXPRESSION: AgentPermission.READ_PERCEPTION,
    AgentOperation.VISIBLE_OBJECTS: AgentPermission.READ_PERCEPTION,
    AgentOperation.CAMERA_SNAPSHOT: AgentPermission.READ_CAMERA_SNAPSHOT,
    AgentOperation.SET_EXPRESSION: AgentPermission.CONTROL_EXPRESSION,
    AgentOperation.SET_EYE_GAZE: AgentPermission.CONTROL_EXPRESSION,
    AgentOperation.SET_PUPIL_SIZE: AgentPermission.CONTROL_EXPRESSION,
    AgentOperation.BLINK: AgentPermission.CONTROL_EXPRESSION,
    AgentOperation.SET_VISUAL_STATE: AgentPermission.CONTROL_VISUAL_STATE,
    AgentOperation.SPEAK: AgentPermission.CONTROL_VOICE,
    AgentOperation.SLEEP: AgentPermission.CONTROL_SLEEP,
    AgentOperation.WAKE: AgentPermission.CONTROL_SLEEP,
    AgentOperation.SIGNAL_USER: AgentPermission.SIGNAL_USER,
})


class AgentProfile(str, Enum):
    """The two in-code profiles available before adapter/authentication design."""

    STANDARD = "standard"
    OBSERVER = "observer"


_READ_PERMISSIONS = frozenset({
    AgentPermission.READ_STATUS,
    AgentPermission.READ_PHYSICAL_CONTEXT,
    AgentPermission.READ_PERCEPTION,
})

AGENT_ACCESS_PROFILES: Mapping[AgentProfile, frozenset[AgentPermission]] = MappingProxyType({
    AgentProfile.STANDARD: frozenset(AgentPermission),
    AgentProfile.OBSERVER: _READ_PERMISSIONS,
})
DEFAULT_AGENT_PROFILE = AgentProfile.STANDARD


@dataclass(frozen=True)
class AgentAccess:
    """An immutable set of permissions assigned by a future trusted adapter."""

    permissions: frozenset[AgentPermission] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        try:
            normalized = frozenset(AgentPermission(permission) for permission in self.permissions)
        except (TypeError, ValueError) as error:
            raise ValueError("AgentAccess permissions must be AgentPermission values.") from error
        object.__setattr__(self, "permissions", normalized)

    @classmethod
    def for_profile(cls, profile: AgentProfile | str = DEFAULT_AGENT_PROFILE) -> "AgentAccess":
        try:
            selected = AgentProfile(profile)
        except (TypeError, ValueError) as error:
            raise ValueError("Unknown agent access profile.") from error
        return cls(AGENT_ACCESS_PROFILES[selected])


class AgentPermissionDenied(PermissionError):
    """A denied semantic operation, distinct from availability or validation errors."""

    def __init__(self, operation: AgentOperation, permission: AgentPermission) -> None:
        self.operation, self.permission = operation, permission
        super().__init__(f"Agent operation '{operation.value}' requires '{permission.value}'.")


class AgentPermissionService:
    """Pure deterministic permission evaluation with no runtime side effects."""

    @staticmethod
    def is_allowed(access: AgentAccess, permission: AgentPermission) -> bool:
        return permission in access.permissions

    def require(self, access: AgentAccess, operation: AgentOperation) -> None:
        required = OPERATION_PERMISSIONS[operation]
        if self.is_allowed(access, required):
            return
        logger.warning("PHOS AGENT: operation denied operation=%s required_permission=%s",
                       operation.value, required.value)
        raise AgentPermissionDenied(operation, required)


class AgentApplicationService:
    """Permission-checked semantic facade over ``PhosApplicationService``.

    It intentionally contains only stable semantic reads and actions.  Granted
    permission does not alter the validation, capability, arbitration, or
    lifecycle behavior of the delegated application method.
    """

    __slots__ = ("_application", "_access", "_identity", "_permissions")

    def __init__(self, application, identity_or_access,
                 permissions: AgentPermissionService | None = None) -> None:
        from .agent_identity import AgentIdentity

        self._application = application
        # ``AgentAccess`` remains accepted for in-process compatibility while
        # adapters migrate to explicit identities. MCP always supplies identity.
        if isinstance(identity_or_access, AgentIdentity):
            self._identity = identity_or_access
            self._access = AgentAccess.for_profile(identity_or_access.permission_profile)
        elif isinstance(identity_or_access, AgentAccess):
            self._identity = None
            self._access = identity_or_access
        else:
            raise TypeError("AgentApplicationService requires AgentIdentity or AgentAccess.")
        self._permissions = permissions or AgentPermissionService()

    def _require(self, operation: AgentOperation) -> None:
        self._permissions.require(self._access, operation)

    def status(self) -> dict[str, Any]:
        self._require(AgentOperation.STATUS)
        return self._semantic_status(self._application.status())

    @staticmethod
    def _semantic_status(status: dict[str, Any]) -> dict[str, Any]:
        """Project administrative status into compact agent-facing semantics.

        The underlying application status remains the operational read model for
        REST and Web Admin.  This projection deliberately retains only broad
        availability/state, never its diagnostic/provider implementation data.
        """
        robot = status.get("robot") if isinstance(status, dict) else {}
        environment = status.get("environment") if isinstance(status, dict) else {}
        motion = status.get("motion") if isinstance(status, dict) else {}
        sensors = status.get("sensors") if isinstance(status, dict) else {}
        air_quality = sensors.get("ens160") if isinstance(sensors, dict) else {}
        observed_expression = status.get("observed_expression") if isinstance(status, dict) else {}
        voice = status.get("voice") if isinstance(status, dict) else {}
        speech = status.get("speech") if isinstance(status, dict) else {}
        tts = speech.get("tts") if isinstance(speech, dict) else {}
        signals = status.get("semantic_led") if isinstance(status, dict) else {}

        def available(snapshot: object) -> bool:
            return bool(snapshot.get("available", False)) if isinstance(snapshot, dict) else False

        availability = {
            "physical_context": True,
            "environment": available(environment),
            "air_quality": available(air_quality),
            "motion": available(motion),
            "vision": available(observed_expression),
            # VoiceCaptureSession models capture interaction separately from
            # STT readiness and active listening. A configured, enabled session
            # with no capture-session error is ready to accept an interaction
            # while PHOS remains idle.
            "voice": bool(isinstance(voice, dict) and voice.get("enabled") and not voice.get("last_error")),
            "speech": available(tts),
            "signals": available(signals),
        }
        degraded_reasons = []
        if not bool(robot.get("running", False)):
            degraded_reasons.append("runtime_unavailable")
        for name, snapshot in (("environment", environment), ("air_quality", air_quality), ("motion", motion)):
            if not available(snapshot):
                state = snapshot.get("status") if isinstance(snapshot, dict) else None
                degraded_reasons.append(f"{name}_{state or 'unavailable'}")
        return {
            "running": bool(robot.get("running", False)),
            "state": robot.get("state", "idle"),
            "availability": availability,
            "degraded": bool(degraded_reasons),
            "degraded_reasons": degraded_reasons,
        }

    def get_physical_context(self) -> dict[str, Any]:
        from .request_timing import stage
        with stage("permission_check"):
            self._require(AgentOperation.GET_PHYSICAL_CONTEXT)
        with stage("application_service"):
            return self._application.get_physical_context()

    def get_physical_assessment(self) -> dict[str, Any]:
        self._require(AgentOperation.GET_PHYSICAL_ASSESSMENT)
        return self._application.get_physical_assessment()

    def query_measurements(self, metric: str, start: str | None = None, end: str | None = None, limit: int = 360) -> dict[str, Any]:
        self._require(AgentOperation.QUERY_PHYSICAL_HISTORY)
        return self._application.query_measurements(metric, start=start, end=end, limit=limit)

    def list_physical_transitions(self, event_type: str | None = None, limit: int = 100) -> dict[str, Any]:
        self._require(AgentOperation.QUERY_PHYSICAL_HISTORY)
        return self._application.list_physical_transitions(event_type=event_type, limit=limit)

    def presence(self) -> dict[str, Any]:
        from .request_timing import stage
        with stage("permission_check"):
            self._require(AgentOperation.PRESENCE)
        with stage("application_service"):
            value = self._application.presence()
        return {key: value.get(key) for key in ("state", "people_count", "confidence")}

    def attention(self) -> dict[str, Any]:
        self._require(AgentOperation.ATTENTION)
        value = self._application.attention()
        target = value.get("target") or {}
        return {"state": value.get("state", "idle"),
                "target": {key: target.get(key) for key in ("x", "y", "confidence")},
                "acquired_at": value.get("acquired_at"), "last_seen": value.get("last_seen")}

    def observed_expression(self) -> dict[str, Any]:
        self._require(AgentOperation.OBSERVED_EXPRESSION)
        value = self._application.observed_expression()
        return {key: value.get(key) for key in ("available", "label", "confidence", "observed_at", "unavailable_reason")}

    async def visible_objects(self) -> dict[str, Any]:
        self._require(AgentOperation.VISIBLE_OBJECTS)
        return await self._application.visible_objects()

    def camera_snapshot(self) -> bytes:
        self._require(AgentOperation.CAMERA_SNAPSHOT)
        return self._application.get_camera_snapshot()

    def camera_snapshot_with_metadata(self):
        self._require(AgentOperation.CAMERA_SNAPSHOT)
        return self._application.get_camera_snapshot_with_metadata()

    async def capture_camera_snapshot_with_metadata(self):
        self._require(AgentOperation.CAMERA_SNAPSHOT)
        return await self._application.capture_camera_snapshot_with_metadata()

    def _subscribe_semantic_events(self, listener, *, event_types=None):
        """Attach an adapter-owned observer to stable semantic transitions.

        The listener receives no direct client/session reference.  Transports
        map the transition to their own bounded change cues.
        """
        subscribe = getattr(self._application, "subscribe_semantic_events", None)
        if not callable(subscribe):
            return None
        return subscribe(listener, event_types=event_types)

    def set_expression(self, expression: str) -> dict[str, Any]:
        self._require(AgentOperation.SET_EXPRESSION)
        value = self._application.set_expression(expression)
        return {"expression": value.get("expression", expression), "applied": True}

    async def request_eye_intent(self, kind: str, values: dict) -> dict[str, Any]:
        operation = {"gaze": AgentOperation.SET_EYE_GAZE,
                     "pupil": AgentOperation.SET_PUPIL_SIZE, "blink": AgentOperation.BLINK}[kind]
        self._require(operation)
        if self._identity is None or self._identity.id == "anonymous-mcp":
            from .application import ApplicationError
            raise ApplicationError("authentication_required", "Eye intents require an authenticated agent.", status=403)
        return await self._application.request_agent_eye_intent(self._identity.id, kind, values)

    def request_visual_state(self, state: str, duration_ms: int | None = None) -> dict[str, Any]:
        """Request only this authenticated identity's temporary visual lease."""
        self._require(AgentOperation.SET_VISUAL_STATE)
        if self._identity is None:
            raise RuntimeError("Visual-state requests require an authenticated agent identity.")
        return self._application.request_agent_visual_state(self._identity.id, state, duration_ms)

    async def _wait_for_visual_appearance(self) -> None:
        self._require(AgentOperation.SET_VISUAL_STATE)
        if self._identity is None:
            raise RuntimeError("Visual-state requests require an authenticated agent identity.")
        await self._application.wait_for_agent_visual_appearance()

    def speak(self, text: str) -> dict[str, Any]:
        self._require(AgentOperation.SPEAK)
        self._application.speak(text)
        return {"accepted": True}

    def sleep(self) -> dict[str, Any]:
        self._require(AgentOperation.SLEEP)
        value = self._application.set_state("sleeping")
        return {"state": value.get("state", "sleeping"), "applied": True}

    def wake(self) -> dict[str, Any]:
        self._require(AgentOperation.WAKE)
        value = self._application.set_state("idle")
        return {"state": value.get("state", "idle"), "applied": True}

    def signal_user(self, signal: str) -> dict[str, Any]:
        self._require(AgentOperation.SIGNAL_USER)
        self._application.signal_user(signal)
        return {"intent": signal, "applied": True}

    async def speak_async(self, text: str) -> dict[str, Any]:
        self._require(AgentOperation.SPEAK)
        await self._application.speak_async(text)
        return {"accepted": True}

    async def sleep_async(self) -> dict[str, Any]:
        self._require(AgentOperation.SLEEP)
        value = await self._application.set_state_async("sleeping")
        return {"state": value.get("state", "sleeping"), "applied": True}

    async def wake_async(self) -> dict[str, Any]:
        self._require(AgentOperation.WAKE)
        value = await self._application.set_state_async("idle")
        return {"state": value.get("state", "idle"), "applied": True}

    async def signal_user_async(self, signal: str) -> dict[str, Any]:
        self._require(AgentOperation.SIGNAL_USER)
        await self._application.signal_user_async(signal)
        return {"intent": signal, "applied": True}
