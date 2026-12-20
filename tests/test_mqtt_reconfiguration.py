"""Broker reconciliation through the real runtime, lifecycle and application seams."""
import asyncio
from copy import deepcopy
from pathlib import Path

import pytest

from robot.config import RuntimeConfig
from robot.lifecycle import LifecycleService
from robot.physical import PHYSICAL_OBSERVATION, PhysicalObservation, ObservationKind
from robot.runtime import build_runtime
from robot.services.application import ApplicationError, RemoteApplicationService
from robot.ui import MemoryEyeDisplay
from robot.web.configuration import ConfigurationService
from tests.test_mqtt_provider import broker, source, FakeClient, eventually, msg


def compose(tmp_path, monkeypatch, brokers=(), enabled=True):
    from robot.hardware.mqtt_provider import MqttPhysicalProvider
    clients = []
    async def client(provider):
        item = FakeClient()
        clients.append((provider, item))
        return item
    monkeypatch.setattr(MqttPhysicalProvider, '_client', client)
    config = RuntimeConfig(mqtt_enabled=enabled, mqtt_brokers=tuple(brokers),
                           startup_ready_sound_enabled=False)
    path = tmp_path / 'phos.yaml'
    config.save(path)
    config = RuntimeConfig.from_file(path)
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    lifecycle = LifecycleService(path, config)
    service = runtime._application_service
    service.attach_lifecycle(lifecycle)
    lifecycle.register_application_service(service)
    lifecycle.register_mqtt_applier(runtime.apply_mqtt)
    return runtime, service, lifecycle, clients


def request(lifecycle, mqtt):
    return {'mqtt': mqtt, 'revision': ConfigurationService.revision(lifecycle.config_repository.load().to_dict())}


async def apply(service, lifecycle, mqtt):
    return await asyncio.to_thread(service.configure_mqtt, request(lifecycle, mqtt))


def observation(provider_id, value=20):
    return PhysicalObservation(provider_id, provider_id + '/room', 1,
                               ObservationKind.MEASUREMENT,
                               {'quantity': 'temperature_c', 'value': value, 'unit': 'c'})


def test_mqtt_location_only_save_skips_broker_reconcile_and_deletion_clears_assignment(tmp_path, monkeypatch):
    runtime, service, lifecycle, _clients = compose(tmp_path, monkeypatch, [broker()])
    document = lifecycle.config_repository.load().to_dict()
    document['physical_context']['locations'] = [{'id': 'study', 'name': 'Study'}]
    document['physical_context']['source_locations'] = [
        {'provider_id': 'native-controller', 'source_key': 'temperature', 'location_id': 'study'},
        {'provider_id': 'esphome-room', 'source_key': 'humidity', 'location_id': 'study'}]
    lifecycle.config_repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
    broker_settings = lifecycle.config_repository.load().to_dict()['mqtt']
    monkeypatch.setattr(lifecycle, 'apply_mqtt_settings', lambda *_: (_ for _ in ()).throw(AssertionError('broker reconciled')))
    selected = request(lifecycle, broker_settings)
    selected['mapping_locations'] = {'provider_id': 'mqtt-room', 'assignments': {'room': 'study'}}
    assert service.configure_mqtt(selected)['applied']
    saved = lifecycle.config_repository.load().to_dict()
    assert saved['mqtt'] == broker_settings
    assert {'provider_id': 'mqtt-room', 'source_key': 'room', 'location_id': 'study'} in saved['physical_context']['source_locations']
    assert len(saved['physical_context']['source_locations']) == 3
    with pytest.raises(ApplicationError, match='Configuration changed'):
        service.configure_mqtt(selected)
    invalid = request(lifecycle, broker_settings)
    invalid['mapping_locations'] = {'provider_id': 'mqtt-room', 'assignments': {'room': 'unknown'}}
    with pytest.raises(ApplicationError, match='configured location'):
        service.configure_mqtt(invalid)
    assert lifecycle.config_repository.load().to_dict() == saved
    original_save = lifecycle.config_repository.save
    monkeypatch.setattr(lifecycle.config_repository, 'save', lambda *_: (_ for _ in ()).throw(OSError('disk unavailable')))
    with pytest.raises(ApplicationError, match='could not be saved'):
        service.configure_mqtt({**request(lifecycle, broker_settings),
            'mapping_locations': {'provider_id': 'mqtt-room', 'assignments': {'room': ''}}})
    assert lifecycle.config_repository.load().to_dict() == saved
    monkeypatch.setattr(lifecycle.config_repository, 'save', original_save)
    def persist(candidate):
        lifecycle.config_repository.save(candidate)
        return {'saved': True, 'ok': True}
    monkeypatch.setattr(lifecycle, 'apply_mqtt_settings', persist)
    desired = {'enabled': True, 'brokers': [dict(broker_settings['brokers'][0], sources=[],
                                                  discovery={'enabled': True, 'prefix': 'homeassistant'})]}
    # A broker with no manual mappings still requires discovery enabled.
    assert service.configure_mqtt(request(lifecycle, desired))['applied']
    assert lifecycle.config_repository.load().to_dict()['physical_context']['source_locations'] == [
        {'provider_id': 'native-controller', 'source_key': 'temperature', 'location_id': 'study'},
        {'provider_id': 'esphome-room', 'source_key': 'humidity', 'location_id': 'study'}]


