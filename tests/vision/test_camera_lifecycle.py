"""Picamera2 resource ownership tested without the vendor package or hardware."""
import asyncio
import sys
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest

from robot.vision.camera import CameraProviderUnavailable, Picamera2CameraProvider


@pytest.mark.parametrize("failure", ["configure", "start", "stop"])
def test_camera_closes_after_driver_failure(monkeypatch, failure):
    import robot.vision.camera as camera_module

    monkeypatch.setattr(camera_module, "sys", SimpleNamespace(platform="linux"))
    calls = []
    def record(name):
        calls.append(name)
        if name == failure:
            raise RuntimeError(name)
    driver = SimpleNamespace(create_preview_configuration=lambda **kw: {},
                             configure=lambda config: record("configure"),
                             start=lambda: record("start"), stop=lambda: record("stop"),
                             camera_configuration=lambda: {"main": {"size": (640, 480)}},
                             close=lambda: record("close"))
    monkeypatch.setitem(sys.modules, "picamera2", SimpleNamespace(Picamera2=lambda: driver))
    async def exercise():
        camera = Picamera2CameraProvider()
        if failure == "stop":
            await camera.start()
            with pytest.raises(RuntimeError, match="stop"):
                await camera.stop()
        else:
            with pytest.raises(CameraProviderUnavailable, match="could not initialize"):
                await camera.start()
        await camera.stop()  # Repeated shutdown must not reuse the closed driver.
        if failure != "stop":
            await asyncio.to_thread(camera._startup_thread.join, 1)
        assert camera._camera is None
    asyncio.run(exercise())
    assert calls[-1] == "close" and calls.count("close") == 1


def test_camera_provider_preserves_picamera_bgr_capture_bytes(monkeypatch):
    import robot.vision.camera as camera_module

    monkeypatch.setattr(camera_module, "sys", SimpleNamespace(platform="linux"))
    captured = np.array([[[0, 0, 255], [255, 0, 0], [0, 255, 0]]], dtype=np.uint8)
    configurations = []
    driver = SimpleNamespace(
        create_preview_configuration=lambda **kwargs: configurations.append(kwargs) or kwargs,
        configure=lambda _config: None,
        start=lambda: None,
        camera_configuration=lambda: {"main": {"size": (3, 1)}},
        stop=lambda: None,
        close=lambda: None,
        capture_array=lambda stream: captured,
    )
    monkeypatch.setitem(sys.modules, "picamera2", SimpleNamespace(Picamera2=lambda: driver))

    async def exercise():
        camera = Picamera2CameraProvider((3, 1))
        await camera.start()
        frame = await camera.capture_frame()
        await camera.stop()
        return frame

    frame = asyncio.run(exercise())
    assert configurations == [{"main": {"size": (3, 1), "format": "RGB888"}}]
    np.testing.assert_array_equal(frame, captured)
    # BGR representation of pure red, pure blue, and pure green respectively.
    assert frame[0].tolist() == [[0, 0, 255], [255, 0, 0], [0, 255, 0]]


def test_missing_picamera_dependency_is_reported_without_starting_hardware(monkeypatch):
    import builtins
    import robot.vision.camera as camera_module

    monkeypatch.setattr(camera_module, "sys", SimpleNamespace(platform="linux"))
    original_import = builtins.__import__

    def no_picamera(name, *args, **kwargs):
        if name == "picamera2":
            raise ImportError("optional dependency unavailable")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_picamera)

    with pytest.raises(CameraProviderUnavailable, match="Picamera2 is not installed"):
        asyncio.run(Picamera2CameraProvider().start())


def test_camera_start_timeout_does_not_block_loop_or_leave_duplicate_start(monkeypatch):
    import robot.vision.camera as camera_module

    monkeypatch.setattr(camera_module, "sys", SimpleNamespace(platform="linux"))
    entered, release, closed = Event(), Event(), Event()

    class SlowCamera:
        def __init__(self):
            entered.set()
            release.wait()

        def create_preview_configuration(self, **kwargs):
            return kwargs

        def configure(self, _configuration):
            pass

        def start(self):
            pass

        def camera_configuration(self):
            return {"main": {"size": (640, 480)}}

        def stop(self):
            pass

        def close(self):
            closed.set()

    monkeypatch.setitem(sys.modules, "picamera2", SimpleNamespace(Picamera2=SlowCamera))

    async def exercise():
        camera = Picamera2CameraProvider(startup_timeout_seconds=0.02)
        started = asyncio.Event()

        async def tick():
            await asyncio.sleep(0.06)
            started.set()

        ticker = asyncio.create_task(tick())
        with pytest.raises(CameraProviderUnavailable, match="initialization timed out"):
            await camera.start()
        assert await asyncio.to_thread(entered.wait, 1)
        await ticker
        assert started.is_set()
        with pytest.raises(CameraProviderUnavailable, match="still stopping"):
            await camera.start()
        await camera.stop()
        release.set()
        assert await asyncio.to_thread(closed.wait, 1)

    asyncio.run(exercise())


@pytest.mark.parametrize("resolution,expected_request", [
    ("auto", (640, 480)),
    ((800, 600), (800, 600)),
])
def test_camera_resolution_auto_and_explicit_are_negotiated(
        monkeypatch, caplog, resolution, expected_request):
    import robot.vision.camera as camera_module

    monkeypatch.setattr(camera_module, "sys", SimpleNamespace(platform="linux"))
    requests = []
    driver = SimpleNamespace(
        create_preview_configuration=lambda **kwargs: requests.append(kwargs["main"]["size"]) or kwargs,
        configure=lambda _config: None,
        start=lambda: None,
        camera_configuration=lambda: {"main": {"size": (640, 360)}},
        stop=lambda: None,
        close=lambda: None,
    )
    monkeypatch.setitem(sys.modules, "picamera2", SimpleNamespace(Picamera2=lambda: driver))

    async def exercise():
        provider = Picamera2CameraProvider(resolution)
        await provider.start()
        assert provider.actual_resolution == (640, 360)
        await provider.stop()

    asyncio.run(exercise())
    assert requests == [expected_request]
    assert "Camera negotiated 640x360" in caplog.text


def test_unsupported_explicit_resolution_retries_real_time_default(monkeypatch):
    import robot.vision.camera as camera_module

    monkeypatch.setattr(camera_module, "sys", SimpleNamespace(platform="linux"))
    requests = []

    def configure(configuration):
        if configuration["main"]["size"] == (1920, 1080):
            raise ValueError("unsupported output size")

    driver = SimpleNamespace(
        create_preview_configuration=lambda **kwargs: requests.append(kwargs["main"]["size"]) or kwargs,
        configure=configure,
        start=lambda: None,
        camera_configuration=lambda: {"main": {"size": (640, 480)}},
        stop=lambda: None,
        close=lambda: None,
    )
    monkeypatch.setitem(sys.modules, "picamera2", SimpleNamespace(Picamera2=lambda: driver))

    async def exercise():
        provider = Picamera2CameraProvider((1920, 1080))
        await provider.start()
        assert provider.actual_resolution == (640, 480)
        await provider.stop()

    asyncio.run(exercise())
    assert requests == [(1920, 1080), (640, 480)]
