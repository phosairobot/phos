import asyncio
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from robot.core import RobotCore
from robot.physical import (PHYSICAL_OBSERVATION, PHYSICAL_OBSERVATION_CONFLICT,
                            ClockTrustPolicy, ObservationKind, ObservationStatus, PhysicalObservation, PhysicalProviderBehavior,
                            validate_semantic_value)


class Provider:
    provider_id = "test"


def test_delivery_identity_order_and_conflict_boundaries():
    async def run():
        core = RobotCore()
        behavior = PhysicalProviderBehavior(core, Provider(), clock_policy=ClockTrustPolicy(("device-clock", "other", "sensor", "clock"), 100000000), utc_now=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
        behavior._active = True
        accepted, conflicts = [], []
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: accepted.append(event.data["observation"]))
        core.events.subscribe(PHYSICAL_OBSERVATION_CONFLICT, lambda event: conflicts.append(event.data))
        base = PhysicalObservation("test", "source", 1, ObservationKind.MEASUREMENT,
                                   {"quantity": "temperature_c", "value": 20, "unit": "c"}, status=ObservationStatus.AVAILABLE,
                                   upstream_id="one", observed_at="2026-01-01T00:00:10+00:00",
                                   clock_domain="device-clock", source_time_reliable=True)
        await behavior._deliver(base)
        await behavior._deliver(replace(base, observation_id="duplicate"))
        await behavior._deliver(replace(base, values={"quantity": "temperature_c", "value": 21, "unit": "c"}))
        await behavior._deliver(replace(base, upstream_id="older", observed_at="2026-01-01T00:00:09Z"))
        await behavior._deliver(replace(base, upstream_id="same-time", values={"quantity": "temperature_c", "value": 22, "unit": "c"}))
        await behavior._deliver(replace(base, upstream_id="clock", clock_domain="other"))
        await behavior._deliver(replace(base, upstream_id="missing", observed_at=None, clock_domain=None, source_time_reliable=False))
        await behavior._deliver(replace(base, upstream_id="new", observed_at="2026-01-01T01:00:11+01:00"))
        await behavior._deliver(replace(base, source_id="other"))
        await behavior._deliver(replace(base, zone="other"))
        await behavior._deliver(replace(base, generation=2))
        assert len(accepted) == 5
        assert [item["reason"] for item in conflicts] == ["upstream_id_reused", "equal_time_conflict", "incomparable_clocks", "untrusted_source_time"]
    asyncio.run(run())


def test_receipt_order_does_not_deduplicate_identical_values():
    async def run():
        core = RobotCore()
        behavior = PhysicalProviderBehavior(core, Provider(), clock_policy=ClockTrustPolicy(("device-clock", "other", "sensor", "clock"), 100000000), utc_now=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
        behavior._active = True
        received = []
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event.data["observation"]))
        item = PhysicalObservation("test", "sensor", 1, ObservationKind.MEASUREMENT, {"quantity": "temperature_c", "value": 20, "unit": "c"}, status=ObservationStatus.AVAILABLE)
        await behavior._deliver(item)
        await behavior._deliver(replace(item, observation_id="second"))
        assert len(received) == 2
    asyncio.run(run())


def test_equal_source_timestamps_do_not_prove_duplicate_delivery():
    async def run():
        core = RobotCore()
        behavior = PhysicalProviderBehavior(core, Provider(), clock_policy=ClockTrustPolicy(("device-clock", "other", "sensor", "clock"), 100000000), utc_now=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
        behavior._active = True
        received = []
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event.data["observation"]))
        item = PhysicalObservation("test", "sensor", 1, ObservationKind.MEASUREMENT, {"quantity": "temperature_c", "value": 20, "unit": "c"}, status=ObservationStatus.AVAILABLE,
                                   observed_at="2026-01-01T00:00:00Z", clock_domain="sensor",
                                   source_time_reliable=True)
        await behavior._deliver(item)
        await behavior._deliver(replace(item, observation_id="another"))
        assert len(received) == 2
    asyncio.run(run())


