"""Optional real local MQTT broker interoperability; never contacts public brokers."""

import asyncio
from pathlib import Path

import pytest

from robot.core import RobotCore
from robot.hardware.mqtt_provider import MqttPhysicalProvider
from robot.physical import PHYSICAL_OBSERVATION, register_physical_provider
from tests.test_mqtt_provider import broker, eventually

aiomqtt = pytest.importorskip("aiomqtt")
broker_module = pytest.importorskip("amqtt.broker")


def test_real_local_broker_retained_then_live_observation():
    async def exercise():
        server = broker_module.Broker(
            {
                "listeners": {"default": {"type": "tcp", "bind": "127.0.0.1:0"}},
                "sys_interval": 0,
                "auth": {"allow-anonymous": True},
            }
        )
        await server.start()
        port = server._servers["default"].instance.sockets[0].getsockname()[1]
        core, received = RobotCore(), []
        provider = MqttPhysicalProvider(
            core, broker(port=port), secrets_factory=lambda: None, base_dir=Path(".")
        )
        register_physical_provider(core, provider)
        core.events.subscribe(
            PHYSICAL_OBSERVATION,
            lambda event: received.append(event.data["observation"]),
        )
        try:
            async with aiomqtt.Client("127.0.0.1", port=port) as producer:
                await producer.publish("sensors/room", "19", retain=True)
                await core.start()
                await eventually(lambda: provider.snapshot().available)
                await eventually(
                    lambda: provider.diagnostics()["retained_withheld"] == 1
                )
                assert not received
                await producer.publish("sensors/room", "21")
                await eventually(lambda: len(received) == 1)
                assert received[0].values["value"] == 21
        finally:
            if core.is_running:
                await core.stop()
            await server.shutdown()

    asyncio.run(exercise())


