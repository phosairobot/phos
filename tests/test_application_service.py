import asyncio
import base64
import logging
import re
import threading
import time
from types import SimpleNamespace

import pytest

from robot.core.runtime import RobotCore
from robot.physical import PhysicalConnection
from robot.core.behavior_engine import BehaviorEngine
from robot.services.application import COMMANDS, OVERLAY_COMMANDS, PhosApplicationService, RemoteApplicationService
from robot.core.environmental import EnvironmentalState
from robot.core.state import InvalidStateTransition, RobotState, RobotStateMachine, transition_graph, writable_states
from robot.motion import MotionState
from robot.vision.provider import ObservedExpression
from robot.vision.pipeline import OBSERVED_EXPRESSION_CHANGED
from robot.core import Event
from robot.core.behavior_engine import ENVIRONMENTAL_STATE_CHANGED, IMU_MOTION_STATE
from robot.core.presence import PRESENCE_CHANGED
from robot.web.openapi import _resolve, load_spec
from robot.config import RuntimeConfig, load_document
from robot.config import ConfigRepository
from robot.secrets import SecretsService
from robot.services.application import ApplicationError
from robot.services.temporal_history import TemporalHistoryService


_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/"
    "f8G9aAAAAABJRU5ErkJggg=="
)


class Runtime:
    def __init__(self):
        self.core = RobotCore()
        self._behavior_engine = BehaviorEngine(self.core.events)

    def sensor_status(self):
        return {
            "environmental": {"status": "available", "available": True, "measurements": {"temperature_c": 21.5}},
            "ens160": {"status": "warming_up", "available": False},
            "imu": {"status": "unavailable", "available": False},
        }

    def apply_base_visual_source(self, config):
        self._behavior_engine.configure_base_visual_source(config.base_visual_source)


@pytest.fixture
def esphome_candidate_persistence(tmp_path):
    document = load_document()
    path = tmp_path / "phos.yaml"
    import yaml
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    repository = ConfigRepository(path)
    secrets = SecretsService(tmp_path / ".phos-secrets")

    class PersistenceRuntime(Runtime):
        def __init__(self):
            super().__init__(); self._secrets_service = secrets; self._esphome_providers = ()
        def apply_esphome(self, config):
            self.applied = config.to_dict()["esphome"]
            return {"ok": True, "active": []}

    runtime = PersistenceRuntime()
    lifecycle = SimpleNamespace(config_repository=repository, path=path, _lock=threading.RLock(), active={})
    service = PhosApplicationService(runtime, lifecycle=lifecycle)
    candidate = service.esphome_discovery_action({"action": "manual", "host": "192.0.2.8", "port": 6053,
                                                   "display_name": "Integration node", "device_id": "aa:bb"})
    proposal = service.esphome_candidate_proposal({"candidate_id": candidate["candidate_id"]})
    return service, runtime, repository, secrets, proposal


def test_esphome_candidate_handoff_real_persistence(esphome_candidate_persistence):
    service, runtime, repository, secrets, proposal = esphome_candidate_persistence
    import hashlib, json
    document = repository.load().to_dict()
    revision = hashlib.sha256(json.dumps(document, sort_keys=True).encode()).hexdigest()
    key = base64.b64encode(b"x" * 32).decode()
    result = service.configure_esphome_candidate({"candidate_id": proposal["candidate_id"],
        "candidate_last_seen": proposal["candidate_last_seen"], "device": proposal["device"],
        "encryption_key": key, "revision": revision})
    persisted = repository.load().to_dict()["esphome"]["devices"]
    assert result["configured"] and len(persisted) == 1
    assert persisted[0]["enabled"] is False and persisted[0]["mappings"] == []
    assert secrets.has_secret(persisted[0]["encryption_key_ref"])
    assert key not in path_text(repository.active_path)
    assert runtime.applied["devices"][0]["mappings"] == []


def path_text(path):
    return path.read_text()


def _candidate_handoff_request(repository, proposal):
    import hashlib, json
    return {"candidate_id": proposal["candidate_id"], "candidate_last_seen": proposal["candidate_last_seen"],
            "device": proposal["device"], "encryption_key": base64.b64encode(b"x" * 32).decode(),
            "revision": hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()}


def test_esphome_candidate_handoff_secret_storage_failure(esphome_candidate_persistence, monkeypatch):
    service, runtime, repository, secrets, proposal = esphome_candidate_persistence
    existing = base64.b64encode(b"e" * 32).decode(); secrets.set_secret("esphome.existing_key", existing)
    monkeypatch.setattr(secrets, "set_secret", lambda *_: (_ for _ in ()).throw(OSError("store unavailable")))
    with pytest.raises(ApplicationError, match="could not be stored"):
        service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    assert repository.load().to_dict()["esphome"]["devices"] == []
    assert secrets.get_secret("esphome.existing_key") == existing
    assert not hasattr(runtime, "applied")


def test_esphome_candidate_handoff_persistence_failure(esphome_candidate_persistence, monkeypatch):
    service, runtime, repository, secrets, proposal = esphome_candidate_persistence
    existing = base64.b64encode(b"e" * 32).decode(); secrets.set_secret("esphome.existing_key", existing)
    monkeypatch.setattr(repository, "save", lambda *_: (_ for _ in ()).throw(OSError("disk unavailable")))
    with pytest.raises(ApplicationError, match="could not be saved"):
        service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    assert repository.load().to_dict()["esphome"]["devices"] == []
    assert not secrets.has_secret(proposal["device"]["encryption_key_ref"])
    assert secrets.get_secret("esphome.existing_key") == existing
    assert not hasattr(runtime, "applied")


def test_esphome_candidate_handoff_runtime_reconciliation_failure(esphome_candidate_persistence):
    service, runtime, repository, secrets, proposal = esphome_candidate_persistence
    runtime.apply_esphome = lambda _config: {"ok": False, "errors": {"runtime": "failed"}}
    request = _candidate_handoff_request(repository, proposal)
    with pytest.raises(ApplicationError, match="could not be applied"):
        service.configure_esphome_candidate(request)
    persisted = repository.load().to_dict()["esphome"]["devices"]
    assert len(persisted) == 1 and persisted[0]["enabled"] is False and persisted[0]["mappings"] == []
    assert secrets.has_secret(persisted[0]["encryption_key_ref"])
    with pytest.raises(ApplicationError, match="already configured"):
        service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))


def test_esphome_device_actions_preserve_identity_and_revoke_endpoint_authorization(esphome_candidate_persistence):
    service, runtime, repository, secrets, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    import hashlib, json
    def revision(): return hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
    provider_id = proposal["device"]["id"]
    assert service.esphome_device_action({"provider_id": provider_id, "action": "enable", "revision": revision()})["applied"]
    assert repository.load().to_dict()["esphome"]["enabled"] is True
    assert runtime.applied["enabled"] is True
    result = service.esphome_device_action({"provider_id": provider_id, "action": "edit", "revision": revision(),
        "device": {"display_name": "Moved", "host": "192.0.2.9", "port": 6053}})
    assert result["authorization_invalidated"]
    assert service.esphome_device_action({"provider_id": provider_id, "action": "remove", "revision": revision()})["applied"]
    assert repository.load().to_dict()["esphome"]["devices"] == []


def test_legacy_zone_edit_is_rejected_without_changing_provider_or_mapping(esphome_candidate_persistence):
    service, runtime, repository, _secrets, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    document = repository.load().to_dict()
    mapping = {"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Temperature",
               "quantity": "temperature_c", "unit": "c", "enabled": True, "stale_after_seconds": 30, "value_map": None}
    document["esphome"]["devices"][0]["mappings"] = [mapping]
    repository.save(RuntimeConfig.from_dict(document, base_dir=repository.active_path.parent))

    import hashlib, json
    def revision():
        return hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()

    with pytest.raises(ApplicationError, match="device edit is invalid"):
        service.esphome_device_action({"provider_id": proposal["device"]["id"], "action": "edit", "revision": revision(),
            "device": {"display_name": "Kitchen", "host": "192.0.2.8", "port": 6053, "zone": "salotto"}})
    saved = repository.load().to_dict()["esphome"]["devices"][0]
    assert "zone" not in saved and saved["id"] == proposal["device"]["id"]
    assert saved["mappings"] == [mapping]
    assert f"{saved['id']}/{mapping['id']}/1-1" == f"{proposal['device']['id']}/{mapping['id']}/1-1"
    assert saved["encryption_key_ref"] == proposal["device"]["encryption_key_ref"]

    assert repository.load().to_dict()["esphome"]["devices"][0]["mappings"] == [mapping]


def test_esphome_device_location_bulk_save_is_atomic_and_does_not_apply_provider(esphome_candidate_persistence, monkeypatch):
    import copy, hashlib, json
    service, runtime, repository, _secrets, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    document = repository.load().to_dict()
    device = document["esphome"]["devices"][0]
    device["mappings"] = [
        {"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Temperature",
         "quantity": "temperature_c", "unit": "c", "enabled": False, "stale_after_seconds": 30, "value_map": None},
        {"id": "humidity", "entity_key": 2, "entity_type": "numeric_sensor", "display_name": "Humidity",
         "quantity": "humidity_percent", "unit": "%rh", "enabled": False, "stale_after_seconds": 30, "value_map": None},
    ]
    other = copy.deepcopy(device)
    other["id"], other["host"] = "esphome-other", "192.0.2.9"
    document["esphome"]["devices"].append(other)
    document["physical_context"] = {"locations": [{"id": "study", "name": "Study"}, {"id": "hall", "name": "Hall"}],
        "source_locations": [
            {"provider_id": device["id"], "source_key": "temperature", "location_id": "study"},
            {"provider_id": device["id"], "source_key": "humidity", "location_id": "hall"},
            {"provider_id": other["id"], "source_key": "temperature", "location_id": "hall"},
            {"provider_id": "native-controller", "source_key": "temperature", "location_id": "study"},
        ]}
    repository.save(RuntimeConfig.from_dict(document, base_dir=repository.active_path.parent))
    applied = copy.deepcopy(runtime.applied)
    def revision():
        return hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
    stale = revision()
    request = {"provider_id": device["id"], "location_id": "study", "revision": stale}
    assert service.esphome_device_location_action(request) == {"saved": True, "updated": 2}
    saved = repository.load().to_dict()
    assert {(item["provider_id"], item["source_key"]): item["location_id"] for item in saved["physical_context"]["source_locations"]} == {
        (device["id"], "temperature"): "study", (device["id"], "humidity"): "study",
        (other["id"], "temperature"): "hall", ("native-controller", "temperature"): "study"}
    assert saved["esphome"] == document["esphome"] and runtime.applied == applied
    with pytest.raises(ApplicationError, match="Configuration changed"):
        service.esphome_device_location_action(request)
    with pytest.raises(ApplicationError, match="Select a configured location"):
        service.esphome_device_location_action({**request, "revision": revision(), "location_id": "unknown"})
    assert repository.load().to_dict() == saved
    assert service.esphome_device_location_action({**request, "revision": revision(), "location_id": ""})["updated"] == 2
    after_clear = repository.load().to_dict()
    assert all(item["provider_id"] != device["id"] for item in after_clear["physical_context"]["source_locations"])
    original_save = repository.save
    monkeypatch.setattr(repository, "save", lambda *_: (_ for _ in ()).throw(OSError("disk unavailable")))
    with pytest.raises(ApplicationError, match="could not be saved"):
        service.esphome_device_location_action({**request, "revision": revision()})
    assert repository.load().to_dict() == after_clear
    monkeypatch.setattr(repository, "save", original_save)
    no_mappings = repository.load().to_dict()
    no_mappings["esphome"]["devices"][0]["mappings"] = []
    repository.save(RuntimeConfig.from_dict(no_mappings, base_dir=repository.active_path.parent))
    with pytest.raises(ApplicationError, match="Configure measurements"):
        service.esphome_device_location_action({**request, "revision": revision()})


