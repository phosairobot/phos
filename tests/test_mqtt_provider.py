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
        return self

    async def __aexit__(self, *_args):
        self.closed = True

    async def subscribe(self, topic, *, qos):
        self.subscriptions.append((topic, qos))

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
        "mqtt.brokers": json.dumps(before["mqtt"]["brokers"])[1:-1],
    }
    prepared = editor.prepare_form_update(form, area="integrations")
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


def test_multiple_sources_zones_boolean_payload_and_stale_state():
    async def exercise():
        core, seen, clients, now = RobotCore(), [], [], [10.0]
        settings = broker(
            sources=[
                source(id="kitchen", zone="kitchen"),
                source(id="unknown", topic="other", zone=None),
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
            seen[0].zone == "kitchen"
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
            lambda: len(received) == 2 and provider.diagnostics()["rejected"] >= 7
        )
        assert (
            received[0].values["value"] == 23
            and received[1].values["value"] == "moving"
        )
        assert len(behavior._seen) == 1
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
            assert application.query_measurements("temperature_c")["samples"] == []
        finally:
            await runtime.stop()
        assert client.closed and runtime.core.tasks.active_count == 0

    asyncio.run(exercise())
