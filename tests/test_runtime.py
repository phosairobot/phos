import asyncio
import logging
import yaml
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from robot.core import RobotCore, RobotState
from robot.hardware.controller_protocol import ControllerMessage
from robot.core.behavior_engine import BehaviorEngine
from robot.runtime import PhosRuntime, RuntimeConfig, build_runtime
from robot.services.application import PhosApplicationService
from robot.ui.state_effects import StateEffectResolver
from robot.ui import FaceExpression, MemoryEyeDisplay, VisualAccent
from robot.vision import ExpressionObservation, ExpressionSmoother, FaceRegion, VisionPipeline
from robot.vision.camera import CameraProviderUnavailable, Picamera2CameraProvider


class FakeFrame:
    shape = (480, 640, 3)

    def __getitem__(self, item):
        return item


def test_object_awareness_status_reports_configuration_without_initializing_model():
    class Coordinator:
        def status(self):
            return {"closed": False, "busy": False, "detector_initialized": False, "last_error": None}
    runtime = object.__new__(PhosRuntime)
    runtime._config = SimpleNamespace(object_awareness_enabled=True)
    runtime._object_awareness = Coordinator()
    assert runtime.object_awareness_status() == {
        "state": "ready", "enabled": True, "model": "configured",
        "backend": "OpenCV DNN / NanoDet", "reason": None,
    }


def test_object_awareness_live_toggle_reuses_existing_vision_and_closes_previous(monkeypatch, tmp_path):
    import robot.runtime as runtime_module
    from robot.config import ConfigRepository
    class Detector:
        created = []
        def __init__(self, *_args, **_kwargs): self.loaded = False; self.closed = False; self.__class__.created.append(self)
        def load(self): self.loaded = True; return self
        def close(self): self.closed = True
        def detect(self, _frame): return []
    monkeypatch.setattr(runtime_module, "NanoDetDetector", Detector)
    model = tmp_path / "nanodet.onnx"; model.write_bytes(b"model")
    document = RuntimeConfig.from_file().to_dict()
    document["logging"]["file"] = None
    document["object_awareness"].update(enabled=False, model_path=str(model))
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    runtime = object.__new__(PhosRuntime)
    runtime._config = config
    runtime._vision_pipeline = object()
    runtime._object_awareness = None
    runtime._object_awareness_lock = asyncio.Lock()
    runtime._object_awareness_tasks = set()
    runtime._stopping = False
    runtime._started = True
    # Reproduce an installed deployment whose default discovery path is absent:
    # live updates must use the already-owned in-memory configuration instead.
    monkeypatch.setattr(ConfigRepository, "document", lambda _self: (_ for _ in ()).throw(FileNotFoundError("missing default config")))

    async def exercise():
        document = config.to_dict()
        document["object_awareness"]["enabled"] = True
        enabled = RuntimeConfig.from_dict(document, base_dir=config._base_dir)
        await runtime._apply_object_awareness(enabled)
        coordinator = runtime._object_awareness
        assert coordinator is not None and runtime._vision_pipeline is coordinator._pipeline
        assert runtime.object_awareness_status()["model"] == "configured"
        await runtime._apply_object_awareness(config)
        assert runtime._object_awareness is None
        return coordinator
    coordinator = asyncio.run(exercise())
    # Live enablement publishes the coordinator without loading OpenCV DNN;
    # model initialization is deferred to the first authorized observation.
    assert Detector.created == []
    assert coordinator.status()["closed"]


