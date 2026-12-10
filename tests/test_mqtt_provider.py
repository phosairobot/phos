import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from robot.config import ConfigurationError, RuntimeConfig, load_document
from robot.core import RobotCore
from robot.hardware.mqtt_provider import MqttPhysicalProvider
from robot.physical import (
    PHYSICAL_OBSERVATION,
    ClockTrust,
    ClockTrustPolicy,
    PhysicalConnection,
    register_physical_provider,
)
from robot.runtime import build_runtime
from robot.ui import MemoryEyeDisplay


def source(**changes):
    return {
        "id": "room",
        "topic": "sensors/room",
        "quantity": "temperature_c",
        "format": "scalar",
        "unit": "c",
        "stale_after_seconds": 30,
        **changes,
    }


def broker(**changes):
    return {
        "id": "mqtt-room",
        "host": "127.0.0.1",
        "port": 1883,
        "client_id": "phos-test",
        "username_ref": None,
        "password_ref": None,
        "protocol": "3.1.1",
        "tls": {"enabled": False, "ca_file": None},
        "keepalive": 60,
        "timeout_seconds": 1,
        "qos": 1,
        "retry_initial_seconds": 0.1,
        "retry_max_seconds": 0.2,
        "sources": [source()],
        **changes,
    }


async def eventually(condition):
    async def wait():
        while not condition():
            await asyncio.sleep(0.001)

    await asyncio.wait_for(wait(), 2)


class FakeClient:
    def __init__(self):
        self.queue = asyncio.Queue()
        self.subscriptions = []
        self.closed = False
        self.messages = self

    async def __aenter__(self):
        self.subscriptions.clear()
        return self

    async def __aexit__(self, *_args):
        self.closed = True

    async def subscribe(self, topic, *, qos):
        self.subscriptions.append((topic, qos))

    async def unsubscribe(self, topic):
        self.subscriptions = [
            entry for entry in self.subscriptions if entry[0] != topic
        ]

    def __aiter__(self):
        return self

    async def __anext__(self):
        value = await self.queue.get()
        if isinstance(value, Exception):
            raise value
        return value


def msg(topic, payload, *, retained=False):
    return SimpleNamespace(topic=topic, payload=payload, retain=retained)


def test_config_migrates_and_round_trips_existing_and_mqtt_settings(tmp_path):
    document = load_document()
    document.pop("mqtt")
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    assert config.mqtt_enabled is False and config.mqtt_brokers == ()
    document["mqtt"] = {"enabled": True, "brokers": [broker()]}
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    assert config.to_dict()["mqtt"] == document["mqtt"]
    saved = tmp_path / "phos.yaml"
    config.save(saved)
    assert RuntimeConfig.from_file(saved).to_dict()["mqtt"] == document["mqtt"]


def test_runtime_config_constructor_migrates_legacy_default(tmp_path, monkeypatch):
    import yaml
    import robot.config as config_module

    document = load_document()
    document.pop("mqtt")
    path = tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(document), encoding="utf-8")
    monkeypatch.setattr(config_module, "DEFAULT_CONFIG_PATH", path)
    result = RuntimeConfig()
    assert not result.mqtt_enabled and result.mqtt_brokers == ()


def test_mqtt_ca_paths_rebase_and_config_output_is_detached(tmp_path):
    document = load_document()
    document["mqtt"] = {
        "enabled": True,
        "brokers": [broker(tls={"enabled": True, "ca_file": "certs/ca.pem"})],
    }
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    detached = config.to_dict()
    detached["mqtt"]["brokers"][0]["tls"]["ca_file"] = "changed"
    assert config.to_dict()["mqtt"]["brokers"][0]["tls"]["ca_file"] == "certs/ca.pem"
    destination = tmp_path / "nested" / "phos.yaml"
    destination.parent.mkdir()
    config.save(destination)
    saved = RuntimeConfig.from_file(destination)
    assert (
        saved.resolve_path(Path(saved.mqtt_brokers[0]["tls"]["ca_file"]))
        == tmp_path / "certs/ca.pem"
    )


def test_existing_configuration_editor_round_trips_broker_objects(tmp_path):
    from robot.web.configuration import ConfigurationService

    path = tmp_path / "phos.yaml"
    document = load_document()
    document["mqtt"] = {"enabled": True, "brokers": [broker()]}
    RuntimeConfig.from_dict(document, base_dir=tmp_path).save(path)
    editor = ConfigurationService(path)
    before = editor.read()
    form = {
        "revision": editor.revision(before),
        "mqtt.enabled": "on",
        "mqtt.brokers": json.dumps(before["mqtt"]["brokers"]),
    }
    prepared = editor.prepare_form_update(form, area="mqtt")
    assert prepared.document["mqtt"] == before["mqtt"]


@pytest.mark.parametrize(
    "change",
    [
        {"id": "native-controller"},
        {"port": 70000},
        {"protocol": "bogus"},
        {"qos": 3},
        {"password_ref": "not-valid"},
        {"sources": [source(topic="sensors/#")]},
        {"sources": [source(quantity="co2_ppm", unit="ppb")]},
        {"sources": [source(quantity="unsupported")]},
        {"sources": [source(format="json")]},
        {
            "sources": [
                source(
                    quantity="presence",
                    unit=None,
                    format="mapped",
                    value_map={"bad": "moving"},
                )
            ]
        },
    ],
)
def test_invalid_mqtt_config_is_rejected_without_echoing_values(change, tmp_path):
    document = load_document()
    document["mqtt"] = {"enabled": True, "brokers": [broker(**change)]}
    with pytest.raises(ConfigurationError, match="mqtt: invalid"):
        RuntimeConfig.from_dict(document, base_dir=tmp_path)


def test_duplicate_client_id_on_one_broker_is_rejected(tmp_path):
    document = load_document()
    document["mqtt"] = {"enabled": True, "brokers": [broker(), broker(id="mqtt-other")]}
    with pytest.raises(ConfigurationError, match="mqtt: invalid"):
        RuntimeConfig.from_dict(document, base_dir=tmp_path)


def test_optional_disabled_runtime_has_no_mqtt_dependency_or_tasks(monkeypatch):
    import builtins

    original = builtins.__import__

    def reject(name, *args, **kwargs):
        if name == "aiomqtt":
            raise AssertionError("disabled integration imported MQTT")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", reject)

    async def exercise():
        runtime = build_runtime(
            config=RuntimeConfig(mqtt_enabled=False, startup_ready_sound_enabled=False),
            eye_display=MemoryEyeDisplay(),
        )
        assert all(
            not behavior.name.startswith("physical-provider:mqtt")
            for behavior in runtime.core.behaviors._behaviors
        )
        await runtime.start()
        await runtime.stop()
        assert runtime.core.tasks.active_count == 0

    asyncio.run(exercise())


def test_connection_lifecycle_retained_availability_and_reconnect():
    async def exercise():
        core, seen, clients = RobotCore(), [], []
        settings = broker(
            sources=[
                source(
                    availability_topic="status/room",
                    available_payload="online",
                    unavailable_payload="offline",
                    expected_interval_seconds=10,
                )
            ]
        )

        def factory(_settings):
            client = FakeClient()
            clients.append(client)
            return client

        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=Path("."),
            client_factory=factory,
            jitter=lambda _a, _b: 1,
        )
        register_physical_provider(core, provider)
        core.events.subscribe(
            PHYSICAL_OBSERVATION, lambda event: seen.append(event.data["observation"])
        )
        await core.start()
        await eventually(lambda: provider.snapshot().available)
        assert clients[0].subscriptions == [("sensors/room", 1), ("status/room", 1)]
        await clients[0].queue.put(msg("sensors/room", b"20", retained=True))
        await clients[0].queue.put(msg("status/room", b"online", retained=True))
        await eventually(lambda: provider.diagnostics()["retained_withheld"] == 1)
        assert not seen and provider.diagnostics()["sources"]["room"] == "unknown"
        assert provider.snapshot().sources[0].available is None
        await clients[0].queue.put(msg("sensors/room", b"20"))
        await clients[0].queue.put(msg("sensors/room", b"20"))
        await eventually(lambda: len(seen) == 2)
        assert seen[0].source_id == "mqtt-room/room" and seen[0].upstream_id is None
        await clients[0].queue.put(msg("status/room", b"offline"))
        await eventually(lambda: len(seen) == 3)
        assert (
            seen[-1].values["value"] is None and seen[-1].status.value == "unavailable"
        )
        await clients[0].queue.put(OSError("test disconnect"))
        await eventually(lambda: len(clients) == 2 and provider.snapshot().available)
        assert (
            clients[0].closed and clients[1].subscriptions == clients[0].subscriptions
        )
        assert provider.diagnostics()["sources"]["room"] == "unknown"
        await clients[1].queue.put(msg("sensors/room", b"19", retained=True))
        await eventually(lambda: provider.diagnostics()["retained_withheld"] == 2)
        assert len(seen) == 4 and seen[-1].status.value == "unavailable"
        await core.stop()
        assert (
            clients[1].closed
            and provider.snapshot().connection is PhysicalConnection.DISCONNECTED
        )
        assert core.tasks.active_count == 0

    asyncio.run(exercise())


