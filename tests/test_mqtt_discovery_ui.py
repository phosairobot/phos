"""Discovery table and revision-safe review orchestration."""
from copy import deepcopy
import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from robot.config import RuntimeConfig, ConfigurationError
from robot.services.application import ApplicationError
from robot.web.app import create_app
from robot.web.configuration import ConfigurationService
from tests.test_web import authorize, csrf, login
from tests.test_mqtt_provider import broker


class ReviewService:
    def __init__(self):
        self.candidate = {'candidate_id': 'a' * 32, 'provider_id': 'mqtt-room',
            'provider_token': 'owner', 'revision': 'rev-1', 'config_topic': 'homeassistant/sensor/a/config',
            'metadata': {'name': 'Kitchen', 'identifiers': 'device'},
            'mapping': {'id': 'discovery-' + 'a' * 32, 'topic': 'room/temp', 'quantity': 'temperature_c',
                        'format': 'scalar', 'unit': 'c', 'stale_after_seconds': 120},
            'edit': None, 'approval': None, 'rejected': False, 'diagnostic': None,
            'runtime_status': 'pending_review', 'runtime_info': {'connection': 'connected', 'availability': 'unknown', 'freshness': 'unknown'}}
        self.actions = []
        self.fail = False
        self.change_revision = False

    def mqtt_discovery_candidates(self): return [deepcopy(self.candidate)] if self.candidate is not None else []

    def mqtt_discovery_action(self, operation):
        self.actions.append(deepcopy(operation))
        if operation['revision'] != self.candidate['revision']:
            raise ApplicationError('stale_review', 'Candidate changed.', status=409)
        if operation['action'] == 'edit':
            if self.fail: raise ApplicationError('invalid_mapping', 'Mapping is invalid.')
            self.candidate['edit'] = deepcopy(operation['edit'])
            if self.change_revision: self.candidate['revision'] = 'rev-2'
            return {'status': 'edited'}
        if operation['action'] == 'approve':
            if operation['mapping'] != self.candidate['edit']['mapping']:
                raise ApplicationError('stale_review', 'Mapping changed.', status=409)
            self.candidate['approval'] = {'revision': operation['revision'], 'mapping': operation['mapping']}
            self.candidate['runtime_status'] = 'active'
            return {'status': 'approved', 'activation': 'active'}
        if operation['action'] == 'revoke':
            self.candidate['approval'] = None
            self.candidate['runtime_status'] = 'revoked'
            return {'status': 'revoked', 'activation': 'inactive'}
        if operation['action'] == 'location':
            return {'status': 'location_saved', 'activation': 'unchanged'}
        if operation['action'] == 'delete':
            if self.candidate['approval']:
                raise ApplicationError('candidate_approved', 'Revoke approval before deleting this candidate.', status=409)
            self.candidate = None
            return {'status': 'deleted', 'activation': 'inactive'}
        self.candidate['rejected'] = True
        return {'status': 'rejected'}


@pytest.fixture
def ui(tmp_path):
    config = RuntimeConfig(startup_ready_sound_enabled=False)
    path = tmp_path / 'phos.yaml'; config.save(path)
    service = ReviewService()
    app = create_app(path, application_service=service); app.testing = True
    return app, authorize(app), service, path


def test_table_renders_status_controls_and_no_global_save(ui):
    app, client, service, path = ui
    text = client.get('/configuration/mqtt_discovery').get_data(as_text=True)
    assert text.index('Discovered Sensors') < text.index('Topic Explorer')
    assert '<table class="discovery-table">' in text
    assert 'aria-expanded="false"' in text and 'data-discovery-details hidden' in text
    assert 'Kitchen' in text and 'device' in text and 'Pending approval' in text
    assert 'data-discovery-activation' in text and 'data-discovery-availability' in text
    assert 'Save MQTT Discovery' not in text and 'Save edit' not in text and 'Approve saved mapping' not in text
    for label in ('Approve Kitchen', 'Reject Kitchen', 'Save changes for Kitchen', 'Revoke Kitchen', 'Delete Kitchen'):
        assert f'aria-label="{label}"' in text
    assert text.count('data-discovery-tooltip') == 5
    assert 'data-tooltip="Expand details"' in text
    assert 'data-tooltip="Revoke approval"' in text
    assert re.search(r'data-discovery-action="revoke"[^>]*disabled', text)
    assert 'data-discovery-search' in text and 'data-discovery-filter' in text
    assert 'data-mqtt-explorer' in text
    config = ConfigurationService(path); doc = config.read()
    with pytest.raises(ConfigurationError, match='Unexpected fields'):
        config.prepare_form_update({'area': 'mqtt_discovery', 'revision': config.revision(doc)}, area='mqtt_discovery')
    assert client.post('/configuration/mqtt_discovery', data={'csrf_token': csrf(client.get('/configuration/mqtt_discovery'))}).status_code == 400