def test_real_broker_discovery_approval_lifecycle(tmp_path):
    """Synthetic HA-style announcements, actual broker, authenticated admin API."""
    import json
    from robot.config import ConfigRepository, RuntimeConfig
    from robot.lifecycle import LifecycleService
    from robot.runtime import build_runtime
    from robot.ui import MemoryEyeDisplay
    from robot.web.app import create_app
    from tests.test_mqtt_provider import source
    from tests.test_web import authorize

    async def exercise():
        server = broker_module.Broker(
            {
                "listeners": {"default": {"type": "tcp", "bind": "127.0.0.1:0"}},
                "sys_interval": 0,
                "auth": {"allow-anonymous": True},
            }
        )
        await server.start()
        port = server._servers["default"].instance.sockets[0].getsockname()[1]
        settings = broker(
            port=port,
            discovery={"enabled": True, "prefix": "homeassistant"},
            sources=[
                source(),
                source(
                    id="shared",
                    topic="room/shared",
                    quantity="humidity_percent",
                    unit="%rh",
                ),
            ],
        )
        config = RuntimeConfig(
            mqtt_enabled=True,
            mqtt_brokers=(settings,),
            startup_ready_sound_enabled=False,
        )
        path = tmp_path / "phos.yaml"
        config.save(path)
        received = []
        runtime = None

        class ServiceProxy:
            target = None

            def mqtt_discovery_candidates(self):
                return self.target.mqtt_discovery_candidates()

            def mqtt_discovery_action(self, payload):
                return self.target.mqtt_discovery_action(payload)

        proxy = ServiceProxy()
        app = create_app(path, application_service=proxy)
        client = await asyncio.to_thread(authorize, app)
        assert (
            await asyncio.to_thread(
                app.test_client().get, "/api/v1/mqtt/discovery/candidates"
            )
        ).status_code == 401

        async def start_runtime():
            current = RuntimeConfig.from_file(path)
            instance = build_runtime(config=current, eye_display=MemoryEyeDisplay())
            instance._application_service.attach_lifecycle(
                LifecycleService(ConfigRepository(path), current)
            )
            proxy.target = instance._application_service
            instance.core.events.subscribe(
                PHYSICAL_OBSERVATION,
                lambda event: received.append(event.data["observation"]),
            )
            await instance.start()
            provider = instance._mqtt_providers[0]
            await eventually(lambda: provider.snapshot().available)
            return instance, provider

        async def candidates():
            response = await asyncio.to_thread(
                client.get, "/api/v1/mqtt/discovery/candidates"
            )
            assert response.status_code == 200
            return response.get_json()["candidates"]

        async def action(name, candidate):
            body = {
                "action": name,
                "provider_id": candidate["provider_id"],
                "candidate_id": candidate["candidate_id"],
                "revision": candidate["revision"],
            }
            if name == "approve":
                body["mapping"] = (
                    candidate["edit"]["mapping"]
                    if candidate.get("edit")
                    else candidate["mapping"]
                )
            response = await asyncio.to_thread(
                client.post, "/api/v1/mqtt/discovery/candidates", json=body
            )
            assert response.status_code == 200, response.get_data(as_text=True)
            return response.get_json()

        def broker_has(topic):
            return any(
                session.client_id == "phos-test"
                for session, _ in server._subscriptions.get(topic, [])
            )

        discovery_topic = "homeassistant/sensor/room/temperature/config"
        announcement = {
            "stat_t": "room/shared",
            "dev_cla": "temperature",
            "unit_of_meas": "°F",
            "uniq_id": "temperature-1",
            "dev": {"ids": ["device-1"]},
            "name": "Room",
        }
        payload = json.dumps(announcement)
        try:
            async with aiomqtt.Client("127.0.0.1", port=port) as producer:
                runtime, provider = await start_runtime()
                native_before = proxy.target.get_physical_context()["environment"][
                    "temperature_c"
                ]
                await producer.publish(discovery_topic, payload, retain=True)
                await eventually(lambda: len(provider.discovery_candidates()) == 1)
                candidate = (await candidates())[0]
                assert candidate["runtime_status"] == "pending_review"
                await producer.publish("room/shared", "77")
                await eventually(
                    lambda: any(o.source_id == "mqtt-room/shared" for o in received)
                )
                assert all("discovery-" not in o.source_id for o in received)
                result = await action("approve", candidate)
                # The live provider may finish the narrow subscription add
                # before the review response is returned.  Both states are
                # truthful; the restart and subsequent active checks below
                # verify the persisted lifecycle rather than response timing.
                assert result["activation"] in {"pending", "active"}
                assert RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0][
                    "discovery_approvals"
                ]
                await runtime.stop()
                runtime, provider = await start_runtime()
                await eventually(
                    lambda: (
                        provider.discovery_runtime_status(candidate["candidate_id"])
                        == "active"
                    )
                )
                await eventually(lambda: broker_has("room/shared"))
                before = len(received)
                await producer.publish("room/shared", "77")
                await eventually(lambda: len(received) >= before + 2)
                found = [o for o in received[before:] if "discovery-" in o.source_id]
                assert len(found) == 1
                observation = found[0]
                assert (
                    observation.provider_id == "mqtt-room"
                    and observation.device_id == "device-1"
                    and observation.entity_id == "temperature-1"
                )
                assert (
                    observation.source_id
                    == "mqtt-room/discovery-" + candidate["candidate_id"]
                )
                assert (
                    observation.values["quantity"] == "temperature_c"
                    and observation.values["value"] == 25
                )
                assert (
                    proxy.target.get_physical_context()["environment"]["temperature_c"]
                    == native_before
                )
                assert proxy.target.query_measurements("temperature_c")["samples"] == []
                await producer.publish(discovery_topic, payload, retain=True)
                await asyncio.sleep(0.05)
                assert (
                    len(
                        RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0][
                            "discovery_approvals"
                        ]
                    )
                    == 1
                )
                before = len(received)
                await producer.publish("room/shared", "80.6")
                await eventually(lambda: len(received) >= before + 2)
                assert (
                    len([o for o in received[before:] if "discovery-" in o.source_id])
                    == 1
                )
                await producer.publish(
                    discovery_topic,
                    json.dumps({**announcement, "name": "Renamed"}),
                    retain=True,
                )
                await eventually(
                    lambda: (
                        provider.discovery_candidates()
                        and provider.discovery_candidates()[0]["metadata"].get("name")
                        == "Renamed"
                    )
                )
                assert (
                    provider.discovery_runtime_status(candidate["candidate_id"])
                    == "active"
                )
                # Revoking a source that shares a topic must preserve the
                # manual source and its broker subscription.
                candidate = (await candidates())[0]
                assert (await action("revoke", candidate))["activation"] == "inactive"
                assert broker_has("room/shared")
                before = len(received)
                await producer.publish("room/shared", "60")
                await eventually(lambda: len(received) == before + 1)
                assert received[-1].source_id == "mqtt-room/shared"
                candidate = (await candidates())[0]
                await action("approve", candidate)
                await runtime.stop()
                runtime, provider = await start_runtime()
                await eventually(
                    lambda: (
                        provider.discovery_runtime_status(candidate["candidate_id"])
                        == "active"
                    )
                )
                handler = server._sessions["phos-test"][1]
                await handler.stop()
                await eventually(
                    lambda: provider.diagnostics()["reconnection_attempts"] >= 1
                )
                await eventually(
                    lambda: (
                        provider.discovery_runtime_status(candidate["candidate_id"])
                        == "active"
                    )
                )
                await producer.publish(
                    discovery_topic,
                    json.dumps({**announcement, "stat_t": "room/new"}),
                    retain=True,
                )
                await eventually(
                    lambda: (
                        provider.discovery_runtime_status(candidate["candidate_id"])
                        == "reapproval_required"
                    )
                )
                await eventually(
                    lambda: (
                        RuntimeConfig.from_file(path)
                        .to_dict()["mqtt"]["brokers"][0]["discovery_approvals"][0]
                        .get("invalidated")
                        is True
                    )
                )
                await eventually(lambda: provider.snapshot().available)
                before = len(received)
                await producer.publish("room/new", "80.6")
                await asyncio.sleep(0.1)
                assert len(received) == before
                await producer.publish(discovery_topic, payload, retain=True)
                await eventually(
                    lambda: (
                        provider.discovery_candidates()
                        and provider.discovery_candidates()[0]["mapping"]["topic"]
                        == "room/shared"
                    )
                )
                assert (
                    provider.discovery_runtime_status(candidate["candidate_id"])
                    == "reapproval_required"
                )
                await producer.publish(
                    discovery_topic,
                    json.dumps({**announcement, "stat_t": "room/new"}),
                    retain=True,
                )
                await eventually(
                    lambda: (
                        provider.discovery_candidates()
                        and provider.discovery_candidates()[0]["mapping"]["topic"]
                        == "room/new"
                    )
                )
                candidate = (await candidates())[0]
                await action("approve", candidate)
                # A retained physical state is replayed on activation but is
                # not accepted as a fresh measurement.
                await producer.publish("room/new", "80.6", retain=True)
                await runtime.stop()
                runtime, provider = await start_runtime()
                await eventually(
                    lambda: (
                        provider.discovery_runtime_status(candidate["candidate_id"])
                        == "active"
                    )
                )
                await eventually(
                    lambda: provider.diagnostics()["retained_withheld"] >= 1
                )
                before = len(received)
                await producer.publish("room/new", "80.6")
                await eventually(lambda: len(received) == before + 1)
                assert (
                    received[-1].source_id
                    == "mqtt-room/discovery-" + candidate["candidate_id"]
                )
                assert received[-1].values["value"] == pytest.approx(27)
                candidate = (await candidates())[0]
                result = await action("revoke", candidate)
                assert result["activation"] == "inactive"
                await eventually(lambda: not broker_has("room/new"))
                assert broker_has("room/shared") and broker_has("sensors/room")
                before = len(received)
                await producer.publish("room/new", "82.4")
                await producer.publish("room/shared", "60")
                await eventually(lambda: len(received) == before + 1)
                assert received[-1].source_id == "mqtt-room/shared"
        finally:
            if runtime is not None:
                await runtime.stop()
            await server.shutdown()

    asyncio.run(exercise())