def test_multiple_sources_boolean_payload_and_stale_state():
    async def exercise():
        core, seen, clients, now = RobotCore(), [], [], [10.0]
        settings = broker(
            sources=[
                source(id="kitchen"),
                source(id="unknown", topic="other"),
                source(
                    id="contact",
                    topic="contact",
                    quantity="contact",
                    unit=None,
                    format="json",
                    field="open",
                    value_map={"true": "open", "false": "closed"},
                ),
            ]
        )

        def factory(_):
            client = FakeClient()
            clients.append(client)
            return client

        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=Path("."),
            client_factory=factory,
            clock=lambda: now[0],
        )
        register_physical_provider(core, provider)
        core.events.subscribe(
            PHYSICAL_OBSERVATION, lambda event: seen.append(event.data["observation"])
        )
        await core.start()
        await eventually(lambda: bool(clients) and provider.snapshot().available)
        await clients[0].queue.put(msg("sensors/room", b"20"))
        await clients[0].queue.put(msg("other", b"20"))
        await clients[0].queue.put(msg("contact", b'{"open":true}'))
        await eventually(lambda: len(seen) == 3)
        assert [item.source_id for item in seen] == [
            "mqtt-room/kitchen",
            "mqtt-room/unknown",
            "mqtt-room/contact",
        ]
        assert (
            seen[0].zone is None
            and seen[1].zone is None
            and seen[2].values["value"] == "open"
        )
        now[0] += 31
        assert provider.diagnostics()["sources"] == {
            "kitchen": "stale",
            "unknown": "stale",
            "contact": "stale",
        }
        await core.stop()

    asyncio.run(exercise())


def test_upstream_identity_and_untrusted_timestamp_on_reconnection():
    async def exercise():
        core, received, clients = RobotCore(), [], []
        settings = broker(
            sources=[
                source(
                    format="json",
                    field="temp",
                    upstream_id_field="id",
                    timestamp_field="time",
                    clock_domain="sensor-clock",
                )
            ]
        )

        def factory(_):
            client = FakeClient()
            clients.append(client)
            return client

        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=Path("."),
            client_factory=factory,
            jitter=lambda _a, _b: 1,
        )
        behavior = register_physical_provider(core, provider)
        core.events.subscribe(
            PHYSICAL_OBSERVATION, lambda event: received.append(event.data)
        )
        await core.start()
        await eventually(lambda: bool(clients) and provider.snapshot().available)
        payload = b'{"temp":22,"id":"unique","time":"2026-01-01T00:00:00Z"}'
        await clients[0].queue.put(msg("sensors/room", payload))
        await eventually(lambda: len(received) == 1)
        assert received[0]["clock_trust"] is ClockTrust.UNTRUSTED
        await clients[0].queue.put(OSError("lost"))
        await eventually(lambda: len(clients) == 2 and provider.snapshot().available)
        await clients[1].queue.put(msg("sensors/room", payload))
        await eventually(lambda: provider.diagnostics()["rejected"] >= 1)
        assert (
            sum(item["observation"].status.value == "available" for item in received)
            == 1
        )
        assert len(behavior._seen) == 1
        await core.stop()

    asyncio.run(exercise())


def test_trusted_timestamp_order_and_conflicting_upstream_id():
    async def exercise():
        core, received, clients = RobotCore(), [], []
        settings = broker(
            sources=[
                source(
                    format="json",
                    field="temp",
                    upstream_id_field="id",
                    timestamp_field="time",
                    clock_domain="sensor-clock",
                )
            ]
        )

        def factory(_):
            client = FakeClient()
            clients.append(client)
            return client

        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=Path("."),
            client_factory=factory,
        )
        behavior = register_physical_provider(
            core,
            provider,
            clock_policy=ClockTrustPolicy(("sensor-clock",), max_skew_seconds=600),
        )
        behavior._utc_now = lambda: datetime(2026, 1, 1, tzinfo=timezone.utc)
        core.events.subscribe(
            PHYSICAL_OBSERVATION, lambda event: received.append(event.data)
        )
        await core.start()
        await eventually(lambda: bool(clients) and provider.snapshot().available)
        for payload in (
            b'{"temp":22,"id":"one","time":"2026-01-01T00:00:02Z"}',
            b'{"temp":23,"id":"one","time":"2026-01-01T00:00:02Z"}',
            b'{"temp":21,"id":"two","time":"2026-01-01T00:00:01Z"}',
        ):
            await clients[0].queue.put(msg("sensors/room", payload))
        await eventually(lambda: provider.diagnostics()["rejected"] == 2)
        assert provider.diagnostics()["accepted"] == 1
        assert (
            len(received) == 1 and received[0]["clock_trust"] is ClockTrust.CONDITIONAL
        )
        assert behavior.diagnostics()[-1]["reason"] == "upstream_id_reused"
        await core.stop()

    asyncio.run(exercise())


def test_missing_optional_identity_and_timestamp_are_unknown():
    async def exercise():
        core, received, clients = RobotCore(), [], []
        settings = broker(
            sources=[
                source(
                    format="json",
                    field="temp",
                    upstream_id_field="id",
                    timestamp_field="time",
                    clock_domain="sensor-clock",
                )
            ]
        )

        def factory(_):
            client = FakeClient()
            clients.append(client)
            return client

        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=Path("."),
            client_factory=factory,
        )
        register_physical_provider(core, provider)
        core.events.subscribe(
            PHYSICAL_OBSERVATION,
            lambda event: received.append(event.data["observation"]),
        )
        await core.start()
        await eventually(lambda: bool(clients) and provider.snapshot().available)
        await clients[0].queue.put(msg("sensors/room", b'{"temp":22}'))
        await eventually(lambda: bool(received))
        assert received[0].observed_at is None and received[0].upstream_id is None
        assert "no_upstream_identity" in received[0].limitations
        await core.stop()

    asyncio.run(exercise())


def test_tls_failure_is_bounded_and_provider_stays_isolated():
    import ssl

    async def exercise():
        core = RobotCore()

        class InvalidTls(FakeClient):
            async def __aenter__(self):
                raise ssl.SSLCertVerificationError("untrusted test certificate")

        provider = MqttPhysicalProvider(
            core,
            broker(),
            secrets_factory=lambda: None,
            base_dir=Path("."),
            client_factory=lambda _settings: InvalidTls(),
        )
        register_physical_provider(core, provider)
        await core.start()
        await eventually(lambda: provider.diagnostics()["last_error"] == "tls_failed")
        assert core.is_running and "certificate" not in repr(provider.diagnostics())
        await core.stop()

    asyncio.run(exercise())


