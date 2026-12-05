"""Bounded MQTT diagnostics without hardware or physical observation ingress."""
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from robot.core import RobotCore
from robot.hardware.mqtt_explorer import TopicExplorer, detect_payload, validate_filter
from robot.physical import PHYSICAL_OBSERVATION
from tests.test_mqtt_provider import FakeClient, broker, eventually, msg
from tests.test_web import setup


@pytest.mark.parametrize('topic,confirmed,valid', [
    ('phos-lab/#', False, True), ('phos-lab/+/temperature', False, True),
    ('#', False, False), ('+', False, False), ('+/#', False, False), ('#', True, True),
    ('bad/#/x', True, False), ('bad+x', True, False), ('', True, False), ('bad/\x00', True, False),
])
def test_filter_rules(topic, confirmed, valid):
    if valid:
        assert validate_filter(topic, confirmed) == topic
    else:
        with pytest.raises(ValueError): validate_filter(topic, confirmed)


@pytest.mark.parametrize('payload,kind,fields', [
    (b'21.0', 'numeric', []), (b'true', 'boolean', []), (b'online', 'text', []),
    (b'{"readings":{"temperature":21,"humidity":48}}', 'json_object', ['readings.temperature', 'readings.humidity']),
    (b'\xff', 'binary', []), (b'NaN', 'text', []),
])
def test_payload_detection(payload, kind, fields):
    result = detect_payload(payload)
    assert result['format'] == kind and result['fields'] == fields


def test_session_receives_samples_bounds_and_cleanup():
    async def exercise():
        core, received, clients = RobotCore(), [], []
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event))
        class Provider:
            def __init__(self, settings): self.settings = settings
            async def _client(self):
                client = FakeClient(); clients.append((self.settings, client)); return client
        explorer = TopicExplorer(core, Provider, duration=2)
        assert (await explorer.start(broker(), 'phos-lab/#'))['state'] == 'connecting'
        await eventually(lambda: explorer.status()['state'] == 'listening')
        settings, client = clients[0]
        assert settings['client_id'] != broker()['client_id']
        assert client.subscriptions == [('phos-lab/#', 0)]
        with pytest.raises(ValueError): await explorer.start(broker(), 'other/#')
        await client.queue.put(msg('phos-lab/esp32/temperature', b'21.0', retained=True))
        await eventually(lambda: bool(explorer.status()['topics']))
        sample = explorer.status()['topics'][0]
        assert sample['topic'] == 'phos-lab/esp32/temperature' and sample['preview'] == '21.0'
        assert sample['retained'] is True and sample['format'] == 'numeric' and sample['received_at']
        await client.queue.put(msg('phos-lab/esp32/temperature', b'{"temp":22}', retained=False))
        await eventually(lambda: explorer.status()['topics'][0]['format'] == 'json_object')
        assert not explorer.status()['topics'][0]['retained']
        await client.queue.put(msg('phos-lab/large', b'x'*1025))
        await eventually(lambda: explorer.status()['dropped'] >= 1)
        assert not received
        assert (await explorer.stop())['topics'] == []
        assert client.closed and core.tasks.active_count == 0
    asyncio.run(exercise())


def test_expiry_stops_connection_and_clears_samples():
    async def exercise():
        core, clients = RobotCore(), []
        class Provider:
            def __init__(self, _): pass
            async def _client(self): clients.append(FakeClient()); return clients[-1]
        explorer = TopicExplorer(core, Provider, duration=.06)
        await explorer.start(broker(), 'phos/#')
        await eventually(lambda: explorer.status()['state'] == 'listening')
        await clients[0].queue.put(msg('phos/temp', b'20'))
        await eventually(lambda: explorer.status()['state'] == 'expired')
        assert clients[0].closed and not explorer.status()['topics']
        assert core.tasks.active_count == 0
    asyncio.run(exercise())


def test_topic_and_rate_limits():
    async def exercise():
        core, clients, now = RobotCore(), [], [0.0]
        class Provider:
            def __init__(self, _): pass
            async def _client(self): clients.append(FakeClient()); return clients[-1]
        explorer = TopicExplorer(core, Provider, clock=lambda: now[0])
        await explorer.start(broker(), 'phos/#')
        await eventually(lambda: explorer.status()['state'] == 'listening')
        for i in range(65):
            now[0] += 1
            await clients[0].queue.put(msg(f'phos/{i}', b'20'))
            await asyncio.sleep(.001)
        await eventually(lambda: explorer.status()['dropped'] == 1)
        assert len(explorer.status()['topics']) == 64
        for _ in range(12): await clients[0].queue.put(msg('phos/0', b'21'))
        await eventually(lambda: explorer.status()['dropped'] >= 3)
        await explorer.stop()
    asyncio.run(exercise())


