# SPDX-License-Identifier: Apache-2.0
"""Verified, on-demand storage for PHOS's supported local ONNX models."""

from __future__ import annotations

import hashlib
import importlib.resources
import logging
import os
import ssl
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

import certifi

logger = logging.getLogger(__name__)

MODEL_FILENAME = "facial_expression_recognition_mobilefacenet_2022july.onnx"
MODEL_RELATIVE_PATH = Path("models") / "expression" / MODEL_FILENAME
LEGACY_DEFAULT_PATH = f"../models/expression/{MODEL_FILENAME}"
MODEL_SHA256 = "4f61307602fc089ce20488a31d4e4614e3c9753a7d6c41578c854858b183e1a9"
MODEL_SIZE = 4_791_892
MODEL_URL = (
    "https://huggingface.co/opencv/facial_expression_recognition/resolve/"
    "b473270576eabddaacffd08adb4bed27b3fc54e6/"
    f"{MODEL_FILENAME}"
)
MODEL_SOURCE = "OpenCV Zoo MobileFaceNet FP32, immutable revision b473270576eabddaacffd08adb4bed27b3fc54e6"
MODEL_LICENSE = "Apache-2.0"
MODEL_LICENSE_FILENAME = "opencv-zoo-LICENSE"
MODEL_NOTICE_FILENAME = "opencv-zoo-NOTICE.txt"

OBJECT_MODEL_FILENAME = "object_detection_nanodet_2022nov.onnx"
OBJECT_MODEL_RELATIVE_PATH = Path("models") / "object_awareness" / OBJECT_MODEL_FILENAME
OBJECT_MODEL_SHA256 = "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186"
OBJECT_MODEL_SIZE = 3_800_954
OBJECT_MODEL_REVISION = "81a2a35b00f92e9bd03f03d9b611076d9aa2f942"
OBJECT_MODEL_URL = (
    "https://huggingface.co/opencv/object_detection_nanodet/resolve/"
    f"{OBJECT_MODEL_REVISION}/{OBJECT_MODEL_FILENAME}"
)
OBJECT_MODEL_SOURCE = f"OpenCV Zoo NanoDet-m-plus-1.5x_416 FP32, immutable revision {OBJECT_MODEL_REVISION}"
OBJECT_MODEL_LICENSE_FILENAME = "opencv-zoo-nanodet-LICENSE"
OBJECT_MODEL_NOTICE_FILENAME = "opencv-zoo-nanodet-NOTICE.txt"

MAX_DOWNLOAD_BYTES = 8 * 1024 * 1024
DOWNLOAD_TIMEOUT_SECONDS = 20
MAX_DOWNLOAD_DURATION_SECONDS = 300
STALE_TEMPORARY_AGE_SECONDS = MAX_DOWNLOAD_DURATION_SECONDS + DOWNLOAD_TIMEOUT_SECONDS + 60


class ModelDownloadError(RuntimeError):
    """Safe user-facing model download or validation failure."""


@dataclass(frozen=True)
class ExpressionModel:
    identifier: str = "opencv-zoo-mobilefacenet-expression"
    display_name: str = "OpenCV Zoo MobileFaceNet facial expression model"
    version: str = "2022july-fp32"
    filename: str = MODEL_FILENAME
    sha256: str = MODEL_SHA256
    size_bytes: int = MODEL_SIZE
    source_url: str = MODEL_URL
    source: str = MODEL_SOURCE
    license: str = MODEL_LICENSE
    provider_preset: str = "mobilefacenet"
    input_size: tuple[int, int] = (112, 112)
    labels: tuple[str, ...] = ("angry", "disgust", "fearful", "happy", "neutral", "sad", "surprised")
    scale: float = 1.0 / 127.5
    mean: tuple[float, float, float] = (127.5, 127.5, 127.5)
    swap_rb: bool = True
    grayscale: bool = False


@dataclass(frozen=True)
class ObjectAwarenessModel:
    identifier: str = "opencv-zoo-nanodet-m-plus-1-5x-416"
    display_name: str = "OpenCV Zoo NanoDet-m-plus-1.5x_416 object detection model"
    version: str = "2022nov-fp32"
    filename: str = OBJECT_MODEL_FILENAME
    sha256: str = OBJECT_MODEL_SHA256
    size_bytes: int = OBJECT_MODEL_SIZE
    source_url: str = OBJECT_MODEL_URL
    source: str = OBJECT_MODEL_SOURCE
    license: str = MODEL_LICENSE


