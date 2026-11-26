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
