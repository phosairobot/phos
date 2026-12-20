"""MQTT structured editor regressions through authenticated HTML forms."""
import asyncio
import json
from pathlib import Path

import pytest
import re

from robot.config import RuntimeConfig, load_document
from robot.core import RobotCore
from robot.hardware.mqtt_provider import MqttPhysicalProvider
from robot.web.app import create_app
from robot.web.configuration import editor_sections
from tests.test_web import authorize, FormParser
from tests.test_mqtt_provider import broker, source, FakeClient


def editor(tmp_path, brokers=()):
    document = load_document()
    document.pop('appearance', None)
    document['mqtt'] = dict(enabled=False, brokers=list(brokers))
    path = tmp_path / 'phos.yaml'
    RuntimeConfig.from_dict(document, base_dir=Path("config")).save(path)
    app = create_app(path)
    app.testing = True
    return app, authorize(app), path


def broker_form(client, original=''):
    page = client.get('/configuration/mqtt').get_data(as_text=True)
    for markup in re.findall(r'<form[^>]*class="mqtt-broker-form".*?</form>', page, re.DOTALL):
        parser = FormParser()
        parser.feed(markup)
        if parser.values['original_id'] == original:
            return dict(parser.values, action='save')
    raise AssertionError('Broker form missing')


def source_form(client, provider='mqtt-room', source_id=''):
    page = client.get('/configuration/mqtt').get_data(as_text=True)
    for markup in re.findall(r'<form[^>]*class="mqtt-source-form".*?</form>', page, re.DOTALL):
        parser = FormParser(); parser.feed(markup)
        if parser.values['provider_id'] == provider and parser.values['source_id'] == source_id:
            return dict(parser.values, action='source_save')
    raise AssertionError('MQTT source form missing')


def test_manual_source_location_create_update_unassign_remove_and_revision(tmp_path):
    _, client, path = editor(tmp_path, [broker()])
    document = load_document(path)
    document['physical_context']['locations'] = [{'id': 'study', 'name': 'Study'}, {'id': 'hall', 'name': 'Hall'}]
    RuntimeConfig.from_dict(document, base_dir=tmp_path).save(path)
    page = client.get('/configuration/mqtt').get_data(as_text=True)
    assert 'Manual sources' in page and 'name="location_id"' in page
    assert '<option value="study"' in page and 'Study</option>' in page
    data = source_form(client)
    data.update(name='Hall temperature', topic='hall/temp', quantity='temperature_c', format='scalar',
                unit='c', stale_after_seconds='120', location_id='study')
    assert client.post('/configuration/mqtt', data=data).status_code == 302
    saved = load_document(path)
    created = next(item for item in saved['mqtt']['brokers'][0]['sources'] if item['topic'] == 'hall/temp')
    source_id = created['id']
    assert source_id.startswith('manual-') and created['entity_id'] == 'Hall temperature'
    assert {'provider_id': 'mqtt-room', 'source_key': source_id, 'location_id': 'study'} in saved['physical_context']['source_locations']
    assert client.post('/configuration/mqtt', data=data).status_code == 400
    edit = source_form(client, source_id=source_id)
    edit['location_id'] = 'hall'
    assert client.post('/configuration/mqtt', data=edit).status_code == 302
    changed = load_document(path)
    assert changed['mqtt'] == saved['mqtt']
    assert {'provider_id': 'mqtt-room', 'source_key': source_id, 'location_id': 'hall'} in changed['physical_context']['source_locations']
    edit = source_form(client, source_id=source_id)
    edit['location_id'] = ''
    assert client.post('/configuration/mqtt', data=edit).status_code == 302
    assert not any(item['source_key'] == source_id for item in load_document(path)['physical_context']['source_locations'])
    edit = source_form(client, source_id=source_id)
    edit['location_id'] = 'missing'
    assert client.post('/configuration/mqtt', data=edit).status_code == 400
    assert source_id in {item['id'] for item in load_document(path)['mqtt']['brokers'][0]['sources']}
    edit = source_form(client, source_id=source_id)
    edit['action'] = 'source_remove'
    assert client.post('/configuration/mqtt', data=edit).status_code == 302
    assert source_id not in {item['id'] for item in load_document(path)['mqtt']['brokers'][0]['sources']}