def test_bounded_payload_json_mappings_and_canonical_rejections():
    async def exercise():
        core, received, clients = RobotCore(), [], []
        settings = broker(
            sources=[
                source(format="json", field="reading.temp", upstream_id_field="id"),
                source(
                    id="motion",
                    topic="motion",
                    quantity="motion",
                    unit=None,
                    format="mapped",
                    value_map={"ON": "moving", "OFF": "stationary"},
                ),
            ]
        )

        def factory(_):
            client = FakeClient()
            clients.append(client)
            return client

        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=Path("."),
            client_factory=factory,
        )
        behavior = register_physical_provider(core, provider)
        core.events.subscribe(
            PHYSICAL_OBSERVATION,
            lambda event: received.append(event.data["observation"]),
        )
        await core.start()
        await eventually(lambda: bool(clients) and provider.snapshot().available)
        for payload in (
            b"\xff",
            b"{",
            b"{}",
            b"x" * 4097,
            b'{"reading":{"temp":true}}',
            b'{"reading":{"temp":"NaN"}}',
        ):
            await clients[0].queue.put(msg("sensors/room", payload))
        good = json.dumps({"reading": {"temp": 23}, "id": "one"}).encode()
        await clients[0].queue.put(msg("sensors/room", good))
        await clients[0].queue.put(msg("sensors/room", good))
        await clients[0].queue.put(msg("motion", b"ON"))
        await eventually(
            lambda: len(received) == 2 and provider.diagnostics()["rejected"] == 7
        )
        # Six malformed/invalid payloads plus one canonical duplicate are
        # rejected.  Duplicates do not reach the event bus as evidence.
        assert provider.diagnostics()["accepted"] == 2
        assert (
            received[0].values["value"] == 23
            and received[1].values["value"] == "moving"
        )
        assert len(behavior._seen) == 1
        await core.stop()

    asyncio.run(exercise())


def test_esphome_announcement_subscription_is_opt_in_and_fenced():
    async def exercise():
        core, clients, announcements = RobotCore(), [], []
        settings = broker(sources=[], discovery={"enabled": False, "prefix": "homeassistant", "esphome_announcements": True})
        provider = MqttPhysicalProvider(core, settings, secrets_factory=lambda: None, base_dir=Path("."),
                                        client_factory=lambda _: clients.append(FakeClient()) or clients[-1])
        provider.set_esphome_announcement_handler(lambda *item: announcements.append(item))
        register_physical_provider(core, provider); await core.start()
        await eventually(lambda: clients and ("esphome/discover/+", 1) in clients[0].subscriptions)
        payload = b'{"host":"192.0.2.9","port":6053,"name":"Node"}'
        await clients[0].queue.put(msg("esphome/discover/node", payload, retained=True))
        await eventually(lambda: len(announcements) == 1)
        provider.retire()
        await clients[0].queue.put(msg("esphome/discover/node", payload))
        await asyncio.sleep(.01)
        assert len(announcements) == 1
        await core.stop()
    asyncio.run(exercise())


def test_missing_dependency_does_not_fail_core(monkeypatch):
    import builtins

    original = builtins.__import__

    def unavailable(name, *args, **kwargs):
        if name == "aiomqtt":
            raise ImportError("not installed")
        return original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", unavailable)

    async def exercise():
        core = RobotCore()
        provider = MqttPhysicalProvider(
            core, broker(), secrets_factory=lambda: None, base_dir=Path(".")
        )
        register_physical_provider(core, provider)
        await core.start()
        await eventually(
            lambda: provider.diagnostics()["last_error"] == "missing_dependency"
        )
        assert core.is_running
        await core.stop()

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "failure", [OSError("broker unavailable"), PermissionError("authentication failed")]
)
def test_connection_failures_are_isolated_and_do_not_leak_error_details(failure):
    async def exercise():
        core = RobotCore()

        class FailureClient(FakeClient):
            async def __aenter__(self):
                raise failure

        provider = MqttPhysicalProvider(
            core,
            broker(),
            secrets_factory=lambda: None,
            base_dir=Path("."),
            client_factory=lambda _settings: FailureClient(),
        )
        register_physical_provider(core, provider)
        await core.start()
        await eventually(
            lambda: provider.diagnostics()["last_error"] == "connection_failed"
        )
        assert core.is_running and str(failure) not in repr(provider.diagnostics())
        await asyncio.wait_for(core.stop(), 1)
        assert core.tasks.active_count == 0

    asyncio.run(exercise())


def test_refused_subscription_is_not_reported_as_connected():
    async def exercise():
        core = RobotCore()

        class RefusingClient(FakeClient):
            async def subscribe(self, topic, *, qos):
                return (128,)

        provider = MqttPhysicalProvider(
            core,
            broker(),
            secrets_factory=lambda: None,
            base_dir=Path("."),
            client_factory=lambda _settings: RefusingClient(),
        )
        register_physical_provider(core, provider)
        await core.start()
        await eventually(
            lambda: provider.diagnostics()["last_error"] == "subscription_rejected"
        )
        assert (
            not provider.snapshot().available
            and provider.diagnostics()["active_subscription_count"] == 0
        )
        await core.stop()

    asyncio.run(exercise())


def test_tls_uses_verified_context_and_secrets_service(monkeypatch):
    import sys
    import ssl

    captured = {}

    class FakeSecrets:
        def get_secret(self, _name):
            return "credential-value"

    class FakeApi:
        ProtocolVersion = SimpleNamespace(V5=5, V311=4)

        @staticmethod
        def Client(*args, **kwargs):
            captured.update(kwargs)
            return object()

    monkeypatch.setitem(sys.modules, "aiomqtt", FakeApi)
    settings = broker(
        username_ref="mqtt.username",
        password_ref="mqtt.password",
        tls={"enabled": True, "ca_file": None},
    )
    provider = MqttPhysicalProvider(
        RobotCore(), settings, secrets_factory=FakeSecrets, base_dir=Path(".")
    )
    asyncio.run(provider._client())
    assert captured["tls_context"].verify_mode == ssl.CERT_REQUIRED
    assert captured["tls_context"].check_hostname is True
    assert (
        "tls_insecure" not in captured and provider.diagnostics()["last_error"] is None
    )


def test_runtime_native_and_external_same_metric_stay_separate(monkeypatch):
    import robot.hardware.mqtt_provider as mqtt_module

    async def exercise():
        client = FakeClient()

        async def make_client(_self):
            return client

        monkeypatch.setattr(mqtt_module.MqttPhysicalProvider, "_client", make_client)
        config = RuntimeConfig(
            mqtt_enabled=True,
            mqtt_brokers=(broker(),),
            startup_ready_sound_enabled=False,
        )
        document = config.to_dict()
        document['physical_context']['locations'] = [{'id': 'study', 'name': 'Study'}]
        document['physical_context']['source_locations'] = [
            {'provider_id': 'mqtt-room', 'source_key': 'room', 'location_id': 'study'}]
        config = RuntimeConfig.from_dict(document, base_dir=Path('config'))
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
        application = runtime._application_service
        events = []
        runtime.core.events.subscribe(
            PHYSICAL_OBSERVATION, lambda event: events.append(event.data["observation"])
        )
        await runtime.start()
        try:
            original = application.get_physical_context()["environment"][
                "temperature_c"
            ]
            await eventually(lambda: bool(client.subscriptions))
            await client.queue.put(msg("sensors/room", b"23"))
            await eventually(lambda: bool(events))
            assert events[0].source_id == "mqtt-room/room"
            assert (
                application.get_physical_context()["environment"]["temperature_c"]
                == original
            )
            context = application.get_physical_context()
            mqtt = next(item for item in context['external_observations'] if item['source_id'] == 'mqtt-room/room')
            assert mqtt['location'] == {'id': 'study', 'name': 'Study'} and mqtt['zone'] is None
            assert context['locations'] == [{'id': 'study', 'name': 'Study'}]
            assert any(item['source_key'] == 'room' and item['location']['id'] == 'study'
                       for item in context['physical_sources'])
            assert application.query_measurements("temperature_c")["samples"] == []
        finally:
            await runtime.stop()
        assert client.closed and runtime.core.tasks.active_count == 0

    asyncio.run(exercise())


