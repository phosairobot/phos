import hashlib
import os
from dataclasses import replace
from io import BytesIO
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from robot.vision import model_store
from robot.vision.model_store import ExpressionModelStore, ModelDownloadError


class Response(BytesIO):
    def __init__(self, payload):
        super().__init__(payload)
        self.headers = {}

    def geturl(self):
        return model_store.MODEL_URL

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class Opener:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    def open(self, request, timeout):
        self.calls += 1
        return Response(self.payload)


def prepare_store(monkeypatch, tmp_path, payload=b"known-model-fixture"):
    monkeypatch.setattr(model_store, "MODEL_SIZE", len(payload))
    monkeypatch.setattr(model_store, "MODEL_SHA256", hashlib.sha256(payload).hexdigest())
    store = ExpressionModelStore(tmp_path / "PHOS user data")
    opener = Opener(payload)
    monkeypatch.setattr(model_store, "build_opener", lambda *handlers: opener)
    monkeypatch.setattr(store, "_validate_provider_compatibility", lambda path: None)
    return store, opener, payload


def test_install_downloads_and_atomically_installs_verified_model_and_attribution(monkeypatch, tmp_path):
    store, opener, payload = prepare_store(monkeypatch, tmp_path)
    installed = store.install()
    assert installed.read_bytes() == payload
    assert store.license_path.read_text(encoding="utf-8").startswith("\n                                 Apache License")
    assert "OpenCV Zoo MobileFaceNet" in store.notice_path.read_text(encoding="utf-8")
    assert store.state("models/expression/model.onnx", base_dir=store.data_directory)["managed_available"]
    assert opener.calls == 1
    assert not list(store.model_path.parent.glob(".phos-expression-model-*"))


def test_checksum_mismatch_preserves_existing_file_and_cleans_temporary_files(monkeypatch, tmp_path):
    store, _, _ = prepare_store(monkeypatch, tmp_path, b"expected")
    monkeypatch.setattr(model_store, "MODEL_SHA256", "0" * 64)
    store.model = replace(store.model, sha256=model_store.MODEL_SHA256)
    with pytest.raises(ModelDownloadError, match="SHA-256"):
        store.install()
    assert not store.model_path.exists()
    assert not list(store.model_path.parent.glob(".phos-expression-model-*"))


def test_unrecognized_existing_managed_target_is_never_overwritten(monkeypatch, tmp_path):
    store, opener, _ = prepare_store(monkeypatch, tmp_path)
    store.model_path.parent.mkdir(parents=True)
    store.model_path.write_bytes(b"user supplied model")
    with pytest.raises(ModelDownloadError, match="preserved"):
        store.install()
    assert store.model_path.read_bytes() == b"user supplied model"
    assert opener.calls == 0


def test_network_failure_does_not_change_configured_user_model(monkeypatch, tmp_path):
    store, _, _ = prepare_store(monkeypatch, tmp_path)
    custom = tmp_path / "a custom model.onnx"
    custom.write_bytes(b"custom")
    assert store.state(custom, base_dir=tmp_path)["configured_status"] == "custom"

    def fail(*args, **kwargs):
        raise OSError("network unavailable")

    monkeypatch.setattr(model_store, "build_opener", lambda *handlers: SimpleNamespace(open=fail))
    with pytest.raises(ModelDownloadError, match="network timeout"):
        store.install()
    assert custom.read_bytes() == b"custom"


def test_interrupted_download_cleans_partial_candidate(monkeypatch, tmp_path):
    store, _, _ = prepare_store(monkeypatch, tmp_path)

    def interrupt(url, destination, maximum):
        destination.write_bytes(b"partial")
        raise ModelDownloadError("interrupted")

    monkeypatch.setattr(store, "_download", interrupt)
    with pytest.raises(ModelDownloadError, match="interrupted"):
        store.install()
    assert not store.model_path.exists()
    assert not list(store.model_path.parent.glob(".phos-expression-model-*"))


def test_stale_interrupted_candidate_is_cleaned_before_retry(monkeypatch, tmp_path):
    store, _, _ = prepare_store(monkeypatch, tmp_path)
    store.model_path.parent.mkdir(parents=True)
    stale = store.model_path.parent / ".phos-expression-model-abandoned.onnx"
    stale.write_bytes(b"partial")
    os.utime(stale, (1, 1))

    def fail(*args):
        raise ModelDownloadError("retry")

    monkeypatch.setattr(store, "_download", fail)
    with pytest.raises(ModelDownloadError, match="retry"):
        store.install()
    assert not stale.exists()


def test_provider_validation_failure_does_not_publish_candidate(monkeypatch, tmp_path):
    store, _, _ = prepare_store(monkeypatch, tmp_path)

    def invalid(_path):
        raise RuntimeError("invalid ONNX")

    monkeypatch.setattr(store, "_validate_provider_compatibility", invalid)
    with pytest.raises(ModelDownloadError, match="optional OpenCV"):
        store.install()
    assert not store.model_path.exists()
    assert not list(store.model_path.parent.glob(".phos-expression-model-*"))


def test_duplicate_download_request_is_rejected_without_waiting(monkeypatch, tmp_path):
    store, _, payload = prepare_store(monkeypatch, tmp_path)
    started, release = Event(), Event()

    def slow_download(url, destination, maximum):
        started.set()
        assert release.wait(2)
        destination.write_bytes(payload)

    monkeypatch.setattr(store, "_download", slow_download)
    worker = Thread(target=lambda: store.install())
    worker.start()
    assert started.wait(2)
    with pytest.raises(ModelDownloadError, match="already in progress"):
        store.install()
    release.set()
    worker.join(timeout=3)
    assert not worker.is_alive()
    assert store._is_valid(store.model_path)


def test_managed_model_is_not_downloaded_again(monkeypatch, tmp_path):
    store, opener, payload = prepare_store(monkeypatch, tmp_path)
    store.model_path.parent.mkdir(parents=True)
    store.model_path.write_bytes(payload)
    assert store.install() == store.model_path
    assert opener.calls == 0
    assert store.license_path.is_file() and store.notice_path.is_file()


def test_untrusted_or_non_https_redirect_is_rejected():
    redirect = model_store._TrustedRedirects()
    with pytest.raises(ModelDownloadError, match="untrusted"):
        redirect.redirect_request(None, None, 302, "Found", {}, "http://attacker.example/file")


def test_model_definition_matches_provider_contract():
    from robot.vision.expression import EXPRESSION_PRESETS

    spec = model_store.SUPPORTED_MODEL
    assert spec.filename == model_store.MODEL_FILENAME
    assert spec.sha256 == model_store.MODEL_SHA256
    assert spec.input_size == (112, 112)
    assert spec.labels == ("angry", "disgust", "fearful", "happy", "neutral", "sad", "surprised")
    assert spec.provider_preset == "mobilefacenet"
    assert spec.scale == 1.0 / 127.5
    assert spec.mean == (127.5, 127.5, 127.5)
    assert spec.swap_rb is True and spec.grayscale is False
    assert {key: getattr(spec, key) for key in ("labels", "input_size", "scale", "mean", "swap_rb")} == EXPRESSION_PRESETS[spec.provider_preset]
    assert spec.grayscale is False
    assert spec.source_url.startswith("https://huggingface.co/")
    assert "b473270576eabddaacffd08adb4bed27b3fc54e6" in spec.source_url
