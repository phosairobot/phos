import pytest

from robot.physical import ObservationKind, ObservationStatus, PhysicalObservation
from robot.services.external_physical import ExternalPhysicalObservationService


def test_authorized_external_observation_is_fresh_then_revocation_excludes_it():
    now = [10.0]
    service = ExternalPhysicalObservationService(clock=lambda: now[0])
    observation = PhysicalObservation("mqtt-room", "mqtt-room/discovery-a", 1,
        ObservationKind.MEASUREMENT, {"quantity": "temperature_c", "value": 21.0, "unit": "c"},
        received_at=10.0, device_id="246f28829d70", entity_id="ESPsensorphos_test_temperature",
        status=ObservationStatus.AVAILABLE, provenance=("mqtt",))
    service.accept(observation)
    state = {"authorized": True, "provider_type": "mqtt", "availability": "online",
             "stale_after_seconds": 30, "display_name": "PHOS Test Temperature"}
    row = service.document(lambda _: state)[0]
    assert row["value"] == 21.0 and row["unit"] == "c" and row["fresh"] is True
    assert row["device_id"] == "246f28829d70" and row["provider"]["type"] == "mqtt"
    now[0] = 41.0
    stale = service.document(lambda _: state)[0]
    assert stale["status"] == "stale" and stale["value"] is None and stale["fresh"] is False
    assert service.document(lambda _: None) == []
    service.revoke("mqtt-room", "mqtt-room/discovery-a")
    assert service.document(lambda _: state) == []


def test_unavailable_external_source_never_reports_a_current_value():
    service = ExternalPhysicalObservationService(clock=lambda: 1.0)
    service.accept(PhysicalObservation("mqtt-room", "mqtt-room/a", 1, ObservationKind.MEASUREMENT,
        {"quantity": "temperature_c", "value": 21.0, "unit": "c"}, received_at=1.0,
        status=ObservationStatus.AVAILABLE, provenance=("mqtt",)))
    row = service.document(lambda _: {"authorized": True, "availability": "offline", "stale_after_seconds": 60})[0]
    assert row["status"] == "unavailable" and row["available"] is False and row["value"] is None


@pytest.mark.parametrize(
    ("observation_status", "expected_status"),
    [
        (ObservationStatus.UNAVAILABLE, "unavailable"),
        (ObservationStatus.UNKNOWN, "unknown"),
    ],
)
def test_null_external_measurement_status_is_preserved_without_exposing_a_value(
    observation_status, expected_status
):
    service = ExternalPhysicalObservationService(clock=lambda: 2.0)
    service.accept(PhysicalObservation(
        "mqtt-room", "mqtt-room/availability", 1, ObservationKind.MEASUREMENT,
        {"quantity": "temperature_c", "value": None, "unit": "c"},
        received_at=1.0, status=observation_status, provenance=("mqtt",),
    ))

    row = service.document(lambda _: {
        "authorized": True,
        "provider_type": "mqtt",
        "availability": "online",
        "stale_after_seconds": 60,
    })[0]

    assert row["status"] == expected_status
    assert row["value"] is None
    assert row["available"] is False and row["fresh"] is False
    assert row["provenance"] == ["mqtt"]