def test_runtime_freshness_check_publishes_one_edge_triggered_sensor_transition():
    class Sensor:
        def __init__(self): self.status = "available"
        def snapshot(self):
            return {"status": self.status, "available": self.status == "available", "measurements": {}}

    async def exercise():
        core = RobotCore(); sensor = Sensor()
        display = SimpleNamespace(background_status=lambda: {})
        runtime = PhosRuntime(core, BehaviorEngine(core.events), display,
                              config=RuntimeConfig(), sensor_service=sensor)
        application = PhosApplicationService(runtime)
        received = []
        application.subscribe_semantic_events(lambda event: received.append(event.document()))
        application._establish_semantic_system_baseline()
        sensor.status = "stale"
        await runtime._check_sensor_freshness()
        await runtime._check_sensor_freshness()
        sensor.status = "available"
        await runtime._check_sensor_freshness()
        return [event for event in received if event["type"] == "environment_availability_changed"]

    events = asyncio.run(exercise())
    assert [(event["payload"]["previous"], event["payload"]["current"]) for event in events] == [
        ("available", "stale"), ("stale", "available")]


def test_build_runtime_forwards_controller_lifecycle_and_ens160_telemetry_to_air_quality(tmp_path):
    config = replace(RuntimeConfig.from_file(), hardware_controller_enabled=True,
                         ens160_enabled=True, ens160_provider="controller", log_file=tmp_path / "phos.log")
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    controller, air = runtime._controller, runtime._air_quality_service

    async def exercise():
        controller._new_session()
        await controller._message(ControllerMessage(
            "sensor_status", {"sensor": "ens160", "validity": 0, "compensation_active": True}))
        await controller._message(ControllerMessage(
            "sensor_update", {"sensor": "eco2", "value": 400, "unit": "ppm"}))
        await controller._message(ControllerMessage(
            "sensor_update", {"sensor": "tvoc", "value": 0, "unit": "ppb"}))

    asyncio.run(exercise())
    assert air.snapshot()["measurement_usable"]["eco2_ppm"]
    assert air.snapshot()["measurement_usable"]["tvoc_ppb"]
    controller._session_retired_sink(1)
    assert not air.snapshot()["measurement_usable"]["eco2_ppm"]


def test_build_runtime_keeps_aht21_usable_while_ens160_warms_up(tmp_path):
    config = replace(RuntimeConfig.from_file(), hardware_controller_enabled=True,
                     ens160_enabled=True, ens160_provider="controller", log_file=tmp_path / "phos.log")
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    controller = runtime._controller

    async def exercise():
        controller._new_session()
        await controller._message(ControllerMessage(
            "sensor_status", {"sensor": "ens160", "validity": 1, "compensation_active": False}))
        await controller._message(ControllerMessage(
            "sensor_update", {"sensor": "aht21_temperature", "value": 23.5, "unit": "c"}))
        await controller._message(ControllerMessage(
            "sensor_update", {"sensor": "humidity", "value": 51.0, "unit": "%rh"}))

    asyncio.run(exercise())
    status = runtime.sensor_status()
    assert status["ens160"]["status"] == "warming_up"
    assert not status["ens160"]["available"]
    assert {key: value for key, value in status["aht21"].items()
            if key != "measurement_age_seconds"} == {
        "status": "available", "available": True,
        "measurements": {"temperature_c": 23.5, "humidity_percent": 51.0},
        "measurement_usable": {"temperature_c": True, "humidity_percent": True},
        "measurement_fresh": {"temperature_c": True, "humidity_percent": True},
        "source": "controller",
    }
    assert all(age < 1 for age in status["aht21"]["measurement_age_seconds"].values())