def test_discovery_inactive_candidates_reconnect_and_removal():
    async def exercise():
        core, seen, clients = RobotCore(), [], []
        settings = broker(
            sources=[], discovery={"enabled": True, "prefix": "homeassistant"}
        )
        RuntimeConfig(mqtt_enabled=True, mqtt_brokers=(settings,)).validate()
        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=lambda _: clients.append(FakeClient()) or clients[-1],
        )
        register_physical_provider(core, provider)
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda e: seen.append(e))
        await core.start()
        try:
            await eventually(lambda: bool(clients and clients[-1].subscriptions))
            client = clients[-1]
            assert ("homeassistant/sensor/+/config", 1) in client.subscriptions
            topic = "homeassistant/sensor/room/temp/config"
            payload = json.dumps(
                {"stat_t": "room/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
            ).encode()
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(lambda: len(provider.discovery_candidates()) == 1)
            await client.queue.put(msg(topic, payload, retained=True))
            await client.queue.put(msg("room/temp", b"22"))
            await asyncio.sleep(0.02)
            assert len(provider.discovery_candidates()) == 1
            assert not seen and ("room/temp", 1) not in client.subscriptions
            await client.queue.put(OSError())
            await eventually(
                lambda: len(clients) > 1 and bool(clients[-1].subscriptions)
            )
            await clients[-1].queue.put(msg(topic, b"", retained=True))
            await eventually(lambda: not provider.discovery_candidates())
        finally:
            await core.stop()
        assert core.tasks.active_count == 0

    asyncio.run(exercise())


def test_discovery_review_persistence_and_revision(tmp_path, monkeypatch):
    import copy
    from types import SimpleNamespace
    from robot.config import ConfigRepository
    from robot.services import ApplicationError

    settings = broker(
        sources=[], discovery={"enabled": True, "prefix": "homeassistant"}
    )
    config = RuntimeConfig(
        mqtt_enabled=True, mqtt_brokers=(settings,), startup_ready_sound_enabled=False
    )
    document = config.to_dict()
    document['physical_context']['locations'] = [{'id': 'kitchen', 'name': 'Kitchen'}]
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    path = tmp_path / "phos.yaml"
    config.save(path)
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    provider = runtime._mqtt_providers[0]
    service = runtime._application_service
    service._lifecycle = SimpleNamespace(
        config_repository=ConfigRepository(path), path=path
    )
    topic = "homeassistant/sensor/room/temp/config"
    payload = {"stat_t": "room/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
    provider._discovery_message(topic, json.dumps(payload).encode())
    candidate = service.mqtt_discovery_candidates()[0]
    base = {
        "provider_id": settings["id"],
        "candidate_id": candidate["candidate_id"],
        "revision": candidate["revision"],
    }
    mapping = copy.deepcopy(candidate["mapping"])
    mapping['stale_after_seconds'] = 90
    legacy = {**mapping, "zone": "kitchen"}
    with pytest.raises(ApplicationError):
        service.mqtt_discovery_action(
            {
                **base,
                "action": "edit",
                "edit": {
                    "mapping": legacy,
                    "display_name": "Kitchen",
                },
            }
        )
    assert (
        service.mqtt_discovery_action(
            {
                **base,
                "action": "edit",
                "edit": {"mapping": mapping, "display_name": "Kitchen"},
            }
        )["status"]
        == "edited"
    )
    with pytest.raises(ApplicationError) as stale:
        service.mqtt_discovery_action(
            {**base, "action": "approve", "mapping": candidate["mapping"]}
        )
    assert stale.value.code == "stale_review"
    with pytest.raises(ApplicationError, match='configured location'):
        service.mqtt_discovery_action({**base, 'action': 'approve', 'mapping': mapping,
                                       'location_id': 'missing'})
    assert RuntimeConfig.from_file(path).to_dict()['mqtt']['brokers'][0].get('discovery_approvals', []) == []
    approved = service.mqtt_discovery_action(
        {**base, "action": "approve", "mapping": mapping, "location_id": "kitchen"}
    )
    assert approved == {"status": "approved", "activation": "pending"}
    assert (
        service.mqtt_discovery_action({**base, "action": "approve", "mapping": mapping})
        == approved
    )
    saved = RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0]
    assert (
        saved["sources"] == [] and saved["discovery_approvals"][0]["mapping"] == mapping
    )
    assert not provider._sources
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations'] == [
        {'provider_id': settings['id'], 'source_key': mapping['id'], 'location_id': 'kitchen'}]
    from robot.web.configuration import ConfigurationService
    current_document = RuntimeConfig.from_file(path).to_dict()
    change_location = {**base, 'action': 'location', 'location_id': '',
                       'config_revision': ConfigurationService.revision(current_document)}
    assert service.mqtt_discovery_action(change_location)['status'] == 'location_saved'
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations'] == []
    with pytest.raises(ApplicationError, match='Configuration changed'):
        service.mqtt_discovery_action(change_location)
    current_document = RuntimeConfig.from_file(path).to_dict()
    with pytest.raises(ApplicationError, match='configured location'):
        service.mqtt_discovery_action({**change_location,
            'config_revision': ConfigurationService.revision(current_document), 'location_id': 'missing'})
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations'] == []
    assert service.mqtt_discovery_action({**change_location,
        'config_revision': ConfigurationService.revision(current_document), 'location_id': 'kitchen'})['status'] == 'location_saved'
    restarted = build_runtime(
        config=RuntimeConfig.from_file(path), eye_display=MemoryEyeDisplay()
    )
    restarted._application_service._lifecycle = SimpleNamespace(
        config_repository=ConfigRepository(path), path=path
    )
    assert not restarted._mqtt_providers[0]._sources
    assert (
        restarted._application_service.mqtt_discovery_candidates()[0]["approval"][
            "mapping"
        ]
        == mapping
    )
    provider._discovery_message(
        topic, json.dumps({**payload, "stat_t": "other/temp"}).encode()
    )
    with pytest.raises(ApplicationError) as changed:
        service.mqtt_discovery_action({**base, "action": "approve", "mapping": mapping})
    assert changed.value.code == "stale_revision"
    updated = service.mqtt_discovery_candidates()[0]
    assert (
        service.mqtt_discovery_action(
            {**base, "revision": updated["revision"], "action": "revoke"}
        )["status"]
        == "revoked"
    )
    assert not RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0][
        "discovery_approvals"
    ]
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations'][0]['location_id'] == 'kitchen'
    assert (
        service.mqtt_discovery_action(
            {**base, "revision": updated["revision"], "action": "reject"}
        )["status"]
        == "rejected"
    )
    assert service.mqtt_discovery_candidates()[0]["rejected"]
    repository = service._lifecycle.config_repository
    original_save = repository.save
    monkeypatch.setattr(repository, 'save', lambda *_: (_ for _ in ()).throw(OSError('disk unavailable')))
    with pytest.raises(ApplicationError, match='could not be cleared'):
        service.mqtt_discovery_action({**base, 'revision': updated['revision'], 'action': 'delete'})
    assert service.mqtt_discovery_candidates()[0]['rejected']
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations'][0]['location_id'] == 'kitchen'
    monkeypatch.setattr(repository, 'save', original_save)
    assert service.mqtt_discovery_action({**base, 'revision': updated['revision'], 'action': 'delete'})['status'] == 'deleted'
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations'] == []
    provider._discovery_message(topic, json.dumps(payload).encode())
    recreated = service.mqtt_discovery_candidates()[0]
    service.mqtt_discovery_action({'provider_id': settings['id'], 'candidate_id': recreated['candidate_id'],
        'revision': recreated['revision'], 'action': 'approve', 'mapping': recreated['mapping']})
    assert RuntimeConfig.from_file(path).to_dict()['physical_context']['source_locations'] == []


