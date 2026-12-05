import json
import pytest
from robot.esphome_discovery import CandidateRegistry

def test_manual_mqtt_expiry_and_bounds():
    now = [0.0]; registry = CandidateRegistry(clock=lambda: now[0], ttl_seconds=10)
    manual = registry.manual({"host": "example.local", "port": 6053, "display_name": "Node"})
    mqtt = registry.mqtt("esphome/discover/node", json.dumps({"host": "192.0.2.2", "port": 6053, "name": "Node"}).encode())
    assert {item["mechanism"] for item in registry.list()} == {"manual", "mqtt"}
    assert registry.dismiss(manual["candidate_id"])
    now[0] = 11; assert registry.list() == []
    with pytest.raises(ValueError): registry.mqtt("homeassistant/sensor/x/config", b"{}")
    with pytest.raises(ValueError): registry.mqtt("esphome/discover/x", b"{")


def test_stable_device_identity_correlates_mqtt_and_mdns_only():
    registry = CandidateRegistry()
    first = registry.mdns({"host": "192.0.2.8", "device_id": "aa:bb"})
    second = registry.mqtt("esphome/discover/node", json.dumps({
        "host": "192.0.2.9", "device_id": "aa:bb"}).encode())
    assert first["candidate_id"] == second["candidate_id"]
    assert len(registry.list()) == 1
    registry.mdns({"host": "192.0.2.9"})
    assert len(registry.list()) == 2