def test_build_runtime_serializes_fresh_controller_sensor_families(tmp_path):
    config = replace(RuntimeConfig.from_file(), hardware_controller_enabled=True,
                     environmental_enabled=True, environmental_provider="controller",
                     ens160_enabled=True, ens160_provider="controller",
                     imu_enabled=True, imu_provider="controller", log_file=tmp_path / "phos.log")
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    controller = runtime._controller

    async def exercise():
        controller._new_session()
        frames = (
            ControllerMessage("sensor_update", {"sensor": "temperature", "value": 22.25, "unit": "c"}),
            ControllerMessage("sensor_update", {"sensor": "pressure", "value": 1007.5, "unit": "hpa"}),
            ControllerMessage("sensor_status", {"sensor": "ens160", "validity": 1, "compensation_active": False}),
            ControllerMessage("sensor_update", {"sensor": "aht21_temperature", "value": 23.5, "unit": "c"}),
            ControllerMessage("sensor_update", {"sensor": "humidity", "value": 51.0, "unit": "%rh"}),
            ControllerMessage("sensor_status", {"sensor": "ens160", "validity": 0, "compensation_active": True}),
            ControllerMessage("sensor_update", {"sensor": "eco2", "value": 500, "unit": "ppm"}),
            ControllerMessage("sensor_update", {"sensor": "tvoc", "value": 12, "unit": "ppb"}),
            ControllerMessage("sensor_update", {"sensor": "aqi", "value": 2, "unit": "index"}),
            ControllerMessage("motion_update", {"state": "moving", "intensity": "low"}),
        )
        for frame in frames:
            await controller._message(frame)

    asyncio.run(exercise())
    sensors = runtime.sensor_status()
    assert sensors["environmental"]["available"]
    assert sensors["environmental"]["measurements"] == {
        "temperature_c": 22.25, "pressure_hpa": 1007.5, "humidity_percent": 51.0}
    assert sensors["aht21"]["available"]
    assert sensors["aht21"]["measurements"] == {"temperature_c": 23.5, "humidity_percent": 51.0}
    assert {field: sensors["ens160"]["measurement_usable"][field]
            for field in ("eco2_ppm", "tvoc_ppb", "aqi_uba")} == {
                "eco2_ppm": True, "tvoc_ppb": True, "aqi_uba": True}
    assert sensors["ens160"]["measurements"] == {"eco2_ppm": 500, "tvoc_ppb": 12, "aqi_uba": 2}
    assert sensors["imu"]["available"] and sensors["imu"]["motion_state"] == "moving"


def test_controller_motion_update_reaches_current_runtime_snapshot_and_rejects_retired_session(tmp_path):
    config = replace(RuntimeConfig.from_file(), hardware_controller_enabled=True,
                     imu_enabled=True, imu_provider="controller", log_file=tmp_path / "phos.log")
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    controller = runtime._controller

    async def exercise():
        from robot.services.application import PhosApplicationService

        runtime._loop = asyncio.get_running_loop()
        application = PhosApplicationService(runtime)
        events = []
        application.subscribe(events.append)
        await runtime._behavior_engine.start()
        try:
            controller._new_session()
            await controller._message(ControllerMessage("orientation_update", {
                "acceleration_m_s2": {"x": 0.0, "y": 0.0, "z": 9.8},
                "angular_velocity_dps": {"x": 0.0, "y": 0.0, "z": 0.0},
            }))
            await controller._message(ControllerMessage("motion_update", {"state": "moving", "intensity": "medium"}))
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            assert application.motion()["motion_state"] == "moving"
            assert runtime.application_status()["visual"]["motion_state"] == "moving"
            motion_event = [event for event in events if event["type"] == "motion_state_changed"][-1]
            assert motion_event["payload"]["motion_state"] == "moving"
            assert motion_event["payload"]["motion_intensity"] == "medium"
            controller._session_retired_sink(1)
            await asyncio.sleep(0)
            await asyncio.sleep(0)
            controller._imu_update_sink(ControllerMessage("motion_update", {"state": "moving", "intensity": "high"}), 1)
            assert application.motion()["status"] == "unavailable"
            assert runtime.application_status()["visual"]["motion_state"] == "still"
        finally:
            await runtime._behavior_engine.stop()

    asyncio.run(exercise())


class FakeCamera:
    def __init__(self, *, fail=False, block=False):
        self.fail = fail
        self.block = block
        self.started = False
        self.stopped = False
        self.captures = 0
        self.release = asyncio.Event()

    async def start(self):
        self.started = True

    async def capture_frame(self):
        self.captures += 1
        if self.fail:
            raise RuntimeError("camera unavailable")
        if self.block:
            await self.release.wait()
        return FakeFrame()

    async def stop(self):
        self.stopped = True
        self.release.set()


class FakeFaceDetector:
    def __init__(self, faces):
        self.faces = faces

    async def detect(self, frame):
        return self.faces


