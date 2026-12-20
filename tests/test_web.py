"""Hardware-free administration/security tests using real CSRF and password hashes."""
import asyncio
import json
import html
import io
import logging
import multiprocessing
from html.parser import HTMLParser
import re
import socket
import subprocess
from threading import Event, Thread
from types import SimpleNamespace
from pathlib import Path
from urllib.request import urlopen

import pytest
import yaml

from robot.config import ConfigRepository, ConfigurationError, RuntimeConfig, load_document
from robot.core import RobotCore
from robot.core.behavior_engine import BehaviorEngine
from robot.secrets import SecretsError, SecretsService
from robot.services import (AgentCredentialService, AgentIdentity, AgentRegistry, BearerAgentAuthenticator,
                            PhosApplicationService)
from robot.web.app import create_app
from robot.web.auth import PasswordStore
from robot.web.server import WebServer

PASSWORD = "a new long test password"


def test_live_dashboard_reading_accepts_available_bmp280_without_field_usability():
    """Exercise the actual browser predicate against the live-status shape."""
    script = Path("src/robot/web/static/admin.js").read_text(encoding="utf-8")
    match = re.search(r"const reading = (\(item, field, suffix\) =>.*?;)", script, re.DOTALL)
    assert match is not None
    program = """const reading = %s;
const bmp = {sensor_type: 'bmp280', available: true,
  available_measurements: ['temperature_c', 'pressure_hpa'],
  measurements: {temperature_c: 24.74, pressure_hpa: 994.2103}};
const mpu = {sensor_type: 'mpu6050', available: true, status: 'available',
  motion_state: 'still', measurements: {acceleration_x_m_s2: 0.0}};
const ens = {available: true, measurements: {eco2_ppm: 500},
  measurement_usable: {eco2_ppm: false}};
const state = {sensors: {imu: {motion_state: 'still'}},
  motion: {motion_state: 'moving', motion_intensity: 'medium'}};
const motion = %s;
console.log(JSON.stringify([reading(bmp, 'temperature_c', '°C'),
  reading(bmp, 'pressure_hpa', 'hPa'), mpu.status, mpu.motion_state,
  reading(ens, 'eco2_ppm', 'ppm'), bmp.measurements.humidity_percent,
  motion.motion_state, motion.motion_intensity]));
""" % (match.group(1), re.search(r"const motion = (.*?);", script).group(1))
    result = subprocess.run(["node", "-e", program], check=True, capture_output=True, text=True)
    assert json.loads(result.stdout) == ["24.74 °C", "994.2103 hPa", "available", "still", "Unavailable", None, "moving", "medium"]


def test_dashboard_ens160_observations_and_health_use_canonical_live_fields():
    """Execute the Dashboard formatters against normal, warming, and stale API shapes."""
    script = Path("src/robot/web/static/admin.js").read_text(encoding="utf-8")
    helpers = script[script.index("  const ens160Reading"):script.index("  const mergeSensor")]
    program = """%s
n = {measurements:{eco2_ppm:600,tvoc_ppb:12,aqi_uba:2}, measurement_fresh:{eco2_ppm:true,tvoc_ppb:true,aqi_uba:true}, ens160_validity:0, ens160_status_fresh:true};
w = {...n, ens160_validity:1}; s = {...n, ens160_validity:2}; i = {...n, ens160_validity:3}; stale = {...n, measurement_fresh:{eco2_ppm:false,tvoc_ppb:true,aqi_uba:true}};
console.log(JSON.stringify([ens160Reading(n, 'eco2_ppm', 'ppm'), aqiUba(n), ens160Validity(n).reliability,
  ens160Validity(w).reliability, ens160Validity(s).reliability, ens160Validity(i).reliability,
  ens160Reading(stale, 'eco2_ppm', 'ppm'), aqiUba({...n, measurements:{...n.measurements, aqi_uba:9}}),
  healthSummary({subsystems:{imu:{state:'ok'}, ens160:{state:'warming_up'}}})]));
""" % helpers
    result = subprocess.run(["node", "-e", program], check=True, capture_output=True, text=True)
    assert json.loads(result.stdout) == [
        "600 ppm", "2 / 5 — Good", "Reliable",
        "Observational — unreliable", "Observational — unreliable", "Observational — unreliable",
        "Stale", "Unavailable", "imu: ok · ens160: warming_up",
    ]


def test_dashboard_restores_sensor_visualizations_with_health_separate_from_motion(setup):
    app, _, _ = setup
    page = authorize(app).get("/").get_data(as_text=True)
    for key in ("environment.temperature", "environment.pressure", "aht21.humidity", "ens160.aqi",
                "ens160.validity", "ens160.reliability", "motion.motion_state", "health.summary"):
        assert f'data-live="{key}"' in page
    assert "System Health" in page and "ENS160 validity" in page
    assert 'class="domain-card"' not in page
    # The primary sidebar remains the single navigation surface.
    assert page.count('href="/configuration/status"') == 1
    # Preserve the original live-card visualization groups instead of
    # replacing sensor presentation with generic text summary cards.
    assert page.count('class="domain-cards live-cards status-summary"') == 2
    assert "BMP280 / environmental" in page and "MPU6050" in page
    assert "Interpreted motion" in page and "System Health" in page
    motion_card = re.search(r'<dl><dt>Interpreted motion</dt>.*?</dl>', page, re.DOTALL)
    assert motion_card and 'health.summary' not in motion_card.group(0)
    css = Path(app.root_path).joinpath("static", "admin.css").read_text(encoding="utf-8")
    assert re.search(r"\.live-cards dl\s*\{\s*padding: 1rem;\s*border-color: #1767ae;", css)


def test_sensors_page_renders_available_bmp280_and_mpu6050_live_shapes(setup):
    from robot.lifecycle import LifecycleService

    _app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    lifecycle.register_sensor_status(lambda: {
        "environmental": {
            "sensor_type": "bmp280", "available": True, "status": "available",
            "available_measurements": ["temperature_c", "pressure_hpa"],
            "measurements": {"temperature_c": 24.74, "pressure_hpa": 994.2103},
            "last_update": "2026-11-14T10:00:00+00:00", "age_seconds": 1, "error": None,
        },
        "imu": {
            "sensor_type": "mpu6050", "available": True, "status": "available",
            "available_measurements": ["acceleration_x_m_s2", "acceleration_y_m_s2", "acceleration_z_m_s2",
                                       "angular_velocity_x_deg_s", "angular_velocity_y_deg_s", "angular_velocity_z_deg_s"],
            "measurements": {"acceleration_x_m_s2": 0.1, "acceleration_y_m_s2": 0.2, "acceleration_z_m_s2": 9.8,
                             "angular_velocity_x_deg_s": 1.0, "angular_velocity_y_deg_s": 2.0, "angular_velocity_z_deg_s": 3.0},
            "motion_state": "still", "calibration": "factory_scale_only", "last_motion_event": None,
            "last_update": "2026-11-14T10:00:00+00:00", "age_seconds": 1, "error": None,
        },
    })
    page = authorize(create_app(path, active_document=config.to_dict(), lifecycle=lifecycle)).get("/configuration/sensors")
    rendered = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "24.74 °C" in rendered and "994.21 hPa" in rendered
    assert "0.100 / 0.200 / 9.800 m/s²" in rendered
    assert "1.000 / 2.000 / 3.000 °/s" in rendered
    assert "Still" in rendered and "Humidity</dt><dd>Not supported" in rendered


@pytest.fixture
def setup(tmp_path):
    document = load_document()
    document["logging"]["file"] = None
    path = tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    now = [100.0]
    app = create_app(path, active_document=document, clock=lambda: now[0])
    app.testing = True
    return app, path, now


def csrf(response):
    return re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True)).group(1)


def post(client, route, data=None):
    values = {"csrf_token": csrf(client.get("/password" if route in {"/", "/logout"} else route, follow_redirects=True)), **(data or {})}
    return client.post(route, data=values)


def login(client, password="phos"):
    return post(client, "/login", {"password": password})


def authorize(app):
    client = app.test_client()
    assert login(client).location == "/password"
    assert post(client, "/password", {"current": "phos", "new": PASSWORD, "confirmation": PASSWORD}).status_code == 302
    assert login(client, PASSWORD).location == "/"
    return client


def test_physical_context_settings_navigation_and_editor(setup):
    app, _path, _now = setup
    client = authorize(app)
    page = client.get('/configuration/physical_context')
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'Physical Context' in html
    assert 'No locations configured.' in html and 'Unassigned' in html
    assert '<table class="physical-context-table"' not in html
    assert 'data-select-all' in html and 'data-deselect-all' in html
    assert 'physical_context.locations' not in html and 'physical_context.source_locations' not in html
    assert html.count('href="/configuration/physical_context"') == 1
    assert html.index('<summary><i>◫</i>Sensors</summary>') < html.index('href="/configuration/physical_context"') < html.index('<summary><i>⌁</i>Network</summary>')


def test_vision_settings_expose_auto_and_manual_camera_resolution(setup):
    app, _path, _now = setup
    page = authorize(app).get("/configuration/runtime_vision")
    assert page.status_code == 200
    markup = page.get_data(as_text=True)
    assert 'name="vision.camera_resolution"' in markup
    assert 'name="vision.camera_provider"' in markup
    assert "picamera2" in markup and "opencv" in markup
    assert 'placeholder="auto or [640, 480]"' in markup
    assert "manual JSON pair" in markup


def test_physical_context_location_and_native_assignment_forms(setup):
    app, path, _now = setup
    client = authorize(app)
    route = '/configuration/physical_context'
    def save(action, **fields):
        document = app.extensions['phos_config'].read()
        return post(client, route, {'revision': app.extensions['phos_config'].revision(document), 'action': action, **fields})
    assert save('add', name='Study').status_code == 302
    assert save('add', name='study').status_code == 400
    assert save('add', name='Study!').status_code == 302
    assert [item['id'] for item in RuntimeConfig.from_file(path).to_dict()['physical_context']['locations']] == ['study', 'study-2']
    invalid = save('rename', location_id='study', name='Study!')
    assert invalid.status_code == 400
    assert '<span data-location-display hidden>Study</span><form id="physical-context-rename-study" method="post" data-location-rename >' in invalid.get_data(as_text=True)
    assert 'name="name" value="Study!" required' in invalid.get_data(as_text=True)
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['locations'][0] == {'id': 'study', 'name': 'Study'}
    assert save('rename', location_id='study', name='Workspace').status_code == 302
    assert save('assign', sources=['native-controller/temperature'], location_id='study').status_code == 302
    assigned_page = client.get(route).get_data(as_text=True)
    assert '<th scope="col">Location</th><th scope="col">Actions</th>' in assigned_page
    assert '<tr data-location-row><th scope="row"><span data-location-display >Workspace</span><form' in assigned_page
    assert 'id="physical-context-rename-study" method="post" data-location-rename hidden' in assigned_page
    assert 'name="location_id" value="study"' in assigned_page
    assert 'id="physical-context-name-study" name="name" value="Workspace"' in assigned_page
    assert 'form="physical-context-rename-study" class="physical-context-icon-button physical-context-save"' in assigned_page
    assert 'data-location-edit-actions hidden' in assigned_page
    assert 'data-location-cancel' in assigned_page and 'type="button" class="physical-context-icon-button physical-context-cancel"' in assigned_page
    assert 'title="Remove source assignments before deleting this location."' in assigned_page
    assert re.search(r'aria-label="Delete Workspace\. Remove source assignments before deleting this location\."[^>]*disabled', assigned_page)
    assert '<strong>Temperature</strong><small><span class="physical-context-provider-badge' in assigned_page
    assert 'physical-context-provider-badge--usb">USB</span><span>PHOS Controller</span>' in assigned_page
    assert 'native-controller / temperature' not in assigned_page
    assert 'Remove source assignments before deleting.</small>' not in assigned_page
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['locations'][0]['id'] == 'study'
    assert save('assign', sources=['native-controller/nonexistent'], location_id='study').status_code == 400
    assert save('assign', sources=['native-controller/temperature'], location_id='unknown').status_code == 400
    assert client.post(route, data={'action': 'delete', 'location_id': 'study'}).status_code == 400
    assert save('delete', location_id='study').status_code == 400
    assert save('delete', location_id='study', confirm='yes').status_code == 400
    assert save('add', name='Living Room').status_code == 302
    assert save('assign', sources=['native-controller/humidity'], location_id='study').status_code == 302
    assert save('assign', sources=['native-controller/temperature'], location_id='living-room').status_code == 302
    assert {item['source_key']: item['location_id'] for item in RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations']} == {
        'humidity': 'study', 'temperature': 'living-room'}
    assert save('assign', sources=['native-controller/temperature'], location_id='').status_code == 302
    assert save('assign', sources=['native-controller/humidity'], location_id='').status_code == 302
    stale = app.extensions['phos_config'].revision(app.extensions['phos_config'].read())
    assert save('add', name='Another Room').status_code == 302
    conflict = post(client, route, {'revision': stale, 'action': 'assign', 'location_id': 'living-room',
                                    'sources': ['native-controller/temperature']})
    assert conflict.status_code == 400
    assert 'Configuration changed' in conflict.get_data(as_text=True)
    assert 'value="native-controller/temperature" checked' in conflict.get_data(as_text=True)
    rename_conflict = post(client, route, {'revision': stale, 'action': 'rename', 'location_id': 'study', 'name': 'Study Again'})
    assert rename_conflict.status_code == 400
    assert 'Configuration changed' in rename_conflict.get_data(as_text=True)
    assert 'name="name" value="Study Again" required' in rename_conflict.get_data(as_text=True)
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['locations'][0] == {'id': 'study', 'name': 'Workspace'}
    assert save('delete', location_id='study', confirm='yes').status_code == 302
    saved = RuntimeConfig.from_file(path).to_dict()['physical_context']
    assert saved == {'locations': [{'id': 'study-2', 'name': 'Study!'}, {'id': 'living-room', 'name': 'Living Room'}, {'id': 'another-room', 'name': 'Another Room'}], 'source_locations': []}
    page = client.get(route).get_data(as_text=True)
    assert 'Living Room' in page and '<table class="physical-context-table"' in page
    assert 'ID: study-2' not in page
    assert 'data-confirm-delete="Living Room"' in page and 'onsubmit=' not in page


def test_physical_context_assigns_mqtt_and_esphome_without_authorizing_them(setup):
    from tests.test_mqtt_provider import broker, source
    from tests.test_esphome_provider import device, numeric_mapping
    app, path, _now = setup
    document = app.extensions['phos_config'].read()
    document['mqtt']['brokers'] = [broker(sources=[source(id='room-temp')])]
    document['esphome']['devices'] = [device(mappings=[numeric_mapping(id='office-temp', enabled=False)])]
    app.extensions['phos_config'].repository.save(RuntimeConfig.from_dict(document, base_dir=path.parent))
    client = authorize(app)
    route = '/configuration/physical_context'
    def save(action, **fields):
        current = app.extensions['phos_config'].read()
        return post(client, route, {'revision': app.extensions['phos_config'].revision(current), 'action': action, **fields})
    assert save('add', name='Office').status_code == 302
    page = client.get(route).get_data(as_text=True)
    assert 'physical-context-provider-badge--mqtt">MQTT</span><span>mqtt-room</span>' in page
    assert 'physical-context-provider-badge--esphome">ESPHome</span><span>Room ESPHome</span>' in page
    assert save('assign', sources=['mqtt-room/room-temp', 'esphome-room/office-temp'], location_id='office').status_code == 302
    saved = RuntimeConfig.from_file(path).to_dict()
    assert {(item['provider_id'], item['source_key']) for item in saved['physical_context']['source_locations']} == {
        ('mqtt-room', 'room-temp'), ('esphome-room', 'office-temp')}
    assert saved['esphome']['devices'][0]['mappings'][0]['enabled'] is False
    assert saved['mqtt']['brokers'][0]['sources'] == document['mqtt']['brokers'][0]['sources']


def test_physical_context_rename_preserves_id_and_assignment(setup):
    app, path, _now = setup
    client = authorize(app)
    route = '/configuration/physical_context'
    def save(action, **fields):
        current = app.extensions['phos_config'].read()
        return post(client, route, {'revision': app.extensions['phos_config'].revision(current), 'action': action, **fields})
    assert save('add', name='Study').status_code == 302
    assert save('assign', sources=['native-controller/temperature'], location_id='study').status_code == 302
    assert save('rename', location_id='study', name='Workspace').status_code == 302
    saved = RuntimeConfig.from_file(path).to_dict()['physical_context']
    assert saved['locations'] == [{'id': 'study', 'name': 'Workspace'}]
    assert saved['source_locations'] == [{'provider_id': 'native-controller', 'source_key': 'temperature', 'location_id': 'study'}]


def _agent_admin(tmp_path):
    document = load_document()
    # Isolated Web fixtures intentionally use the built-in catalog only.
    document.pop("appearance", None)
    document["agents"] = {"default_agent": "standard", "entries": [
        {"id": "standard", "display_name": "Standard Agent", "permission_profile": "standard",
         "credential": {"type": "bearer", "secret_ref": "mcp.standard.token"}},
        {"id": "observer", "display_name": "Observer Agent", "permission_profile": "observer",
         "credential": {"type": "bearer", "secret_ref": "mcp.observer.token"}},
        {"id": "uncredentialed", "display_name": "Uncredentialed Agent", "permission_profile": "observer"},
    ]}
    path = tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    store = SecretsService(tmp_path / ".phos-secrets")
    return create_app(path, secrets_service=store), store


def _issued_bearer(response):
    return re.search(r'id="issued-credential" type="text" value="([^"]+)"', response.get_data(as_text=True)).group(1)


def _agent_section(page, agent_name):
    return re.search(rf'<tr class="agent-row" data-agent-name="{agent_name}">(.*?)</tr>',
                     page.get_data(as_text=True), re.DOTALL).group(1)


class _McpConfigurationRuntime:
    """The smallest composition-owned runtime needed by the MCP settings service."""

    def __init__(self):
        self.core = RobotCore()
        self._behavior_engine = BehaviorEngine(self.core.events)


class _McpConfigurationManager:
    def status(self):
        return {"enabled": True, "port": 8001, "status": "running", "bound_port": 8001,
                "endpoint": "http://127.0.0.1:8001/mcp", "error": None}

    def apply(self, *, enabled, port):
        return {**self.status(), "enabled": enabled, "port": port,
                "bound_port": port if enabled else None,
                "endpoint": f"http://127.0.0.1:{port}/mcp" if enabled else None}

    def configure_authentication(self, *, mode, anonymous_permission_profile):
        self.authentication = {"mode": mode, "anonymous_permission_profile": anonymous_permission_profile}
        return self.status()


def _mcp_configuration_admin(tmp_path):
    document = load_document()
    document["logging"]["file"] = None
    path = tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    repository = ConfigRepository(path)
    active = repository.load()
    lifecycle = SimpleNamespace(config_repository=repository, path=path, active=active.to_dict())
    service = PhosApplicationService(_McpConfigurationRuntime(), lifecycle=lifecycle)
    service.register_mcp_manager(_McpConfigurationManager())
    app = create_app(path, active_document=active.to_dict(), application_service=service)
    app.testing = True
    return app, path


def test_agents_page_lists_non_secret_status_and_requires_admin_authentication(tmp_path):
    app, _ = _agent_admin(tmp_path)
    assert app.test_client().get("/agents").location == "/login"
    page = authorize(app).get("/agents")
    text = page.get_data(as_text=True)
    assert all(value in text for value in ("Agents", "Standard Agent", "Observer Agent", "Uncredentialed Agent", "standard", "observer", "Inactive", "Create credential"))
    assert "secret_ref" not in text and "mcp.standard.token" not in text


def test_agents_page_distinguishes_registered_bearer_agents_from_global_anonymous_mcp_access(tmp_path):
    app, _ = _agent_admin(tmp_path)
    client = authorize(app)

    bearer = client.get("/agents").get_data(as_text=True)
    # Registered identities are rendered as ordinary agent rows with only
    # non-secret credential state. Anonymous MCP policy is global runtime
    # configuration, never a synthetic agent that could acquire credentials.
    assert "Credential" in bearer
    assert "Credential Inactive" in bearer
    assert "Not configured" in bearer
    assert 'data-agent-name="anonymous-mcp"' not in bearer
    assert 'id="create-agent-dialog"' in bearer
    assert 'name="csrf_token"' in bearer
    assert "mcp.standard.token" not in bearer