def test_discovery_location_selector_and_save_action_use_canonical_registry(ui):
    app, client, service, path = ui
    from robot.config import load_document
    document = load_document(path)
    document['physical_context']['locations'] = [{'id': 'study', 'name': 'Study'}]
    document['physical_context']['source_locations'] = [{
        'provider_id': 'mqtt-room', 'source_key': service.candidate['mapping']['id'], 'location_id': 'study'}]
    RuntimeConfig.from_dict(document, base_dir=path.parent).save(path)
    service.candidate['approval'] = {'revision': service.candidate['revision'], 'mapping': service.candidate['mapping']}
    text = client.get('/configuration/mqtt_discovery').get_data(as_text=True)
    assert 'name="location_id"' in text and '>Study</option>' in text
    assert 'data-discovery-location disabled>Save Location</button>' in text
    assert 'name="config_revision"' in text
    page = client.get('/configuration/mqtt_discovery')
    response = client.post('/configuration/mqtt-discovery/review', data={
        'csrf_token': csrf(page), 'action': 'location', 'provider_id': 'mqtt-room',
        'candidate_id': service.candidate['candidate_id'], 'revision': service.candidate['revision'],
        'config_revision': re.search(r'name="config_revision" value="([^"]+)"', text).group(1),
        'location_id': ''})
    assert response.status_code == 302 and service.actions[-1]['location_id'] == ''


def test_candidate_action_url_uses_form_attribute_despite_action_controls(ui):
    app, client, service, _ = ui
    page = client.get('/configuration/mqtt_discovery').get_data(as_text=True)
    rendered_action = re.search(r'<form method="post" id="discovery-form-1" action="([^"]+)" data-discovery-form>', page)
    assert rendered_action is not None
    assert rendered_action.group(1) in {'/configuration/mqtt-discovery/review', '/configuration/integrations/discovery'}
    # All four submit controls are associated with the form and share the
    # `action` name. That named-property collision makes form.action a
    # RadioNodeList in browsers, so the controller must read the attribute.
    assert page.count('name="action" value="') >= 4
    for action in ('approve', 'reject', 'edit', 'revoke', 'delete'):
        assert f'form="discovery-form-1" class="agent-icon-action" name="action" value="{action}"' in page
    script = (Path(__file__).parents[1] / 'src/robot/web/static/admin.js').read_text(encoding='utf-8')
    assert "fetch(item.form.getAttribute('action')," in script
    assert 'fetch(item.form.action,' not in script
    response = client.post(rendered_action.group(1), headers={'Accept': 'application/json'}, data={
        'csrf_token': csrf(client.get('/configuration/mqtt_discovery')), 'action': 'revoke',
        'provider_id': service.candidate['provider_id'], 'candidate_id': service.candidate['candidate_id'],
        'revision': service.candidate['revision'], 'provider_token': service.candidate['provider_token']})
    assert response.status_code == 200 and response.mimetype == 'application/json'
    assert response.get_json()['result']['status'] == 'revoked'


def test_delete_pending_candidate_is_local_and_requires_csrf(ui):
    app, client, service, _ = ui
    page = client.get('/configuration/mqtt_discovery')
    token = csrf(page)
    response = client.post('/configuration/mqtt-discovery/review', headers={'Accept': 'application/json'}, data={
        'csrf_token': token, 'action': 'delete', 'provider_id': service.candidate['provider_id'],
        'candidate_id': service.candidate['candidate_id'], 'revision': service.candidate['revision'],
        'provider_token': service.candidate['provider_token']})
    assert response.status_code == 200 and response.get_json()['result']['status'] == 'deleted'
    assert service.candidate is None
    assert 'Delete removes this local candidate only' in page.get_data(as_text=True)


