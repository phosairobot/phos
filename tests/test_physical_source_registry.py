import pytest

from robot.config import ConfigurationError, RuntimeConfig, load_document
from robot.services.physical_source_registry import PhysicalSourceRegistry
from robot.web.configuration import ConfigurationService
from robot.web.physical_context import location_id_for, sources


def settings():
    return ([{"id": "study", "name": "Study"}],
            [{"provider_id": "mqtt-room", "source_key": "temperature", "location_id": "study"},
             {"provider_id": "esphome-room", "source_key": "temperature", "location_id": "study"},
             {"provider_id": "native-controller", "source_key": "humidity", "location_id": "study"}])


def test_stable_selectors_resolve_native_mqtt_and_esphome_epoch():
    registry = PhysicalSourceRegistry.from_settings(*settings())
    assert registry.resolve("mqtt-room", "mqtt-room/temperature") == {
        "provider_id": "mqtt-room", "source_key": "temperature", "location": {"id": "study", "name": "Study"}}
    assert registry.resolve("native-controller", "native-controller/humidity")["source_key"] == "humidity"
    assert registry.resolve("esphome-room", "esphome-room/temperature/3-7")["location"]["id"] == "study"
    assert registry.resolve("esphome-room", "esphome-room/temperature/4-8")["source_key"] == "temperature"


def test_unassigned_and_unknown_selectors_are_explicitly_not_located():
    registry = PhysicalSourceRegistry.from_settings(*settings())
    assert registry.resolve("mqtt-room", "mqtt-room/humidity")["location"] is None
    assert registry.resolve("mqtt-room", "other/temperature") is None


@pytest.mark.parametrize("locations, assignments", [
    ([{"id": "study", "name": "Study"}, {"id": "study", "name": "Other"}], []),
    ([{"id": "study", "name": "Study"}], [{"provider_id": "mqtt", "source_key": "a", "location_id": "missing"}]),
    ([{"id": "study", "name": "Study"}], [{"provider_id": "mqtt", "source_key": "a", "location_id": "study"}, {"provider_id": "mqtt", "source_key": "a", "location_id": "study"}]),
])
def test_invalid_or_duplicate_assignments_are_rejected(locations, assignments):
    with pytest.raises(ValueError):
        PhysicalSourceRegistry.from_settings(locations, assignments)


def test_yaml_config_persists_assignments_and_preserves_legacy_zones(tmp_path):
    document = load_document()
    document["physical_context"] = {"locations": [{"id": "study", "name": "Study"}],
                                    "source_locations": [{"provider_id": "mqtt-room", "source_key": "temperature", "location_id": "study"}]}
    document["mqtt"]["brokers"] = []
    path = tmp_path / "phos.yaml"
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    config.save(path)
    loaded = RuntimeConfig.from_file(path)
    assert loaded.to_dict()["physical_context"] == document["physical_context"]


def test_invalid_registry_configuration_is_rejected():
    document = load_document()
    document["physical_context"] = {"locations": [], "source_locations": [{"provider_id": "mqtt", "source_key": "a", "location_id": "missing"}]}
    with pytest.raises(ConfigurationError, match="physical_context"):
        RuntimeConfig.from_dict(document, base_dir=".")


def test_settings_form_updates_registry_as_structured_yaml_configuration(tmp_path):
    path = tmp_path / "phos.yaml"
    RuntimeConfig.from_dict(load_document(), base_dir=tmp_path).save(path)
    service = ConfigurationService(path)
    current = service.read()
    form = {"revision": service.revision(current), "physical_context.locations": '[{"id":"study","name":"Study"}]',
            "physical_context.source_locations": '[{"provider_id":"mqtt-room","source_key":"temperature","location_id":"study"}]'}
    service.save_form(form, area="physical_context")
    assert service.read()["physical_context"]["source_locations"][0]["location_id"] == "study"


def test_admin_source_choices_include_native_mqtt_and_esphome_configured_identities():
    document = load_document()
    document["mqtt"]["brokers"] = [{"id": "mqtt-room", "sources": [{"id": "temp", "quantity": "temperature_c", "entity_id": "Room temperature"}], "discovery_approvals": []}]
    document["esphome"]["devices"] = [{"id": "esphome-room", "display_name": "Office", "mappings": [
        {"id": "humidity", "display_name": "Room humidity", "quantity": "humidity_percent"}]}]
    entries = sources(document)
    assert any(item["provider_id"] == "native-controller" and item["source_key"] == "temperature" for item in entries)
    assert any(item["provider_id"] == "mqtt-room" and item["name"] == "Room temperature" for item in entries)
    assert any(item["provider_id"] == "esphome-room" and item["name"] == "Room humidity" for item in entries)


def test_generated_location_ids_are_unique_and_duplicate_source_names_expose_details():
    assert location_id_for("Living Room", []) == "living-room"
    assert location_id_for("Living Room!", [{"id": "living-room"}]) == "living-room-2"
    document = load_document()
    document["esphome"]["devices"] = [{"id": "esphome-room", "display_name": "Office", "mappings": [
        {"id": "temp-a", "display_name": "Temperature", "quantity": "temperature_c"},
        {"id": "temp-b", "display_name": "Temperature", "quantity": "temperature_c"}]}]
    twins = [item for item in sources(document) if item["provider_id"] == "esphome-room"]
    assert all(item["duplicate_name"] for item in twins)
    assert {item["source_key"] for item in twins} == {"temp-a", "temp-b"}