class FakeExpressionProvider:
    def __init__(self, observation):
        self.observation = observation
        self.calls = 0

    async def classify(self, face_crop):
        self.calls += 1
        return self.observation


class FailingInitialDrawDisplay(MemoryEyeDisplay):
    def __init__(self):
        super().__init__()
        self.closed = False

    def draw(self, frame):
        raise RuntimeError("display unavailable")

    def draw_startup(self, *, state, message, image_path=None, title="PHOS", subtitle="Starting..."):
        raise RuntimeError("display unavailable")

    def close(self):
        self.closed = True


def test_runtime_shutdown_stops_the_voice_session_before_teardown():
    class VoiceSession:
        def __init__(self): self.cancelled = None
        def status(self): return {"listening": True}
        async def stop(self, *, cancelled=False): self.cancelled = cancelled

    runtime = build_runtime(eye_display=MemoryEyeDisplay())
    voice = VoiceSession()
    runtime._voice_session = voice
    asyncio.run(runtime.stop())
    assert voice.cancelled is True


def _runtime_with_sound_config(tmp_path, *, sound_file=None):
    from robot.config import load_document

    document = load_document()
    document["startup"]["ready_sound"]["enabled"] = True
    document["startup"]["ready_sound"]["file"] = sound_file
    runtime = build_runtime(config=RuntimeConfig.from_file(), eye_display=MemoryEyeDisplay())
    runtime._config = RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)
    return runtime


def test_ready_sound_reports_missing_file(tmp_path, caplog):
    runtime = _runtime_with_sound_config(tmp_path, sound_file="missing.wav")
    runtime._play_ready_sound()
    assert "reason=file_not_found" in caplog.text
    assert runtime._ready_sound_played is False


def test_ready_sound_reports_missing_player(tmp_path, monkeypatch, caplog):
    runtime = _runtime_with_sound_config(tmp_path)
    monkeypatch.setattr("robot.runtime.shutil.which", lambda _player: None)
    runtime._play_ready_sound()
    assert "reason=player_not_found" in caplog.text
    assert runtime._ready_sound_played is False


def test_ready_sound_preserves_failure_and_only_marks_success(tmp_path, monkeypatch, caplog):
    runtime = _runtime_with_sound_config(tmp_path)
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr("robot.runtime.shutil.which", lambda _player: "/usr/bin/aplay")
    monkeypatch.setattr("robot.runtime.subprocess.run", lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="ALSA error"))
    runtime._play_ready_sound()
    assert "returncode=1" in caplog.text
    assert "ALSA error" in caplog.text
    assert runtime._ready_sound_played is False

    monkeypatch.setattr("robot.runtime.subprocess.run", lambda *args, **kwargs: SimpleNamespace(returncode=0, stdout="", stderr=""))
    runtime._play_ready_sound()
    assert runtime._ready_sound_played is True


def make_vision(events, camera, *, faces=None, observation=None):
    return VisionPipeline(
        camera,
        FakeFaceDetector([FaceRegion(100, 100, 120, 120)] if faces is None else faces),
        FakeExpressionProvider(observation or ExpressionObservation("happy", 0.9, (("happy", 0.9), ("neutral", 0.1)))),
        ExpressionSmoother(minimum_observations=1),
        events=events,
        capture_interval_seconds=0.002,
        detection_interval_seconds=0.002,
        expression_interval_seconds=0.002,
    )


def make_face_tracking(events, camera, *, faces=None):
    return VisionPipeline(
        camera,
        FakeFaceDetector([FaceRegion(440, 120, 80, 120)] if faces is None else faces),
        None,
        None,
        events=events,
        capture_interval_seconds=0.002,
        detection_interval_seconds=0.002,
        expression_interval_seconds=0.002,
    )