def test_new_esphome_mappings_and_locations_share_one_validated_yaml_save(esphome_candidate_persistence, monkeypatch):
    import hashlib, json
    service, _runtime, repository, _secrets, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    document = repository.load().to_dict()
    document["physical_context"]["locations"] = [{"id": "study", "name": "Study"}]
    repository.save(RuntimeConfig.from_dict(document, base_dir=repository.active_path.parent))
    provider_id = proposal["device"]["id"]
    def revision():
        return hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
    temperature = {"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Temperature",
                   "quantity": "temperature_c", "unit": "c", "enabled": False, "stale_after_seconds": 30, "value_map": None}
    humidity = {**temperature, "id": "humidity", "entity_key": 2, "display_name": "Humidity",
                "quantity": "humidity_percent", "unit": "%rh"}
    old_revision = revision()
    result = service.esphome_mapping_batch({"provider_id": provider_id, "revision": old_revision,
        "mappings": [temperature, humidity], "mapping_locations": {"temperature": "study", "humidity": "study"}})
    assert result["updated"] == 2
    saved = repository.load().to_dict()
    assert {item["id"] for item in saved["esphome"]["devices"][0]["mappings"]} == {"temperature", "humidity"}
    assert all(not item["enabled"] for item in saved["esphome"]["devices"][0]["mappings"])
    assert {(item["provider_id"], item["source_key"], item["location_id"])
            for item in saved["physical_context"]["source_locations"]} == {
                (provider_id, "temperature", "study"), (provider_id, "humidity", "study")}
    with pytest.raises(ApplicationError, match="Configuration changed"):
        service.esphome_mapping_batch({"provider_id": provider_id, "revision": old_revision,
            "mappings": [{**temperature, "id": "third", "entity_key": 3}], "mapping_locations": {"third": "study"}})
    with pytest.raises(ApplicationError, match="Select a configured location"):
        service.esphome_mapping_action({"provider_id": provider_id, "mapping_id": "third", "action": "create",
            "revision": revision(), "mapping": {**temperature, "id": "third", "entity_key": 3}, "location_id": "missing"})
    assert repository.load().to_dict() == saved
    monkeypatch.setattr(repository, "save", lambda *_: (_ for _ in ()).throw(OSError("disk unavailable")))
    with pytest.raises(ApplicationError, match="could not be saved"):
        service.esphome_mapping_action({"provider_id": provider_id, "mapping_id": "third", "action": "create",
            "revision": revision(), "mapping": {**temperature, "id": "third", "entity_key": 3}, "location_id": "study"})
    assert repository.load().to_dict() == saved


def test_esphome_device_action_rejects_unknown_invalid_and_stale_requests(esphome_candidate_persistence):
    service, runtime, repository, secrets, proposal = esphome_candidate_persistence
    request = _candidate_handoff_request(repository, proposal)
    service.configure_esphome_candidate(request)
    with pytest.raises(ApplicationError, match="not configured"):
        service.esphome_device_action({"provider_id": "missing", "action": "enable", "revision": request["revision"]})
    with pytest.raises(ApplicationError, match="unsupported"):
        service.esphome_device_action({"provider_id": proposal["device"]["id"], "action": "restart", "revision": request["revision"]})
    with pytest.raises(ApplicationError, match="invalid"):
        service.esphome_device_action({"provider_id": proposal["device"]["id"], "action": "edit", "revision": request["revision"], "device": {}})
    with pytest.raises(ApplicationError, match="Configuration changed"):
        service.esphome_device_action({"provider_id": proposal["device"]["id"], "action": "disable", "revision": request["revision"]})


def test_esphome_device_action_removal_preserves_credentials(esphome_candidate_persistence):
    service, runtime, repository, secrets, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    import hashlib, json
    revision = hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
    ref = proposal["device"]["encryption_key_ref"]
    service.esphome_device_action({"provider_id": proposal["device"]["id"], "action": "remove", "revision": revision})
    assert secrets.has_secret(ref)


def test_shared_esphome_credential_rotation_requires_current_scope_before_mutation(esphome_candidate_persistence):
    service, runtime, repository, secrets, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    import hashlib, json
    service._lifecycle.revision = lambda value: hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
    document = repository.load().to_dict()
    primary = document["esphome"]["devices"][0]
    shared = dict(primary, id="shared-node", display_name="Shared node", host="192.0.2.9")
    document["esphome"]["devices"].append(shared)
    repository.save(RuntimeConfig.from_dict(document, base_dir=repository.active_path.parent))
    secrets.set_secret("esphome.unrelated_key", base64.b64encode(b"u" * 32).decode())

    refreshed = []
    runtime.refresh_esphome_credentials = lambda config, affected: refreshed.append(set(affected)) or {"ok": True}
    impact = service.esphome_credential_impact(primary["id"])
    reviewed_revision = service._lifecycle.revision(repository.load().to_dict())
    original = secrets.get_secret(primary["encryption_key_ref"])
    replacement = base64.b64encode(b"r" * 32).decode()

    with pytest.raises(ApplicationError, match="Review and confirm"):
        service.set_esphome_credential({"provider_id": primary["id"], "value": replacement,
                                        "revision": reviewed_revision,
                                        "confirmed_scope": "changed"})
    assert secrets.get_secret(primary["encryption_key_ref"]) == original and refreshed == []

    changed = repository.load().to_dict()
    changed["esphome"]["devices"][1]["display_name"] = "Changed after review"
    repository.save(RuntimeConfig.from_dict(changed, base_dir=repository.active_path.parent))
    with pytest.raises(ApplicationError, match="Configuration changed"):
        service.set_esphome_credential({"provider_id": primary["id"], "value": replacement,
                                        "revision": reviewed_revision, "confirmed_scope": impact["scope"]})
    assert secrets.get_secret(primary["encryption_key_ref"]) == original and refreshed == []

    impact = service.esphome_credential_impact(primary["id"])
    revision = service._lifecycle.revision(repository.load().to_dict())
    result = service.set_esphome_credential({"provider_id": primary["id"], "value": replacement,
                                              "revision": revision, "confirmed_scope": impact["scope"]})
    assert result["configured"] and refreshed == [{primary["id"], "shared-node"}]
    assert secrets.get_secret(primary["encryption_key_ref"]) == replacement
    assert secrets.get_secret("esphome.unrelated_key") == base64.b64encode(b"u" * 32).decode()


def test_esphome_mapping_actions_preserve_identity_revision_and_authorization(esphome_candidate_persistence):
    service, runtime, repository, _, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    import hashlib, json
    def revision(): return hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
    numeric = {"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Temperature",
               "quantity": "temperature_c", "unit": "c", "enabled": False, "stale_after_seconds": 30, "value_map": None}
    service.esphome_mapping_action({"provider_id": proposal["device"]["id"], "mapping_id": "temperature", "action": "create", "revision": revision(), "mapping": numeric})
    persisted = repository.load().to_dict()["esphome"]["devices"][0]["mappings"][0]
    assert persisted["enabled"] is False
    edited = dict(numeric, display_name="Kitchen temperature", stale_after_seconds=60, enabled=True)
    service.esphome_mapping_action({"provider_id": proposal["device"]["id"], "mapping_id": "temperature", "action": "edit", "revision": revision(), "mapping": edited})
    persisted = repository.load().to_dict()["esphome"]["devices"][0]["mappings"][0]
    assert persisted["display_name"] == "Kitchen temperature" and persisted["stale_after_seconds"] == 60 and persisted["enabled"] is False
    with pytest.raises(ApplicationError, match="immutable"):
        service.esphome_mapping_action({"provider_id": proposal["device"]["id"], "mapping_id": "temperature", "action": "edit", "revision": revision(), "mapping": dict(edited, entity_key=2)})
    with pytest.raises(ApplicationError, match="Configuration changed"):
        service.esphome_mapping_action({"provider_id": proposal["device"]["id"], "mapping_id": "temperature", "action": "edit", "revision": "stale", "mapping": edited})
    with pytest.raises(ApplicationError, match="authenticated inventory"):
        service.esphome_mapping_action({"provider_id": proposal["device"]["id"], "mapping_id": "temperature", "action": "approve", "revision": revision()})


def test_esphome_mapping_actions_reject_invalid_semantics(esphome_candidate_persistence):
    service, runtime, repository, _, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    import hashlib, json
    revision = hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
    invalid = {"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Temperature",
               "quantity": "temperature_c", "unit": "f", "enabled": False, "stale_after_seconds": 30, "value_map": None}
    with pytest.raises(ApplicationError, match="invalid"):
        service.esphome_mapping_action({"provider_id": proposal["device"]["id"], "mapping_id": "temperature", "action": "create", "revision": revision, "mapping": invalid})
    assert repository.load().to_dict()["esphome"]["devices"][0]["mappings"] == []


