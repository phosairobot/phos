import asyncio
import signal

from robot.config import RuntimeConfig
from robot.runtime import build_runtime
from robot.ui import MemoryEyeDisplay


def test_windows_ctrl_break_requests_graceful_runtime_shutdown(monkeypatch):
    from robot import main

    registered = {}
    loop = asyncio.new_event_loop()
    stop_event = asyncio.Event()
    monkeypatch.setattr(main.sys, "platform", "win32")
    monkeypatch.setattr(loop, "add_signal_handler", lambda *_args: (_ for _ in ()).throw(NotImplementedError()))
    monkeypatch.setattr(signal, "SIGBREAK", getattr(signal, "SIGBREAK", signal.SIGTERM), raising=False)
    monkeypatch.setattr(signal, "signal", lambda signum, handler: registered.update({signum: handler}))
    try:
        main._install_shutdown_handlers(loop, stop_event)
        registered[signal.SIGBREAK]()
        loop.run_until_complete(asyncio.wait_for(stop_event.wait(), timeout=1))
    finally:
        loop.close()


def test_runtime_starts_and_stops_registered_components():
    async def exercise():
        display = MemoryEyeDisplay()
        runtime = build_runtime(eye_display=display)
        stop_event = asyncio.Event()
        stop_event.set()
        await runtime.run(stop_event)
        return runtime.core, display

    core, display = asyncio.run(exercise())

    assert not core.is_running
    assert display.frames


def test_runtime_start_callback_runs_only_after_runtime_startup():
    async def exercise():
        runtime = build_runtime(eye_display=MemoryEyeDisplay())
        observed = []
        runtime.register_started_callback(lambda: observed.append((runtime._started, runtime._loop is not None)))
        stop_event = asyncio.Event()
        stop_event.set()
        await runtime.run(stop_event)
        return observed

    assert asyncio.run(exercise()) == [(True, True)]


def test_runtime_bootstrap_registers_one_semantic_led_dispatcher_instance():
    runtime = build_runtime(eye_display=MemoryEyeDisplay())
    semantic = runtime._semantic_led
    assert semantic is not None
    assert [behavior for behavior in runtime.core.behaviors._behaviors if behavior.name == "semantic-led"] == [semantic]
    # The runtime and controller callback are wired to this same arbiter;
    # there is no second LED service between palette handoff and transport.
    assert semantic._sender.__self__ is runtime._controller


def test_normal_startup_creates_one_mcp_server_from_the_existing_application(monkeypatch):
    from robot import main
    from robot.core import RobotCore
    from robot.core.behavior_engine import BehaviorEngine
    from robot.services.application import PhosApplicationService

    created = []

    class Runtime:
        def __init__(self):
            self.core = RobotCore()
            self._behavior_engine = BehaviorEngine(self.core.events)
            self.callbacks = []
            self._application_service = PhosApplicationService(self)
        def register_started_callback(self, callback): self.callbacks.append(callback)
        async def run(self, stop_event):
            for callback in self.callbacks:
                callback()
            # Let the runtime-start callback schedule and start the listener
            # before this short-lived composition fixture stops PHOS.
            await asyncio.sleep(.02)
            stop_event.set()

    class FakeMcpHttpServer:
        def __init__(self, agent_service, *, host, port, path, authenticator=None, activity_tracker=None):
            self.agent_service, self.host, self.port, self.path = agent_service, host, port, path
            self.started, self.stopped = False, False
            created.append(self)
        async def serve(self):
            self.started = True
            while not self.stopped:
                await asyncio.sleep(0)
        async def stop(self): self.stopped = True

    runtime = Runtime()
    monkeypatch.setattr(main, "build_application", lambda **kwargs: runtime)
    monkeypatch.setattr("robot.mcp.McpHttpServer", FakeMcpHttpServer)
    monkeypatch.setattr(main, "_install_shutdown_handlers", lambda *args: None)

    asyncio.run(main.async_main(config=RuntimeConfig(mcp_enabled=True, mcp_port=8123, mcp_path="/robot-mcp")))

    assert len(created) == 1
    assert created[0].host == "127.0.0.1" and created[0].port == 8123 and created[0].path == "/robot-mcp"
    assert created[0].agent_service._application is runtime._application_service
    assert created[0].stopped


def test_normal_startup_does_not_create_an_mcp_server_when_mcp_is_disabled(monkeypatch):
    from robot import main
    from robot.core import RobotCore
    from robot.core.behavior_engine import BehaviorEngine

    class Runtime:
        def __init__(self):
            self.core = RobotCore()
            self._behavior_engine = BehaviorEngine(self.core.events)
            self.callbacks = []

        def register_started_callback(self, callback):
            self.callbacks.append(callback)

        async def run(self, stop_event):
            for callback in self.callbacks:
                callback()
            await asyncio.sleep(0)
            stop_event.set()

    created = []

    class FakeMcpHttpServer:
        def __init__(self, *_args, **_kwargs):
            created.append(self)

    monkeypatch.setattr(main, "build_application", lambda **kwargs: Runtime())
    monkeypatch.setattr("robot.mcp.McpHttpServer", FakeMcpHttpServer)
    monkeypatch.setattr(main, "_install_shutdown_handlers", lambda *args: None)

    asyncio.run(main.async_main(config=RuntimeConfig(mcp_enabled=False)))

    assert created == []