def test_add_edit_remove_enable_disable_preserve_connections_and_shutdown(tmp_path, monkeypatch):
    async def exercise():
        a, b = broker(), broker(id='other', client_id='other')
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, [a])
        native = runtime.core.behaviors.get('physical-provider:native-controller')
        seen = []
        runtime.core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: seen.append(event.data['observation']))
        await runtime.start()
        lifecycle.mark_application_ready()
        try:
            await eventually(lambda: bool(clients and clients[0][1].subscriptions))
            first, connection = clients[0]
            old_sink = first._sink
            assert (await apply(service, lifecycle, {'enabled': True, 'brokers': [a, b]}))['applied']
            await eventually(lambda: len(clients) == 2 and bool(clients[1][1].subscriptions))
            second, second_connection = clients[1]
            assert runtime._mqtt_providers[0] is first and not connection.closed
            changed = dict(a, keepalive=90)
            assert (await apply(service, lifecycle, {'enabled': True, 'brokers': [changed, b]}))['applied']
            await eventually(lambda: len(clients) == 3 and bool(clients[-1][1].subscriptions))
            replacement = next(p for p in runtime._mqtt_providers if p.provider_id == a['id'])
            assert replacement is not first and replacement.snapshot().generation > first.snapshot().generation
            assert connection.closed and not second_connection.closed
            assert second in runtime._mqtt_providers
            assert not (await old_sink(observation(a['id']))).accepted
            assert not seen
            assert (await apply(service, lifecycle, {'enabled': True, 'brokers': [b]}))['applied']
            assert replacement._retired and runtime._mqtt_providers == (second,)
            assert (await apply(service, lifecycle, {'enabled': False, 'brokers': [b]}))['applied']
            assert not runtime._mqtt_providers and second_connection.closed
            assert service.mqtt_diagnostics()[0]['state'] == 'disabled'
            assert (await apply(service, lifecycle, {'enabled': True, 'brokers': [b]}))['applied']
            await eventually(lambda: len(clients) == 4 and bool(clients[-1][1].subscriptions))
            await clients[-1][1].queue.put(msg('sensors/room', b'24'))
            await eventually(lambda: len(seen) == 1)
            assert runtime.core.is_running and runtime.core.behaviors.get(native.name) is native
            assert lifecycle.execute('status')['restart_required'] == []
            assert service.mqtt_diagnostics()[0]['state'] == 'connected'
        finally:
            await runtime.stop()
        assert all(client.closed for _, client in clients)
        assert runtime.core.tasks.active_count == 0
        assert not (asyncio.all_tasks() - {asyncio.current_task()})
    asyncio.run(exercise())


def discovery_settings():
    from robot.mqtt_discovery import parse_discovery, candidate_revision
    topic = 'homeassistant/sensor/room/temp/config'
    payload = '{"stat_t":"room/temp","dev_cla":"temperature","unit_of_meas":"°C"}'.encode()
    candidate = parse_discovery('mqtt-room', 'homeassistant', topic, payload)[0]
    approval = dict(candidate_id=candidate.candidate_id, revision=candidate_revision(candidate),
                    config_topic=topic, component_id=candidate.component_id, display_name=None,
                    mapping=dict(candidate.mapping))
    return broker(discovery={'enabled': True, 'prefix': 'homeassistant'}, discovery_approvals=[approval]), topic, payload


@pytest.mark.parametrize('change', [dict(host='192.168.1.100'), dict(port=8883),
    dict(client_id='another-identity'), dict(username_ref='mqtt.room.username'),
    dict(tls={'enabled': True, 'ca_file': None}), dict(protocol='5'),
    dict(discovery={'enabled': True, 'prefix': 'new-prefix'})])