SUPPORTED_MODEL = ExpressionModel()
SUPPORTED_OBJECT_MODEL = ObjectAwarenessModel()


class _TrustedRedirects(HTTPRedirectHandler):
    """Allow HTTPS redirects only within Hugging Face's download domains."""

    @staticmethod
    def _allowed(url: str) -> bool:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        return (parts.scheme == "https" and
                (host == "huggingface.co" or host.endswith(".hf.co")))

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not self._allowed(newurl):
            raise ModelDownloadError("The model source redirected to an untrusted destination.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class ManagedModelStore:
    """Shared verified downloader; model identity and ONNX validation stay model-specific."""

    def __init__(self, data_directory: Path, *, model, relative_path: Path,
                 license_filename: str, notice_filename: str, attribution,
                 validator, temporary_prefix: str, model_label: str):
        self.data_directory = Path(data_directory).expanduser().resolve()
        self.model = model
        self.model_path = self.data_directory / relative_path
        self.license_path = self.model_path.parent / license_filename
        self.notice_path = self.model_path.parent / notice_filename
        self._attribution_factory = attribution
        self._validator = validator
        self._temporary_prefix = temporary_prefix
        self._model_label = model_label
        self._lock = Lock()

    def state(self, configured_path: str | Path | None, *, base_dir: Path) -> dict:
        managed_valid = self._is_valid(self.model_path) and self._attribution_available()
        configured = None
        if configured_path:
            path = Path(configured_path)
            configured = path if path.is_absolute() else Path(base_dir) / path
            configured = configured.resolve()
        try:
            custom_exists = bool(configured and configured.is_file() and configured != self.model_path)
        except OSError:
            custom_exists = False
        if configured == self.model_path and managed_valid:
            configured_status = "managed"
        elif custom_exists:
            configured_status = "custom"
        else:
            configured_status = "unavailable"
        return {"model": self.model, "managed_path": self.model_path,
                "managed_available": managed_valid, "configured_status": configured_status,
                "configured_path": configured, "license_available": self._attribution_available()}

    def install(self) -> Path:
        """Fetch, verify, model-validate, then atomically publish artifact and attribution."""
        self.model_path.parent.mkdir(parents=True, exist_ok=True)
        if not self._lock.acquire(blocking=False):
            raise ModelDownloadError("The model download is already in progress. Wait for it to finish before retrying.")
        try:
            return self._install_locked()
        finally:
            self._lock.release()

    def _install_locked(self) -> Path:
        self._cleanup_interrupted_downloads()
        if self._is_valid(self.model_path):
            self._ensure_attribution()
            logger.info("Verified managed %s model is already installed", self._model_label)
            return self.model_path
        if self.model_path.exists():
            raise ModelDownloadError(
                "The managed model location already contains a different file. PHOS preserved it; move that file or choose another custom model path before downloading."
            )

        model_temp = self._temporary_path(".onnx")
        license_temp = self._temporary_path(".license")
        notice_temp = self._temporary_path(".notice")
        try:
            self._download(self.model.source_url, model_temp, self.model.size_bytes)
            if model_temp.stat().st_size != self.model.size_bytes or self._sha256(model_temp) != self.model.sha256:
                raise ModelDownloadError("Downloaded model failed its expected size or SHA-256 check; the existing file was preserved.")
            self._validate_provider_compatibility(model_temp)
            self._prepare_attribution(license_temp, notice_temp)
            if not self._publish_if_absent(model_temp, self.model_path):
                raise ModelDownloadError("The managed model location changed during download; no existing file was overwritten.")
            self._publish_if_absent(license_temp, self.license_path)
            self._publish_if_absent(notice_temp, self.notice_path)
            logger.info("Installed verified %s model", self._model_label)
            return self.model_path
        except ModelDownloadError:
            raise
        except Exception as error:
            logger.warning("%s model installation failed (%s)", self._model_label, type(error).__name__)
            raise ModelDownloadError(
                f"PHOS could not download or validate the {self._model_label} model. Check the network and optional OpenCV webcam dependency, then retry."
            ) from error
        finally:
            for temporary in (model_temp, license_temp, notice_temp):
                temporary.unlink(missing_ok=True)

    def _temporary_path(self, suffix: str) -> Path:
        descriptor, name = tempfile.mkstemp(prefix=self._temporary_prefix, suffix=suffix,
                                             dir=self.model_path.parent)
        os.close(descriptor)
        return Path(name)

    def _cleanup_interrupted_downloads(self) -> None:
        cutoff = time.time() - STALE_TEMPORARY_AGE_SECONDS
        for candidate in self.model_path.parent.glob(f"{self._temporary_prefix}*"):
            try:
                if candidate.is_file() and candidate.stat().st_mtime < cutoff:
                    candidate.unlink()
            except OSError:
                logger.debug("Could not clean an old model temporary file")

    @staticmethod
    def _publish_if_absent(candidate: Path, destination: Path) -> bool:
        """Atomically add a same-filesystem artifact without replacing user data."""
        try:
            os.link(candidate, destination)
        except FileExistsError:
            return False
        candidate.unlink()
        return True

    @staticmethod
    def _download(url: str, destination: Path, expected_maximum: int) -> None:
        if not _TrustedRedirects._allowed(url):
            raise ModelDownloadError("The configured model source is not trusted HTTPS.")
        request = Request(url, headers={"User-Agent": "PHOS-model-installer/1"})
        tls = ssl.create_default_context(cafile=certifi.where())
        opener = build_opener(_TrustedRedirects(), HTTPSHandler(context=tls))
        count = 0
        started = time.monotonic()
        try:
            with opener.open(request, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response, destination.open("wb") as output:
                if not _TrustedRedirects._allowed(response.geturl()):
                    raise ModelDownloadError("The model source resolved to an untrusted destination.")
                length = response.headers.get("Content-Length")
                if length and int(length) > min(MAX_DOWNLOAD_BYTES, expected_maximum):
                    raise ModelDownloadError("The model source exceeded the permitted download size.")
                while True:
                    chunk = response.read(64 * 1024)
                    if time.monotonic() - started > MAX_DOWNLOAD_DURATION_SECONDS:
                        raise ModelDownloadError("The model download exceeded its time limit; no file was installed.")
                    if not chunk:
                        break
                    count += len(chunk)
                    if count > min(MAX_DOWNLOAD_BYTES, expected_maximum):
                        raise ModelDownloadError("The model source exceeded the permitted download size.")
                    output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
        except ModelDownloadError:
            raise
        except Exception as error:
            raise ModelDownloadError(
                "PHOS could not complete the trusted model download before the network timeout. Check the connection and retry."
            ) from error

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with Path(path).open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def _is_valid(self, path: Path) -> bool:
        try:
            return path.is_file() and path.stat().st_size == self.model.size_bytes and self._sha256(path) == self.model.sha256
        except OSError:
            return False

    def _validate_provider_compatibility(self, model_path: Path) -> None:
        """Delegate to the selected model's production loader."""
        self._validator(model_path)

    def _attribution(self) -> tuple[bytes, bytes]:
        license_bytes, notice = self._attribution_factory(self.model)
        if b"Apache License" not in license_bytes or self.model.license.encode() not in notice:
            raise ModelDownloadError("The bundled model license or attribution resource is invalid.")
        return license_bytes, notice

    def _prepare_attribution(self, license_temp: Path, notice_temp: Path) -> None:
        license_bytes, notice = self._attribution()
        for path, content in ((license_temp, license_bytes), (notice_temp, notice)):
            with path.open("wb") as output:
                output.write(content)
                output.flush()
                os.fsync(output.fileno())

    def _ensure_attribution(self) -> None:
        license_bytes, notice = self._attribution()
        for path, expected in ((self.license_path, license_bytes), (self.notice_path, notice)):
            if path.exists() and path.read_bytes() != expected:
                raise ModelDownloadError("PHOS preserved an existing model attribution file with unexpected contents; review it before retrying.")
        if self._attribution_available():
            return
        license_temp = self._temporary_path(".license")
        notice_temp = self._temporary_path(".notice")
        try:
            self._prepare_attribution(license_temp, notice_temp)
            if not self.license_path.exists():
                self._publish_if_absent(license_temp, self.license_path)
            if not self.notice_path.exists():
                self._publish_if_absent(notice_temp, self.notice_path)
        finally:
            license_temp.unlink(missing_ok=True)
            notice_temp.unlink(missing_ok=True)

    def _attribution_available(self) -> bool:
        try:
            expected_license, expected_notice = self._attribution()
            return (self.license_path.read_bytes() == expected_license and
                    self.notice_path.read_bytes() == expected_notice)
        except (OSError, ModelDownloadError):
            return False


def _expression_attribution(model) -> tuple[bytes, bytes]:
    license_bytes = importlib.resources.files("robot.vision").joinpath(MODEL_LICENSE_FILENAME).read_bytes()
    notice = (
        "OpenCV Zoo MobileFaceNet FP32 facial expression model (2022july).\n"
        "Source: https://huggingface.co/opencv/facial_expression_recognition\n"
        "Immutable artifact revision: b473270576eabddaacffd08adb4bed27b3fc54e6\n"
        f"SHA-256: {model.sha256}\nLicense: Apache-2.0; model card: https://huggingface.co/opencv/facial_expression_recognition\n"
    ).encode()
    return license_bytes, notice


def _object_attribution(model) -> tuple[bytes, bytes]:
    license_bytes = importlib.resources.files("robot.vision").joinpath(MODEL_LICENSE_FILENAME).read_bytes()
    notice = (
        "OpenCV Zoo NanoDet-m-plus-1.5x_416 FP32 object detection model (2022nov).\n"
        f"Source: https://huggingface.co/opencv/object_detection_nanodet/tree/{OBJECT_MODEL_REVISION}\n"
        f"Immutable artifact revision: {OBJECT_MODEL_REVISION}\nSHA-256: {model.sha256}\n"
        "License: Apache-2.0. OpenCV Zoo; Google Summer of Code 2022, contributor "
        "Sri Siddarth Chakaravarthy, organisation OpenCV, project Lightweight object detection models using OpenCV. "
        "NanoDet model card and attribution: "
        "https://github.com/opencv/opencv_zoo/tree/main/models/object_detection_nanodet\n"
    ).encode()
    return license_bytes, notice


def _validate_expression_model(path: Path) -> None:
    from .expression import OpenCVExpressionProvider

    OpenCVExpressionProvider.from_preset(path, SUPPORTED_MODEL.provider_preset)._load_network()


def _validate_nanodet_model(path: Path) -> None:
    import numpy as np
    from .nanodet import NanoDetDetector

    detector = NanoDetDetector(path).load()
    try:
        # Exercise the provider's output contract as well as OpenCV's ONNX
        # parser before the artifact is marked ready in Web Admin.
        detector.detect(np.zeros((416, 416, 3), dtype=np.uint8))
    finally:
        detector.close()


class ExpressionModelStore(ManagedModelStore):
    """Compatibility facade for the existing MobileFaceNet workflow."""

    def __init__(self, data_directory: Path):
        model = ExpressionModel(sha256=MODEL_SHA256, size_bytes=MODEL_SIZE, source_url=MODEL_URL)
        super().__init__(data_directory, model=model, relative_path=MODEL_RELATIVE_PATH,
                         license_filename=MODEL_LICENSE_FILENAME, notice_filename=MODEL_NOTICE_FILENAME,
                         attribution=_expression_attribution, validator=_validate_expression_model,
                         temporary_prefix=".phos-expression-model-", model_label="facial expression")


class ObjectAwarenessModelStore(ManagedModelStore):
    """On-demand verified installer for the one supported NanoDet artifact."""

    def __init__(self, data_directory: Path):
        model = ObjectAwarenessModel(sha256=OBJECT_MODEL_SHA256, size_bytes=OBJECT_MODEL_SIZE,
                                     source_url=OBJECT_MODEL_URL)
        super().__init__(data_directory, model=model, relative_path=OBJECT_MODEL_RELATIVE_PATH,
                         license_filename=OBJECT_MODEL_LICENSE_FILENAME,
                         notice_filename=OBJECT_MODEL_NOTICE_FILENAME,
                         attribution=_object_attribution, validator=_validate_nanodet_model,
                         temporary_prefix=".phos-nanodet-model-", model_label="object awareness")