def test_esphome_mapping_batch_is_atomic_and_fail_closed(esphome_candidate_persistence):
    service, _, repository, _, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    import hashlib, json
    def revision(): return hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
    mappings = [{"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Temperature", "quantity": "temperature_c", "unit": "c", "enabled": True, "stale_after_seconds": 60, "value_map": None}, {"id": "humidity", "entity_key": 2, "entity_type": "numeric_sensor", "display_name": "Humidity", "quantity": "humidity_percent", "unit": "%rh", "enabled": True, "stale_after_seconds": 60, "value_map": None}]
    result = service.esphome_mapping_batch({"provider_id": proposal["device"]["id"], "revision": revision(), "mappings": mappings})
    saved = repository.load().to_dict()["esphome"]["devices"][0]["mappings"]
    assert result["updated"] == 2 and all(not item["enabled"] for item in saved)
    before = repository.load().to_dict()
    with pytest.raises(ApplicationError, match="invalid"):
        service.esphome_mapping_batch({"provider_id": proposal["device"]["id"], "revision": revision(), "mappings": [mappings[0], dict(mappings[1], unit="bad")]})
    assert repository.load().to_dict() == before
    with pytest.raises(ApplicationError, match="Configuration changed"):
        service.esphome_mapping_batch({"provider_id": proposal["device"]["id"], "revision": "stale", "mappings": mappings})


def test_esphome_mapping_deletion_atomically_retires_only_its_spatial_assignment(esphome_candidate_persistence, monkeypatch):
    import hashlib, json
    service, _runtime, repository, _secrets, proposal = esphome_candidate_persistence
    service.configure_esphome_candidate(_candidate_handoff_request(repository, proposal))
    provider_id = proposal["device"]["id"]
    mapping = {"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Temperature",
               "quantity": "temperature_c", "unit": "c", "enabled": False, "stale_after_seconds": 30, "value_map": None}
    other = dict(mapping, id="humidity", entity_key=2, display_name="Humidity", quantity="humidity_percent", unit="%rh")
    document = repository.load().to_dict()
    document["esphome"]["devices"][0]["mappings"] = [mapping, other]
    document["physical_context"] = {"locations": [{"id": "study", "name": "Study"}], "source_locations": [
        {"provider_id": provider_id, "source_key": "temperature", "location_id": "study"},
        {"provider_id": provider_id, "source_key": "humidity", "location_id": "study"},
        {"provider_id": "mqtt-room", "source_key": "temperature", "location_id": "study"},
        {"provider_id": "native-controller", "source_key": "humidity", "location_id": "study"}]}
    repository.save(RuntimeConfig.from_dict(document, base_dir=repository.active_path.parent))
    def revision(): return hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
    def action(name, mapping_id="temperature", **extra):
        return service.esphome_mapping_action({"provider_id": provider_id, "mapping_id": mapping_id,
                                               "action": name, "revision": revision(), **extra})

    before = repository.load().to_dict()
    action("revoke")
    assert repository.load().to_dict()["physical_context"] == before["physical_context"]
    assert service.get_physical_context()["external_observations"] == []
    assert service.get_physical_context()["locations"] == []

    original_save = repository.save
    def failed_save(_candidate): raise OSError("simulated write failure")
    monkeypatch.setattr(repository, "save", failed_save)
    with pytest.raises(ApplicationError, match="could not be saved"):
        action("remove")
    assert repository.load().to_dict()["physical_context"] == before["physical_context"]
    assert len(repository.load().to_dict()["esphome"]["devices"][0]["mappings"]) == 2
    monkeypatch.setattr(repository, "save", original_save)

    action("remove")
    saved = RuntimeConfig.from_file(repository.active_path).to_dict()
    assert [item["id"] for item in saved["esphome"]["devices"][0]["mappings"]] == ["humidity"]
    assert saved["physical_context"]["source_locations"] == before["physical_context"]["source_locations"][1:]
    action("create", mapping=mapping)
    recreated = RuntimeConfig.from_file(repository.active_path).to_dict()
    assert recreated["esphome"]["devices"][0]["mappings"][-1]["enabled"] is False
    assert recreated["physical_context"]["source_locations"] == saved["physical_context"]["source_locations"]


@pytest.fixture
def esphome_device_observation_integration():
    class NativeClient:
        def __init__(self): self.states = None; self.disconnected = False
        async def connect(self, *, login): assert login
        async def device_info(self): return SimpleNamespace(name="node", mac_address="aa:bb")
        async def list_entities_services(self):
            SensorInfo = type("SensorInfo", (), {})
            item = SensorInfo(); item.key = 1; item.object_id = "temperature"; item.name = "Temperature"
            second = SensorInfo(); second.key = 2; second.object_id = "humidity"; second.name = "Humidity"
            return [item, second]
        def subscribe_states(self, callback): self.states = callback
        async def disconnect(self): self.disconnected = True
    from robot.hardware.esphome_provider import ESPHomeNativeAPIProvider
    from robot.physical import register_physical_provider
    runtime = Runtime(); client = NativeClient()
    settings = {"id": "esphome-integration", "display_name": "Integration", "enabled": True, "host": "192.0.2.8", "port": 6053,
                "encryption_key_ref": "esphome.integration_key", "timeout_seconds": 1, "retry_initial_seconds": .1, "retry_max_seconds": .2,
                "mappings": [{"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Temperature",
                              "quantity": "temperature_c", "unit": "c", "enabled": True, "stale_after_seconds": 30, "value_map": None},
                             {"id": "humidity", "entity_key": 2, "entity_type": "numeric_sensor", "display_name": "Humidity",
                              "quantity": "humidity_percent", "unit": "%rh", "enabled": True, "stale_after_seconds": 30, "value_map": None}]}
    provider = ESPHomeNativeAPIProvider(runtime.core, settings, secrets_factory=lambda: SimpleNamespace(get_secret=lambda _: base64.b64encode(b"x" * 32).decode()),
                                        client_factory=lambda *_: client, initial_state_grace_seconds=0, jitter=lambda *_: 1)
    runtime._esphome_providers = (provider,)
    service = PhosApplicationService(runtime)
    register_physical_provider(runtime.core, provider)
    return runtime, service, provider, client


def test_esphome_runtime_observation_reaches_physical_context(esphome_device_observation_integration):
    async def exercise():
        runtime, service, provider, client = esphome_device_observation_integration
        await runtime.core.start()
        async def ready():
            while client.states is None: await asyncio.sleep(.001)
        await asyncio.wait_for(ready(), 1)
        client.states(SimpleNamespace(key=1, state=21.0))
        async def observed():
            while not service.get_physical_context()["external_observations"]: await asyncio.sleep(.001)
        await asyncio.wait_for(observed(), 1)
        item = service.get_physical_context()["external_observations"][0]
        assert item["quantity"] == "temperature_c" and item["value"] == 21.0 and item["unit"] == "c"
        assert item["provenance"] == ["esphome-native-api"]
        await runtime.core.stop()
        assert client.disconnected
    asyncio.run(exercise())


def test_canonical_location_projects_to_authorized_observation_with_one_config_read(esphome_lifecycle_integration, monkeypatch):
    async def exercise():
        runtime, service, provider, client, repository, _secrets = esphome_lifecycle_integration
        import hashlib, json
        revision = hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
        result = service.esphome_device_action({"provider_id": provider.provider_id, "action": "edit", "revision": revision,
            "device": {"display_name": "ESP32 Sala", "host": "192.0.2.8", "port": 6053}})
        assert result["applied"] and not result["authorization_invalidated"]
        assert "zone" not in service.esphome_devices()["devices"][0]
        spatial = repository.load().to_dict()
        spatial["physical_context"] = {"locations": [{"id": "study", "name": "Study"}],
                                       "source_locations": [{"provider_id": provider.provider_id, "source_key": "temperature", "location_id": "study"}]}
        repository.save(RuntimeConfig.from_dict(spatial, base_dir=repository.active_path.parent))
        await runtime.core.start()
        while client.states is None:
            await asyncio.sleep(.001)
        client.states(SimpleNamespace(key=1, state=21.0))
        client.states(SimpleNamespace(key=2, state=48.0))
        while len(service._external_observations._items) != 2:
            await asyncio.sleep(.001)

        loads = 0
        original_load = repository.load
        def counted_load(*args, **kwargs):
            nonlocal loads
            loads += 1
            return original_load(*args, **kwargs)
        monkeypatch.setattr(repository, "load", counted_load)
        observations = service.get_physical_context()["external_observations"]
        assert loads == 1
        assert len(observations) == 2
        assert {item["zone"] for item in observations} == {None}
        temperature = next(item for item in observations if item["quantity"] == "temperature_c")
        humidity = next(item for item in observations if item["quantity"] == "humidity_percent")
        assert temperature["source"] == {"provider_id": provider.provider_id, "source_key": "temperature"}
        assert temperature["location"] == {"id": "study", "name": "Study"}
        assert humidity["location"] is None
        assert service.get_physical_context()["locations"] == [{"id": "study", "name": "Study"}]
        assert len(service.get_physical_context()["physical_sources"]) == 2
        assert {item["device_name"] for item in observations} == {"ESP32 Sala"}
        assert {(item["display_name"], item["quantity"], item["value"], item["unit"]) for item in observations} == {
            ("Temperature", "temperature_c", 21.0, "c"), ("Humidity", "humidity_percent", 48.0, "%rh")}
        assert all(item["authorization"] == "authorized" for item in observations)
        await runtime.core.stop()
    asyncio.run(exercise())


def test_real_aioesphome_sensor_info_inventory_reaches_admin_read_model(esphome_lifecycle_integration):
    sensor_info_model = pytest.importorskip("aioesphomeapi.model")
    SensorInfo = sensor_info_model.SensorInfo

    async def exercise():
        runtime, service, provider, client, _, _ = esphome_lifecycle_integration

        async def entities():
            return ([SensorInfo(key=404145346, object_id="dht11_temperature", name="Temperatura DHT11",
                                device_class="temperature", unit_of_measurement="°C"),
                     SensorInfo(key=566859797, object_id="dht11_humidity", name="Umidità DHT11",
                                device_class="humidity", unit_of_measurement="%")], [])

        client.list_entities_services = entities
        await runtime.core.start()
        async def connected():
            while provider.snapshot().connection is not PhysicalConnection.CONNECTED:
                await asyncio.sleep(.001)
        await asyncio.wait_for(connected(), 1)
        inventory = service.esphome_devices()["devices"][0]["inventory"]
        assert inventory == [
            {"key": 404145346, "object_id": "dht11_temperature", "name": "Temperatura DHT11",
             "device_class": "temperature", "unit_of_measurement": "°C", "device_id": 0,
             "entity_type": "Sensor"},
            {"key": 566859797, "object_id": "dht11_humidity", "name": "Umidità DHT11",
             "device_class": "humidity", "unit_of_measurement": "%", "device_id": 0,
             "entity_type": "Sensor"},
        ]
        await runtime.core.stop()
    asyncio.run(exercise())