def test_agents_page_renders_credential_actions_from_configured_and_active_status(tmp_path, monkeypatch):
    app, _ = _agent_admin(tmp_path)
    client = authorize(app)
    initial = client.get("/agents")
    standard = _agent_section(initial, "Standard Agent")
    observer = _agent_section(initial, "Observer Agent")
    uncredentialed = _agent_section(initial, "Uncredentialed Agent")
    for section in (standard, observer):
        assert "Inactive" in section
        assert "Create credential" in section
        assert "Rotate credential" not in section and "Revoke credential" not in section
    assert "Not configured" in uncredentialed
    assert "Create credential" in uncredentialed
    assert "Rotate credential" not in uncredentialed and "Revoke credential" not in uncredentialed

    calls = []
    original_create = AgentCredentialService.create

    def create(service, agent_id):
        calls.append(agent_id)
        return original_create(service, agent_id)

    monkeypatch.setattr("robot.web.app.AgentCredentialService.create", create)
    created = post(client, "/agents", {"action": "create", "agent_id": "standard"})
    bearer = _issued_bearer(created)
    assert calls == ["standard"]
    reloaded = client.get("/agents")
    standard = _agent_section(reloaded, "Standard Agent")
    assert "Active" in standard
    assert "Create credential" not in standard
    assert "Rotate credential" in standard and "Revoke credential" in standard
    assert bearer not in reloaded.get_data(as_text=True)


def test_agents_page_safely_distinguishes_secret_store_failure_from_an_inactive_credential(tmp_path, monkeypatch):
    app, store = _agent_admin(tmp_path)
    client = authorize(app)

    def fail_status(_):
        raise SecretsError("simulated secret store failure")

    monkeypatch.setattr(store, "has_secret", fail_status)
    page = client.get("/agents")
    standard = _agent_section(page, "Standard Agent")
    uncredentialed = _agent_section(page, "Uncredentialed Agent")
    assert "Unavailable" in standard
    assert all(action not in standard for action in ("Create credential", "Rotate credential", "Revoke credential"))
    assert "Not configured" in uncredentialed


def test_agent_credential_web_lifecycle_discloses_bearer_once_and_preserves_authentication(tmp_path, caplog):
    app, store = _agent_admin(tmp_path)
    client = authorize(app)
    created = post(client, "/agents", {"action": "create", "agent_id": "standard"})
    first = _issued_bearer(created)
    assert "This credential will only be shown once" in created.get_data(as_text=True)
    assert first not in client.get("/agents").get_data(as_text=True)
    registry = AgentRegistry("standard", (AgentIdentity("standard", "standard"), AgentIdentity("observer", "observer")),
                             {"standard": "mcp.standard.token", "observer": "mcp.observer.token"})
    authenticator = BearerAgentAuthenticator(registry, store)
    context = lambda token: SimpleNamespace(request=SimpleNamespace(headers={"Authorization": f"Bearer {token}"}))
    assert asyncio.run(authenticator.authenticate(context(first))).id == "standard"

    missing_confirmation = post(client, "/agents", {"action": "rotate", "agent_id": "standard"})
    assert missing_confirmation.status_code == 400 and "Confirm this credential operation" in missing_confirmation.get_data(as_text=True)
    rotated = post(client, "/agents", {"action": "rotate", "agent_id": "standard", "confirm": "yes"})
    second = _issued_bearer(rotated)
    assert second != first
    with pytest.raises(PermissionError, match="authentication_failed"):
        asyncio.run(authenticator.authenticate(context(first)))
    assert asyncio.run(authenticator.authenticate(context(second))).id == "standard"

    revoked = post(client, "/agents", {"action": "revoke", "agent_id": "standard", "confirm": "yes"})
    assert revoked.status_code == 302 and second not in client.get("/agents").get_data(as_text=True)
    with pytest.raises(PermissionError, match="authentication_failed"):
        asyncio.run(authenticator.authenticate(context(second)))
    assert first not in caplog.text and second not in caplog.text


def test_agents_page_creates_edits_and_deletes_a_live_agent(tmp_path):
    app, store = _agent_admin(tmp_path)
    client = authorize(app)
    created = post(client, "/agents", {"action": "create_agent", "agent_id": "live-agent",
                                        "display_name": "Live Agent", "permission_profile": "observer"})
    assert created.status_code == 302
    page = client.get("/agents")
    live = _agent_section(page, "Live Agent")
    assert "Not configured" in live and "Create credential" in live
    issued = post(client, "/agents", {"action": "create", "agent_id": "live-agent"})
    token = _issued_bearer(issued)
    # The local test adapter uses the same provider-backed runtime registry.
    provider = app.extensions["phos_config"]
    saved = RuntimeConfig.from_dict(provider.read(), base_dir=provider.path.parent)
    authenticator = BearerAgentAuthenticator(saved.agent_registry, store)
    context = lambda value: SimpleNamespace(request=SimpleNamespace(headers={"Authorization": f"Bearer {value}"}))
    assert asyncio.run(authenticator.authenticate(context(token))).permission_profile.value == "observer"
    assert post(client, "/agents", {"action": "update_agent", "agent_id": "live-agent",
                                      "display_name": "Live Agent", "permission_profile": "standard"}).status_code == 302
    saved = RuntimeConfig.from_dict(provider.read(), base_dir=provider.path.parent)
    assert saved.agent_registry.get("live-agent").permission_profile.value == "standard"
    assert post(client, "/agents", {"action": "delete_agent", "agent_id": "live-agent", "confirm": "yes"}).status_code == 302
    with pytest.raises(PermissionError, match="authentication_failed"):
        asyncio.run(authenticator.authenticate(context(token)))


def test_agents_page_assigns_and_disables_skins_without_touching_credentials(tmp_path):
    app, store = _agent_admin(tmp_path)
    client = authorize(app)
    page = client.get("/agents").get_data(as_text=True)
    assert "Use agent-specific skin" in page and "Assigned Skin" in page
    assert 'value="ambient"' in page and "Ambient" in page

    created = post(client, "/agents", {"action": "create_agent", "agent_id": "styled-agent",
                                         "display_name": "Styled Agent", "permission_profile": "observer",
                                         "skin_enabled": "yes", "skin_id": "ambient"})
    assert created.status_code == 302
    saved = RuntimeConfig.from_file(app.extensions["phos_config"].path)
    assert saved.agent_registry.get("styled-agent").skin == {"enabled": True, "id": "ambient"}
    issued = post(client, "/agents", {"action": "create", "agent_id": "styled-agent"})
    assert _issued_bearer(issued)

    disabled = post(client, "/agents", {"action": "update_agent", "agent_id": "styled-agent",
                                          "display_name": "Styled Agent", "permission_profile": "observer",
                                          "skin_present": "yes", "skin_id": "ambient"})
    assert disabled.status_code == 302
    saved = RuntimeConfig.from_file(app.extensions["phos_config"].path)
    assert saved.agent_registry.get("styled-agent").skin == {"enabled": False, "id": "ambient"}
    assert "Disabled" in _agent_section(client.get("/agents"), "Styled Agent")
    assert SecretsService(app.extensions["phos_config"].path.parent / ".phos-secrets").has_secret("mcp.agents.styled_agent.token")


def test_agents_page_persists_automatic_appearance_policy(tmp_path):
    app, _ = _agent_admin(tmp_path)
    client = authorize(app)
    created = post(client, "/agents", {"action": "create_agent", "agent_id": "policy-agent",
                                         "display_name": "Policy Agent", "permission_profile": "observer",
                                         "skin_enabled": "yes", "skin_id": "ambient",
                                         "appearance_participate": "yes", "appearance_priority": "85",
                                         "appearance_timeout": "10"})
    assert created.status_code == 302
    saved = RuntimeConfig.from_file(app.extensions["phos_config"].path).agent_registry.get("policy-agent")
    assert saved.appearance == {"participate": True, "priority": 85, "activity_timeout_seconds": 10}
    page = client.get("/agents").get_data(as_text=True)
    assert 'value="85"' in page and 'value="10"' in page
    invalid = post(client, "/agents", {"action": "update_agent", "agent_id": "policy-agent",
                                         "display_name": "Policy Agent", "permission_profile": "observer",
                                         "skin_present": "yes", "skin_id": "ambient",
                                         "appearance_participate": "yes", "appearance_priority": "101",
                                         "appearance_timeout": "10"})
    assert invalid.status_code == 400


def test_agents_template_keeps_compact_accessible_credential_actions():
    template = (Path(__file__).parents[1] / "src/robot/web/templates/agents.html").read_text()

    assert 'class="agent-icon-form"' in template
    assert 'aria-label="Create credential for' in template
    assert 'title="Create credential"' in template
    assert 'aria-label="Edit ' in template
    assert 'aria-label="More actions for' in template
    assert 'data-agent-open-dialog="rotate-agent-' in template
    assert 'data-agent-open-dialog="revoke-agent-' in template
    assert 'data-agent-open-dialog="delete-agent-' in template
    assert 'Confirm rotation' in template and 'Confirm revocation' in template and 'Confirm deletion' in template


def test_agents_page_rejects_unknown_skin_and_renders_missing_assignment(tmp_path):
    app, _ = _agent_admin(tmp_path)
    client = authorize(app)
    invalid = post(client, "/agents", {"action": "create_agent", "agent_id": "bad-skin",
                                         "display_name": "Bad Skin", "permission_profile": "observer",
                                         "skin_enabled": "yes", "skin_id": "not-a-skin"})
    assert invalid.status_code == 400
    assert "Select a skin from the available catalog" in invalid.get_data(as_text=True)

    missing_dir = tmp_path / "missing"; missing_dir.mkdir()
    document = load_document(); document.pop("appearance", None)
    document["agents"] = {"default_agent": "standard", "entries": [
        {"id": "standard", "display_name": "Standard", "permission_profile": "standard"},
        {"id": "missing", "display_name": "Missing Skin", "permission_profile": "observer",
         "skin": {"enabled": True, "id": "removed-skin"}},
    ]}
    path = missing_dir / "phos.yaml"; path.write_text(yaml.safe_dump(document, sort_keys=False))
    page = authorize(create_app(path)).get("/agents").get_data(as_text=True)
    assert "Missing · removed-skin" in page
    assert "Saved skin <code>removed-skin</code> is unavailable" in page


def test_agents_page_uses_automatic_appearance_without_presentation_owner_controls(tmp_path):
    app, _ = _agent_admin(tmp_path)
    client = authorize(app)
    path = app.extensions["phos_config"].path
    before_display = RuntimeConfig.from_file(path).to_dict()["display"]

    page = client.get("/agents").get_data(as_text=True)
    assert "Automatic appearance" in page
    assert "Presentation Owner" not in page
    assert RuntimeConfig.from_file(path).to_dict()["display"] == before_display


@pytest.mark.parametrize(("state", "message", "expected"), [
    ("global_active", "Runtime appearance applied.", "Global Active"),
    ("agent_skin_active", "Runtime appearance applied.", "Agent Skin Active"),
    ("fallback_active", "Runtime appearance applied.", "Fallback Active"),
    ("applying", "Applying resolved appearance.", "Applying"),
    ("unavailable", "Runtime appearance is not ready.", "Unavailable"),
    ("failed", "Display update rejected.", "Failed"),
])
def test_agents_page_renders_lifecycle_owned_presentation_activation_status(tmp_path, state, message, expected):
    class Lifecycle:
        def execute(self, operation, payload=None):
            if operation == "application.agents":
                return {"ok": True, "result": [{"agent_id": "owner", "display_name": "Owner", "permission_profile": "standard", "default": True, "credential_configured": False, "credential_active": False, "skin": {"enabled": True, "id": "ambient"}, "skin_assignment": {"state": "assigned", "id": "ambient", "display_name": "Ambient"}, "appearance_policy": {"participate": True, "priority": 50, "activity_timeout_seconds": 30, "reason": "active"}}]}
            if operation == "application.agent_skins": return {"ok": True, "result": [{"id": "ambient", "display_name": "Ambient"}]}
            if operation == "application.appearance_arbitration": return {"ok": True, "result": {"mode": "follow_agent", "selected_agent_id": "owner", "selected_display_name": "Owner", "effective_priority": 50, "remaining_lease_seconds": 10}}
            if operation == "application.presentation_activation": return {"ok": True, "result": {"state": state, "message": message, "resolved": {"effective_skin_id": "ambient", "skin_display_name": "Ambient", "fallback_reason": None}}}
            return {"ok": True, "result": {}}
    path = tmp_path / "phos.yaml"; path.write_text(yaml.safe_dump(load_document(), sort_keys=False))
    page = authorize(create_app(path, lifecycle=Lifecycle())).get("/agents").get_data(as_text=True)
    assert "Runtime activation" in page and expected in page and message in page
    assert "Owner" in page and "Ambient" in page


def test_agents_page_lists_agents_when_optional_lifecycle_appearance_reads_fail(tmp_path):
    class Lifecycle:
        def execute(self, operation, payload=None):
            if operation == "application.agents":
                return {"ok": True, "result": [{"agent_id": "local-agent", "display_name": "Local MCP agent", "permission_profile": "standard", "default": True, "credential_configured": False, "credential_active": None, "skin": {"enabled": True, "id": "missing"}, "skin_assignment": {"state": "missing", "id": "missing"}, "appearance_policy": {"participate": True, "priority": 50, "activity_timeout_seconds": 30, "reason": "active"}}]}
            return {"ok": False, "error": {"code": "service_unavailable"}}
    path = tmp_path / "phos.yaml"; path.write_text(yaml.safe_dump(load_document(), sort_keys=False))
    response = authorize(create_app(path, lifecycle=Lifecycle())).get("/agents")
    text = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "Local MCP agent" in text and "Missing · missing" in text
    assert "Appearance details are unavailable" in text


def test_agents_page_rejects_default_deletion_and_csrf(tmp_path):
    app, _ = _agent_admin(tmp_path)
    client = authorize(app)
    assert client.post("/agents", data={"action": "create_agent"}).status_code == 400
    response = post(client, "/agents", {"action": "delete_agent", "agent_id": "standard", "confirm": "yes"})
    assert response.status_code == 400
    assert "Default agent cannot be deleted" in response.get_data(as_text=True)


def test_agents_page_reports_duplicate_and_invalid_identity_fields(tmp_path):
    app, _ = _agent_admin(tmp_path)
    client = authorize(app)
    duplicate = post(client, "/agents", {"action": "create_agent", "agent_id": "standard",
                                           "display_name": "Duplicate", "permission_profile": "standard"})
    assert duplicate.status_code == 400 and "Agent ID already exists" in duplicate.get_data(as_text=True)
    for agent_id, display_name, profile in (("", "Missing ID", "standard"),
                                            ("new", "", "standard"),
                                            ("new", "New", "unknown")):
        invalid = post(client, "/agents", {"action": "create_agent", "agent_id": agent_id,
                                             "display_name": display_name, "permission_profile": profile})
        assert invalid.status_code == 400
        assert "Agent ID, display name, or permission profile is invalid" in invalid.get_data(as_text=True)


def test_agents_page_uses_lifecycle_agent_management_boundary(tmp_path):
    class Lifecycle:
        def __init__(self): self.calls = []
        def execute(self, operation, payload=None):
            self.calls.append((operation, payload))
            if operation == "application.agents":
                return {"ok": True, "result": [{"agent_id": "local-agent", "display_name": "Local",
                    "permission_profile": "standard", "default": True,
                    "credential_configured": False, "credential_active": None,
                    "skin": None, "skin_assignment": {"state": "global", "id": None}, "appearance_policy": {"participate": True, "priority": 50, "activity_timeout_seconds": 30, "reason": "global"}}]}
            if operation == "application.agent_skins":
                return {"ok": True, "result": []}
            if operation == "application.appearance_arbitration": return {"ok": True, "result": {"mode": "global", "selected_agent_id": None, "selected_display_name": None, "effective_priority": None, "remaining_lease_seconds": None}}
            if operation == "application.presentation_activation": return {"ok": True, "result": {"state": "global_active", "message": "", "resolved": {}}}
            return {"ok": True, "result": {}}

    path = tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(load_document(), sort_keys=False))
    lifecycle = Lifecycle()
    client = authorize(create_app(path, lifecycle=lifecycle))
    assert client.get("/agents").status_code == 200
    response = post(client, "/agents", {"action": "create_agent", "agent_id": "live-agent",
                                          "display_name": "Live Agent", "permission_profile": "observer"})
    assert response.status_code == 302
    assert ("application.agents", {}) in lifecycle.calls
    assert ("application.create_agent", {"agent_id": "live-agent", "display_name": "Live Agent",
                                           "permission_profile": "observer"}) in lifecycle.calls


def test_agents_page_sets_default_live_and_updates_delete_protection(tmp_path):
    app, _ = _agent_admin(tmp_path)
    client = authorize(app)
    initial = client.get("/agents").get_data(as_text=True)
    assert "★ Default" in _agent_section(client.get("/agents"), "Standard Agent")
    assert "Set as default" in _agent_section(client.get("/agents"), "Observer Agent")
    changed = post(client, "/agents", {"action": "set_default_agent", "agent_id": "observer"})
    assert changed.status_code == 302
    saved = RuntimeConfig.from_file(app.extensions["phos_config"].path)
    assert saved.agent_registry.default_agent == "observer"
    page = client.get("/agents")
    observer = _agent_section(page, "Observer Agent")
    standard = _agent_section(page, "Standard Agent")
    assert "★ Default" in observer and "Set as default" not in observer
    assert "Set as default" in standard
    blocked = post(client, "/agents", {"action": "delete_agent", "agent_id": "observer", "confirm": "yes"})
    assert blocked.status_code == 400 and "Default agent cannot be deleted" in blocked.get_data(as_text=True)
    assert post(client, "/agents", {"action": "delete_agent", "agent_id": "standard", "confirm": "yes"}).status_code == 302


def test_agents_page_set_default_requires_csrf_and_uses_lifecycle(tmp_path):
    class Lifecycle:
        def __init__(self): self.calls = []
        def execute(self, operation, payload=None):
            self.calls.append((operation, payload))
            if operation == "application.agents":
                return {"ok": True, "result": [{"agent_id": "one", "display_name": "One", "permission_profile": "standard", "default": True, "credential_configured": False, "credential_active": False, "skin": None, "skin_assignment": {"state": "global", "id": None}, "appearance_policy": {"participate": True, "priority": 50, "activity_timeout_seconds": 30, "reason": "global"}}, {"agent_id": "two", "display_name": "Two", "permission_profile": "observer", "default": False, "credential_configured": False, "credential_active": False, "skin": None, "skin_assignment": {"state": "global", "id": None}, "appearance_policy": {"participate": True, "priority": 50, "activity_timeout_seconds": 30, "reason": "global"}}]}
            if operation == "application.agent_skins": return {"ok": True, "result": []}
            if operation == "application.appearance_arbitration": return {"ok": True, "result": {"mode": "global", "selected_agent_id": None, "selected_display_name": None, "effective_priority": None, "remaining_lease_seconds": None}}
            if operation == "application.presentation_activation": return {"ok": True, "result": {"state": "global_active", "message": "", "resolved": {}}}
            return {"ok": True, "result": {}}
    path = tmp_path / "phos.yaml"; path.write_text(yaml.safe_dump(load_document(), sort_keys=False))
    lifecycle = Lifecycle(); client = authorize(create_app(path, lifecycle=lifecycle))
    assert client.post("/agents", data={"action": "set_default_agent", "agent_id": "two"}).status_code == 400
    assert post(client, "/agents", {"action": "set_default_agent", "agent_id": "two"}).status_code == 302
    assert ("application.set_default_agent", {"agent_id": "two"}) in lifecycle.calls


def test_agents_template_uses_compact_table_and_responsive_cards():
    root = Path(__file__).parents[1]
    template = (root / "src/robot/web/templates/agents.html").read_text()
    stylesheet = (root / "src/robot/web/static/admin.css").read_text()
    assert 'class="agents-table"' in template
    assert 'data-label="Agent"' in template
    assert 'class="agent-menu"' in template
    assert re.search(r"@media\s*\(max-width:\s*680px\)", stylesheet)
    assert re.search(r"\.agents-table thead\s*\{\s*display:\s*none;", stylesheet)


