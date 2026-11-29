import re
from pathlib import Path
import yaml

from robot.config import load_document
from robot.web.app import create_app


KEY = "synthetic-esphome-key-must-not-appear"


class Service:
    def __init__(self): self.calls = []
    def esphome_devices(self): return {"enabled": True, "devices": [{"id": "node", "display_name": "Node", "host": "192.0.2.8", "port": 6053, "enabled": True, "encryption_key_ref": "esphome.node_key", "diagnostics": {"connection": "connected"}, "inventory": [{"key": 1, "name": "Temperature", "entity_type": "SensorInfo", "unit_of_measurement": "c"}, {"key": 2, "name": "Motion", "entity_type": "BinarySensorInfo"}, {"key": 3, "name": "Relay", "entity_type": "SwitchInfo"}], "mappings": []}]}
    def esphome_candidates(self): return {"session": {"state": "idle"}, "candidates": []}
    def esphome_device_action(self, value): self.calls.append(("action", value)); return {"saved": True, "applied": True}
    def esphome_test_connection(self, value): self.calls.append(("test", value)); return {"ok": True, "inventory": [], "identity": {}}
    def set_esphome_credential(self, value): self.calls.append(("key", value)); return {"configured": True}
    def esphome_mapping_action(self, value): self.calls.append(("mapping", value)); return {"saved": True, "applied": True}
    def esphome_mapping_options(self): return {"numeric": {"temperature_c": "c"}, "binary": {"motion": ["moving", "stationary", "unknown"]}}


def csrf(response): return re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True)).group(1)


def authenticated(tmp_path):
    document = load_document(); path = Path(tmp_path) / "phos.yaml"; path.write_text(yaml.safe_dump(document))
    service = Service(); app = create_app(path, active_document=document, application_service=service); app.testing = True; c = app.test_client()
    c.post("/login", data={"csrf_token": csrf(c.get("/login")), "password": "phos"})
    c.post("/password", data={"csrf_token": csrf(c.get("/password")), "current": "phos", "new": "long password for test", "confirmation": "long password for test"})
    c.post("/login", data={"csrf_token": csrf(c.get("/login")), "password": "long password for test"})
    return c, service


def test_configured_device_controls_and_csrf(tmp_path):
    c, service = authenticated(tmp_path)
    page = c.get("/configuration/esphome"); html = page.get_data(as_text=True)
    for action in ("device_edit", "device_enable", "device_disable", "device_remove", "device_test", "replace_key"): assert action in html
    assert c.post("/configuration/esphome/action", data={"action": "device_enable"}).status_code == 400
    response = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_edit", "provider_id": "node", "revision": "r", "display_name": "Changed", "host": "192.0.2.9", "port": "6054"})
    assert response.status_code == 302
    assert service.calls[-1] == ("action", {"provider_id": "node", "revision": "r", "action": "edit", "device": {"display_name": "Changed", "host": "192.0.2.9", "port": 6054}})


def test_configured_device_test_and_key_are_write_only(tmp_path):
    c, service = authenticated(tmp_path); page = c.get("/configuration/esphome")
    c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_test", "provider_id": "node"})
    assert service.calls[-1] == ("test", {"provider_id": "node"})
    page = c.get("/configuration/esphome")
    response = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "replace_key", "provider_id": "node", "revision": "r", "encryption_key": KEY})
    assert service.calls[-1] == ("key", {"provider_id": "node", "revision": "r", "value": KEY})
    assert KEY not in response.get_data(as_text=True) and KEY not in response.headers.get("Location", "")
    with c.session_transaction() as state: assert KEY not in repr(dict(state))


def test_esphome_configured_device_renders_once_with_management_and_entities(tmp_path):
    c, _ = authenticated(tmp_path); html = c.get("/configuration/esphome").get_data(as_text=True)
    assert html.count('data-esphome-entities') == 1
    assert 'value="device_remove"' in html and 'data-esphome-mapping-form' in html
    assert 'data-entity-key="1"' in html and 'data-entity-key="2"' in html
    assert 'data-esphome-inventory-only' in html