def test_save_then_approve_uses_successfully_saved_exact_revision(ui):
    app, client, service, _ = ui
    token = csrf(client.get('/configuration/mqtt_discovery'))
    mapping = dict(service.candidate['mapping'], topic='room/new')
    response = client.post('/configuration/mqtt-discovery/review', headers={'Accept': 'application/json'}, data={
        'csrf_token': token, 'action': 'save_approve', 'provider_id': 'mqtt-room', 'candidate_id': 'a'*32,
        'revision': 'rev-1', 'provider_token': 'owner', 'mapping': json.dumps(mapping), 'display_name': 'Kitchen'})
    assert response.status_code == 200
    assert [a['action'] for a in service.actions] == ['edit', 'approve']
    assert service.actions[-1]['revision'] == 'rev-1' and service.actions[-1]['mapping'] == mapping
    assert response.get_json()['candidate']['runtime_status'] == 'active'


@pytest.mark.parametrize('mode', ['failed_save', 'changed_revision'])
def test_failed_or_stale_save_never_approves(ui, mode):
    _, client, service, _ = ui
    service.fail = mode == 'failed_save'; service.change_revision = mode == 'changed_revision'
    token = csrf(client.get('/configuration/mqtt_discovery'))
    response = client.post('/configuration/mqtt-discovery/review', headers={'Accept': 'application/json'}, data={
        'csrf_token': token, 'action': 'save_approve', 'provider_id': 'mqtt-room', 'candidate_id': 'a'*32,
        'revision': 'rev-1', 'provider_token': 'owner', 'mapping': json.dumps(service.candidate['mapping'])})
    assert response.status_code in (400, 409)
    assert [a['action'] for a in service.actions] == ['edit']
    assert service.candidate['approval'] is None


def test_json_actions_require_auth_and_csrf(ui):
    app, client, service, _ = ui
    assert app.test_client().get('/configuration/mqtt_discovery').location == '/login'
    response = client.post('/configuration/mqtt-discovery/review', headers={'Accept': 'application/json'}, data={'action': 'save_approve'})
    assert response.status_code == 400 and response.mimetype == 'application/json'
    assert response.get_json()['error']['code'] == 'csrf_failed'
    assert not service.actions


def test_review_json_errors_cover_expired_auth_and_backend_failure(ui, monkeypatch):
    app, client, service, _ = ui
    expired_token = csrf(client.get('/configuration/mqtt_discovery'))
    app.extensions['phos_auth'].sessions.clear()
    unauthenticated = client.post('/configuration/mqtt-discovery/review', headers={'Accept': 'application/json'}, data={'csrf_token': expired_token})
    assert unauthenticated.status_code == 401 and unauthenticated.mimetype == 'application/json'
    assert unauthenticated.get_json()['error']['code'] == 'unauthorized'
    client = app.test_client()
    assert login(client, 'a new long test password').location == '/'
    monkeypatch.setattr(service, 'mqtt_discovery_action', lambda _: (_ for _ in ()).throw(RuntimeError('boom')))
    token = csrf(client.get('/configuration/mqtt_discovery'))
    response = client.post('/configuration/mqtt-discovery/review', headers={'Accept': 'application/json'}, data={
        'csrf_token': token, 'action': 'revoke', 'provider_id': 'mqtt-room', 'candidate_id': 'a' * 32,
        'revision': 'rev-1', 'provider_token': 'owner'})
    assert response.status_code == 503 and response.mimetype == 'application/json'
    assert response.get_json()['error']['code'] == 'discovery_failed'


