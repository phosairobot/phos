# SPDX-License-Identifier: Apache-2.0
"""Bounded latest-value view of accepted physical observations."""
from __future__ import annotations

from collections import OrderedDict
import logging
from threading import RLock
from typing import Callable

from robot.physical import ClockTrust, ObservationKind, ObservationStatus, PhysicalObservation

_MAX_SOURCES = 128
logger = logging.getLogger(__name__)


class ExternalPhysicalObservationService:
    """Protocol-neutral, RAM-only current observations; ingress remains canonical."""

    def __init__(self, *, clock) -> None:
        self._clock = clock
        self._items: OrderedDict[tuple[str, str], PhysicalObservation] = OrderedDict()
        self._clock_trust: dict[tuple[str, str], str] = {}
        self._lock = RLock()

    def accept(self, observation: PhysicalObservation, *, clock_trust: ClockTrust = ClockTrust.UNKNOWN) -> None:
        """Called only for observations accepted by canonical ingress."""
        # Keep the latest explicit measurement status. Null-valued unavailable
        # and unknown samples replace older values; document() suppresses them.
        if (observation.kind is not ObservationKind.MEASUREMENT
                or observation.status not in {ObservationStatus.AVAILABLE, ObservationStatus.UNAVAILABLE, ObservationStatus.UNKNOWN}):
            return
        key = (observation.provider_id, observation.source_id)
        with self._lock:
            self._items[key] = observation
            self._clock_trust[key] = clock_trust.value if isinstance(clock_trust, ClockTrust) else "unknown"
            self._items.move_to_end(key)
            while len(self._items) > _MAX_SOURCES:
                removed, _ = self._items.popitem(last=False)
                self._clock_trust.pop(removed, None)
            logger.debug("PHOS external observation stored provider=%s source=%s entries=%d",
                         observation.provider_id, observation.source_id, len(self._items))

    def revoke(self, provider_id: str, source_id: str) -> None:
        """Fence a revoked source so a later reapproval cannot reveal old data."""
        with self._lock:
            self._items.pop((provider_id, source_id), None)
            self._clock_trust.pop((provider_id, source_id), None)

    def revoke_mapping(self, provider_id: str, mapping_id: str) -> None:
        """Fence every authorization generation for one ESPHome mapping."""
        prefix = f"{provider_id}/{mapping_id}/"
        with self._lock:
            for key, observation in tuple(self._items.items()):
                if key[0] == provider_id and observation.source_id.startswith(prefix):
                    self._items.pop(key, None)
                    self._clock_trust.pop(key, None)

    def document(self, active_source: Callable[[PhysicalObservation], dict | None], *, include_identity: bool = False) -> list[dict]:
        """Return only currently authorized sources; stale state is query-time."""
        now = self._clock()
        with self._lock:
            items = tuple(self._items.values())
            clock_trust = dict(self._clock_trust)
        result = []
        for observation in items:
            state = active_source(observation)
            if not state or not state.get("authorized", False):
                logger.debug("PHOS external observation excluded provider=%s source=%s reason=unauthorized_or_retired",
                             observation.provider_id, observation.source_id)
                continue
            values = observation.values
            age = max(0.0, now - observation.received_at)
            available = observation.status is ObservationStatus.AVAILABLE and state.get("availability") != "offline"
            stale_after = state.get("stale_after_seconds")
            stale = bool(available and isinstance(stale_after, (int, float)) and age >= stale_after)
            status = "stale" if stale else ("available" if available else "unavailable" if observation.status is ObservationStatus.UNAVAILABLE or state.get("availability") == "offline" else "unknown")
            item = {
                "source_id": observation.source_id, "provider": {"id": observation.provider_id, "type": state.get("provider_type", "external")},
                "device_id": observation.device_id, "entity_id": observation.entity_id,
                "display_name": state.get("display_name"), "zone": state.get("zone", observation.zone),
                "quantity": values.get("quantity"), "value": values.get("value") if status == "available" else None,
                "unit": values.get("unit"), "status": status, "available": status == "available",
                "fresh": status == "available", "age_seconds": age, "received_at": observation.timestamp,
                "observed_at": observation.observed_at, "source_time_reliable": observation.source_time_reliable,
                "clock_trust": clock_trust.get((observation.provider_id, observation.source_id), "unknown"),
                "provenance": list(observation.provenance), "authorization": "authorized",
            }
            if state.get("device_name") is not None:
                item["device_name"] = state["device_name"]
            if include_identity:
                item["_observation_id"] = observation.observation_id
            result.append(item)
        logger.debug("PHOS external observation context stored=%d exposed=%d", len(items), len(result))
        return result