def test_mqtt_source_editor_empty_locations_and_broker_cleanup(tmp_path):
    _, client, path = editor(tmp_path, [broker()])
    page = client.get('/configuration/mqtt').get_data(as_text=True)
    assert 'No locations configured.' in page
    assert 'Sensors → Physical Context' in page and '>Unassigned</option>' in page
    document = load_document(path)
    document['physical_context']['locations'] = [{'id': 'study', 'name': 'Study'}]
    document['physical_context']['source_locations'] = [
        {'provider_id': 'mqtt-room', 'source_key': 'room', 'location_id': 'study'},
        {'provider_id': 'native-controller', 'source_key': 'temperature', 'location_id': 'study'}]
    RuntimeConfig.from_dict(document, base_dir=tmp_path).save(path)
    data = broker_form(client, 'mqtt-room'); data['action'] = 'remove'
    assert client.post('/configuration/mqtt', data=data).status_code == 302
    assert load_document(path)['physical_context']['source_locations'] == [
        {'provider_id': 'native-controller', 'source_key': 'temperature', 'location_id': 'study'}]


def test_legacy_mqtt_zone_requires_explicit_canonical_migration(tmp_path):
    from robot.config import ConfigurationError
    document = load_document()
    document['mqtt']['brokers'] = [broker(sources=[source(id='room', zone='Kitchen')])]
    with pytest.raises(ConfigurationError, match='mqtt: invalid broker or source configuration'):
        RuntimeConfig.from_dict(document, base_dir=tmp_path)
    document['mqtt']['brokers'][0]['sources'][0]['zone'] = None
    with pytest.raises(ConfigurationError, match='migrate legacy MQTT zone'):
        RuntimeConfig.from_dict(document, base_dir=tmp_path)
    document['mqtt']['brokers'][0]['sources'][0].pop('zone')
    document['physical_context']['locations'] = [{'id': 'kitchen', 'name': 'Kitchen'}]
    document['physical_context']['source_locations'] = [
        {'provider_id': 'mqtt-room', 'source_key': 'room', 'location_id': 'kitchen'}]
    path = tmp_path / 'phos.yaml'
    RuntimeConfig.from_dict(document, base_dir=tmp_path).save(path)
    assert load_document(path)['physical_context']['source_locations'][0]['location_id'] == 'kitchen'


@pytest.mark.parametrize('host', ['192.168.1.100', 'mqtt.local', '2001:db8::1'])
def test_add_reload_structured_broker(tmp_path, host):
    app, client, path = editor(tmp_path)
    data = broker_form(client)
    data.update(id='room', host=host, client_id='phos-room')
    response = client.post('/configuration/mqtt', data=data)
    assert response.status_code == 302
    saved = RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers']
    assert isinstance(saved, list) and isinstance(saved[0], dict)
    assert saved[0]['host'] == host
    page = client.get('/configuration/mqtt').get_data(as_text=True)
    assert host in page and 'name="mqtt.brokers"' not in page
    assert 'valid number or comma-separated list' not in page
    assert app.test_client().get('/configuration/mqtt').location == '/login'
    assert app.test_client().post('/configuration/mqtt', data=data).status_code == 400
    assert client.post('/configuration/mqtt', data={}).status_code == 400


@pytest.mark.parametrize('port,ok', [('1', True), ('65535', True), ('0', False), ('65536', False), ('1883.5', False), ('bad', False)])
def test_ports(tmp_path, port, ok):
    _, client, path = editor(tmp_path)
    data = broker_form(client)
    data.update(id='room', host='192.168.1.100', client_id='phos-room', port=port)
    response = client.post('/configuration/mqtt', data=data)
    assert response.status_code == (302 if ok else 400)
    if not ok:
        assert b'mqtt.brokers.port' in response.data
        assert not RuntimeConfig.from_file(path).mqtt_brokers