def test_esphome_devices_reuses_authorized_context_by_mapping_identity(esphome_lifecycle_integration):
    async def exercise():
        from robot.physical import ObservationKind, ObservationStatus, PhysicalObservation
        runtime, service, provider, client, repository, _, = esphome_lifecycle_integration
        document = repository.load().to_dict()
        second = dict(document["esphome"]["devices"][0], id="esphome-other", host="192.0.2.9",
                      encryption_key_ref="esphome.other_key", mappings=[dict(document["esphome"]["devices"][0]["mappings"][0])])
        document["esphome"]["devices"].append(second)
        repository.save(RuntimeConfig.from_dict(document, base_dir=repository.active_path.parent))
        await runtime.core.start()
        while client.states is None: await asyncio.sleep(.001)
        # The provider accepts this source, but the entity identity is wrong;
        # the administrative read model must not attach it to the mapping.
        service._external_observations.accept(PhysicalObservation(
            provider.provider_id, f"{provider.provider_id}/temperature/1-1", 1,
            ObservationKind.MEASUREMENT, {"quantity": "temperature_c", "value": 99.0, "unit": "c"},
            entity_id="other-entity", status=ObservationStatus.AVAILABLE, provenance=("esphome-native-api",)))
        assert "observation" not in service.esphome_devices()["devices"][0]["mappings"][0]
        client.states(SimpleNamespace(key=1, state=0.0))
        while not service.esphome_devices()["devices"][0]["mappings"][0].get("observation"):
            await asyncio.sleep(.001)
        observation = service.esphome_devices()["devices"][0]["mappings"][0]["observation"]
        assert observation == {"value": 0.0, "unit": "c", "status": "available", "available": True,
                               "fresh": True, "age_seconds": observation["age_seconds"],
                               "received_at": observation["received_at"], "authorization": "authorized"}
        observation["value"] = 123.0
        assert service.esphome_devices()["devices"][0]["mappings"][0]["observation"]["value"] == 0.0
        assert "observation" not in service.esphome_devices()["devices"][1]["mappings"][0]
        service._external_observations.accept(PhysicalObservation(
            "mqtt-room", "mqtt-room/temperature", 1, ObservationKind.MEASUREMENT,
            {"quantity": "temperature_c", "value": 42.0, "unit": "c"}, entity_id="1",
            status=ObservationStatus.AVAILABLE, provenance=("mqtt",)))
        assert service.esphome_devices()["devices"][0]["mappings"][0]["observation"]["value"] == 0.0
        await runtime.core.stop()
    asyncio.run(exercise())


@pytest.fixture
def esphome_lifecycle_integration(esphome_candidate_persistence, esphome_device_observation_integration):
    """Compose durable configuration with the live ESPHome observation harness."""
    _, persistence_runtime, repository, secrets, _ = esphome_candidate_persistence
    runtime, service, provider, client = esphome_device_observation_integration
    service._lifecycle = SimpleNamespace(config_repository=repository, path=repository.active_path,
                                         _lock=threading.RLock(), active={})
    runtime._secrets_service = secrets
    original_apply = getattr(persistence_runtime, "apply_esphome", None)
    def apply(config):
        devices = config.to_dict()["esphome"]["devices"]
        current = next((item for item in devices if item["id"] == provider.provider_id), None)
        if current is None or not current["enabled"]:
            provider.retire()
        else:
            configured = {item["id"]: item["enabled"] for item in current["mappings"]}
            for mapping_id, enabled in configured.items():
                provider.set_mapping_enabled(mapping_id, enabled)
        return {"ok": True, "active": [provider.provider_id] if current and current["enabled"] else []}
    runtime.apply_esphome = apply
    # Persist the matching configured provider without using candidate handoff.
    document = repository.load().to_dict(); document["esphome"] = {"enabled": True, "devices": [provider.configuration]}
    repository.save(RuntimeConfig.from_dict(document, base_dir=repository.active_path.parent))
    secrets.set_secret(provider.configuration["encryption_key_ref"], base64.b64encode(b"x" * 32).decode())
    return runtime, service, provider, client, repository, secrets


def test_esphome_lifecycle_device_disable_updates_persistence_and_context(esphome_lifecycle_integration):
    async def exercise():
        runtime, service, provider, client, repository, secrets = esphome_lifecycle_integration
        await runtime.core.start()
        while client.states is None: await asyncio.sleep(.001)
        client.states(SimpleNamespace(key=1, state=21.0))
        while not service.get_physical_context()["external_observations"]: await asyncio.sleep(.001)
        import hashlib, json
        revision = hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
        result = service.esphome_device_action({"provider_id": provider.provider_id, "action": "disable", "revision": revision})
        assert result["applied"]
        assert repository.load().to_dict()["esphome"]["devices"][0]["enabled"] is False
        assert service.get_physical_context()["external_observations"] == []
        assert secrets.has_secret(provider.configuration["encryption_key_ref"])
        await runtime.core.stop()
        assert client.disconnected
    asyncio.run(exercise())


def test_removing_esphome_device_retires_its_mapping_assignments(esphome_lifecycle_integration):
    import hashlib, json
    _runtime, service, provider, _client, repository, _secrets = esphome_lifecycle_integration
    document = repository.load().to_dict()
    document["physical_context"] = {"locations": [{"id": "study", "name": "Study"}], "source_locations": [
        {"provider_id": provider.provider_id, "source_key": "temperature", "location_id": "study"},
        {"provider_id": "mqtt-room", "source_key": "temperature", "location_id": "study"}]}
    repository.save(RuntimeConfig.from_dict(document, base_dir=repository.active_path.parent))
    revision = hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
    service.esphome_device_action({"provider_id": provider.provider_id, "action": "remove", "revision": revision})
    saved = RuntimeConfig.from_file(repository.active_path).to_dict()
    assert saved["esphome"]["devices"] == []
    assert saved["physical_context"]["source_locations"] == document["physical_context"]["source_locations"][1:]


def test_esphome_mapping_revocation_isolated_and_reapproval_fences_obsolete_observations(esphome_lifecycle_integration):
    async def exercise():
        runtime, service, provider, client, repository, _ = esphome_lifecycle_integration
        spatial = repository.load().to_dict()
        spatial["physical_context"] = {"locations": [{"id": "study", "name": "Study"}],
            "source_locations": [{"provider_id": provider.provider_id, "source_key": "temperature", "location_id": "study"}]}
        repository.save(RuntimeConfig.from_dict(spatial, base_dir=repository.active_path.parent))
        await runtime.core.start()
        while client.states is None: await asyncio.sleep(.001)
        callback = client.states
        callback(SimpleNamespace(key=1, state=21.0)); callback(SimpleNamespace(key=2, state=40.0))
        while len(service.get_physical_context()["external_observations"]) != 2: await asyncio.sleep(.001)
        import hashlib, json
        def revision(): return hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
        result = service.esphome_mapping_action({"provider_id": provider.provider_id, "mapping_id": "temperature",
                                                  "action": "revoke", "revision": revision()})
        assert result["saved"] and result["applied"] and not provider.retired and not client.disconnected and client.states is callback
        assert repository.load().to_dict()["esphome"]["devices"][0]["mappings"][0]["enabled"] is False
        assert repository.load().to_dict()["physical_context"] == spatial["physical_context"]
        assert service.get_physical_context()["locations"] == []
        context = service.get_physical_context()["external_observations"]
        assert len(context) == 1 and context[0]["quantity"] == "humidity_percent" and context[0]["value"] == 40.0
        callback(SimpleNamespace(key=1, state=22.0)); callback(SimpleNamespace(key=2, state=41.0)); await asyncio.sleep(.01)
        context = service.get_physical_context()["external_observations"]
        assert len(context) == 1 and context[0]["value"] == 41.0
        service.esphome_mapping_action({"provider_id": provider.provider_id, "mapping_id": "temperature",
                                        "action": "reapprove", "revision": revision()})
        assert repository.load().to_dict()["physical_context"] == spatial["physical_context"]
        assert len(service.get_physical_context()["external_observations"]) == 1
        callback(SimpleNamespace(key=1, state=23.0))
        while len(service.get_physical_context()["external_observations"]) != 2: await asyncio.sleep(.001)
        temperature = next(item for item in service.get_physical_context()["external_observations"] if item["quantity"] == "temperature_c")
        assert temperature["value"] == 23.0
        assert temperature["location"] == {"id": "study", "name": "Study"}
        await runtime.core.stop()
    asyncio.run(exercise())


