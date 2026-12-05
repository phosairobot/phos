import asyncio
from dataclasses import replace
from datetime import datetime, timezone

import pytest

from robot.core import RobotCore
from robot.physical import (
    PHYSICAL_OBSERVATION, ClockTrust, ClockTrustPolicy, ObservationKind,
    ObservationStatus, PhysicalObservation, PhysicalProviderBehavior,
)


class Provider:
    provider_id = "test"


NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def sample(**changes):
    item = PhysicalObservation("test", "source", 1, ObservationKind.MEASUREMENT,
                               {"quantity": "temperature_c", "value": 68, "unit": "f"},
                               status=ObservationStatus.AVAILABLE)
    return replace(item, **changes)


def harness(policy=None):
    core, delivered = RobotCore(), []
    behavior = PhysicalProviderBehavior(core, Provider(), clock_policy=policy, utc_now=lambda: NOW)
    behavior._active = True
    core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: delivered.append(event.data["observation"]))
    return behavior, delivered


def test_normalization_once_and_original_provenance():
    async def run():
        behavior, delivered = harness()
        await behavior._deliver(sample(provenance=("sensor",), limitations=("uncalibrated",)))
        assert len(delivered) == 1
        normalized = delivered[0]
        assert normalized.values == {"quantity": "temperature_c", "value": 20.0, "unit": "c"}
        assert (normalized.original_value, normalized.original_unit) == (68, "f")
        assert normalized.provenance == ("sensor",) and normalized.limitations == ("uncalibrated",)
        await behavior._deliver(normalized)
        assert delivered[-1].values["value"] == 20.0
        assert delivered[-1].original_value == 68
    asyncio.run(run())


@pytest.mark.parametrize("values", [
    {"quantity": "bogus", "value": 1, "unit": "c"},
    {"quantity": "temperature_c", "value": True, "unit": "c"},
    {"quantity": "temperature_c", "value": 4, "unit": "ppm"},
    {"quantity": "presence", "value": "moving", "unit": None},
    {"quantity": "humidity_percent", "value": 101, "unit": "%rh"},
    {"value": 1},
])
def test_ingress_rejects_semantic_errors_before_events(values):
    async def run():
        behavior, delivered = harness()
        result = await behavior._deliver(sample(values=values))
        assert not delivered
        assert not result.accepted and result.code == "invalid_observation"
        assert behavior.diagnostics()[-1]["reason"] == "invalid_observation"
        assert behavior.diagnostics()[-1]["values"] is None
    asyncio.run(run())


def test_invalid_is_rejected_but_unavailable_does_not_need_a_value():
    async def run():
        behavior, delivered = harness()
        await behavior._deliver(sample(status=ObservationStatus.INVALID))
        await behavior._deliver(sample(status=ObservationStatus.UNAVAILABLE,
                                       values={"quantity": "temperature_c", "value": None, "unit": "c"}))
        await behavior._deliver(sample(status=ObservationStatus.UNKNOWN,
                                       values={"quantity": "temperature_c", "value": None, "unit": None}))
        assert [item.status for item in delivered] == [ObservationStatus.UNAVAILABLE, ObservationStatus.UNKNOWN]
        assert len(behavior.diagnostics()) == 1
    asyncio.run(run())


def test_receipt_timestamp_cannot_be_missing():
    with pytest.raises(ValueError, match="Receipt timestamp"):
        sample(timestamp=None)


@pytest.mark.parametrize("kind,values", [
    (ObservationKind.MOTION, {"state": "walking", "intensity": "low"}),
    (ObservationKind.MOTION, {"state": "moving", "intensity": "extreme"}),
    (ObservationKind.ORIENTATION, {"acceleration_m_s2": (1, 2, 3)}),
    (ObservationKind.AVAILABILITY, {"validity": 4, "compensation_active": True}),
])
def test_non_numeric_native_semantics_are_checked(kind, values):
    async def run():
        behavior, delivered = harness()
        await behavior._deliver(sample(kind=kind, values=values))
        assert not delivered and behavior.diagnostics()[-1]["category"] == "rejected"
    asyncio.run(run())


def test_clock_policy_is_independent_of_provider_and_checks_skew():
    unknown = sample()
    stated = sample(observed_at="2026-01-01T00:00:03Z", clock_domain="clock", source_time_reliable=True)
    assert ClockTrustPolicy().assess(unknown, NOW) is ClockTrust.UNKNOWN
    assert ClockTrustPolicy().assess(stated, NOW) is ClockTrust.UNTRUSTED
    policy = ClockTrustPolicy(("clock",), max_skew_seconds=5)
    assert policy.assess(stated, NOW) is ClockTrust.CONDITIONAL
    assert policy.assess(replace(stated, observed_at="2026-01-01T00:00:06Z"), NOW) is ClockTrust.UNTRUSTED
    assert policy.assess(replace(stated, source_time_reliable=False), NOW) is ClockTrust.UNTRUSTED


def test_provider_declared_trust_does_not_reach_consumer_as_assessed_trust():
    async def run():
        core = RobotCore()
        behavior = PhysicalProviderBehavior(core, Provider(), utc_now=lambda: NOW)
        behavior._active = True
        received = []
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event.data))
        item = sample(observed_at="2026-01-01T00:00:03Z", clock_domain="clock", source_time_reliable=True)
        result = await behavior._deliver(item)
        assert result.accepted and result.clock_trust is ClockTrust.UNTRUSTED
        assert received[0]["clock_trust"] is ClockTrust.UNTRUSTED
        assert received[0]["observation"].source_time_reliable is True
    asyncio.run(run())


def test_clock_skew_cannot_overwrite_previously_ordered_sample():
    async def run():
        behavior, delivered = harness(ClockTrustPolicy(("clock",), max_skew_seconds=5))
        first = sample(values={"quantity": "temperature_c", "value": 20, "unit": "c"},
                       observed_at="2026-01-01T00:00:03Z", clock_domain="clock", source_time_reliable=True)
        accepted = await behavior._deliver(first)
        skewed = await behavior._deliver(replace(first, observed_at="2026-01-01T00:01:00Z"))
        late = await behavior._deliver(replace(first, observed_at="2026-01-01T00:00:01Z"))
        assert len(delivered) == 1
        assert accepted.clock_trust is ClockTrust.CONDITIONAL
        assert skewed.code == "untrusted_source_time" and skewed.clock_trust is ClockTrust.UNTRUSTED
        assert late.code == "late"
        assert behavior.diagnostics()[-1]["reason"] == "untrusted_source_time"
    asyncio.run(run())


def test_conflict_evidence_is_bounded_detached_and_has_both_sides():
    async def run():
        behavior, delivered = harness()
        first = sample(upstream_id="id")
        await behavior._deliver(first)
        for value in range(140):
            await behavior._deliver(replace(first, values={"quantity": "temperature_c", "value": value, "unit": "c"}))
        evidence = behavior.diagnostics()
        assert len(delivered) == 1 and len(evidence) == 128
        assert evidence[-1]["reason"] == "upstream_id_reused"
        assert evidence[-1]["previous"] is not None and evidence[-1]["values"] is not None
        assert first.observation_id in evidence[-1]["previous"]
        evidence[-1]["reason"] = "modified"
        assert behavior.diagnostics()[-1]["reason"] == "upstream_id_reused"
    asyncio.run(run())