def test_discovery_approval_conflict_and_failed_write(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from robot.config import ConfigRepository
    from robot.services import ApplicationError

    settings = broker(discovery={"enabled": True, "prefix": "homeassistant"})
    config = RuntimeConfig(mqtt_enabled=True, mqtt_brokers=(settings,))
    path = tmp_path / "phos.yaml"
    config.save(path)
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    provider, service = runtime._mqtt_providers[0], runtime._application_service
    repository = ConfigRepository(path)
    service._lifecycle = SimpleNamespace(config_repository=repository, path=path)
    payload = {"stat_t": "sensors/room", "dev_cla": "temperature", "unit_of_meas": "°C"}
    provider._discovery_message(
        "homeassistant/sensor/room/temp/config", json.dumps(payload).encode()
    )
    candidate = service.mqtt_discovery_candidates()[0]
    request = {
        "provider_id": settings["id"],
        "candidate_id": candidate["candidate_id"],
        "revision": candidate["revision"],
        "action": "approve",
        "mapping": candidate["mapping"],
    }
    with pytest.raises(ApplicationError) as conflict:
        service.mqtt_discovery_action(request)
    assert conflict.value.code == "mapping_conflict"
    provider._discovery_message(
        "homeassistant/sensor/room/temp/config",
        json.dumps({**payload, "stat_t": "other"}).encode(),
    )
    candidate = service.mqtt_discovery_candidates()[0]
    request.update(revision=candidate["revision"], mapping=candidate["mapping"])
    monkeypatch.setattr(
        repository, "save", lambda _: (_ for _ in ()).throw(OSError("failed"))
    )
    with pytest.raises(ApplicationError):
        service.mqtt_discovery_action(request)
    assert (
        not RuntimeConfig.from_file(path)
        .to_dict()["mqtt"]["brokers"][0]
        .get("discovery_approvals")
    )


def test_discovery_approval_serializes_announcement_with_persistence(
    tmp_path, monkeypatch
):
    import threading
    from types import SimpleNamespace
    from robot.config import ConfigRepository

    settings = broker(
        sources=[], discovery={"enabled": True, "prefix": "homeassistant"}
    )
    config = RuntimeConfig(mqtt_enabled=True, mqtt_brokers=(settings,))
    path = tmp_path / "phos.yaml"
    config.save(path)
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    provider, service = runtime._mqtt_providers[0], runtime._application_service
    repository = ConfigRepository(path)
    service._lifecycle = SimpleNamespace(config_repository=repository, path=path)
    topic = "homeassistant/sensor/room/temp/config"
    payload = {"stat_t": "room/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
    provider._discovery_message(topic, json.dumps(payload).encode())
    candidate = service.mqtt_discovery_candidates()[0]
    request = {
        "provider_id": settings["id"],
        "candidate_id": candidate["candidate_id"],
        "revision": candidate["revision"],
        "action": "approve",
        "mapping": candidate["mapping"],
    }
    entered, release, updated = threading.Event(), threading.Event(), threading.Event()
    save = repository.save

    def slow_save(value):
        entered.set()
        assert release.wait(3)
        save(value)

    monkeypatch.setattr(repository, "save", slow_save)
    result = []
    worker = threading.Thread(
        target=lambda: result.append(service.mqtt_discovery_action(request))
    )
    worker.start()
    assert entered.wait(3)

    def announce():
        provider._discovery_message(
            topic, json.dumps({**payload, "stat_t": "other"}).encode()
        )
        updated.set()

    other = threading.Thread(target=announce)
    other.start()
    assert not updated.wait(0.05)
    release.set()
    worker.join(3)
    other.join(3)
    assert not worker.is_alive() and not other.is_alive() and updated.is_set()
    assert result[0]["status"] == "approved"
    assert (
        RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0][
            "discovery_approvals"
        ][0]["mapping"]["topic"]
        == "room/temp"
    )
    assert service.mqtt_discovery_candidates()[0]["mapping"]["topic"] == "other"


def test_ambiguous_candidate_can_be_corrected_with_valid_manual_mapping(tmp_path):
    from types import SimpleNamespace
    from robot.config import ConfigRepository
    from robot.services import ApplicationError

    settings = broker(
        sources=[], discovery={"enabled": True, "prefix": "homeassistant"}
    )
    config = RuntimeConfig(mqtt_enabled=True, mqtt_brokers=(settings,))
    path = tmp_path / "phos.yaml"
    config.save(path)
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    service, provider = runtime._application_service, runtime._mqtt_providers[0]
    service._lifecycle = SimpleNamespace(
        config_repository=ConfigRepository(path), path=path
    )
    provider._discovery_message(
        "homeassistant/sensor/room/co2/config",
        json.dumps(
            {"stat_t": "room/co2", "dev_cla": "carbon_dioxide", "unit_of_meas": "ppm"}
        ).encode(),
    )
    candidate = service.mqtt_discovery_candidates()[0]
    base = {
        "provider_id": settings["id"],
        "candidate_id": candidate["candidate_id"],
        "revision": candidate["revision"],
    }
    assert candidate["mapping"] is None
    with pytest.raises(ApplicationError):
        service.mqtt_discovery_action({**base, "action": "approve", "mapping": None})
    mapping = {
        "id": "discovery-" + candidate["candidate_id"],
        "topic": "room/co2",
        "quantity": "eco2_ppm",
        "format": "scalar",
        "unit": "ppm",
        "stale_after_seconds": 120,
    }
    service.mqtt_discovery_action(
        {
            **base,
            "action": "edit",
            "edit": {"mapping": mapping, "display_name": "Estimated CO2"},
        }
    )
    assert (
        service.mqtt_discovery_action(
            {**base, "action": "approve", "mapping": mapping}
        )["activation"]
        == "pending"
    )
    assert (
        RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0][
            "discovery_approvals"
        ][0]["mapping"]["quantity"]
        == "eco2_ppm"
    )


def test_changed_ambiguous_announcement_invalidates_manual_review(tmp_path):
    from types import SimpleNamespace
    from robot.config import ConfigRepository
    from robot.services import ApplicationError

    settings = broker(
        sources=[], discovery={"enabled": True, "prefix": "homeassistant"}
    )
    config = RuntimeConfig(mqtt_enabled=True, mqtt_brokers=(settings,))
    path = tmp_path / "phos.yaml"
    config.save(path)
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    service, provider = runtime._application_service, runtime._mqtt_providers[0]
    service._lifecycle = SimpleNamespace(
        config_repository=ConfigRepository(path), path=path
    )
    topic = "homeassistant/sensor/room/co2/config"
    payload = {"stat_t": "room/co2", "dev_cla": "carbon_dioxide", "unit_of_meas": "ppm"}
    provider._discovery_message(topic, json.dumps(payload).encode())
    candidate = service.mqtt_discovery_candidates()[0]
    base = {
        "provider_id": settings["id"],
        "candidate_id": candidate["candidate_id"],
        "revision": candidate["revision"],
    }
    mapping = {
        "id": "discovery-" + candidate["candidate_id"],
        "topic": "room/co2",
        "quantity": "eco2_ppm",
        "format": "scalar",
        "unit": "ppm",
        "stale_after_seconds": 120,
    }
    service.mqtt_discovery_action(
        {**base, "action": "edit", "edit": {"mapping": mapping, "display_name": "CO2"}}
    )
    provider._discovery_message(
        topic, json.dumps({**payload, "stat_t": "other/co2"}).encode()
    )
    with pytest.raises(ApplicationError) as error:
        service.mqtt_discovery_action({**base, "action": "approve", "mapping": mapping})
    assert error.value.code == "stale_revision"
    assert service.mqtt_discovery_candidates()[0]["edit"] is None


