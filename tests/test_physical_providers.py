"""Physical provider ownership and ingress, without hardware or network SDKs."""
import asyncio
import json
import threading

import pytest

from robot.core import RobotCore
from robot.hardware.controller_protocol import ControllerMessage
from robot.hardware.native_provider import NativeSerialPhysicalProvider
from robot.hardware.serial_controller import ControllerConnection, ControllerService
from robot.physical import (
    PHYSICAL_OBSERVATION,
    ObservationKind,
    ObservationStatus,
    PhysicalConnection,
    PhysicalObservation,
    PhysicalProviderError,
    PhysicalProviderStatus,
    register_physical_provider,
)
from robot.sensors import AirQualitySensorService


def observation(provider_id, value=21):
    return PhysicalObservation(provider_id, f"{provider_id}/temperature", 1,
                               ObservationKind.MEASUREMENT,
                               {"quantity": "temperature_c", "value": value, "unit": "c"}, status=ObservationStatus.AVAILABLE)


async def eventually(predicate):
    async def wait():
        while not predicate():
            await asyncio.sleep(.001)
    await asyncio.wait_for(wait(), 1)


class FakeProvider:
    def __init__(self, core, provider_id, *, fail_start=False, fail_stop=False):
        self.core, self.provider_id = core, provider_id
        self.fail_start, self.fail_stop = fail_start, fail_stop
        self.queue = asyncio.Queue(maxsize=1)
        self.task = None
        self.starts = self.stops = 0
        self.error = None

    async def start(self, sink):
        self.starts += 1
        async def run():
            try:
                while True:
                    item = await self.queue.get()
                    if isinstance(item, Exception):
                        raise item
                    await sink(item)
            except Exception:
                self.error = PhysicalProviderError("connection_failed", retryable=True)
        self.task = self.core.tasks.create(run(), name=f"fake:{self.provider_id}")
        if self.fail_start:
            raise RuntimeError("untrusted upstream failure text")

    async def stop(self):
        self.stops += 1
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
        if self.fail_stop:
            raise RuntimeError("untrusted cleanup text")

    def snapshot(self):
        connected = self.task is not None and not self.task.done()
        return PhysicalProviderStatus(self.provider_id,
                                      PhysicalConnection.CONNECTED if connected else PhysicalConnection.UNAVAILABLE,
                                      connected, error=self.error)


def test_registration_reuses_core_duplicate_identity_and_running_guards():
    async def exercise():
        core = RobotCore()
        provider = FakeProvider(core, "sensor-a")
        registered = register_physical_provider(core, provider)
        assert core.behaviors._behaviors == [registered]
        assert provider.starts == 0 and core.tasks.active_count == 0
        with pytest.raises(ValueError, match="already registered"):
            register_physical_provider(core, FakeProvider(core, "sensor-a"))
        await core.start()
        with pytest.raises(RuntimeError, match="before the core starts"):
            register_physical_provider(core, FakeProvider(core, "sensor-b"))
        await core.stop()
        assert provider.starts == provider.stops == 1
        assert core.tasks.active_count == 0
    asyncio.run(exercise())


@pytest.mark.parametrize("identity", ["", "bad/name", "x" * 65])
def test_invalid_identity_is_rejected_before_registration(identity):
    core = RobotCore()
    with pytest.raises(ValueError, match="identity"):
        register_physical_provider(core, FakeProvider(core, identity))
    assert not core.behaviors._behaviors


def test_multiple_instances_deliver_independently_through_existing_bus():
    async def exercise():
        core, received = RobotCore(), []
        first, second = FakeProvider(core, "a"), FakeProvider(core, "b")
        one = register_physical_provider(core, first)
        register_physical_provider(core, second)
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event.data["observation"]))
        await core.start()
        await one.start()  # idempotent activation cannot spawn a second producer
        await first.queue.put(observation("a"))
        await second.queue.put(observation("b", 24))
        await eventually(lambda: len(received) == 2)
        assert {item.provider_id for item in received} == {"a", "b"}
        assert len({item.source_id for item in received}) == 2
        assert first.starts == 1
        await core.stop()
        assert core.tasks.active_count == 0
        assert not (asyncio.all_tasks() - {asyncio.current_task()})
    asyncio.run(exercise())


