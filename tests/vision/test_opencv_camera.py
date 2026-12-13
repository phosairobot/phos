"""OpenCV webcam lifecycle tests use fake native captures and no hardware."""
import asyncio
import builtins
import gc
import os
from threading import Event
from types import SimpleNamespace
import sys

import numpy as np
import pytest

from robot.vision.opencv_camera import OpenCVCameraProvider
from robot.vision.provider import FaceRegion
from robot.vision.pipeline import VisionPipeline


class FakeCapture:
    def __init__(self, *, opened=True, frame=None, requested_ok=True):
        self.opened = opened
        self.frame = frame if frame is not None else np.zeros((480, 640, 3), dtype=np.uint8)
        self.requested_ok = requested_ok
        self.settings = []
        self.released = False

    def isOpened(self):
        return self.opened

    def set(self, property_id, value):
        self.settings.append((property_id, value))
        if property_id in (2, 3) and value not in (640, 480):
            return self.requested_ok
        return True

    def read(self):
        return True, self.frame

    def release(self):
        self.released = True


def fake_cv2(capture, *, extra=None):
    class Encoded:
        def tobytes(self):
            return b"jpeg"

        def __len__(self):
            return 4

    return SimpleNamespace(
        VideoCapture=lambda *_args: capture,
        CAP_PROP_READ_TIMEOUT_MSEC=1,
        CAP_PROP_FRAME_WIDTH=2,
        CAP_PROP_FRAME_HEIGHT=3,
        CAP_AVFOUNDATION=99,
        IMWRITE_JPEG_QUALITY=4,
        INTER_AREA=5,
        imencode=lambda *_args: (True, Encoded()),
        **(extra or {}),
    )


def test_auto_webcam_requests_realtime_target_and_reports_actual_bgr_frame(monkeypatch, caplog):
    frame = np.zeros((360, 640, 3), dtype=np.uint8)
    frame[0, 0] = [9, 20, 230]  # BGR bytes are passed through unchanged.
    capture = FakeCapture(frame=frame)
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2(capture))

    async def exercise():
        provider = OpenCVCameraProvider()
        await provider.start()
        result = await provider.capture_frame()
        assert provider.actual_resolution == (640, 360)
        await provider.stop()
        return result

    result = asyncio.run(exercise())
    np.testing.assert_array_equal(result, frame)
    assert (2, 640) in capture.settings and (3, 480) in capture.settings
    assert "Webcam negotiated 640x360" in caplog.text
    assert capture.released


def test_macos_selects_avfoundation_explicitly_and_reports_backend(monkeypatch, caplog):
    import robot.vision.opencv_camera as opencv_camera

    calls = []
    capture = FakeCapture()
    capture.getBackendName = lambda: "AVFOUNDATION"
    fake = fake_cv2(capture)
    def open_capture(*args):
        calls.append((args, os.environ.get("OPENCV_AVFOUNDATION_SKIP_AUTH")))
        return capture
    fake.VideoCapture = open_capture
    monkeypatch.setitem(sys.modules, "cv2", fake)
    monkeypatch.setattr(opencv_camera.sys, "platform", "darwin")
    monkeypatch.delenv("OPENCV_AVFOUNDATION_SKIP_AUTH", raising=False)
    caplog.set_level("INFO")

    async def exercise():
        provider = OpenCVCameraProvider()
        await provider.start()
        await provider.stop()

    asyncio.run(exercise())
    assert calls == [((0, 99), "1")]
    assert os.environ.get("OPENCV_AVFOUNDATION_SKIP_AUTH") is None
    assert "backend=AVFoundation" in caplog.text
    assert "backend=AVFOUNDATION" in caplog.text


def test_explicit_webcam_resolution_falls_back_when_backend_rejects_it(monkeypatch, caplog):
    capture = FakeCapture(requested_ok=False)
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2(capture))

    async def exercise():
        provider = OpenCVCameraProvider((1920, 1080))
        await provider.start()
        assert provider.actual_resolution == (640, 480)
        await provider.stop()

    asyncio.run(exercise())
    assert capture.settings[-2:] == [(2, 640), (3, 480)]
    assert "retrying the PHOS real-time target" in caplog.text


def test_unavailable_webcam_is_a_clear_bounded_provider_failure(monkeypatch):
    capture = FakeCapture(opened=False)
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2(capture))

    with pytest.raises(RuntimeError, match="default webcam is unavailable"):
        asyncio.run(OpenCVCameraProvider(startup_timeout_seconds=.2).start())
    assert capture.released


def test_missing_opencv_extra_is_reported_without_crashing_runtime(monkeypatch):
    original_import = builtins.__import__

    def missing_cv2(name, *args, **kwargs):
        if name == "cv2":
            raise ImportError("not installed")
        return original_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "cv2", raising=False)
    monkeypatch.setattr(builtins, "__import__", missing_cv2)
    with pytest.raises(RuntimeError, match=r"\[webcam\] extra"):
        asyncio.run(OpenCVCameraProvider(startup_timeout_seconds=.2).start())