def test_runtime_starts_and_stops_vision_camera_and_display():
    async def exercise():
        camera = FakeCamera()
        display = MemoryEyeDisplay()
        runtime = build_runtime(eye_display=display, vision_factory=lambda events: make_vision(events, camera))
        await runtime.start()
        await asyncio.sleep(0.02)
        await runtime.stop()
        return runtime, camera, display

    runtime, camera, display = asyncio.run(exercise())
    assert not runtime.core.is_running
    assert camera.started and camera.stopped
    assert display.frames


def test_apply_state_effects_replaces_semantic_resolver_without_rendering():
    display = MemoryEyeDisplay()
    runtime = build_runtime(eye_display=display)
    initial_frames = list(display.frames)
    config = RuntimeConfig(state_effects_enabled=True, state_effects_preset="subtle", state_effects_reduce_motion=False)

    runtime.apply_state_effects(config)
    subtle = runtime._state_effects.resolve(RobotState.THINKING)
    runtime.apply_state_effects(RuntimeConfig(state_effects_enabled=True, state_effects_preset="expressive",
                                              state_effects_reduce_motion=True))
    expressive_reduced = runtime._state_effects.resolve(RobotState.THINKING)

    assert isinstance(runtime._state_effects, StateEffectResolver)
    assert expressive_reduced.intensity > subtle.intensity
    assert expressive_reduced.motion_scale == 0
    assert display.frames == initial_frames


def test_reloading_iris_appearance_updates_running_renderer_without_restarting_runtime(tmp_path):
    import json
    from robot.config import load_document
    from robot.lifecycle import LifecycleService

    class StableVision:
        def __init__(self):
            self.started = False
            self.stopped = False
            self.release = asyncio.Event()

        async def start(self):
            self.started = True

        async def stop(self):
            self.stopped = True
            self.release.set()

        async def wait(self):
            await self.release.wait()

        def configure_preview(self, enabled):
            self.preview_enabled = enabled

    async def exercise():
        document = load_document()
        document["display"]["iris_color"] = "cyan"
        document["startup"]["ready_sound"]["enabled"] = False
        path = tmp_path / "phos.yaml"
        path.write_text(yaml.safe_dump(document, sort_keys=False))
        config = RuntimeConfig.from_file(path)
        display, vision = MemoryEyeDisplay(), StableVision()
        runtime = build_runtime(config=config, eye_display=display, vision_pipeline=vision)
        renderer = runtime._eye_render_loop._renderer
        behavior = runtime._behavior_engine
        await runtime.start()
        service = LifecycleService(path, config, log_level_setter=lambda _level: None)
        service.register_appearance_applier(runtime.apply_appearance)
        service.register_camera_preview_applier(runtime.apply_camera_preview)
        document["display"]["iris_color"] = "violet"
        document["vision"]["camera_preview"]["position"] = "top_left"
        path.write_text(yaml.safe_dump(document, sort_keys=False))
        result = await asyncio.to_thread(service.execute, "reload")
        await asyncio.sleep(.25)
        applied = display.frames[-1].iris_color
        still_running = runtime.core.is_running and vision.started and not vision.stopped
        same_renderer = runtime._eye_render_loop._renderer is renderer
        same_behavior = runtime._behavior_engine is behavior
        same_vision = runtime._vision_pipeline is vision
        selected_theme = renderer.iris_color
        selected_preview_position = runtime._eye_render_loop._preview_settings.position
        await runtime.stop()
        return result, applied, still_running, same_renderer, same_behavior, same_vision, selected_theme, selected_preview_position

    result, applied, still_running, same_renderer, same_behavior, same_vision, selected_theme, selected_preview_position = asyncio.run(exercise())
    assert result["applied"] == ["display.iris_color", "vision.camera_preview.position"]
    assert applied != "#28CEEB"  # Selected violet theme with the current semantic tint.
    assert selected_theme == "#A670F5"
    assert selected_preview_position == "top_left"
    assert still_running and same_renderer and same_behavior and same_vision


def test_face_tracking_config_builds_camera_pipeline_without_expression_model():
    runtime = build_runtime(
        config=RuntimeConfig(face_tracking_enabled=True),
        eye_display=MemoryEyeDisplay(),
    )

    assert runtime._vision_pipeline is not None
    assert runtime._vision_pipeline._expression_provider is None


