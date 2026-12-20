import re
import shutil
import subprocess
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
import pytest
import yaml

from robot.config import load_document
from robot.web.app import create_app


KEY = "synthetic-esphome-key-must-not-appear"


class MarkupAudit(HTMLParser):
    def __init__(self):
        super().__init__(); self.ids = Counter(); self.form_depth = 0; self.nested_form = False
    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes: self.ids[attributes["id"]] += 1
        if tag == "form":
            self.nested_form |= self.form_depth > 0
            self.form_depth += 1
    def handle_endtag(self, tag):
        if tag == "form": self.form_depth -= 1


class Service:
    def __init__(self):
        self.calls = []
        self.action_result = None
        self.devices = [{"id": "node", "display_name": "Node", "host": "192.0.2.8", "port": 6053, "enabled": True, "encryption_key_ref": "esphome.node_key", "diagnostics": {"connection": "connected"}, "inventory": [{"key": 1, "name": "Temperature", "entity_type": "Sensor", "unit_of_measurement": "c"}, {"key": 2, "name": "Motion", "entity_type": "BinarySensorInfo"}, {"key": 3, "name": "Relay", "entity_type": "SwitchInfo"}], "mappings": []}]
    def esphome_devices(self): return {"enabled": True, "devices": self.devices}
    def esphome_candidates(self): return {"session": {"state": "idle"}, "candidates": []}
    def esphome_device_action(self, value):
        self.calls.append(("action", value))
        if value["action"] in {"enable", "disable"} and (self.action_result is None or self.action_result.get("saved")):
            self.devices[0]["enabled"] = value["action"] == "enable"
        return self.action_result or {"saved": True, "applied": True}
    def esphome_test_connection(self, value): self.calls.append(("test", value)); return {"ok": True, "inventory": [], "identity": {}}
    def set_esphome_credential(self, value): self.calls.append(("key", value)); return {"configured": True}
    def esphome_mapping_action(self, value): self.calls.append(("mapping", value)); return {"saved": True, "applied": True}
    def esphome_mapping_batch(self, value): self.calls.append(("batch", value)); return {"updated": len(value["mappings"]), "saved": True, "applied": True}
    def esphome_mapping_options(self): return {"numeric": {"temperature_c": "c"}, "binary": {"motion": ["moving", "stationary", "unknown"]}}
    def esphome_credential_impact(self, provider_id): return {"count": 1, "devices": [{"id": provider_id, "display_name": "Node"}], "scope": "single"}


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
    for action in ("device_edit", "device_disable", "device_remove", "device_test", "replace_key"): assert action in html
    assert c.post("/configuration/esphome/action", data={"action": "device_enable"}).status_code == 400
    assert 'name="zone"' not in html
    assert 'No locations configured.' in html and '/configuration/physical_context' in html
    legacy = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_edit", "provider_id": "node",
        "revision": "r", "display_name": "Changed", "host": "192.0.2.9", "port": "6054", "zone": "salotto"})
    assert legacy.status_code == 302 and not service.calls
    response = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_edit", "provider_id": "node", "revision": "r", "display_name": "Changed", "host": "192.0.2.9", "port": "6054"})
    assert response.status_code == 302
    assert service.calls[-1] == ("action", {"provider_id": "node", "revision": "r", "action": "edit", "device": {"display_name": "Changed", "host": "192.0.2.9", "port": 6054}})


def test_existing_device_has_no_bulk_location_control_and_preserves_assignments(tmp_path):
    c, service = authenticated(tmp_path)
    path = Path(tmp_path) / "phos.yaml"
    document = load_document(path)
    document["physical_context"] = {"locations": [{"id": "study", "name": "Study"}, {"id": "hall", "name": "Hall"}],
        "source_locations": [{"provider_id": "node", "source_key": "temperature", "location_id": "study"},
                             {"provider_id": "node", "source_key": "humidity", "location_id": "hall"}]}
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    service.devices[0]["mappings"] = [{"id": "temperature"}, {"id": "humidity"}]
    page = c.get("/configuration/esphome")
    html = page.get_data(as_text=True)
    advanced = html.split('<details class="esphome-device-advanced">', 1)[1].split('</details>', 1)[0]
    assert 'Location' not in advanced
    assert 'Location for all configured measurements' not in html
    assert 'Apply location' not in html and 'value="device_location"' not in html
    assert 'class="esphome-sensor-setup"' not in html
    assert 'name="mapping_0_location_id"' in html
    assert 'name="zone"' not in html
    before = load_document(path)["physical_context"]["source_locations"]
    obsolete = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_location",
        "provider_id": "node", "revision": re.search(r'name="revision" value="([^"]+)"', html).group(1), "location_id": "study"})
    assert obsolete.status_code == 302 and service.calls == []
    assert load_document(path)["physical_context"]["source_locations"] == before
    physical = c.get("/configuration/physical_context").get_data(as_text=True)
    assert 'data-physical-context-bulk' in physical and 'name="action" value="assign"' in physical
    assert 'Study' in physical and 'Hall' in physical