def test_blocked_webcam_open_does_not_block_loop_and_late_open_is_released(monkeypatch):
    entered, finish_open, released, ticked = Event(), Event(), Event(), asyncio.Event()

    class SlowCapture:
        def __init__(self):
            entered.set()
            finish_open.wait()
            self.inner = FakeCapture()

        def __getattr__(self, name):
            return getattr(self.inner, name)

        def release(self):
            released.set()
            self.inner.release()

    monkeypatch.setitem(sys.modules, "cv2", fake_cv2(SimpleNamespace()))
    sys.modules["cv2"].VideoCapture = lambda *_args: SlowCapture()

    async def exercise():
        provider = OpenCVCameraProvider(startup_timeout_seconds=.03, shutdown_timeout_seconds=.03)

        async def tick():
            await asyncio.sleep(.06)
            ticked.set()

        timer = asyncio.create_task(tick())
        with pytest.raises(RuntimeError, match="timed out"):
            await provider.start()
        assert await asyncio.to_thread(entered.wait, 1)
        await timer
        assert ticked.is_set()
        with pytest.raises(RuntimeError, match="still stopping"):
            await provider.start()
        finish_open.set()
        assert await asyncio.to_thread(released.wait, 1)

    asyncio.run(exercise())


def test_timed_out_webcam_start_retrieves_late_worker_exception(monkeypatch):
    entered, finish_open, released = Event(), Event(), Event()
    loop_errors = []

    class FailedLateCapture:
        def __init__(self):
            entered.set()
            finish_open.wait()
        def isOpened(self):
            raise RuntimeError("native open failed after timeout")
        def release(self):
            released.set()

    fake = fake_cv2(SimpleNamespace())
    fake.VideoCapture = lambda *_args: FailedLateCapture()
    monkeypatch.setitem(sys.modules, "cv2", fake)

    async def exercise():
        loop = asyncio.get_running_loop()
        loop.set_exception_handler(lambda _loop, context: loop_errors.append(context))
        provider = OpenCVCameraProvider(startup_timeout_seconds=.03, shutdown_timeout_seconds=.03)
        with pytest.raises(RuntimeError, match="timed out during videocapture_open"):
            await provider.start()
        assert await asyncio.to_thread(entered.wait, 1)
        finish_open.set()
        await asyncio.to_thread(provider._thread.join, 1)
        assert await asyncio.to_thread(released.wait, 1)
        await asyncio.sleep(0)
        gc.collect()
        assert not any("Future exception was never retrieved" in str(item.get("message"))
                       for item in loop_errors)
        assert provider._startup.cancelled()

    asyncio.run(exercise())


def test_timed_out_frame_read_cannot_publish_a_late_startup_frame(monkeypatch):
    entered, finish_read = Event(), Event()

    class LateFrameCapture(FakeCapture):
        def read(self):
            entered.set()
            finish_read.wait()
            return True, self.frame

    capture = LateFrameCapture()
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2(capture))

    async def exercise():
        provider = OpenCVCameraProvider(startup_timeout_seconds=.03, shutdown_timeout_seconds=.03)
        with pytest.raises(RuntimeError, match="timed out during first_frame"):
            await provider.start()
        assert await asyncio.to_thread(entered.wait, 1)
        finish_read.set()
        await asyncio.to_thread(provider._thread.join, 1)
        assert provider._latest_frame is None
        assert provider.actual_resolution is None
        assert capture.released

    asyncio.run(exercise())


def test_opencv_provider_frames_flow_through_existing_pipeline_and_snapshot(monkeypatch):
    frame = np.zeros((480, 640, 3), dtype=np.uint8)
    frame[:, :, 0] = 77
    capture = FakeCapture(frame=frame)
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2(capture))

    class Detector:
        async def detect(self, _frame):
            return (FaceRegion(10, 20, 100, 100),)

    async def exercise():
        camera = OpenCVCameraProvider()
        pipeline = VisionPipeline(camera, Detector(), None, None, preview_enabled=True)
        await camera.start()
        result = await pipeline.process_once(timestamp=1.0)
        latest = pipeline.latest_frame()
        snapshot = pipeline.camera_snapshot()
        preview = pipeline.preview_snapshot
        await pipeline.stop()
        return result, latest, snapshot, preview

    result, latest, snapshot, preview = asyncio.run(exercise())
    assert latest.frame.shape == (480, 640, 3)
    assert latest.frame[0, 0].tolist() == [77, 0, 0]
    assert snapshot.jpeg == b"jpeg"
    assert preview.frame.shape == (480, 640, 3)