def test_ferplus_runtime_configuration_builds_a_grayscale_expression_provider(tmp_path):
    model = tmp_path / "test.onnx"
    model.write_bytes(b"model-file-placeholder")
    runtime = build_runtime(
        config=RuntimeConfig(
            expression_model_path=model,
            expression_labels=(
                "neutral",
                "happiness",
                "surprise",
                "sadness",
                "anger",
                "disgust",
                "fear",
                "contempt",
            ),
            expression_input_size=(64, 64),
            expression_scale=1.0,
            expression_mean=(0.0, 0.0, 0.0),
            expression_swap_rb=False,
            expression_grayscale=True,
        ),
        eye_display=MemoryEyeDisplay(),
    )

    provider = runtime._vision_pipeline._expression_provider
    assert provider._input_size == (64, 64)
    assert provider._scale == 1.0
    assert provider._swap_rb is False
    assert provider._grayscale is True


def test_stable_vision_observation_reaches_behavior_engine_and_renderer():
    async def exercise():
        display = MemoryEyeDisplay()
        runtime = build_runtime(
            config=RuntimeConfig(base_visual_source="state"),
            eye_display=display,
            vision_factory=lambda events: make_vision(events, FakeCamera()),
        )
        await runtime.start()
        await asyncio.sleep(0.9)
        state = runtime._behavior_engine.face_state
        await runtime.stop()
        return state, display

    state, display = asyncio.run(exercise())
    assert state.expression is FaceExpression.HAPPY
    assert state.accent is VisualAccent.WARM
    assert 0.0 < state.reaction_strength <= 0.90
    assert len(display.frames) >= 2


def test_face_tracking_reaches_behavior_engine_without_expression_reactions():
    async def exercise():
        display = MemoryEyeDisplay()
        runtime = build_runtime(
            eye_display=display,
            vision_factory=lambda events: make_face_tracking(events, FakeCamera()),
        )
        await runtime.start()
        async def wait_for_gaze():
            while True:
                state = runtime._behavior_engine.face_state
                if state.pupil_x > 0.3 and state.pupil_y < -0.1 and len(display.frames) >= 2:
                    return state
                await asyncio.sleep(.01)
        try:
            state = await asyncio.wait_for(wait_for_gaze(), timeout=1)
        finally:
            await runtime.stop()
        return state, display

    state, display = asyncio.run(exercise())
    assert state.expression is FaceExpression.NEUTRAL
    assert state.pupil_x > 0.3
    assert state.pupil_y < -0.1
    assert len(display.frames) >= 2


def test_sleeping_state_overrides_stable_vision_reaction():
    async def exercise():
        runtime = build_runtime(
            eye_display=MemoryEyeDisplay(),
            vision_factory=lambda events: make_vision(events, FakeCamera()),
        )
        await runtime.start()
        await runtime.core.transition_to(RobotState.SLEEPING)
        await asyncio.sleep(0.03)
        state = runtime._behavior_engine.face_state
        await runtime.stop()
        return state

    state = asyncio.run(exercise())
    assert state.expression is FaceExpression.SLEEPY


def test_no_face_condition_keeps_default_idle_face():
    async def exercise():
        runtime = build_runtime(
            eye_display=MemoryEyeDisplay(),
            vision_factory=lambda events: make_vision(events, FakeCamera(), faces=[]),
        )
        await runtime.start()
        await asyncio.sleep(0.02)
        state = runtime._behavior_engine.face_state
        await runtime.stop()
        return state

    state = asyncio.run(exercise())
    assert state.expression is FaceExpression.NEUTRAL


def test_renderer_keeps_updating_while_vision_capture_is_blocked():
    async def exercise():
        camera = FakeCamera(block=True)
        display = MemoryEyeDisplay()
        runtime = build_runtime(eye_display=display, vision_factory=lambda events: make_vision(events, camera))
        await runtime.start()
        await asyncio.sleep(0.08)
        frames = len(display.frames)
        await runtime.stop()
        return frames

    assert asyncio.run(exercise()) >= 2


