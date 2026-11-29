import re
from pathlib import Path

import yaml

from robot.config import load_document
from robot.services.application import ApplicationError
from robot.web.app import create_app


KEY = "dGVzdC1lc3Bob21lLWVuY3J5cHRpb24ta2V5LXNlY3JldA=="


class Service:
    def __init__(self):
        self.saved = False
        self.candidate = {"candidate_id": "candidate-1", "mechanism": "manual", "host": "192.0.2.8", "port": 6053,
                          "display_name": "Kitchen", "device_id": "aa:bb", "last_seen": 1.0}
    def esphome_devices(self): return {"enabled": True, "devices": []}
    def esphome_candidates(self): return {"session": {"state": "idle", "error": None}, "candidates": [self.candidate]}
    def esphome_discovery_action(self, request): return {"ok": True}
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


def client(tmp_path):
    document = load_document(); path = Path(tmp_path) / "phos.yaml"; path.write_text(yaml.safe_dump(document))
    app = create_app(path, active_document=document, application_service=Service()); app.testing = True
    c = app.test_client()
    c.post("/login", data={"csrf_token": token(c.get("/login")), "password": "phos"})
    c.post("/password", data={"csrf_token": token(c.get("/password")), "current": "phos", "new": "long password for test", "confirmation": "long password for test"})
    c.post("/login", data={"csrf_token": token(c.get("/login")), "password": "long password for test"})
    return c, app.extensions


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


def test_esphome_onboarding_save_clears_transient_state_and_is_disabled(tmp_path):
    c, extensions = client(tmp_path); page = c.get("/configuration/esphome")
    c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "proposal", "candidate_id": "candidate-1"})
    page = c.get("/configuration/esphome")
    response = c.post("/configuration/esphome/action", data={"csrf_token": token(page), "action": "save", "display_name": "Kitchen", "host": "192.0.2.8", "port": "6053", "encryption_key": KEY, "revision": "ignored"})
    assert response.status_code == 302
    with c.session_transaction() as state:
        assert "esphome_proposal" not in state and "esphome_test" not in state
        assert KEY not in repr(dict(state))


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