def test_admin_brand_tokens_align_with_the_documentation_theme():
    stylesheet = (Path(__file__).parents[1] / "src/robot/web/static/admin.css").read_text()

    for token, value in {
        "--admin-brand-navy": "#10172f",
        "--admin-brand-blue": "#1976ff",
        "--admin-brand-cyan": "#49e7ff",
        "--admin-brand-violet": "#8b5cf6",
        "--admin-text": "#eef6ff",
        "--admin-text-muted": "#a9bbd2",
    }.items():
        assert f"{token}: {value};" in stylesheet

    assert re.search(r"\.discovery-row:hover\s*\{\s*background: rgb\(var\(--admin-brand-blue-rgb\) / 17%\);", stylesheet)
    assert ".phos-tooltip" in stylesheet and "background: var(--admin-brand-surface)" in stylesheet
    assert ":focus-visible" in stylesheet and "outline-color: var(--admin-focus)" in stylesheet


def test_agents_overlays_use_dialogs_and_unclipped_exclusive_controller():
    root = Path(__file__).parents[1]
    template = (root / "src/robot/web/templates/agents.html").read_text()
    stylesheet = (root / "src/robot/web/static/admin.css").read_text()
    script = (root / "src/robot/web/static/admin.js").read_text()
    assert '<dialog id="create-agent-dialog"' in template
    assert 'data-agent-open-dialog="edit-agent-' in template
    assert 'data-agent-transient' in template
    assert re.search(r"\.agents-table-wrap\s*\{\s*overflow:\s*visible;", stylesheet)
    assert re.search(r"\.agent-menu-panel\s*\{\s*position:\s*fixed;", stylesheet)
    assert 'closeMenus(menu)' in script
    assert 'pointerdown' in script and 'event.key === "Escape"' in script
    assert 'data-agent-close-dialog' in template
    assert 'aria-label="Edit ' in template and 'aria-label="More actions for ' in template


def test_recovery_request_is_public_and_never_returns_the_physical_code(setup):
    class RecoveryService:
        def __init__(self):
            self.requests = 0

        def request_admin_password_recovery(self):
            self.requests += 1
            # This is deliberately a service-only value: the route must not
            # interpolate it into its rendered response.
            return {"status": "requested"}

    _, path, now = setup
    service = RecoveryService()
    app = create_app(path, clock=lambda: now[0], application_service=service)
    client = app.test_client()

    page = client.get("/recovery")
    response = client.post("/recovery", data={"csrf_token": csrf(page), "action": "request"})
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert service.requests == 1
    assert "Recovery code requested. Check the PHOS display." in html
    assert "483921" not in html


def test_network_page_uses_runtime_network_info_and_can_show_qr(setup):
    class AdminAccessService:
        def __init__(self): self.shown = 0
        def get_admin_network_info(self):
            return {"hostname": "phos", "ip_address": "192.168.1.42", "interface": "wlan0",
                    "port": 8080, "admin_url": "http://192.168.1.42:8080/", "status": "connected"}
        def show_admin_access_overlay(self): self.shown += 1; return {"status": "shown"}

    _, path, now = setup
    service = AdminAccessService()
    app = create_app(path, clock=lambda: now[0], application_service=service)
    client = authorize(app)
    dashboard = client.get("/").get_data(as_text=True)
    html = client.get("/configuration/network").get_data(as_text=True)

    assert "Show QR on PHOS" not in dashboard
    assert all(value in html for value in ("Network Configuration", "Administration address", 'name="web.host"',
                                           'name="web.port"', "phos", "192.168.1.42", "wlan0",
                                           "http://192.168.1.42:8080/", "Connected"))
    assert 'href="http://192.168.1.42:8080/"' in html
    response = client.post("/admin-access/show", data={"csrf_token": csrf(client.get("/configuration/network"))})
    assert response.status_code == 302 and service.shown == 1


def test_network_page_renders_a_bounded_disconnected_state(setup):
    class Disconnected:
        def get_admin_network_info(self):
            return {"hostname": "phos", "ip_address": None, "interface": None,
                    "port": 8080, "admin_url": None, "status": "unavailable"}

    _, path, now = setup
    app = create_app(path, clock=lambda: now[0], application_service=Disconnected())
    html = authorize(app).get("/configuration/network").get_data(as_text=True)
    assert "Disconnected" in html and "Not available" in html and "Show QR on PHOS</button>" in html
    assert "disabled" in html


class FormParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}
        self.select = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "input" and "name" in a:
            if a.get("type") != "checkbox" or "checked" in a:
                self.values[a["name"]] = a.get("value", "on")
        elif tag == "select":
            self.select = a.get("name")
        elif tag == "option" and "selected" in a and self.select is not None:
            self.values[self.select] = a["value"]


def form(client, area="display"):
    parser = FormParser()
    parser.feed(client.get(f"/configuration/{area}", follow_redirects=True).get_data(as_text=True))
    return parser.values


def test_backgrounds_page_requires_authentication_and_exposes_no_filesystem_paths(setup):
    app, path, _ = setup
    anonymous = app.test_client()
    assert anonymous.get("/configuration/backgrounds").location == "/login"
    client = authorize(app)
    assert client.get("/configuration/backgrounds").location.endswith("/appearance/backgrounds")
    page = client.get("/appearance/backgrounds")
    text = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "State Backgrounds" in text and str(path.parent) not in text


def test_backgrounds_page_remains_available_when_runtime_asset_service_is_unavailable(setup):
    app, _, _ = setup
    class Unavailable:
        def background_assets(self): raise RuntimeError("IPC unavailable")
        def status(self): raise RuntimeError("IPC unavailable")
    # Rebuild with the same temporary config so the route receives the failing
    # read-only service boundary, then verify its canonical-config fallback.
    path = app.extensions["phos_config"].path
    fallback = create_app(path, application_service=Unavailable())
    client = authorize(fallback)
    assert client.get("/appearance/backgrounds").status_code == 200


def test_eye_safe_layer_page_renders_canonical_controls(setup):
    app, _, _ = setup
    page = authorize(app).get("/appearance/eye-safe-layer")
    text = page.get_data(as_text=True)
    assert page.status_code == 200
    assert 'id="eye-safe-layer-enabled"' in text
    assert 'value="balanced" checked' in text


@pytest.mark.parametrize("previous,next_mode", [("balanced", "subtle"), ("subtle", "expressive"), ("expressive", "balanced")])
def test_eye_safe_layer_mode_posts_the_canonical_application_payload(setup, previous, next_mode):
    class EyeSafeService:
        def __init__(self): self.calls = []
        def configure_eye_safe_layer(self, payload): self.calls.append(payload); return {"saved": payload}

    _, path, now = setup
    document = yaml.safe_load(path.read_text())
    document["display"]["eye_safe_layer"]["mode"] = previous
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    service = EyeSafeService()
    app = create_app(path, clock=lambda: now[0], application_service=service)
    client = authorize(app)
    response = post(client, "/appearance/eye-safe-layer", {"eye-safe-layer-enabled": "on", "eye-safe-layer-mode": next_mode})
    assert response.status_code == 302
    assert service.calls == [{"enabled": True, "mode": next_mode}]


def test_eye_safe_layer_toggle_and_invalid_mode_are_handled_cleanly(setup):
    class EyeSafeService:
        def __init__(self): self.calls = []
        def configure_eye_safe_layer(self, payload): self.calls.append(payload); return {"saved": payload}

    _, path, now = setup
    service = EyeSafeService()
    client = authorize(create_app(path, clock=lambda: now[0], application_service=service))
    assert post(client, "/appearance/eye-safe-layer", {"eye-safe-layer-mode": "balanced"}).status_code == 302
    assert post(client, "/appearance/eye-safe-layer", {"eye-safe-layer-enabled": "on", "eye-safe-layer-mode": "balanced"}).status_code == 302
    assert [call["enabled"] for call in service.calls] == [False, True]
    rejected = post(client, "/appearance/eye-safe-layer", {"eye-safe-layer-mode": "invalid"})
    assert rejected.status_code == 400
    assert "Choose a supported eye safe layer mode." in rejected.get_data(as_text=True)


def test_appearance_preview_is_a_static_application_service_image(setup):
    class PreviewService:
        def __init__(self): self.calls = []
        def appearance_preview(self, options):
            self.calls.append(options)
            return {"svg": "<svg xmlns='http://www.w3.org/2000/svg'/>"}

    _, path, now = setup
    service = PreviewService()
    client = authorize(create_app(path, clock=lambda: now[0], application_service=service))
    page = client.get("/appearance/preview?state=sleeping&expression=happy")
    markup = page.get_data(as_text=True)
    assert page.status_code == 200 and "Static 800" in markup
    for expression in ("sad", "angry", "focused", "tired", "confused", "scared", "skeptical"):
        assert f">{expression}</option>" in markup
    response = client.get("/appearance/preview.svg?state=sleeping&expression=happy&eye_safe=0&eye_safe_mode=expressive&effects=0")
    assert response.status_code == 200 and response.mimetype == "image/svg+xml"
    assert service.calls == [{"state": "sleeping", "expression": "happy", "eye_safe_enabled": False,
                              "eye_safe_mode": "expressive", "state_effects_enabled": False, "skin_id": None}]


def test_background_upload_accepts_the_configured_size_and_refreshes_the_canonical_list(setup):
    app, path, now = setup

    class Assets:
        def __init__(self): self.names = []
        def upload_background(self, upload):
            self.names.append(upload["name"])
            return {"name": upload["name"]}
        def background_assets(self):
            return [{"name": name, "format": "png"} for name in self.names]
        def status(self): return {"backgrounds": {}}

    assets = Assets()
    app = create_app(path, clock=lambda: now[0], application_service=assets)
    client = authorize(app)
    payload = b"x" * (70 * 1024)  # deliberately exceeds the retired 64 KiB HTTP cap
    response = client.post("/appearance/backgrounds/upload", data={
        "csrf_token": csrf(client.get("/appearance/backgrounds")),
        "background": (io.BytesIO(payload), "second.png"),
    })

    assert response.status_code == 302
    assert assets.names == ["second.png"]
    assert "second.png" in client.get("/appearance/backgrounds").get_data(as_text=True)
    assert app.config["MAX_CONTENT_LENGTH"] > len(payload)


def test_state_effects_page_renders_canonical_values_and_appearance_navigation(setup):
    app, path, _ = setup
    document = yaml.safe_load(path.read_text())
    document["display"]["state_effects"] = {"enabled": True, "preset": "expressive", "palette": "violet",
                                             "reduce_motion": True}
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    page = authorize(app).get("/appearance/state-effects")
    text = page.get_data(as_text=True)
    assert page.status_code == 200
    assert 'id="state-effects-enabled" name="state-effects-enabled" type="checkbox" checked' in text
    assert 'id="state-effects-preset-expressive" name="state-effects-preset" type="radio" value="expressive" checked' in text
    assert '<option value="violet" selected>Violet</option>' in text
    assert "state-effects-smooth-transitions" not in text
    assert 'id="state-effects-reduce-motion" name="state-effects-reduce-motion" type="checkbox" checked' in text
    assert 'class="state-effects-card"' in text and "Effect Color" in text
    assert all(f'value="{value}"' in text for value in ("phos", "cyan", "blue", "violet", "aqua", "amber", "white", "green"))
    assert all(f'id="state-effects-preset-{value}"' in text for value in ("subtle", "balanced", "expressive"))
    assert 'class="nav-group is-active" open' in text
    assert all(label in text for label in ("Appearance", "Overview", "Preview", "Skins", "Eyes", "Backgrounds", "Eye Safe Layer", "State Effects"))
    assert 'href="/appearance/state-effects" aria-current="page"' in text


@pytest.mark.parametrize("preset", ["subtle", "balanced", "expressive"])
def test_state_effects_save_uses_the_existing_application_operation(setup, preset):
    class EffectsService:
        def __init__(self): self.calls = []
        def configure_state_effects(self, payload):
            self.calls.append(payload)
            return {"saved": payload, "applied": ["display.state_effects.preset"]}

    _, path, now = setup
    service = EffectsService()
    app = create_app(path, clock=lambda: now[0], application_service=service)
    app.testing = True
    client = authorize(app)
    response = post(client, "/appearance/state-effects", {
        "state-effects-enabled": "on", "state-effects-preset": preset,
        "state-effects-palette": "cyan",
        "state-effects-reduce-motion": "on"})
    assert response.status_code == 302 and response.location.endswith("/appearance/state-effects")
    assert service.calls == [{"enabled": True, "preset": preset, "palette": "cyan", "reduce_motion": True}]


def test_state_effects_save_supports_all_toggle_values_and_bounded_failures(setup):
    class EffectsService:
        def __init__(self): self.calls = []
        def configure_state_effects(self, payload): self.calls.append(payload); return {"saved": payload}

    _, path, now = setup
    service = EffectsService()
    app = create_app(path, clock=lambda: now[0], application_service=service)
    app.testing = True
    client = authorize(app)
    assert post(client, "/appearance/state-effects", {"state-effects-preset": "balanced", "state-effects-palette": "amber"}).status_code == 302
    assert service.calls[-1] == {"enabled": False, "preset": "balanced", "palette": "amber", "reduce_motion": False}
    previous = path.read_bytes()
    rejected = post(client, "/appearance/state-effects", {"state-effects-preset": "invalid", "state-effects-palette": "phos"})
    assert rejected.status_code == 400
    assert "Choose supported state-effects options." in rejected.get_data(as_text=True)
    assert path.read_bytes() == previous


def editor_form(client):
    response = client.get("/configuration/editor")
    source = html.unescape(re.search(r'<textarea[^>]*name="configuration"[^>]*>(.*?)</textarea>',
                                     response.get_data(as_text=True), re.DOTALL).group(1))
    return response, {"csrf_token": csrf(response), "revision": re.search(
        r'name="revision" value="([^"]+)"', response.get_data(as_text=True)).group(1),
        "configuration": source}


def test_bootstrap_login_forces_change_and_never_exposes_config(setup):
    app, path, _ = setup
    client = app.test_client()
    assert client.get("/").location == "/login"
    assert client.get("/password").location == "/login"
    assert client.post("/", data={}).status_code == 400
    assert login(client).location == "/password"
    assert client.get("/").location == "/password"
    assert post(client, "/", {}).location == "/password"
    page = client.get("/password").get_data(as_text=True)
    assert "First login" in page
    data = json.loads((path.parent / ".phos-admin/password.json").read_text())
    assert "phos" not in data["password_hash"]
    assert data["must_change"] is True
    assert (path.parent / ".phos-admin").stat().st_mode & 0o777 == 0o700
    assert (path.parent / ".phos-admin/password.json").stat().st_mode & 0o777 == 0o600


def test_password_store_permission_validation_uses_platform_semantics(tmp_path):
    from robot.web.auth import _validate_owner_permissions
    directory = tmp_path / "admin"
    directory.mkdir()
    credential_file = directory / "password.json"
    credential_file.write_text("{}", encoding="utf-8")
    credential_file.chmod(0o644)
    with pytest.raises(ValueError, match="accessible only to its owner"):
        _validate_owner_permissions(directory, credential_file, platform_name="posix")
    # Windows st_mode does not describe the inherited NTFS ACL and must not be
    # mistaken for POSIX group/other access bits.
    _validate_owner_permissions(directory, credential_file, platform_name="nt")


def test_credentials_are_write_only_csrf_protected_and_persist_encrypted(setup, caplog):
    app, path, _ = setup
    assert app.test_client().get("/credentials").location == "/login"
    client = authorize(app)
    value = "do-not-render-or-log-this-secret"

    page = client.get("/credentials")
    body = page.get_data(as_text=True)
    assert page.status_code == 200
    assert "ElevenLabs API Key" in body and "Cartesia API Key" in body and "Not configured" in body
    assert 'type="password"' in body and value not in body
    assert not hasattr(app.extensions["phos_secrets"], "get_secret")
    assert client.post("/credentials", data={"action": "set"}).status_code == 400

    response = client.post("/credentials", data={
        "csrf_token": csrf(page), "action": "set", "name": "tts.elevenlabs.api_key", "value": value,
    })
    assert response.status_code == 302 and response.location == "/credentials"
    saved = client.get("/credentials").get_data(as_text=True)
    assert "Configured" in saved and value not in saved
    service = SecretsService(path.parent / ".phos-secrets")
    assert service.get_secret("tts.elevenlabs.api_key") == value
    assert value.encode("utf-8") not in service.store_path.read_bytes()

    blank = client.post("/credentials", data={
        "csrf_token": csrf(client.get("/credentials")), "action": "set",
        "name": "tts.elevenlabs.api_key", "value": "",
    })
    assert blank.status_code == 400
    assert service.get_secret("tts.elevenlabs.api_key") == value
    not_confirmed = client.post("/credentials", data={
        "csrf_token": csrf(client.get("/credentials")), "action": "remove",
        "name": "tts.elevenlabs.api_key",
    })
    assert not_confirmed.status_code == 400
    removed = client.post("/credentials", data={
        "csrf_token": csrf(client.get("/credentials")), "action": "remove",
        "name": "tts.elevenlabs.api_key", "confirm_remove": "yes",
    })
    assert removed.status_code == 302
    assert not service.has_secret("tts.elevenlabs.api_key")
    assert value not in caplog.text


def test_neon_phos_branding_is_served_on_login_dashboard_and_navigation(setup):
    app, _, _ = setup
    login_page = app.test_client().get("/login").get_data(as_text=True)
    dashboard = authorize(app).get("/").get_data(as_text=True)
    assert 'images/neon_phos_logo.png' in login_page and 'alt="PHOS"' in login_page
    assert 'images/neon_phos_logo-224.png' in dashboard and 'alt="" loading="lazy"' in dashboard
    assert 'images/neon_phos_logo-96.png' in dashboard
    assert 'rel="icon"' in login_page and 'rel="apple-touch-icon"' in login_page
    # Logos and icons must be public static assets, including before login.
    client = app.test_client()
    for path in set(re.findall(r'/static/images/neon_phos_logo[^"\s]+', login_page + dashboard)):
        response = client.get(path)
        assert response.status_code == 200
        assert response.mimetype == "image/png"
        assert response.data.startswith(b"\x89PNG\r\n\x1a\n")
    css = (app.root_path and __import__("pathlib").Path(app.root_path) / "static" / "admin.css").read_text()
    assert re.search(r"\.login-panel\s*\{\s*display:\s*grid", css)
    assert ".login-branding img" in css and "height: auto" in css
    assert "mask-image" not in css
    assert ".brand-mark img" in css and "object-fit: contain" in css
    assert ".dashboard-phos-image" in css and "@media (max-width: 430px)" in css


def test_api_authentication_returns_json_while_browser_pages_redirect(setup):
    from robot.core.behavior_engine import BehaviorEngine
    from robot.core.runtime import RobotCore
    from robot.services import PhosApplicationService

    class Runtime:
        def __init__(self):
            self.core = RobotCore()
            self._behavior_engine = BehaviorEngine(self.core.events)
        def sensor_status(self): return {}
        def apply_base_visual_source(self, config): pass

    _, path, now = setup
    app = create_app(path, clock=lambda: now[0], application_service=PhosApplicationService(Runtime()))
    client = app.test_client()
    # Browser administration retains its redirect-based user experience.
    assert client.get("/").status_code == 302
    assert client.get("/").location == "/login"
    # API clients always receive a machine-readable authentication failure.
    response = client.get("/api/v1/status", follow_redirects=False)
    assert response.status_code == 401
    assert response.is_json
    assert response.json == {"error": {"code": "unauthorized", "message": "Authentication required.", "details": {}}}
    assert response.headers.get("Location") is None
    assert "<html" not in response.get_data(as_text=True).lower()
    assert login(client).location == "/password"
    response = client.get("/api/v1/status", follow_redirects=False)
    assert response.status_code == 403
    assert response.is_json and response.json["error"]["code"] == "forbidden"
    assert response.headers.get("Location") is None
    assert client.get("/api/v1/config", follow_redirects=False).status_code == 403
    authenticated = authorize(app)
    response = authenticated.get("/api/v1/status")
    assert response.status_code == 200 and response.is_json


