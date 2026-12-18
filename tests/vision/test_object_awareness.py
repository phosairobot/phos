import asyncio
from datetime import datetime, timezone
import logging
from types import SimpleNamespace
import pytest
from robot.vision.object_awareness import (ObjectAwarenessCoordinator, ObjectAwarenessBusy,
    ObjectAwarenessFailure, ObjectAwarenessTimeout, ObjectAwarenessUnavailable)

class Pipe:
    def __init__(self, freshness="fresh"): self.value=SimpleNamespace(frame=object(),captured_at_utc=datetime(2025,1,1,tzinfo=timezone.utc),age_ms=20,freshness=freshness)
    def latest_frame(self): return self.value
class Detector:
    def __init__(self, gate=None): self.gate=gate; self.calls=0; self.closed=False
    def detect(self, _):
        self.calls+=1
        if self.gate: self.gate.wait()
        return [SimpleNamespace(label="car",confidence=.9)]
    def close(self): self.closed=True

def test_observation_metadata_and_single_factory():
    async def run():
        made=[]; c=ObjectAwarenessCoordinator(Pipe(),lambda: made.append(Detector()) or made[-1]); value=await c.observe(); await c.close(); return value,made
    value,made=asyncio.run(run()); assert value.objects[0].label=="car" and value.age_ms==20 and len(made)==1 and made[0].closed

def test_stale_and_missing_frame_are_unavailable():
    async def run():
        c=ObjectAwarenessCoordinator(Pipe("stale"),Detector)
        with pytest.raises(ObjectAwarenessUnavailable): await c.observe()
        await c.close()
    asyncio.run(run())

def test_timeout_keeps_slot_until_native_finishes():
    async def run():
        import threading
        gate=threading.Event(); d=Detector(gate); c=ObjectAwarenessCoordinator(Pipe(),lambda:d,timeout_seconds=.01)
        with pytest.raises(ObjectAwarenessTimeout): await c.observe()
        with pytest.raises(ObjectAwarenessBusy): await c.observe()
        gate.set(); await asyncio.sleep(0)
        await asyncio.sleep(.01); assert (await c.observe()).objects
        await c.close()
    asyncio.run(run())


def test_close_does_not_block_event_loop_on_timed_out_native_operation():
    async def run():
        import threading
        gate = threading.Event()
        detector = Detector(gate)
        c = ObjectAwarenessCoordinator(Pipe(), lambda: detector, timeout_seconds=.01)
        with pytest.raises(ObjectAwarenessTimeout):
            await c.observe()
        started = asyncio.get_running_loop().time()
        await c.close()
        assert asyncio.get_running_loop().time() - started < .1
        assert c.status()["closed"]
        gate.set()
        for _ in range(100):
            if detector.closed:
                break
            await asyncio.sleep(.01)
        assert detector.closed
    asyncio.run(run())


def test_late_native_failure_after_timeout_is_retrieved_and_cleaned(caplog):
    async def run():
        import threading
        gate = threading.Event()
        detector = Detector(gate)
        def fail_after_gate(_frame):
            gate.wait()
            raise RuntimeError("native inference failed")
        detector.detect = fail_after_gate
        c = ObjectAwarenessCoordinator(Pipe(), lambda: detector, timeout_seconds=.01)
        with pytest.raises(ObjectAwarenessTimeout):
            await c.observe()
        await c.close()
        gate.set()
        for _ in range(100):
            if detector.closed:
                break
            await asyncio.sleep(.01)
        assert detector.closed
    with caplog.at_level(logging.WARNING, logger="robot.vision.object_awareness"):
        asyncio.run(run())
    assert "native inference failed after request completion" in caplog.text
    assert "Future exception was never retrieved" not in caplog.text

def test_status_is_non_invasive_and_sanitizes_failure_details():
    async def run():
        def failed(_): raise RuntimeError("/private/model-path must not leak")
        detector = Detector(); detector.detect = failed
        coordinator = ObjectAwarenessCoordinator(Pipe(), lambda: detector)
        assert coordinator.status() == {"closed": False, "busy": False, "detector_initialized": False, "last_error": None}
        with pytest.raises(Exception): await coordinator.observe()
        status = coordinator.status()
        assert status["detector_initialized"] and status["last_error"] == "Model inference failed."
        await coordinator.close()
        assert coordinator.status()["closed"]
    asyncio.run(run())


def test_prepare_initializes_once_and_invalid_factory_is_sanitized():
    class Loadable(Detector):
        def __init__(self): super().__init__(); self.loaded = 0
        def load(self): self.loaded += 1; return self
    async def run():
        detector = Loadable()
        coordinator = ObjectAwarenessCoordinator(Pipe(), lambda: detector)
        await coordinator.prepare(); await coordinator.prepare()
        assert detector.loaded == 1 and coordinator.status()["detector_initialized"]
        await coordinator.close()
        invalid = ObjectAwarenessCoordinator(Pipe(), lambda: (_ for _ in ()).throw(RuntimeError("/secret/model")))
        with pytest.raises(ObjectAwarenessFailure): await invalid.prepare()
        assert invalid.status()["last_error"] == "Model initialization failed."
        await invalid.close()
    asyncio.run(run())