@pytest.mark.parametrize("failure", ["start", "background", "stop", "consumer"])
def test_failure_isolation_and_safe_error_reporting(failure):
    async def exercise():
        core, received = RobotCore(), []
        bad = FakeProvider(core, "bad", fail_start=failure == "start", fail_stop=failure == "stop")
        good = FakeProvider(core, "good")
        bad_behavior = register_physical_provider(core, bad)
        register_physical_provider(core, good)
        async def consume(event):
            item = event.data["observation"]
            if item.provider_id == "bad" and failure == "consumer":
                raise ValueError("consumer failed")
            received.append(item.provider_id)
        core.events.subscribe(PHYSICAL_OBSERVATION, consume)
        await core.start()
        if failure in {"background", "consumer"}:
            await bad.queue.put(OSError("peer failed") if failure == "background" else observation("bad"))
            await eventually(lambda: bad.task.done())
        await good.queue.put(observation("good"))
        await eventually(lambda: received == ["good"])
        if failure != "stop":
            assert bad_behavior.snapshot().error is not None
            assert not bad_behavior.snapshot().available
        await core.stop()
        if failure == "stop":
            assert bad_behavior.snapshot().error.code == "provider_stop_failed"
        assert core.tasks.active_count == 0
        assert "untrusted" not in repr(bad_behavior.snapshot())
    asyncio.run(exercise())


def test_awaited_backpressure_and_shutdown_during_delivery():
    async def exercise():
        core, entered, received = RobotCore(), asyncio.Event(), []
        slow, other = FakeProvider(core, "slow"), FakeProvider(core, "other")
        register_physical_provider(core, slow)
        register_physical_provider(core, other)
        async def consume(event):
            if event.data["observation"].provider_id == "slow":
                entered.set()
                await asyncio.Event().wait()
            received.append("other")
        core.events.subscribe(PHYSICAL_OBSERVATION, consume)
        await core.start()
        await slow.queue.put(observation("slow", 1))
        await asyncio.wait_for(entered.wait(), 1)
        await slow.queue.put(observation("slow", 2))
        blocked = asyncio.create_task(slow.queue.put(observation("slow", 3)))
        await other.queue.put(observation("other"))
        await eventually(lambda: received == ["other"])
        assert not blocked.done() and slow.queue.qsize() == 1
        blocked.cancel()
        await asyncio.gather(blocked, return_exceptions=True)
        await asyncio.wait_for(core.stop(), 1)
        assert not (asyncio.all_tasks() - {asyncio.current_task()})
    asyncio.run(exercise())


def test_cancelled_partial_startup_cleans_provider_and_prior_behaviors():
    async def exercise():
        core, entered = RobotCore(), asyncio.Event()
        first = FakeProvider(core, "first")
        second = FakeProvider(core, "second")
        original_start = second.start
        async def blocked_start(sink):
            await original_start(sink)
            entered.set()
            await asyncio.Event().wait()
        second.start = blocked_start
        register_physical_provider(core, first)
        register_physical_provider(core, second)
        starting = asyncio.create_task(core.start())
        await entered.wait()
        starting.cancel()
        with pytest.raises(asyncio.CancelledError):
            await starting
        assert first.task.done() and second.task.done()
        assert first.stops == second.stops == 1
        assert not core.is_running
        assert not (asyncio.all_tasks() - {asyncio.current_task()})
    asyncio.run(exercise())


