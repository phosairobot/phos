"""Exercise the installed workstation camera adapter without physical hardware."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
import tempfile
import sys
from types import SimpleNamespace

import cv2
import numpy as np

workspace = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
import robot
from robot.vision.camera_factory import create_camera_provider, selected_camera_provider

installed_module = Path(robot.__file__).resolve()
if installed_module.is_relative_to(workspace):
    raise RuntimeError(f"PHOS imported from the source checkout: {installed_module}")
if cv2.__version__ == "":
    raise RuntimeError("The installed OpenCV wheel did not report a version.")
if selected_camera_provider("auto") != "opencv":
    raise RuntimeError("A hosted workstation runner selected the Raspberry Pi camera provider.")

frame = np.zeros((480, 640, 3), dtype=np.uint8)
frame[0, 0] = [7, 33, 241]


class Capture:
    released = False

    def isOpened(self):
        return True

    def set(self, _property, _value):
        return True

    def read(self):
        return True, frame.copy()

    def getBackendName(self):
        return "MOCK"

    def release(self):
        self.released = True


capture = Capture()
sys.modules["cv2"] = SimpleNamespace(
    VideoCapture=lambda *_args: capture,
    CAP_PROP_READ_TIMEOUT_MSEC=1,
    CAP_PROP_FRAME_WIDTH=2,
    CAP_PROP_FRAME_HEIGHT=3,
    CAP_AVFOUNDATION=99,
)


async def exercise():
    provider = create_camera_provider("auto", "auto")
    await provider.start()
    received = await provider.capture_frame()
    actual = provider.actual_resolution
    await provider.stop()
    if actual != (640, 480):
        raise RuntimeError(f"Unexpected negotiated frame size: {actual}")
    if received[0, 0].tolist() != [7, 33, 241]:
        raise RuntimeError("OpenCV provider did not preserve the BGR frame bytes")
    if not capture.released:
        raise RuntimeError("OpenCV provider did not release its camera")


asyncio.run(exercise())
print(f"installed workstation camera adapter passed: {installed_module}; OpenCV {cv2.__version__}; mocked frame 640x480 BGR")


async def degraded_vision_startup():
    from robot.config import RuntimeConfig
    from robot.launcher import initialize_user_config
    from robot.runtime import build_runtime
    from robot.ui import MemoryEyeDisplay
    from robot.vision.camera import CameraProviderUnavailable

    class UnavailableVision:
        stopped = False

        async def start(self):
            raise CameraProviderUnavailable("controlled unavailable camera")

        async def stop(self):
            self.stopped = True

    with tempfile.TemporaryDirectory(prefix="PHOS degraded Vision ") as temporary:
        root = Path(temporary)
        config, _ = initialize_user_config(root / "phos.yaml")
        document = config.to_dict()
        document["vision"]["camera_preview"]["enabled"] = True
        config = RuntimeConfig.from_dict(document, base_dir=root)
        vision = UnavailableVision()
        runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay(), vision_pipeline=vision)
        ready_callbacks = []
        runtime.register_started_callback(lambda: ready_callbacks.append(True))
        await runtime.start()
        status = runtime._startup.document()
        if not runtime.core.is_running or not ready_callbacks or not vision.stopped:
            raise RuntimeError("An unavailable optional camera prevented runtime readiness or cleanup")
        if (status["overall_state"] != "degraded"
                or status["components"]["vision"]["state"] != "degraded"
                or "controlled unavailable camera" not in status["components"]["vision"]["reason"]):
            raise RuntimeError("Unavailable camera startup was not represented as degraded Vision")
        await runtime.stop()


asyncio.run(degraded_vision_startup())
print("installed runtime optional-Vision startup isolation passed")
