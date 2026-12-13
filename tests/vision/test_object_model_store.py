import hashlib
from dataclasses import replace
from io import BytesIO
from threading import Event, Thread

import pytest

from robot.vision import model_store
from robot.vision.model_store import ModelDownloadError, ObjectAwarenessModelStore


class Response(BytesIO):
    def __init__(self, payload, url):
        super().__init__(payload)
        self.headers = {}
        self.url = url

    def geturl(self):
        return self.url


class Opener:
    def __init__(self, payload, url):
        self.payload, self.url = payload, url

    def open(self, request, timeout):
        return Response(self.payload, self.url)


def store_fixture(monkeypatch, tmp_path, payload=b"nanodet fixture"):
    monkeypatch.setattr(model_store, "OBJECT_MODEL_SIZE", len(payload))
    monkeypatch.setattr(model_store, "OBJECT_MODEL_SHA256", hashlib.sha256(payload).hexdigest())
    store = ObjectAwarenessModelStore(tmp_path / "PHOS user data")
    opener = Opener(payload, model_store.OBJECT_MODEL_URL)
    monkeypatch.setattr(model_store, "build_opener", lambda *handlers: opener)
    monkeypatch.setattr(store, "_validate_provider_compatibility", lambda path: None)
    return store, payload


def test_nanodet_artifact_definition_is_pinned_and_matches_documented_checksum():
    spec = model_store.SUPPORTED_OBJECT_MODEL
    assert spec.filename == "object_detection_nanodet_2022nov.onnx"
    assert spec.sha256 == "4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186"
    assert spec.size_bytes == 3_800_954
    assert "81a2a35b00f92e9bd03f03d9b611076d9aa2f942" in spec.source_url
    assert spec.license == "Apache-2.0"


def test_install_verifies_and_atomically_installs_nanodet_and_attribution(monkeypatch, tmp_path):
    store, payload = store_fixture(monkeypatch, tmp_path)
    assert store.install().read_bytes() == payload
    assert store.license_path.is_file()
    notice = store.notice_path.read_text()
    assert "NanoDet-m-plus-1.5x_416 FP32" in notice
    assert store.model.sha256 in notice
    assert store.state(model_store.OBJECT_MODEL_RELATIVE_PATH.as_posix(),
                       base_dir=store.data_directory)["configured_status"] == "managed"
    assert not list(store.model_path.parent.glob(".phos-nanodet-model-*"))


def test_bad_checksum_and_invalid_model_never_publish_or_replace_existing_data(monkeypatch, tmp_path):
    store, _payload = store_fixture(monkeypatch, tmp_path, b"bad")
    monkeypatch.setattr(model_store, "OBJECT_MODEL_SHA256", "0" * 64)
    store.model = replace(store.model, sha256=model_store.OBJECT_MODEL_SHA256)
    with pytest.raises(ModelDownloadError, match="SHA-256"):
        store.install()
    assert not store.model_path.exists()

    monkeypatch.setattr(model_store, "OBJECT_MODEL_SHA256", hashlib.sha256(b"bad").hexdigest())
    store = ObjectAwarenessModelStore(tmp_path / "PHOS user data 2")
    monkeypatch.setattr(model_store, "build_opener", lambda *handlers: Opener(b"bad", model_store.OBJECT_MODEL_URL))
    monkeypatch.setattr(store, "_validate_provider_compatibility", lambda path: (_ for _ in ()).throw(ValueError("bad ONNX")))
    with pytest.raises(ModelDownloadError, match="optional OpenCV"):
        store.install()
    assert not store.model_path.exists()


def test_custom_path_is_not_rewritten_by_store_state(monkeypatch, tmp_path):
    custom = tmp_path / "my custom nanodet.onnx"
    custom.write_bytes(b"user model")
    store, _ = store_fixture(monkeypatch, tmp_path)
    assert store.state(str(custom), base_dir=tmp_path)["configured_status"] == "custom"
    assert custom.read_bytes() == b"user model"


def test_network_and_interrupted_download_leave_no_candidate_or_custom_model_change(monkeypatch, tmp_path):
    store, _ = store_fixture(monkeypatch, tmp_path)
    custom = tmp_path / "custom.onnx"
    custom.write_bytes(b"user model")

    def network_error(*args, **kwargs):
        raise ModelDownloadError("network unavailable")

    monkeypatch.setattr(store, "_download", network_error)
    with pytest.raises(ModelDownloadError, match="network unavailable"):
        store.install()
    assert custom.read_bytes() == b"user model"
    assert not store.model_path.exists()

    def interrupted(_url, destination, _maximum):
        destination.write_bytes(b"partial")
        raise ModelDownloadError("interrupted")

    monkeypatch.setattr(store, "_download", interrupted)
    with pytest.raises(ModelDownloadError, match="interrupted"):
        store.install()
    assert not store.model_path.exists()
    assert not list(store.model_path.parent.glob(".phos-nanodet-model-*"))
    assert custom.read_bytes() == b"user model"


def test_duplicate_nanodet_download_is_rejected_without_waiting(monkeypatch, tmp_path):
    store, payload = store_fixture(monkeypatch, tmp_path)
    started, release = Event(), Event()

    def slow_download(_url, destination, _maximum):
        started.set()
        assert release.wait(2)
        destination.write_bytes(payload)

    monkeypatch.setattr(store, "_download", slow_download)
    monkeypatch.setattr(store, "_validate_provider_compatibility", lambda _path: None)
    worker = Thread(target=store.install)
    worker.start()
    assert started.wait(2)
    with pytest.raises(ModelDownloadError, match="already in progress"):
        store.install()
    release.set()
    worker.join(timeout=3)
    assert not worker.is_alive()
    assert store._is_valid(store.model_path)

