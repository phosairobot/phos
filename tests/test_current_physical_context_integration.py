from types import SimpleNamespace

import pytest

from robot.config import ConfigRepository, RuntimeConfig, load_document
from robot.core import Event
from robot.core.behavior_engine import BehaviorEngine
from robot.core.runtime import RobotCore
from robot.physical import ObservationKind, ObservationStatus, PhysicalObservation
from robot.services.application import PhosApplicationService
from robot.services import request_timing


class Runtime:
    def __init__(self, provider, config):
        self.core = RobotCore()
        self._behavior_engine = BehaviorEngine(self.core.events)
        self._mqtt_providers = (provider,)
        self._esphome_providers = ()
        self._simulation_providers = ()
        self._native_provider_id = "native-controller"
        self._config = config

    def sensor_status(self):
        return {"environmental": {"status": "unavailable", "available": False},
                "ens160": {"status": "unavailable", "available": False},
                "imu": {"status": "unavailable", "available": False}}


class Provider:
    provider_id = "mqtt-room"
    def __init__(self):
        self.authorized = True
        self.availability = "online"
        self._generation = 1

    def external_observation_state(self, source_id):
        if not self.authorized:
            return None
        return {"authorized": True, "provider_type": "mqtt", "availability": self.availability,
                "stale_after_seconds": 30}


def test_context_timing_records_internal_stages_without_changing_document(tmp_path):
    repository = ConfigRepository(tmp_path / "phos.yaml")
    repository.save(RuntimeConfig.from_dict(load_document(), base_dir=tmp_path))
    runtime = Runtime(Provider(), repository.load())
    service = PhosApplicationService(runtime, lifecycle=SimpleNamespace(config_repository=repository))
    trace = request_timing.RequestTiming()
    token = request_timing.bind(trace)
    try:
        measured = service.get_physical_context()
    finally:
        request_timing.unbind(token)
    assert measured == service.get_physical_context()
    assert {"configuration_load", "external_source_projection", "native_source_projection",
            "sensor_snapshot", "evidence_fencing", "assessment_calculation"} <= trace._spans.keys()