def test_real_broker_discovery_removal_preserves_manual_and_other_component(tmp_path):
    """Synthetic individual and device announcements over a real broker."""
    import json
    from robot.config import ConfigRepository, RuntimeConfig
    from robot.lifecycle import LifecycleService
    from robot.mqtt_discovery import candidate_revision, parse_discovery
    from robot.runtime import build_runtime
    from robot.ui import MemoryEyeDisplay

    async def exercise():
        server = broker_module.Broker(
            {
                "listeners": {"default": {"type": "tcp", "bind": "127.0.0.1:0"}},
                "sys_interval": 0,
                "auth": {"allow-anonymous": True},
            }
        )
        await server.start()
        port = server._servers["default"].instance.sockets[0].getsockname()[1]
        individual_topic = "homeassistant/sensor/room/temperature/config"
        device_topic = "homeassistant/device/room/config"
        individual = {
            "stat_t": "room/individual",
            "dev_cla": "temperature",
            "unit_of_meas": "°C",
        }
        device = {
            "dev": {"ids": "room"},
            "o": {"name": "test"},
            "cmps": {
                "temperature": {
                    "p": "sensor",
                    "stat_t": "room/device_temp",
                    "dev_cla": "temperature",
                    "unit_of_meas": "°C",
                },
                "humidity": {
                    "p": "sensor",
                    "stat_t": "room/device_humidity",
                    "dev_cla": "humidity",
                    "unit_of_meas": "%",
                },
            },
        }
        individual_bytes, device_bytes = (
            json.dumps(individual).encode(),
            json.dumps(device).encode(),
        )
        items = list(
            parse_discovery(
                "mqtt-room", "homeassistant", individual_topic, individual_bytes
            )
        ) + list(
            parse_discovery("mqtt-room", "homeassistant", device_topic, device_bytes)
        )
        approvals = [
            {
                "candidate_id": c.candidate_id,
                "revision": candidate_revision(c),
                "config_topic": c.config_topic,
                "component_id": c.component_id,
                "display_name": None,
                "mapping": c.mapping,
            }
            for c in items
        ]
        settings = broker(
            port=port,
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=approvals,
        )
        config = RuntimeConfig(
            mqtt_enabled=True,
            mqtt_brokers=(settings,),
            startup_ready_sound_enabled=False,
        )
        path = tmp_path / "phos.yaml"
        config.save(path)
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
        runtime._application_service.attach_lifecycle(
            LifecycleService(ConfigRepository(path), config)
        )
        provider = runtime._mqtt_providers[0]
        received = []
        runtime.core.events.subscribe(
            PHYSICAL_OBSERVATION, lambda e: received.append(e.data["observation"])
        )
        try:
            async with aiomqtt.Client("127.0.0.1", port=port) as producer:
                await producer.publish(individual_topic, individual_bytes, retain=True)
                await producer.publish(device_topic, device_bytes, retain=True)
                await runtime.start()
                await eventually(
                    lambda: all(
                        provider.discovery_runtime_status(c.candidate_id) == "active"
                        for c in items
                    )
                )
                individual_candidate = items[0]
                temp = next(c for c in items if c.component_id == "temperature")
                humidity = next(c for c in items if c.component_id == "humidity")
                await producer.publish(individual_topic, b"", retain=True)
                await eventually(
                    lambda: (
                        provider.discovery_runtime_status(
                            individual_candidate.candidate_id
                        )
                        == "reapproval_required"
                    )
                )
                await eventually(lambda: provider.snapshot().available)
                await eventually(
                    lambda: (
                        provider.discovery_runtime_status(humidity.candidate_id)
                        == "active"
                    )
                )
                before = len(received)
                await producer.publish("room/individual", "23")
                await producer.publish("sensors/room", "24")
                await eventually(lambda: len(received) >= before + 1)
                assert not any(
                    o.source_id.endswith(individual_candidate.candidate_id)
                    for o in received[before:]
                )
                await producer.publish(individual_topic, individual_bytes, retain=True)
                await asyncio.sleep(0.1)
                assert (
                    provider.discovery_runtime_status(individual_candidate.candidate_id)
                    == "reapproval_required"
                )
                updated = {
                    **device,
                    "cmps": {
                        "temperature": {"p": "sensor"},
                        "humidity": device["cmps"]["humidity"],
                    },
                }
                await producer.publish(device_topic, json.dumps(updated), retain=True)
                await eventually(
                    lambda: (
                        provider.discovery_runtime_status(temp.candidate_id)
                        == "reapproval_required"
                    )
                )
                await eventually(lambda: provider.snapshot().available)
                await eventually(
                    lambda: (
                        provider.discovery_runtime_status(humidity.candidate_id)
                        == "active"
                    )
                )
                before = len(received)
                await producer.publish("room/device_temp", "24")
                await producer.publish("room/device_humidity", "50")
                await eventually(lambda: len(received) >= before + 1)
                assert received[-1].source_id.endswith(humidity.candidate_id)
                assert not any(
                    o.source_id.endswith(temp.candidate_id) for o in received[before:]
                )
                saved = RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0][
                    "discovery_approvals"
                ]
                assert {a["candidate_id"] for a in saved if a.get("invalidated")} == {
                    individual_candidate.candidate_id,
                    temp.candidate_id,
                }
        finally:
            await runtime.stop()
            await server.shutdown()

    asyncio.run(exercise())