def test_approved_discovery_activates_and_suspends_on_change():
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        announcement = {
            "stat_t": "room/temp",
            "dev_cla": "temperature",
            "unit_of_meas": "°C",
        }
        payload = json.dumps(announcement).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            sources=[source()],
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
        )
        core, seen, clients = RobotCore(), [], []
        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=lambda _: clients.append(FakeClient()) or clients[-1],
        )
        provider.set_invalidation_handler(lambda *_: None)
        register_physical_provider(core, provider)
        core.events.subscribe(
            PHYSICAL_OBSERVATION, lambda event: seen.append(event.data["observation"])
        )
        await core.start()
        try:
            await eventually(lambda: bool(clients and clients[0].subscriptions))
            client = clients[0]
            assert all(t != "room/temp" for t, _ in client.subscriptions)
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            assert sum(t == "room/temp" for t, _ in client.subscriptions) == 1
            await client.queue.put(msg("room/temp", b"23"))
            await eventually(lambda: len(seen) == 1)
            assert seen[0].source_id == "mqtt-room/discovery-" + candidate.candidate_id
            await client.queue.put(
                msg(
                    topic, json.dumps({**announcement, "stat_t": "other/temp"}).encode()
                )
            )
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "reapproval_required"
                )
            )
            await eventually(
                lambda: len(clients) == 2 and bool(clients[1].subscriptions)
            )
            client = clients[1]
            assert all(t != "room/temp" for t, _ in client.subscriptions)
            assert (
                len(clients) == 2
            )  # No repeated reconnect for an unchanged topic set.
            assert any(t == "sensors/room" for t, _ in client.subscriptions)
            await client.queue.put(msg("room/temp", b"24"))
            await asyncio.sleep(0.02)
            assert len(seen) == 1
            # Returning to the old configuration must not clear reapproval
            # within this process.
            await client.queue.put(msg(topic, payload, retained=True))
            await asyncio.sleep(0.02)
            assert (
                provider.discovery_runtime_status(candidate.candidate_id)
                == "reapproval_required"
            )
            assert all(t != "room/temp" for t, _ in client.subscriptions)
        finally:
            await core.stop()

    asyncio.run(exercise())


def test_live_discovery_approval_adds_subscription_without_provider_restart():
    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        payload = json.dumps({"stat_t": "room/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}).encode()
        core, clients, seen = RobotCore(), [], []
        provider = MqttPhysicalProvider(
            core, broker(discovery={"enabled": True, "prefix": "homeassistant"}),
            secrets_factory=lambda: None, base_dir=".",
            client_factory=lambda _: clients.append(FakeClient()) or clients[-1],
        )
        register_physical_provider(core, provider)
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: seen.append(event.data["observation"]))
        await core.start()
        try:
            await eventually(lambda: bool(clients and clients[0].subscriptions))
            client = clients[0]
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(lambda: len(provider.discovery_candidates()) == 1)
            candidate = provider.discovery_candidates()[0]
            approval = {"candidate_id": candidate["candidate_id"], "revision": candidate["revision"],
                        "config_topic": candidate["config_topic"], "component_id": candidate["component_id"],
                        "display_name": None, "mapping": candidate["mapping"]}
            # The application service calls the public method from its service
            # thread; prove that it activates the existing provider, not a new
            # runtime or broker connection.
            assert await asyncio.to_thread(provider.activate_discovery_runtime, approval) == "active"
            assert len(clients) == 1
            assert provider.discovery_runtime_status(candidate["candidate_id"]) == "active"
            await client.queue.put(msg("room/temp", b"23"))
            await eventually(lambda: len(seen) == 1)
        finally:
            await core.stop()

    asyncio.run(exercise())


def test_shared_topic_revocation_waits_for_inflight_and_preserves_manual():
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        payload = json.dumps(
            {
                "stat_t": "sensors/room",
                "dev_cla": "temperature",
                "unit_of_meas": "°C",
                "avty_t": "sensors/status",
            }
        ).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            sources=[
                source(
                    availability_topic="sensors/status",
                    available_payload="online",
                    unavailable_payload="offline",
                )
            ],
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
        )
        core, clients, seen = RobotCore(), [], []
        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=lambda _: clients.append(FakeClient()) or clients[-1],
        )
        entered, release = asyncio.Event(), asyncio.Event()

        async def handle(event):
            seen.append(event.data["observation"].source_id)
            if "discovery-" in seen[-1]:
                entered.set()
                await release.wait()

        core.events.subscribe(PHYSICAL_OBSERVATION, handle)
        register_physical_provider(core, provider)
        await core.start()
        try:
            await eventually(lambda: bool(clients and clients[0].subscriptions))
            client = clients[0]
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            assert sum(t == "sensors/room" for t, _ in client.subscriptions) == 1
            assert sum(t == "sensors/status" for t, _ in client.subscriptions) == 1
            await client.queue.put(msg("sensors/room", b"23"))
            await asyncio.wait_for(entered.wait(), 2)
            revoke = asyncio.create_task(
                provider._revoke_runtime(candidate.candidate_id)
            )
            await asyncio.sleep(0.02)
            assert not revoke.done()
            release.set()
            await asyncio.wait_for(revoke, 2)
            assert (
                provider.discovery_runtime_status(candidate.candidate_id) == "revoked"
            )
            assert sum(t == "sensors/room" for t, _ in client.subscriptions) == 1
            assert sum(t == "sensors/status" for t, _ in client.subscriptions) == 1
            previous = len(seen)
            await client.queue.put(msg("sensors/room", b"24"))
            await eventually(lambda: len(seen) > previous)
            assert all("discovery-" not in item for item in seen[previous:])
        finally:
            release.set()
            await core.stop()

    asyncio.run(exercise())


def test_discovery_subscription_failure_reports_activation_failure():
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    class RejectState(FakeClient):
        async def subscribe(self, topic, *, qos):
            if topic == "room/temp":
                return [128]
            return await super().subscribe(topic, qos=qos)

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        payload = json.dumps(
            {"stat_t": "room/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
        ).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
            retry_initial_seconds=10,
            retry_max_seconds=10,
        )
        client, core = RejectState(), RobotCore()
        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=lambda _: client,
        )
        register_physical_provider(core, provider)
        await core.start()
        try:
            await eventually(lambda: bool(client.subscriptions))
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "activation_failed"
                )
            )
            assert "discovery-" + candidate.candidate_id not in provider._sources
        finally:
            await core.stop()

    asyncio.run(exercise())


def test_admin_revoke_stops_active_mapping_and_keeps_manual(tmp_path):
    from types import SimpleNamespace
    from robot.config import ConfigRepository
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        payload = json.dumps(
            {"stat_t": "external/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
        ).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
        )
        config = RuntimeConfig(
            mqtt_enabled=True,
            mqtt_brokers=(settings,),
            startup_ready_sound_enabled=False,
        )
        path = tmp_path / "phos.yaml"
        config.save(path)
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
        service, provider = runtime._application_service, runtime._mqtt_providers[0]
        service._lifecycle = SimpleNamespace(
            config_repository=ConfigRepository(path), path=path
        )
        client = FakeClient()
        provider._factory = lambda _: client
        seen = []
        runtime.core.events.subscribe(
            PHYSICAL_OBSERVATION, lambda event: seen.append(event.data["observation"])
        )
        await runtime.start()
        try:
            await eventually(lambda: bool(client.subscriptions))
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            await client.queue.put(msg("external/temp", b"22"))
            await eventually(lambda: len(seen) == 1)
            request = {
                "action": "revoke",
                "provider_id": settings["id"],
                "candidate_id": candidate.candidate_id,
                "revision": candidate_revision(candidate),
            }
            result = await asyncio.to_thread(service.mqtt_discovery_action, request)
            assert result == {"status": "revoked", "activation": "inactive"}
            assert all(item[0] != "external/temp" for item in client.subscriptions)
            await client.queue.put(msg("external/temp", b"23"))
            await client.queue.put(msg("sensors/room", b"24"))
            await eventually(lambda: len(seen) == 2)
            assert seen[-1].source_id == "mqtt-room/room"
            assert not RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0][
                "discovery_approvals"
            ]
        finally:
            await runtime.stop()

    asyncio.run(exercise())