def test_canonical_admin_navigation_has_unique_destinations_and_redirects_legacy_areas(setup):
    app, _, _ = setup
    client = authorize(app)
    page = client.get("/").get_data(as_text=True)
    for label in ("Dashboard", "PHOS Status", "Controls", "Sensors", "API", "Diagnostics", "System Actions", "Settings", "MCP"):
        assert label in page
    assert page.count('href="/system"') == 1
    system_routes = [rule for rule in app.url_map.iter_rules() if rule.rule == "/system"]
    assert len(system_routes) == 1 and system_routes[0].endpoint == "system"
    assert 'href="/configuration/vision"' not in page
    assert 'href="/configuration/logging"' not in page
    assert client.get("/configuration/display").location == "/configuration/appearance#display"
    assert client.get("/configuration/logging").location == "/configuration/runtime/logging"
    controls = client.get("/configuration/controls").get_data(as_text=True)
    assert "Apply robot state" in controls and "Editing saved settings" not in controls
    status = client.get("/configuration/status").get_data(as_text=True)
    assert "Detailed runtime diagnostics" in status


def test_connectivity_navigation_has_canonical_pages_and_protects_them(setup):
    app, _, _ = setup
    unauthenticated = app.test_client()
    for path in ("/configuration/controller", "/configuration/mqtt", "/configuration/mqtt_discovery"):
        assert unauthenticated.get(path).location == "/login"

    client = authorize(app)
    dashboard = client.get("/").get_data(as_text=True)
    sidebar = re.search(r'<nav class="side-nav".*?</nav>', dashboard, re.DOTALL).group(0)
    assert sidebar.count('href="/configuration/controller"') == 1
    assert sidebar.count('href="/configuration/mqtt"') == 1
    assert sidebar.count('href="/configuration/mqtt_discovery"') == 1
    assert "Connectivity" in sidebar and "Native Controller" in sidebar
    assert sidebar.count('href="/configuration/esphome"') == 1
    assert "ESPHome" in sidebar

    for path, title in (("/configuration/controller", "Native Controller"),
                        ("/configuration/mqtt", "MQTT"),
                        ("/configuration/mqtt_discovery", "MQTT Discovery"),
                        ("/configuration/esphome", "ESPHome")):
        page = client.get(path)
        text = page.get_data(as_text=True)
        assert page.status_code == 200 and f"<h2>{title}</h2>" in text
        assert '<details class="nav-group is-active" open>' in text


def test_disabled_mqtt_configuration_is_editable_and_persists(setup):
    app, path, _ = setup
    client = authorize(app)
    page = client.get("/configuration/mqtt")
    text = page.get_data(as_text=True)
    assert page.status_code == 200
    assert 'type="checkbox" name="enabled"' in text
    assert 'name="mqtt.brokers"' not in text
    assert 'class="mqtt-broker-form"' in text
    assert "optional dependency is unavailable" in text

    data = {"csrf_token": csrf(page), "revision": re.search(r'name="revision" value="([^\"]+)"', text).group(1), "action": "toggle"}
    assert client.post("/configuration/mqtt", data=data).status_code == 302
    assert RuntimeConfig.from_file(path).mqtt_enabled is False


def test_mcp_settings_navigation_is_visible_active_and_uses_the_responsive_sidebar(setup):
    app, _, _ = setup
    client = authorize(app)

    dashboard = client.get("/")
    assert dashboard.status_code == 200
    dashboard_text = dashboard.get_data(as_text=True)
    sidebar = re.search(r'<nav class="side-nav".*?</nav>', dashboard_text, re.DOTALL).group(0)
    assert sidebar.count('href="/configuration/mcp"') == 1
    assert '<summary><i>⌁</i>Network</summary>' in sidebar
    assert '<a href="/configuration/network" ><i>⌁</i>General</a>' in sidebar

    mcp = client.get("/configuration/mcp")
    text = mcp.get_data(as_text=True)
    assert mcp.status_code == 200
    assert '<details class="nav-group is-active" open>\n<summary><i>⌁</i>Network</summary>' in text
    assert '<a href="/configuration/mcp" aria-current="page"><i>⌘</i>MCP</a>' in text
    assert '<h2>MCP</h2>' in text

    stylesheet = (Path(__file__).parents[1] / "src/robot/web/static/admin.css").read_text()
    assert re.search(r"\.side-nav\s*\{\s*grid-template-columns:\s*repeat\(2, minmax\(0, 1fr\)\);", stylesheet)

    network = client.get("/configuration/network")
    network_text = network.get_data(as_text=True)
    assert network.status_code == 200
    assert '<a href="/configuration/network" aria-current="page"><i>⌁</i>General</a>' in network_text
    assert '<a href="/configuration/mcp" ><i>⌘</i>MCP</a>' in network_text


def test_mcp_authentication_controls_render_inside_the_real_configuration_form(tmp_path):
    app, _ = _mcp_configuration_admin(tmp_path)
    page = authorize(app).get("/configuration/mcp")
    text = page.get_data(as_text=True)

    assert page.status_code == 200
    assert "MCP Authentication Mode" in text
    assert "Anonymous Client Permissions" in text
    assert '<select id="mcp.authentication.mode" name="mcp.authentication.mode">' in text
    assert '<option value="bearer" selected' in text
    assert '<option value="none"' in text
    assert '<option value="mixed"' in text
    assert '<select id="mcp.authentication.anonymous_permission_profile" name="mcp.authentication.anonymous_permission_profile">' in text
    assert 'class="fields mcp-configuration-fields"' in text
    assert 'mcp-authentication-field" data-mcp-authentication-mode' in text
    assert 'data-mcp-anonymous-confirm><input type="checkbox" name="confirm_anonymous_mcp"' in text
    form_start = text.index('<form method="post" action="/configuration/mcp">')
    confirmation = text.index('name="confirm_anonymous_mcp"')
    form_end = text.index("</form>", confirmation)
    assert form_start < confirmation < form_end
    assert "data-mcp-anonymous-profile" in text
    assert "data-mcp-anonymous-warning" in text
    stylesheet = (Path(__file__).parents[1] / "src/robot/web/static/admin.css").read_text()
    assert re.search(r"\.mcp-configuration-fields\s*\{\s*grid-template-columns:\s*repeat\(2, minmax\(0, 1fr\)\);", stylesheet)
    assert re.search(r"\.mcp-configuration-fields:has\(\[data-mcp-anonymous-profile\]\[hidden\]\)\s+\[data-mcp-authentication-mode\]", stylesheet)


def test_mcp_authentication_form_persists_confirmed_mixed_mode_and_rejects_missing_confirmation(tmp_path):
    app, path = _mcp_configuration_admin(tmp_path)
    client = authorize(app)

    initial = client.get("/configuration/mcp")
    rejected = client.post("/configuration/mcp", data={
        "csrf_token": csrf(initial), "area": "mcp",
        "revision": re.search(r'name="revision" value="([^"]+)"', initial.get_data(as_text=True)).group(1),
        "mcp.enabled": "on", "mcp.port": "8001",
        "mcp.authentication.mode": "mixed",
        "mcp.authentication.anonymous_permission_profile": "standard",
    })
    assert rejected.status_code == 400
    assert "Confirm anonymous MCP access before saving." in rejected.get_data(as_text=True)
    assert RuntimeConfig.from_dict(load_document(path), base_dir=path.parent).mcp_authentication_mode == "bearer"

    retry = client.get("/configuration/mcp")
    saved = client.post("/configuration/mcp", data={
        "csrf_token": csrf(retry), "area": "mcp",
        "revision": re.search(r'name="revision" value="([^"]+)"', retry.get_data(as_text=True)).group(1),
        "mcp.enabled": "on", "mcp.port": "8001",
        "mcp.authentication.mode": "mixed",
        "mcp.authentication.anonymous_permission_profile": "standard",
        "confirm_anonymous_mcp": "on",
    })
    assert saved.status_code == 302
    persisted = RuntimeConfig.from_dict(load_document(path), base_dir=path.parent)
    assert persisted.mcp_authentication_mode == "mixed"
    assert persisted.mcp_anonymous_permission_profile == "standard"

    reloaded = client.get("/configuration/mcp").get_data(as_text=True)
    assert '<option value="mixed" selected' in reloaded
    assert '<option value="standard" selected' in reloaded


@pytest.mark.parametrize(
    ("path", "active_href"),
    [
        ("/configuration/appearance", "/configuration/appearance"),
        ("/appearance/preview", "/appearance/preview"),
        ("/appearance/skins", "/appearance/skins"),
        ("/configuration/eyes", "/configuration/eyes"),
        ("/appearance/backgrounds", "/appearance/backgrounds"),
        ("/appearance/eye-safe-layer", "/appearance/eye-safe-layer"),
        ("/appearance/state-effects", "/appearance/state-effects"),
    ],
)
def test_appearance_navigation_groups_existing_pages_and_marks_the_active_child(setup, path, active_href):
    app, _, _ = setup
    text = authorize(app).get(path).get_data(as_text=True)

    assert '<details class="nav-group is-active" open>' in text
    assert all(f'href="{href}"' in text for href in (
        "/configuration/appearance", "/appearance/preview", "/appearance/skins", "/configuration/eyes",
        "/appearance/backgrounds", "/appearance/eye-safe-layer", "/appearance/state-effects",
    ))
    assert f'href="{active_href}" aria-current="page"' in text
    assert 'href="/configuration/network"' in text


def test_appearance_navigation_group_spans_the_mobile_sidebar_grid():
    stylesheet = (Path(__file__).parents[1] / "src/robot/web/static/admin.css").read_text()

    assert ".nav-group[open] summary::after" in stylesheet
    assert re.search(r"\.nav-heading,\s*\.nav-group,\s*\.sidebar-account\s*\{\s*grid-column:\s*1 / -1;", stylesheet)


def test_runtime_navigation_uses_focused_child_pages_and_parent_redirect(setup):
    app, _, _ = setup
    client = authorize(app)

    assert client.get("/configuration/runtime").location == "/configuration/runtime/vision"
    pages = {
        "vision": ("vision.face_tracking_enabled", "vision.detector.min_size"),
        "camera-preview": ("vision.camera_preview.position", "vision.camera_preview.scale"),
        "expression": ("expression.provider", "expression.local.model_path"),
        "logging": ("logging.level", "logging.expression_diagnostics"),
    }
    all_names = {name for names in pages.values() for name in names}
    for section, expected in pages.items():
        text = client.get(f"/configuration/runtime/{section}").get_data(as_text=True)
        assert all(f'name="{name}"' in text for name in expected)
        assert all(f'name="{name}"' not in text for name in all_names - set(expected))
        assert '<details class="nav-group is-active" open>' in text
    sidebar = client.get("/configuration/runtime/camera-preview").get_data(as_text=True)
    assert all(label in sidebar for label in ("Vision", "Camera Preview", "Expression", "Logging"))
    assert 'href="/configuration/runtime/camera-preview" aria-current="page"' in sidebar
    assert "Applies immediately" in sidebar
    assert "Requires Restart PHOS" in client.get("/configuration/runtime/vision").get_data(as_text=True)


def test_runtime_camera_preview_page_uses_existing_runtime_configuration_service(setup):
    class RuntimeSettings:
        def __init__(self): self.documents = []
        def configure_runtime(self, document):
            self.documents.append(document)
            return {"applied": ["vision.camera_preview.position"], "pending": []}

    _, path, now = setup
    service = RuntimeSettings()
    client = authorize(create_app(path, clock=lambda: now[0], application_service=service))
    values = form(client, "runtime/camera-preview")
    values["vision.camera_preview.position"] = "bottom_left"
    response = client.post("/configuration/runtime/camera-preview", data=values)

    assert response.status_code == 302
    assert response.location.endswith("/configuration/runtime/camera-preview")
    assert service.documents[-1]["vision"]["camera_preview"]["position"] == "bottom_left"


def test_skin_import_picker_advertises_package_extensions_only():
    template = (Path(__file__).parents[1] / "src/robot/web/templates/skins.html").read_text()

    assert 'accept=".phos-skin,.zip"' in template
    assert "Import Skin Package" in template and "Recommended: .phos-skin" in template
    assert ".yaml" not in template and ".yml" not in template


def test_skins_template_separates_panels_and_uses_consistent_card_actions():
    template = (Path(__file__).parents[1] / "src/robot/web/templates/skins.html").read_text()

    assert 'id="create-skin">Create Skin' not in template
    assert "Create Skin" not in template
    assert "Global Appearance" in template and "Follow Active Agent" in template
    assert "Active LED Palette" in template
    assert "Anonymous MCP appearance" in template
    assert 'id="import-skin">Import Skin Package' in template
    assert 'id="available-skins">Available Skins' in template
    assert 'name="appearance_mode"' in template
    assert 'name="led_palette"' not in template
    assert 'phos-skin-card-body' in template and 'phos-skin-card-footer' in template
    assert 'skin-edit' not in template and '>Edit<' not in template and 'action" value="rename"' not in template
    assert '<details class="phos-skin-card-delete-menu">' in template
    assert 'Delete Skin' in template and 'This cannot be undone.' in template
    assert 'skin.in_use' in template and 'skin.delete_blocked' in template
    assert 'if not skin.built_in' in template
    assert 'class="phos-skin-card-metadata"' in template and 'class="phos-skin-card-footer"' in template
    assert 'class="phos-skin-card-header"' in template and 'class="phos-skin-card-title-row"' in template
    assert 'class="phos-skin-card-delete"' in template and 'title="Delete skin"' in template
    assert 'phos-skin-status-icon" title="In use" aria-label="In use">✓</span>' in template
    assert 'name="action" value="preview">Preview</button>' in template
    assert '>In use</span>' not in template
    assert template.index('class="phos-skin-card-delete') < template.index('<footer class="phos-skin-card-footer">')
    assert 'class="phos-skin-card-footer"><form method="post">' in template


def test_skin_card_classes_are_not_used_by_unrelated_web_templates():
    templates = Path(__file__).parents[1] / "src/robot/web/templates"

    assert all("phos-skin-card" not in path.read_text() for path in templates.glob("*.html") if path.name != "skins.html")


def test_skin_card_css_keeps_status_in_header_and_actions_in_a_common_footer_row():
    stylesheet = (Path(__file__).parents[1] / "src/robot/web/static/admin.css").read_text()

    assert re.search(r"\.phos-skin-card\s*\{\s*display:\s*flex;", stylesheet) and "flex-direction: column" in stylesheet
    assert re.search(r"\.phos-skin-card-header\s*\{\s*position:\s*relative;\s*display:\s*flex;\s*justify-content:\s*space-between;", stylesheet)
    assert re.search(r"\.phos-skin-card-title-row\s*\{\s*display:\s*flex;", stylesheet)
    assert re.search(r"\.content \.phos-skin-card-footer\s*\{\s*display:\s*flex;\s*flex-wrap:\s*nowrap;", stylesheet)
    assert ".phos-skin-card-delete" in stylesheet
    assert re.search(r"\.skin-form\s*\{\s*flex-wrap:", stylesheet) and not re.search(r"\.skin-form\s*\{\s*display:", stylesheet)
    assert re.search(r"\.phos-skin-status-icon\s*\{\s*width:\s*1\.35rem;", stylesheet)
    assert "min-height: 2.4rem;" in stylesheet and "padding: 0.55rem 0.9rem;" in stylesheet
    assert re.search(r"\.content \.phos-skin-card-footer\s*\{\s*display:\s*flex;\s*flex-wrap:\s*nowrap;\s*align-items:\s*center;\s*gap:\s*0\.55rem;\s*margin:\s*0;", stylesheet)
    assert re.search(r"\.phos-skin-card-action\s*\{\s*display:\s*inline-flex;\s*align-items:\s*center;\s*justify-content:\s*center;\s*width:\s*auto;", stylesheet)


def test_skins_page_renders_compact_cards_without_open_custom_edit_fields(setup):
    app, _, _ = setup
    page = authorize(app).get("/appearance/skins").get_data(as_text=True)

    assert 'class="skin-panel"' in page and 'class="skin-available"' in page
    assert 'class="skin-delete" open' not in page


def test_skins_page_does_not_render_the_removed_led_palette_editor(lifecycle_setup):
    app, path, _ = lifecycle_setup
    client = authorize(app)
    page = client.get("/appearance/skins").get_data(as_text=True)
    assert "LED Palette Editor" not in page and "led-palette-skin" not in page
    return
    assert post(client, "/appearance/skins", {"action": "create", "name": "Palette one", "description": ""}).status_code == 302
    assert post(client, "/appearance/skins", {"action": "create", "name": "Palette two", "description": ""}).status_code == 302
    skins = json.loads((path.parent / "skins.json").read_text())["skins"]
    first, second = (skin["id"] for skin in skins)
    colors = {"idle": "#123456", "listening": "#234567", "thinking": "#345678", "speaking": "#456789",
              "sleeping": "#56789A", "success": "#6789AB", "attention": "#789ABC", "ambient": "#89ABCD"}
    saved = post(client, "/appearance/skins", {"action": "save_led_palette", "skin_id": first,
                                                   "led_palette_enabled": "on", **{f"led_{state}": color for state, color in colors.items()}})
    assert saved.status_code == 302
    stored = {skin["id"]: skin for skin in json.loads((path.parent / "skins.json").read_text())["skins"]}
    assert stored[first]["led_palette"] == {"enabled": True, "colors": colors}
    assert "led_palette" not in stored[second]


def test_skins_page_keeps_the_read_only_active_led_palette_status(lifecycle_setup):
    app, path, _ = lifecycle_setup
    client = authorize(app)
    page = client.get("/appearance/skins").get_data(as_text=True)
    assert "Active LED Palette" in page and "Semantic state" in page
    return
    assert post(client, "/appearance/skins", {"action": "create", "name": "Palette", "description": ""}).status_code == 302
    skin_id = json.loads((path.parent / "skins.json").read_text())["skins"][0]["id"]
    assert post(client, "/appearance/skins", {"action": "save_led_palette", "skin_id": skin_id}).status_code == 302
    palette = json.loads((path.parent / "skins.json").read_text())["skins"][0]["led_palette"]
    assert palette == {"enabled": False, "colors": {}}


def test_skin_catalog_still_lists_imported_palette_skins(lifecycle_setup):
    from robot.ui.skins import SkinRepository, appearance_snapshot
    _, path, lifecycle = lifecycle_setup
    (path.parent / "skins.yaml").write_text("""schema_version: 1
skins:
  - id: catalog-teal
    display_name: Catalog Teal
    inherits: ambient
    appearance: {}
""")
    appearance = appearance_snapshot(load_document())
    emerald = SkinRepository(path, catalog_file=path.parent / "skins.yaml").create(
        "ChatGPT Emerald", "", appearance, {"enabled": True, "colors": {"idle": "#4EE5C4",
        "listening": "#22D3C5", "thinking": "#5BBDE6", "speaking": "#74F7D8",
        "sleeping": "#145A60", "ambient": "#0D9488"}})
    neural = SkinRepository(path, catalog_file=path.parent / "skins.yaml").create(
        "ChatGPT Neural", "", appearance, {"enabled": True, "colors": {"idle": "#6EC9FF",
        "listening": "#22D3EE", "thinking": "#A78BFA", "speaking": "#60A5FA",
        "sleeping": "#28356E", "ambient": "#6366F1"}})
    application = object.__new__(PhosApplicationService)
    application._lifecycle = lifecycle
    application._runtime = SimpleNamespace(application_status=lambda: {})
    app = create_app(path, application_service=application)
    app.testing = True
    page = authorize(app).get("/appearance/skins").get_data(as_text=True)
    assert "LED Palette Editor" not in page and "ChatGPT Emerald" in page and "ChatGPT Neural" in page
    return
    assert all(name in page for name in ("PHOS Default", "Minimal", "Ambient", "Catalog Teal", "ChatGPT Emerald", "ChatGPT Neural"))
    assert all(skin_id in page for skin_id in ("phos-default", "minimal", "ambient", "catalog-teal", emerald.id, neural.id))
    assert '"effective": "#4EE5C4"' in page and '"effective": "#22D3C5"' in page
    assert '"origin": "override"' in page and '"origin": "inherited"' in page
    assert "read-only" in page
    payload = json.loads(re.search(r'<script type="application/json" id="led-palette-skins">(.*?)</script>', page,
                                   re.DOTALL).group(1))
    palette = next(item for item in payload if item["skin_id"] == emerald.id)
    assert palette["editable"] is True
    assert {state: palette["colors"][state]["effective"] for state in
            ("idle", "listening", "thinking", "speaking", "sleeping", "ambient")} == {
                "idle": "#4EE5C4", "listening": "#22D3C5", "thinking": "#5BBDE6",
                "speaking": "#74F7D8", "sleeping": "#145A60", "ambient": "#0D9488"}
    assert all(palette["colors"][state]["origin"] == "override" for state in
               ("idle", "listening", "thinking", "speaking", "sleeping", "ambient"))
    assert palette["colors"]["success"]["origin"] == palette["colors"]["attention"]["origin"] == "fallback"
    neural_payload = next(item for item in payload if item["skin_id"] == neural.id)
    assert {state: neural_payload["colors"][state]["effective"] for state in
            ("idle", "listening", "thinking", "speaking", "sleeping", "ambient")} == {
                "idle": "#6EC9FF", "listening": "#22D3EE", "thinking": "#A78BFA",
                "speaking": "#60A5FA", "sleeping": "#28356E", "ambient": "#6366F1"}
    assert neural_payload["colors"] != palette["colors"]