def test_device_without_mappings_has_no_location_form(tmp_path):
    c, service = authenticated(tmp_path)
    path = Path(tmp_path) / "phos.yaml"
    document = load_document(path)
    document["physical_context"]["locations"] = [{"id": "study", "name": "Study"}]
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    service.devices[0]["enabled"] = False
    service.devices[0]["inventory"] = []
    html = c.get("/configuration/esphome").get_data(as_text=True)
    assert 'No sensor mappings configured yet.' in html
    assert 'Locations belong to sensor mappings, not to the device itself.' in html
    assert 'This device is disabled. Enable it to connect and discover its sensor entities.' in html
    assert 'form="esphome-toggle-node" name="action" value="device_enable">Enable device</button>' in html
    assert 'class="esphome-sensor-setup"' in html
    assert 'value="device_location"' not in html
    assert service.calls == []


def test_unmapped_enabled_device_guides_to_connection_or_existing_editor(tmp_path):
    c, service = authenticated(tmp_path)
    html = c.get("/configuration/esphome").get_data(as_text=True)
    assert 'data-esphome-configure-sensors>Configure sensors</button>' in html
    assert '<details data-esphome-entities class="esphome-entities">' in html
    assert 'Edit mappings (3 entities)' in html
    assert b'[data-esphome-configure-sensors]' in c.get("/static/esphome.js").data
    service.devices[0]["inventory"] = []
    html = c.get("/configuration/esphome").get_data(as_text=True)
    assert 'This device is enabled, but no sensor entities are available yet.' in html
    assert 'form="esphome-device-node" name="action" value="device_test">Test connection</button>' in html
    assert 'data-esphome-configure-sensors' not in html


def test_test_connection_retains_valid_onboarding_location(tmp_path):
    c, service = authenticated(tmp_path)
    path = Path(tmp_path) / "phos.yaml"
    document = load_document(path)
    document["physical_context"]["locations"] = [{"id": "study", "name": "Study"}]
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    service.devices[0]["inventory"] = []
    page = c.get("/configuration/esphome?onboarding_device=node&onboarding_location=study")
    assert 'name="onboarding_location" value="study"' in page.get_data(as_text=True)
    response = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_test",
        "provider_id": "node", "onboarding_location": "study"})
    assert response.status_code == 302 and "onboarding_location=study" in response.location
    assert service.calls[-1] == ("test", {"provider_id": "node"})


def test_enabled_device_has_one_native_disable_action_and_preserves_mappings(tmp_path):
    c, service = authenticated(tmp_path)
    saved_mapping = {"id": "temperature", "entity_key": 1, "enabled": True, "authorization": "authorized"}
    service.devices[0]["mappings"] = [saved_mapping.copy()]
    page = c.get("/configuration/esphome"); html = page.get_data(as_text=True)
    assert html.count('data-esphome-toggle') == 1
    assert 'form="esphome-toggle-node"' in html and 'value="device_disable" aria-label="Disable device Node" title="Disable device"' in html
    assert html.count('value="device_enable"') == 0
    toggle_form = re.search(r'<form id="esphome-toggle-node"[^>]*>(.*?)</form>', html).group(1)
    assert 'name="csrf_token"' in toggle_form and 'name="revision"' in toggle_form and 'name="provider_id" value="node"' in toggle_form
    assert c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_disable", "provider_id": "node", "revision": "r"}).status_code == 302
    assert service.calls[-1] == ("action", {"provider_id": "node", "revision": "r", "action": "disable"})
    assert service.devices[0]["mappings"] == [saved_mapping]


def test_disabled_device_has_one_native_enable_action(tmp_path):
    c, service = authenticated(tmp_path)
    service.devices[0]["enabled"] = False
    page = c.get("/configuration/esphome"); html = page.get_data(as_text=True)
    assert html.count('data-esphome-toggle') == 1
    assert 'form="esphome-toggle-node"' in html and 'value="device_enable" aria-label="Enable device Node" title="Enable device"' in html
    assert html.count('value="device_disable"') == 0
    response = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_enable", "provider_id": "node", "revision": "r"})
    assert response.status_code == 302
    assert service.calls[-1] == ("action", {"provider_id": "node", "revision": "r", "action": "enable"})
    assert 'data-esphome-enabled="true"' in c.get("/configuration/esphome").get_data(as_text=True)


