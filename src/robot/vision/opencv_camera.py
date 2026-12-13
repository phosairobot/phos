# SPDX-License-Identifier: Apache-2.0
"""Cross-platform webcam capture through the optional OpenCV wheel."""

from __future__ import annotations

import asyncio
from concurrent.futures import Future, InvalidStateError
import logging
import math
import os
import sys
from threading import Condition, Event, Lock, Thread
import time
from typing import Any, Tuple

from robot.config import _AUTO_CAMERA_RESOLUTION

from .camera import CameraProviderUnavailable
from .provider import CameraProvider

logger = logging.getLogger(__name__)
_AVFOUNDATION_OPEN_LOCK = Lock()


def _open_avfoundation_capture(cv2, device_index: int):
    """Avoid OpenCV's worker-thread prompt path; macOS TCC still gates capture."""
    with _AVFOUNDATION_OPEN_LOCK:
        previous = os.environ.get("OPENCV_AVFOUNDATION_SKIP_AUTH")
        logger.info(
            "macOS camera authorization=delegated_to_tcc (status_unavailable); OpenCV's worker-thread "
            "authorization prompt is skipped for this open only"
        )
        os.environ["OPENCV_AVFOUNDATION_SKIP_AUTH"] = "1"
        try:
            return cv2.VideoCapture(device_index, cv2.CAP_AVFOUNDATION)
        finally:
            if previous is None:
                os.environ.pop("OPENCV_AVFOUNDATION_SKIP_AUTH", None)
            else:
                os.environ["OPENCV_AVFOUNDATION_SKIP_AUTH"] = previous