def test_vision_failure_transitions_to_error_and_releases_camera():
    async def exercise():
        camera = FakeCamera(fail=True)
        runtime = build_runtime(
            config=RuntimeConfig(display_fps=30, fullscreen=False),
            eye_display=MemoryEyeDisplay(),
            vision_factory=lambda events: make_vision(events, camera),
        )
        await runtime.run(asyncio.Event())
        return runtime.core.state, camera

    state, camera = asyncio.run(exercise())
    assert state is RobotState.ERROR
    assert camera.stopped


def test_display_startup_failure_closes_display_and_rolls_back_core():
    async def exercise():
        display = FailingInitialDrawDisplay()
        runtime = build_runtime(eye_display=display)
        with pytest.raises(RuntimeError, match="display unavailable"):
            await runtime.start()
        return runtime, display

    runtime, display = asyncio.run(exercise())
    assert display.closed
    assert not runtime.core.is_running


def test_runtime_passes_configurable_margin_to_vision_pipeline():
    runtime = build_runtime(config=RuntimeConfig(face_tracking_enabled=True, expression_crop_margin=0.2),
                            eye_display=MemoryEyeDisplay())
    assert runtime._vision_pipeline._crop_margin == 0.2


@pytest.mark.parametrize('margin', [-0.1, 0.6, float('nan'), float('inf')])
def test_runtime_rejects_invalid_crop_margin(margin):
    with pytest.raises(ValueError, match='expression_crop_margin'):
        RuntimeConfig(expression_crop_margin=margin)


@pytest.mark.parametrize("cancel", [False, True])
def test_partial_vision_startup_releases_camera_and_core(cancel):
    async def exercise():
        entered = asyncio.Event()
        class StartingCamera(FakeCamera):
            async def start(self):
                self.started = True
                entered.set()
                if cancel:
                    await asyncio.Event().wait()
                raise RuntimeError("camera startup failed")
        camera = StartingCamera()
        runtime = build_runtime(eye_display=MemoryEyeDisplay(),
                                vision_factory=lambda events: make_vision(events, camera))
        task = asyncio.create_task(runtime.start())
        await entered.wait()
        if cancel:
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else RuntimeError):
            await task
        assert camera.stopped and not runtime.core.is_running
        assert not runtime._unsubscribers
    asyncio.run(exercise())


def test_unavailable_optional_vision_startup_keeps_runtime_available_and_can_retry():
    class RecoveringCamera(FakeCamera):
        attempts = 0
        async def start(self):
            self.attempts += 1
            if self.attempts == 1:
                raise CameraProviderUnavailable("camera permission is unavailable")
            self.started = True

    async def exercise():
        camera = RecoveringCamera()
        document = RuntimeConfig.from_file().to_dict()
        document["logging"]["file"] = None
        document["vision"]["camera_preview"]["enabled"] = True
        config = RuntimeConfig.from_dict(document, base_dir=Path.cwd())
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay(),
                                vision_factory=lambda events: make_vision(events, camera))
        callbacks = []
        runtime.register_started_callback(lambda: callbacks.append("ready"))

        await runtime.start()
        assert runtime.core.is_running
        assert runtime._eye_render_loop._task is not None
        assert callbacks == ["ready"]
        assert not runtime._vision_started
        assert runtime._config.camera_preview_enabled
        status = runtime._startup.document()
        assert status["overall_state"] == "degraded"
        assert status["components"]["vision"]["state"] == "degraded"
        assert "camera permission" in status["components"]["vision"]["reason"]
        assert camera.stopped

        # A retry through the same runtime lifecycle succeeds once access is
        # available. Persisted user intent was not erased by the failed start.
        await runtime._reconcile_vision_preview()
        assert runtime._vision_started and camera.started
        assert runtime._startup.document()["components"]["vision"]["state"] == "ready"
        await runtime.stop()


    asyncio.run(exercise())


