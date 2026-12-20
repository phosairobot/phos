import asyncio
import base64
from pathlib import Path
from types import SimpleNamespace

import pytest

from robot.config import ConfigurationError, RuntimeConfig, load_document
from robot.hardware.esphome_provider import ESPHomeNativeAPIProvider
from robot.esphome_config import validate_encryption_key
from robot.physical import PHYSICAL_OBSERVATION, PhysicalConnection, register_physical_provider
from robot.core import RobotCore


def device(**changes):
    return {"id": "esphome-room", "display_name": "Room ESPHome", "enabled": True,
            "host": "192.0.2.10", "port": 6053, "encryption_key_ref": "esphome.room_key",
            "timeout_seconds": 1, "retry_initial_seconds": .1, "retry_max_seconds": .2,
            "mappings": [], **changes}


def numeric_mapping(**changes):
    return {"id": "temperature", "entity_key": 1, "entity_type": "numeric_sensor",
            "display_name": "Temperature", "quantity": "temperature_c", "unit": "c",
            "enabled": True, "stale_after_seconds": 30, "value_map": None, **changes}


def binary_mapping(**changes):
    return {"id": "motion", "entity_key": 3, "entity_type": "binary_sensor",
            "display_name": "Motion", "quantity": "motion", "unit": None,
            "enabled": True, "stale_after_seconds": 30,
            "value_map": {"true": "moving", "false": "stationary"}, **changes}


async def eventually(condition):
    async def wait():
        while not condition(): await asyncio.sleep(.001)
    await asyncio.wait_for(wait(), 1)


class Secrets:
    def __init__(self, value="key"): self.value = value
    def get_secret(self, _name): return self.value


class Client:
    def __init__(self):
        self.connected = self.disconnected = False
        self.connection_callback = self.states = None
    def set_connection_state_callback(self, callback): self.connection_callback = callback
    async def connect(self, *, login): assert login; self.connected = True
    async def device_info(self): return SimpleNamespace(name="node", friendly_name="Room", mac_address="aa:bb")
    async def list_entities_services(self):
        return ([SimpleNamespace(key=1, object_id="temperature", name="Temperature", device_class="temperature", unit_of_measurement="°C", state_class="measurement"),
                 SimpleNamespace(key=2, object_id="relay", name="Relay")], [])
    def subscribe_states(self, callback): self.states = callback
    async def disconnect(self): self.disconnected = True


def test_config_defaults_and_validation():
    document = load_document()
    assert RuntimeConfig.from_dict(document, base_dir=Path("."), check_paths=False).to_dict()["esphome"] == {"enabled": False, "devices": []}
    document["esphome"] = {"enabled": True, "devices": [device()]}
    assert RuntimeConfig.from_dict(document, base_dir=Path("."), check_paths=False).esphome_devices[0]["port"] == 6053
    assert "zone" not in RuntimeConfig.from_dict(document, base_dir=Path("."), check_paths=False).esphome_devices[0]
    for zone in (None, "salotto", "  "):
        document["esphome"]["devices"][0]["zone"] = zone
        with pytest.raises(ConfigurationError, match="legacy zone is unsupported"):
            RuntimeConfig.from_dict(document, base_dir=Path("."), check_paths=False)
    del document["esphome"]["devices"][0]["zone"]
    for change in ({"port": 0}, {"host": "bad host"}, {"encryption_key_ref": "secret"}, {"id": "native-controller"}):
        invalid = load_document(); invalid["esphome"] = {"enabled": True, "devices": [device(**change)]}
        with pytest.raises(ConfigurationError, match="esphome: invalid"):
            RuntimeConfig.from_dict(invalid, base_dir=Path("."), check_paths=False)


def test_legacy_zone_is_not_ignored_by_esphome_settings_comparison():
    from robot.esphome_config import esphome_settings_equal
    original = device(mappings=[numeric_mapping()])
    updated = {**original, "zone": "salotto"}
    assert not esphome_settings_equal(original, updated)
    assert original["id"] == updated["id"]
    assert original["mappings"] == updated["mappings"]


def test_legacy_zone_yaml_requires_explicit_migration(tmp_path):
    import yaml
    document = load_document()
    document["esphome"] = {"enabled": True, "devices": [device(zone="study")]}
    path = tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    with pytest.raises(ConfigurationError, match="legacy zone is unsupported"):
        RuntimeConfig.from_file(path)
    assert load_document(path)["esphome"]["devices"][0]["zone"] == "study"


def test_noise_encryption_key_validation_is_strict_and_non_echoing():
    validate_encryption_key(base64.b64encode(b"x" * 32).decode())
    for value in ("", "not base64", base64.b64encode(b"x" * 31).decode(), "x" * 129):
        with pytest.raises(ConfigurationError, match="esphome: invalid") as error:
            validate_encryption_key(value)
        if value:
            assert value not in str(error.value)


def test_one_shot_encrypted_diagnostic_returns_sanitized_inventory_and_closes():
    async def exercise():
        client = Client()
        key = base64.b64encode(b"x" * 32).decode()
        result = await ESPHomeNativeAPIProvider.test_connection(
            device(), key, client_factory=lambda _settings, supplied: client if supplied == key else None)
        assert result["ok"] and result["device"]["mac_address"] == "aa:bb"
        assert result["inventory"][0]["object_id"] == "temperature"
        assert client.disconnected and client.states is None
    asyncio.run(exercise())


