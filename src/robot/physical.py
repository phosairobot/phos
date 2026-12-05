# SPDX-License-Identifier: Apache-2.0
"""Internal physical-provider contracts, using the existing Core lifecycle and bus."""
from __future__ import annotations

import asyncio
import math
import re
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from types import MappingProxyType
from typing import Any, Callable, Protocol, Union
from uuid import uuid4

from robot.core.behaviors import Behavior
from robot.core.events import Event
from robot.core.runtime import RobotCore

PHYSICAL_OBSERVATION = "physical.observation"
PHYSICAL_OBSERVATION_CONFLICT = "physical.observation_conflict"
_MAX_TRACKED_OBSERVATIONS = 512
# Internal lifecycle guard, not an independently configurable runtime setting.
_LIFECYCLE_TIMEOUT_SECONDS = 5.0


class PhysicalConnection(str, Enum):
    DISABLED = "disabled"
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    UNAVAILABLE = "unavailable"


class ObservationKind(str, Enum):
    MEASUREMENT = "measurement"
    MOTION = "motion"
    ORIENTATION = "orientation"
    AVAILABILITY = "availability"


class ObservationStatus(str, Enum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"
    STALE = "stale"
    INVALID = "invalid"


class ClockTrust(str, Enum):
    UNKNOWN = "unknown"
    UNTRUSTED = "untrusted"
    CONDITIONAL = "conditional"
    TRUSTED = "trusted"


@dataclass(frozen=True)
class ClockTrustPolicy:
    """Runtime-owned allowlist; provider metadata alone cannot grant trust."""
    trusted_domains: tuple[str, ...] = ()
    max_skew_seconds: float = 300.0

    def __post_init__(self) -> None:
        if (not isinstance(self.trusted_domains, tuple) or len(self.trusted_domains) > 32
                or any(not isinstance(value, str) or not value or len(value) > 128 for value in self.trusted_domains)
                or isinstance(self.max_skew_seconds, bool) or not isinstance(self.max_skew_seconds, (int, float))
                or not math.isfinite(self.max_skew_seconds) or self.max_skew_seconds < 0):
            raise ValueError("Invalid clock trust policy")

    def assess(self, observation: PhysicalObservation, receipt_utc: datetime) -> ClockTrust:
        if observation.observed_at is None:
            return ClockTrust.UNKNOWN
        if not observation.source_time_reliable or observation.clock_domain not in self.trusted_domains:
            return ClockTrust.UNTRUSTED
        source_time = datetime.fromisoformat(observation.observed_at.replace("Z", "+00:00"))
        if abs((source_time - receipt_utc).total_seconds()) > self.max_skew_seconds:
            return ClockTrust.UNTRUSTED
        # A locally configured domain and skew check qualify ordering, but do
        # not prove synchronization or absolute capture-time accuracy.
        return ClockTrust.CONDITIONAL


# Canonical quantities and units; extension requires an explicit validation rule.
MEASUREMENT_UNITS = {
    "temperature_c": "c", "humidity_percent": "%rh", "pressure_hpa": "hpa",
    "eco2_ppm": "ppm", "co2_ppm": "ppm", "tvoc_ppb": "ppb", "aqi_uba": "index",
    "aht21_temperature_c": "c", "illuminance_lux": "lx", "distance_m": "m",
    "particulate_ug_m3": "ug/m3",
    "voc_ppb": "ppb", "pm1_ug_m3": "ug/m3", "pm2_5_ug_m3": "ug/m3",
    "pm10_ug_m3": "ug/m3", "acceleration_m_s2": "m/s2",
    "angular_velocity_dps": "deg/s", "vibration_m_s2": "m/s2",
}


def normalize_measurement(quantity: str, value: object, unit: str) -> tuple[float, str]:
    """Validate and convert explicitly supported units without guessing semantics."""
    if quantity not in MEASUREMENT_UNITS or isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value):
        raise ValueError("Unsupported or invalid physical measurement")
    target = MEASUREMENT_UNITS[quantity]
    converted = float(value)
    if unit != target:
        if target == "c" and unit == "f":
            converted = (converted - 32) * 5 / 9
        elif target == "hpa" and unit == "pa":
            converted /= 100
        elif target == "m" and unit == "cm":
            converted /= 100
        else:
            raise ValueError("Unsupported measurement unit")
    if not math.isfinite(converted) or (quantity == "humidity_percent" and not 0 <= converted <= 100):
        raise ValueError("Measurement out of range")
    if quantity in {"co2_ppm", "eco2_ppm", "voc_ppb", "tvoc_ppb", "pm1_ug_m3", "pm2_5_ug_m3", "pm10_ug_m3", "particulate_ug_m3", "distance_m", "illuminance_lux", "vibration_m_s2"} and converted < 0:
        raise ValueError("Measurement out of range")
    if quantity == "aqi_uba" and (not converted.is_integer() or not 1 <= converted <= 5):
        raise ValueError("Measurement out of range")
    return converted, target