def test_real_broker_loss_reports_reconnection_failure():
    async def exercise():
        server = broker_module.Broker(
            {
                "listeners": {"default": {"type": "tcp", "bind": "127.0.0.1:0"}},
                "sys_interval": 0,
                "auth": {"allow-anonymous": True},
            }
        )
        await server.start()
        port = server._servers["default"].instance.sockets[0].getsockname()[1]
        core = RobotCore()
        provider = MqttPhysicalProvider(
            core, broker(port=port), secrets_factory=lambda: None, base_dir=Path(".")
        )
        register_physical_provider(core, provider)
        try:
            await core.start()
            await eventually(lambda: provider.snapshot().available)
            await server.shutdown()
            await eventually(
                lambda: provider.diagnostics()["last_error"] == "connection_failed"
            )
            assert not provider.snapshot().available
        finally:
            await core.stop()

    asyncio.run(exercise())


def test_captured_esphome_announcement_web_approval_live_observation(tmp_path):
    """Real broker, captured announcement, structured Web approval and live ingress."""
    import re
    from robot.config import ConfigRepository, RuntimeConfig
    from robot.lifecycle import LifecycleService
    from robot.runtime import build_runtime
    from robot.ui import MemoryEyeDisplay
    from robot.web.app import create_app
    from tests.test_web import authorize, FormParser
    from robot.mcp.server import create_mcp_server
    from robot.services import AgentAccess, AgentApplicationService, AgentProfile

    async def exercise():
        server = broker_module.Broker({'listeners': {'default': {'type': 'tcp', 'bind': '127.0.0.1:0'}},
                                       'sys_interval': 0, 'auth': {'allow-anonymous': True}})
        await server.start()
        port = server._servers['default'].instance.sockets[0].getsockname()[1]
        config = RuntimeConfig(mqtt_enabled=True, mqtt_brokers=(broker(port=port, sources=[],
            discovery={'enabled': True, 'prefix': 'homeassistant'}),), startup_ready_sound_enabled=False)
        path = tmp_path / 'phos.yaml'; config.save(path)
        config = RuntimeConfig.from_file(path)
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
        runtime._application_service.attach_lifecycle(LifecycleService(ConfigRepository(path), config))
        app = create_app(path, application_service=runtime._application_service); app.testing = True
        observed = []
        runtime.core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: observed.append(event.data['observation']))
        topic = 'homeassistant/sensor/phos-esp32-test/phos_test_temperature/config'
        payload = Path('tests/fixtures/mqtt/esphome_temperature.json').read_bytes()
        await runtime.start()
        try:
            browser = await asyncio.to_thread(authorize, app)
            provider = runtime._mqtt_providers[0]
            mcp = create_mcp_server(AgentApplicationService(runtime._application_service, AgentAccess.for_profile(AgentProfile.STANDARD)))
            await eventually(lambda: provider.snapshot().available)
            native_before = runtime._application_service.get_physical_context()['environment']['temperature_c']
            async with aiomqtt.Client('127.0.0.1', port=port) as publisher:
                await publisher.publish(topic, payload, retain=True)
                await eventually(lambda: len(provider.discovery_candidates()) == 1)
                candidate = provider.discovery_candidates()[0]
                assert candidate['mapping'] is not None and candidate['diagnostic'] is None
                assert (await mcp.call_tool('phos_get_physical_context', {})).structured_content['external_observations'] == []
                page = await asyncio.to_thread(browser.get, '/configuration/mqtt_discovery')
                html = page.get_data(as_text=True)
                assert 'PHOS Test Temperature' in html and 'phos-lab/esp32/temperature' in html
                assert 'value="approve" disabled' not in html and 'MQTT mapping (JSON)' not in html
                markup = re.search(r'<form method="post"[^>]*data-discovery-form>.*?</form>', html, re.DOTALL)
                assert markup
                parser = FormParser(); parser.feed(markup.group(0))
                form = dict(parser.values, action='approve')
                response = await asyncio.to_thread(browser.post, '/configuration/mqtt-discovery/review', data=form, follow_redirects=True)
                assert response.status_code == 200 and 'Discovery source approved' in response.get_data(as_text=True)
                await eventually(lambda: provider.discovery_runtime_status(candidate['candidate_id']) == 'active')
                assert runtime._mqtt_providers == (provider,)
                saved = RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'][0]['discovery_approvals']
                assert len(saved) == 1 and saved[0]['mapping'] == candidate['mapping']
                await publisher.publish('phos-esp32-test/status', 'online')
                await publisher.publish('phos-lab/esp32/temperature', '21.0')
                await eventually(lambda: any(o.source_id.endswith(candidate['candidate_id']) and o.values.get('value') == 21.0 for o in observed))
                reading = next(o for o in observed if o.source_id.endswith(candidate['candidate_id']) and o.values.get('value') == 21.0)
                assert reading.values == {'quantity': 'temperature_c', 'value': 21.0, 'unit': 'c'}
                assert reading.device_id == '246f28829d70' and reading.entity_id == 'ESPsensorphos_test_temperature'
                direct_context = runtime._application_service.get_physical_context()
                mcp_result = await mcp.call_tool('phos_get_physical_context', {})
                external = mcp_result.structured_content['external_observations']
                assert direct_context['external_observations'], 'accepted observation was not retained by the runtime service'
                assert any(item['value'] == 21.0 and item['device_id'] == '246f28829d70' and item['entity_id'] == 'ESPsensorphos_test_temperature' for item in external), external
                assert runtime._application_service.get_physical_context()['environment']['temperature_c'] == native_before
                form['action'] = 'revoke'
                revoked = await asyncio.to_thread(browser.post, '/configuration/mqtt-discovery/review', data=form,
                                                   headers={'Accept': 'application/json'})
                assert revoked.status_code == 200
                await eventually(lambda: provider.discovery_runtime_status(candidate['candidate_id']) == 'revoked')
                assert (await mcp.call_tool('phos_get_physical_context', {})).structured_content['external_observations'] == []
                form['action'] = 'approve'
                form['config_revision'] = revoked.get_json()['config_revision']
                reapproved = await asyncio.to_thread(browser.post, '/configuration/mqtt-discovery/review', data=form,
                                                      headers={'Accept': 'application/json'})
                assert reapproved.status_code == 200
                await eventually(lambda: provider.discovery_runtime_status(candidate['candidate_id']) == 'active')
                # Reapproval is a new authorization lifecycle: it cannot reveal
                # the prior 21.0 sample until a new accepted measurement arrives.
                assert (await mcp.call_tool('phos_get_physical_context', {})).structured_content['external_observations'] == []
                # An explicitly confirmed edit follows the same saved revision
                # into approval and reconciles only this existing provider.
                form['action'] = 'save_approve'
                form['topic'] = 'phos-lab/esp32/temperature-adjusted'
                edited = await asyncio.to_thread(browser.post, '/configuration/mqtt-discovery/review', data=form,
                                                 headers={'Accept': 'application/json'})
                assert edited.status_code == 200, edited.get_data(as_text=True)
                saved = RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'][0]['discovery_approvals'][0]
                assert saved['revision'] == candidate['revision']
                assert saved['mapping']['topic'] == form['topic']
                await eventually(lambda: provider.discovery_runtime_status(candidate['candidate_id']) == 'active')
                await publisher.publish('phos-esp32-test/status', 'online')
                await publisher.publish(form['topic'], '22.0')
                await eventually(lambda: any(o.source_id.endswith(candidate['candidate_id']) and o.values.get('value') == 22.0 for o in observed))
                assert runtime._mqtt_providers == (provider,)
        finally:
            await runtime.stop()
            await server.shutdown()
    asyncio.run(exercise())