def test_provider_start_deadline_isolated_and_partial_work_cleaned(monkeypatch):
    monkeypatch.setattr("robot.physical._LIFECYCLE_TIMEOUT_SECONDS", .02)
    async def exercise():
        core = RobotCore()
        blocked, healthy = FakeProvider(core, "blocked"), FakeProvider(core, "healthy")
        original_start = blocked.start
        async def never_ready(sink):
            await original_start(sink)
            await asyncio.Event().wait()
        blocked.start = never_ready
        failed = register_physical_provider(core, blocked)
        good = register_physical_provider(core, healthy)
        await core.start()
        assert blocked.task.done()
        assert failed.snapshot().error.code == "provider_start_failed"
        assert good.snapshot().available
        await core.stop()
        assert not (asyncio.all_tasks() - {asyncio.current_task()})
    asyncio.run(exercise())


def test_observation_validation_copy_safety_identity_and_late_delivery():
    async def exercise():
        core, delivered = RobotCore(), []
        provider = FakeProvider(core, "a")
        behavior = register_physical_provider(core, provider)
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: delivered.append(event))
        await core.start()
        result = await behavior._deliver(observation("b"))
        assert not result.accepted and result.code == "provider_identity_mismatch"
        await core.stop()
        await behavior._deliver(observation("a"))
        assert not delivered
    values = {"value": 12}
    item = PhysicalObservation("a", "a/temp", 1, ObservationKind.MEASUREMENT, values)
    values["value"] = 99
    assert item.values["value"] == 12
    with pytest.raises(TypeError):
        item.values["value"] = 0
    for value in (float("nan"), float("inf"), {}, "x" * 121, (1, 2)):
        with pytest.raises(ValueError):
            PhysicalObservation("a", "a/temp", 1, ObservationKind.MEASUREMENT, {"value": value})
    asyncio.run(exercise())


def make_native(core, provider_id="native-controller"):
    reads, opened, closed, generations = asyncio.Queue(maxsize=8), [], [], []
    async def read(transport, started):
        started.set()
        data = await reads.get()
        if isinstance(data, Exception):
            raise data
        return data
    class Transport:
        device = "/dev/fake"
        def open(self): opened.append(self)
        def close(self): closed.append(self)
        async def write(self, data): return len(data)
    driver = ControllerService(core, enabled=True, device="/dev/fake", baud_rate=115200,
                               reconnect_delay_seconds=.001, heartbeat_interval_seconds=30,
                               heartbeat_timeout_seconds=60, touch_sink=lambda _event: None,
                               session_activated_sink=generations.append,
                               transport_factory=lambda *_args: Transport(), read_operation=read)
    driver._open_settle_seconds = 0
    provider = NativeSerialPhysicalProvider(driver, provider_id=provider_id)
    return provider, driver, reads, opened, closed, generations


def frame(kind, payload):
    return json.dumps(ControllerMessage(kind, payload).document()).encode() + b"\n"


def test_native_wire_compatibility_and_reconnection_do_not_duplicate_delivery():
    async def exercise():
        core, received = RobotCore(), []
        provider, driver, reads, opened, closed, generations = make_native(core)
        registered = register_physical_provider(core, provider)
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event.data["observation"]))
        legacy_status_keys = set(driver.status())
        await core.start()
        await reads.put(frame("capabilities", {"led_count": 12}))
        await reads.put(frame("sensor_update", {"sensor": "temperature", "value": 23, "unit": "c"}))
        await reads.put(frame("sensor_update", {"sensor": "temperature", "value": 23, "unit": "c"}))
        await reads.put(frame("sensor_update", {"sensor": "temperature", "value": True, "unit": "c"}))
        await reads.put(frame("sensor_status", {"sensor": "ens160", "validity": 0, "compensation_active": True}))
        await reads.put(frame("motion_update", {"state": "moving", "intensity": "low"}))
        await reads.put(frame("orientation_update", {"acceleration_m_s2": {"x": 1, "y": 2, "z": 3},
                                                    "angular_velocity_dps": {"x": 4, "y": 5, "z": 6}}))
        await eventually(lambda: len(received) == 5)
        assert received[0].values == {"quantity": "temperature_c", "value": 23, "unit": "c"}
        assert received[0].source_id == received[1].source_id == "native-controller/temperature"
        assert received[2].kind is ObservationKind.AVAILABILITY
        assert received[4].values["acceleration_m_s2"] == (1, 2, 3)
        assert registered.snapshot().available and driver.led_output_available()
        assert set(driver.status()) == legacy_status_keys
        await reads.put(OSError("disconnect"))
        await eventually(lambda: generations == [1, 2])
        assert opened[0] in closed
        assert not driver.led_output_available()  # capability belongs to old generation
        await reads.put(frame("sensor_update", {"sensor": "temperature", "value": 24, "unit": "c"}))
        await eventually(lambda: len(received) == 6)
        assert [item.generation for item in received] == [1, 1, 1, 1, 1, 2]
        await core.stop()
        assert len(closed) == len(opened) == 2
        assert driver.state is ControllerConnection.DISCONNECTED
        assert not (asyncio.all_tasks() - {asyncio.current_task()})
    asyncio.run(exercise())