def test_failed_device_enable_reports_actionable_runtime_error(tmp_path):
    c, service = authenticated(tmp_path)
    service.devices[0]["enabled"] = False
    service.action_result = {"saved": False, "applied": False}
    page = c.get("/configuration/esphome")
    response = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_enable", "provider_id": "node", "revision": "r"})
    assert response.status_code == 302
    html = c.get(response.headers["Location"]).get_data(as_text=True)
    assert "Device could not be enabled. Check its configuration and retry." in html
    assert 'data-esphome-enabled="false"' in html and "connected" not in html.split('data-esphome-connection>')[1].split("<")[0]


def test_configured_device_test_and_key_are_write_only(tmp_path):
    c, service = authenticated(tmp_path); page = c.get("/configuration/esphome")
    c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "device_test", "provider_id": "node"})
    assert service.calls[-1] == ("test", {"provider_id": "node"})
    page = c.get("/configuration/esphome")
    response = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "replace_key", "provider_id": "node", "revision": "r", "encryption_key": KEY})
    assert service.calls[-1] == ("key", {"provider_id": "node", "revision": "r", "value": KEY})
    assert KEY not in response.get_data(as_text=True) and KEY not in response.headers.get("Location", "")
    with c.session_transaction() as state: assert KEY not in repr(dict(state))


def test_shared_credential_rotation_discloses_impact_and_requires_confirmation(tmp_path):
    c, service = authenticated(tmp_path)
    service.esphome_credential_impact = lambda _provider: {"count": 2, "devices": [{"id": "node", "display_name": "Node"}, {"id": "other", "display_name": "Other"}], "scope": "scope-token"}
    page = c.get("/configuration/esphome"); html = page.get_data(as_text=True)
    assert 'data-esphome-credential-impact' in html and 'replacement affects 2 devices: Node, Other' in html
    assert KEY not in html and 'value="scope-token"' in html
    rejected = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "replace_key", "provider_id": "node", "revision": "r", "encryption_key": KEY, "confirmed_scope": "scope-token"})
    assert rejected.status_code == 302 and not service.calls
    response = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "replace_key", "provider_id": "node", "revision": "r", "encryption_key": KEY, "confirmed_scope": "scope-token", "confirm": "yes"})
    assert response.status_code == 302
    assert service.calls[-1] == ("key", {"provider_id": "node", "revision": "r", "value": KEY, "confirmed_scope": "scope-token"})


def test_esphome_configured_device_renders_once_with_management_and_entities(tmp_path):
    c, _ = authenticated(tmp_path); html = c.get("/configuration/esphome").get_data(as_text=True)
    assert html.count('data-esphome-entities') == 1
    assert html.count('ESPHome Devices') == 1
    assert 'esphome-device-node' in html and 'aria-label="Test connection for Node"' in html
    assert html.count('data-esphome-entity-table') == 1
    assert 'Save selected mappings' in html and 'data-esphome-select-all' in html
    assert 'value="device_remove"' in html and 'name="mapping_0_quantity"' in html
    assert 'data-entity-key="1"' in html and 'data-entity-key="2"' in html
    assert 'data-esphome-inventory-only' in html
    assert html.count('data-esphome-add ') == 1
    assert html.count('id="esphome-add-dialog"') == 1 and 'type="button" class="agent-icon-action" data-esphome-add aria-controls="esphome-add-dialog"' in html
    assert html.count('src="/static/esphome-dialog.js"') == 1 and html.count('src="/static/esphome.js"') == 1
    assert "MQTT announcement discovery is disabled by default" not in html
    assert "onclick=" not in html and "<script>" not in html
    assert "default-src 'self'" in c.get("/configuration/esphome").headers["Content-Security-Policy"]
    assert 'name="display_name"' in html and 'name="host"' in html and 'name="port"' in html
    assert 'name="encryption_key" type="password"' in html and 'name="action" value="manual_onboard"' in html
    assert b"showModal" in c.get("/static/esphome-dialog.js").data
    assert b"addEventListener(\"click\"" in c.get("/static/esphome-dialog.js").data
    assert b"esphomeStatusUrl" in c.get("/static/esphome.js").data and b"setInterval(poll, 5000)" in c.get("/static/esphome.js").data
    audit = MarkupAudit(); audit.feed(html)
    assert not audit.nested_form and all(count == 1 for count in audit.ids.values())
    assert 'data-esphome-filter="connected"' not in html
    assert 'data-esphome-device' in html and 'data-esphome-connection="connected"' in html
    assert '0 measurements' in html
    assert 'data-esphome-live-status' in html
    assert 'data-esphome-status-url="/configuration/esphome/status"' in html
    assert b'esphomeDirty' in c.get("/static/esphome.js").data


