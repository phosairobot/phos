import pytest
import yaml

from robot.config import (
    ConfigRepository,
    ConfigurationError,
    RuntimeConfig,
    load_document,
)


def test_assignment_revisions_are_durable_and_source_specific(tmp_path):
    path = tmp_path / "phos.yaml"
    repository = ConfigRepository(path)
    document = load_document()
    document["physical_context"] = {
        "locations": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
        "source_locations": [
            {"provider_id": "mqtt-room", "source_key": "one", "location_id": "a"},
            {"provider_id": "native-controller", "source_key": "temperature", "location_id": "b"},
        ],
    }

    def save():
        repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
        return ConfigRepository(path).load()

    initial = save()
    one = initial.spatial_assignment_revision("mqtt-room", "one")
    native = initial.spatial_assignment_revision("native-controller", "temperature")
    assert one is not None and native is not None
    assert initial.to_dict()["physical_context"] == document["physical_context"]
    document["web"]["port"] += 1
    assert save().spatial_assignment_revision("mqtt-room", "one") == one
    document["physical_context"]["locations"][0]["name"] = "Renamed"
    assert save().spatial_assignment_revision("mqtt-room", "one") == one
    document["physical_context"]["source_locations"][0]["location_id"] = "b"
    moved = save()
    assert moved.spatial_assignment_revision("mqtt-room", "one") > one
    assert moved.spatial_assignment_revision("native-controller", "temperature") == native
    document["physical_context"]["source_locations"] = document["physical_context"]["source_locations"][1:]
    save()
    document["physical_context"]["source_locations"].append(
        {"provider_id": "mqtt-room", "source_key": "one", "location_id": "a"})
    recreated = save()
    assert recreated.spatial_assignment_revision("mqtt-room", "one") > moved.spatial_assignment_revision("mqtt-room", "one")
    assert recreated.spatial_assignment_revision("native-controller", "temperature") == native


def test_legacy_yaml_loads_and_invalid_internal_revisions_fail_closed(tmp_path):
    path = tmp_path / "phos.yaml"
    document = load_document()
    document["physical_context"] = {"locations": [{"id": "a", "name": "A"}],
                                    "source_locations": [{"provider_id": "mqtt-room", "source_key": "one", "location_id": "a"}]}
    path.write_text(yaml.safe_dump(document))
    legacy = RuntimeConfig.from_file(path)
    assert legacy.spatial_assignment_revision("mqtt-room", "one") == 0
    repository = ConfigRepository(path)
    repository.save(legacy)
    assert repository.load().spatial_assignment_revision("mqtt-room", "one") > 0
    document["physical_context"]["_evidence_revisions"] = {"counter": 1, "sources": []}
    path.write_text(yaml.safe_dump(document))
    with pytest.raises(ConfigurationError, match="evidence revisions"):
        RuntimeConfig.from_file(path)