@pytest.mark.parametrize("fail_factory", [False, True])
def test_two_native_instances_and_failed_transport_factory_are_isolated(fail_factory):
    async def exercise():
        core, seen = RobotCore(), []
        first, driver_a, reads_a, *_ = make_native(core, "native-a")
        second, _driver_b, reads_b, *_ = make_native(core, "native-b")
        def broken_factory(*_args): raise OSError("private upstream detail")
        if fail_factory:
            driver_a._factory = broken_factory
        a, b = register_physical_provider(core, first), register_physical_provider(core, second)
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: seen.append(event.data["observation"]))
        await core.start()
        if not fail_factory:
            await reads_a.put(frame("sensor_update", {"sensor": "temperature", "value": 22, "unit": "c"}))
        await reads_b.put(frame("sensor_update", {"sensor": "temperature", "value": 25, "unit": "c"}))
        if fail_factory:
            await eventually(lambda: len(seen) == 1 and a.snapshot().error is not None)
            assert seen[0].provider_id == "native-b"
            assert a.snapshot().error == PhysicalProviderError("connection_failed", retryable=True)
        else:
            await eventually(lambda: len(seen) == 2)
            assert {item.provider_id for item in seen} == {"native-a", "native-b"}
            assert a.snapshot().available
        assert b.snapshot().available
        assert "private" not in repr(a.snapshot())
        await core.stop()
        assert core.tasks.active_count == 0
    asyncio.run(exercise())


@pytest.mark.parametrize("fail_before_ready", [False, True])
def test_native_readiness_failure_and_cancellation_leave_no_child_tasks(fail_before_ready):
    async def exercise():
        core, entered = RobotCore(), asyncio.Event()
        provider, driver, *_ = make_native(core)
        async def unreadable(_transport, _started):
            entered.set()
            if fail_before_ready:
                raise OSError("read initialization failed")
            await asyncio.Event().wait()
        driver._read_operation = unreadable
        driver._reconnect_delay = 30
        register_physical_provider(core, provider)
        await core.start()
        await asyncio.wait_for(entered.wait(), 1)
        if fail_before_ready:
            await eventually(lambda: provider.snapshot().error is not None)
        await asyncio.wait_for(core.stop(), 1)
        assert not (asyncio.all_tasks() - {asyncio.current_task()})
    asyncio.run(exercise())


@pytest.mark.parametrize("fail_open", [False, True])
def test_native_cancellation_waits_for_open_before_closing_transport(fail_open):
    async def exercise():
        core, entering, release, closed = RobotCore(), threading.Event(), threading.Event(), []
        provider, driver, *_ = make_native(core)
        class OpeningTransport:
            device = "/dev/fake"
            def open(self):
                entering.set()
                assert release.wait(1)
                if fail_open:
                    raise OSError("open failed after cancellation")
            def close(self): closed.append(release.is_set())
        driver._factory = lambda *_args: OpeningTransport()
        register_physical_provider(core, provider)
        await core.start()
        await eventually(entering.is_set)
        stopping = asyncio.create_task(core.stop())
        await asyncio.sleep(.01)
        assert not stopping.done() and not closed
        release.set()
        await asyncio.wait_for(stopping, 1)
        assert closed == [True]
        assert core.tasks.active_count == 0
    asyncio.run(exercise())