def test_security_boundary_change_requires_explicit_reapproval(tmp_path, monkeypatch, change):
    async def exercise():
        settings, topic, payload = discovery_settings()
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, [settings])
        await runtime.start()
        try:
            await eventually(lambda: bool(clients and clients[0][1].subscriptions))
            old = runtime._mqtt_providers[0]
            stale_handler = old._invalidation_handler
            desired = dict(settings, **change)
            assert (await apply(service, lifecycle, {'enabled': True, 'brokers': [desired]}))['applied']
            saved = lifecycle.config_repository.load().to_dict()['mqtt']['brokers'][0]
            assert saved['discovery_approvals'][0]['invalidated'] is True
            assert saved['sources'] == settings['sources']
            provider = runtime._mqtt_providers[0]
            assert provider is not old
            if provider._discovery['prefix'] == 'homeassistant':
                await eventually(lambda: len(clients) > 1 and bool(clients[-1][1].subscriptions))
                await clients[-1][1].queue.put(msg(topic, payload, retained=True))
                await eventually(lambda: bool(provider.discovery_candidates()))
                candidate = provider.discovery_candidates()[0]
                cid = candidate['candidate_id']
                assert provider.discovery_runtime_status(cid) == 'reapproval_required'
                assert 'discovery-' + cid not in provider._sources
                review = {'action': 'approve', 'provider_id': provider.provider_id,
                          'candidate_id': cid, 'revision': candidate['revision'], 'mapping': candidate['mapping'],
                          'provider_token': candidate['provider_token']}
                with pytest.raises(ApplicationError, match='Broker changed'):
                    await asyncio.to_thread(service.mqtt_discovery_action, dict(review, provider_token=old.review_token))
                result = await asyncio.to_thread(service.mqtt_discovery_action, review)
                assert result['activation'] == 'active'
                assert not lifecycle.config_repository.load().to_dict()['mqtt']['brokers'][0]['discovery_approvals'][0].get('invalidated')
                await asyncio.to_thread(stale_handler, old.provider_id, cid, candidate['revision'])
                assert not lifecycle.config_repository.load().to_dict()['mqtt']['brokers'][0]['discovery_approvals'][0].get('invalidated')
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_benign_change_preserves_approval_but_waits_for_current_announcement(tmp_path, monkeypatch):
    async def exercise():
        settings, topic, payload = discovery_settings()
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, [settings])
        await runtime.start()
        try:
            changed = dict(settings, timeout_seconds=3)
            assert (await apply(service, lifecycle, {'enabled': True, 'brokers': [changed]}))['applied']
            provider = runtime._mqtt_providers[0]
            assert provider.configuration['discovery_approvals'] == settings['discovery_approvals']
            assert not any(key.startswith('discovery-') for key in provider._sources)
            await eventually(lambda: any(p is provider and c.subscriptions for p, c in clients))
            connection = next(c for p, c in clients if p is provider)
            await connection.queue.put(msg(topic, payload, retained=True))
            cid = settings['discovery_approvals'][0]['candidate_id']
            await eventually(lambda: provider.discovery_runtime_status(cid) == 'active')
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_concurrent_edits_validate_revision_and_persist_before_apply(tmp_path, monkeypatch):
    async def exercise():
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, enabled=False)
        await runtime.start()
        try:
            one = request(lifecycle, {'enabled': True, 'brokers': [broker()]})
            two = request(lifecycle, {'enabled': True, 'brokers': [broker(id='other', client_id='other')]})
            results = await asyncio.gather(asyncio.to_thread(service.configure_mqtt, one),
                                           asyncio.to_thread(service.configure_mqtt, two), return_exceptions=True)
            assert sum(isinstance(r, ApplicationError) and r.code == 'stale_configuration' for r in results) == 1
            assert sum(isinstance(r, dict) and r['applied'] for r in results) == 1
            saved = lifecycle.config_repository.load().to_dict()['mqtt']
            assert lifecycle.active['mqtt'] == saved
            assert [p.provider_id for p in runtime._mqtt_providers] == [saved['brokers'][0]['id']]
            before = lifecycle.config_repository.active_path.read_bytes()
            def fail(_): raise OSError('persistence unavailable')
            monkeypatch.setattr(lifecycle.config_repository, 'save', fail)
            with pytest.raises(ApplicationError, match='could not be saved'):
                await apply(service, lifecycle, {'enabled': False, 'brokers': []})
            assert lifecycle.config_repository.active_path.read_bytes() == before
            assert runtime._mqtt_providers
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_failed_shutdown_fences_old_provider_preserves_other_and_retries(tmp_path, monkeypatch):
    async def exercise():
        a, b = broker(), broker(id='other', client_id='other')
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, [a, b])
        await runtime.start()
        try:
            old, other = runtime._mqtt_providers
            stop = old.stop
            async def fail(): raise OSError('private driver detail')
            monkeypatch.setattr(old, 'stop', fail)
            result = await apply(service, lifecycle, {'enabled': True, 'brokers': [dict(a, keepalive=90), b]})
            assert result['saved'] and not result['applied']
            assert runtime._mqtt_providers == (old, other) and old._retired
            row = next(row for row in service.mqtt_diagnostics() if row['provider_id'] == old.provider_id)
            assert row['state'] == 'configuration_failed' and not row['configuration_applied']
            assert 'private driver detail' not in str(result)
            monkeypatch.setattr(old, 'stop', stop)
            assert (await apply(service, lifecycle, lifecycle.config_repository.load().to_dict()['mqtt']))['applied']
            assert other in runtime._mqtt_providers and old not in runtime._mqtt_providers
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_queued_sink_is_rechecked_after_retirement(tmp_path, monkeypatch):
    async def exercise():
        a = broker()
        runtime, service, lifecycle, _ = compose(tmp_path, monkeypatch, [a])
        await runtime.start()
        try:
            old = runtime._mqtt_providers[0]
            behavior = runtime.core.behaviors.get('physical-provider:' + old.provider_id)
            await behavior._delivery_lock.acquire()
            delivery = asyncio.create_task(old._sink(observation(old.provider_id)))
            await asyncio.sleep(0)
            update = asyncio.create_task(apply(service, lifecycle, {'enabled': False, 'brokers': [a]}))
            await eventually(lambda: old._retired)
            behavior._delivery_lock.release()
            assert not (await delivery).accepted
            assert (await update)['applied']
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_connection_failures_are_isolated_and_saved_is_not_connected(tmp_path, monkeypatch):
    from robot.hardware.mqtt_provider import MqttPhysicalProvider
    async def exercise():
        a = broker()
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, [a])
        original = MqttPhysicalProvider._client
        async def client(provider):
            if provider.provider_id == 'bad': raise RuntimeError('missing_dependency')
            return await original(provider)
        monkeypatch.setattr(MqttPhysicalProvider, '_client', client)
        await runtime.start()
        try:
            await eventually(lambda: bool(clients and clients[0][1].subscriptions))
            first, connection = clients[0]
            assert (await apply(service, lifecycle, {'enabled': True, 'brokers': [a, broker(id='bad', client_id='bad')]}))['applied']
            await eventually(lambda: any(row.get('last_error') == 'missing_dependency' for row in service.mqtt_diagnostics()))
            rows = {row['provider_id']: row for row in service.mqtt_diagnostics()}
            assert rows['bad']['state'] == 'configuration_failed'
            assert rows[a['id']]['state'] == 'connected'
            assert first in runtime._mqtt_providers and not connection.closed
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_shutdown_during_apply_never_starts_replacement(tmp_path, monkeypatch):
    async def exercise():
        a = broker()
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, [a])
        await runtime.start()
        old = runtime._mqtt_providers[0]
        stop = old.stop
        entered, release = asyncio.Event(), asyncio.Event()
        async def delayed():
            entered.set()
            await release.wait()
            await stop()
        monkeypatch.setattr(old, 'stop', delayed)
        update = asyncio.create_task(apply(service, lifecycle, {'enabled': True, 'brokers': [dict(a, keepalive=90)]}))
        await entered.wait()
        shutdown = asyncio.create_task(runtime.stop())
        await eventually(lambda: runtime._stopping)
        release.set()
        result = await update
        await shutdown
        assert result['saved'] and not result['applied']
        assert old not in runtime._mqtt_providers
        assert runtime.core.tasks.active_count == 0
        assert not any(p is not old for p, _ in clients)
    asyncio.run(exercise())


