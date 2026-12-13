# SPDX-License-Identifier: Apache-2.0
"""Raspberry Pi Camera adapter."""

from __future__ import annotations

import asyncio
from concurrent.futures import Future
from threading import Event, Lock, Thread
import sys
from typing import Any, Tuple

from .provider import CameraProvider


class CameraProviderUnavailable(RuntimeError):
    """The configured camera provider cannot run on this host or device."""


def require_supported_camera_host() -> None:
    """Reject the Raspberry Pi adapter before lifecycle code waits on runtime work."""
    if not sys.platform.startswith("linux"):
        raise CameraProviderUnavailable(
            "Camera Preview is unavailable on this platform. PHOS currently supports camera capture "
            "through Picamera2 on supported Raspberry Pi systems; disable Camera Preview or use PHOS "
            "on a supported Raspberry Pi."
        )


class Picamera2CameraProvider(CameraProvider):
    """Capture 640x480 BGR arrays through Picamera2.

    Picamera2 is imported only when the adapter starts, allowing the rest of
    the project and its tests to run on non-Raspberry Pi machines.
    """

    STARTUP_TIMEOUT_SECONDS = 15.0

    def __init__(
        self,
        resolution: Tuple[int, int] = (640, 480),
        *,
        startup_timeout_seconds: float = STARTUP_TIMEOUT_SECONDS,
    ) -> None:
        if resolution[0] <= 0 or resolution[1] <= 0:
            raise ValueError("Camera resolution values must be positive.")
        if startup_timeout_seconds <= 0:
            raise ValueError("startup_timeout_seconds must be positive.")
        self._resolution = resolution
        self._camera: Any = None
        self._startup_timeout = startup_timeout_seconds
        self._startup_thread: Thread | None = None
        self._startup_cancelled: Event | None = None
        self._startup_lock = Lock()

    async def start(self) -> None:
        if self._camera is not None:
            return
        # This adapter is intentionally the Raspberry Pi camera adapter.  Do
        # not let its hardware SDK probe or initialize on workstation systems:
        # camera preview is optional and must fail before touching runtime
        # lifecycle state when this provider cannot be used.
        require_supported_camera_host()
        try:
            from picamera2 import Picamera2
        except ImportError as error:
            raise CameraProviderUnavailable(
                "Camera Preview is unavailable because Picamera2 is not installed. Install the optional "
                "Raspberry Pi camera dependencies on a supported Raspberry Pi, or disable Camera Preview."
            ) from error

        with self._startup_lock:
            if self._startup_thread is not None and self._startup_thread.is_alive():
                raise CameraProviderUnavailable(
                    "A previous camera initialization is still stopping. PHOS remains available; wait for it "
                    "to finish before trying Camera Preview again."
                )
            cancelled = Event()
            completed: Future = Future()
            self._startup_cancelled = cancelled

            def initialize() -> None:
                camera = None
                try:
                    camera = Picamera2()
                    configuration = camera.create_preview_configuration(
                        # On the supported Picamera2 build RGB888 produces BGR
                        # array bytes, preserving the OpenCV-facing contract.
                        main={"size": self._resolution, "format": "RGB888"}
                    )
                    camera.configure(configuration)
                    camera.start()
                    with self._startup_lock:
                        if cancelled.is_set():
                            close_camera, camera = camera, None
                        else:
                            completed.set_result(camera)
                            camera = None
                            close_camera = None
                    if close_camera is not None:
                        close_camera.close()
                except BaseException as error:
                    with self._startup_lock:
                        if not completed.done():
                            completed.set_exception(error)
                    if camera is not None:
                        camera.close()

            worker = Thread(target=initialize, name="phos-picamera-start", daemon=True)
            self._startup_thread = worker
            worker.start()

        wrapped = asyncio.wrap_future(completed)
        try:
            camera = await asyncio.wait_for(asyncio.shield(wrapped), timeout=self._startup_timeout)
        except asyncio.TimeoutError as error:
            self._cancel_startup(completed, cancelled)
            raise CameraProviderUnavailable(
                "Camera initialization timed out. PHOS remains available; check the camera connection and "
                "permissions before retrying."
            ) from error
        except asyncio.CancelledError:
            self._cancel_startup(completed, cancelled)
            raise
        except Exception as error:
            raise CameraProviderUnavailable(
                "Camera Preview could not initialize the Raspberry Pi camera. Check that the camera is "
                "connected, enabled, and permitted for PHOS, then retry."
            ) from error
        if camera is None:
            raise CameraProviderUnavailable("Camera initialization was cancelled before it became available.")
        self._camera = camera

    def _cancel_startup(self, completed: Future, cancelled: Event) -> None:
        """Cancel ownership and close a camera if startup completed at the timeout boundary."""
        camera = None
        with self._startup_lock:
            cancelled.set()
            if completed.done() and not completed.cancelled():
                try:
                    camera = completed.result()
                except BaseException:
                    pass
        if camera is not None:
            camera.close()

    async def capture_frame(self) -> Any:
        if self._camera is None:
            raise RuntimeError("Camera provider has not been started.")
        return await asyncio.to_thread(self._camera.capture_array, "main")

    async def stop(self) -> None:
        if self._startup_cancelled is not None:
            self._startup_cancelled.set()
        if self._camera is None:
            return
        camera = self._camera
        self._camera = None
        try:
            await asyncio.to_thread(camera.stop)
        finally:
            await asyncio.to_thread(camera.close)
