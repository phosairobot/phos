import asyncio
from types import SimpleNamespace

import pytest

from robot.esphome_discovery import CandidateRegistry
from robot.esphome_mdns import MdnsDiscovery, SERVICE_TYPE


class Zeroconf:
    def __init__(self, service_info):
        self.service_info = service_info

    async def async_get_service_info(self, *_):
        return self.service_info


def service_info(*, address="192.0.2.8", port=6053, properties=None):
    return SimpleNamespace(
        port=port,
        properties=properties or {b"mac": b"aa:bb"},
        parsed_addresses=lambda: [address] if address else [],
    )


def test_mdns_advertisement_updates_candidate_and_timeout_rejects_late_callback():
    async def exercise():
        registry, callbacks = CandidateRegistry(), []

        async def factory(callback):
            callbacks.append(callback)
            return SimpleNamespace(async_cancel=lambda: None)

        discovery = MdnsDiscovery(registry, timeout_seconds=.02)
        await discovery.start(factory)
        await asyncio.sleep(0)
        await callbacks[0](Zeroconf(service_info()), SERVICE_TYPE, "node")
        await callbacks[0](Zeroconf(service_info(properties={b"mac": b"aa:bb", b"name": b"Updated"})), SERVICE_TYPE, "node")
        candidates = registry.list()
        assert len(candidates) == 1
        assert candidates[0]["mechanism"] == "mdns"
        assert candidates[0]["display_name"] == "Updated"
        await asyncio.sleep(.03)
        assert discovery.status()["state"] == "completed"
        await callbacks[0](Zeroconf(service_info(properties={b"mac": b"cc:dd"})), SERVICE_TYPE, "late")
        assert len(registry.list()) == 1

    asyncio.run(exercise())


def test_mdns_stop_concurrency_stale_callbacks_and_cleanup():
    async def exercise():
        registry, callbacks, closed = CandidateRegistry(), [], []

        async def factory(callback):
            callbacks.append(callback)

            async def cancel():
                closed.append(True)

            return SimpleNamespace(async_cancel=cancel)

        discovery = MdnsDiscovery(registry)
        await discovery.start(factory)
        await asyncio.sleep(0)
        with pytest.raises(ValueError, match="already_running"):
            await discovery.start(factory)
        await discovery.stop()
        assert discovery.status()["state"] == "stopped"
        assert closed == [True]
        await discovery.start(factory)
        await asyncio.sleep(0)
        await callbacks[0](Zeroconf(service_info()), SERVICE_TYPE, "old")
        assert registry.list() == []
        await callbacks[1](Zeroconf(service_info()), SERVICE_TYPE, "new")
        assert len(registry.list()) == 1
        await discovery.stop()

    asyncio.run(exercise())


def test_mdns_rejects_invalid_metadata_and_missing_dependency_safely():
    async def exercise():
        registry, callbacks = CandidateRegistry(), []

        async def factory(callback):
            callbacks.append(callback)
            return SimpleNamespace(async_cancel=lambda: None)

        discovery = MdnsDiscovery(registry)
        await discovery.start(factory)
        await asyncio.sleep(0)
        await callbacks[0](Zeroconf(service_info()), SERVICE_TYPE, "removed", SimpleNamespace(name="Removed"))
        await callbacks[0](Zeroconf(service_info(address="")), SERVICE_TYPE, "bad-address")
        await callbacks[0](Zeroconf(service_info(port=0)), SERVICE_TYPE, "bad-port")
        assert registry.list() == []
        await discovery.stop()

        async def unavailable(_):
            raise ImportError

        await discovery.start(unavailable)
        await asyncio.sleep(0)
        assert discovery.status()["state"] == "unavailable"
        assert discovery.status()["error"] == "dependency_unavailable"

    asyncio.run(exercise())


def test_mdns_status_distinguishes_seen_resolution_and_registration_failures():
    async def exercise():
        registry, callbacks = CandidateRegistry(), []

        async def factory(callback):
            callbacks.append(callback)
            return SimpleNamespace(async_cancel=lambda: None)

        discovery = MdnsDiscovery(registry)
        await discovery.start(factory)
        await asyncio.sleep(0)
        await callbacks[0](Zeroconf(None), SERVICE_TYPE, "unresolved")
        await callbacks[0](Zeroconf(service_info()), SERVICE_TYPE, "resolved")
        status = discovery.status()
        assert status["services_seen"] == 2
        assert status["resolution_failures"] == 1
        assert status["services_resolved"] == 1
        assert status["candidates_registered"] == 1
        await discovery.stop()

    asyncio.run(exercise())


def test_mdns_registry_does_not_authorize_or_connect_device():
    registry = CandidateRegistry()
    candidate = registry.mdns({"host": "192.0.2.8", "device_id": "aa:bb"})
    assert candidate["status"] == "pending_review"
    assert set(candidate) == {"candidate_id", "mechanism", "host", "port", "display_name", "device_id", "first_seen", "last_seen", "status"}
