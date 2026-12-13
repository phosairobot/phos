"""Exercise the installed workstation camera adapter without physical hardware."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path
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