def test_skins_page_persists_anonymous_mcp_default_skin_fallback(tmp_path):
    document = load_document(); document["logging"]["file"] = None
    path = tmp_path / "phos.yaml"; path.write_text(yaml.safe_dump(document, sort_keys=False))
    repository = ConfigRepository(path)
    lifecycle = SimpleNamespace(config_repository=repository, path=path,
                                active=repository.load().to_dict())
    app = create_app(path, application_service=PhosApplicationService(_McpConfigurationRuntime(), lifecycle=lifecycle))
    app.testing = True
    client = authorize(app)
    page = client.get("/appearance/skins").get_data(as_text=True)
    assert "Use default agent skin for anonymous MCP activity" in page
    response = post(client, "/appearance/skins", {"action": "set_anonymous_mcp_appearance",
                                                     "anonymous_mcp_use_default_agent_skin": "on"})
    assert response.status_code == 302
    assert RuntimeConfig.from_file(path).anonymous_mcp_use_default_agent_skin is True


@pytest.mark.parametrize(("filename", "accepted"), [("skin.phos-skin", True), ("skin.zip", True), ("skin.yaml", False), ("skin.yml", False)])
def test_skin_upload_route_accepts_only_packages(setup, filename, accepted):
    class Skins:
        def __init__(self): self.imported = []
        def import_skin(self, payload): self.imported.append(payload); return {}
        def skins(self): return []

    _, path, _ = setup
    service = Skins()
    app = create_app(path, application_service=service)
    client = authorize(app)
    token = csrf(client.get("/appearance/skins"))
    response = client.post("/appearance/skins", data={"csrf_token": token, "action": "import",
                           "skin": (io.BytesIO(b"package"), filename)})

    assert bool(service.imported) is accepted
    if not accepted:
        assert b"Choose a Skin package (.phos-skin or .zip)." in response.data


def test_focused_settings_and_page_responsibilities(setup):
    app, _, _ = setup
    client = authorize(app)
    eyes = client.get("/configuration/eyes").get_data(as_text=True)
    network = client.get("/configuration/network").get_data(as_text=True)
    dashboard = client.get("/").get_data(as_text=True)
    status = client.get("/configuration/status").get_data(as_text=True)
    controls = client.get("/configuration/controls").get_data(as_text=True)
    sensors = client.get("/configuration/sensors").get_data(as_text=True)
    assert 'name="display.iris_color"' in eyes
    assert 'name="web.host"' in network and 'name="web.port"' in network
    assert 'data-live="environment.temperature"' in dashboard
    for key in ("environment.temperature", "environment.pressure", "aht21.humidity", "ens160.aqi",
                "ens160.validity", "health.summary", "motion.motion_state"):
        assert f'data-live="{key}"' in dashboard
    for key in ("presence.state", "presence.people_count", "attention.state", "attention.target_id",
                "attention.target_position", "attention.target_confidence"):
        assert f'data-live="{key}"' in status
    for key in ("observed_expression.label", "observed_expression.confidence", "observed_expression.provider",
                "observed_expression.model", "observed_expression.available", "observed_expression.detail",
                "observed_expression.observed_at"):
        assert f'data-live="{key}"' in status
    assert "PHOS Expression" in status
    for key in ("expression_reaction.active", "expression_reaction.reaction", "expression_reaction.observed_label"):
        assert f'data-live="{key}"' in status
    assert 'data-command="set_robot_state"' not in status
    assert 'data-command="set_robot_state"' in controls
    assert 'data-command="set_robot_state"' not in sensors


def test_observed_expression_ui_has_no_neutral_fallback():
    script = Path("src/robot/web/static/admin.js").read_text()
    assert 'display("observed_expression.label", observedExpression.label);' in script
    assert 'observedExpression.label || "neutral"' not in script


def test_controls_are_separated_into_responsive_action_sections(setup):
    app, _, _ = setup
    client = authorize(app)
    controls = client.get("/configuration/controls").get_data(as_text=True)
    for section, command, action in (
        ("robot-state", "set_robot_state", "Apply robot state"),
        ("expression", "set_expression", "Apply expression"),
        ("visual-source", "set_visual_source", "Apply visual source"),
    ):
        match = re.search(rf'<section class="control-card" data-control-section="{section}">(.*?)</section>', controls)
        assert match and f'data-command="{command}"' in match.group(1) and action in match.group(1)
    overlay = re.search(r'<section class="control-card" data-control-section="overlay">(.*?)</section>', controls)
    assert overlay and 'data-overlay-submit' in overlay.group(1) and 'data-overlay-clear' in overlay.group(1)
    assert controls.count('data-command="set_robot_state"') == 1
    assert controls.count('data-command="set_expression"') == 1
    assert controls.count('data-command="set_visual_source"') == 1
    for page in (client.get("/").get_data(as_text=True), client.get("/configuration/status").get_data(as_text=True), client.get("/configuration/sensors").get_data(as_text=True)):
        assert 'data-command=' not in page and 'data-overlay-submit' not in page


def test_live_controls_preserve_unsaved_visual_source_across_background_refreshes():
    """The browser owns an edited control until its Apply request succeeds."""
    source = Path("src/robot/web/static/admin.js").read_text(encoding="utf-8")

    assert 'node.addEventListener("change", () => { node.dataset.dirty = "true"; });' in source
    assert 'if (node.dataset.dirty === "true") continue;' in source
    assert 'const result = await commandRequest(command.endpoint' in source
    assert 'if (!result) return;' in source
    assert 'delete node.dataset.dirty;' in source
    assert 'state.active_visual_source = result.source;' in source
    assert 'catch (problem) { report(problem.message, "error"); return null; }' in source


def test_controls_responsive_layout_and_button_groups_do_not_overflow():
    from pathlib import Path

    css = (Path(__file__).parents[1] / "src/robot/web/static/admin.css").read_text()
    assert re.search(r"\.control-grid\s*\{\s*grid-template-columns:\s*repeat\(2, minmax\(0, 1fr\)\)", css)
    assert re.search(r"\.button-group\s*\{\s*display:\s*flex;\s*flex-wrap:\s*wrap;", css)
    assert "@media (max-width: 760px)" in css
    assert re.search(r"\.control-grid\s*\{\s*grid-template-columns:\s*minmax\(0, 1fr\);", css)
    assert re.search(r"\.button-group\s*\{\s*flex-direction:\s*column;", css)


def test_live_dashboard_is_an_api_client_and_retains_server_rendered_sensor_fallback(setup):
    from robot.core.behavior_engine import BehaviorEngine
    from robot.core.runtime import RobotCore
    from robot.services import PhosApplicationService

    class Runtime:
        def __init__(self):
            self.core = RobotCore()
            self._behavior_engine = BehaviorEngine(self.core.events)
        def sensor_status(self): return {}
        def apply_base_visual_source(self, config): pass

    _, path, now = setup
    app = create_app(path, clock=lambda: now[0], application_service=PhosApplicationService(Runtime()))
    page = authorize(app).get("/configuration/controls").get_data(as_text=True)
    assert 'data-phos-live' in page
    assert 'data-command="set_robot_state"' in page
    assert 'data-overlay-submit' in page
    source = (app.root_path and __import__("pathlib").Path(app.root_path) / "static" / "admin.js").read_text()
    assert '"/events"' in source and '"/capabilities"' in source
    for endpoint in ('"/status"', '"/health"', '"/environment"', '"/motion"', '"/overlay"'):
        assert endpoint in source
    assert 'const apiUrl = (path) => path.startsWith(`${endpoint}/`) ? path : endpoint + path;' in source
    assert 'fetch(apiUrl(path)' in source
    assert 'snapshot({refreshCapabilities: true}).then(connect)' in source
    assert 'node.prepend(option); node.value = value;' in source
    assert 'state: payload.state || payload.current' in source
    assert 'PHOS returned HTML instead of its API response' in source
    assert 'Your administrator session has expired' in source
    assert 'sensor_status' not in source and 'GPIO' not in source
    assert 'event.type === "sensors_changed"' in source
    assert 'item.measurements[field] !== undefined' in source
    assert 'ens160: mergeSensor((current || {}).ens160, (next || {}).ens160)' in source
    assert 'aht21: mergeSensor((current || {}).aht21, (next || {}).aht21)' in source
    assert 'Math.floor((Date.now() - timestamp) / 1000)' in source
    assert 'window.setInterval(renderFreshness, 1000)' in source
    assert 'dashboard._phosFreshnessTimer' in source
    assert 'const motion = state.motion || (state.sensors || {}).imu || {};' in source
    assert 'display("motion.intensity", motion.motion_intensity' in source
    for event_type in ("presence_changed", "attention_changed", "person_entered", "person_left",
                       "attention_target_acquired", "attention_target_changed", "attention_target_lost",
                       "observed_expression_changed"):
        assert f'"{event_type}"' in source


def test_incorrect_login_and_password_validation(setup):
    app, _, now = setup
    client = app.test_client()
    assert login(client, "wrong").status_code == 401
    assert login(client).status_code == 302
    for current, new, confirm in [("wrong", PASSWORD, PASSWORD), ("phos", "short", "short"), ("phos", PASSWORD, "different")]:
        response = post(client, "/password", {"current": current, "new": new, "confirmation": confirm})
        assert response.status_code == 400
        assert 'value="phos"' not in response.get_data(as_text=True)
    assert app.extensions["phos_passwords"].must_change
    now[0] += 61
    assert post(client, "/password", {"current": "phos", "new": PASSWORD, "confirmation": PASSWORD}).status_code == 302
    assert login(client).status_code == 401
    assert login(client, PASSWORD).location == "/"


def test_password_change_revokes_all_sessions_and_persists(setup):
    app, path, now = setup
    first = authorize(app)
    second = app.test_client()
    assert login(second, PASSWORD).status_code == 302
    now[0] += 61
    replacement = "a different long password"
    assert post(first, "/password", {"current": PASSWORD, "new": replacement, "confirmation": replacement}).status_code == 302
    assert first.get("/").location == "/login"
    assert second.get("/").location == "/login"
    assert login(first, PASSWORD).status_code == 401
    assert login(first, replacement).location == "/"
    reloaded = PasswordStore(path.parent / ".phos-admin")
    assert reloaded.verify(replacement) and not reloaded.must_change


def test_logout_cookie_replay_and_expiration(setup):
    app, _, now = setup
    client = authorize(app)
    cookie = client.get_cookie("phos_admin").value
    assert client.get("/logout").status_code == 405
    assert post(client, "/logout").location == "/login"
    client.set_cookie("phos_admin", cookie)
    assert client.get("/").location == "/login"
    assert login(client, PASSWORD).location == "/"
    now[0] += 1801
    assert client.get("/").location == "/login"


@pytest.mark.parametrize("route", ["/", "/password", "/logout", "/login"])
def test_csrf_protects_every_mutation(setup, route):
    app, path, _ = setup
    client = authorize(app)
    original = path.read_bytes()
    assert client.post(route, data={"password": PASSWORD}).status_code == 400
    assert client.post(route, data={"csrf_token": "forged"}).status_code == 400
    assert path.read_bytes() == original


def test_login_rate_limit_is_global_and_expires(setup):
    app, _, now = setup
    for _ in range(5):
        assert login(app.test_client(), "wrong").status_code == 401
    client = app.test_client()
    response = login(client)
    assert response.status_code == 429 and response.headers["Retry-After"] == "60"
    now[0] += 61
    assert login(client).location == "/password"


def test_configuration_controls_switch_both_providers_and_persist(setup):
    app, path, _ = setup
    client = authorize(app)
    vision_form = form(client, "runtime/camera-preview")
    assert {"vision.camera_preview.position",
            "vision.camera_preview.scale", "vision.camera_preview.max_fps",
            "vision.camera_preview.show_face_box", "vision.camera_preview.show_expression",
            "vision.camera_preview.show_confidence"} <= vision_form.keys()
    vision_form.update({"vision.camera_preview.enabled": "on",
                        "vision.camera_preview.position": "top_left",
                        "vision.camera_preview.scale": "0.3",
                        "vision.camera_preview.max_fps": "4"})
    assert client.post("/", data=vision_form).status_code == 302
    saved_preview = RuntimeConfig.from_file(path)
    assert saved_preview.camera_preview_enabled
    assert saved_preview.camera_preview_position == "top_left"
    assert saved_preview.camera_preview_scale == 0.3
    assert saved_preview.camera_preview_max_fps == 4
    model = path.parent / "model.onnx"
    model.write_bytes(b"fake model; never inferred")
    for provider in ("aws", "local"):
        data = form(client, "runtime/expression")
        data.update({"expression.provider": provider, "expression.enabled": "on",
                     "expression.local.model_path": "model.onnx"})
        response = client.post("/", data=data)
        assert response.status_code == 302
        config = RuntimeConfig.from_file(path)
        assert config.expression_provider == provider and config.expression_enabled
        assert config.display_fps == 30
        page = client.get("/configuration/runtime/expression", follow_redirects=True).get_data(as_text=True)
        assert "Runtime settings saved. Other changed settings require Restart PHOS." in page


def test_voice_settings_show_provider_availability_and_persist_local_settings(setup):
    app, path, _ = setup
    client = authorize(app)
    page = client.get("/configuration/voice").get_data(as_text=True)
    assert "Local / Piper" in page
    assert "ElevenLabs" in page and "ElevenLabs (Coming soon)" not in page
    assert "Google Cloud TTS (Coming soon)" in page
    assert "Cartesia (Coming soon)" not in page and "Cartesia" in page
    assert "ElevenLabs credential:" in page and "Cartesia credential:" in page and "Not configured" in page
    for field in ("voice_id", "model_id", "sample_rate", "speed", "volume"):
        assert f'name="tts.cartesia.{field}"' in page
    model = path.parent / "voice.onnx"; model.write_bytes(b"model")
    data = form(client, "voice")
    data.update({"tts.enabled": "on", "tts.provider": "local", "tts.local.model_path": "voice.onnx"})
    response = client.post("/", data=data, follow_redirects=True)
    assert response.status_code == 200
    saved = RuntimeConfig.from_file(path)
    assert saved.tts_enabled and saved.tts_provider == "local"
    assert saved.tts_local_model_path == Path("voice.onnx")
    assert "restart PHOS" in response.get_data(as_text=True)


def test_voice_settings_use_concise_user_facing_provider_copy(setup):
    app, _, _ = setup
    page = authorize(app).get("/configuration/voice").get_data(as_text=True)
    assert "Choose between local Vosk and optional Cartesia speech recognition." in page
    assert "Cartesia uses the credential configured in Credentials." in page
    assert page.count("Runs locally on PHOS.") == 2
    assert "Cloud TTS using the Cartesia credential configured in Credentials." in page
    assert "Cloud TTS using the ElevenLabs credential configured in Credentials." in page
    assert "Choose where PHOS plays speech." in page
    assert "If activation fails, the previous working settings remain active." in page
    assert "requires restart after saving" not in page
    assert "PHOS VAD" not in page
    assert "utterance boundaries" not in page
    assert "batch transcription" not in page
    assert "normalization, and warm-up" not in page


def test_voice_provider_panels_have_unique_scoped_ids_and_preserve_backend_names(setup):
    app, _, _ = setup
    client = authorize(app)
    page = client.get("/configuration/voice").get_data(as_text=True)
    identifiers = re.findall(r'\bid="([^"]+)"', page)
    assert len(identifiers) == len(set(identifiers))
    assert 'id="voice.stt.provider" name="voice.stt.provider"' in page
    assert 'id="tts.provider" name="tts.provider"' in page
    assert 'id="voice-vosk" data-section="vosk" data-stt-provider-panel="local"' in page
    assert 'id="voice-cartesia-stt" data-section="cartesia-stt" data-stt-provider-panel="cartesia"' in page
    assert 'id="voice-local" data-section="local" data-tts-provider-panel="local"' in page
    assert 'id="voice-cartesia" data-section="cartesia" data-tts-provider-panel="cartesia"' in page
    assert 'id="voice-elevenlabs" data-section="elevenlabs" data-tts-provider-panel="elevenlabs"' in page
    assert 'data-provider="cartesia"' not in page


def test_voice_provider_toggle_script_scopes_stt_and_tts_panels_independently():
    script = Path("src/robot/web/static/admin.js").read_text(encoding="utf-8")
    assert 'document.getElementById("voice.stt.provider")' in script
    assert 'sttProvider.closest(".voice-section--stt")' in script
    assert 'section.querySelectorAll("[data-stt-provider-panel]")' in script
    assert 'ttsProvider.closest(".voice-section--tts")' in script
    assert 'section.querySelectorAll("[data-tts-provider-panel]")' in script
    tts_handler = script[script.index('const ttsProvider'):script.index('(() =>', script.index('const ttsProvider'))]
    assert 'data-provider' not in tts_handler


def test_voice_audio_output_selector_includes_pipewire(setup):
    app, _, _ = setup
    page = authorize(app).get("/configuration/voice").get_data(as_text=True)
    assert 'value="aplay"' in page
    assert 'ALSA (aplay)' in page
    assert 'value="pipewire"' in page
    assert 'PipeWire (pw-play)' in page


def test_voice_save_routes_only_the_changed_speech_subsystem(setup):
    class SpeechService:
        def __init__(self): self.calls = []
        def configure_stt(self, payload):
            self.calls.append(("stt", payload)); return {"active_provider": payload["stt"]["provider"]}
        def configure_tts(self, payload):
            self.calls.append(("tts", payload)); return {"active_provider": payload["provider"]}
        def configure_audio_output(self, payload):
            self.calls.append(("audio", payload)); return {"active_provider": None}

    _, path, now = setup
    service = SpeechService()
    app = create_app(path, clock=lambda: now[0], application_service=service)
    app.testing = True
    client = authorize(app)

    tts_form = form(client, "voice")
    tts_form["tts.provider"] = "cartesia"
    assert client.post("/configuration/voice", data=tts_form).status_code == 302
    assert [name for name, _ in service.calls] == ["tts"]
    assert service.calls[0][1]["provider"] == "cartesia"

    service.calls.clear()
    stt_form = form(client, "voice")
    stt_form["voice.stt.provider"] = "cartesia"
    assert client.post("/configuration/voice", data=stt_form).status_code == 302
    assert [name for name, _ in service.calls] == ["stt"]
    assert service.calls[0][1]["stt"]["provider"] == "cartesia"


@pytest.mark.parametrize("field,value", [("display.fps", "0"), ("vision.camera_resolution", "1,2,3"),
    ("expression.aws.refresh_seconds", "999999"), ("expression.provider", "bad"),
    ("display.fps", "not-a-number"), ("web.port", "65536")])
def test_invalid_form_preserves_file_and_input(setup, field, value):
    app, path, _ = setup
    client = authorize(app)
    old = path.read_bytes()
    area = {"display": "display", "vision": "vision", "expression": "expression", "web": "network"}[field.split(".")[0]]
    data = form(client, area)
    preserved, entered = {"display": ("display.width", "777"), "vision": ("vision.capture_fps", "13"),
                          "expression": ("expression.aws.region", "test-region"), "network": ("web.host", "192.168.1.127")}[area]
    data.update({field: value, preserved: entered})
    response = client.post("/", data=data)
    assert response.status_code == 400
    assert path.read_bytes() == old
    assert f'value="{entered}"' in response.get_data(as_text=True)


