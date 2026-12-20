import asyncio
from dataclasses import replace
from types import SimpleNamespace

import pytest

from robot.core import BehaviorEngine, Event, EventBus, RobotState, STATE_CHANGED
from robot.core.agent_visual_state import EyeIntent
from robot.ui.state import BlinkPhase, FaceExpression, FaceState
from robot.ui.eyes import EyeRenderer
from robot.services import AgentApplicationService, AgentIdentity, AgentProfile, AgentPermissionDenied
from robot.services.application import ApplicationError, PhosApplicationService
from robot.core.runtime import RobotCore


def gaze(x=1, y=-1, duration_ms=1000, transition_ms=200):
    return EyeIntent.validate("gaze", dict(x=x, y=y, duration_ms=duration_ms, transition_ms=transition_ms))


def pupil(scale=1.5):
    return EyeIntent.validate("pupil", dict(scale=scale, duration_ms=800, transition_ms=200))


@pytest.mark.parametrize("kind,values", [
    ("gaze", dict(x=1.01, y=0, duration_ms=1000, transition_ms=200)),
    ("gaze", dict(x=True, y=0, duration_ms=1000, transition_ms=200)),
    ("gaze", dict(x=float("nan"), y=0, duration_ms=1000, transition_ms=200)),
    ("gaze", dict(x=0, y=float("inf"), duration_ms=1000, transition_ms=200)),
    ("gaze", dict(x=0, y=0, duration_ms=5001, transition_ms=200)),
    ("gaze", dict(x=0, y=0, duration_ms=250, transition_ms=200)),
    ("pupil", dict(scale=1.51, duration_ms=1000, transition_ms=200)),
    ("pupil", dict(scale=.49, duration_ms=1000, transition_ms=200)),
    ("pupil", dict(scale="1", duration_ms=1000, transition_ms=200)),
    ("blink", dict(count=4, interval_ms=350)),
    ("blink", dict(count=1, interval_ms=349)),
    ("blink", dict(count=1.0, interval_ms=350)),
    ("blink", dict(count=1, interval_ms=350, source="fake")),
])
def test_validation(kind, values):
    with pytest.raises(ValueError):
        EyeIntent.validate(kind, values)


def test_transition_expiry_compose_and_latest_intent_wins():
    now = [0.]
    engine = BehaviorEngine(EventBus(), clock=lambda: now[0])
    engine._state = FaceState(pupil_x=.2, pupil_y=.2)
    assert engine.request_eye_intent("a", gaze())["accepted"]
    assert engine.request_eye_intent("a", pupil())["accepted"]
    assert engine.face_state.pupil_x == .2
    now[0] = .1
    assert engine.face_state.pupil_x == pytest.approx(.6)
    assert engine.face_state.pupil_scale == pytest.approx(1.25)
    now[0] = .3
    assert engine.face_state.pupil_x == 1
    assert engine.face_state.pupil_y == -1
    assert engine.face_state.pupil_scale == 1.5
    engine.request_eye_intent("b", gaze(-1, 0))
    engine.clear_eye_intents("a")
    now[0] = .6
    assert engine.face_state.pupil_x == -1
    assert engine.face_state.pupil_scale == 1
    now[0] = 1.2
    assert engine.face_state.pupil_x == pytest.approx(-.4)
    now[0] = 1.31
    engine._advance_blink(now[0])
    assert engine.face_state.pupil_x == .2
    assert not engine._eye_intents


@pytest.mark.parametrize("reason", ["administrative_overlay", "semantic_overlay"])
def test_protected_overlay_cancels_without_resurrection(reason):
    guard = [None]
    now = [0.]
    engine = BehaviorEngine(EventBus(), clock=lambda: now[0], eye_request_guard=lambda: guard[0])
    engine.request_eye_intent("a", gaze())
    now[0] = .4
    guard[0] = reason
    assert engine.face_state.pupil_x == 0
    engine._advance_blink(now[0])
    assert engine.request_eye_intent("b", gaze())["suppressed_by"] == reason
    guard[0] = None
    assert engine.face_state.pupil_x == 0


@pytest.mark.parametrize("state", [RobotState.ERROR, RobotState.SLEEPING, RobotState.SPEAKING])
def test_real_core_state_cancels_eye_intents(state):
    async def exercise():
        engine = BehaviorEngine(EventBus())
        engine.request_eye_intent("a", gaze())
        await engine._on_robot_state(Event(STATE_CHANGED, {"current": state.value}))
        assert not engine._eye_intents
        assert engine.request_eye_intent("a", gaze())["suppressed_by"] == state.value
        await engine._on_robot_state(Event(STATE_CHANGED, {"current": "idle"}))
        assert not engine._eye_intents
    asyncio.run(exercise())