def test_new_broker_cannot_import_another_brokers_approval(tmp_path, monkeypatch):
    async def exercise():
        settings, _, _ = discovery_settings()
        runtime, service, lifecycle, _ = compose(tmp_path, monkeypatch, [settings])
        await runtime.start()
        try:
            copied = dict(settings, id='copy', client_id='copy')
            await apply(service, lifecycle, {'enabled': True, 'brokers': [settings, copied]})
            saved = lifecycle.config_repository.load().to_dict()['mqtt']['brokers']
            assert not saved[0]['discovery_approvals'][0].get('invalidated')
            assert saved[1]['discovery_approvals'][0]['invalidated']
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_invalid_configuration_changes_nothing_and_reload_is_mqtt_live(tmp_path, monkeypatch):
    async def exercise():
        settings = broker()
        runtime, service, lifecycle, _ = compose(tmp_path, monkeypatch, [settings])
        await runtime.start()
        try:
            first = runtime._mqtt_providers[0]
            before = lifecycle.config_repository.active_path.read_bytes()
            with pytest.raises(ApplicationError, match='invalid'):
                await apply(service, lifecycle, {'enabled': True, 'brokers': [dict(settings, port=0)]})
            assert lifecycle.config_repository.active_path.read_bytes() == before
            assert runtime._mqtt_providers == (first,) and not first._retired
            document = lifecycle.config_repository.load().to_dict()
            document['mqtt']['brokers'][0]['keepalive'] = 89
            lifecycle.config_repository.save(RuntimeConfig.from_dict(document, base_dir=tmp_path))
            result = await asyncio.to_thread(lifecycle.execute, 'reload')
            assert result['ok'] and not result['restart_required']
            assert runtime._mqtt_providers[0] is not first
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_web_saves_apply_through_internal_service_without_plaintext_credentials(tmp_path, monkeypatch):
    from robot.web.app import create_app
    from robot.secrets import SecretsService
    from tests.test_web import authorize
    from tests.test_mqtt_editor import broker_form
    async def exercise():
        runtime, service, lifecycle, _ = compose(tmp_path, monkeypatch, [broker()])
        await runtime.start()
        lifecycle.mark_application_ready()
        calls = []
        class Channel:
            def execute(self, operation, payload=None):
                calls.append((operation, deepcopy(payload)))
                return lifecycle.execute({'operation': operation, 'payload': payload})
        remote = RemoteApplicationService(Channel())
        app = create_app(lifecycle.path, application_service=remote)
        app.testing = True
        try:
            browser = await asyncio.to_thread(authorize, app)
            data = await asyncio.to_thread(broker_form, browser, 'mqtt-room')
            data.update(username='new-user', password='new-credential')
            response = await asyncio.to_thread(browser.post, '/configuration/mqtt', data=data)
            assert response.status_code == 302
            operation, payload = next((op, p) for op, p in calls if op == 'application.configure_mqtt')
            assert 'new-user' not in str(payload) and 'new-credential' not in str(payload)
            assert lifecycle.active['mqtt'] == lifecycle.config_repository.load().to_dict()['mqtt']
            saved = lifecycle.active['mqtt']['brokers'][0]
            store = SecretsService(tmp_path / '.phos-secrets')
            assert store.has_secret(saved['username_ref']) and store.has_secret(saved['password_ref'])
            page = (await asyncio.to_thread(browser.get, '/configuration/mqtt')).get_data(as_text=True)
            assert 'new-credential' not in page and 'new-user' not in page
            assert 'Broker changes require' not in page
            assert 'temporary diagnostic client identifier' in page
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_mqtt_submit_feedback_uses_actual_action_without_changing_payload():
    import subprocess
    script = Path('src/robot/web/static/admin.js').read_text().split('// MQTT forms use canonical server-side validation; this is transient feedback.')[1].split('// A diagnostic belongs to the exact reviewed endpoint and write-only key.')[0]
    program = '''let handler; const status = {hidden:true}; const form = {
      addEventListener: (name, fn) => {handler=fn;}, setAttribute: (name, value) => {form[name]=value;}};
      const document = {querySelector:()=>status, querySelectorAll:()=>[form]};
    ''' + script + '''
      handler({submitter:{value:'save'}});
      if(status.hidden || status.textContent !== 'Applying configuration…' || form['aria-busy'] !== 'true') throw Error('save feedback');
      handler({submitter:{value:'test'}});
      if(status.textContent !== 'Testing saved broker connection…') throw Error('test feedback');
    '''
    subprocess.run(['node', '-e', program], check=True, capture_output=True)