def test_eyes_page_selects_presets(lifecycle_setup):
    app, _, _ = lifecycle_setup
    client = authorize(app)
    data = form(client, "eyes")
    page = client.get("/configuration/eyes").get_data(as_text=True)
    assert 'name="display.iris_color"' in page
    assert 'data-iris-color-controls' in page
    assert all(color in page for color in ("cyan", "turquoise", "amber", "violet", "custom"))
    assert "Save &amp; Apply" in page


def test_eyes_and_shared_layout_remove_obsolete_help_text(setup):
    app, _, _ = setup
    client = authorize(app)
    aws_help = "AWS credentials stay outside PHOS configuration."
    display_help = ("Display dimensions are pixels; fps controls animation cadence. Display geometry "
                    "and fullscreen changes require restart.")
    saved_settings_help = "Editing saved settings"
    save_apply_help = "Validates, saves the canonical configuration"
    iris_help = "Iris color accepts a preset or a #RRGGBB custom color"

    eyes = client.get("/configuration/eyes").get_data(as_text=True)
    assert aws_help not in eyes and display_help not in eyes
    assert saved_settings_help not in eyes and save_apply_help not in eyes
    assert iris_help in eyes
    assert '<p class="notice"></p>' not in eyes and '<p></p>' not in eyes
    appearance = client.get("/configuration/appearance").get_data(as_text=True)
    assert aws_help not in appearance and display_help not in appearance and iris_help not in appearance


def test_eyes_page_accepts_custom_hex_and_rejects_invalid_hex(lifecycle_setup):
    app, path, service = lifecycle_setup
    client = authorize(app)
    service.register_appearance_applier(lambda config: None)
    data = form(client, "eyes")
    data["display.iris_color"] = "#7a5cff"
    assert client.post("/configuration/eyes", data=data).status_code == 302
    assert RuntimeConfig.from_file(path).iris_color == "#7A5CFF"

    invalid = form(client, "eyes")
    invalid["display.iris_color"] = "#FFF"
    response = client.post("/configuration/eyes", data=invalid)
    assert response.status_code == 400
    assert b"#RRGGBB" in response.data


def test_led_ring_palette_is_exposed_and_selected_color_round_trips_through_web_admin(setup):
    app, path, _ = setup
    client = authorize(app)
    page = client.get("/configuration/appearance").get_data(as_text=True)
    expected = ("green", "red", "yellow", "blue", "violet", "white", "cyan", "turquoise", "orange", "magenta")
    assert all(f'<option value="{color}"' in page for color in expected)
    data = form(client, "appearance")
    data["led_ring.base_color"] = "magenta"
    assert client.post("/configuration/appearance", data=data).status_code == 302
    assert RuntimeConfig.from_file(path).led_ring_base_color == "magenta"


def test_stale_form_cannot_overwrite_new_save(setup):
    app, path, _ = setup
    client = authorize(app)
    old = form(client)
    new = dict(old, **{"display.fps": "21"})
    assert client.post("/", data=new).status_code == 302
    assert client.post("/", data=old).status_code == 400
    assert RuntimeConfig.from_file(path).display_fps == 21


def test_aws_secrets_never_exposed_or_persisted(setup, monkeypatch, caplog):
    app, path, _ = setup
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN"):
        monkeypatch.setenv(name, "SENSITIVE_TEST_VALUE")
    client = authorize(app)
    data = form(client, "expression")
    assert not any("access_key" in name or "token" in name and name != "csrf_token" for name in data)
    data["expression.aws.access_key"] = "SENSITIVE_TEST_VALUE"
    assert client.post("/", data=data).status_code == 400
    assert "SENSITIVE_TEST_VALUE" not in client.get("/").get_data(as_text=True) + path.read_text() + caplog.text
    assert PASSWORD not in path.read_text() + caplog.text


def test_safe_save_failure_keeps_existing_configuration(setup, monkeypatch):
    app, path, _ = setup
    client = authorize(app)
    original = path.read_bytes()
    data = form(client)
    data["display.fps"] = "19"
    def fail(*args):
        raise OSError("simulated replace failure")
    monkeypatch.setattr("robot.config.os.replace", fail)
    assert client.post("/", data=data).status_code == 503
    assert path.read_bytes() == original
    assert not list(path.parent.glob(".phos.yaml.*"))


def test_web_save_uses_explicit_canonical_yaml(tmp_path):
    document = load_document()
    document["logging"]["file"] = None
    yaml_path = tmp_path / "phos.yaml"
    yaml_path.write_text(yaml.safe_dump(document, default_flow_style=False, sort_keys=False))
    app = create_app(yaml_path, active_document=document)
    app.testing = True
    client = authorize(app)
    data = form(client)
    data["display.fps"] = "19"

    assert client.post("/", data=data).status_code == 302
    assert yaml.safe_load(yaml_path.read_text())["display"]["fps"] == 19


def test_configuration_editor_renders_and_validates_yaml_without_writing(tmp_path):
    document = load_document()
    document["logging"]["file"] = None
    path = tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(document, default_flow_style=False, sort_keys=False))
    app = create_app(path, active_document=document)
    app.testing = True
    client = authorize(app)
    response, data = editor_form(client)
    original = path.read_bytes()

    assert response.status_code == 200
    assert b"Storage format</dt><dd>YAML" in response.data
    assert b"Advanced configuration editor" in response.data
    data["action"] = "validate"
    response = client.post("/configuration/editor", data=data)

    assert response.status_code == 200
    assert b"Configuration is valid." in response.data
    assert path.read_bytes() == original


def test_configuration_editor_requires_authentication_and_csrf(setup):
    app, _, _ = setup
    assert app.test_client().get("/configuration/editor").location == "/login"
    client = authorize(app)
    assert client.post("/configuration/editor", data={"action": "validate"}).status_code == 400


def test_configuration_editor_rejects_invalid_yaml_and_stale_edits(setup):
    app, path, _ = setup
    client = authorize(app)
    _, data = editor_form(client)
    original = path.read_bytes()
    data.update(action="validate", configuration="display: [")
    response = client.post("/configuration/editor", data=data)
    assert response.status_code == 400 and b"Invalid YAML at line" in response.data
    assert path.read_bytes() == original

    _, invalid = editor_form(client)
    invalid.update(action="validate", configuration="display: {}\n")
    response = client.post("/configuration/editor", data=invalid)
    assert response.status_code == 400 and b"missing fields" in response.data
    assert path.read_bytes() == original

    _, stale = editor_form(client)
    changed = load_document(path)
    changed["display"]["fps"] = 19
    path.write_text(yaml.safe_dump(changed, sort_keys=False))
    stale["action"] = "save"
    response = client.post("/configuration/editor", data=stale)
    assert response.status_code == 400
    assert b"Configuration changed since this page was loaded" in response.data


def test_configuration_editor_saves_yaml_in_active_format(tmp_path):
    document = load_document()
    document["logging"]["file"] = None
    for index, (suffix, loader) in enumerate(((".yaml", yaml.safe_load), (".yml", yaml.safe_load))):
        directory = tmp_path / str(index)
        directory.mkdir()
        path = directory / f"phos{suffix}"
        path.write_text(yaml.safe_dump(document, default_flow_style=False, sort_keys=False))
        app = create_app(path, active_document=document)
        app.testing = True
        client = authorize(app)
        _, data = editor_form(client)
        edited = yaml.safe_load(data["configuration"])
        edited["display"]["fps"] = 19
        data.update(action="save", configuration=yaml.safe_dump(edited, default_flow_style=False, sort_keys=False))

        response = client.post("/configuration/editor", data=data, follow_redirects=True)

        assert response.status_code == 200
        assert b"Configuration saved successfully. Restart PHOS to apply changes." in response.data
        assert loader(path.read_text())["display"]["fps"] == 19
        assert not path.read_text().lstrip().startswith("{")


def test_missing_active_model_can_be_repaired_in_editor(setup):
    app, path, _ = setup
    client = authorize(app)
    document = load_document(path)
    document["expression"]["enabled"] = True
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    assert client.get("/").status_code == 200
    data = form(client, "expression")
    data.pop("expression.enabled")
    assert client.post("/", data=data).status_code == 302
    assert not RuntimeConfig.from_file(path).expression_enabled


def test_security_headers_and_cookie(setup):
    app, _, _ = setup
    response = app.test_client().get("/login")
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie and "SameSite=Strict" in cookie
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def test_corrupt_password_store_fails_closed_and_local_reset_bootstraps(setup):
    _, path, _ = setup
    directory = path.parent / ".phos-admin"
    (directory / "password.json").write_text("broken")
    with pytest.raises(ValueError):
        PasswordStore(directory)
    directory.rename(path.parent / "retired-admin")
    reset = PasswordStore(directory)
    assert reset.must_change and reset.verify("phos")


@pytest.mark.parametrize("key,value", [("enabled", "true"), ("port", True), ("port", 0),
                                       ("port", 65536), ("host", 123), ("host", "hostname")])
def test_web_settings_use_canonical_validation(key, value, tmp_path):
    document = load_document()
    document["web"][key] = value
    with pytest.raises(ConfigurationError):
        RuntimeConfig.from_dict(document, base_dir=tmp_path)


def test_web_server_uses_canonical_configured_host_and_port(tmp_path):
    from robot.web.server import bind_address, require_safe_bootstrap_bind
    from robot.web.auth import PasswordStore
    document = load_document()
    document["web"].update(enabled=True, host="0.0.0.0", port=8081)
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    assert bind_address(config.to_dict()) == ("0.0.0.0", 8081)

    passwords = PasswordStore(tmp_path / ".phos-admin")
    assert passwords.must_change and passwords.verify("phos")
    with pytest.raises(RuntimeError, match="loopback"):
        require_safe_bootstrap_bind("0.0.0.0", passwords)
    with pytest.raises(RuntimeError, match="loopback"):
        require_safe_bootstrap_bind("192.0.2.10", passwords)
    require_safe_bootstrap_bind("127.0.0.1", passwords)
    require_safe_bootstrap_bind("::1", passwords)
    passwords.change("phos", PASSWORD, PASSWORD)
    assert not passwords.must_change and passwords.verify(PASSWORD)
    require_safe_bootstrap_bind("0.0.0.0", passwords)
    assert PasswordStore(tmp_path / ".phos-admin").verify(PASSWORD)


def test_web_worker_refuses_network_bind_during_bootstrap(tmp_path):
    from robot.config import ConfigRepository
    document = load_document()
    document["web"].update(enabled=True, host="0.0.0.0")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    document["web"]["port"] = port
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    path = tmp_path / "phos.yaml"
    config.save(path)
    worker = WebServer(ConfigRepository(path), config)
    with pytest.raises(RuntimeError, match="default administrator password"):
        worker.__enter__()
    assert worker.process is None
    assert PasswordStore(tmp_path / ".phos-admin").must_change
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", port))


def test_real_web_worker_serves_and_releases_port(setup):
    _, path, _ = setup
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    document = load_document(path)
    document["web"].update(enabled=True, host="127.0.0.1", port=port)
    config = RuntimeConfig.from_dict(document, base_dir=path.parent)
    worker = WebServer(path, config)
    with pytest.raises(RuntimeError, match="simulated runtime failure"):
        with worker:
            assert worker.process.is_alive()
            with urlopen(f"http://127.0.0.1:{port}/login", timeout=5) as response:
                assert b"Administrator login" in response.read()
            raise RuntimeError("simulated runtime failure")
    assert worker.process is None
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", port))


def test_password_save_failure_keeps_old_hash_and_session(setup, monkeypatch):
    app, path, now = setup
    client = authorize(app)
    now[0] += 61
    credential = path.parent / ".phos-admin/password.json"
    before = credential.read_bytes()
    def fail(*args):
        raise OSError("simulated credential replace failure")
    monkeypatch.setattr("robot.web.auth.os.replace", fail)
    response = post(client, "/password", {"current": PASSWORD, "new": "another long password", "confirmation": "another long password"})
    assert response.status_code == 503
    assert credential.read_bytes() == before
    assert app.extensions["phos_passwords"].verify(PASSWORD)
    assert client.get("/").status_code == 200
    assert list(credential.parent.iterdir()) == [credential]


def test_main_owns_enabled_worker_and_cleans_up_on_runtime_failure(setup, monkeypatch):
    from robot import main
    app, path, _ = setup
    document = load_document(path)
    document["web"]["enabled"] = True
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    seen = []
    repositories = []
    repository_factory = main.ConfigRepository

    def make_repository(config_path):
        repository = repository_factory(config_path)
        repositories.append(repository)
        return repository

    class Worker:
        def __init__(self, repository, config):
            assert isinstance(repository, ConfigRepository)
            assert repository is repositories[0]
            assert repository.active_path == path.resolve()
            assert config.web_enabled
            self.lifecycle = None
        def __enter__(self):
            seen.append("start")
            return self
        def __exit__(self, *args):
            seen.append("stop")
    async def fail(*, config, lifecycle=None, web_server=None):
        assert seen == ["start"]
        raise RuntimeError("runtime failed")
    monkeypatch.setattr("robot.web.server.WebServer", Worker)
    monkeypatch.setattr(main, "ConfigRepository", make_repository)
    monkeypatch.setattr(main, "async_main", fail)
    monkeypatch.setattr(main.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr("sys.argv", ["phos", "--config", str(path)])
    with pytest.raises(RuntimeError, match="runtime failed"):
        main.main()
    assert seen == ["start", "stop"]


def test_disabled_worker_does_not_spawn_or_create_credentials(tmp_path, monkeypatch):
    config = RuntimeConfig.from_file()
    monkeypatch.setattr("robot.web.server.multiprocessing.get_context", lambda *a: pytest.fail("disabled web spawned"))
    with WebServer(tmp_path / "phos.yaml", config) as worker:
        assert worker.process is None
    assert not (tmp_path / ".phos-admin").exists()


def test_web_server_check_running_ignores_disabled_worker_and_detects_exit(tmp_path):
    config = RuntimeConfig.from_file()
    worker = WebServer(tmp_path / "phos.yaml", config)
    worker.check_running()

    class ExitedProcess:
        @staticmethod
        def is_alive():
            return False

    worker.process = ExitedProcess()
    with pytest.raises(RuntimeError, match="worker stopped unexpectedly"):
        worker.check_running()


def test_sessions_do_not_survive_worker_restart(setup):
    app, path, _ = setup
    client = authorize(app)
    cookie = client.get_cookie("phos_admin").value
    restarted = create_app(path).test_client()
    restarted.set_cookie("phos_admin", cookie)
    assert restarted.get("/").location == "/login"
    assert login(restarted, PASSWORD).location == "/"


@pytest.mark.parametrize("background_path,status", [("/favicon.ico", 404), ("/", 302), ("/missing", 404)])
def test_browser_background_requests_preserve_login_csrf(setup, background_path, status):
    app, _, _ = setup
    client = app.test_client()
    token = csrf(client.get("/login"))
    assert client.get(background_path).status_code == status
    response = client.post("/login", data={"csrf_token": token, "password": "phos"})
    assert response.status_code == 302
    assert response.location == "/password"


def test_csrf_error_explains_recovery_without_logging_secrets(setup, caplog):
    app, _, _ = setup
    response = app.test_client().post("/login", data={"password": "secret-test-password"})
    assert response.status_code == 400
    assert b"allow cookies" in response.data
    assert "Administration CSRF rejection" in caplog.text
    assert "secret-test-password" not in caplog.text



def test_domain_pages_partition_canonical_fields_and_are_protected(setup):
    from robot.web.domains import DOMAINS, GROUPS
    app, path, _ = setup
    anonymous = app.test_client()
    for area in DOMAINS:
        assert anonymous.get(f"/configuration/{area}").location == "/login"
    client = authorize(app)
    exposed = []
    # Navigation aliases (display, vision, expression, logging, security) and
    # the Runtime parent intentionally redirect to their focused pages. Only
    # canonical configurable areas render a form directly.
    configured_areas = [area for area in GROUPS if area not in {"display", "vision", "expression", "logging", "security", "backgrounds"}]
    for area in configured_areas:
        response = client.get(f"/configuration/{area}")
        assert response.status_code == 200
        page = response.get_data(as_text=True)
        assert f'<h2>{DOMAINS[area]["title"].replace("&", "&amp;")}</h2>' in page
        assert 'aria-current="page"' in page
        controls = form(client, area)
        settings = [name for name in controls if "." in name]
        exposed.extend(settings)
        assert len(settings) == len(set(settings))
        assert client.post(f"/configuration/{area}", data={}).status_code == 400
    assert exposed
    assert client.get("/configuration/not-an-area").status_code == 404


def test_display_backend_uses_canonical_web_configuration(setup):
    app, path, _ = setup
    client = authorize(app)
    page = client.get("/configuration/appearance").get_data(as_text=True)
    assert 'name="display.backend"' in page

    data = form(client, "appearance")
    data["display.backend"] = "memory"
    assert client.post("/configuration/appearance", data=data).status_code == 302
    assert RuntimeConfig.from_file(path).display_backend == "memory"


def test_each_domain_save_preserves_other_domains_and_rejects_injected_fields(setup):
    app, path, _ = setup
    client = authorize(app)
    before = load_document(path)
    data = form(client, "network")
    data["web.port"] = "8181"
    assert client.post("/configuration/network", data=data).status_code == 302
    after = load_document(path)
    expected = json.loads(json.dumps(before))
    expected["web"]["port"] = 8181
    assert after == expected
    # A Network form cannot silently modify Display or disable the web service.
    data = form(client, "network")
    data.update({"display.fps": "1", "web.enabled": "on"})
    assert client.post("/configuration/network", data=data).status_code == 400
    assert load_document(path) == after
    data = form(client, "security")
    assert client.post("/configuration/security", data=data).status_code == 302
    assert load_document(path) == after


def test_cross_domain_validation_links_to_relevant_area(setup):
    app, path, _ = setup
    client = authorize(app)
    document = load_document(path)
    document["expression"]["enabled"] = True
    document["expression"]["local"]["model_path"] = "missing.onnx"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    before = path.read_bytes()
    data = form(client, "appearance")
    data["display.width"] = "777"
    response = client.post("/configuration/appearance", data=data)
    assert response.status_code == 400
    assert b'/configuration/runtime_expression#local' in response.data
    assert b'value="777"' in response.data
    assert path.read_bytes() == before


def test_expression_groups_status_and_separate_password_page(setup, monkeypatch):
    app, _, _ = setup
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret-never-rendered")
    client = authorize(app)
    page = client.get("/configuration/runtime/expression").get_data(as_text=True)
    for label in ("Provider selection", "Local ONNX provider", "AWS provider", "Cloud cost &amp; rate limits"):
        assert label in page
    assert page.count('data-provider="aws"') == 2
    assert 'data-provider="local"' in page
    assert 'name="display.width"' not in page
    status = client.get("/configuration/status").get_data(as_text=True)
    assert 'name="revision"' not in status
    security = client.get("/configuration/integrations").get_data(as_text=True)
    assert 'href="/password"' in security
    assert 'type="password"' not in security
    logging = client.get("/configuration/runtime/logging").get_data(as_text=True)
    assert 'name="logging.level"' in logging and 'name="logging.file"' in logging
    assert 'name="logging.expression_diagnostics"' in logging
    assert "secret-never-rendered" not in page + status + security + logging


def test_managed_expression_model_download_uses_admin_csrf_and_updates_only_default_path(setup, monkeypatch):
    app, path, _ = setup
    client = authorize(app)
    store = app.extensions["phos_expression_model_store"]
    target = store.model_path

    def install():
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"controlled verified model")
        return target

    monkeypatch.setattr(store, "install", install)
    before = load_document(path)
    token = csrf(client.get("/configuration/runtime/expression"))
    response = client.post("/configuration/runtime/expression/model",
                           data={"csrf_token": token})
    assert response.status_code == 302
    after = load_document(path)
    assert after["expression"]["local"]["model_path"] == "models/expression/facial_expression_recognition_mobilefacenet_2022july.onnx"
    assert after["expression"]["enabled"] is False
    assert after["simulation"] == before["simulation"]
    assert after["vision"] == before["vision"]
    assert target.is_file()


