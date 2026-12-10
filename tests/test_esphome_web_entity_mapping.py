import sys
import re
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent))
from test_esphome_web_device_management import authenticated, csrf
from robot.services.application import ApplicationError
from robot.config import RuntimeConfig, load_document


def test_entity_mapping_forms_render_canonical_options_and_preserve_mappings(tmp_path):
    client, service = authenticated(tmp_path)
    page = client.get("/configuration/esphome").get_data(as_text=True)
    assert 'data-esphome-numeric-options' in page
    assert 'data-esphome-binary-options' in page
    assert 'data-esphome-canonical-unit' in page
    assert 'data-esphome-inventory-only' in page
    assert 'name="mapping_1_true"' in page and 'name="mapping_1_false"' in page
    assert 'data-esphome-binary-options' in page
    assert b'binaryOptions[quantity.value]' in client.get("/static/esphome.js").data


def test_onboarding_preference_preselects_new_mapping_location_without_persisting_device_field(tmp_path):
    client, _service = authenticated(tmp_path)
    path = Path(tmp_path) / "phos.yaml"
    document = load_document(path)
    document["physical_context"]["locations"] = [{"id": "study", "name": "Study"}]
    RuntimeConfig.from_dict(document, base_dir=tmp_path).save(path)
    html = client.get("/configuration/esphome?onboarding_device=node&onboarding_location=study").get_data(as_text=True)
    row = re.search(r'<tr id="esphome-editor-node-1".*?</tr>', html, re.S).group(0)
    assert 'name="mapping_0_location_id"' in row
    assert '<option value="study" selected>Study</option>' in row
    interrupted = client.get("/configuration/esphome").get_data(as_text=True)
    row = re.search(r'<tr id="esphome-editor-node-1".*?</tr>', interrupted, re.S).group(0)
    assert '<option value="" selected>Unassigned</option>' in row
    assert load_document(path)["physical_context"]["source_locations"] == []


def test_measurement_edit_icon_targets_its_own_keyboard_accessible_editor(tmp_path):
    client, _service = authenticated(tmp_path)
    html = client.get("/configuration/esphome").get_data(as_text=True)

    row = re.search(r'<tr data-esphome-sensor data-entity-key="1".*?</tr>', html).group(0)
    assert '<a class="agent-icon-action" href="#esphome-editor-node-1" title="Edit measurement" aria-label="Edit measurement">' in row
    assert '<svg aria-hidden="true" viewBox="0 0 24 24"><path' in row
    assert 'id="esphome-editor-node-1"' in html
    assert '.agent-icon-action:focus-visible' in client.get("/static/admin.css").get_data(as_text=True)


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


def test_numeric_create_and_existing_mapping_edit_forms_preserve_identity_and_values(tmp_path):
    client, service = authenticated(tmp_path)
    service.devices[0]["mappings"] = [
        {"id": "temperature-1", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Kitchen temperature",
         "quantity": "temperature_c", "unit": "c", "enabled": True, "stale_after_seconds": 45},
        {"id": "motion-2", "entity_key": 2, "entity_type": "binary_sensor", "display_name": "Kitchen motion",
         "quantity": "motion", "unit": None, "enabled": True, "stale_after_seconds": 30,
         "value_map": {"true": "moving", "false": "stationary"}},
    ]
    page = client.get("/configuration/esphome")
    html = page.get_data(as_text=True)
    assert 'name="mapping_0_id" value="temperature-1" readonly' in html
    assert 'name="mapping_0_name" value="Kitchen temperature"' in html
    assert 'name="mapping_0_freshness" type="number" value="45"' in html
    assert 'name="mapping_1_id" value="motion-2" readonly' in html
    assert '<option value="moving" selected>moving</option>' in html
    numeric = client.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "mapping_create",
        "provider_id": "node", "revision": "r", "mapping_id": "temperature-3", "entity_key": "3", "entity_type": "numeric_sensor",
        "mapping_name": "Outdoor", "quantity": "temperature_c", "unit": "c", "stale_after_seconds": "30"})
    assert numeric.status_code == 302
    assert service.calls[-1] == ("mapping", {"provider_id": "node", "mapping_id": "temperature-3", "action": "create", "revision": "r",
        "mapping": {"id": "temperature-3", "entity_key": 3, "entity_type": "numeric_sensor", "display_name": "Outdoor", "quantity": "temperature_c", "unit": "c", "enabled": False, "stale_after_seconds": 30.0, "value_map": None}})
    binary = client.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "mapping_edit",
        "provider_id": "node", "revision": "r", "mapping_id": "motion-2", "entity_key": "2", "entity_type": "binary_sensor",
        "mapping_name": "Kitchen motion", "quantity": "motion", "unit": "", "stale_after_seconds": "31",
        "true_value": "moving", "false_value": "stationary"})
    assert binary.status_code == 302
    assert service.calls[-1][1]["action"] == "edit" and service.calls[-1][1]["mapping"]["enabled"] is False
    assert service.calls[-1][1]["mapping"]["value_map"] == {"true": "moving", "false": "stationary"}