def test_picamera_provider_rejects_non_linux_before_import_or_device_access(monkeypatch):
    import robot.vision.camera as camera_module
    import robot.vision.camera_factory as camera_factory

    monkeypatch.setattr(camera_module, "sys", SimpleNamespace(platform="darwin"))
    monkeypatch.setattr(camera_factory.sys, "platform", "darwin")
    monkeypatch.setattr(camera_factory, "_DEVICE_TREE_MODEL_PATHS", ())
    provider = Picamera2CameraProvider()

    with pytest.raises(CameraProviderUnavailable, match="unavailable on this platform"):
        asyncio.run(provider.start())

    assert provider._camera is None

    candidate = replace(RuntimeConfig.from_file(), camera_provider="picamera2",
                        camera_preview_enabled=True, log_file=None)
    runtime = build_runtime(config=candidate, eye_display=MemoryEyeDisplay())
    with pytest.raises(CameraProviderUnavailable, match="available only on supported Raspberry Pi"):
        runtime.apply_camera_preview(candidate)
    assert runtime._loop is None


def test_runtime_camera_activation_failure_leaves_next_preview_update_usable(tmp_path, monkeypatch):
    from robot.config import load_document
    from robot.lifecycle import LifecycleService
    import robot.runtime as runtime_module

    monkeypatch.setattr(runtime_module, "require_camera_provider_dependencies",
                        lambda _provider: (_ for _ in ()).throw(
                            CameraProviderUnavailable("controlled camera unavailable")))

    async def exercise():
        document = load_document()
        document["startup"]["ready_sound"]["enabled"] = False
        path = tmp_path / "phos.yaml"
        config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
        config.save(path)
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
        await runtime.start()
        lifecycle = LifecycleService(path, config, log_level_setter=lambda _level: None)
        lifecycle.register_camera_preview_applier(runtime.apply_camera_preview)

        failed_document = config.to_dict()
        failed_document["vision"]["camera_preview"]["enabled"] = True
        failed = await asyncio.wait_for(asyncio.to_thread(
            lifecycle.apply_runtime_settings,
            RuntimeConfig.from_dict(failed_document, base_dir=tmp_path)), timeout=2)
        assert not failed["ok"]
        assert "Camera Preview could not be activated" in failed["error"]
        assert runtime.core.is_running

        recovered_document = RuntimeConfig.from_file(path).to_dict()
        recovered_document["vision"]["camera_preview"]["position"] = "top_left"
        recovered = await asyncio.wait_for(asyncio.to_thread(
            lifecycle.apply_runtime_settings,
            RuntimeConfig.from_dict(recovered_document, base_dir=tmp_path)), timeout=2)
        assert recovered["ok"]
        await runtime.stop()

    asyncio.run(exercise())


def test_camera_preview_lifecycle_bridge_cancels_after_bounded_wait(monkeypatch):
    import concurrent.futures
    import robot.runtime as runtime_module

    class TimedOutFuture:
        cancelled = False

        def result(self, *, timeout):
            assert timeout == .01
            raise concurrent.futures.TimeoutError

        def cancel(self):
            self.cancelled = True

    future = TimedOutFuture()
    runtime = build_runtime(config=replace(RuntimeConfig.from_file(), camera_preview_enabled=True, log_file=None),
                            eye_display=MemoryEyeDisplay())
    runtime._loop = object()
    runtime._started = True
    monkeypatch.setattr(runtime_module, "CAMERA_PREVIEW_APPLY_TIMEOUT_SECONDS", .01)
    def submit(coroutine, _loop):
        coroutine.close()
        return future
    monkeypatch.setattr(runtime_module.asyncio, "run_coroutine_threadsafe", submit)
    monkeypatch.setattr(runtime_module, "require_camera_provider_dependencies", lambda _provider: "opencv")
    with pytest.raises(RuntimeError, match="Camera Preview activation timed out"):
        runtime.apply_camera_preview(runtime._config)
    assert future.cancelled
