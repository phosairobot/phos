# SPDX-License-Identifier: Apache-2.0
"""Select a camera adapter without importing or probing camera SDKs."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

from .camera import CameraProviderUnavailable, Picamera2CameraProvider
from .opencv_camera import OpenCVCameraProvider

_DEVICE_TREE_MODEL_PATHS = (
    Path("/proc/device-tree/model"),
    Path("/sys/firmware/devicetree/base/model"),
)


def is_raspberry_pi() -> bool:
    """Detect Raspberry Pi hardware from its device-tree model, not CPU type."""
    if not sys.platform.startswith("linux"):
        return False
    for path in _DEVICE_TREE_MODEL_PATHS:
        try:
            if "raspberry pi" in path.read_text(encoding="utf-8", errors="replace").lower():
                return True
        except OSError:
            continue
    return False


def selected_camera_provider(configured: str) -> str:
    """Resolve `auto` to Picamera2 on Pi and OpenCV elsewhere."""
    if configured == "auto":
        return "picamera2" if is_raspberry_pi() else "opencv"
    if configured not in {"picamera2", "opencv"}:
        raise ValueError(f"Unsupported camera provider: {configured}")
    return configured


def require_camera_provider_platform(configured: str) -> str:
    """Fail fast when the selected provider is not supported on this host."""
    selected = selected_camera_provider(configured)
    if selected == "picamera2" and not is_raspberry_pi():
        raise CameraProviderUnavailable(
            "Picamera2 camera capture is available only on supported Raspberry Pi Linux systems. "
            "Select automatic or OpenCV camera capture for a workstation webcam."
        )
    return selected


def require_camera_provider_dependencies(configured: str) -> str:
    """Check optional workstation SDK availability without opening a device."""
    selected = require_camera_provider_platform(configured)
    if selected == "opencv" and importlib.util.find_spec("cv2") is None:
        raise CameraProviderUnavailable(
            "Workstation webcam support is not installed. Install PHOS with its optional [webcam] extra, "
            "then retry Camera Preview."
        )
    return selected


def create_camera_provider(configured: str, resolution, *, capture_fps: float = 15.0):
    """Create the configured provider; hardware and optional SDKs stay lazy."""
    # Construction is side-effect-free so unsupported/misconfigured camera
    # providers cannot stop PHOS from creating the rest of its runtime.
    selected = selected_camera_provider(configured)
    if selected == "picamera2":
        return Picamera2CameraProvider(resolution)
    return OpenCVCameraProvider(resolution, capture_fps=capture_fps)