def test_context_assessments_follow_authorization_and_reassignment(tmp_path, monkeypatch):
    document = load_document()
    document["physical_context"] = {"locations": [{"id": "living", "name": "Living"}, {"id": "study", "name": "Study"}],
                                    "source_locations": [{"provider_id": "mqtt-room", "source_key": "one", "location_id": "living"},
                                                         {"provider_id": "mqtt-room", "source_key": "two", "location_id": "study"}]}
    path = tmp_path / "phos.yaml"
    repository = ConfigRepository(path)
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    provider = Provider()
    runtime = Runtime(provider, repository.load())
    lifecycle = SimpleNamespace(config_repository=repository, path=path)
    service = PhosApplicationService(runtime, lifecycle=lifecycle)

    def observe(source, value):
        observation = PhysicalObservation("mqtt-room", f"mqtt-room/{source}", 1, ObservationKind.MEASUREMENT,
                                          {"quantity": "temperature_c", "value": value, "unit": "c"},
                                          status=ObservationStatus.AVAILABLE, provenance=("mqtt",))
        service._on_physical_observation(Event("physical.observation", {"observation": observation}))

    observe("one", 25)
    observe("two", 22)
    context = service.get_physical_context()
    comparisons = [item for item in context["assessments"] if item["type"] == "location_temperature_comparison"]
    assert len(comparisons) == 1 and comparisons[0]["result"]["difference"] == 3
    assert len(context["external_observations"]) == 2
    assert all("_observation_id" not in item for item in context["external_observations"])

    document["behavior"]["environmental"]["warm_enter_temperature"] = 28.0
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    assert any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])
    document["physical_context"]["locations"].append({"id": "kitchen", "name": "Kitchen"})
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    assert any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])
    document["physical_context"]["locations"][0]["name"] = "Lounge"
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    renamed = [item for item in service.get_physical_context()["assessments"]
               if item["type"] == "location_temperature_comparison"]
    assert len(renamed) == 1 and renamed[0]["location"]["name"] == "Lounge"

    # Two unseen saves must not resurrect the old observation when the same
    # assignment is restored before the next context read.
    document["physical_context"]["source_locations"][0]["location_id"] = "study"
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    document["physical_context"]["source_locations"][0]["location_id"] = "living"
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    assert not any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])
    observe("one", 25)
    assert any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])

    document["physical_context"]["source_locations"][0]["location_id"] = "study"
    with monkeypatch.context() as patch:
        patch.setattr("robot.config.atomic_write_text", lambda *_: (_ for _ in ()).throw(OSError("save failed")))
        with pytest.raises(OSError, match="save failed"):
            repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    document["physical_context"]["source_locations"][0]["location_id"] = "living"
    assert any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])

    provider.availability = "offline"
    assert not any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])
    provider.availability = "online"

    provider.authorized = False
    assert service.get_physical_context()["assessments"] == []
    provider.authorized = True
    delayed = PhysicalObservation("mqtt-room", "mqtt-room/one", 1, ObservationKind.MEASUREMENT,
                                  {"quantity": "temperature_c", "value": 99, "unit": "c"},
                                  status=ObservationStatus.AVAILABLE, provenance=("mqtt",))
    document["physical_context"]["source_locations"][0]["location_id"] = "study"
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    service._on_physical_observation(Event("physical.observation", {"observation": delayed}))
    after_move = service.get_physical_context()["assessments"]
    assert not any(item["type"] == "location_temperature_comparison" for item in after_move)
    assert [fact["source"]["source_id"] for item in after_move for fact in item["evidence"]] == ["mqtt-room/two"]
    observe("one", 24)
    grouped = [item for item in service.get_physical_context()["assessments"] if item["type"] == "location_environmental_evidence"]
    assert len(grouped) == 1 and len(grouped[0]["evidence"]) == 2
    assert not any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])

    # Deletion and recreation with the same selector must wait for new evidence.
    document["physical_context"]["source_locations"] = document["physical_context"]["source_locations"][1:]
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    retained = service.get_physical_context()["assessments"]
    assert len(retained) == 1 and [fact["source"]["source_id"] for fact in retained[0]["evidence"]] == ["mqtt-room/two"]
    document["physical_context"]["source_locations"].append(
        {"provider_id": "mqtt-room", "source_key": "one", "location_id": "living"})
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    assert not any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])
    assert any(item["evidence"] and item["evidence"][0]["source"]["source_id"] == "mqtt-room/two"
               for item in service.get_physical_context()["assessments"])
    observe("one", 26)
    assert any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])
    provider._generation = 2
    assert not any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])
    provider._generation = 1
    runtime._mqtt_providers = (Provider(),)
    assert not any(item["type"] == "location_temperature_comparison" for item in service.get_physical_context()["assessments"])


def test_native_usb_evidence_requires_matching_controller_generation(tmp_path):
    document = load_document()
    document["sensors"]["environmental"]["provider"] = "controller"
    document["physical_context"] = {"locations": [{"id": "study", "name": "Study"}],
                                    "source_locations": [{"provider_id": "native-controller", "source_key": "temperature", "location_id": "study"}]}
    path = tmp_path / "phos.yaml"
    repository = ConfigRepository(path)
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    runtime = Runtime(Provider(), repository.load())
    runtime._controller = object()
    runtime.controller_status = lambda: {"state": "connected", "session_generation": 1}
    runtime.sensor_status = lambda: {"environmental": {"status": "available", "available": True,
                                                         "measurements": {"temperature_c": 23}},
                                     "ens160": {"status": "unavailable", "available": False},
                                     "imu": {"status": "unavailable", "available": False}}
    # Native spatial evidence is eligible only when the configured native sensor
    # actually uses the controller path represented by this observation.
    service = PhosApplicationService(runtime)
    observation = PhysicalObservation("native-controller", "native-controller/temperature", 1,
                                      ObservationKind.MEASUREMENT,
                                      {"quantity": "temperature_c", "value": 23, "unit": "c"},
                                      status=ObservationStatus.AVAILABLE, provenance=("phos-hw-v1",))
    service._on_physical_observation(Event("physical.observation", {"observation": observation}))
    group = service.get_physical_context()["assessments"][0]
    assert group["evidence"][0]["source"]["source_id"] == "native-controller/temperature"
    assert group["evidence"][0]["provenance"] == ["phos-hw-v1"]
    runtime.controller_status = lambda: {"state": "connected", "session_generation": 2}
    assert service.get_physical_context()["assessments"][0]["outcome"] == "insufficient_evidence"