def test_esphome_web_authorization_lifecycle_integrates_provider_and_context(esphome_lifecycle_integration):
    async def exercise():
        from robot.web.app import create_app
        runtime, service, provider, client, repository, _ = esphome_lifecycle_integration
        await runtime.core.start()
        while client.states is None: await asyncio.sleep(.001)
        import hashlib, json
        def revision(): return hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
        # Establish the representative unauthorized mapping through the actual
        # service, then exercise every subsequent transition through Web Admin.
        service.esphome_mapping_action({"provider_id": provider.provider_id, "mapping_id": "temperature",
                                        "action": "revoke", "revision": revision()})
        app = create_app(repository.active_path, active_document=repository.load().to_dict(), application_service=service)
        app.testing = True; web = app.test_client()
        def token(page, name): return re.search(r'name="' + name + r'" value="([^"]+)"', page).group(1)
        web.post("/login", data={"csrf_token": token(web.get("/login").get_data(as_text=True), "csrf_token"), "password": "phos"})
        web.post("/password", data={"csrf_token": token(web.get("/password").get_data(as_text=True), "csrf_token"), "current": "phos",
                                     "new": "long password for test", "confirmation": "long password for test"})
        web.post("/login", data={"csrf_token": token(web.get("/login").get_data(as_text=True), "csrf_token"), "password": "long password for test"})
        def action(name, **extra):
            page = web.get("/configuration/esphome").get_data(as_text=True)
            response = web.post("/configuration/esphome/action", data={"csrf_token": token(page, "csrf_token"),
                "revision": token(page, "revision"), "provider_id": provider.provider_id, "mapping_id": "temperature",
                "action": name, **extra})
            assert response.status_code == 302
        action("mapping_approve")
        assert repository.load().to_dict()["esphome"]["devices"][0]["mappings"][0]["enabled"] is True
        assert service.get_physical_context()["external_observations"] == []
        client.states(SimpleNamespace(key=1, state=21.0)); client.states(SimpleNamespace(key=2, state=40.0))
        while len(service.get_physical_context()["external_observations"]) != 2: await asyncio.sleep(.001)
        assert "21.0" in web.get("/configuration/esphome").get_data(as_text=True)
        connection, callback = client.disconnected, client.states
        action("mapping_revoke", confirm="yes")
        context = service.get_physical_context()["external_observations"]
        assert len(context) == 1 and context[0]["quantity"] == "humidity_percent" and not client.disconnected and client.states is callback
        client.states(SimpleNamespace(key=1, state=22.0)); client.states(SimpleNamespace(key=2, state=41.0)); await asyncio.sleep(.01)
        context = service.get_physical_context()["external_observations"]
        assert len(context) == 1 and context[0]["value"] == 41.0
        action("mapping_reapprove")
        assert len(service.get_physical_context()["external_observations"]) == 1
        client.states(SimpleNamespace(key=1, state=23.0))
        while len(service.get_physical_context()["external_observations"]) != 2: await asyncio.sleep(.001)
        assert next(item for item in service.get_physical_context()["external_observations"] if item["quantity"] == "temperature_c")["value"] == 23.0
        await runtime.core.stop()
    asyncio.run(exercise())


def test_esphome_mapping_revocation_stays_fail_closed_when_runtime_application_fails(esphome_lifecycle_integration):
    async def exercise():
        runtime, service, provider, client, repository, _ = esphome_lifecycle_integration
        await runtime.core.start()
        while client.states is None: await asyncio.sleep(.001)
        client.states(SimpleNamespace(key=1, state=21.0))
        while not service.get_physical_context()["external_observations"]: await asyncio.sleep(.001)
        import hashlib, json
        revision = hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
        runtime.apply_esphome = lambda _config: {"ok": False, "errors": {"runtime": "failed"}}
        with pytest.raises(ApplicationError, match="could not be applied"):
            service.esphome_mapping_action({"provider_id": provider.provider_id, "mapping_id": "temperature",
                                            "action": "revoke", "revision": revision})
        assert repository.load().to_dict()["esphome"]["devices"][0]["mappings"][0]["enabled"] is False
        assert service.get_physical_context()["external_observations"] == []
        client.states(SimpleNamespace(key=1, state=22.0)); await asyncio.sleep(.01)
        assert service.get_physical_context()["external_observations"] == []
        revision = hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
        with pytest.raises(ApplicationError, match="could not be applied"):
            service.esphome_mapping_action({"provider_id": provider.provider_id, "mapping_id": "temperature",
                                            "action": "reapprove", "revision": revision})
        client.states(SimpleNamespace(key=1, state=23.0)); await asyncio.sleep(.01)
        assert service.get_physical_context()["external_observations"] == []
        await runtime.core.stop()
    asyncio.run(exercise())


def test_esphome_mapping_options_are_canonical_serializable_and_detached():
    from robot.esphome_config import _BINARY
    from robot.physical import MEASUREMENT_UNITS
    import json
    options = PhosApplicationService(Runtime()).esphome_mapping_options()
    assert options["numeric"] == MEASUREMENT_UNITS
    assert options["binary"] == {quantity: sorted(values) for quantity, values in _BINARY.items()}
    json.dumps(options)
    options["numeric"].clear(); options["binary"].clear()
    assert MEASUREMENT_UNITS and _BINARY


def test_esphome_runtime_keeps_connection_for_authorization_only_mapping_changes():
    from robot.runtime import _esphome_authorization_only
    current = {"id": "node", "host": "192.0.2.8", "mappings": [
        {"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor", "quantity": "temperature_c", "enabled": True}]}
    assert _esphome_authorization_only(current, {**current, "mappings": [dict(current["mappings"][0], enabled=False)]})
    assert not _esphome_authorization_only(current, {**current, "mappings": [dict(current["mappings"][0], quantity="humidity_percent")]})


@pytest.mark.parametrize("action,edit", [("disable", None), ("remove", None),
                                          ("edit", {"display_name": "Moved", "host": "192.0.2.9", "port": 6053})])
def test_esphome_device_action_is_fail_closed_on_reconciliation_failure(esphome_lifecycle_integration, action, edit):
    async def exercise():
        runtime, service, provider, client, repository, secrets = esphome_lifecycle_integration
        await runtime.core.start()
        while client.states is None: await asyncio.sleep(.001)
        callback = client.states; callback(SimpleNamespace(key=1, state=21.0))
        while not service.get_physical_context()["external_observations"]: await asyncio.sleep(.001)
        import hashlib, json
        revision = hashlib.sha256(json.dumps(repository.load().to_dict(), sort_keys=True).encode()).hexdigest()
        runtime.apply_esphome = lambda _config: {"ok": False, "errors": {"runtime": "failed"}}
        request = {"provider_id": provider.provider_id, "action": action, "revision": revision}
        if edit: request["device"] = edit
        with pytest.raises(ApplicationError, match="could not be applied"):
            service.esphome_device_action(request)
        devices = repository.load().to_dict()["esphome"]["devices"]
        if action == "remove": assert devices == []
        elif action == "disable": assert devices[0]["enabled"] is False
        else: assert devices[0]["host"] == "192.0.2.9" and devices[0]["mappings"][0]["enabled"] is False
        assert service.get_physical_context()["external_observations"] == []
        callback(SimpleNamespace(key=1, state=22.0)); await asyncio.sleep(.01)
        assert service.get_physical_context()["external_observations"] == []
        assert secrets.has_secret(provider.configuration["encryption_key_ref"])
        assert not provider.retired
        await runtime.core.stop()
    asyncio.run(exercise())


class RecoveryRuntime(Runtime):
    def __init__(self, *, available=True):
        super().__init__()
        self.available = available
        self.shown = []
        self.cleared = 0

    def admin_overlay_available(self):
        return self.available

    def show_recovery_code(self, code, expires_at):
        self.shown.append((code, expires_at))

    def clear_admin_overlay(self):
        self.cleared += 1


def test_esphome_discovery_admin_contract_exposes_candidates_and_queues_mdns_action(monkeypatch):
    runtime = Runtime()
    runtime._loop = object()
    service = PhosApplicationService(runtime)
    queued = []

    def schedule(coroutine, loop):
        queued.append(loop)
        coroutine.close()

    monkeypatch.setattr("robot.services.application.asyncio.run_coroutine_threadsafe", schedule)
    assert service.esphome_candidates() == {
        "session": {
            "state": "idle",
            "error": None,
            "services_seen": 0,
            "services_resolved": 0,
            "candidates_registered": 0,
            "resolution_failures": 0,
            "rejected": 0,
        },
        "candidates": [],
    }
    candidate = service.esphome_discovery_action({"action": "manual", "host": "192.0.2.8", "port": 6053})
    assert candidate["status"] == "pending_review"
    service.esphome_discovery_action({"action": "mdns_start", "timeout_seconds": 1})
    service.esphome_discovery_action({"action": "mdns_stop"})
    assert queued == [runtime._loop, runtime._loop]
    with pytest.raises(ApplicationError, match="timeout"):
        service.esphome_discovery_action({"action": "mdns_start", "timeout_seconds": 31})


def test_esphome_candidate_proposal_is_detached_and_has_no_runtime_side_effects():
    service = PhosApplicationService(Runtime())
    candidate = service.esphome_discovery_action({"action": "manual", "host": "192.0.2.8", "port": 6053,
                                                   "display_name": "Kitchen", "device_id": "aa:bb"})
    proposal = service.esphome_candidate_proposal({"candidate_id": candidate["candidate_id"]})
    assert proposal["candidate_id"] == candidate["candidate_id"]
    assert proposal["advertised_identity"] == "aa:bb"
    assert proposal["device"]["host"] == "192.0.2.8"
    assert proposal["device"]["enabled"] is False and proposal["device"]["mappings"] == []
    assert not hasattr(service._runtime, "_esphome_providers")


def test_esphome_connection_test_uses_transient_key_without_provider_or_observation():
    class Client:
        async def connect(self, *, login):
            assert login
        async def device_info(self):
            return SimpleNamespace(name="node", mac_address="aa:bb")
        async def list_entities_services(self):
            return []
        async def disconnect(self):
            self.closed = True

    runtime = Runtime()
    runtime._esphome_diagnostic_client_factory = lambda *_: Client()
    service = PhosApplicationService(runtime)
    candidate = service.esphome_discovery_action({"action": "manual", "host": "192.0.2.8", "port": 6053})
    proposal = service.esphome_candidate_proposal({"candidate_id": candidate["candidate_id"]})
    result = service.esphome_test_connection({"device": proposal["device"],
                                              "encryption_key": base64.b64encode(b"x" * 32).decode(),
                                              "advertised_identity": "aa:bb"})
    assert result["ok"] and result["identity"]["matches_advertised"] is True
    assert not hasattr(runtime, "_esphome_providers")


def test_application_shutdown_closes_owned_mdns_session():
    async def exercise():
        service = PhosApplicationService(Runtime())
        closed = []

        async def factory(_):
            async def cancel():
                closed.append(True)
            return SimpleNamespace(async_cancel=cancel)

        await service._esphome_mdns.start(factory)
        await asyncio.sleep(.01)
        await service.aclose()
        assert closed == [True]

    asyncio.run(exercise())


def test_status_has_semantic_environment_and_health():
    service = PhosApplicationService(Runtime())
    status = service.status()
    assert status["environment"]["status"] == "available"
    assert status["health"]["subsystems"]["ens160"]["state"] == "warming_up"
    assert status["health"]["subsystems"]["imu"]["state"] == "unavailable"


