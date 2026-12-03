import base64
import re
import threading
from pathlib import Path
from types import SimpleNamespace

import yaml
import pytest

from robot.config import ConfigRepository, load_document
from robot.core.behavior_engine import BehaviorEngine
from robot.core.runtime import RobotCore
from robot.secrets import SecretsService
from robot.services.application import ApplicationError, PhosApplicationService
from robot.web.app import create_app


KEY = base64.b64encode(b"x" * 32).decode()


class Service:
    def __init__(self):
        self.saved = False
        self.candidate = {"candidate_id": "candidate-1", "mechanism": "manual", "host": "192.0.2.8", "port": 6053,
                          "display_name": "Kitchen", "device_id": "aa:bb", "last_seen": 1.0}
    def esphome_devices(self): return {"enabled": True, "devices": []}
    def esphome_candidates(self): return {"session": {"state": "idle", "error": None}, "candidates": [self.candidate]}
    def esphome_discovery_action(self, request): return {"candidate_id": "candidate-1", "ok": True} if request["action"] == "manual" else {"ok": True}
    def esphome_candidate_proposal(self, request):
        if request["candidate_id"] != self.candidate["candidate_id"]: raise ApplicationError("candidate_not_found", "Candidate is unavailable.", status=404)
        return {"candidate_id": "candidate-1", "candidate_last_seen": 1.0, "provenance": "manual", "advertised_identity": "aa:bb",
                "device": {"id": "esphome-kitchen", "display_name": "Kitchen", "enabled": False, "host": "192.0.2.8", "port": 6053,
                           "encryption_key_ref": "esphome.kitchen_key", "timeout_seconds": 5, "retry_initial_seconds": 1, "retry_max_seconds": 30, "mappings": []}}
    def esphome_test_connection(self, request):
        assert request["encryption_key"] == KEY
        return {"ok": True, "device": {"mac_address": "aa:bb"}, "inventory": [],
                "identity": {"advertised": "aa:bb", "authenticated": "aa:bb", "matches_advertised": True}}
    def configure_esphome_candidate(self, request):
        assert request["encryption_key"] == KEY
        self.saved = True
        return {"configured": True, "enabled": False, "mappings": [], "saved": True, "applied": True}


def token(response): return re.search(r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True)).group(1)
def revision(response): return re.search(r'name="revision" value="([^"]+)"', response.get_data(as_text=True)).group(1)


def client(tmp_path):
    document = load_document(); path = Path(tmp_path) / "phos.yaml"; path.write_text(yaml.safe_dump(document))
    service = Service(); app = create_app(path, active_document=document, application_service=service); app.testing = True
    app.extensions["test_esphome_service"] = service
    c = app.test_client()
    c.post("/login", data={"csrf_token": token(c.get("/login")), "password": "phos"})
    c.post("/password", data={"csrf_token": token(c.get("/password")), "current": "phos", "new": "long password for test", "confirmation": "long password for test"})
    c.post("/login", data={"csrf_token": token(c.get("/login")), "password": "long password for test"})
    return c, app.extensions


def secure_client(tmp_path):
    document = load_document()
    path = Path(tmp_path) / "phos.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    repository = ConfigRepository(path)
    secrets = SecretsService(Path(tmp_path) / ".phos-secrets")

    class PersistenceRuntime:
        def __init__(self):
            self.core = RobotCore()
            self._behavior_engine = BehaviorEngine(self.core.events)
            self._esphome_providers = ()
            self._secrets_service = secrets
        def apply_esphome(self, config):
            self.applied_esphome = config.to_dict()["esphome"]
            return {"ok": True, "active": []}

    runtime = PersistenceRuntime()
    lifecycle = SimpleNamespace(config_repository=repository, path=path, _lock=threading.RLock(), active={})
    service = PhosApplicationService(runtime, lifecycle=lifecycle)
    app = create_app(path, active_document=document, application_service=service)
    app.testing = True
    app.extensions["test_esphome_repository"] = repository
    app.extensions["test_esphome_secrets"] = secrets
    app.extensions["test_esphome_runtime"] = runtime
    c = app.test_client()
    c.post("/login", data={"csrf_token": token(c.get("/login")), "password": "phos"})
    c.post("/password", data={"csrf_token": token(c.get("/password")), "current": "phos", "new": "long password for test", "confirmation": "long password for test"})
    c.post("/login", data={"csrf_token": token(c.get("/login")), "password": "long password for test"})
    return c, app, service


def test_esphome_onboarding_form_csrf_and_key_non_reflection(tmp_path):
    c, _ = client(tmp_path)
    assert c.get("/configuration/esphome").status_code == 200
    assert c.post("/configuration/esphome/action", data={"action": "proposal", "candidate_id": "candidate-1"}).status_code == 400
    page = c.get("/configuration/esphome")
    c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "proposal", "candidate_id": "candidate-1"})
    page = c.get("/configuration/esphome")
    assert 'type="password"' in page.get_data(as_text=True)
    response = c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "test", "display_name": "Kitchen", "host": "192.0.2.8", "port": "6053", "encryption_key": KEY})
    assert KEY not in response.get_data(as_text=True) and KEY not in response.headers.get("Location", "")
    assert KEY not in c.get("/configuration/esphome").get_data(as_text=True)