def test_esphome_reassignment_keeps_mqtt_and_native_evidence(tmp_path):
    document = load_document()
    document["sensors"]["environmental"]["provider"] = "controller"
    document["physical_context"] = {
        "locations": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
        "source_locations": [
            {"provider_id": "esphome-room", "source_key": "temp", "location_id": "a"},
            {"provider_id": "mqtt-room", "source_key": "one", "location_id": "b"},
            {"provider_id": "native-controller", "source_key": "temperature", "location_id": "b"},
        ],
    }
    runtime = Runtime(Provider(), RuntimeConfig.from_dict(document, base_dir=tmp_path))
    esphome = Provider()
    esphome.provider_id = "esphome-room"
    runtime._esphome_providers = (esphome,)
    runtime._controller = object()
    runtime.controller_status = lambda: {"state": "connected", "session_generation": 1}
    runtime.sensor_status = lambda: {"environmental": {"status": "available", "available": True,
                                                         "measurements": {"temperature_c": 21}},
                                     "ens160": {"status": "unavailable", "available": False},
                                     "imu": {"status": "unavailable", "available": False}}
    service = PhosApplicationService(runtime)
    for provider_id, source_id, value, provenance in (
            ("esphome-room", "esphome-room/temp/1-1", 20, "esphome-native-api"),
            ("mqtt-room", "mqtt-room/one", 22, "mqtt"),
            ("native-controller", "native-controller/temperature", 21, "phos-hw-v1")):
        observation = PhysicalObservation(provider_id, source_id, 1, ObservationKind.MEASUREMENT,
                                          {"quantity": "temperature_c", "value": value, "unit": "c"},
                                          status=ObservationStatus.AVAILABLE, provenance=(provenance,))
        service._on_physical_observation(Event("physical.observation", {"observation": observation}))
    before = service.get_physical_context()["assessments"]
    assert {fact["source"]["provider_id"] for item in before for fact in item["evidence"]} == {
        "esphome-room", "mqtt-room", "native-controller"}
    document["physical_context"]["source_locations"][0]["location_id"] = "b"
    runtime._config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    after = service.get_physical_context()["assessments"]
    assert {fact["source"]["provider_id"] for item in after for fact in item["evidence"]} == {
        "mqtt-room", "native-controller"}


def test_observation_callback_during_atomic_assignment_save_is_fenced(tmp_path, monkeypatch):
    import robot.config as config_module

    document = load_document()
    document["physical_context"] = {
        "locations": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}],
        "source_locations": [{"provider_id": "mqtt-room", "source_key": "one", "location_id": "a"},
                             {"provider_id": "mqtt-room", "source_key": "two", "location_id": "b"}],
    }
    path = tmp_path / "phos.yaml"
    repository = ConfigRepository(path)
    repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    runtime = Runtime(Provider(), repository.load())
    service = PhosApplicationService(runtime, lifecycle=SimpleNamespace(config_repository=repository, path=path))

    def observe(source, value):
        observation = PhysicalObservation("mqtt-room", f"mqtt-room/{source}", 1, ObservationKind.MEASUREMENT,
                                          {"quantity": "temperature_c", "value": value, "unit": "c"},
                                          status=ObservationStatus.AVAILABLE)
        service._on_physical_observation(Event("physical.observation", {"observation": observation}))

    observe("one", 20)
    observe("two", 21)
    original_write = config_module.atomic_write_text

    def write_with_callback(target, content):
        observe("one", 99)  # Callback runs while the old YAML is still active.
        original_write(target, content)

    document["physical_context"]["source_locations"][0]["location_id"] = "b"
    with monkeypatch.context() as patch:
        patch.setattr(config_module, "atomic_write_text", write_with_callback)
        repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    assessments = service.get_physical_context()["assessments"]
    assert [fact["source"]["source_id"] for item in assessments for fact in item["evidence"]] == ["mqtt-room/two"]