class OpenCVCameraProvider(CameraProvider):
    """Own the default system webcam on a dedicated, bounded worker thread.

    OpenCV's VideoCapture methods are synchronous and some native camera
    backends can block. This provider owns every VideoCapture call on one
    daemon thread, publishes only the latest BGR frame, and bounds both startup
    and shutdown waits so camera behavior cannot block PHOS's event loop.
    """

    # Leave margin below the existing five-second lifecycle IPC deadline.
    STARTUP_TIMEOUT_SECONDS = 3.5
    SHUTDOWN_TIMEOUT_SECONDS = 2.0
    FRAME_MAX_AGE_SECONDS = 2.0
    MAX_CONSECUTIVE_READ_FAILURES = 5

    def __init__(
        self,
        resolution: Tuple[int, int] | str = "auto",
        *,
        device_index: int = 0,
        capture_fps: float = 15.0,
        startup_timeout_seconds: float = STARTUP_TIMEOUT_SECONDS,
        shutdown_timeout_seconds: float = SHUTDOWN_TIMEOUT_SECONDS,
    ) -> None:
        if resolution != "auto" and (
            not isinstance(resolution, (tuple, list)) or len(resolution) != 2
            or any(type(value) is not int or value <= 0 for value in resolution)
        ):
            raise ValueError("Camera resolution must be 'auto' or two positive integers.")
        if type(device_index) is not int or device_index < 0:
            raise ValueError("Camera device index must be a nonnegative integer.")
        if not math.isfinite(capture_fps) or capture_fps <= 0:
            raise ValueError("Camera capture_fps must be positive and finite.")
        if startup_timeout_seconds <= 0 or shutdown_timeout_seconds <= 0:
            raise ValueError("Camera startup and shutdown timeouts must be positive.")
        self._requested_resolution = resolution
        self._resolution = _AUTO_CAMERA_RESOLUTION if resolution == "auto" else tuple(resolution)
        self._device_index = device_index
        self._capture_interval = 1.0 / capture_fps
        self._startup_timeout = startup_timeout_seconds
        self._shutdown_timeout = shutdown_timeout_seconds
        self._thread: Thread | None = None
        self._stop_event: Event | None = None
        self._startup: Future | None = None
        self._condition = Condition(Lock())
        self._latest_frame: Any = None
        self._latest_frame_at = 0.0
        self._failure: CameraProviderUnavailable | None = None
        self.actual_resolution: Tuple[int, int] | None = None
        self._first_frame_logged = False
        self._startup_stage = "idle"
        self._startup_started_at = 0.0

    async def start(self) -> None:
        with self._condition:
            if self._thread is not None and self._thread.is_alive():
                if (self._startup is not None and self._startup.done() and not self._startup.cancelled()
                        and self._failure is None and self._latest_frame is not None):
                    return
                raise CameraProviderUnavailable(
                    "A previous webcam initialization is still stopping. PHOS remains available; wait before retrying."
                )
            stop_event, startup = Event(), Future()
            self._stop_event, self._startup = stop_event, startup
            self._latest_frame, self._latest_frame_at = None, 0.0
            self._failure, self.actual_resolution = None, None
            self._first_frame_logged = False
            self._startup_stage = "worker_start"
            self._startup_started_at = time.monotonic()
            self._thread = Thread(
                target=self._capture_worker, args=(stop_event, startup),
                name="phos-opencv-camera", daemon=True,
            )
            self._thread.start()

        wrapped = asyncio.wrap_future(startup)
        # A shielded wrapper can finish with an exception after this method
        # times out or is cancelled. Observe every terminal exception while
        # still allowing the active awaiter to receive it normally.
        wrapped.add_done_callback(_retrieve_future_exception)
        try:
            await asyncio.wait_for(asyncio.shield(wrapped), self._startup_timeout)
        except asyncio.TimeoutError as error:
            stop_event.set()
            startup.cancel()
            with self._condition:
                stage = self._startup_stage
                elapsed = time.monotonic() - self._startup_started_at
            logger.warning("Webcam startup timed out: provider=opencv stage=%s elapsed_s=%.3f limit_s=%.3f",
                           stage, elapsed, self._startup_timeout)
            raise CameraProviderUnavailable(
                f"Webcam initialization timed out during {stage}. PHOS remains available; "
                "check camera permissions and device access."
            ) from error
        except asyncio.CancelledError:
            stop_event.set()
            startup.cancel()
            raise
        except CameraProviderUnavailable:
            raise
        except Exception as error:
            raise CameraProviderUnavailable(
                "Webcam initialization failed. Check that the workstation-camera extra is installed, "
                "a camera is connected, and the operating system grants PHOS camera permission."
            ) from error

    def _capture_worker(self, stop_event: Event, startup: Future) -> None:
        capture = None
        stage_started_at = time.monotonic()
        try:
            self._set_startup_stage("opencv_import")
            stage_started_at = time.monotonic()
            try:
                import cv2
            except ImportError as error:
                raise CameraProviderUnavailable(
                    "Webcam support is not installed. Install PHOS with its optional [webcam] extra "
                    "(opencv-python-headless)."
                ) from error
            logger.info("Webcam OpenCV import completed: elapsed_s=%.3f",
                        time.monotonic() - stage_started_at)

            self._set_startup_stage("videocapture_open")
            stage_started_at = time.monotonic()
            if sys.platform == "darwin":
                backend = getattr(cv2, "CAP_AVFOUNDATION", None)
                if backend is None:
                    raise CameraProviderUnavailable(
                        "This OpenCV build does not provide the macOS AVFoundation camera backend."
                    )
                logger.info("Webcam provider=opencv backend=AVFoundation device_index=%s", self._device_index)
                capture = _open_avfoundation_capture(cv2, self._device_index)
            else:
                logger.info("Webcam provider=opencv device_index=%s", self._device_index)
                capture = cv2.VideoCapture(self._device_index)
            logger.info("Webcam backend open completed: provider=opencv elapsed_s=%.3f",
                        time.monotonic() - stage_started_at)
            if not capture.isOpened():
                logger.warning("Webcam initialization failed: provider=opencv opened=false")
                raise CameraProviderUnavailable(
                    "The default webcam is unavailable. Check that it is connected, not in use by another "
                    "application, and permitted in the operating system camera privacy settings."
                )
            try:
                backend_name = capture.getBackendName()
            except Exception:
                backend_name = "unknown"
            logger.info("Webcam initialization succeeded: provider=opencv backend=%s", backend_name)
            if stop_event.is_set():
                return
            # Not all native backends implement these controls. The captured
            # frame size below is authoritative, regardless of set() results.
            try:
                capture.set(cv2.CAP_PROP_READ_TIMEOUT_MSEC, 1000)
            except Exception:
                pass  # The selected OS capture backend may not implement it.
            try:
                width_ok = bool(capture.set(cv2.CAP_PROP_FRAME_WIDTH, self._resolution[0]))
            except Exception:
                width_ok = False
            try:
                height_ok = bool(capture.set(cv2.CAP_PROP_FRAME_HEIGHT, self._resolution[1]))
            except Exception:
                height_ok = False
            if self._requested_resolution != "auto" and not (width_ok and height_ok):
                logger.warning(
                    "Camera backend rejected requested resolution %sx%s; retrying the PHOS real-time target %sx%s.",
                    *self._resolution, *_AUTO_CAMERA_RESOLUTION,
                )
                for property_id, value in ((cv2.CAP_PROP_FRAME_WIDTH, _AUTO_CAMERA_RESOLUTION[0]),
                                           (cv2.CAP_PROP_FRAME_HEIGHT, _AUTO_CAMERA_RESOLUTION[1])):
                    try:
                        capture.set(property_id, value)
                    except Exception:
                        pass

            self._set_startup_stage("first_frame")
            stage_started_at = time.monotonic()
            failures = 0
            while not stop_event.is_set():
                capture_started = time.monotonic()
                ok, frame = capture.read()
                if ok and frame is not None and getattr(frame, "ndim", 0) >= 2:
                    height, width = frame.shape[:2]
                    if width <= 0 or height <= 0:
                        failures += 1
                    else:
                        failures = 0
                        with self._condition:
                            # Do not publish a late frame after timeout or
                            # cancellation has relinquished startup ownership.
                            if stop_event.is_set():
                                break
                            self._latest_frame = frame
                            self._latest_frame_at = time.monotonic()
                            if self.actual_resolution is None:
                                self.actual_resolution = (int(width), int(height))
                                if self.actual_resolution != self._resolution:
                                    logger.warning(
                                        "Webcam negotiated %sx%s instead of requested %sx%s.",
                                        *self.actual_resolution, *self._resolution,
                                    )
                                else:
                                    logger.info("Webcam frame resolution negotiated as %sx%s.", *self.actual_resolution)
                                _try_set_result(startup, self.actual_resolution)
                                self._startup_stage = "ready"
                                logger.info("Webcam first-frame acquisition completed: elapsed_s=%.3f",
                                            time.monotonic() - stage_started_at)
                            self._condition.notify_all()
                        if failures == 0 and not getattr(self, "_first_frame_logged", False):
                            self._first_frame_logged = True
                            logger.info("Webcam first valid BGR frame acquired and published: %sx%s channels=%s",
                                        width, height, frame.shape[2] if len(frame.shape) > 2 else 1)
                        stop_event.wait(max(0.0, self._capture_interval -
                                            (time.monotonic() - capture_started)))
                        continue
                else:
                    failures += 1
                if failures >= self.MAX_CONSECUTIVE_READ_FAILURES:
                    logger.warning("Webcam capture failed: stage=frame_acquisition consecutive_failures=%s",
                                   failures)
                    raise CameraProviderUnavailable(
                        "Webcam capture stopped returning frames. Check device availability and operating system permissions."
                    )
                stop_event.wait(0.02)
        except BaseException as error:
            if isinstance(error, CameraProviderUnavailable):
                failure = error
            else:
                failure = CameraProviderUnavailable(
                    "Webcam initialization or capture failed. Check device access and camera permissions."
                )
                logger.warning("OpenCV webcam worker failed: stage=initialization_or_capture exception_type=%s",
                               type(error).__name__)
            with self._condition:
                self._failure = failure
                _try_set_exception(startup, failure)
                self._condition.notify_all()
        finally:
            if capture is not None:
                try:
                    capture.release()
                except Exception as error:
                    logger.warning("Webcam release failed (%s).", type(error).__name__)
            with self._condition:
                _try_set_exception(startup, CameraProviderUnavailable(
                    "Webcam stopped before initialization completed."))
                if self._startup_stage != "ready":
                    self._startup_stage = "stopped"
                self._condition.notify_all()

    def _set_startup_stage(self, stage: str) -> None:
        with self._condition:
            self._startup_stage = stage

    async def capture_frame(self) -> Any:
        frame = await asyncio.to_thread(self._latest_frame_or_raise)
        return frame

    def _latest_frame_or_raise(self) -> Any:
        deadline = time.monotonic() + self.FRAME_MAX_AGE_SECONDS
        with self._condition:
            while self._latest_frame is None:
                if self._failure is not None:
                    raise self._failure
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CameraProviderUnavailable("No webcam frame is currently available.")
                self._condition.wait(remaining)
            if self._failure is not None:
                raise self._failure
            if self._stop_event is not None and self._stop_event.is_set():
                raise CameraProviderUnavailable("Webcam capture has stopped.")
            if time.monotonic() - self._latest_frame_at > self.FRAME_MAX_AGE_SECONDS:
                raise CameraProviderUnavailable("The webcam frame is stale; check device availability and permissions.")
            return self._latest_frame

    async def stop(self) -> None:
        with self._condition:
            stop_event, worker = self._stop_event, self._thread
            if stop_event is not None:
                stop_event.set()
            self._latest_frame = None
            self._condition.notify_all()
        if worker is not None and worker.is_alive():
            await asyncio.to_thread(worker.join, self._shutdown_timeout)
            if worker.is_alive():
                logger.warning("Webcam worker did not exit within the bounded shutdown wait.")


def _try_set_result(future: Future, result: Any) -> None:
    try:
        future.set_result(result)
    except InvalidStateError:
        # Cancellation may win the race with a late first frame.
        pass


def _try_set_exception(future: Future, error: BaseException) -> None:
    try:
        future.set_exception(error)
    except InvalidStateError:
        # The startup owner already cancelled or completed the future.
        pass


def _retrieve_future_exception(future: asyncio.Future) -> None:
    if not future.cancelled():
        future.exception()