def test_add_dialog_is_the_only_onboarding_ui(tmp_path):
    c, _ = client(tmp_path)
    page = c.get("/configuration/esphome")
    html = page.get_data(as_text=True)
    assert html.count("data-esphome-add ") == 1
    assert html.count('id="esphome-add-dialog"') == 1
    assert 'type="button" class="agent-icon-action" data-esphome-add aria-controls="esphome-add-dialog"' in html
    assert html.count('src="/static/esphome-dialog.js"') == 1
    assert 'name="display_name"' in html and 'name="host"' in html and 'name="port"' in html
    assert 'name="zone"' in html and 'Zone (optional)' in html
    assert 'name="encryption_key" type="password" autocomplete="new-password"' in html
    assert 'name="action" value="manual_onboard"' in html
    assert "default-src 'self'" in page.headers["Content-Security-Policy"]
    assert c.get("/static/esphome-dialog.js").status_code == 200
    assert "Discovered candidates" not in html and "data-esphome-candidate-proposal" not in html
    assert "Start mDNS discovery" not in html and 'name="action" value="mdns_start"' not in html
    assert 'name="action" value="proposal"' not in html and "data-esphome-candidate" not in html
    assert b"document.getElementById(\"esphome-add-dialog\")" in c.get("/static/esphome-dialog.js").data


def test_esphome_onboarding_save_clears_transient_state_and_is_disabled(tmp_path):
    c, extensions = client(tmp_path); page = c.get("/configuration/esphome")
    c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "proposal", "candidate_id": "candidate-1"})
    page = c.get("/configuration/esphome")
    response = c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "save", "display_name": "Kitchen", "host": "192.0.2.8", "port": "6053", "encryption_key": KEY, "revision": "ignored"})
    assert response.status_code == 302
    with c.session_transaction() as state:
        assert "esphome_proposal" not in state and "esphome_test" not in state
        assert KEY not in repr(dict(state))


def test_manual_onboard_uses_authenticated_secure_service_and_write_only_storage(tmp_path):
    c, app, service = secure_client(tmp_path)
    anonymous = app.test_client()
    login_page = anonymous.get("/login")
    denied = anonymous.post("/configuration/esphome/action", data={"csrf_token": token(login_page),
        "action": "manual_onboard", "display_name": "Kitchen", "host": "192.0.2.8", "port": "6053", "encryption_key": KEY})
    assert denied.status_code == 302 and "/login" in denied.headers["Location"]

    page = c.get("/configuration/esphome")
    assert c.post("/configuration/esphome/action", data={"action": "manual_onboard", "display_name": "Kitchen",
        "host": "192.0.2.8", "port": "6053", "encryption_key": KEY}).status_code == 400
    response = c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "manual_onboard",
        "display_name": "Kitchen", "host": "192.0.2.8", "port": "6053", "encryption_key": KEY,
        "zone": "  salotto  ",
        "revision": revision(page)})
    assert response.status_code == 302
    persisted = app.extensions["test_esphome_repository"].load().to_dict()["esphome"]["devices"]
    assert len(persisted) == 1 and persisted[0]["enabled"] is False and persisted[0]["mappings"] == []
    assert persisted[0]["zone"] == "salotto"
    assert app.extensions["test_esphome_secrets"].has_secret(persisted[0]["encryption_key_ref"])
    assert service.esphome_devices()["devices"][0]["id"] == persisted[0]["id"]
    assert KEY not in response.get_data(as_text=True) and KEY not in response.headers.get("Location", "")
    assert KEY not in app.extensions["test_esphome_repository"].active_path.read_text()
    assert KEY not in c.get("/configuration/esphome").get_data(as_text=True)


@pytest.mark.parametrize("key", ["", "not-a-valid-encryption-key"])
def test_manual_onboard_rejects_missing_or_invalid_encryption_key(tmp_path, key):
    c, app, service = secure_client(tmp_path)
    page = c.get("/configuration/esphome")
    response = c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "manual_onboard",
        "display_name": "Kitchen", "host": "192.0.2.8", "port": "6053", "encryption_key": key,
        "revision": revision(page)}, follow_redirects=True)
    assert response.status_code == 200 and "ESPHome endpoint or encryption key is invalid." in response.get_data(as_text=True)
    assert app.extensions["test_esphome_repository"].load().to_dict()["esphome"]["devices"] == []
    candidate_id = service.esphome_candidates()["candidates"][0]["candidate_id"]
    proposal = service.esphome_candidate_proposal({"candidate_id": candidate_id})
    assert not app.extensions["test_esphome_secrets"].has_secret(proposal["device"]["encryption_key_ref"])


def test_diagnostic_context_is_session_bound_and_replaced_for_candidate_change(tmp_path):
    c, _ = client(tmp_path); page = c.get("/configuration/esphome")
    c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "proposal", "candidate_id": "candidate-1"})
    page = c.get("/configuration/esphome")
    c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "test", "display_name": "Kitchen", "host": "192.0.2.99", "port": "6054", "encryption_key": KEY})
    with c.session_transaction() as state:
        marker = state["esphome_test_context"]
        assert len(marker) == 64 and KEY not in marker and state["esphome_proposal"]["device"]["host"] == "192.0.2.99"
    page = c.get("/configuration/esphome")
    c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "proposal", "candidate_id": "candidate-1"})
    with c.session_transaction() as state:
        assert "esphome_test" not in state and "esphome_test_context" not in state