def validate_semantic_value(quantity: str, value: object, unit: str | None = None) -> object:
    """Validate defined non-numeric semantics without inferring one from another."""
    if quantity in MEASUREMENT_UNITS:
        if unit is None:
            raise ValueError("Measurement unit is required")
        return normalize_measurement(quantity, value, unit)
    vocabularies = {
        "presence": {"present", "absent", "unknown"},
        "occupancy": {"occupied", "unoccupied", "unknown"},
        "motion": {"moving", "stationary", "unknown"},
        "contact": {"open", "closed", "unknown"},
        "proximity": {"near", "far", "unknown"},
    }
    if quantity in vocabularies and unit is None and isinstance(value, str) and value in vocabularies[quantity]:
        return value
    if quantity in {"acceleration_vector_m_s2", "angular_velocity_vector_dps", "orientation"}:
        expected = {"acceleration_vector_m_s2": "m/s2", "angular_velocity_vector_dps": "deg/s", "orientation": "deg"}[quantity]
        if unit == expected and isinstance(value, tuple) and len(value) == 3 and all(type(v) in (int, float) and math.isfinite(v) for v in value):
            return value
    raise ValueError("Unsupported or invalid semantic observation")


ObservationValue = Union[str, int, float, bool, None, tuple[float, float, float]]


@dataclass(frozen=True)
class PhysicalObservation:
    """Bounded detached data; receipt time is not device capture time.

    Sources identify logical acquisition channels, not verified physical devices.
    Availability observations carry explicit status metadata, never invented values.
    """
    provider_id: str
    source_id: str
    generation: int
    kind: ObservationKind
    values: Mapping[str, ObservationValue]
    received_at: float = field(default_factory=time.monotonic)
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    observation_id: str = field(default_factory=lambda: uuid4().hex)
    schema_version: int = 1
    device_id: str | None = None
    entity_id: str | None = None
    observed_at: str | None = None
    zone: str | None = None
    status: ObservationStatus = ObservationStatus.UNKNOWN
    limitations: tuple[str, ...] = ()
    provenance: tuple[str, ...] = ()
    quality: tuple[str, ...] = ()
    original_value: ObservationValue = None
    original_unit: str | None = None
    upstream_id: str | None = None
    clock_domain: str | None = None
    source_time_reliable: bool = False

    def __post_init__(self) -> None:
        _identity(self.provider_id)
        if (not isinstance(self.source_id, str) or not self.source_id.strip() or len(self.source_id) > 128
                or any(ord(char) < 32 for char in self.source_id)):
            raise ValueError("Invalid physical source identity")
        if type(self.generation) is not int or self.generation < 0:
            raise ValueError("Invalid provider generation")
        if not isinstance(self.kind, ObservationKind):
            raise ValueError("Invalid physical observation kind")
        if not isinstance(self.status, ObservationStatus) or type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Invalid observation status or schema version")
        if not isinstance(self.observation_id, str) or not self.observation_id:
            raise ValueError("Invalid observation identity")
        for value in (self.observation_id, self.device_id, self.entity_id, self.zone, self.original_unit, self.upstream_id, self.clock_domain):
            if value is not None and (not isinstance(value, str) or not value.strip() or len(value) > 128
                                      or any(ord(char) < 32 for char in value)):
                raise ValueError("Invalid observation metadata")
        if type(self.source_time_reliable) is not bool or (self.source_time_reliable and (self.observed_at is None or self.clock_domain is None)):
            raise ValueError("Reliable source time requires timestamp and clock domain")
        original = self.original_value
        if original is not None and type(original) not in (bool, int, float, str, tuple):
            raise ValueError("Invalid original observation value")
        if isinstance(original, str) and len(original) > 120:
            raise ValueError("Invalid original observation value")
        if isinstance(original, (int, float)) and not math.isfinite(original):
            raise ValueError("Invalid original observation value")
        if isinstance(original, tuple) and (len(original) != 3 or any(type(axis) not in (int, float) or not math.isfinite(axis) for axis in original)):
            raise ValueError("Invalid original observation value")
        for items in (self.limitations, self.provenance, self.quality):
            if not isinstance(items, tuple) or len(items) > 16 or any(not isinstance(item, str) or not item or len(item) > 128 for item in items):
                raise ValueError("Invalid observation metadata")
        if not isinstance(self.timestamp, str):
            raise ValueError("Receipt timestamp is required")
        for stamp in (self.timestamp, self.observed_at):
            if stamp is not None:
                try:
                    parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                    if parsed.utcoffset() is None:
                        raise ValueError
                except (ValueError, TypeError, AttributeError):
                    raise ValueError("Timestamp must include a timezone") from None
        if (type(self.received_at) not in (int, float) or not math.isfinite(self.received_at)
                or not isinstance(self.values, Mapping) or not 1 <= len(self.values) <= 16):
            raise ValueError("Invalid physical observation bounds")
        for key, field_value in self.values.items():
            if not isinstance(key, str) or not key or len(key) > 64:
                raise ValueError("Invalid physical observation key")
            if isinstance(field_value, tuple):
                valid = len(field_value) == 3 and all(type(axis) in (int, float) and math.isfinite(axis) for axis in field_value)
            elif isinstance(field_value, (int, float)):
                valid = math.isfinite(field_value)
            else:
                valid = field_value is None or type(field_value) is bool or (isinstance(field_value, str) and len(field_value) <= 120)
            if not valid:
                raise ValueError("Invalid physical observation value")
        object.__setattr__(self, "values", MappingProxyType(dict(self.values)))