def test_deliberate_blink_uses_normal_phases_and_does_not_queue():
    now = [0.]
    engine = BehaviorEngine(EventBus(), clock=lambda: now[0], blink_interval=(3, 3))
    engine._next_blink_at = 100
    intent = EyeIntent.validate("blink", dict(count=2, interval_ms=350))
    assert engine.request_eye_intent("a", intent)["accepted"]
    for _ in range(100):
        assert engine.request_eye_intent("b", intent)["suppressed_by"] == "blink_busy"
    phases = []
    for t in (0, .08, .14, .26, .36, .44, .50, .62):
        now[0] = t
        engine._advance_blink(t)
        phases.append(engine.face_state.blink_phase)
    assert phases == [BlinkPhase.CLOSING, BlinkPhase.CLOSED, BlinkPhase.OPENING, BlinkPhase.OPEN] * 2
    assert not engine._eye_intents
    now[0] = 4
    engine._advance_blink(4)
    assert engine.face_state.blink_phase == BlinkPhase.CLOSING


@pytest.mark.parametrize("shape", ["classic_oval", "round", "expressive", "angular", "compact"])
@pytest.mark.parametrize("expression", list(FaceExpression))
def test_pupil_size_preserves_iris_margin_and_expression(shape, expression):
    base = FaceState(expression=expression, reaction_strength=1, pupil_x=1, pupil_y=-1)
    small = EyeRenderer(shape=shape).render(replace(base, pupil_scale=.5), timestamp=0)
    large = EyeRenderer(shape=shape).render(replace(base, pupil_scale=1.5), timestamp=0)
    for a, b in zip(small.eyes, large.eyes):
        assert a.iris_radius == b.iris_radius
        assert a.pupil_radius <= b.pupil_radius <= b.iris_radius
        assert b.pupil_radius == pytest.approx(3*a.pupil_radius)


@pytest.mark.parametrize("shape", ["classic_oval", "round", "expressive", "angular", "compact"])
def test_normalized_gaze_can_move_in_all_four_directions(shape):
    for x, y in ((-1, 0), (1, 0), (0, -1), (0, 1)):
        eye = EyeRenderer(shape=shape).render(FaceState(pupil_x=x, pupil_y=y), timestamp=0).eyes[0]
        if x:
            assert x * (eye.pupil_x - eye.center_x) > 0
        if y:
            assert y * (eye.pupil_y - eye.center_y) > 0


def test_round_partial_blink_reduces_aperture():
    renderer = EyeRenderer(shape="round")
    full = renderer.render(FaceState(), timestamp=0)
    partial = renderer.render(FaceState(blink_phase=BlinkPhase.CLOSING, blink_progress=.5), timestamp=.1)
    assert partial.eyes[0].radius_y < full.eyes[0].radius_y


def test_application_boundary_and_stop_cleanup():
    async def exercise():
        core = RobotCore()
        engine = BehaviorEngine(core.events)
        core.add_behavior(engine)
        await core.start()
        runtime = SimpleNamespace(core=core, _behavior_engine=engine, _loop=asyncio.get_running_loop(),
                                  eye_output_mode=lambda: "memory")
        app = PhosApplicationService(runtime)
        standard = AgentApplicationService(app, AgentIdentity("a", AgentProfile.STANDARD))
        observer = AgentApplicationService(app, AgentIdentity("b", AgentProfile.OBSERVER))
        anonymous = AgentApplicationService(app, AgentIdentity("anonymous-mcp", AgentProfile.STANDARD))
        values = dict(x=1, y=0, duration_ms=1000, transition_ms=200)
        try:
            assert (await standard.request_eye_intent("gaze", values))["output_mode"] == "memory"
            with pytest.raises(AgentPermissionDenied):
                await observer.request_eye_intent("gaze", values)
            with pytest.raises(ApplicationError, match="authenticated"):
                await anonymous.request_eye_intent("gaze", values)
            with pytest.raises(ApplicationError, match="finite"):
                await standard.request_eye_intent("gaze", {**values, "x": float("inf")})
            app.clear_agent_eye_intents("a")
            await asyncio.sleep(0)
            assert not engine._eye_intents
            await standard.request_eye_intent("gaze", values)
            await core.stop()
            assert not engine._eye_intents
            with pytest.raises(ApplicationError, match="not running"):
                await standard.request_eye_intent("gaze", values)
        finally:
            app.close()
            await core.stop()
    asyncio.run(exercise())
