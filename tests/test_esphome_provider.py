import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from robot.config import ConfigurationError, RuntimeConfig, load_document
from robot.hardware.esphome_provider import ESPHomeNativeAPIProvider
from robot.physical import PHYSICAL_OBSERVATION, PhysicalConnection, register_physical_provider
from robot.core import RobotCore


def device(**changes):
    return {"id": "esphome-room", "display_name": "Room ESPHome", "enabled": True,
            "host": "192.0.2.10", "port": 6053, "encryption_key_ref": "esphome.room_key",
            "timeout_seconds": 1, "retry_initial_seconds": .1, "retry_max_seconds": .2, **changes}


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
        return [SimpleNamespace(key=1, object_id="temperature", name="Temperature", device_class="temperature", unit_of_measurement="°C", state_class="measurement"),
                SimpleNamespace(key=2, object_id="relay", name="Relay")]
    def subscribe_states(self, callback): self.states = callback
    async def disconnect(self): self.disconnected = True


def test_config_defaults_and_validation():
    document = load_document()
    assert RuntimeConfig.from_dict(document, base_dir=Path("."), check_paths=False).to_dict()["esphome"] == {"enabled": False, "devices": []}
    document["esphome"] = {"enabled": True, "devices": [device()]}
    assert RuntimeConfig.from_dict(document, base_dir=Path("."), check_paths=False).esphome_devices[0]["port"] == 6053
    for change in ({"port": 0}, {"host": "bad host"}, {"encryption_key_ref": "secret"}, {"id": "native-controller"}):
        invalid = load_document(); invalid["esphome"] = {"enabled": True, "devices": [device(**change)]}
        with pytest.raises(ConfigurationError, match="esphome: invalid"):
            RuntimeConfig.from_dict(invalid, base_dir=Path("."), check_paths=False)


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
