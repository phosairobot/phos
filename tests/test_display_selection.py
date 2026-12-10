"""Display choice remains independent of simulation and preserves old configs."""
import asyncio
from pathlib import Path
import subprocess

import pytest

from robot.config import ConfigurationError, RuntimeConfig, load_document
import robot.ui.display_detection as display_detection
import robot.runtime as runtime_module
from robot.runtime import _configured_eye_display, build_runtime
from robot.ui import MemoryEyeDisplay, TkEyeDisplay


@pytest.mark.parametrize("simulation_enabled", [False, True])
@pytest.mark.parametrize("graphical_available,expected", [
    (True, TkEyeDisplay), (False, MemoryEyeDisplay),
])
def test_auto_selection_depends_only_on_graphical_availability(
        monkeypatch, simulation_enabled, graphical_available, expected):
    monkeypatch.setattr(runtime_module, "graphical_environment_available",
                        lambda **kwargs: graphical_available)
    config = RuntimeConfig(simulation_enabled=simulation_enabled,
                           simulation_scenario_file=(Path("simulation/scenarios/normal.json")
                                                     if simulation_enabled else None),
                           display_backend="auto")
    assert isinstance(_configured_eye_display(config.display_backend), expected)


def test_legacy_config_defaults_to_auto(tmp_path, monkeypatch):
    document = load_document()
    document["display"].pop("backend")
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)

    assert config.display_backend == "auto"
    monkeypatch.setattr(runtime_module, "graphical_environment_available", lambda **kwargs: False)
    assert isinstance(_configured_eye_display(config.display_backend), MemoryEyeDisplay)


def test_explicit_memory_skips_graphical_probe(monkeypatch):
    def fail_probe():
        raise AssertionError("explicit memory backend must not probe GUI")

    monkeypatch.setattr(runtime_module, "graphical_environment_available", fail_probe)
    assert isinstance(_configured_eye_display("memory"), MemoryEyeDisplay)


def test_explicit_tk_selects_tk_without_auto_probe(monkeypatch):
    def fail_probe():
        raise AssertionError("explicit Tk backend must not probe GUI")

    monkeypatch.setattr(runtime_module, "graphical_environment_available", fail_probe)
    assert isinstance(_configured_eye_display("tk"), TkEyeDisplay)


@pytest.mark.parametrize("failure", [
    subprocess.TimeoutExpired("python", 3),
    OSError("probe process terminated abnormally"),
])
def test_graphical_probe_failures_are_conservatively_unavailable(monkeypatch, failure):
    def fail(*args, **kwargs):
        raise failure

    monkeypatch.setattr(display_detection.subprocess, "run", fail)
    assert display_detection.graphical_environment_available() is False


@pytest.mark.parametrize("returncode", [1, -6])
def test_graphical_probe_handles_missing_tk_or_abnormal_exit(monkeypatch, returncode):
    monkeypatch.setattr(display_detection.subprocess, "run",
                        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], returncode))
    assert display_detection.graphical_environment_available() is False


def test_graphical_probe_success(monkeypatch):
    monkeypatch.setattr(display_detection.subprocess, "run",
                        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0))
    assert display_detection.graphical_environment_available() is True


def test_graphical_probe_uses_configured_fullscreen_mode(monkeypatch):
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(display_detection.subprocess, "run", run)
    assert display_detection.graphical_environment_available(fullscreen=False)
    assert "root.attributes(\"-fullscreen\", False)" in commands[0][2]


def test_non_simulation_can_select_bounded_memory_display():
    config = RuntimeConfig(simulation_enabled=False, display_backend="memory")
    display = _configured_eye_display(config.display_backend)

    assert isinstance(display, MemoryEyeDisplay)
    assert display._history_limit == 1


def test_display_backend_rejects_unknown_values(tmp_path):
    document = load_document()
    document["display"]["backend"] = "not-a-display"

    with pytest.raises(ConfigurationError, match="display.backend"):
        RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)


def test_runtime_starts_and_stops_without_simulation_or_gui(monkeypatch):
    monkeypatch.setattr(runtime_module, "graphical_environment_available", lambda **kwargs: False)
    config = RuntimeConfig(simulation_enabled=False, display_backend="auto",
                           mcp_enabled=False, startup_ready_sound_enabled=False)
    runtime = build_runtime(config=config)
    display = runtime._eye_render_loop._display
    assert isinstance(display, MemoryEyeDisplay)

    async def exercise():
        await runtime.start()
        assert runtime._started
        assert display.startup_frames
        await asyncio.sleep(.12)
        assert display.frames
        await runtime.stop()

    asyncio.run(exercise())

    assert not runtime._started
    assert len(display.frames) == 1
    assert runtime._simulation_providers == ()