def test_edit_remove_preserve_others_approvals_credentials(tmp_path):
    mapping = source(id='approved', topic='approved/temp')
    approval = dict(candidate_id='a'*32, revision='b'*64, config_topic='homeassistant/sensor/a/config', component_id='a', display_name=None, mapping=mapping)
    first = broker(discovery=dict(enabled=True, prefix='homeassistant'), discovery_approvals=[approval])
    _, client, path = editor(tmp_path, [first])
    data = broker_form(client, first['id'])
    data.update(username='editor-user', password='editor-password')
    assert client.post('/configuration/mqtt', data=data).status_code == 302
    saved = RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'][0]
    refs = saved['username_ref'], saved['password_ref']
    data = broker_form(client, first['id'])
    data['host'] = '192.168.1.100'
    assert data['password'] == ''
    assert client.post('/configuration/mqtt', data=data).status_code == 302
    saved = RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'][0]
    assert (saved['username_ref'], saved['password_ref']) == refs
    assert saved['sources'] == first['sources']
    assert saved['discovery_approvals'] == [dict(approval, invalidated=True)]
    page = client.get('/configuration/mqtt').get_data(as_text=True)
    assert 'editor-user' not in page and 'editor-password' not in page
    assert 'editor-password' not in path.read_text()
    data = broker_form(client)
    data.update(id='second', host='mqtt.local', client_id='second')
    assert client.post('/configuration/mqtt', data=data).status_code == 302
    data = broker_form(client, 'second')
    data['id'] = first['id']
    response = client.post('/configuration/mqtt', data=data)
    assert response.status_code == 400 and b'unique broker identifier' in response.data
    data = broker_form(client, 'second')
    data['action'] = 'remove'
    assert client.post('/configuration/mqtt', data=data).status_code == 302
    assert RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'] == [saved]
    # A stale page cannot overwrite concurrent discovery approvals/settings.
    assert client.post('/configuration/mqtt', data=data).status_code == 400


def test_generic_converter_marks_brokers_as_structured():
    field = next(f for s in editor_sections(load_document()) for f in s['fields'] if f['name'] == 'mqtt.brokers')
    assert field['kind'] == 'structured'
    assert json.loads(field['value']) == []


@pytest.mark.parametrize('error,status', [(None,'connected'), (ConnectionRefusedError(),'connection_refused'), (TimeoutError(),'timeout'), (RuntimeError('missing_dependency'),'dependency_unavailable'), (RuntimeError('missing_credential'),'invalid_configuration')])
def test_connection_probe_uses_unique_session_no_subscriptions(error, status):
    seen = []
    def factory(settings):
        seen.append(settings['client_id'])
        if error:
            raise error
        return FakeClient()
    provider = MqttPhysicalProvider(RobotCore(), broker(), secrets_factory=lambda: None, base_dir='.', client_factory=factory)
    assert asyncio.run(provider.test_connection()) == {'status': status}
    assert seen[0] != 'phos-test'


def test_schema_field_errors_and_ipv6_format(tmp_path):
    from robot.config import ConfigurationError
    for changes, field in [({'host': '[2001:db8::1]'}, 'host'),
                           ({'host': 'bad..host'}, 'host'),
                           ({'discovery': {'enabled': True, 'prefix': 'bad/#'}}, 'discovery.prefix'),
                           ({'password_ref': 'mqtt.room.password'}, 'username_ref')]:
        document = load_document()
        document['mqtt']['brokers'] = [broker(**changes)]
        with pytest.raises(ConfigurationError, match=field):
            RuntimeConfig.from_dict(document, base_dir=tmp_path)


def test_probe_tls_and_authentication_diagnostics_are_sanitized():
    import ssl
    class MqttConnectError(Exception):
        rc = 135
    for error, status in [(ssl.SSLCertVerificationError('private diagnostic'), 'tls_verification_failed'),
                          (MqttConnectError('private diagnostic'), 'authentication_failed')]:
        def factory(_):
            raise error
        provider = MqttPhysicalProvider(RobotCore(), broker(), secrets_factory=lambda: None, base_dir='.', client_factory=factory)
        assert asyncio.run(provider.test_connection()) == {'status': status}


def test_mqtt_internal_channel_allows_only_named_operations():
    from robot.lifecycle_channel import LifecycleClient
    class Connection:
        def send(self, request): self.request = request
        def poll(self, timeout): return True
        def recv(self): return {'ok': True, 'data': {'status': 'connected'}}
    connection = Connection()
    client = LifecycleClient(connection)
    for name in ('configure_mqtt', 'mqtt_test_connection', 'mqtt_diagnostics', 'mqtt_discovery_candidates', 'mqtt_discovery_action'):
        assert client.execute('application.' + name, {'provider_id': 'room'})['ok']
        assert connection.request['operation'] == 'application.' + name
    assert not client.execute('application.arbitrary_mqtt_command')['ok']


def test_connection_button_uses_saved_settings_and_requires_auth(tmp_path):
    app, client, path = editor(tmp_path, [broker()])
    # Standalone editor remains useful, while diagnostics require the parent.
    data = broker_form(client, 'mqtt-room')
    data.update(action='test', host='unsaved.invalid')
    response = client.post('/configuration/mqtt', data=data)
    assert response.status_code == 503
    assert RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'][0]['host'] == '127.0.0.1'
    template = Path('src/robot/web/templates/mqtt_editor.html').read_text()
    css = Path('src/robot/web/static/admin.css').read_text()
    assert '<label>' in template and 'Advanced Settings' in template
    assert 'minmax(min(100%, 16rem), 1fr)' in css and 'flex-wrap: wrap' in css