def test_one_shot_diagnostic_timeout_and_failure_are_sanitized():
    class Slow(Client):
        async def connect(self, *, login):
            await asyncio.sleep(.2)
    async def exercise():
        key = base64.b64encode(b"x" * 32).decode()
        result = await ESPHomeNativeAPIProvider.test_connection(device(), key, client_factory=lambda *_: Slow(), timeout_seconds=.1)
        assert result == {"ok": False, "error": "timeout"}
    asyncio.run(exercise())


def test_encrypted_inventory_subscription_and_no_observations():
    async def exercise():
        core, client, seen = RobotCore(), Client(), []
        provider = ESPHomeNativeAPIProvider(core, device(), secrets_factory=Secrets,
                                           client_factory=lambda _settings, secret: (secret == "key") and client,
                                           jitter=lambda _a, _b: 1)
        register_physical_provider(core, provider)
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: seen.append(event))
        await core.start()
        await eventually(lambda: provider.snapshot().connection is PhysicalConnection.CONNECTED)
        assert provider.diagnostics()["entity_inventory_count"] == 2
        assert provider.inventory()[0]["object_id"] == "temperature"
        client.states(SimpleNamespace(key=1, state=21))
        await asyncio.sleep(.01)
        assert not seen  # State frames are inventory-only in 05A.
        await core.stop()
        assert client.disconnected and core.tasks.active_count == 0
    asyncio.run(exercise())


def test_missing_secret_and_reconnect_callbacks_are_safely_fenced():
    async def exercise():
        core, clients = RobotCore(), []
        def factory(_settings, _secret):
            client = Client(); clients.append(client); return client
        provider = ESPHomeNativeAPIProvider(core, device(), secrets_factory=lambda: Secrets(), client_factory=factory,
                                           jitter=lambda _a, _b: 1)
        register_physical_provider(core, provider)
        await core.start(); await eventually(lambda: len(clients) == 1 and provider.snapshot().available)
        old_callback = clients[0].states
        clients[0].connection_callback(False)
        await eventually(lambda: len(clients) == 2 and provider.snapshot().available)
        old_callback(SimpleNamespace(key=1, state=22))
        assert provider.diagnostics()["entity_inventory_count"] == 2
        await core.stop()
        missing = ESPHomeNativeAPIProvider(RobotCore(), device(), secrets_factory=lambda: Secrets(None), jitter=lambda _a, _b: 1)
        await missing.start(None); await eventually(lambda: missing.diagnostics()["last_error"] == "missing_encryption_key")
        await missing.stop()
    asyncio.run(exercise())


def test_optional_dependency_failure_is_sanitized_and_isolated(monkeypatch):
    import builtins
    original = builtins.__import__
    def unavailable(name, *args, **kwargs):
        if name == "aioesphomeapi": raise ImportError("not installed")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", unavailable)
    async def exercise():
        core = RobotCore()
        provider = ESPHomeNativeAPIProvider(core, device(), secrets_factory=lambda: Secrets(), jitter=lambda _a, _b: 1)
        register_physical_provider(core, provider)
        await core.start()
        await eventually(lambda: provider.diagnostics()["last_error"] == "missing_dependency")
        assert core.is_running and provider.snapshot().connection is PhysicalConnection.UNAVAILABLE
        await core.stop()
    asyncio.run(exercise())


def test_authorized_numeric_and_binary_mappings_use_canonical_ingress_and_revocation():
    SensorInfo = type("SensorInfo", (), {})
    BinarySensorInfo = type("BinarySensorInfo", (), {})
    def sensor(key):
        item = SensorInfo(); item.key, item.object_id, item.name = key, "sensor", "Sensor"; return item
    def binary(key):
        item = BinarySensorInfo(); item.key, item.object_id, item.name = key, "motion", "Motion"; return item
    class MappedClient(Client):
        async def list_entities_services(self): return ([sensor(1), binary(3)], [])
    async def exercise():
        core, seen, client = RobotCore(), [], MappedClient()
        provider = ESPHomeNativeAPIProvider(core, device(mappings=[numeric_mapping(), binary_mapping()]),
            secrets_factory=Secrets, client_factory=lambda *_args: client, initial_state_grace_seconds=0,
            jitter=lambda _a, _b: 1)
        register_physical_provider(core, provider)
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: seen.append(event.data["observation"]))
        await core.start(); await eventually(lambda: provider.snapshot().available)
        client.states(SimpleNamespace(key=1, state=21.0)); client.states(SimpleNamespace(key=3, state=True))
        await eventually(lambda: len(seen) == 2)
        assert [item.values["quantity"] for item in seen] == ["temperature_c", "motion"]
        assert all(item.provenance == ("esphome-native-api",) for item in seen)
        first_source = seen[0].source_id
        assert provider.external_observation_state(first_source)["authorized"]
        provider.set_mapping_enabled("temperature", False)
        assert provider.external_observation_state(first_source) is None
        client.states(SimpleNamespace(key=1, state=22.0)); await asyncio.sleep(.01)
        assert len(seen) == 2 and provider.diagnostics()["unauthorized"] >= 1
        provider.set_mapping_enabled("temperature", True)
        client.states(SimpleNamespace(key=1, state=22.0)); await eventually(lambda: len(seen) == 3)
        assert seen[-1].source_id != first_source
        await core.stop()
    asyncio.run(exercise())