def test_benign_replacement_cannot_bypass_failed_invalidation_write(tmp_path, monkeypatch):
    async def exercise():
        settings, topic, payload = discovery_settings()
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, [settings])
        await runtime.start()
        try:
            old = runtime._mqtt_providers[0]
            await eventually(lambda: bool(clients and clients[0][1].subscriptions))
            await clients[0][1].queue.put(msg(topic, payload, retained=True))
            cid = settings['discovery_approvals'][0]['candidate_id']
            await eventually(lambda: old.discovery_runtime_status(cid) == 'active')
            def fail(*_): raise OSError('storage unavailable')
            old.set_invalidation_handler(fail)
            await clients[0][1].queue.put(msg(topic, payload.replace(b'room/temp', b'other/temp'), retained=True))
            await eventually(lambda: old.discovery_runtime_status(cid) == 'invalidation_persistence_failed')
            assert not lifecycle.config_repository.load().to_dict()['mqtt']['brokers'][0]['discovery_approvals'][0].get('invalidated')
            assert (await apply(service, lifecycle, {'enabled': True, 'brokers': [dict(settings, keepalive=99)]}))['applied']
            assert lifecycle.config_repository.load().to_dict()['mqtt']['brokers'][0]['discovery_approvals'][0]['invalidated']
            provider = runtime._mqtt_providers[0]
            await eventually(lambda: any(p is provider and c.subscriptions for p, c in clients))
            connection = next(c for p, c in clients if p is provider)
            await connection.queue.put(msg(topic, payload, retained=True))
            await eventually(lambda: provider.discovery_runtime_status(cid) == 'reapproval_required')
            assert 'discovery-' + cid not in provider._sources
        finally:
            await runtime.stop()
    asyncio.run(exercise())