def test_real_broker_topic_explorer():
    pytest.importorskip('aiomqtt')
    broker_module = pytest.importorskip('amqtt.broker')
    import aiomqtt
    from robot.hardware.mqtt_provider import MqttPhysicalProvider
    async def exercise():
        server = broker_module.Broker({'listeners': {'default': {'type': 'tcp', 'bind': '127.0.0.1:0'}},
                                       'sys_interval': 0, 'auth': {'allow-anonymous': True}})
        await server.start()
        port = server._servers['default'].instance.sockets[0].getsockname()[1]
        core = RobotCore()
        explorer = TopicExplorer(core, lambda settings: MqttPhysicalProvider(core, settings, secrets_factory=lambda: None, base_dir=Path('.')))
        try:
            await explorer.start(broker(port=port), 'phos-lab/#')
            await eventually(lambda: explorer.status()['state'] == 'listening')
            async with aiomqtt.Client('127.0.0.1', port=port) as producer:
                await producer.publish('phos-lab/esp32/temperature', '21.0')
                await eventually(lambda: len(explorer.status()['topics']) == 1)
                assert explorer.status()['topics'][0]['preview'] == '21.0'
                assert explorer.status()['topics'][0]['format'] == 'numeric'
            await explorer.stop()
        finally:
            await explorer.stop()
            await server.shutdown()
    asyncio.run(exercise())


def test_runtime_explorer_preserves_production_and_does_not_publish_observations(tmp_path, monkeypatch):
    from tests.test_mqtt_reconfiguration import compose
    async def exercise():
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, [broker()])
        received = []
        runtime.core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event))
        await runtime.start()
        try:
            await eventually(lambda: bool(clients and clients[0][1].subscriptions))
            production, connection = clients[0]
            result = await asyncio.to_thread(service.mqtt_explorer, {'action': 'start', 'broker_id': 'mqtt-room', 'filter': 'phos-lab/#'})
            assert result['state'] == 'connecting'
            await eventually(lambda: len(clients) == 2 and bool(clients[1][1].subscriptions))
            diagnostic, inspection = clients[1]
            assert diagnostic is not production and not connection.closed
            await inspection.queue.put(msg('phos-lab/esp32/temperature', b'21.0'))
            await eventually(lambda: len(runtime._mqtt_explorer.status()['topics']) == 1)
            result = await asyncio.to_thread(service.mqtt_explorer, {'action': 'status'})
            assert result['topics'][0]['preview'] == '21.0' and not received
            assert (await asyncio.to_thread(service.mqtt_explorer, {'action': 'stop'}))['state'] == 'stopped'
            assert inspection.closed and not connection.closed
        finally:
            await runtime.stop()
        assert connection.closed and runtime.core.tasks.active_count == 0
    asyncio.run(exercise())


def test_admin_explorer_requires_session_and_csrf(setup):
    from robot.web.app import create_app
    from tests.test_web import authorize, csrf
    _, path, _ = setup
    class Service:
        def __init__(self): self.requests = []
        def mqtt_explorer(self, value):
            self.requests.append(value)
            return {'state': 'stopped', 'topics': [], 'error': None, 'dropped': 0}
        def mqtt_discovery_candidates(self): return []
    service = Service()
    app = create_app(path, application_service=service)
    anonymous = app.test_client()
    assert anonymous.get('/api/admin/mqtt/explorer').status_code == 401
    client = authorize(app)
    assert client.post('/api/admin/mqtt/explorer', data={'action': 'start'}).status_code == 400
    assert not service.requests
    page = client.get('/configuration/mqtt_discovery')
    assert page.status_code == 200 and b'Topic Explorer' in page.data
    response = client.post('/api/admin/mqtt/explorer', data={'csrf_token': csrf(page), 'action': 'start',
                           'broker_id': 'mqtt-room', 'filter': 'phos-lab/#'})
    assert response.status_code == 200
    assert service.requests[-1] == {'action': 'start', 'broker_id': 'mqtt-room', 'filter': 'phos-lab/#', 'confirm_broad': False}
    assert client.get('/api/admin/mqtt/explorer').get_json()['state'] == 'stopped'
    script = Path('src/robot/web/static/admin.js').read_text()
    assert "new Option(item.topic, item.topic)" in script and "[data-explorer-payload]').value" in script