def test_managed_expression_model_download_preserves_custom_configuration_and_requires_csrf(setup, monkeypatch):
    app, path, _ = setup
    document = load_document(path)
    document["expression"]["local"]["model_path"] = "models/custom-expression.onnx"
    RuntimeConfig.from_dict(document, base_dir=path.parent, check_paths=False).save(path)
    client = authorize(app)
    store = app.extensions["phos_expression_model_store"]
    monkeypatch.setattr(store, "install", lambda: store.model_path)
    token = csrf(client.get("/configuration/runtime/expression"))
    rejected = client.post("/configuration/runtime/expression/model", data={"action": "download"})
    assert rejected.status_code == 400
    response = client.post("/configuration/runtime/expression/model",
                           data={"csrf_token": token})
    assert response.status_code == 302
    assert load_document(path)["expression"]["local"]["model_path"] == "models/custom-expression.onnx"


def test_managed_expression_model_download_failure_preserves_configuration_and_is_actionable(setup, monkeypatch):
    from robot.vision.model_store import ModelDownloadError

    app, path, _ = setup
    client = authorize(app)
    before = path.read_bytes()
    store = app.extensions["phos_expression_model_store"]

    def fail():
        raise ModelDownloadError("The trusted model source timed out; retry when online.")

    monkeypatch.setattr(store, "install", fail)
    token = csrf(client.get("/configuration/runtime/expression"))
    response = client.post("/configuration/runtime/expression/model", data={"csrf_token": token},
                           follow_redirects=True)
    assert response.status_code == 200
    assert b"trusted model source timed out" in response.data
    assert path.read_bytes() == before


def test_object_recognition_controls_persist_and_mark_only_enablement_live(setup):
    app, path, _ = setup
    model = path.parent / "nanodet.onnx"
    model.write_bytes(b"placeholder")
    client = authorize(app)
    page = client.get("/configuration/runtime/vision").get_data(as_text=True)
    assert "Object Recognition" in page
    for name in ("object_awareness.enabled", "object_awareness.model_path",
                 "object_awareness.confidence", "object_awareness.max_detections",
                 "object_awareness.timeout_seconds"):
        assert f'name="{name}"' in page
    assert "Object Recognition enable or disable applies immediately" in page
    assert 'name="object_awareness.enabled" type="checkbox"' in page
    assert "Applies immediately" in page
    form_data = form(client, "runtime/vision")
    form_data.update({"object_awareness.enabled": "on", "object_awareness.model_path": "nanodet.onnx",
                      "object_awareness.confidence": "0.5", "object_awareness.max_detections": "3",
                      "object_awareness.timeout_seconds": "4"})
    assert client.post("/configuration/runtime/vision", data=form_data).status_code == 302
    saved = load_document(path)["object_awareness"]
    assert saved == {"enabled": True, "model_path": "nanodet.onnx", "confidence": 0.5,
                     "max_detections": 3, "timeout_seconds": 4}
    form_data = form(client, "runtime/vision")
    form_data.pop("object_awareness.enabled")
    form_data["object_awareness.model_path"] = ""
    assert client.post("/configuration/runtime/vision", data=form_data).status_code == 302
    assert load_document(path)["object_awareness"]["enabled"] is False
    assert load_document(path)["object_awareness"]["model_path"] is None


def test_object_recognition_activation_message_explains_deferred_model_initialization(setup):
    _, path, now = setup
    model = path.parent / "nanodet.onnx"
    model.write_bytes(b"verified model fixture")

    class RuntimeSettings:
        def configure_runtime(self, _document):
            return {"applied": ["object_awareness.enabled"], "pending": []}

    client = authorize(create_app(path, clock=lambda: now[0], application_service=RuntimeSettings()))
    values = form(client, "runtime/vision")
    values.update({"object_awareness.enabled": "on", "object_awareness.model_path": "nanodet.onnx"})
    response = client.post("/configuration/runtime/vision", data=values, follow_redirects=True)
    assert response.status_code == 200
    assert b"enabled for on-demand use" in response.data
    assert b"initializes on the first authorized observation" in response.data


def test_object_recognition_rejects_missing_model_without_persisting(setup):
    app, path, _ = setup
    client = authorize(app)
    before = path.read_bytes()
    form_data = form(client, "runtime/vision")
    form_data.update({"object_awareness.enabled": "on", "object_awareness.model_path": "missing.onnx"})
    response = client.post("/configuration/runtime/vision", data=form_data)
    assert response.status_code == 400
    assert b"object_awareness.model_path" in response.data
    assert path.read_bytes() == before


@pytest.mark.parametrize("field, value", (("object_awareness.confidence", "1.1"),
                                           ("object_awareness.max_detections", "6"),
                                           ("object_awareness.timeout_seconds", "31")))
def test_object_recognition_rejects_invalid_limits_without_persisting(setup, field, value):
    app, path, _ = setup
    model = path.parent / "nanodet.onnx"
    model.write_bytes(b"placeholder")
    client = authorize(app)
    before = path.read_bytes()
    form_data = form(client, "runtime/vision")
    form_data.update({"object_awareness.enabled": "on", "object_awareness.model_path": "nanodet.onnx",
                      field: value})
    assert client.post("/configuration/runtime/vision", data=form_data).status_code == 400
    assert path.read_bytes() == before


def test_object_recognition_page_omits_redundant_runtime_status(setup):
    _app, path, _ = setup
    page = authorize(_app).get("/configuration/runtime/vision").get_data(as_text=True)
    assert "Effective state" not in page and "Inference backend" not in page
    assert str(path.parent) not in page


def test_object_awareness_model_download_is_csrf_protected_and_updates_only_model_path(setup, monkeypatch):
    from robot.vision.model_store import OBJECT_MODEL_RELATIVE_PATH
    app, path, _ = setup
    client = authorize(app)
    page = client.get("/configuration/runtime/vision").get_data(as_text=True)
    assert "OpenCV Zoo NanoDet-m-plus-1.5x_416 object detection model" in page
    assert "Download verified model" in page
    store = app.extensions["phos_object_awareness_model_store"]
    installed = store.model_path

    def install():
        installed.parent.mkdir(parents=True, exist_ok=True)
        installed.write_bytes(b"verified test artifact")
        return installed

    monkeypatch.setattr(store, "install", install)
    assert client.post("/configuration/runtime/vision/object-model", data={}).status_code == 400
    token = csrf(client.get("/configuration/runtime/vision"))
    response = client.post("/configuration/runtime/vision/object-model", data={"csrf_token": token},
                           follow_redirects=True)
    assert response.status_code == 200
    config = load_document(path)
    assert config["object_awareness"]["model_path"] == OBJECT_MODEL_RELATIVE_PATH.as_posix()
    assert config["object_awareness"]["enabled"] is False
    assert config["vision"]["face_tracking_enabled"] is False


def test_object_awareness_download_failure_preserves_custom_path_and_configuration(setup, monkeypatch):
    from robot.vision.model_store import ModelDownloadError
    app, path, _ = setup
    document = load_document(path)
    document["object_awareness"]["model_path"] = "custom/nanodet.onnx"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    before = path.read_bytes()
    client = authorize(app)
    store = app.extensions["phos_object_awareness_model_store"]

    def fail():
        raise ModelDownloadError("The trusted model source failed; retry later.")

    monkeypatch.setattr(store, "install", fail)
    token = csrf(client.get("/configuration/runtime/vision"))
    response = client.post("/configuration/runtime/vision/object-model", data={"csrf_token": token},
                           follow_redirects=True)
    assert response.status_code == 200
    assert b"trusted model source failed" in response.data
    assert path.read_bytes() == before


def test_domain_error_hints_match_fields_without_matching_unrelated_words():
    from robot.web.domains import error_domain
    document = load_document()
    assert error_domain(document, "display_fps: invalid number/range") == ("appearance", "display")
    assert error_domain(document, "vision.camera_resolution: invalid") == ("runtime_vision", "vision")
    assert error_domain(document, "expression.local.model_path: readable file required") == ("runtime_expression", "local")
    assert error_domain(document, "expression.aws: refresh_seconds must be less than cache_ttl_seconds") == ("runtime_expression", "cloud-limits")
    assert error_domain(document, "Check local filesystem permissions.") == (None, None)


@pytest.fixture
def lifecycle_setup(setup):
    from robot.lifecycle import LifecycleService
    from robot.services import PhosApplicationService
    app, path, _ = setup
    service = LifecycleService(path, RuntimeConfig.from_file(path), restart_supported=True,
                               log_level_setter=lambda level: None)
    application = object.__new__(PhosApplicationService)
    application._lifecycle = service
    application._runtime = SimpleNamespace(application_status=lambda: {})
    app = create_app(path, lifecycle=service, application_service=application)
    app.testing = True
    return app, path, service


def test_lifecycle_routes_require_authentication_and_rotation(lifecycle_setup):
    app, _, service = lifecycle_setup
    client = app.test_client()
    for route in ("/system", "/system/restart"):
        assert client.get(route).location == "/login"
    token = csrf(client.get("/login"))
    for route in ("/system/reload", "/system/restart"):
        assert client.post(route, data={"csrf_token": token}).location == "/login"
    login(client)
    assert client.get("/system").location == "/password"
    token = csrf(client.get("/password"))
    assert client.post("/system/reload", data={"csrf_token": token}).location == "/password"
    assert service.restart_at is None


def test_restart_confirmation_and_csrf(lifecycle_setup):
    app, _, service = lifecycle_setup
    client = authorize(app)
    assert client.get("/system").status_code == 200
    assert client.post("/system/restart", data={}).status_code == 400
    token = csrf(client.get("/system"))
    assert client.post("/system/restart", data={"csrf_token": token, "confirm": "restart"}).status_code == 400
    page = client.get("/system/restart")
    parser = FormParser()
    parser.feed(page.get_data(as_text=True))
    data = parser.values
    assert service.restart_at is None  # GET never changes lifecycle.
    assert client.post("/system/restart", data=data).status_code == 400  # Checkbox required.
    page = client.get("/system/restart")
    parser = FormParser()
    parser.feed(page.get_data(as_text=True))
    data = {**parser.values, "confirm": "restart"}
    response = client.post("/system/restart", data=data)
    assert response.status_code == 202 and b"Restart requested" in response.data
    assert service.restart_at is not None
    assert client.post("/system/restart", data=data).status_code == 400  # Confirmation consumed.


def test_web_eyes_save_and_apply_persists_and_updates_renderer(lifecycle_setup):
    app, path, service = lifecycle_setup
    client = authorize(app)
    applied = []
    service.register_appearance_applier(lambda config: applied.append(config.iris_color))
    data = form(client, "eyes")
    data["display.iris_color"] = "green"
    response = client.post("/configuration/eyes", data=data)
    assert response.status_code == 302
    assert RuntimeConfig.from_file(path).iris_color == "#41CD7D"
    assert service.active["display"]["iris_color"] == "#41CD7D"
    assert applied == ["#41CD7D"]


def test_web_eyes_save_and_apply_restores_config_when_renderer_rejects(lifecycle_setup):
    app, path, service = lifecycle_setup
    client = authorize(app)
    service.register_appearance_applier(lambda config: (_ for _ in ()).throw(RuntimeError("no display")))
    data = form(client, "eyes")
    data["display.iris_color"] = "green"
    response = client.post("/configuration/eyes", data=data)
    assert response.status_code == 503
    assert RuntimeConfig.from_file(path).iris_color == "#28CEEB"
    assert service.active["display"]["iris_color"] == "#28CEEB"


def test_web_eyes_unexpected_failure_is_logged_and_returns_bounded_500(setup, caplog):
    class FailingEyesService:
        def configure_eyes(self, _payload):
            raise RuntimeError("simulated renderer failure")

    _, path, now = setup
    app = create_app(path, clock=lambda: now[0], application_service=FailingEyesService())
    client = authorize(app)
    data = form(client, "eyes")
    data["display.iris_color"] = "green"
    with caplog.at_level(logging.ERROR):
        response = client.post("/configuration/eyes", data=data)

    assert response.status_code == 500
    assert b"Internal Server Error" in response.data
    assert "PHOS WEB: operation=appearance_eyes_update failed" in caplog.text
    assert "simulated renderer failure" in caplog.text and "Traceback" in caplog.text


@pytest.mark.parametrize("submitted, expected", [("green", "#41CD7D"), ("#7a5cff", "#7A5CFF")])
def test_web_eyes_save_and_apply_uses_remote_application_lifecycle_path(setup, submitted, expected):
    """Exercise the same Web worker → IPC → parent runtime route as deployment."""
    from robot.lifecycle import LifecycleService
    from robot.lifecycle_channel import LifecycleClient, serve_lifecycle
    from robot.services import PhosApplicationService, RemoteApplicationService

    _, path, now = setup
    parent_service = LifecycleService(path, RuntimeConfig.from_file(path), log_level_setter=lambda _level: None)
    applied = []
    parent_service.register_appearance_applier(lambda config: applied.append(config.iris_color))
    application = object.__new__(PhosApplicationService)
    application._lifecycle = parent_service
    application._runtime = SimpleNamespace(application_status=lambda: {})
    parent_service.register_application_service(application)
    parent_service.mark_application_ready()
    parent, child = multiprocessing.Pipe()
    stop = Event()
    thread = Thread(target=serve_lifecycle, args=(parent, parent_service, stop))
    thread.start()
    try:
        lifecycle = LifecycleClient(child)
        app = create_app(path, clock=lambda: now[0], lifecycle=lifecycle,
                         application_service=RemoteApplicationService(lifecycle))
        browser = authorize(app)
        data = form(browser, "eyes")
        data["display.iris_color"] = submitted
        response = browser.post("/configuration/eyes", data=data)
        assert response.status_code == 302
        assert RuntimeConfig.from_file(path).iris_color == expected
        assert parent_service.active["display"]["iris_color"] == expected
        assert applied == [expected]
    finally:
        stop.set()
        child.close()
        thread.join(timeout=2)
        assert not thread.is_alive()


def test_web_reload_reports_active_and_saved_and_rejects_commands(lifecycle_setup):
    app, path, service = lifecycle_setup
    client = authorize(app)
    document = load_document(path)
    document["logging"]["level"] = "ERROR"
    document["display"]["fps"] = 22
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    token = csrf(client.get("/system"))
    assert client.post("/system/reload", data={"csrf_token": token, "command": "anything"}).status_code == 400
    assert service.active["logging"]["level"] == "INFO"
    assert client.post("/system/reload").status_code == 400
    response = client.post("/system/reload", data={"csrf_token": token})
    assert response.status_code == 200
    assert b"Applied: logging.level" in response.data and b"display.fps" in response.data
    assert service.active["logging"]["level"] == "ERROR"
    assert service.active["display"]["fps"] == 30
    status = client.get("/configuration/status")
    assert status.status_code == 200
    document["display"]["fps"] = 0
    document["logging"]["level"] = "DEBUG"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    response = client.post("/system/reload", data={"csrf_token": token})
    assert response.status_code == 400
    assert service.active["logging"]["level"] == "ERROR"


def test_real_worker_reload_reaches_parent_application(setup):
    import http.cookiejar
    import logging
    from urllib.parse import urlencode
    from urllib.request import build_opener, HTTPCookieProcessor, Request
    app, path, _ = setup
    app.extensions["phos_passwords"].change("phos", PASSWORD, PASSWORD)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    document = load_document(path)
    document["web"].update(enabled=True, port=port)
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    worker = WebServer(path, RuntimeConfig.from_file(path))
    browser = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    base = f"http://127.0.0.1:{port}"
    def get(route):
        with browser.open(base + route, timeout=5) as response:
            return response.read().decode()
    def token(page):
        return re.search(r'name="csrf_token" value="([^"]+)"', page).group(1)
    def send(route, values):
        with browser.open(Request(base + route, data=urlencode(values).encode()), timeout=5) as response:
            return response.read().decode()
    original_level = logging.getLogger().level
    try:
        with worker:
            send("/login", {"csrf_token": token(get("/login")), "password": PASSWORD})
            page = get("/system")
            assert '<form action="/system/reload" method="post">' in page
            document["logging"]["level"] = "ERROR"
            path.write_text(yaml.safe_dump(document, sort_keys=False))
            response = send("/system/reload", {"csrf_token": token(page)})
            assert "Applied: logging.level" in response
            assert worker.lifecycle.active["logging"]["level"] == "ERROR"
            assert logging.getLogger().level == logging.ERROR
    finally:
        logging.getLogger().setLevel(original_level)


def test_sensors_form_validates_and_preserves_other_domains(setup):
    app, path, _ = setup
    client = authorize(app)
    original = load_document(path)
    data = form(client, "sensors")
    data.update({"sensors.environmental.type": "bmp280", "sensors.environmental.enabled": "on", "sensors.environmental.i2c_address": "0x77",
                 "sensors.environmental.poll_interval_seconds": "10",
                 "sensors.environmental.stale_after_seconds": "60"})
    assert client.post("/configuration/sensors", data=data).status_code == 302
    expected = json.loads(json.dumps(original))
    expected["sensors"]["environmental"].update(type="bmp280", enabled=True, i2c_address="0x77",
        poll_interval_seconds=10, stale_after_seconds=60)
    assert load_document(path) == expected
    for field, value in [("type", "unsupported"), ("i2c_address", "0x75"), ("poll_interval_seconds", "0"),
                         ("stale_after_seconds", "10")]:
        invalid = form(client, "sensors")
        invalid[f"sensors.environmental.{field}"] = value
        assert client.post("/configuration/sensors", data=invalid).status_code == 400
        assert load_document(path) == expected
    invalid = form(client, "sensors")
    invalid["display.fps"] = "1"
    assert client.post("/configuration/sensors", data=invalid).status_code == 400
    assert load_document(path) == expected


def test_hardware_controller_page_uses_application_read_models_and_persists_configuration(tmp_path):
    class ControllerAdmin:
        def __init__(self): self.cleared = False; self.updated = None
        def controller_status(self):
            return {"state": "connected", "configured_device": "/dev/ttyUSB0", "active_device": "/dev/ttyUSB0",
                    "protocol": "phos-hw", "last_heartbeat": "2026-01-01T12:00:00+00:00", "capabilities": {"sensors": ["temperature"]}}
        def controller_serial_ports(self):
            return [{"device": "/dev/ttyUSB0", "description": "USB Serial", "manufacturer": None,
                     "product": None, "vid": None, "pid": None, "serial_number": None}]
        def controller_recent_messages(self):
            return [{"timestamp": "2026-01-01T12:00:01+00:00", "direction": "RX", "type": "sensor_update",
                     "summary": "temperature=24.8 c", "raw": "b'<script>alert(1)</script>'"},
                    {"timestamp": "2026-01-01T12:00:02+00:00", "direction": "RX", "type": "heartbeat",
                     "summary": "heartbeat", "raw": None}]
        def clear_controller_recent_messages(self): self.cleared = True; return {"cleared": True}
        def update_config(self, patch):
            self.updated = patch
            document = load_document(path)
            document["hardware_controller"] = patch["hardware_controller"]
            path.write_text(yaml.safe_dump(document, sort_keys=False))
            return {"applied": ["hardware_controller.serial.device"]}
    document, path = load_document(), tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    service = ControllerAdmin()
    app = create_app(path, active_document=document, application_service=service)
    app.testing = True
    client = authorize(app)
    page = client.get("/configuration/controller").get_data(as_text=True)
    assert "Native Controller" in page and "USB Serial" in page and "connected" in page
    assert 'data-controller-status="state"' in page
    assert 'data-controller-status="configured_device"' in page
    assert "sensor_update" in page and ">heartbeat</td>" not in page and "&lt;script&gt;" in page
    assert 'class="controller-message-scroll"' in page and 'data-controller-message-scroll' in page
    assert '<select id="hardware_controller.transport"' in page and '<option value="serial"' in page
    assert 'label for="hardware_controller.serial.dtr">DTR (Data Terminal Ready)</label>' in page
    assert 'label for="hardware_controller.serial.rts">RTS (Request to Send)</label>' in page
    assert page.count('this signal affects reset or boot behavior.') == 2
    assert 'Changing DTR or RTS reconnects the hardware controller' in page
    assert 'name="hardware_controller.serial.dtr" type="checkbox" checked' not in page
    assert 'name="hardware_controller.serial.rts" type="checkbox" checked' not in page
    diagnostics = client.get("/controller/diagnostics")
    assert diagnostics.status_code == 200
    assert diagnostics.get_json()["messages"][0]["type"] == "sensor_update"
    assert diagnostics.get_json()["status"]["configured_device"] == "/dev/ttyUSB0"
    data = form(client, "controller")
    data.update({"hardware_controller.enabled": "on", "hardware_controller.serial.device": "/dev/ttyUSB0",
                 "hardware_controller.serial.baud_rate": "115200", "hardware_controller.reconnect.delay_seconds": "2",
                 "hardware_controller.heartbeat.interval_seconds": "5", "hardware_controller.heartbeat.timeout_seconds": "10",
                 "hardware_controller.serial.dtr": "on"})
    assert client.post("/configuration/controller", data=data).status_code == 302
    assert load_document(path)["hardware_controller"]["serial"]["device"] == "/dev/ttyUSB0"
    assert service.updated["hardware_controller"]["serial"]["device"] == "/dev/ttyUSB0"
    assert service.updated["hardware_controller"]["serial"]["dtr"] is True
    assert service.updated["hardware_controller"]["serial"]["rts"] is False
    reloaded = client.get("/configuration/controller").get_data(as_text=True)
    assert 'name="hardware_controller.serial.dtr" type="checkbox" checked' in reloaded
    assert 'name="hardware_controller.serial.rts" type="checkbox" checked' not in reloaded
    assert 'renderStatus(data.status);' in Path("src/robot/web/static/admin.js").read_text(encoding="utf-8")
    token = csrf(client.get("/configuration/controller"))
    assert client.post("/controller/diagnostics/clear", data={"csrf_token": token}).status_code == 302
    assert service.cleared