def test_native_disabled_needs_no_transport_and_stop_is_repeatable():
    async def exercise():
        core = RobotCore()
        provider, driver, reads, opened, closed, _generations = make_native(core)
        driver._enabled = False
        registered = register_physical_provider(core, provider)
        await core.start()
        assert registered.snapshot().connection is PhysicalConnection.DISABLED
        assert not registered.snapshot().available
        assert core.tasks.active_count == 0 and not opened
        await core.stop()
        await registered.stop()
        assert not closed and reads.empty()
    asyncio.run(exercise())


def test_native_hot_reconfiguration_keeps_provider_ingress_and_source_identity():
    async def exercise():
        core, received = RobotCore(), []
        provider, driver, reads, opened, closed, generations = make_native(core)
        registered = register_physical_provider(core, provider)
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: received.append(event.data["observation"]))
        await core.start()
        await reads.put(frame("sensor_update", {"sensor": "temperature", "value": 21, "unit": "c"}))
        await eventually(lambda: len(received) == 1)
        settings = dict(enabled=True, device="/dev/replacement", baud_rate=115200,
                        reconnect_delay_seconds=.001, heartbeat_interval_seconds=30, heartbeat_timeout_seconds=60)
        assert await driver.reconfigure(**settings)
        await reads.put(frame("sensor_update", {"sensor": "temperature", "value": 22, "unit": "c"}))
        await eventually(lambda: len(received) == 2)
        assert generations == [1, 2] and opened[0] in closed
        assert received[0].source_id == received[1].source_id
        assert [item.generation for item in received] == [1, 2]
        assert await driver.reconfigure(**{**settings, "enabled": False})
        assert registered.snapshot().connection is PhysicalConnection.DISABLED
        assert len(opened) == len(closed) == 2
        await core.stop()
        assert core.tasks.active_count == 0
    asyncio.run(exercise())


def test_native_observer_failure_cannot_skip_transport_cleanup_or_retry():
    async def exercise():
        core = RobotCore()
        provider, driver, reads, opened, closed, generations = make_native(core)
        def fail(*_args): raise ValueError("observer failure")
        driver._session_retired_sink = fail
        driver._provider_disconnected_sink = fail
        register_physical_provider(core, provider)
        await core.start()
        await eventually(lambda: generations == [1])
        await reads.put(OSError("lost peer"))
        await eventually(lambda: generations == [1, 2])
        assert opened[0] in closed
        await core.stop()
        assert len(closed) == len(opened) == 2
        assert core.tasks.active_count == 0
    asyncio.run(exercise())


def test_ens160_reconnect_reestablishes_normal_freshness_boundary():
    now = [1.0]
    service = AirQualitySensorService(lambda: None, enabled=True, externally_managed=True,
                                     poll_interval_seconds=1, stale_after_seconds=30, clock=lambda: now[0])
    for generation in (1, 2):
        service.activate_controller_generation(generation)
        service.accept_controller_status({"validity": 0}, generation=generation)
        assert not service.snapshot()["measurement_usable"].get("tvoc_ppb", False)
        now[0] += 1
        service.accept_controller_update("eco2", 400, generation=generation)
        service.accept_controller_update("tvoc", 1, generation=generation)
        assert service.snapshot()["measurement_usable"]["tvoc_ppb"]
        service.retire_controller_generation(generation)


