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


def test_unavailable_external_source_never_reports_a_current_value():
    service = ExternalPhysicalObservationService(clock=lambda: 1.0)
    service.accept(PhysicalObservation("mqtt-room", "mqtt-room/a", 1, ObservationKind.MEASUREMENT,
        {"quantity": "temperature_c", "value": 21.0, "unit": "c"}, received_at=1.0,
        status=ObservationStatus.AVAILABLE, provenance=("mqtt",)))
    row = service.document(lambda _: {"authorized": True, "availability": "offline", "stale_after_seconds": 60})[0]
    assert row["status"] == "unavailable" and row["available"] is False and row["value"] is None