def validate_observation(observation: PhysicalObservation) -> PhysicalObservation:
    """Canonical ingress validator; returns normalized, detached data."""
    if not isinstance(observation, PhysicalObservation):
        raise ValueError("invalid_envelope")
    values = dict(observation.values)
    status, kind = observation.status, observation.kind
    if status is ObservationStatus.INVALID:
        raise ValueError("invalid_status")
    if kind is ObservationKind.MEASUREMENT:
        if set(values) != {"quantity", "value", "unit"}:
            raise ValueError("invalid_measurement_shape")
        quantity, value, unit = values["quantity"], values["value"], values["unit"]
        if not isinstance(quantity, str):
            raise ValueError("invalid_quantity")
        known = set(MEASUREMENT_UNITS) | {"presence", "occupancy", "motion", "contact", "proximity",
                                          "acceleration_vector_m_s2", "angular_velocity_vector_dps", "orientation"}
        if quantity not in known:
            raise ValueError("unsupported_quantity")
        if status in {ObservationStatus.UNAVAILABLE, ObservationStatus.UNKNOWN} and value is None:
            valid_units = {MEASUREMENT_UNITS.get(quantity), None}
            if unit not in valid_units:
                raise ValueError("invalid_unit")
            return observation
        if status in {ObservationStatus.UNAVAILABLE, ObservationStatus.UNKNOWN}:
            raise ValueError("unavailable_value")
        if value is None:
            raise ValueError("missing_value")
        if unit is not None and not isinstance(unit, str):
            raise ValueError("invalid_unit")
        if quantity in MEASUREMENT_UNITS:
            if unit is None:
                raise ValueError("invalid_unit")
            value_normalized, canonical_unit = normalize_measurement(quantity, value, unit)
            values.update(value=value_normalized, unit=canonical_unit)
            return replace(observation, values=values,
                           original_value=observation.original_value if observation.original_value is not None else (value if unit != canonical_unit else None),
                           original_unit=observation.original_unit or (unit if unit != canonical_unit else None))
        validate_semantic_value(quantity, value, unit)
        return observation
    if kind is ObservationKind.MOTION:
        states = {"stationary", "moving", "tilt_left", "tilt_right", "tilt_forward", "tilt_backward", "shake", "impact"}
        if set(values) != {"state", "intensity"} or values["state"] not in states or values["intensity"] not in {"low", "medium", "high"}:
            raise ValueError("invalid_motion")
    elif kind is ObservationKind.ORIENTATION:
        if set(values) != {"acceleration_m_s2", "angular_velocity_dps"}:
            raise ValueError("invalid_orientation")
        validate_semantic_value("acceleration_vector_m_s2", values["acceleration_m_s2"], "m/s2")
        validate_semantic_value("angular_velocity_vector_dps", values["angular_velocity_dps"], "deg/s")
    elif kind is ObservationKind.AVAILABILITY:
        if (set(values) != {"validity", "compensation_active"} or type(values["validity"]) is not int
                or values["validity"] not in {0, 1, 2, 3} or values["compensation_active"] not in (True, False, None)
                or type(values["compensation_active"]) not in (bool, type(None))):
            raise ValueError("invalid_availability")
    else:
        raise ValueError("unsupported_kind")
    return observation