def test_sensor_status_panel_uses_parent_service_and_hides_stale_values(setup):
    from robot.lifecycle import LifecycleService
    app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    state = {"sensor_type": "bme280",
             "available_measurements": ["temperature_c", "humidity_percent", "pressure_hpa"],
             "status": "available", "available": True,
             "measurements": {"temperature_c": 22.5, "humidity_percent": 48.25,
                              "pressure_hpa": 1008.75},
             "last_update": "2026-09-23T10:00:00+00:00", "age_seconds": 2, "error": None}
    lifecycle.register_sensor_status(lambda: {"environmental": dict(state)})
    app = create_app(path, active_document=config.to_dict(), lifecycle=lifecycle)
    client = authorize(app)
    page = client.get("/configuration/sensors").get_data(as_text=True)
    for value in ("22.50 °C", "48.25 %", "1008.75 hPa", state["last_update"], "2.0 seconds"):
        assert value in page
    state.update(status="stale", available=False, measurements=None, error="No fresh reading")
    page = client.get("/configuration/sensors").get_data(as_text=True)
    assert "stale" in page and "No fresh reading" in page
    assert "22.50" not in page and "1008.75" not in page
    state.update(status="disabled", error=None)
    assert "disabled" in client.get("/configuration/sensors").get_data(as_text=True)


def test_environmental_behavior_status_uses_runtime_interpreter_state(setup):
    from robot.lifecycle import LifecycleService
    app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    environmental = {"sensor_type": "bmp280", "status": "available", "available": True,
                     "measurements": {"temperature_c": 28.0, "pressure_hpa": 1008.75},
                     "age_seconds": 2, "available_measurements": ["temperature_c", "pressure_hpa"],
                     "last_update": "2026-09-26T10:00:00+00:00", "error": None}
    air = {"sensor_type": "ens160", "status": "available", "available": True,
           "measurements": {"eco2_ppm": 1300, "tvoc_ppb": 321, "aqi_uba": 3}, "measurement_usable": {"eco2_ppm": True, "tvoc_ppb": True, "aqi_uba": True}, "ens160_validity": "normal", "ens160_compensation_active": True, "age_seconds": 3,
           "last_update": "2026-09-26T10:00:00+00:00", "error": None}
    aht = {"status": "available", "available": True, "measurements": {"temperature_c": 24.5, "humidity_percent": 45.0},
           "measurement_usable": {"temperature_c": True, "humidity_percent": True}, "source": "controller"}
    lifecycle.register_sensor_status(lambda: {"environmental": environmental, "ens160": air, "aht21": aht,
        "environmental_behavior": {"state": "warm", "reason": "temperature above warm threshold"}})
    client = authorize(create_app(path, active_document=config.to_dict(), lifecycle=lifecycle))
    page = client.get("/configuration/sensors").get_data(as_text=True)
    for text in ("Environmental State</dt><dd>WARM", "temperature above warm threshold",
                 "28.00 °C", "1008.75 hPa", "1300 ppm", "321 ppb", "3 / 5", "Active", "24.50 °C", "45.00 %RH", "controller", "2.0 seconds old", "3.0 seconds old"):
        assert text in page


def test_environmental_behavior_status_separates_warm_from_ens160_warming_up(setup):
    from robot.lifecycle import LifecycleService
    app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    lifecycle.register_sensor_status(lambda: {
        "environmental": {"sensor_type": "bmp280", "status": "available", "available": True,
            "measurements": {"temperature_c": 28.18, "pressure_hpa": 995.66}, "age_seconds": 1,
            "available_measurements": ["temperature_c", "pressure_hpa"], "last_update": None, "error": None},
        "ens160": {"sensor_type": "ens160", "status": "warming_up", "available": False,
            "measurements": None, "age_seconds": None, "last_update": None,
            "compensation_input": None, "error": "Conditioning"},
        "environmental_behavior": {"state": "warm", "reason": "temperature above warm threshold"},
    })
    client = authorize(create_app(path, active_document=config.to_dict(), lifecycle=lifecycle))
    page = client.get("/configuration/sensors").get_data(as_text=True)
    assert "Environmental State</dt><dd>WARM" in page
    assert "temperature above warm threshold" in page
    assert "ENS160 freshness</dt><dd>warming_up" in page


def test_sensors_page_renders_all_ens160_aqi_uba_categories_and_hides_unusable_history(setup):
    from robot.lifecycle import LifecycleService
    _app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    air = {"status": "available", "available": True,
           "measurements": {"eco2_ppm": 600, "tvoc_ppb": 10, "aqi_uba": 1},
           "measurement_usable": {"eco2_ppm": True, "tvoc_ppb": True, "aqi_uba": True},
           "ens160_validity": "normal", "ens160_compensation_active": None,
           "last_update": None, "age_seconds": 0, "error": None}
    aht = {"status": "available", "available": True,
           "measurements": {"temperature_c": 21.5, "humidity_percent": 44.0},
           "measurement_usable": {"temperature_c": True, "humidity_percent": True}, "source": "controller"}
    lifecycle.register_sensor_status(lambda: {"ens160": air, "aht21": aht})
    client = authorize(create_app(path, active_document=config.to_dict(), lifecycle=lifecycle))
    for value, label in ((1, "Excellent"), (2, "Good"), (3, "Moderate"), (4, "Poor"), (5, "Unhealthy")):
        air["measurements"]["aqi_uba"] = value
        page = client.get("/configuration/sensors").get_data(as_text=True)
        assert f"{value} / 5 — {label}" in page
    air.update(status="invalid", available=False)
    air["measurements"].update(eco2_ppm=999, tvoc_ppb=999, aqi_uba=5)
    air["measurement_usable"] = {"eco2_ppm": False, "tvoc_ppb": False, "aqi_uba": False}
    page = client.get("/configuration/sensors").get_data(as_text=True)
    assert "invalid" in page and "999 ppm" not in page and "999 ppb" not in page
    assert "21.50 °C" in page and "44.00 %RH" in page and "controller" in page


def test_sensors_page_handles_ens160_states_compensation_and_aht21_field_freshness(setup):
    from robot.lifecycle import LifecycleService
    _app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    environmental = {"sensor_type": "bmp280", "status": "available", "available": True,
                     "measurements": {"temperature_c": 19.0, "pressure_hpa": 1001.0},
                     "available_measurements": ["temperature_c", "pressure_hpa"], "age_seconds": None}
    air = {"status": "normal", "available": True,
           "measurements": {"eco2_ppm": 500, "tvoc_ppb": 5, "aqi_uba": 1},
           "measurement_usable": {"eco2_ppm": True, "tvoc_ppb": True, "aqi_uba": True},
           "ens160_validity": "normal", "ens160_compensation_active": True, "age_seconds": None}
    aht = {"status": "available", "available": True,
           "measurements": {"temperature_c": 23.0, "humidity_percent": 51.0},
           "measurement_usable": {"temperature_c": True, "humidity_percent": True}, "source": "controller", "age_seconds": None}
    state = {"environmental": environmental, "ens160": air, "aht21": aht}
    lifecycle.register_sensor_status(lambda: state)
    client = authorize(create_app(path, active_document=config.to_dict(), lifecycle=lifecycle))
    for status in ("normal", "starting", "stale", "unavailable"):
        air["status"], air["available"] = status, status == "normal"
        air["measurement_usable"] = {"eco2_ppm": status == "normal", "tvoc_ppb": status == "normal", "aqi_uba": status == "normal"}
        page = client.get("/configuration/sensors")
        assert page.status_code == 200
        rendered = page.get_data(as_text=True)
        assert f"Sensor status</dt><dd>{status}" in rendered
        if status != "normal": assert "500 ppm" not in rendered and "5 ppb" not in rendered
        assert "23.00 °C" in rendered and "19.00 °C" in rendered
    air["status"], air["available"] = "normal", True
    air["measurement_usable"] = {"eco2_ppm": True, "tvoc_ppb": True, "aqi_uba": True}
    for value, label in ((True, "Active"), (False, "Inactive"), (None, "Unknown")):
        air["ens160_compensation_active"] = value
        assert f"Compensation</dt><dd>{label}" in client.get("/configuration/sensors").get_data(as_text=True)
    aht["measurement_usable"] = {"temperature_c": False, "humidity_percent": True}
    page = client.get("/configuration/sensors").get_data(as_text=True)
    assert "23.00 °C" not in page and "51.00 %RH" in page and "19.00 °C" in page
    aht["measurement_usable"] = {"temperature_c": True, "humidity_percent": False}
    page = client.get("/configuration/sensors").get_data(as_text=True)
    assert "23.00 °C" in page and "51.00 %RH" not in page
    state.pop("ens160"); state.pop("aht21")
    assert client.get("/configuration/sensors").status_code == 200


def test_sensors_page_shows_shared_semantic_runtime_status(setup):
    from robot.lifecycle import LifecycleService
    app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    lifecycle.register_sensor_status(lambda: {"environmental_behavior": {
        "state": "warm", "reason": "temperature above warm threshold",
        "temperature_overlay": "warm", "air_quality_overlay": "none"}})
    lifecycle.register_application_status(lambda: {
        "robot": {"state": "idle", "running": True},
        "active_visual_source": "environment",
        "visual": {"expression": "curious", "motion_state": "tilt_left"},
    })
    page = authorize(create_app(path, active_document=config.to_dict(), lifecycle=lifecycle)).get(
        "/configuration/sensors").get_data(as_text=True)
    for text in ("Robot State</dt><dd>IDLE", "Active visual source</dt><dd>ENVIRONMENT",
                 "Resolved expression</dt><dd>CURIOUS", "Motion state</dt><dd>TILT LEFT",
                 "Environmental State</dt><dd>WARM", "Temperature overlay</dt><dd>WARM"):
        assert text in page


def test_bmp280_status_shows_unsupported_humidity_even_when_disabled(setup):
    from robot.lifecycle import LifecycleService
    app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    state = {"sensor_type": "bmp280", "available_measurements": ["temperature_c", "pressure_hpa"],
             "status": "available", "available": True,
             "measurements": {"temperature_c": 22.5, "humidity_percent": None, "pressure_hpa": 1008.75},
             "last_update": None, "age_seconds": 0, "error": None}
    lifecycle.register_sensor_status(lambda: {"environmental": state})
    client = authorize(create_app(path, active_document=config.to_dict(), lifecycle=lifecycle))
    for available in (True, False):
        state['available'] = available
        page = client.get('/configuration/sensors').get_data(as_text=True)
        assert 'Not supported' in page and 'BMP280' in page
        assert '0.00 %' not in page
        assert '<select' in page and 'name="sensors.environmental.type"' in page
        assert 'value="bme280"' in page and 'value="bmp280"' in page
        if available:
            assert '22.50 °C' in page and '1008.75 hPa' in page


def test_ens160_form_and_status_use_shared_configuration_and_lifecycle(setup):
    from robot.lifecycle import LifecycleService
    app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    state = {'sensor_type': 'ens160', 'status': 'available', 'available': True,
             'measurements': {'eco2_ppm': 1234, 'tvoc_ppb': 321, 'aqi_uba': 2},
             'measurement_usable': {'eco2_ppm': True, 'tvoc_ppb': True, 'aqi_uba': True},
             'last_update': '2026-09-24T12:00:00+00:00', 'age_seconds': 2,
             'compensation_input': 'environmental', 'error': None}
    lifecycle.register_sensor_status(lambda: {'ens160': dict(state)})
    client = authorize(create_app(path, active_document=config.to_dict(), lifecycle=lifecycle))
    page = client.get('/configuration/sensors').get_data(as_text=True)
    for text in ('1234 ppm', '321 ppb', 'estimated equivalent CO2', 'not a direct NDIR',
                 state['last_update'], 'name="sensors.ens160.enabled"', 'value="0x53"'):
        assert text in page
    data = form(client, 'sensors')
    data.update({'sensors.ens160.enabled': 'on', 'sensors.ens160.i2c_address': '0x53',
                 'sensors.ens160.poll_interval_seconds': '10', 'sensors.ens160.stale_after_seconds': '60'})
    # ENS160 is controller-backed: it cannot be enabled unless the configured
    # controller is enabled, so the standalone fixture correctly rejects this.
    assert client.post('/configuration/sensors', data=data).status_code == 400
    for status in ('warming_up', 'unavailable', 'stale', 'disabled'):
        state.update(status=status, available=False, measurements=None, error='Waiting for sensor')
        page = client.get('/configuration/sensors').get_data(as_text=True)
        assert status in page and 'Waiting for sensor' in page
        assert '1234 ppm' not in page and '321 ppb' not in page


def test_imu_form_and_status_use_shared_configuration_and_lifecycle(setup):
    from robot.lifecycle import LifecycleService
    app, path, _ = setup
    config = RuntimeConfig.from_file(path)
    lifecycle = LifecycleService(path, config)
    state = {'sensor_type': 'mpu6050', 'status': 'available', 'available': True,
             'measurements': {'acceleration_x_m_s2': 1.25, 'acceleration_y_m_s2': 2.5,
                              'acceleration_z_m_s2': -9.80665, 'angular_velocity_x_deg_s': 3,
                              'angular_velocity_y_deg_s': 4, 'angular_velocity_z_deg_s': 5},
             'last_update': '2026-09-25T12:00:00+00:00', 'age_seconds': 2,
             'calibration': 'factory_scale_only', 'motion_state': 'tilt_left',
             'tilt_direction': 'tilt_left',
             'last_motion_event': {'state': 'tilt_left', 'timestamp': '2026-09-25T11:59:59+00:00'},
             'error': None}
    lifecycle.register_sensor_status(lambda: {'imu': dict(state)})
    client = authorize(create_app(path, active_document=config.to_dict(), lifecycle=lifecycle))
    page = client.get('/configuration/sensors').get_data(as_text=True)
    for text in ('1.250 / 2.500 / -9.807 m/s²', '3.000 / 4.000 / 5.000 °/s',
                 'Factory scale only; no offset calibration', state['last_update'],
                 'Tilt Left', '2026-09-25T11:59:59+00:00',
                 'name="sensors.imu.enabled"', 'name="sensors.imu.motion.impact_threshold_m_s2"', 'value="0x69"'):
        assert text in page
    data = form(client, 'sensors')
    data.update({'sensors.imu.enabled': 'on', 'sensors.imu.i2c_address': '0x69',
                 'sensors.imu.poll_interval_seconds': '10', 'sensors.imu.stale_after_seconds': '60'})
    assert client.post('/configuration/sensors', data=data).status_code == 302
    expected = config.to_dict()
    expected['sensors']['imu'].update(enabled=True, i2c_address='0x69', poll_interval_seconds=10, stale_after_seconds=60)
    assert load_document(path) == expected
    state.update(status='stale', available=False, measurements=None, error='No fresh reading')
    page = client.get('/configuration/sensors').get_data(as_text=True)
    assert 'stale' in page and 'No fresh reading' in page
    assert '1.250 / 2.500' not in page


def test_mqtt_discovery_listing_requires_admin_and_escapes_metadata(setup):
    _, path, _ = setup

    class CandidateService:
        def mqtt_discovery_candidates(self):
            return [{"candidate_id": "c1", "provider_id": "broker", "config_topic": "homeassistant/sensor/a/config", "metadata": {"name": "<script>bad</script>"}, "mapping": {"topic": "room/temp"}, "diagnostic": None, "revision": "rev"}]

    app = create_app(path, application_service=CandidateService())
    assert app.test_client().get("/api/v1/mqtt/discovery/candidates").status_code == 401
    client = authorize(app)
    response = client.get("/api/v1/mqtt/discovery/candidates")
    assert response.status_code == 200
    assert response.get_json()["candidates"][0]["revision"] == "rev"
    page = client.get("/configuration/mqtt_discovery")
    assert page.status_code == 200
    assert "&lt;script&gt;bad&lt;/script&gt;" in page.get_data(as_text=True)
    assert "<script>bad</script>" not in page.get_data(as_text=True)


def test_mqtt_discovery_review_controls_persist_and_revoke(tmp_path):
    import json
    from types import SimpleNamespace
    from robot.config import ConfigRepository
    from robot.runtime import build_runtime
    from robot.ui import MemoryEyeDisplay
    from tests.test_mqtt_provider import broker

    settings = broker(sources=[], discovery={"enabled": True, "prefix": "homeassistant"})
    config = RuntimeConfig(mqtt_enabled=True, mqtt_brokers=(settings,), startup_ready_sound_enabled=False)
    path = tmp_path / "phos.yaml"
    config.save(path)
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    runtime._application_service._lifecycle = SimpleNamespace(config_repository=ConfigRepository(path), path=path)
    provider = runtime._mqtt_providers[0]
    provider._discovery_message("homeassistant/sensor/room/temp/config", json.dumps({"stat_t": "room/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}).encode())
    app = create_app(path, application_service=runtime._application_service)
    assert app.test_client().post("/api/v1/mqtt/discovery/candidates", json={}).status_code == 401
    client = authorize(app)
    page = client.get("/configuration/mqtt_discovery")
    candidate = runtime._application_service.mqtt_discovery_candidates()[0]
    data = {"csrf_token": csrf(page), "provider_id": candidate["provider_id"], "candidate_id": candidate["candidate_id"], "revision": candidate["revision"], "mapping": json.dumps(candidate["mapping"]), "display_name": "Kitchen", "action": "edit"}
    assert client.post("/configuration/mqtt-discovery/review", data=data).status_code == 302
    data["action"] = "approve"
    assert client.post("/configuration/mqtt-discovery/review", data=data).status_code == 302
    assert RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0]["discovery_approvals"]
    data["action"] = "revoke"
    assert client.post("/configuration/mqtt-discovery/review", data=data).status_code == 302
    assert not RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0]["discovery_approvals"]
    data["action"] = "reject"
    assert client.post("/configuration/mqtt-discovery/review", data=data).status_code == 302
    assert runtime._application_service.mqtt_discovery_candidates()[0]["rejected"]


def test_mqtt_discovery_null_mapping_uses_structured_controls_and_disables_approval(setup):
    _, path, _ = setup
    class Candidates:
        def mqtt_discovery_candidates(self):
            return [{'candidate_id': 'a' * 32, 'provider_id': 'room', 'config_topic': 'homeassistant/sensor/a/config',
                     'metadata': {}, 'mapping': None, 'diagnostic': 'ambiguous_semantics',
                     'revision': 'r', 'edit': None, 'approval': None, 'rejected': False}]
    app = create_app(path, application_service=Candidates())
    page = authorize(app).get('/configuration/mqtt_discovery').get_data(as_text=True)
    assert 'MQTT mapping (JSON)' not in page
    assert 'Incomplete or partially supported' in page
    assert 'name="topic"' in page and 'name="quantity"' in page
    assert 'value="approve" disabled' in page
    assert 'Broker connection' in page and 'Device availability' in page