def test_esphome_client_dialog_refresh_and_revoke_dom_paths():
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is unavailable; browser client path covered only by rendered markup assertions.")
    harness = Path(__file__).with_name("esphome_client_dom_harness.js")
    assets = Path(__file__).parents[1] / "src" / "robot" / "web" / "static"
    subprocess.run([node, str(harness), str(assets)], check=True, capture_output=True, text=True)


def test_mapping_batch_route_preserves_selected_rows_and_canonical_unit(tmp_path):
    c, service = authenticated(tmp_path); page = c.get("/configuration/esphome")
    response = c.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "mapping_batch", "provider_id": "node", "revision": "r", "selected_mapping": ["0", "1"],
        "mapping_0_id": "temperature", "mapping_0_entity_key": "1", "mapping_0_entity_type": "numeric_sensor", "mapping_0_name": "Temperature", "mapping_0_quantity": "temperature_c", "mapping_0_freshness": "30", "mapping_0_location_id": "study",
        "mapping_1_id": "motion", "mapping_1_entity_key": "2", "mapping_1_entity_type": "binary_sensor", "mapping_1_name": "Motion", "mapping_1_quantity": "motion", "mapping_1_freshness": "30", "mapping_1_true": "moving", "mapping_1_false": "stationary", "mapping_1_location_id": ""})
    assert response.status_code == 302
    operation, payload = service.calls[-1]
    assert operation == "batch" and payload["provider_id"] == "node" and payload["revision"] == "r"
    assert payload["mapping_locations"] == {"temperature": "study", "motion": ""}
    mappings = {item["id"]: item for item in payload["mappings"]}
    assert mappings["temperature"]["unit"] == "c" and mappings["motion"]["value_map"] == {"true": "moving", "false": "stationary"}


def test_esphome_status_endpoint_requires_authentication_and_is_sanitized(tmp_path):
    document = load_document(); path = Path(tmp_path) / "phos.yaml"; path.write_text(yaml.safe_dump(document))
    service = Service(); app = create_app(path, active_document=document, application_service=service); app.testing = True
    anonymous = app.test_client()
    assert anonymous.get("/configuration/esphome/status", headers={"Accept": "application/json"}).status_code == 401
    client, _ = authenticated(tmp_path)
    response = client.get("/configuration/esphome/status", headers={"Accept": "application/json"})
    assert response.status_code == 200
    payload = response.get_json()
    assert payload["summary"] == {"configured": 1, "connected": 1, "candidates": 0, "authorized": 0}
    assert isinstance(payload["revision"], str) and len(payload["revision"]) == 64 and payload["candidates"] == []
    assert payload["devices"][0] == {"id": "node", "enabled": True, "connection": "connected", "inventory_count": 3,
                                      "authorized_count": 0, "mappings": []}
    assert KEY not in response.get_data(as_text=True) and "encryption_key_ref" not in response.get_data(as_text=True)


def test_status_endpoint_exposes_only_authorized_fresh_connected_observation(tmp_path):
    c, service = authenticated(tmp_path)
    observation = {"value": 23.5, "unit": "c", "status": "available", "available": True,
                   "fresh": True, "age_seconds": 1.0, "authorization": "authorized"}
    service.devices[0]["mappings"] = [{"id": "temperature-1", "enabled": True, "authorization": "authorized",
        "observation": observation.copy()}]
    url = "/configuration/esphome/status"
    fresh = c.get(url, headers={"Accept": "application/json"}).get_json()
    assert fresh["devices"][0]["mappings"][0]["observation"]["value"] == 23.5

    for authorization, status, enabled in (("unauthorized", "available", True),
                                           ("authorized", "stale", True),
                                           ("authorized", "available", False)):
        service.devices[0]["enabled"] = enabled
        service.devices[0]["mappings"][0]["authorization"] = authorization
        service.devices[0]["mappings"][0]["observation"] = dict(observation, value=999, status=status,
            fresh=status == "available", available=status == "available")
        payload = c.get(url, headers={"Accept": "application/json"}).get_json()
        assert payload["devices"][0]["mappings"][0]["observation"]["value"] is None
