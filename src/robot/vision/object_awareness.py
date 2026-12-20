# SPDX-License-Identifier: Apache-2.0
"""Runtime-owned coordinator for bounded, on-demand object inference."""
from __future__ import annotations
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import logging
import time
from threading import Lock, Thread
from typing import Any, Callable

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class VisibleObject:
    label: str
    confidence: float

@dataclass(frozen=True)
class ObjectObservation:
    captured_at_utc: Any
    age_ms: int
    freshness: str
    objects: tuple[VisibleObject, ...]
    truncated: bool

class ObjectAwarenessError(RuntimeError): pass
class ObjectAwarenessBusy(ObjectAwarenessError): pass
class ObjectAwarenessUnavailable(ObjectAwarenessError): pass
class ObjectAwarenessTimeout(ObjectAwarenessError): pass
class ObjectAwarenessFailure(ObjectAwarenessError): pass

class ObjectAwarenessCoordinator:
    def __init__(self, pipeline, detector_factory: Callable[[], Any], *, timeout_seconds: float = 2.0) -> None:
        self._pipeline, self._factory, self._timeout = pipeline, detector_factory, timeout_seconds
        self._detector = None; self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="phos-object")
        self._busy = asyncio.Lock(); self._closed = False; self._state_lock = Lock()
        self._native = None; self._initializing = None; self._last_error = None

    def _publish_detector(self, detector) -> bool:
        with self._state_lock:
            if self._closed:
                return False
            self._detector = detector
            return True

    def status(self) -> dict:
        """Return bounded status only; never initialize a model or touch a frame."""
        return {"closed": self._closed, "busy": self._busy.locked(),
                "detector_initialized": self._detector is not None, "last_error": self._last_error}

    async def prepare(self) -> None:
        """Initialize the detector off the event loop before publishing it live."""
        if self._closed:
            raise ObjectAwarenessUnavailable("object awareness is closed")
        if self._detector is not None:
            return
        loop = asyncio.get_running_loop()
        detector = None
        try:
            def initialize():
                started = time.monotonic()
                logger.info("Object Awareness model initialization started")
                value = self._factory()
                try:
                    loader = getattr(value, "load", None)
                    if callable(loader):
                        loader()
                except BaseException as error:
                    closer = getattr(value, "close", None)
                    if callable(closer):
                        try: closer()
                        except Exception: logger.warning("Object Awareness detector cleanup failed")
                    logger.warning("Object Awareness model initialization failed (%s) duration_seconds=%.3f",
                                   type(error).__name__, time.monotonic() - started)
                    raise
                logger.info("Object Awareness model initialization completed duration_seconds=%.3f",
                            time.monotonic() - started)
                return value
            native = loop.run_in_executor(self._executor, initialize)
            self._initializing = native
            detector = await asyncio.shield(native)
            if not self._publish_detector(detector):
                # close() owns cleanup of the initialization future result.
                raise ObjectAwarenessUnavailable("object awareness is closed")
            self._last_error = None
        except asyncio.CancelledError:
            logger.info("Object Awareness model preparation cancelled")
            if detector is not None:
                closer = getattr(detector, "close", None)
                if callable(closer): closer()
            raise
        except Exception as error:
            if detector is not None:
                closer = getattr(detector, "close", None)
                if callable(closer): closer()
            self._last_error = "Model initialization failed."
            raise ObjectAwarenessFailure("object awareness initialization failed") from error
        finally:
            if self._initializing is not None and self._initializing.done():
                self._initializing = None
    async def observe(self) -> ObjectObservation:
        if self._closed: raise ObjectAwarenessUnavailable("object awareness is closed")
        if self._busy.locked(): raise ObjectAwarenessBusy("object inference is busy")
        await self._busy.acquire()
        try:
            try: frame = self._pipeline.latest_frame()
            except (AttributeError, RuntimeError) as error: raise ObjectAwarenessUnavailable(str(error)) from error
            if frame.freshness != "fresh": raise ObjectAwarenessUnavailable("latest frame is stale")
            loop = asyncio.get_running_loop()
            def infer():
                if self._detector is None:
                    started = time.monotonic()
                    logger.info("Object Awareness model initialization started")
                    detector = self._factory()
                    try:
                        loader = getattr(detector, "load", None)
                        if callable(loader):
                            loader()
                    except BaseException as error:
                        closer = getattr(detector, "close", None)
                        if callable(closer):
                            try: closer()
                            except Exception: logger.warning("Object Awareness detector cleanup failed")
                        logger.warning("Object Awareness model initialization failed (%s) duration_seconds=%.3f",
                                       type(error).__name__, time.monotonic() - started)
                        raise
                    if not self._publish_detector(detector):
                        closer = getattr(detector, "close", None)
                        if callable(closer): closer()
                        raise ObjectAwarenessUnavailable("object awareness is closed")
                    logger.info("Object Awareness model initialization completed duration_seconds=%.3f",
                                time.monotonic() - started)
                return self._detector.detect(frame.frame)
            native = loop.run_in_executor(self._executor, infer); self._native = native
            def done(completed_future):
                # A timed-out caller no longer awaits the native future. Retrieve
                # its exception here so late OpenCV failures do not produce an
                # unhandled-future warning.
                if not completed_future.cancelled():
                    error = completed_future.exception()
                    if error is not None:
                        self._last_error = "Model inference failed."
                        logger.warning("Object Awareness native inference failed after request completion (%s)",
                                       type(error).__name__)
                self._native = None
                if self._busy.locked(): self._busy.release()
            native.add_done_callback(done)
            try: detections = await asyncio.wait_for(asyncio.shield(native), self._timeout)
            except asyncio.TimeoutError:
                self._last_error = "Inference timed out."
                logger.warning("Object Awareness request timed out duration_seconds=%.3f", self._timeout)
                raise ObjectAwarenessTimeout("object inference timed out") from None
            except asyncio.CancelledError: raise
            except Exception as error:
                self._last_error = "Model inference failed."
                raise ObjectAwarenessFailure("object inference failed") from error
            if self._closed:
                raise ObjectAwarenessUnavailable("object awareness is closed")
            values = tuple(VisibleObject(item.label, item.confidence) for item in detections[:5])
            self._last_error = None
            return ObjectObservation(frame.captured_at_utc, frame.age_ms, frame.freshness, values, len(detections) > 5)
        except Exception:
            if self._native is None and self._busy.locked(): self._busy.release()
            raise
    async def close(self) -> None:
        with self._state_lock:
            if self._closed: return
            self._closed = True
        pending = tuple(future for future in (self._initializing, self._native)
                        if future is not None and not future.done())
        completed_detectors = []
        for future in (self._initializing, self._native):
            if future is None or not future.done() or future.cancelled():
                continue
            try:
                value = future.result()
            except BaseException:
                continue
            if callable(getattr(value, "close", None)):
                completed_detectors.append(value)
        self._initializing = None
        if pending:
            # Native OpenCV calls cannot be cancelled reliably. Withdraw the
            # coordinator immediately; clean up only after its worker exits.
            # This keeps lifecycle and runtime shutdown from waiting on a
            # camera/model operation while retaining single-owner cleanup.
            self._executor.shutdown(wait=False, cancel_futures=True)
            remaining = {id(future) for future in pending}
            def operation_done(future):
                remaining.discard(id(future))
                if remaining:
                    return
                values = list(completed_detectors)
                for item in pending:
                    if item.cancelled():
                        continue
                    try:
                        value = item.result()
                    except BaseException:
                        continue
                    if callable(getattr(value, "close", None)):
                        values.append(value)
                def cleanup():
                    seen = set()
                    for detector in values + ([self._detector] if self._detector is not None else []):
                        if detector is None or id(detector) in seen:
                            continue
                        seen.add(id(detector))
                        try:
                            closer = getattr(detector, "close", None)
                            if callable(closer):
                                closer()
                        except Exception:
                            logger.warning("Object Awareness detector cleanup failed")
                    self._executor.shutdown(wait=True, cancel_futures=True)
                    logger.info("Object Awareness native worker cleanup completed")
                Thread(target=cleanup, name="phos-object-cleanup", daemon=True).start()
            for future in pending:
                future.add_done_callback(operation_done)
            logger.info("Object Awareness close deferred until native operation completes")
            return
        if self._detector is not None:
            completed_detectors.append(self._detector)
        seen = set()
        for detector in completed_detectors:
            if id(detector) in seen:
                continue
            seen.add(id(detector))
            closer = getattr(detector, "close", None)
            if callable(closer):
                closer()
        self._executor.shutdown(wait=False, cancel_futures=True)