@dataclass(frozen=True)
class PhysicalSource:
    source_id: str
    quantities: tuple[str, ...]
    # None means source availability is owned by a domain service, not the link.
    available: bool | None = None


@dataclass(frozen=True)
class PhysicalProviderError:
    """Safe code only: never include SDK exceptions, credentials or packets."""
    code: str
    retryable: bool = False


@dataclass(frozen=True)
class PhysicalProviderStatus:
    provider_id: str
    connection: PhysicalConnection
    available: bool
    generation: int = 0
    capabilities: tuple[str, ...] = ()
    sources: tuple[PhysicalSource, ...] = ()
    error: PhysicalProviderError | None = None


@dataclass(frozen=True)
class IngressResult:
    accepted: bool
    code: str
    clock_trust: ClockTrust = ClockTrust.UNKNOWN


ObservationSink = Callable[[PhysicalObservation], Awaitable[IngressResult]]


class PhysicalProvider(Protocol):
    """Non-blocking lifecycle; implementations own and drain their tasks/I/O.

    start installs the awaited sink and returns without waiting for a peer.
    Connection attempts/retries belong to the provider, not the consumer.
    stop must also be safe after partial startup. Background errors must be
    reflected in snapshot and cannot escape into other providers.
    """
    @property
    def provider_id(self) -> str: ...
    async def start(self, sink: ObservationSink) -> None: ...
    async def stop(self) -> None: ...
    def snapshot(self) -> PhysicalProviderStatus: ...


def _identity(value: str) -> None:
    if not isinstance(value, str) or re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", value) is None:
        raise ValueError("Invalid physical provider identity")