def test_approved_discovery_reconnect_and_explicit_removal():
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        payload = json.dumps(
            {"stat_t": "external/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
        ).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
        )
        core, clients, seen = RobotCore(), [], []
        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=lambda _: clients.append(FakeClient()) or clients[-1],
            jitter=lambda a, b: 1,
        )
        provider.set_invalidation_handler(lambda *_: None)
        register_physical_provider(core, provider)
        core.events.subscribe(
            PHYSICAL_OBSERVATION, lambda event: seen.append(event.data["observation"])
        )
        await core.start()
        try:
            await eventually(lambda: bool(clients and clients[0].subscriptions))
            await clients[0].queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            await clients[0].queue.put(OSError())
            await eventually(
                lambda: len(clients) == 2 and bool(clients[1].subscriptions)
            )
            assert (
                provider.discovery_runtime_status(candidate.candidate_id)
                == "pending_activation"
            )
            assert all(t != "external/temp" for t, _ in clients[1].subscriptions)
            await clients[1].queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            await clients[1].queue.put(msg(topic, b"", retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "reapproval_required"
                )
            )
            await eventually(
                lambda: len(clients) == 3 and bool(clients[2].subscriptions)
            )
            assert all(t != "external/temp" for t, _ in clients[2].subscriptions)
            assert any(t == "sensors/room" for t, _ in clients[2].subscriptions)
        finally:
            await core.stop()

    asyncio.run(exercise())


def test_sensitive_change_persists_invalidation_across_restart(tmp_path):
    from types import SimpleNamespace
    from robot.config import ConfigRepository
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        document = {
            "stat_t": "external/temp",
            "dev_cla": "temperature",
            "unit_of_meas": "°C",
        }
        payload = json.dumps(document).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
        )
        config = RuntimeConfig(
            mqtt_enabled=True,
            mqtt_brokers=(settings,),
            startup_ready_sound_enabled=False,
        )
        path = tmp_path / "phos.yaml"
        config.save(path)
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
        runtime._application_service._lifecycle = SimpleNamespace(
            config_repository=ConfigRepository(path), path=path
        )
        client = FakeClient()
        provider = runtime._mqtt_providers[0]
        provider._factory = lambda _: client
        await runtime.start()
        try:
            await eventually(lambda: bool(client.subscriptions))
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            await client.queue.put(
                msg(topic, json.dumps({**document, "stat_t": "other/temp"}).encode())
            )
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "reapproval_required"
                )
            )
            saved = RuntimeConfig.from_file(path)
            assert (
                saved.to_dict()["mqtt"]["brokers"][0]["discovery_approvals"][0][
                    "invalidated"
                ]
                is True
            )
        finally:
            await runtime.stop()
        restarted = build_runtime(config=saved, eye_display=MemoryEyeDisplay())
        restarted._application_service._lifecycle = SimpleNamespace(
            config_repository=ConfigRepository(path), path=path
        )
        client2 = FakeClient()
        provider2 = restarted._mqtt_providers[0]
        provider2._factory = lambda _: client2
        await restarted.start()
        try:
            await eventually(lambda: bool(client2.subscriptions))
            await client2.queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider2.discovery_runtime_status(candidate.candidate_id)
                    == "reapproval_required"
                )
            )
            assert all(t != "external/temp" for t, _ in client2.subscriptions)
            await eventually(lambda: bool(provider2.discovery_candidates()))
            changed_payload = json.dumps({**document, "stat_t": "other/temp"}).encode()
            await client2.queue.put(msg(topic, changed_payload, retained=True))
            await eventually(
                lambda: (
                    provider2.discovery_candidates()[0]["revision"]
                    != candidate_revision(candidate)
                )
            )
            reviewed = provider2.discovery_candidates()[0]
            request = {
                "action": "approve",
                "provider_id": "mqtt-room",
                "candidate_id": reviewed["candidate_id"],
                "revision": reviewed["revision"],
                "provider_token": reviewed["provider_token"],
                "mapping": reviewed["mapping"],
            }
            result = await asyncio.to_thread(
                restarted._application_service.mqtt_discovery_action, request
            )
            assert result == {"status": "approved", "activation": "active"}
            assert (
                not RuntimeConfig.from_file(path)
                .to_dict()["mqtt"]["brokers"][0]["discovery_approvals"][0]
                .get("invalidated", False)
            )
        finally:
            await restarted.stop()
        restarted2 = build_runtime(
            config=RuntimeConfig.from_file(path), eye_display=MemoryEyeDisplay()
        )
        client3 = FakeClient()
        provider3 = restarted2._mqtt_providers[0]
        provider3._factory = lambda _: client3
        await restarted2.start()
        try:
            await eventually(lambda: bool(client3.subscriptions))
            await client3.queue.put(msg(topic, changed_payload, retained=True))
            await eventually(
                lambda: (
                    provider3.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            assert any(t == "other/temp" for t, _ in client3.subscriptions)
        finally:
            await restarted2.stop()

    asyncio.run(exercise())


def test_invalidation_persistence_failure_stays_suspended_and_retries():
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        doc = {
            "stat_t": "external/temp",
            "dev_cla": "temperature",
            "unit_of_meas": "°C",
        }
        payload = json.dumps(doc).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
        )
        core, client = RobotCore(), FakeClient()
        now = [100.0]
        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=lambda _: client,
            clock=lambda: now[0],
        )
        calls = []

        def persist(*args):
            calls.append(args)
            if len(calls) == 1:
                raise OSError("failed")

        provider.set_invalidation_handler(persist)
        register_physical_provider(core, provider)
        await core.start()
        try:
            await eventually(lambda: bool(client.subscriptions))
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            await client.queue.put(
                msg(topic, json.dumps({**doc, "stat_t": "other/temp"}).encode())
            )
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "invalidation_persistence_failed"
                )
            )
            await eventually(
                lambda: provider._connection is PhysicalConnection.CONNECTED
            )
            assert all(t != "external/temp" for t, _ in client.subscriptions)
            await client.queue.put(msg(topic, payload, retained=True))
            await asyncio.sleep(0.02)
            assert len(calls) == 1
            now[0] += 5
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "reapproval_required"
                )
            )
            assert len(calls) == 2
            assert all(t != "external/temp" for t, _ in client.subscriptions)
        finally:
            await core.stop()

    asyncio.run(exercise())


def test_unknown_revocations_do_not_grow_runtime_status():
    provider = MqttPhysicalProvider(
        RobotCore(), broker(), secrets_factory=lambda: None, base_dir="."
    )
    for index in range(1000):
        provider.revoke_discovery_runtime(str(index))
    assert not provider._runtime_status


def test_device_component_withdrawal_keeps_other_approved_source():
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    async def exercise():
        topic = "homeassistant/device/room/config"
        doc = {
            "dev": {"ids": "room"},
            "o": {"name": "test"},
            "cmps": {
                "temp": {
                    "p": "sensor",
                    "stat_t": "room/temp",
                    "dev_cla": "temperature",
                    "unit_of_meas": "°C",
                },
                "humidity": {
                    "p": "sensor",
                    "stat_t": "room/humidity",
                    "dev_cla": "humidity",
                    "unit_of_meas": "%",
                },
            },
        }
        payload = json.dumps(doc).encode()
        candidates = parse_discovery("mqtt-room", "homeassistant", topic, payload)
        approvals = [
            {
                "candidate_id": c.candidate_id,
                "revision": candidate_revision(c),
                "config_topic": topic,
                "component_id": c.component_id,
                "display_name": None,
                "mapping": c.mapping,
            }
            for c in candidates
        ]
        settings = broker(
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=approvals,
        )
        client, core = FakeClient(), RobotCore()
        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=lambda _: client,
        )
        provider.set_invalidation_handler(lambda *_: None)
        register_physical_provider(core, provider)
        await core.start()
        try:
            await eventually(lambda: bool(client.subscriptions))
            await client.queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: all(
                    provider.discovery_runtime_status(c.candidate_id) == "active"
                    for c in candidates
                )
            )
            removed = {
                **doc,
                "cmps": {"temp": {"p": "sensor"}, "humidity": doc["cmps"]["humidity"]},
            }
            await client.queue.put(
                msg(topic, json.dumps(removed).encode(), retained=True)
            )
            temperature = next(c for c in candidates if c.component_id == "temp")
            humidity = next(c for c in candidates if c.component_id == "humidity")
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(temperature.candidate_id)
                    == "reapproval_required"
                )
            )
            await eventually(
                lambda: provider._connection is PhysicalConnection.CONNECTED
            )
            await client.queue.put(
                msg(topic, json.dumps(removed).encode(), retained=True)
            )
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(humidity.candidate_id) == "active"
                )
            )
            assert provider.discovery_runtime_status(humidity.candidate_id) == "active"
            assert all(t != "room/temp" for t, _ in client.subscriptions)
            assert any(t == "room/humidity" for t, _ in client.subscriptions)
        finally:
            await core.stop()

    asyncio.run(exercise())