def test_real_review_service_save_approve_and_revocation(tmp_path):
    from robot.config import ConfigRepository
    from robot.runtime import build_runtime
    from robot.ui import MemoryEyeDisplay
    settings = broker(sources=[], discovery={'enabled': True, 'prefix': 'homeassistant'})
    config = RuntimeConfig(mqtt_enabled=True, mqtt_brokers=(settings,), startup_ready_sound_enabled=False)
    document = config.to_dict()
    document['physical_context']['locations'] = [{'id': 'study', 'name': 'Study'}]
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    path = tmp_path / 'phos.yaml'; config.save(path)
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    runtime._application_service._lifecycle = SimpleNamespace(config_repository=ConfigRepository(path), path=path)
    provider = runtime._mqtt_providers[0]
    topic = 'homeassistant/sensor/room/temp/config'
    provider._discovery_message(topic, json.dumps({'stat_t': 'room/temp', 'dev_cla': 'temperature', 'unit_of_meas': '°C'}).encode())
    app = create_app(path, application_service=runtime._application_service); app.testing = True
    client = authorize(app)
    candidate = runtime._application_service.mqtt_discovery_candidates()[0]
    data = {'csrf_token': csrf(client.get('/configuration/mqtt_discovery')), 'action': 'save_approve',
            'provider_id': candidate['provider_id'], 'candidate_id': candidate['candidate_id'],
            'revision': candidate['revision'], 'provider_token': candidate['provider_token'],
            'mapping': json.dumps(dict(candidate['mapping'], topic='room/new')), 'display_name': 'Room',
            'config_revision': ConfigurationService.revision(ConfigRepository(path).load().to_dict()),
            'location_id': 'study'}
    response = client.post('/configuration/mqtt-discovery/review', data=data, headers={'Accept': 'application/json'})
    assert response.status_code == 200
    approval = RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'][0]['discovery_approvals'][0]
    assert approval['revision'] == candidate['revision'] and approval['mapping']['topic'] == 'room/new'
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations'] == [
        {'provider_id': candidate['provider_id'], 'source_key': approval['mapping']['id'], 'location_id': 'study'}]
    data['action'] = 'delete'
    blocked = client.post('/configuration/mqtt-discovery/review', data=data, headers={'Accept': 'application/json'})
    assert blocked.status_code == 409 and 'Revoke approval before deleting' in blocked.get_json()['error']
    data['action'] = 'revoke'
    response = client.post('/configuration/mqtt-discovery/review', data=data, headers={'Accept': 'application/json'})
    assert response.status_code == 200 and response.mimetype == 'application/json'
    assert response.get_json()['result'] == {'status': 'revoked', 'activation': 'inactive'}
    assert response.get_json()['candidate']['runtime_status'] == 'revoked'
    assert not RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'][0]['discovery_approvals']
    assert len(RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations']) == 1
    data['action'] = 'delete'
    response = client.post('/configuration/mqtt-discovery/review', data=data, headers={'Accept': 'application/json'})
    assert response.status_code == 200 and response.get_json()['result']['status'] == 'deleted'
    assert response.get_json()['candidate'] is None
    assert not provider.discovery_candidates()
    assert not RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations']
    provider._discovery_message(topic, json.dumps({'stat_t': 'room/changed', 'dev_cla': 'temperature', 'unit_of_meas': '°C'}).encode())
    data['action'] = 'save_approve'
    response = client.post('/configuration/mqtt-discovery/review', data=data, headers={'Accept': 'application/json'})
    assert response.status_code == 409
    assert not RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'][0]['discovery_approvals']


def test_stale_provider_token_never_saves_or_approves(ui):
    _, client, service, _ = ui
    token = csrf(client.get('/configuration/mqtt_discovery'))
    response = client.post('/configuration/mqtt-discovery/review', headers={'Accept': 'application/json'}, data={
        'csrf_token': token, 'action': 'save_approve', 'provider_id': 'mqtt-room', 'candidate_id': 'a'*32,
        'revision': 'rev-1', 'provider_token': 'retired', 'mapping': json.dumps(service.candidate['mapping'])})
    assert response.status_code == 409 and not service.actions


def test_table_statuses_and_search_use_authoritative_metadata(ui):
    _, client, service, _ = ui
    candidate = service.candidate
    candidate['metadata']['device_name'] = 'Greenhouse'
    cases = [
        (None, False, None, 'pending_review', 'Pending approval'),
        (None, True, None, 'pending_review', 'Rejected'),
        (None, False, 'unsupported_feature', 'pending_review', 'Unsupported'),
        ({'revision': 'rev-1', 'mapping': candidate['mapping']}, False, None, 'pending_activation', 'Approved, pending activation'),
        ({'revision': 'rev-1', 'mapping': candidate['mapping']}, False, None, 'active', 'Active'),
        ({'revision': 'rev-1', 'mapping': candidate['mapping']}, False, None, 'activation_failed', 'Activation Failed'),
        ({'revision': 'rev-1', 'mapping': candidate['mapping'], 'invalidated': True}, False, None, 'reapproval_required', 'Reapproval required'),
        (None, False, None, 'revoked', 'Revoked'),
    ]
    original = candidate['mapping']
    for approval, rejected, diagnostic, runtime, expected in cases:
        candidate.update(approval=approval, rejected=rejected, diagnostic=diagnostic, runtime_status=runtime,
                         mapping=None if diagnostic else original)
        page = client.get('/configuration/mqtt_discovery').get_data(as_text=True)
        assert expected in page
        assert 'data-search="kitchen greenhouse"' in page
