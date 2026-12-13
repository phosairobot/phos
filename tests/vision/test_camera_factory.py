"""Provider selection preserves Pi capture and enables workstation webcams."""
from pathlib import Path
import pytest

from robot.vision.camera import CameraProviderUnavailable, Picamera2CameraProvider
from robot.vision.camera_factory import (
    create_camera_provider,
    is_raspberry_pi,
    require_camera_provider_dependencies,
    require_camera_provider_platform,
    selected_camera_provider,
)
from robot.vision.opencv_camera import OpenCVCameraProvider


@pytest.mark.parametrize("machine_platform", ["darwin", "win32"])
def test_auto_selects_opencv_on_workstation(monkeypatch, machine_platform):
    import robot.vision.camera_factory as factory

    monkeypatch.setattr(factory.sys, "platform", machine_platform)
    monkeypatch.setattr(factory, "_DEVICE_TREE_MODEL_PATHS", ())
    assert selected_camera_provider("auto") == "opencv"
    assert isinstance(create_camera_provider("auto", "auto"), OpenCVCameraProvider)


@pytest.mark.parametrize("machine", ["x86_64", "aarch64"])
def test_auto_selects_opencv_on_generic_linux_architectures(monkeypatch, machine):
    import robot.vision.camera_factory as factory

    monkeypatch.setattr(factory.sys, "platform", "linux")
    monkeypatch.setattr(factory, "_DEVICE_TREE_MODEL_PATHS", ())
    monkeypatch.setattr("platform.machine", lambda: machine)
    assert selected_camera_provider("auto") == "opencv"
    assert isinstance(create_camera_provider("auto", (640, 480)), OpenCVCameraProvider)


def test_device_tree_identifies_raspberry_pi_and_auto_preserves_picamera2(monkeypatch):
    import robot.vision.camera_factory as factory

    class ModelPath:
        def read_text(self, **_kwargs):
            return "Raspberry Pi 3 Model B Rev 1.2\x00"

    monkeypatch.setattr(factory.sys, "platform", "linux")
    monkeypatch.setattr(factory, "_DEVICE_TREE_MODEL_PATHS", (ModelPath(),))
    assert is_raspberry_pi()
    assert selected_camera_provider("auto") == "picamera2"
    assert isinstance(create_camera_provider("auto", (640, 480)), Picamera2CameraProvider)


def test_explicit_provider_overrides_automatic_selection(monkeypatch):
    import robot.vision.camera_factory as factory

    monkeypatch.setattr(factory.sys, "platform", "darwin")
    monkeypatch.setattr(factory, "_DEVICE_TREE_MODEL_PATHS", ())
    assert selected_camera_provider("picamera2") == "picamera2"
    assert selected_camera_provider("opencv") == "opencv"
    with pytest.raises(CameraProviderUnavailable, match="Picamera2 camera capture is available only"):
        require_camera_provider_platform("picamera2")


def test_missing_workstation_dependency_is_rejected_without_opening_a_camera(monkeypatch):
    import robot.vision.camera_factory as factory

    monkeypatch.setattr(factory.sys, "platform", "darwin")
    monkeypatch.setattr(factory, "_DEVICE_TREE_MODEL_PATHS", ())
    monkeypatch.setattr(factory.importlib.util, "find_spec", lambda _name: None)
    with pytest.raises(CameraProviderUnavailable, match=r"optional \[webcam\] extra"):
        require_camera_provider_dependencies("auto")


def test_non_raspberry_pi_linux_is_not_misclassified_by_architecture(monkeypatch):
    import robot.vision.camera_factory as factory

    monkeypatch.setattr(factory.sys, "platform", "linux")
    monkeypatch.setattr(factory, "_DEVICE_TREE_MODEL_PATHS", (Path("/path/that/does/not/exist"),))
    assert not is_raspberry_pi()