@pytest.mark.parametrize(
    "protocol,expected",
    [("3.1.1", {"clean_session": True}), ("5", {"clean_start": True})],
)
def test_client_explicitly_requests_clean_sessions(monkeypatch, protocol, expected):
    import sys

    captured = {}

    class FakeApi:
        ProtocolVersion = SimpleNamespace(V5=5, V311=4)

        @staticmethod
        def Client(*args, **kwargs):
            captured.update(kwargs)
            return object()

    monkeypatch.setitem(sys.modules, "aiomqtt", FakeApi)
    provider = MqttPhysicalProvider(
        RobotCore(),
        broker(protocol=protocol),
        secrets_factory=lambda: None,
        base_dir=".",
    )
    asyncio.run(provider._client())
    assert all(captured[key] == value for key, value in expected.items())
    assert ("clean_session" in captured) != ("clean_start" in captured)


@pytest.mark.parametrize("protocol", ["3.1.1", "5"])
def test_clean_reconciliation_removes_topic_without_using_unsubscribe(protocol):
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    class NoUnsubscribe(FakeClient):
        async def unsubscribe(self, topic):
            raise AssertionError("UNSUBACK is not verifiable")

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        payload = json.dumps(
            {"stat_t": "external/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
        ).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            protocol=protocol,
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
        )
        clients, core = [], RobotCore()
        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=lambda _: clients.append(NoUnsubscribe()) or clients[-1],
        )
        register_physical_provider(core, provider)
        await core.start()
        try:
            await eventually(lambda: bool(clients and clients[0].subscriptions))
            await clients[0].queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            await provider._revoke_runtime(candidate.candidate_id)
            assert len(clients) == 2 and clients[0].closed
            assert all(t != "external/temp" for t, _ in clients[1].subscriptions)
            assert any(t == "sensors/room" for t, _ in clients[1].subscriptions)
            await asyncio.sleep(0.05)
            assert len(clients) == 2
        finally:
            await core.stop()

    asyncio.run(exercise())


def test_failed_reconciliation_does_not_claim_broker_removal():
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    class Unreachable(FakeClient):
        async def __aenter__(self):
            raise OSError("offline")

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        payload = json.dumps(
            {"stat_t": "external/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
        ).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
            retry_initial_seconds=1,
            retry_max_seconds=1,
        )
        clients, core = [], RobotCore()

        def make(_):
            client = FakeClient() if not clients else Unreachable()
            clients.append(client)
            return client

        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=make,
        )
        register_physical_provider(core, provider)
        await core.start()
        try:
            await eventually(lambda: bool(clients and clients[0].subscriptions))
            await clients[0].queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            revoking = asyncio.create_task(
                provider._revoke_runtime(candidate.candidate_id)
            )
            await eventually(
                lambda: provider.diagnostics()["last_error"] == "connection_failed"
            )
            assert (
                not revoking.done()
                and "discovery-" + candidate.candidate_id not in provider._sources
            )
            assert (
                provider.discovery_runtime_status(candidate.candidate_id)
                == "reconciliation_pending"
            )
            revoking.cancel()
            await asyncio.gather(revoking, return_exceptions=True)
        finally:
            await core.stop()

    asyncio.run(exercise())


def test_failed_removal_invalidation_blocks_old_revision_and_retries(
    tmp_path, monkeypatch
):
    from robot.config import ConfigRepository
    from robot.lifecycle import LifecycleService
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        payload = json.dumps(
            {"stat_t": "external/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
        ).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
        )
        config = RuntimeConfig(
            mqtt_enabled=True,
            mqtt_brokers=(settings,),
            startup_ready_sound_enabled=False,
        )
        path = tmp_path / "phos.yaml"
        config.save(path)
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
        repository = ConfigRepository(path)
        lifecycle = LifecycleService(repository, config)
        runtime._application_service._lifecycle = lifecycle
        clients = []
        provider = runtime._mqtt_providers[0]
        now = [100.0]
        provider._clock = lambda: now[0]
        provider._factory = lambda _: clients.append(FakeClient()) or clients[-1]
        await runtime.start()
        try:
            await eventually(lambda: bool(clients and clients[0].subscriptions))
            await clients[0].queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "active"
                )
            )
            save = repository.save
            monkeypatch.setattr(
                repository,
                "save",
                lambda _: (_ for _ in ()).throw(OSError("unavailable")),
            )
            await clients[0].queue.put(msg(topic, b"", retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "invalidation_persistence_failed"
                )
            )
            await eventually(
                lambda: len(clients) == 2 and bool(clients[1].subscriptions)
            )
            reload_result = await asyncio.to_thread(lifecycle.execute, "reload")
            # The invalidation write is still unavailable.  Reload must fail
            # closed instead of claiming that the unfenced saved revision was
            # applied to the running broker.
            assert not reload_result["ok"]
            await clients[1].queue.put(msg(topic, payload, retained=True))
            await asyncio.sleep(0.05)
            assert (
                provider.discovery_runtime_status(candidate.candidate_id)
                == "invalidation_persistence_failed"
            )
            assert all(t != "external/temp" for t, _ in clients[1].subscriptions)
            assert any(t == "sensors/room" for t, _ in clients[1].subscriptions)
            monkeypatch.setattr(repository, "save", save)
            now[0] += 5
            await clients[1].queue.put(msg(topic, payload, retained=True))
            await eventually(
                lambda: (
                    provider.discovery_runtime_status(candidate.candidate_id)
                    == "reapproval_required"
                )
            )
            assert (
                RuntimeConfig.from_file(path).to_dict()["mqtt"]["brokers"][0][
                    "discovery_approvals"
                ][0]["invalidated"]
                is True
            )
            assert all(t != "external/temp" for t, _ in clients[1].subscriptions)
        finally:
            await runtime.stop()

    asyncio.run(exercise())


def test_revocation_during_connection_start_does_not_duplicate_subscriptions():
    from robot.mqtt_discovery import parse_discovery, candidate_revision

    async def exercise():
        topic = "homeassistant/sensor/room/temp/config"
        payload = json.dumps(
            {"stat_t": "external/temp", "dev_cla": "temperature", "unit_of_meas": "°C"}
        ).encode()
        candidate = parse_discovery("mqtt-room", "homeassistant", topic, payload)[0]
        approval = {
            "candidate_id": candidate.candidate_id,
            "revision": candidate_revision(candidate),
            "config_topic": topic,
            "component_id": "",
            "display_name": None,
            "mapping": candidate.mapping,
        }
        settings = broker(
            discovery={"enabled": True, "prefix": "homeassistant"},
            discovery_approvals=[approval],
        )
        entered, release = asyncio.Event(), asyncio.Event()

        class SlowClient(FakeClient):
            async def subscribe(self, name, *, qos):
                if not entered.is_set():
                    entered.set()
                    await release.wait()
                return await super().subscribe(name, qos=qos)

        client, core = SlowClient(), RobotCore()
        provider = MqttPhysicalProvider(
            core,
            settings,
            secrets_factory=lambda: None,
            base_dir=".",
            client_factory=lambda _: client,
        )
        register_physical_provider(core, provider)
        await core.start()
        try:
            await asyncio.wait_for(entered.wait(), 2)
            with pytest.raises(RuntimeError, match="broker_reconciliation_pending"):
                await provider._revoke_runtime(candidate.candidate_id)
            release.set()
            await eventually(lambda: provider.snapshot().available)
            assert len(client.subscriptions) == len(set(client.subscriptions))
            assert candidate.candidate_id not in provider._approvals
        finally:
            release.set()
            await core.stop()

    asyncio.run(exercise())