def test_entity_inventory_renders_only_eligible_accepted_observations(tmp_path):
    client, service = authenticated(tmp_path)
    def mapping(key, *, enabled=True, observation=None):
        item = {"id": f"mapping-{key}", "entity_key": key, "entity_type": "binary_sensor" if key == 3 else "numeric_sensor",
                "display_name": f"Mapping {key}", "quantity": "motion" if key == 3 else "temperature_c",
                "unit": "c", "enabled": enabled, "stale_after_seconds": 30}
        if observation is not None: item["observation"] = observation
        return item
    available = lambda value: {"value": value, "unit": "c", "status": "available", "available": True,
                               "fresh": True, "age_seconds": 0.0, "authorization": "authorized"}
    service.devices[0]["inventory"] = [
        {"key": 1, "name": "Fresh", "entity_type": "SensorInfo"},
        {"key": 2, "name": "Zero", "entity_type": "SensorInfo"},
        {"key": 3, "name": "False", "entity_type": "BinarySensorInfo"},
        {"key": 4, "name": "Stale", "entity_type": "SensorInfo"},
        {"key": 5, "name": "Unavailable", "entity_type": "SensorInfo"},
        {"key": 6, "name": "Unauthorized", "entity_type": "SensorInfo"},
        {"key": 7, "name": "Missing", "entity_type": "SensorInfo"},
        {"key": 8, "name": "Unsupported", "entity_type": "SwitchInfo"},
    ]
    service.devices[0]["mappings"] = [
        mapping(1, observation=available(21.5)), mapping(2, observation=available(0)), mapping(3, observation=available(False)),
        mapping(4, observation={"value": None, "unit": "c", "status": "stale", "available": False, "fresh": False, "age_seconds": 31.0, "authorization": "authorized"}),
        mapping(5, observation={"value": None, "unit": "c", "status": "unavailable", "available": False, "fresh": False, "age_seconds": 1.0, "authorization": "authorized"}),
        mapping(6, enabled=False, observation=available(999)), mapping(7),
    ]
    html = client.get("/configuration/esphome").get_data(as_text=True)
    assert '<span data-esphome-measurement-observation>21.5 c</span>' in html
    assert '<span data-esphome-measurement-observation>0 c</span>' in html
    fresh_row = re.search(r'<tr data-esphome-sensor data-entity-key="1".*?</tr>', html).group(0)
    assert '21.5 c</span>' in fresh_row and fresh_row.count('value="mapping_revoke"') == 1
    assert 'Observation: <strong>21.5</strong> c' in html
    assert 'Observation: <strong>0</strong> c' in html
    assert 'Observation: <strong>False</strong> c' in html
    assert 'Observation stale.' in html and 'Observation unavailable.' in html
    assert 'Awaiting accepted observation.' in html
    assert 'Mapping is not authorized; no physical observation is displayed.' in html
    assert '999' not in html
    assert 'Inventory only: unsupported entity type.' in html


def test_authorization_controls_bind_stable_ids_and_require_csrf(tmp_path):
    client, service = authenticated(tmp_path)
    mapping = {"id": "temperature-1", "entity_key": 1, "entity_type": "numeric_sensor", "display_name": "Temperature",
               "quantity": "temperature_c", "unit": "c", "enabled": False, "stale_after_seconds": 30,
               "authorization": "unauthorized", "authorization_eligible": True}
    service.devices[0]["mappings"] = [mapping]
    assert client.post("/configuration/esphome/action", data={"action": "mapping_approve"}).status_code == 400
    page = client.get("/configuration/esphome")
    html = page.get_data(as_text=True)
    assert 'value="mapping_approve"' in html and 'aria-label="Authorize measurement Temperature" title="Authorize measurement"' in html
    assert html.count('value="mapping_approve"') == 1 and 'value="mapping_revoke"' not in html
    assert 'name="confirm" type="checkbox"' not in html
    for form_action, operation, extra in (("mapping_approve", "approve", {}), ("mapping_reapprove", "reapprove", {}),
                                          ("mapping_revoke", "revoke", {"confirm": "yes"})):
        response = client.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": form_action,
            "provider_id": "node", "mapping_id": "temperature-1", "revision": "r", **extra})
        assert response.status_code == 302
        assert service.calls[-1] == ("mapping", {"provider_id": "node", "mapping_id": "temperature-1", "revision": "r", "action": operation})
    rejected = client.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "mapping_revoke",
        "provider_id": "node", "mapping_id": "temperature-1", "revision": "r"})
    assert rejected.status_code == 302 and service.calls[-1][1]["action"] == "revoke"