def test_generic_form_regression_uses_full_json_collection(tmp_path):
    from robot.web.configuration import ConfigurationService
    from robot.config import ConfigurationError
    document = load_document()
    document.pop('appearance', None)
    path = tmp_path / 'phos.yaml'
    RuntimeConfig.from_dict(document, base_dir=Path('config')).save(path)
    service = ConfigurationService(path)
    form = {'revision': service.revision(service.read()), 'mqtt.brokers': json.dumps([broker(host='192.168.1.100')]), 'mqtt.enabled': 'on'}
    prepared = service.prepare_form_update(form, area='mqtt')
    assert prepared.document['mqtt']['brokers'][0]['host'] == '192.168.1.100'
    form['mqtt.brokers'] = '192.168.1.100'
    with pytest.raises(ConfigurationError) as caught:
        service.prepare_form_update(form, area='mqtt')
    assert 'comma-separated' not in str(caught.value)


def test_application_probe_resolves_existing_secret_store(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from robot.config import ConfigRepository
    from robot.secrets import SecretsService
    from robot.services.application import PhosApplicationService
    document = load_document()
    document.pop('appearance', None)
    document['mqtt']['brokers'] = [broker(username_ref='mqtt.room.username', password_ref='mqtt.room.password')]
    path = tmp_path / 'phos.yaml'
    RuntimeConfig.from_dict(document, base_dir=Path('config')).save(path)
    store = SecretsService(tmp_path / '.phos-secrets')
    store.set_secret('mqtt.room.username', 'diagnostic-user')
    store.set_secret('mqtt.room.password', 'diagnostic-value')
    async def client(provider):
        username, password, _ = provider._prepare_security()
        assert username is not None and password is not None
        return FakeClient()
    monkeypatch.setattr(MqttPhysicalProvider, '_client', client)
    service = object.__new__(PhosApplicationService)
    service._core = RobotCore()
    service._runtime = SimpleNamespace(_secrets_service=None)
    service._lifecycle = SimpleNamespace(config_repository=ConfigRepository(path))
    assert service.mqtt_test_connection({'provider_id': 'mqtt-room'}) == {'status': 'connected'}
    assert service.mqtt_test_connection({'provider_id': 'missing'}) == {'status': 'invalid_configuration'}


def test_all_supported_broker_settings_round_trip(tmp_path):
    from robot.web.configuration import ConfigurationService
    from robot.web.mqtt import prepare
    path = tmp_path / 'phos.yaml'
    document = load_document()
    document.pop('appearance', None)
    document['mqtt']['brokers'] = [broker()]
    RuntimeConfig.from_dict(document, base_dir=Path('config')).save(path)
    service = ConfigurationService(path)
    original = service.read()['mqtt']['brokers'][0]
    data = {key: str(original[key]) for key in ('id', 'host', 'port', 'client_id', 'keepalive', 'qos', 'timeout_seconds', 'retry_initial_seconds', 'retry_max_seconds')}
    data.update(action='save', original_id=original['id'], revision=service.revision(service.read()),
                protocol='5', username_ref='mqtt.room.username', password_ref='mqtt.room.password',
                tls_enabled='on', ca_file='certs/ca.pem', discovery_enabled='on', discovery_prefix='house/discovery',
                trusted_clock_domains='room, gateway', max_clock_skew_seconds='42.5',
                keepalive='123', timeout_seconds='2.5', qos='2', retry_initial_seconds='3', retry_max_seconds='17')
    candidate, writes = prepare(service, data)
    assert not writes
    service.repository.save(candidate)
    saved = service.read()['mqtt']['brokers'][0]
    for key in ('protocol', 'username_ref', 'password_ref'):
        assert saved[key] == data[key]
    assert saved['tls'] == {'enabled': True, 'ca_file': 'certs/ca.pem'}
    assert saved['discovery'] == {
        'enabled': True,
        'prefix': 'house/discovery',
        'esphome_announcements': False,
    }
    assert saved['trusted_clock_domains'] == ['room', 'gateway']
    assert saved['max_clock_skew_seconds'] == 42.5
    assert [saved[key] for key in ('keepalive', 'timeout_seconds', 'qos', 'retry_initial_seconds', 'retry_max_seconds')] == [123, 2.5, 2, 3, 17]
    assert saved['sources'] == original['sources']