def test_health_uses_canonical_imu_sensor_snapshot_key():
    runtime = Runtime()
    runtime.sensor_status = lambda: {
        "environmental": {"status": "available", "available": True,
                          "available_measurements": ["temperature_c", "pressure_hpa"],
                          "measurements": {"temperature_c": 24.74, "pressure_hpa": 994.2103}},
        "aht21": {"status": "available", "available": True,
                  "measurements": {"temperature_c": 23.5, "humidity_percent": 51.0}},
        "ens160": {"status": "starting", "available": False,
                   "measurements": {"eco2_ppm": 500, "tvoc_ppb": 12, "aqi_uba": 2},
                   "measurement_usable": {"eco2_ppm": False, "tvoc_ppb": False, "aqi_uba": False}},
        "imu": {"sensor_type": "mpu6050", "status": "available", "available": True,
                "motion_state": "still", "measurements": {
                    "acceleration_x_m_s2": 0.0, "acceleration_y_m_s2": 0.0, "acceleration_z_m_s2": 9.8,
                    "angular_velocity_x_deg_s": 0.0, "angular_velocity_y_deg_s": 0.0, "angular_velocity_z_deg_s": 0.0}},
    }
    service = PhosApplicationService(runtime)
    status = service.status()
    assert status["sensors"]["imu"]["available"]
    assert status["health"]["subsystems"]["imu"] == {"state": "ok", "detail": "available"}
    assert not status["sensors"]["ens160"]["measurement_usable"]["eco2_ppm"]


def test_physical_context_uses_existing_application_read_models():
    context = PhosApplicationService(Runtime()).get_physical_context()
    assert context["robot"] == {"state": "idle"}
    assert context["environment"]["temperature_c"] == 21.5
    assert context["air_quality"]["status"] == "warming_up"
    assert context["motion"]["status"] == "unavailable"
    assert context["presence"]["state"] == "no_one"
    assert context["attention"]["state"] == "idle"
    assert context["observed_expression"]["available"] is False


def test_physical_assessment_reuses_runtime_history_without_polling_or_mutation():
    runtime = Runtime()
    service = PhosApplicationService(runtime)
    before = runtime._temporal_history.query_measurements("temperature_c")
    assessment = service.get_physical_assessment()
    assert assessment["assessment_version"] == "pci-01a"
    assert assessment["metrics"]["temperature_c"]["reason"] == "no_retained_samples"
    assert runtime._temporal_history.query_measurements("temperature_c") == before


def test_semantic_presence_transitions_are_recorded_once_without_identity():
    runtime = Runtime(); service = PhosApplicationService(runtime)
    async def publish():
        await runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "person_present", "people_count": 1,
                                                                    "primary_candidate_id": "face-secret"}))
        await runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "no_one", "people_count": 0}))
    asyncio.run(publish())
    records = service.list_physical_transitions(event_type="presence_changed")["transitions"]
    assert [record["current"] for record in records] == ["person_present", "no_one"]
    assert "face-secret" not in repr(records)
    assert service._temporal_history is runtime._temporal_history


def test_one_canonical_service_records_presence_availability_and_health_transitions_once():
    runtime = Runtime()
    service = PhosApplicationService(runtime)
    clock = [0.0]
    timestamps = iter(("2026-01-01T00:00:00+00:00", "2026-01-01T00:01:01+00:00",
                       "2026-01-01T00:02:02+00:00", "2026-01-01T00:03:03+00:00",
                       "2026-01-01T00:04:04+00:00"))
    history = TemporalHistoryService(clock=lambda: clock[0], utc_now=lambda: next(timestamps))
    runtime._temporal_history = service._temporal_history = history

    baseline = {
        "robot": {"running": True, "state": "idle"},
        "environment": {"status": "available", "available": True},
        "motion": {"status": "available", "available": True},
        "sensors": {"environmental": {"status": "available", "available": True},
                    "ens160": {"status": "available", "available": True},
                    "imu": {"status": "available", "available": True}},
        "observed_expression": {"available": False},
        "voice": {"enabled": False, "last_error": None},
        "speech": {"tts": {"available": False}}, "semantic_led": {"available": False},
    }
    unavailable_air = {**baseline, "sensors": {**baseline["sensors"],
                                                  "ens160": {"status": "unavailable", "available": False}}}

    async def publish():
        await runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "person_present", "people_count": 1,
                                                                    "primary_candidate_id": "face-secret"}))
        clock[0] = 61
        await runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "no_one", "people_count": 0}))
        clock[0] = 122
        await runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "person_present", "people_count": 1}))

    asyncio.run(publish())
    clock[0] = 183
    service._observe_semantic_system_state(baseline)
    clock[0] = 244
    service._observe_semantic_system_state(unavailable_air)

    presence = history.list_transitions(event_type="presence_changed")["transitions"]
    assert [(item["previous"], item["current"]) for item in presence] == [
        (None, "person_present"), ("person_present", "no_one"), ("no_one", "person_present")]
    assert len({item["observed_at"] for item in presence}) == 3
    assert "face-secret" not in repr(presence)
    assert len(history.list_transitions(event_type="air_quality_availability_changed")["transitions"]) == 1
    assert len(history.list_transitions(event_type="system_health_changed")["transitions"]) == 1


def test_application_service_shutdown_detaches_observers_before_the_next_startup():
    runtime = Runtime()
    stopped = PhosApplicationService(runtime)
    stopped.close()
    first_start = PhosApplicationService(runtime)

    async def publish_present():
        await runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "person_present", "people_count": 1}))

    asyncio.run(publish_present())
    first_start.close()
    second_start = PhosApplicationService(runtime)

    async def publish_absent():
        await runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "no_one", "people_count": 0}))

    asyncio.run(publish_absent())
    records = second_start.list_physical_transitions(event_type="presence_changed")["transitions"]
    assert [record["current"] for record in records] == ["person_present", "no_one"]
    second_start.close()


def test_history_recording_failure_does_not_break_semantic_transition(monkeypatch):
    runtime = Runtime(); service = PhosApplicationService(runtime)
    monkeypatch.setattr(service._temporal_history, "record_semantic_event", lambda _event: (_ for _ in ()).throw(RuntimeError("history")))
    asyncio.run(runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "person_present", "people_count": 1})))
    assert service.presence()["state"] == "no_one"  # history observer did not mutate runtime state


def test_recovery_code_is_shown_only_locally_and_never_returned():
    runtime = RecoveryRuntime()
    service = PhosApplicationService(runtime)
    service._admin_recovery.token = lambda: "483921"

    result = service.request_admin_password_recovery()

    assert result == {"status": "requested"}
    assert runtime.shown and runtime.shown[0][0] == "483921"
    assert "483921" not in repr(result)


def test_recovery_does_not_activate_when_the_display_is_unavailable():
    service = PhosApplicationService(RecoveryRuntime(available=False))

    with pytest.raises(ApplicationError, match="Recovery display is unavailable") as error:
        service.request_admin_password_recovery()

    assert error.value.code == "service_unavailable"
    assert service._admin_recovery.code is None


def test_admin_network_and_overlay_use_the_runtime_boundary():
    class AdminRuntime(Runtime):
        def __init__(self): super().__init__(); self.shown = 0
        def admin_network_info(self):
            return {"hostname": "phos", "ip_address": "192.168.1.42", "interface": "wlan0",
                    "port": 8080, "admin_url": "http://192.168.1.42:8080/", "status": "connected"}
        def show_admin_access_overlay(self): self.shown += 1

    runtime = AdminRuntime()
    service = PhosApplicationService(runtime)

    assert service.get_admin_network_info()["admin_url"] == "http://192.168.1.42:8080/"
    assert service.show_admin_access_overlay() == {"status": "shown"}
    assert runtime.shown == 1


def test_background_uploads_are_a_directory_backed_collection(tmp_path):
    class Repository:
        def __init__(self, config): self.config = config
        def load(self): return self.config

    class BackgroundRuntime:
        def application_status(self): return {"backgrounds": {}}

    config = RuntimeConfig.from_dict(load_document(), base_dir=tmp_path)
    lifecycle = SimpleNamespace(config_repository=Repository(config), path=tmp_path / "phos.yaml")
    service = object.__new__(PhosApplicationService)
    service._runtime, service._lifecycle = BackgroundRuntime(), lifecycle

    for name in ("a.png", "b.png", "c.png"):
        assert service.upload_background({"name": name, "content": _PNG})["name"] == name
    assert [asset["name"] for asset in service.background_assets()] == ["a.png", "b.png", "c.png"]

    # Deletion leaves other directory entries intact, and a later upload does
    # not reuse or overwrite an unrelated name.
    assert service.delete_background("b.png")["name"] == "b.png"
    assert [asset["name"] for asset in service.background_assets()] == ["a.png", "c.png"]
    service.upload_background({"name": "later.png", "content": _PNG})
    assert [asset["name"] for asset in service.background_assets()] == ["a.png", "c.png", "later.png"]
    with pytest.raises(ApplicationError, match="already exists"):
        service.upload_background({"name": "a.png", "content": _PNG})


def test_interaction_response_speech_awaits_the_runtime_speech_path(caplog):
    caplog.set_level(logging.INFO)
    runtime = Runtime()
    spoken = []

    async def speak(text):
        spoken.append(text)

    runtime.speak = speak
    runtime.application_status = lambda: {"speech": {"tts": {"active_provider": "local"}}}
    result = asyncio.run(PhosApplicationService(runtime).speak_interaction_response(
        " Temperatura 24 °C ", "it", intent="get_temperature"))

    assert spoken == ["Temperatura ventiquattro gradi Celsius"]
    assert result == {"status": "completed", "language": "it"}
    assert "response speech started intent=get_temperature language=it provider=local" in caplog.text


def test_cartesia_tts_configuration_failures_have_safe_semantic_reasons():
    reason = PhosApplicationService._speech_configuration_reason
    assert reason("tts", "cartesia", RuntimeError("Cartesia credential is not configured.")) == "cartesia_credential_missing"
    assert reason("tts", "cartesia", RuntimeError("Cartesia voice ID is required.")) == "cartesia_voice_id_missing"
    assert reason("tts", "cartesia", RuntimeError("Cartesia client could not be initialized.")) == "cartesia_client_initialization_failed"
    assert reason("tts", "cartesia", RuntimeError("untrusted detail")) == "cartesia_invalid_configuration"