class PhysicalProviderBehavior(Behavior):
    """One provider's lifecycle isolation, not a sensor registry or state store.

    Awaited delivery permits one observation in flight per producer; no queue,
    sample-dropping policy, third event bus, or per-packet task is introduced.
    Providers must await delivery serially and move blocking I/O off the loop.
    """
    def __init__(self, core: RobotCore, provider: PhysicalProvider, *,
                 clock_policy: ClockTrustPolicy | None = None,
                 utc_now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> None:
        _identity(provider.provider_id)
        self.provider = provider
        self._provider_id = provider.provider_id
        self.name = f"physical-provider:{self._provider_id}"
        self._events = core.events
        self._active = False
        self._error: PhysicalProviderError | None = None
        # Bounded delivery evidence, never a source of physical state/history.
        self._seen: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
        self._ordering: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
        self._delivery_lock = asyncio.Lock()
        self._clock_policy = clock_policy or ClockTrustPolicy()
        self._utc_now = utc_now
        self._diagnostics: deque[dict[str, object]] = deque(maxlen=128)

    def diagnostics(self) -> tuple[dict[str, object], ...]:
        """Bounded process-local ingress evidence, detached from internal storage."""
        return tuple(dict(entry) for entry in self._diagnostics)

    def _record(self, observation: PhysicalObservation, reason: str, category: str,
                previous: object = None) -> None:
        self._diagnostics.append({"category": category, "reason": reason,
                                  "provider_id": self._provider_id, "source_id": observation.source_id,
                                  "device_id": observation.device_id, "entity_id": observation.entity_id,
                                  "zone": observation.zone, "kind": observation.kind.value,
                                  "observation_id": observation.observation_id,
                                  "upstream_id": observation.upstream_id,
                                  "generation": observation.generation,
                                  "observed_at": observation.observed_at,
                                  "values": tuple(sorted(observation.values.items())) if category == "conflict" else None,
                                  "previous": previous,
                                  "recorded_at": self._utc_now().isoformat()})

    async def _conflict(self, observation: PhysicalObservation, reason: str, previous: object = None) -> None:
        self._record(observation, reason, "conflict", previous)
        await self._events.publish(Event(PHYSICAL_OBSERVATION_CONFLICT, {"observation": observation, "reason": reason}))

    def snapshot(self) -> PhysicalProviderStatus:
        status = self.provider.snapshot()
        if self._error is not None:
            return replace(status, connection=PhysicalConnection.UNAVAILABLE,
                           available=False, error=self._error)
        return status

    async def _deliver(self, observation: PhysicalObservation) -> IngressResult:
        if not self._active:
            return IngressResult(False, "inactive")
        if not isinstance(observation, PhysicalObservation):
            return IngressResult(False, "invalid_envelope")
        if observation.provider_id != self._provider_id:
            self._record(observation, "provider_identity_mismatch", "rejected")
            return IngressResult(False, "provider_identity_mismatch")
        async with self._delivery_lock:
            # A callback may have queued behind another delivery before its
            # provider was retired. Recheck at the actual acceptance boundary.
            if not self._active:
                return IngressResult(False, "inactive")
            try:
                observation = validate_observation(observation)
            except (ValueError, TypeError, OverflowError):
                self._record(observation, "invalid_observation", "rejected")
                return IngressResult(False, "invalid_observation")
            trust = self._clock_policy.assess(observation, self._utc_now())
            scope = (observation.source_id, observation.device_id, observation.entity_id, observation.zone, observation.generation)
            time_key = (*scope, observation.kind, observation.values.get("quantity"))
            fingerprint = (observation.kind, tuple(sorted(observation.values.items())), observation.status,
                           observation.observed_at, observation.clock_domain, observation.source_time_reliable)
            if observation.upstream_id is not None:
                key = (*scope, observation.upstream_id)
                previous = self._seen.get(key)
                if previous is not None:
                    previous_fingerprint, _previous_id = previous
                    if previous_fingerprint != fingerprint:
                        await self._conflict(observation, "upstream_id_reused", previous)
                        return IngressResult(False, "upstream_id_reused", trust)
                    return IngressResult(False, "duplicate", trust)
                self._seen[key] = (fingerprint, observation.observation_id)
                if len(self._seen) > _MAX_TRACKED_OBSERVATIONS:
                    self._seen.popitem(last=False)
            if trust in {ClockTrust.CONDITIONAL, ClockTrust.TRUSTED}:
                assert observation.observed_at is not None
                current = datetime.fromisoformat(observation.observed_at.replace("Z", "+00:00"))
                prior = self._ordering.get(time_key)
                if prior is None and len(self._ordering) >= _MAX_TRACKED_OBSERVATIONS:
                    await self._conflict(observation, "ordering_capacity")
                    return IngressResult(False, "ordering_capacity", trust)
                if prior is not None:
                    old_time, old_domain, old_fingerprint, old_id = prior
                    if old_domain != observation.clock_domain:
                        await self._conflict(observation, "incomparable_clocks", (old_id, old_fingerprint))
                        return IngressResult(False, "incomparable_clocks", trust)
                    if current < old_time:
                        return IngressResult(False, "late", trust)
                    if current == old_time:
                        if fingerprint != old_fingerprint:
                            await self._conflict(observation, "equal_time_conflict", (old_id, old_fingerprint))
                            return IngressResult(False, "equal_time_conflict", trust)
                self._ordering[time_key] = (current, observation.clock_domain, fingerprint, observation.observation_id)
                self._ordering.move_to_end(time_key)
            elif time_key in self._ordering:
                await self._conflict(observation, "untrusted_source_time")
                return IngressResult(False, "untrusted_source_time", trust)
            await self._events.publish(Event(PHYSICAL_OBSERVATION, {"observation": observation, "clock_trust": trust}))
            return IngressResult(True, "accepted", trust)

    async def start(self) -> None:
        if self._active:
            return
        self._active, self._error = True, None
        try:
            await asyncio.wait_for(self.provider.start(self._deliver), _LIFECYCLE_TIMEOUT_SECONDS)
        except asyncio.CancelledError:
            await self.stop()
            raise
        except Exception:
            await self.stop()
            self._error = PhysicalProviderError("provider_start_failed")

    async def stop(self) -> None:
        self._active = False
        try:
            async def close_and_drain():
                await self.provider.stop()
                async with self._delivery_lock:
                    pass
            await asyncio.wait_for(close_and_drain(), _LIFECYCLE_TIMEOUT_SECONDS)
            self._error = None
        except asyncio.CancelledError:
            raise
        except Exception:
            self._error = PhysicalProviderError("provider_stop_failed")


def register_physical_provider(core: RobotCore, provider: PhysicalProvider, *,
                               clock_policy: ClockTrustPolicy | None = None) -> PhysicalProviderBehavior:
    """Register through Core; duplicate IDs and registration after start fail there."""
    behavior = PhysicalProviderBehavior(core, provider, clock_policy=clock_policy)
    core.add_behavior(behavior)
    return behavior
