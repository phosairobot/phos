import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_esphome_web_device_management import authenticated, csrf


def test_entity_mapping_forms_render_canonical_options_and_preserve_mappings(tmp_path):
    client, service = authenticated(tmp_path)
    page = client.get("/configuration/esphome").get_data(as_text=True)
    assert 'data-esphome-numeric-options' in page
    assert 'data-esphome-binary-options' in page
    assert 'data-esphome-canonical-unit' in page
    assert 'data-esphome-inventory-only' in page
    assert 'name="true_payload" value="true"' in page and 'name="false_payload" value="false"' in page


def test_binary_mapping_create_uses_fixed_boolean_keys_and_csrf(tmp_path):
    client, service = authenticated(tmp_path)
    assert client.post("/configuration/esphome/action", data={"action": "mapping_create"}).status_code == 400
    page = client.get("/configuration/esphome")
    response = client.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "mapping_create",
        "provider_id": "node", "revision": "r", "mapping_id": "binary-2", "entity_key": "2", "entity_type": "binary_sensor",
        "mapping_name": "Motion", "quantity": "motion", "unit": "", "stale_after_seconds": "30",
        "true_payload": "arbitrary", "false_payload": "other", "true_value": "moving", "false_value": "stationary"})
    assert response.status_code == 302
    operation, payload = service.calls[-1]
    assert operation == "mapping" and payload["action"] == "create"
    assert payload["mapping"]["enabled"] is False
    assert payload["mapping"]["value_map"] == {"true": "moving", "false": "stationary"}