def test_live_audio_output_switch_uses_pipewire_candidate_and_keeps_old_backend_on_failure(tmp_path, monkeypatch):
    class Repository:
        def __init__(self, config): self.config = config
        def load(self): return self.config
        def save(self, config): self.config = config

    class AudioRuntime:
        def __init__(self): self._secrets_service = None; self.output = object(); self.config = None
        def replace_audio_output(self, output, *, config=None): self.output, self.config = output, config

    config = RuntimeConfig.from_dict(load_document(), base_dir=tmp_path)
    lifecycle = SimpleNamespace(config_repository=Repository(config), path=tmp_path / "phos.yaml")
    runtime = AudioRuntime()
    service = object.__new__(PhosApplicationService)
    service._runtime, service._lifecycle = runtime, lifecycle
    monkeypatch.setattr("robot.voice.tts.shutil.which", lambda command: "/usr/bin/pw-play" if command == "pw-play" else None)

    result = service.configure_audio_output({**config.to_dict()["tts"]["audio_output"], "player": "pipewire"})
    assert result == {"configured_provider": "pipewire", "active_provider": "pipewire", "enabled": True, "available": True}
    assert runtime.output.name == "pipewire"
    assert runtime.config.tts_audio_output_player == "pipewire"

    previous = runtime.output
    monkeypatch.setattr("robot.voice.tts.shutil.which", lambda command: None)
    with pytest.raises(ApplicationError, match="Could not activate"):
        service.configure_audio_output({**lifecycle.config_repository.load().to_dict()["tts"]["audio_output"], "player": "pipewire"})
    assert runtime.output is previous


def test_status_reads_the_runtime_observed_expression_instance():
    runtime = Runtime()
    observation = ObservedExpression(True, "happy", 1.0, "local", "FER+", 42.0)
    runtime._vision_pipeline = SimpleNamespace(observed_expression=observation)
    service = PhosApplicationService(runtime)

    assert service.observed_expression() == observation.document()
    assert service.status()["observed_expression"] == observation.document()
    assert service.status()["expression_reaction"]["active"] is False


def test_fresh_observed_expression_event_is_forwarded_to_remote_subscribers():
    runtime = Runtime()
    observation = ObservedExpression(True, "happy", 1.0, "local", "FER+", 42.0)
    runtime._vision_pipeline = SimpleNamespace(observed_expression=observation)
    service = PhosApplicationService(runtime)
    received = []
    service.subscribe(received.append)

    asyncio.run(runtime.core.events.publish(Event(OBSERVED_EXPRESSION_CHANGED, observation.document())))

    assert received[-1]["type"] == "observed_expression_changed"
    assert received[-1]["payload"] == observation.document()


def test_remote_snapshot_bridge_emits_canonical_sensor_updates():
    sensors = {"environmental": {"available": True, "measurements": {"temperature_c": 24.85}},
               "ens160": {"available": True, "measurements": {"eco2_ppm": 400, "tvoc_ppb": 0}}}
    class Lifecycle:
        def execute(self, operation, payload=None):
            assert operation == "application.status"
            return {"ok": True, "result": {"robot": {}, "visual": {}, "environment": sensors["environmental"],
                    "sensors": sensors, "motion": {}, "health": {}, "overlay": {}, "presence": {},
                    "attention": {}, "observed_expression": {}, "expression_reaction": {}, "voice": {}}}
    service = RemoteApplicationService(Lifecycle())
    events = []
    service.subscribe(events.append)
    service.emit_snapshot_changes()
    sensor_event = next(event for event in events if event["type"] == "sensors_changed")
    assert sensor_event["payload"] == sensors


def test_visual_source_rejects_hardware_command_and_events_are_deduplicated():
    service = PhosApplicationService(Runtime())
    events = []
    service.subscribe(events.append)
    service.set_visual_source("environment")
    service.set_visual_source("environment")
    assert [event["type"] for event in events] == ["visual_state_changed"]
    try:
        service.set_visual_source("gpio18")
    except Exception as error:
        assert error.code == "invalid_visual_source"
    else:
        raise AssertionError("hardware command was accepted")


def test_capabilities_are_derived_from_canonical_semantic_enums():
    service = PhosApplicationService(Runtime())
    capabilities = service.capabilities()
    observable = capabilities["observable_states"]
    assert observable["robot_state"] == [item.value for item in RobotState]
    assert observable["motion_state"] == [item.value for item in MotionState]
    assert observable["environmental_state"] == [item.value for item in EnvironmentalState]
    assert observable["environmental_overlays"]["temperature"] == ["none", "cold", "warm"]
    assert observable["environmental_overlays"]["air_quality"] == ["none", "warning", "bad"]
    for name, definition in COMMANDS.items():
        expected = {
            "method": definition.method, "endpoint": definition.endpoint,
            "field": definition.field, "allowed_values": definition.allowed_values,
        }
        if name == "set_robot_state":
            expected["transitions"] = {
                "idle": ["listening", "speaking", "sleeping"], "listening": ["idle", "thinking", "sleeping"],
                "thinking": ["idle", "speaking"], "speaking": ["idle", "listening"], "sleeping": ["idle"],
            }
        assert capabilities["commands"][name] == expected
    assert "error" not in capabilities["commands"]["set_robot_state"]["allowed_values"]


def test_command_validation_capabilities_and_openapi_enums_stay_synchronized():
    capabilities = PhosApplicationService(Runtime()).capabilities()
    spec = load_spec()
    command_schemas = spec["components"]["schemas"]["Capabilities"]["properties"]["commands"]["properties"]
    for name, definition in COMMANDS.items():
        capability_schema = _resolve(spec, command_schemas[name]["$ref"])
        capability_values = capability_schema["properties"]["allowed_values"]["items"]["enum"]
        request_schema = spec["paths"][definition.endpoint][definition.method.lower()]["requestBody"]["content"]["application/json"]["schema"]
        request_schema = _resolve(spec, request_schema["$ref"]) if "$ref" in request_schema else request_schema
        request_values = request_schema["properties"][definition.field]
        request_values = _resolve(spec, request_values["$ref"]) if "$ref" in request_values else request_values
        assert definition.allowed_values == capabilities["commands"][name]["allowed_values"]
        assert definition.allowed_values == capability_values == request_values["enum"]


def test_runtime_only_or_unmapped_values_are_not_accepted_as_writable_commands():
    service = PhosApplicationService(Runtime())
    for command, value, code in ((service.set_state, "error", "unsupported_state_command"),
                                 (service.set_expression, "worried", "unsupported_expression_command")):
        try:
            command(value)
        except Exception as error:
            assert error.code == code
        else:
            raise AssertionError(f"{value} was accepted despite not being writable")


def test_invalid_robot_transition_becomes_a_structured_application_error(monkeypatch):
    import robot.services.application as application
    runtime = Runtime()
    runtime._loop = object()
    service = PhosApplicationService(runtime)

    class Rejected:
        def result(self, timeout):
            from robot.core.state import InvalidStateTransition
            raise InvalidStateTransition("Cannot transition from idle to thinking.")

    def reject(coroutine, loop):
        coroutine.close()
        return Rejected()

    monkeypatch.setattr(application.asyncio, "run_coroutine_threadsafe", reject)
    try:
        service.set_state("thinking")
    except Exception as error:
        assert error.code == "invalid_state_transition"
        assert error.status == 409
        assert error.details == {"current": "idle", "target": "thinking"}
    else:
        raise AssertionError("invalid state transition was accepted")


def test_state_command_acknowledges_commit_without_waiting_for_slow_downstream_event():
    runtime = Runtime()
    loop = asyncio.new_event_loop()
    runtime._loop = loop
    event_started = threading.Event()

    async def slow_observer(_event):
        event_started.set()
        await asyncio.sleep(.25)

    runtime.core.events.subscribe("core.state_changed", slow_observer)
    thread = threading.Thread(target=loop.run_forever)
    thread.start()
    try:
        started = time.monotonic()
        result = PhosApplicationService(runtime).set_state("listening")
        assert result["state"] == "listening"
        assert runtime.core.state is RobotState.LISTENING
        assert time.monotonic() - started < .15
        assert event_started.wait(.1)
        # A repeated request for an already committed target is safe and does
        # not enqueue another transition/event side effect.
        assert PhosApplicationService(runtime).set_state("listening")["state"] == "listening"
        time.sleep(.30)
    finally:
        loop.call_soon_threadsafe(loop.stop)
        thread.join(timeout=1)
        loop.close()


def test_timed_out_queued_state_command_is_cancelled_before_it_can_apply(monkeypatch):
    import robot.services.application as application
    runtime = Runtime()
    runtime._loop = object()
    service = PhosApplicationService(runtime)

    class Queued:
        cancelled = False
        def result(self, timeout): raise TimeoutError()
        def cancel(self):
            self.cancelled = True
            return True

    queued = Queued()

    def submit(coroutine, _loop):
        coroutine.close()
        return queued

    monkeypatch.setattr(application.asyncio, "run_coroutine_threadsafe", submit)
    with pytest.raises(ApplicationError) as error:
        service.set_state("listening")
    assert error.value.code == "runtime_unavailable"
    assert queued.cancelled is True
    assert runtime.core.state is RobotState.IDLE


def test_robot_state_model_and_capabilities_share_canonical_transition_graph():
    service = PhosApplicationService(Runtime())
    state = service.robot_state()
    command = service.capabilities()["commands"]["set_robot_state"]
    assert state == {"state": "idle", "current": "idle", "running": False,
                     "writable": ["idle", "listening", "thinking", "speaking", "sleeping"],
                     "allowed_next": ["listening", "speaking", "sleeping"]}
    assert command["transitions"][state["current"]] == state["allowed_next"]


def test_every_exported_transition_is_accepted_and_other_writable_targets_rejected():
    graph = transition_graph()
    for source, targets in graph.items():
        for target in targets:
            assert RobotStateMachine(RobotState(source)).transition_to(RobotState(target)).current.value == target
        for target in writable_states():
            if target.value == source or target.value in targets:
                continue
            try:
                RobotStateMachine(RobotState(source)).transition_to(target)
            except InvalidStateTransition:
                pass
            else:
                raise AssertionError(f"{source} -> {target.value} was missing from the exported graph")


def test_manual_expression_is_behavior_owned_persistent_intent_not_a_renderer_mutation():
    now = [0.0]
    runtime = Runtime()
    runtime._behavior_engine = BehaviorEngine(runtime.core.events, clock=lambda: now[0])
    service = PhosApplicationService(runtime)
    applied = service.set_expression("curious")
    assert applied["manual_override"]["expression"] == "curious"
    assert service.visual_state()["expression"] == "curious"
    # The override outlives ordinary environmental/source arbitration and the
    # previous 30-second deadline; only another explicit command replaces it.
    runtime._behavior_engine.configure_base_visual_source("manual")
    assert service.visual_state()["expression"] == "curious"
    now[0] = 31.0
    assert service.visual_state()["expression"] == "curious"
    service.set_expression("neutral")
    assert service.visual_state()["expression"] == "neutral"