def test_duplicate_tracking_is_bounded_and_reuse_after_eviction_is_unknown(monkeypatch):
    monkeypatch.setattr("robot.physical._MAX_TRACKED_OBSERVATIONS", 2)
    async def run():
        core = RobotCore()
        behavior = PhysicalProviderBehavior(core, Provider(), clock_policy=ClockTrustPolicy(("device-clock", "other", "sensor", "clock"), 100000000), utc_now=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
        behavior._active = True
        received = []
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event.data["observation"]))
        item = PhysicalObservation("test", "sensor", 1, ObservationKind.MEASUREMENT, {"quantity": "temperature_c", "value": 20, "unit": "c"}, status=ObservationStatus.AVAILABLE)
        for message in ("one", "two", "three", "one"):
            await behavior._deliver(replace(item, upstream_id=message))
        assert len(behavior._seen) == 2
        assert len(received) == 4
    asyncio.run(run())


def test_ordering_capacity_fails_closed_without_forgetting_prior_time(monkeypatch):
    monkeypatch.setattr("robot.physical._MAX_TRACKED_OBSERVATIONS", 1)
    async def run():
        core = RobotCore()
        behavior = PhysicalProviderBehavior(core, Provider(), clock_policy=ClockTrustPolicy(("device-clock", "other", "sensor", "clock"), 100000000), utc_now=lambda: datetime(2026, 1, 1, tzinfo=timezone.utc))
        behavior._active = True
        received, conflicts = [], []
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event.data))
        core.events.subscribe(PHYSICAL_OBSERVATION_CONFLICT, lambda event: conflicts.append(event.data))
        item = PhysicalObservation("test", "sensor", 1, ObservationKind.MEASUREMENT, {"quantity": "temperature_c", "value": 20, "unit": "c"}, status=ObservationStatus.AVAILABLE,
                                   observed_at="2026-01-01T00:00:02Z", clock_domain="clock",
                                   source_time_reliable=True)
        await behavior._deliver(item)
        await behavior._deliver(replace(item, source_id="another"))
        await behavior._deliver(replace(item, observed_at="2026-01-01T00:00:01Z"))
        assert len(received) == 1
        assert [value["reason"] for value in conflicts] == ["ordering_capacity"]
        assert len(behavior._ordering) == 1
    asyncio.run(run())


def test_timestamp_validation_never_synthesizes_capture_time():
    item = PhysicalObservation("test", "sensor", 1, ObservationKind.MEASUREMENT, {"quantity": "temperature_c", "value": 20, "unit": "c"}, status=ObservationStatus.AVAILABLE)
    assert item.observed_at is None and not item.source_time_reliable
    with pytest.raises(ValueError):
        replace(item, observed_at="2026-01-01T10:00:00", clock_domain="device", source_time_reliable=True)
    with pytest.raises(ValueError):
        replace(item, source_time_reliable=True)


@pytest.mark.parametrize("quantity,value,unit", [
    ("co2_ppm", 400, "ppm"), ("eco2_ppm", 400, "ppm"),
    ("pm1_ug_m3", 3, "ug/m3"), ("pm2_5_ug_m3", 3, "ug/m3"),
    ("pm10_ug_m3", 3, "ug/m3"), ("presence", "present", None),
    ("occupancy", "occupied", None), ("motion", "moving", None),
    ("orientation", (1, 2, 3), "deg"),
])
def test_semantic_vocabulary(quantity, value, unit):
    assert validate_semantic_value(quantity, value, unit) is not None


def test_semantics_do_not_conflate_motion_presence_or_units():
    for quantity, value, unit in [("presence", "moving", None), ("occupancy", "present", None),
                                   ("co2_ppm", 100, "ppb"), ("pm10_ug_m3", -1, "ug/m3")]:
        with pytest.raises(ValueError):
            validate_semantic_value(quantity, value, unit)