def test_authorized_measurement_has_one_confirmed_revoke_icon(tmp_path):
    client, service = authenticated(tmp_path)
    service.devices[0]["mappings"] = [{"id": "temperature-1", "entity_key": 1, "entity_type": "numeric_sensor",
        "display_name": "Temperature", "quantity": "temperature_c", "unit": "c", "enabled": True,
        "authorization": "authorized", "stale_after_seconds": 30}]
    page = client.get("/configuration/esphome"); html = page.get_data(as_text=True)
    assert html.count('value="mapping_revoke"') == 1
    assert 'aria-label="Revoke authorization" title="Revoke authorization"' in html
    assert 'name="confirm" value=""' in html and 'name="confirm" type="checkbox"' not in html
    form = re.search(r'<form[^>]*data-esphome-revoke-form[^>]*>(.*?)</form>', html).group(1)
    assert 'name="csrf_token"' in form and 'name="revision"' in form
    assert 'name="provider_id" value="node"' in form and 'name="mapping_id" value="temperature-1"' in form
    assert b"window.confirm" in client.get("/static/esphome.js").data
    rejected = client.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "mapping_revoke",
        "provider_id": "node", "mapping_id": "temperature-1", "revision": "r", "confirm": ""})
    assert rejected.status_code == 302 and service.calls == []


@pytest.mark.parametrize("inventory,connection,observation", [
    ([], "unavailable", None),
    ([{"key": 1, "name": "Temperature", "entity_type": "SensorInfo"}], "disconnected",
     {"value": None, "unit": "c", "status": "stale", "available": False, "fresh": False,
      "age_seconds": 31.0, "authorization": "authorized"}),
])
def test_authorized_measurement_remains_revocable_without_fresh_inventory_or_observation(
        tmp_path, inventory, connection, observation):
    client, service = authenticated(tmp_path)
    service.devices[0]["inventory"] = inventory
    service.devices[0]["diagnostics"] = {"connection": connection}
    service.devices[0]["mappings"] = [{"id": "saved-1", "entity_key": 1, "entity_type": "numeric_sensor",
        "display_name": "Saved temperature", "quantity": "temperature_c", "unit": "c", "enabled": True,
        "authorization": "authorized", "stale_after_seconds": 30, "observation": observation}]

    html = client.get("/configuration/esphome").get_data(as_text=True)

    assert 'data-esphome-mapping-id="saved-1"' in html
    assert 'data-esphome-measurement-authorization>Authorized</span>' in html
    assert html.count('value="mapping_revoke"') == 1
    assert 'aria-label="Revoke authorization" title="Revoke authorization"' in html
    assert 'value="mapping_approve"' not in html
    assert '>—</span>' in html


def test_authorization_rendering_distinguishes_eligibility_pending_and_awaiting_observation(tmp_path):
    client, service = authenticated(tmp_path)
    def mapping(key, authorization, eligible=False, observation=None):
        item = {"id": f"mapping-{key}", "entity_key": key, "entity_type": "numeric_sensor", "display_name": f"Mapping {key}",
                "quantity": "temperature_c", "unit": "c", "enabled": authorization == "authorized", "stale_after_seconds": 30,
                "authorization": authorization, "authorization_eligible": eligible}
        if observation is not None: item["observation"] = observation
        return item
    service.devices[0]["inventory"] = [{"key": 1, "name": "Eligible", "entity_type": "SensorInfo"},
                                         {"key": 2, "name": "Pending", "entity_type": "SensorInfo"},
                                         {"key": 3, "name": "Disconnected", "entity_type": "SensorInfo"},
                                         {"key": 4, "name": "Ineligible", "entity_type": "SensorInfo"}]
    service.devices[0]["mappings"] = [mapping(1, "unauthorized", True), mapping(2, "pending_reconciliation"),
                                        mapping(3, "authorized"), mapping(4, "unauthorized")]
    html = client.get("/configuration/esphome").get_data(as_text=True)
    assert html.count('value="mapping_approve"') == 1
    assert 'aria-label="Authorize measurement Mapping 1" title="Authorize measurement"' in html
    assert html.count('value="mapping_revoke"') == 1
    assert 'Authorization is pending runtime reconciliation; no observation is available.' in html
    assert 'Awaiting accepted observation.' in html and 'Revoke authorization' in html


@pytest.mark.parametrize("message", ["Configuration changed. Reload before saving.",
                                      "ESPHome entity is not available in the authenticated inventory.",
                                      "ESPHome device is not configured.",
                                      "ESPHome providers could not be applied."])
def test_authorization_route_displays_sanitized_backend_errors(tmp_path, message):
    client, service = authenticated(tmp_path)
    service.esphome_mapping_action = lambda _payload: (_ for _ in ()).throw(ApplicationError("safe_error", message, status=409))
    page = client.get("/configuration/esphome")
    response = client.post("/configuration/esphome/action", data={"csrf_token": csrf(page), "action": "mapping_approve",
        "provider_id": "node", "mapping_id": "mapping-1", "revision": "r"}, follow_redirects=True)
    assert response.status_code == 200 and message in response.get_data(as_text=True)