def test_retry_replaces_only_nonretryable_unavailable_provider(tmp_path, monkeypatch):
    from robot.hardware.mqtt_provider import MqttPhysicalProvider
    async def exercise():
        a, b = broker(), broker(id='bad', client_id='bad')
        runtime, service, lifecycle, clients = compose(tmp_path, monkeypatch, [a, b])
        original, missing = MqttPhysicalProvider._client, [True]
        async def client(provider):
            if provider.provider_id == 'bad' and missing[0]: raise RuntimeError('missing_dependency')
            return await original(provider)
        monkeypatch.setattr(MqttPhysicalProvider, '_client', client)
        await runtime.start()
        try:
            good, unavailable = runtime._mqtt_providers
            await eventually(lambda: unavailable.diagnostics()['last_error'] == 'missing_dependency')
            missing[0] = False
            assert (await apply(service, lifecycle, lifecycle.config_repository.load().to_dict()['mqtt']))['applied']
            assert good in runtime._mqtt_providers and unavailable not in runtime._mqtt_providers
            await eventually(lambda: all(p.diagnostics()['connection'] == 'connected' for p in runtime._mqtt_providers))
            assert len([p for p, _ in clients if p is good]) == 1
        finally:
            await runtime.stop()
    asyncio.run(exercise())


@pytest.mark.parametrize('fail_fence_save', [False, True])
def test_invalidation_arriving_during_save_survives_cutover(tmp_path, monkeypatch, fail_fence_save):
    async def exercise():
        settings, _, _ = discovery_settings()
        runtime, service, lifecycle, _ = compose(tmp_path, monkeypatch, [settings])
        await runtime.start()
        try:
            old = runtime._mqtt_providers[0]
            cid = settings['discovery_approvals'][0]['candidate_id']
            save, count = lifecycle.config_repository.save, [0]
            def racing_save(config):
                count[0] += 1
                if count[0] == 2 and fail_fence_save:
                    raise OSError('storage unavailable')
                save(config)
                if count[0] == 1:
                    # Model discovery processing that starts after the service
                    # snapshot and has not finished before runtime cutover.
                    async def pending(): old._discovery_reconciling = True
                    asyncio.run_coroutine_threadsafe(pending(), runtime._loop).result(timeout=2)
            monkeypatch.setattr(lifecycle.config_repository, 'save', racing_save)
            result = await apply(service, lifecycle, {'enabled': True, 'brokers': [dict(settings, keepalive=99)]})
            provider = runtime._mqtt_providers[0]
            assert provider is not old and cid in provider._invalidated
            assert result['applied'] is (not fail_fence_save)
            if fail_fence_save:
                assert result['saved']
                monkeypatch.setattr(lifecycle.config_repository, 'save', save)
                assert (await apply(service, lifecycle, lifecycle.config_repository.load().to_dict()['mqtt']))['applied']
            assert lifecycle.config_repository.load().to_dict()['mqtt']['brokers'][0]['discovery_approvals'][0]['invalidated']
        finally:
            await runtime.stop()
    asyncio.run(exercise())