def test_credential_resolution_stays_in_provider_and_response_has_no_secrets(monkeypatch):
    import sys
    from robot.hardware.mqtt_provider import MqttPhysicalProvider
    captured = {}
    class Client(FakeClient):
        def __init__(self, *args, **kwargs):
            super().__init__()
            captured.update(kwargs)
    class Protocol:
        V5 = '5'; V311 = '3.1.1'
    monkeypatch.setitem(sys.modules, 'aiomqtt', SimpleNamespace(Client=Client, ProtocolVersion=Protocol))
    class Store:
        def get_secret(self, name): return {'mqtt.room.user': 'user-value', 'mqtt.room.pass': 'password-value'}[name]
    async def exercise():
        core = RobotCore()
        config = broker(username_ref='mqtt.room.user', password_ref='mqtt.room.pass')
        explorer = TopicExplorer(core, lambda settings: MqttPhysicalProvider(core, settings, secrets_factory=Store, base_dir='.'))
        await explorer.start(config, 'phos-lab/#')
        await eventually(lambda: explorer.status()['state'] == 'listening')
        assert captured['username'] == 'user-value' and captured['password'] == 'password-value'
        assert 'user-value' not in str(explorer.status()) and 'password-value' not in str(explorer.status())
        await explorer.stop()
    asyncio.run(exercise())


def test_disconnected_and_subscription_error_close_and_clear():
    async def exercise():
        core, clients = RobotCore(), []
        class Provider:
            def __init__(self, _): pass
            async def _client(self):
                client = FakeClient(); clients.append(client); return client
        explorer = TopicExplorer(core, Provider)
        await explorer.start(broker(), 'phos/#')
        await eventually(lambda: explorer.status()['state'] == 'listening')
        await clients[0].queue.put(msg('phos/temperature', b'20'))
        await eventually(lambda: bool(explorer.status()['topics']))
        await clients[0].queue.put(RuntimeError('sensitive diagnostic text'))
        await eventually(lambda: explorer.status()['state'] == 'error')
        assert clients[0].closed and not explorer.status()['topics']
        assert explorer.status()['error'] == 'connection_failed'
        assert 'sensitive' not in str(explorer.status())
        await explorer.stop()
    asyncio.run(exercise())


def test_real_broker_web_admin_explorer_end_to_end(tmp_path):
    pytest.importorskip('aiomqtt')
    broker_module = pytest.importorskip('amqtt.broker')
    import aiomqtt
    from robot.config import RuntimeConfig
    from robot.lifecycle import LifecycleService
    from robot.runtime import build_runtime
    from robot.ui import MemoryEyeDisplay
    from robot.web.app import create_app
    from tests.test_web import authorize, csrf
    async def exercise():
        server = broker_module.Broker({'listeners': {'default': {'type': 'tcp', 'bind': '127.0.0.1:0'}},
                                       'sys_interval': 0, 'auth': {'allow-anonymous': True}})
        await server.start()
        port = server._servers['default'].instance.sockets[0].getsockname()[1]
        config = RuntimeConfig(mqtt_enabled=True, mqtt_brokers=(broker(port=port),), startup_ready_sound_enabled=False)
        path = tmp_path / 'phos.yaml'; config.save(path)
        config = RuntimeConfig.from_file(path)
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
        lifecycle = LifecycleService(path, config)
        service = runtime._application_service
        service.attach_lifecycle(lifecycle)
        lifecycle.register_application_service(service)
        app = create_app(path, application_service=service)
        app.testing = True
        observations = []
        runtime.core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: observations.append(event))
        await runtime.start()
        try:
            await eventually(lambda: runtime._mqtt_providers[0].diagnostics()['connection'] == 'connected')
            production = runtime._mqtt_providers[0]
            browser = await asyncio.to_thread(authorize, app)
            page = await asyncio.to_thread(browser.get, '/configuration/mqtt_discovery')
            data = {'csrf_token': csrf(page), 'action': 'start', 'broker_id': 'mqtt-room', 'filter': 'phos-lab/#'}
            response = await asyncio.to_thread(browser.post, '/api/admin/mqtt/explorer', data=data)
            assert response.status_code == 200
            await eventually(lambda: runtime._mqtt_explorer.status()['state'] == 'listening')
            async with aiomqtt.Client('127.0.0.1', port=port) as publisher:
                await publisher.publish('phos-lab/esp32/temperature', '21.0')
                await eventually(lambda: len(runtime._mqtt_explorer.status()['topics']) == 1)
                response = await asyncio.to_thread(browser.get, '/api/admin/mqtt/explorer')
                sample = response.get_json()['topics'][0]
                assert (sample['topic'], sample['preview'], sample['format']) == ('phos-lab/esp32/temperature', '21.0', 'numeric')
                assert not observations and runtime._mqtt_providers[0] is production
                assert production.diagnostics()['connection'] == 'connected'
            data['action'] = 'stop'
            assert (await asyncio.to_thread(browser.post, '/api/admin/mqtt/explorer', data=data)).get_json()['state'] == 'stopped'
            assert production.diagnostics()['connection'] == 'connected'
        finally:
            await runtime.stop()
            await server.shutdown()
    asyncio.run(exercise())