def test_phase_one_manual_expressions_are_writable_without_changing_robot_state():
    now = [0.0]
    runtime = Runtime()
    runtime._behavior_engine = BehaviorEngine(runtime.core.events, clock=lambda: now[0])
    service = PhosApplicationService(runtime)
    for expression in ("sad", "angry", "focused", "tired"):
        applied = service.set_expression(expression)
        assert applied["expression"] == expression
        assert applied["visual"]["expression"] == expression
        assert runtime._behavior_engine.robot_state is RobotState.IDLE


def test_phase_two_manual_expressions_are_writable_without_changing_robot_state():
    runtime = Runtime()
    runtime._behavior_engine = BehaviorEngine(runtime.core.events)
    service = PhosApplicationService(runtime)
    for expression in ("confused", "scared", "skeptical", "tired"):
        assert service.set_expression(expression)["expression"] == expression
        assert runtime._behavior_engine.robot_state is RobotState.IDLE


def test_manual_sad_and_tired_survive_time_and_robot_state_reconstruction():
    now = [0.0]
    runtime = Runtime()
    runtime._behavior_engine = BehaviorEngine(runtime.core.events, clock=lambda: now[0])
    service = PhosApplicationService(runtime)

    service.set_expression("sad")
    now[0] = 3600.0
    assert service.visual_state()["expression"] == "sad"
    asyncio.run(runtime._behavior_engine._on_robot_state(Event("core.state_changed", {"current": "thinking"})))
    assert service.visual_state()["expression"] == "sad"

    service.set_expression("tired")
    asyncio.run(runtime._behavior_engine._on_robot_state(Event("core.state_changed", {"current": "speaking"})))
    assert service.visual_state()["expression"] == "tired"
    service.set_expression("neutral")
    assert service.visual_state()["expression"] == "neutral"


def test_overlay_override_arbitrates_independent_channels_and_restores_current_environment():
    runtime = Runtime()
    service = PhosApplicationService(runtime)
    from robot.ui import AmbientOverlayState
    runtime._behavior_engine._overlay_arbiter.set_environmental(AmbientOverlayState("warm", "warning"))
    assert service.overlay()["resolved"] == {"temperature": "warm", "air_quality": "warning"}
    applied = service.set_overlay({"temperature": "cold", "duration_ms": 1000})
    assert applied["override"]["active"] is True
    assert applied["resolved"] == {"temperature": "cold", "air_quality": "warning"}
    runtime._behavior_engine._overlay_arbiter.set_environmental(AmbientOverlayState("none", "bad"))
    assert service.clear_overlay()["resolved"] == {"temperature": "none", "air_quality": "bad"}


def test_overlay_expiry_resolves_against_current_environment_not_cached_intent():
    from robot.core.overlay import OverlayArbiter
    from robot.ui import AmbientOverlayState
    now = [0.0]
    arbiter = OverlayArbiter(clock=lambda: now[0])
    arbiter.set_environmental(AmbientOverlayState("warm", "none"))
    arbiter.set_override(temperature="cold", duration_ms=1000)
    arbiter.set_environmental(AmbientOverlayState("none", "warning"))
    now[0] = 1.0
    assert arbiter.resolved() == AmbientOverlayState("none", "warning")


def test_semantic_events_are_transport_neutral_transitions_without_raw_measurements():
    runtime = Runtime()
    service = PhosApplicationService(runtime)
    received = []
    service.subscribe_semantic_events(lambda event: received.append(event.document()))

    async def exercise():
        await runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "person_present", "people_count": 1}))
        await runtime.core.events.publish(Event(PRESENCE_CHANGED, {"state": "person_present", "people_count": 1, "confidence": .93}))
        await runtime.core.events.publish(Event(IMU_MOTION_STATE, {"state": "moving", "intensity": "medium"}))
        await runtime.core.events.publish(Event(ENVIRONMENTAL_STATE_CHANGED, {
            "state": "warm", "reason": "temperature above warm threshold",
            "temperature_overlay": "warm", "air_quality_overlay": "none"}))
        await runtime.core.events.publish(Event(OBSERVED_EXPRESSION_CHANGED, {
            "available": True, "label": "happy", "confidence": .8, "provider": "local"}))

    asyncio.run(exercise())

    assert [event["type"] for event in received] == [
        "presence_changed", "motion_state_changed", "environment_condition_changed",
        "air_quality_condition_changed", "observed_expression_changed",
    ]
    assert all(set(event) == {"type", "timestamp", "source", "payload"} for event in received)
    assert received[0]["payload"] == {"current": "person_present", "people_count": 1}
    assert received[2]["payload"]["current"] == "warm"
    assert "confidence" not in received[-1]["payload"]["current"]
    assert "provider" not in received[-1]["payload"]["current"]


def test_sensor_availability_statuses_establish_a_baseline_then_emit_only_transitions():
    runtime = Runtime()
    service = PhosApplicationService(runtime)
    received = []
    service.subscribe_semantic_events(lambda event: received.append(event.document()))

    def status(environment="available", air="available", motion="available"):
        return {"robot": {"running": True, "state": "idle"},
                "environment": {"available": environment == "available", "status": environment},
                "motion": {"available": motion == "available", "status": motion},
                "sensors": {"environmental": {"status": environment, "available": environment == "available"},
                            "ens160": {"status": air, "available": air == "available"},
                            "imu": {"status": motion, "available": motion == "available"}},
                "observed_expression": {"available": False}, "voice": {"enabled": False, "last_error": None},
                "speech": {"tts": {"available": False}}, "semantic_led": {"available": False}}

    service._observe_semantic_system_state(status())
    assert not [event for event in received if event["type"].endswith("availability_changed")]
    service._observe_semantic_system_state(status(environment="stale", air="stale", motion="stale"))
    transitions = [event for event in received if event["type"].endswith("availability_changed")]
    assert {(event["type"], event["payload"]["previous"], event["payload"]["current"]) for event in transitions} == {
        ("environment_availability_changed", "available", "stale"),
        ("air_quality_availability_changed", "available", "stale"),
        ("motion_availability_changed", "available", "stale"),
    }
    service._observe_semantic_system_state(status(environment="stale", air="stale", motion="stale"))
    assert len([event for event in received if event["type"].endswith("availability_changed")]) == 3
    service._observe_semantic_system_state(status(environment="available", air="available", motion="available"))
    assert len([event for event in received if event["type"].endswith("availability_changed")]) == 6


def test_capability_and_system_health_events_reuse_agent_status_semantics_without_startup_burst():
    service = PhosApplicationService(Runtime())
    received = []
    service.subscribe_semantic_events(lambda event: received.append(event.document()))
    baseline = {
        "robot": {"running": True, "state": "idle"},
        "environment": {"status": "available", "available": True},
        "motion": {"status": "available", "available": True},
            "sensors": {"ens160": {"status": "available", "available": True}},
        "observed_expression": {"available": False, "provider": "not-exposed"},
        "voice": {"enabled": True, "listening": False, "last_error": None},
        "speech": {"tts": {"available": True, "provider": "not-exposed"}},
        "semantic_led": {"available": False},
    }
    changed = {
        **baseline,
        "environment": {"status": "unavailable", "available": False},
        "motion": {"status": "unavailable", "available": False},
            "sensors": {"ens160": {"status": "unavailable", "available": False}},
        "observed_expression": {"available": True, "provider": "not-exposed"},
        "voice": {"enabled": True, "listening": False, "last_error": "not-exposed"},
        "semantic_led": {"available": True},
    }

    service._observe_semantic_system_state(baseline)
    assert received == []
    service._observe_semantic_system_state(changed)

    assert [(event["type"], event["payload"]) for event in received] == [
        ("capability_changed", {"capability": "environment", "previous": True, "current": False}),
        ("capability_changed", {"capability": "air_quality", "previous": True, "current": False}),
        ("capability_changed", {"capability": "motion", "previous": True, "current": False}),
        ("capability_changed", {"capability": "vision", "previous": False, "current": True}),
        ("capability_changed", {"capability": "voice", "previous": True, "current": False}),
        ("capability_changed", {"capability": "signals", "previous": False, "current": True}),
        ("system_health_changed", {
            "previous": {"degraded": False, "reasons": []},
            "current": {"degraded": True, "reasons": [
                "air_quality_unavailable", "environment_unavailable", "motion_unavailable"]},
        }),
        ("air_quality_availability_changed", {"previous": "available", "current": "unavailable"}),
    ]


def test_capability_state_is_not_reemitted_without_a_transition():
    service = PhosApplicationService(Runtime())
    received = []
    service.subscribe_semantic_events(lambda event: received.append(event.document()))
    status = {
        "robot": {"running": True}, "environment": {"available": True},
        "motion": {"available": True}, "sensors": {"ens160": {"available": True}},
        "observed_expression": {"available": False}, "voice": {"enabled": True, "last_error": None},
        "speech": {"tts": {"available": True}}, "semantic_led": {"available": True},
    }

    service._observe_semantic_system_state(status)
    service._observe_semantic_system_state(status)

    assert received == []


def test_overlay_validation_and_capabilities_use_canonical_overlay_enums():
    service = PhosApplicationService(Runtime())
    capabilities = service.capabilities()
    spec = load_spec()
    capability_schema = _resolve(spec, spec["components"]["schemas"]["Capabilities"]["properties"]["commands"]["properties"]["set_overlay"]["$ref"])
    request = spec["components"]["schemas"]["OverlayOverrideRequest"]["properties"]
    for field in ("temperature", "air_quality"):
        values = OVERLAY_COMMANDS["set_overlay"]["fields"][field]["allowed_values"]
        assert capabilities["commands"]["set_overlay"]["fields"][field]["allowed_values"] == values
        assert capability_schema["properties"]["fields"]["properties"][field]["properties"]["allowed_values"]["items"]["enum"] == values
        assert request[field]["enum"] == values
    for value, code in (({"temperature": "hot"}, "invalid_overlay_temperature"),
                        ({"air_quality": "toxic"}, "invalid_overlay_air_quality"),
                        ({"temperature": "warm", "duration_ms": 0}, "invalid_overlay_duration"),
                        ({}, "invalid_overlay")):
        try:
            service.set_overlay(value)
        except Exception as error:
            assert error.code == code
        else:
            raise AssertionError("invalid overlay was accepted")