def test_runtime_native_ingress_preserves_context_history_and_mcp_contracts():
    from robot.config import RuntimeConfig
    from robot.mcp.server import McpSemanticAdapter
    from robot.runtime import build_runtime
    from robot.services.agent_permissions import AgentAccess, AgentApplicationService
    from robot.ui import MemoryEyeDisplay

    async def exercise():
        config = RuntimeConfig(hardware_controller_enabled=True,
                               environmental_enabled=True, environmental_provider="controller",
                               ens160_enabled=True, ens160_provider="controller",
                               imu_enabled=True, imu_provider="controller",
                               startup_ready_sound_enabled=False)
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
        _provider, fixture_driver, reads, _opened, closed, _generations = make_native(runtime.core)
        controller = runtime._controller
        controller._factory = fixture_driver._factory
        controller._read_operation = fixture_driver._read_operation
        controller._open_settle_seconds = 0
        outsider = FakeProvider(runtime.core, "other-source")
        register_physical_provider(runtime.core, outsider)
        application = runtime._application_service
        adapter = McpSemanticAdapter(AgentApplicationService(application, AgentAccess.for_profile()))
        await runtime.start()
        try:
            await reads.put(frame("sensor_update", {"sensor": "temperature", "value": 23, "unit": "c"}))
            await reads.put(frame("sensor_update", {"sensor": "pressure", "value": 1010, "unit": "hpa"}))
            await reads.put(frame("sensor_update", {"sensor": "humidity", "value": 45, "unit": "%rh"}))
            await reads.put(frame("sensor_status", {"sensor": "ens160", "validity": 0, "compensation_active": True}))
            await reads.put(frame("sensor_update", {"sensor": "eco2", "value": 400, "unit": "ppm"}))
            await reads.put(frame("sensor_update", {"sensor": "tvoc", "value": 1, "unit": "ppb"}))
            await reads.put(frame("motion_update", {"state": "moving", "intensity": "low"}))
            await eventually(lambda: application.get_physical_context()["motion"]["motion_state"] == "moving")
            context = adapter.get_physical_context()
            assert set(context) == {"robot", "environment", "air_quality", "motion", "presence", "attention", "observed_expression", "external_observations", "locations", "physical_sources", "assessments"}
            assert context["external_observations"] == []
            assert context["environment"]["temperature_c"] == 23
            assert context["air_quality"]["eco2_ppm"] == 400
            assert context["air_quality"]["tvoc_ppb"] == 1
            samples = application.query_measurements("temperature_c")["samples"]
            assert len(samples) == 1 and samples[0]["source"] == "environmental"
            assert set(samples[0]) == {"metric", "value", "unit", "observed_at", "source", "quality"}
            assert [sample["value"] for sample in application.query_measurements("eco2_ppm")["samples"]] == [400]
            assert [sample["value"] for sample in application.query_measurements("tvoc_ppb")["samples"]] == [1]
            # A second registered provider is not an implicit public-source selector.
            emitted = asyncio.Event()
            runtime.core.events.subscribe(PHYSICAL_OBSERVATION,
                                          lambda event: emitted.set() if event.data["observation"].provider_id == "other-source" else None)
            await outsider.queue.put(observation("other-source", 99))
            await asyncio.wait_for(emitted.wait(), 1)
            updated_context = adapter.get_physical_context()
            assert updated_context["external_observations"] == []
            assert updated_context["environment"]["temperature_c"] == 23
            assert len(application.query_measurements("temperature_c")["samples"]) == 1
            # The canonical ingress, not the serial parser alone, must stop
            # malformed observations before they can update state or history.
            native_behavior = next(item for item in runtime.core.behaviors._behaviors
                                   if item.name == "physical-provider:native-controller")
            bad = PhysicalObservation("native-controller", "native-controller/temperature",
                                      controller.status()["session_generation"], ObservationKind.MEASUREMENT,
                                      {"quantity": "temperature_c", "value": 999, "unit": "ppm"},
                                      status=ObservationStatus.AVAILABLE)
            result = await native_behavior._deliver(bad)
            assert not result.accepted and result.code == "invalid_observation"
            assert adapter.get_physical_context()["environment"]["temperature_c"] == 23
            assert len(application.query_measurements("temperature_c")["samples"]) == 1
        finally:
            await runtime.stop()
        assert len(closed) == 1
        assert runtime.core.tasks.active_count == 0
        assert not runtime._unsubscribers
    asyncio.run(exercise())
