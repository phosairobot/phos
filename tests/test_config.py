"""Configuration tests use temporary files and never construct a real AWS client."""
import asyncio
import json
from pathlib import Path

import pytest
import yaml

from robot.config import ConfigRepository, ConfigurationError, RuntimeConfig, atomic_write_text, load_document
from robot.runtime import build_runtime
from robot.ui import MemoryEyeDisplay


@pytest.fixture
def document():
    return load_document()


def write_config(tmp_path, document):
    path = tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(document, sort_keys=False))
    return path


def write_yaml_config(tmp_path, document, suffix=".yaml"):
    path = tmp_path / f"phos{suffix}"
    path.write_text(yaml.safe_dump(document, default_flow_style=False, sort_keys=False))
    return path


@pytest.mark.parametrize("resolution,expected", [
    ("auto", "auto"),
    ([640, 480], [640, 480]),
])
def test_camera_resolution_auto_and_existing_explicit_pair_are_backward_compatible(
        document, tmp_path, resolution, expected):
    document["vision"]["camera_resolution"] = resolution
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    assert config.to_dict()["vision"]["camera_resolution"] == expected


def test_legacy_camera_configuration_defaults_provider_without_rewriting_file(document, tmp_path):
    document["vision"].pop("camera_provider")
    document["vision"]["camera_resolution"] = [640, 480]
    path = write_yaml_config(tmp_path, document)
    before = path.read_bytes()

    config = RuntimeConfig.from_file(path)

    assert config.camera_provider == "auto"
    assert config.camera_resolution == (640, 480)
    assert path.read_bytes() == before


def test_auto_camera_resolution_keeps_detector_minimum_within_realtime_target(document, tmp_path):
    document["vision"]["camera_resolution"] = "auto"
    document["vision"]["detector"]["min_size"] = [800, 600]
    with pytest.raises(ConfigurationError, match="detector.min_size cannot exceed camera_resolution"):
        RuntimeConfig.from_dict(document, base_dir=tmp_path)


def test_canonical_config_is_complete_safe_and_round_trips(document):
    config = RuntimeConfig.from_file()
    assert config.to_dict() == document
    assert not config.vision_enabled
    assert config.display_width == 800 and config.display_height == 600


def test_agents_registry_loads_profiles_and_fails_closed(document, tmp_path):
    document["agents"] = {"default_agent": "observer-agent", "entries": [
        {"id": "standard-agent", "permission_profile": "standard"},
        {"id": "observer-agent", "display_name": "Observer", "permission_profile": "observer"},
    ]}
    registry = RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False).agent_registry
    assert registry.default_identity.id == "observer-agent"
    assert registry.get("standard-agent").display_name is None
    for invalid in (
        {"default_agent": "missing", "entries": []},
        {"default_agent": "x", "entries": [{"id": "x", "permission_profile": "unknown"}]},
        {"default_agent": "x", "entries": [{"id": "x", "permission_profile": "standard"}, {"id": "x", "permission_profile": "standard"}]},
        {"default_agent": "x", "entries": [{"id": "", "permission_profile": "standard"}]},
    ):
        document["agents"] = invalid
        with pytest.raises(ConfigurationError):
            RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)


def test_absent_agents_section_uses_only_the_documented_compatibility_identity(document, tmp_path):
    document.pop("agents")
    registry = RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False).agent_registry
    assert (registry.default_identity.id, registry.default_identity.permission_profile.value) == ("local-agent", "standard")


def test_agent_bearer_credential_references_are_secret_free_and_fail_closed(document, tmp_path):
    document["agents"] = {"default_agent": "standard", "entries": [
        {"id": "standard", "permission_profile": "standard", "credential": {"type": "bearer", "secret_ref": "mcp.standard.token"}},
        {"id": "observer", "permission_profile": "observer", "credential": {"type": "bearer", "secret_ref": "mcp.observer.token"}},
    ]}
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)
    assert config.agent_registry.credential_refs == {"standard": "mcp.standard.token", "observer": "mcp.observer.token"}
    assert config.to_dict()["agents"]["entries"][0]["credential"] == {"type": "bearer", "secret_ref": "mcp.standard.token"}
    document["agents"]["entries"][0]["credential"] = {"type": "bearer", "secret_ref": "mcp.stage3_standard.token"}
    assert RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False).agent_registry.credential_refs["standard"] == "mcp.stage3_standard.token"
    for malformed in ({"type": "bearer", "unsupported_field": "rejected"}, {"type": "basic", "secret_ref": "mcp.standard.token"}, {"type": "bearer", "secret_ref": ""}, {"type": "bearer", "secret_ref": "mcp.stage3-standard.token"}):
        document["agents"]["entries"][0]["credential"] = malformed
        with pytest.raises(ConfigurationError):
            RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)


def test_state_effect_defaults_backfill_and_validate(document, tmp_path):
    document["display"].pop("state_effects", None)
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)
    assert (config.state_effects_enabled, config.state_effects_preset,
            config.state_effects_palette, config.state_effects_reduce_motion) == (False, "balanced", "phos", False)
    for preset in ("subtle", "balanced", "expressive"):
        document["display"]["state_effects"] = {"enabled": True, "preset": preset, "reduce_motion": False}
        assert RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False).state_effects_preset == preset
    for palette in ("phos", "cyan", "blue", "violet", "aqua", "amber", "white", "green"):
        document["display"]["state_effects"]["palette"] = palette
        assert RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False).state_effects_palette == palette
    document["display"]["state_effects"]["palette"] = "invalid"
    with pytest.raises(ConfigurationError, match="state_effects.palette"):
        RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)
    document["display"]["state_effects"]["palette"] = "phos"
    document["display"]["state_effects"]["preset"] = "unknown"
    with pytest.raises(ConfigurationError, match="state_effects.preset"):
        RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)

    document["display"]["state_effects"] = {"enabled": "yes", "preset": "balanced", "reduce_motion": None}
    with pytest.raises(ConfigurationError, match="state_effects values must be booleans"):
        RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)


def test_legacy_state_effect_smooth_transitions_loads_but_is_not_persisted(document, tmp_path):
    document["display"]["state_effects"]["smooth_transitions"] = False
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path, check_paths=False)
    assert "smooth_transitions" not in config.to_dict()["display"]["state_effects"]


@pytest.mark.parametrize(("filename", "content", "reason"), [
    ("missing.png", None, "asset_missing"),
    ("idle.gif", b"GIF89a", "unsupported_format"),
    ("broken.png", b"not an image", "invalid_image"),
])
def test_enabled_background_assets_require_a_supported_decodable_file(document, tmp_path, filename, content, reason):
    directory = tmp_path / "backgrounds"
    directory.mkdir()
    if content is not None:
        (directory / filename).write_bytes(content)
    document["display"]["backgrounds"].update(enabled=True, idle=f"backgrounds/{filename}")

    with pytest.raises(ConfigurationError, match=reason):
        RuntimeConfig.from_dict(document, base_dir=tmp_path)


def test_legacy_voice_stt_without_provider_defaults_to_local_vosk(tmp_path, document):
    document["voice"]["stt"].pop("provider")
    document["voice"]["stt"].pop("cartesia")
    config = RuntimeConfig.from_file(write_config(tmp_path, document))
    assert config.voice_stt_provider == "local"
    assert config.voice_stt_cartesia_model_id == "ink-whisper-2025-06-04"
    assert config.expression_provider == "local"
    assert config == RuntimeConfig()
    assert "_base_dir" not in repr(config)


@pytest.mark.parametrize("suffix", [".yaml", ".yml"])
def test_runtime_config_from_file_uses_yaml_repository(document, tmp_path, suffix):
    path = write_yaml_config(tmp_path, document, suffix)
    assert RuntimeConfig.from_file(path).to_dict() == document


def test_runtime_config_default_uses_repository_discovery(document, tmp_path, monkeypatch):
    import robot.config as module
    canonical = tmp_path / "phos.yaml"
    canonical.write_text(yaml.safe_dump(document, sort_keys=False))
    yaml_document = json.loads(json.dumps(document)); yaml_document["display"]["fps"] = 17
    write_yaml_config(tmp_path, yaml_document, ".yaml")
    monkeypatch.setattr(module, "DEFAULT_CONFIG_PATH", canonical)
    assert RuntimeConfig().display_fps == 17
    assert RuntimeConfig.from_file().display_fps == 17


def test_runtime_config_yaml_errors_remain_yaml_errors(tmp_path):
    path = tmp_path / "bad.yaml"; path.write_text("display: [")
    with pytest.raises(ConfigurationError, match="invalid YAML"):
        RuntimeConfig.from_file(path)


def test_runtime_config_rejects_duplicate_yaml_keys(tmp_path):
    path = tmp_path / "duplicate.yaml"
    path.write_text("display: {}\ndisplay: {}\n")

    with pytest.raises(ConfigurationError, match="Duplicate configuration key: display"):
        ConfigRepository(path).document()


def test_loaded_values_reach_subsystems(document, tmp_path):
    document["display"].update(width=640, height=480, fps=17, fullscreen=False,
                               transition_seconds=.3, iris_color="violet")
    document["behavior"].update(face_gaze_smoothing=.7, reaction_decay_per_second=.2)
    document["vision"]["face_tracking_enabled"] = True
    document["vision"]["capture_fps"] = 12
    document["vision"]["detector"].update(scale_factor=1.2, min_neighbors=7)
    runtime = build_runtime(config=RuntimeConfig.from_file(write_config(tmp_path, document)), eye_display=MemoryEyeDisplay())
    assert runtime._behavior_engine._face_gaze_smoothing == .7
    assert runtime._behavior_engine._reaction_decay_per_second == .2
    assert runtime._vision_pipeline._capture_interval == pytest.approx(1 / 12)
    assert runtime._vision_pipeline._face_detector._scale_factor == 1.2
    assert runtime._vision_pipeline._face_detector._min_neighbors == 7
    assert runtime._eye_render_loop._renderer._width == 640
    assert runtime._eye_render_loop._renderer.iris_color == "#A670F5"


def test_custom_iris_color_reaches_the_live_renderer(document, tmp_path):
    document["display"]["iris_color"] = "#7a5cff"

    runtime = build_runtime(config=RuntimeConfig.from_file(write_config(tmp_path, document)),
                            eye_display=MemoryEyeDisplay())

    assert runtime._eye_render_loop._renderer.iris_color == "#7A5CFF"


def test_loaded_configuration_runs_headless(document, tmp_path):
    document["display"].update(width=640, height=480, fps=17, fullscreen=False)
    display = MemoryEyeDisplay()
    runtime = build_runtime(config=RuntimeConfig.from_file(write_config(tmp_path, document)), eye_display=display)
    async def exercise():
        stop = asyncio.Event()
        stop.set()
        await runtime.run(stop)
    asyncio.run(exercise())
    assert display.frames[0].width == 640 and display.frames[0].height == 480


@pytest.mark.parametrize("content", ['{', '[]', 'null', '{"display":{},"display":{}}', '{}'])
def test_malformed_or_incomplete_document_fails(content, tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(content)
    with pytest.raises(ConfigurationError):
        RuntimeConfig.from_file(path)


@pytest.mark.parametrize("route", ["display", "vision.detector.min_size", "expression.provider",
                                   "expression.local.labels", "expression.aws.region", "logging.level"])
def test_missing_required_fields_fail_with_path(document, tmp_path, route):
    keys, value = route.split("."), document
    for key in keys[:-1]:
        value = value[key]
    del value[keys[-1]]
    with pytest.raises(ConfigurationError, match="missing fields"):
        RuntimeConfig.from_file(write_config(tmp_path, document))


@pytest.mark.parametrize("route,value", [
    ("expression.provider", "invalid"), ("expression.provider", []),
    ("expression.enabled", "true"), ("display.fps", True), ("display.fps", 1.5),
    ("display.width", 0), ("display.fullscreen", 1), ("behavior.blink_interval_seconds", [3, 2]),
    ("behavior.face_gaze_smoothing", 2), ("vision.camera_resolution", [640]),
    ("vision.camera_resolution", "maximum"),
    ("vision.camera_provider", "unsupported"),
    ("vision.detector.min_size", [900, 900]), ("vision.detector.scale_factor", 1),
    ("vision.detection_fps", float("inf")), ("expression.crop_margin", -1),
    ("expression.local.labels", ["happy", "happy"]), ("expression.local.labels", "happy"),
    ("expression.local.mean", [1, 2]), ("expression.local.scale", float("nan")),
    ("expression.local.model_path", ""), ("expression.local.model_path", 42),
    ("expression.smoothing.minimum_observations", 0),
    ("expression.aws.cooldown_seconds", 0), ("expression.aws.cache_ttl_seconds", 10),
    ("expression.aws.max_requests_per_session", -1), ("logging.level", "TRACE"),
    ("display.iris_color", "chartreuse"), ("display.iris_color", "#FFF"),
    ("display.iris_color", "00FFFF"), ("display.iris_color", "#00FFFF00"),
    ("behavior.imu_shake_reaction_strength", 1.0),
    ("behavior.imu_impact_reaction_strength", .88),
    ("behavior.imu_tilt_eye_asymmetry_strength", .51),
    ("led_ring.brightness", 1.1), ("led_ring.update_rate_hz", 0),
    ("led_ring.directional_animation_speed", 0),
    ("led_ring.imu_animation_color", "purple"),
    ("led_ring.bottom_led_index", -1),
    ("vision.camera_preview.scale", 0.05), ("vision.camera_preview.scale", 0.5),
    ("vision.camera_preview.max_fps", 11), ("vision.camera_preview.position", "center"),
    ("vision.camera_preview.enabled", "yes"),
])
def test_invalid_values_fail_before_start(document, tmp_path, route, value):
    keys, section = route.split("."), document
    for key in keys[:-1]:
        section = section[key]
    section[keys[-1]] = value
    with pytest.raises(ConfigurationError):
        RuntimeConfig.from_file(write_config(tmp_path, document))


def test_local_provider_paths_are_relative_to_config_not_cwd(document, tmp_path, monkeypatch):
    model = tmp_path / "model.onnx"
    model.write_bytes(b"test model")
    document["expression"]["enabled"] = True
    document["expression"]["local"]["model_path"] = "model.onnx"
    path = write_config(tmp_path, document)
    monkeypatch.chdir(tmp_path.parent)
    config = RuntimeConfig.from_file(path)
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    provider = runtime._vision_pipeline._expression_provider
    assert provider._model_path == model
    assert provider._labels == tuple(document["expression"]["local"]["labels"])
    assert provider._mean == tuple(document["expression"]["local"]["mean"])
    assert runtime._vision_pipeline._smoother._minimum_observations == 3


@pytest.mark.parametrize("model,labels", [(None, ["happy"]), ("missing.onnx", []), ("missing.onnx", ["happy"])])
def test_enabled_local_requires_model_and_labels(document, tmp_path, model, labels):
    document["expression"]["enabled"] = True
    document["expression"]["local"].update(model_path=model, labels=labels)
    with pytest.raises(ConfigurationError):
        RuntimeConfig.from_file(write_config(tmp_path, document))


def test_aws_config_does_not_require_model_or_credentials(document, tmp_path, monkeypatch):
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_REGION", "AWS_DEFAULT_REGION"):
        monkeypatch.delenv(name, raising=False)
    document["expression"].update(provider="aws", enabled=True)
    document["expression"]["local"].update(model_path=None, labels=[])
    config = RuntimeConfig.from_file(write_config(tmp_path, document))
    runtime = build_runtime(config=config, eye_display=MemoryEyeDisplay())
    assert runtime._vision_pipeline._expression_provider.config == config.cloud_expression
    assert runtime._vision_pipeline._smoother._maximum_gap_seconds == config.cloud_expression.cache_ttl_seconds


@pytest.mark.parametrize("section,key", [(None, "AWS_SECRET_ACCESS_KEY"), ("expression", "secret"),
                                        ("aws", "access_key"), ("logging", "unexpected")])
def test_unknown_fields_and_secrets_rejected(document, tmp_path, section, key):
    target = document if section is None else document["expression"]["aws"] if section == "aws" else document[section]
    target[key] = "placeholder-only"
    with pytest.raises(ConfigurationError, match="unknown fields"):
        RuntimeConfig.from_file(write_config(tmp_path, document))


def test_reusable_edit_validate_save_rebases_paths(document, tmp_path):
    model = tmp_path / "model.onnx"
    model.write_bytes(b"test model")
    document["expression"]["enabled"] = True
    document["expression"]["local"]["model_path"] = "model.onnx"
    document["logging"]["file"] = None
    original = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    destination = tmp_path / "subdirectory"
    destination.mkdir()
    path = destination / "settings.yaml"
    original.save(path)
    reloaded = RuntimeConfig.from_file(path)
    assert reloaded.resolve_path(reloaded.expression_model_path) == model
    assert reloaded.to_dict()["expression"]["local"]["model_path"] == "../model.onnx"
    edited = reloaded.to_dict()
    edited["expression"]["provider"] = "aws"
    updated = RuntimeConfig.from_dict(edited, base_dir=path.parent)
    updated.save(path)
    assert RuntimeConfig.from_file(path).expression_provider == "aws"
    assert not list(destination.glob(".settings.json.*"))


def test_invalid_update_leaves_saved_configuration_unchanged(document, tmp_path):
    path = write_config(tmp_path, document)
    previous = path.read_text()
    document["expression"]["provider"] = "invalid"
    with pytest.raises(ConfigurationError):
        RuntimeConfig.from_dict(document, base_dir=tmp_path).save(path)
    assert path.read_text() == previous


def test_atomic_write_text_replaces_target_in_place(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("old\n")

    atomic_write_text(path, "new\n")

    assert path.read_text() == "new\n"
    assert not list(tmp_path.glob(".settings.json.*"))


@pytest.mark.parametrize("stage", ["fsync", "replace"])
def test_atomic_write_text_failure_preserves_target_and_cleans_temporary(tmp_path, monkeypatch, stage):
    path = tmp_path / "settings.json"
    path.write_text("original\n")

    def fail(*args):
        raise OSError(f"simulated {stage} failure")

    monkeypatch.setattr(f"robot.config.os.{stage}", fail)
    with pytest.raises(OSError, match=f"simulated {stage} failure"):
        atomic_write_text(path, "replacement\n")

    assert path.read_text() == "original\n"
    assert not list(tmp_path.glob(".settings.json.*"))


def test_config_repository_yaml_save_preserves_yaml_serialization(document, tmp_path):
    path = write_config(tmp_path, document)
    repository = ConfigRepository(path)
    config = repository.load()

    repository.save(config)

    assert yaml.safe_load(path.read_text()) == config.persistence_document(path)
    assert RuntimeConfig.from_file(path) == config


@pytest.mark.parametrize("suffix", [".yaml", ".yml"])
def test_config_repository_loads_explicit_yaml_paths(document, tmp_path, suffix):
    repository = ConfigRepository(write_yaml_config(tmp_path, document, suffix))

    assert repository.format == "yaml"
    assert repository.load().to_dict() == RuntimeConfig.from_dict(document, base_dir=tmp_path).to_dict()


def test_config_repository_rejects_explicit_json_path(document, tmp_path):
    path = tmp_path / "phos.json"
    path.write_text(json.dumps(document))

    with pytest.raises(ConfigurationError, match="JSON configuration is no longer supported"):
        ConfigRepository(path)


def test_explicit_json_to_yaml_migration_preserves_settings_and_source(document, tmp_path):
    import importlib.util
    source, destination = tmp_path / "phos.json", tmp_path / "phos.yaml"
    source.write_text(json.dumps(document))
    spec = importlib.util.spec_from_file_location("phos_json_migration", Path("tools/migrate_phos_json_to_yaml.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    module.migrate(source, destination)

    assert source.exists()
    assert RuntimeConfig.from_file(destination).to_dict() == RuntimeConfig.from_dict(document, base_dir=tmp_path).to_dict()
    with pytest.raises(ConfigurationError, match="Refusing to overwrite"):
        module.migrate(source, destination)


@pytest.mark.parametrize("content", ["[", "null\n", "- value\n", "plain value\n"])
def test_config_repository_rejects_malformed_or_non_mapping_yaml_roots(tmp_path, content):
    path = tmp_path / "bad.yaml"
    path.write_text(content)

    with pytest.raises(ConfigurationError, match="invalid YAML|YAML root must be an object"):
        ConfigRepository(path).document()


@pytest.mark.parametrize("suffix", [".yaml", ".yml"])
def test_config_repository_yaml_save_preserves_active_yaml_format(document, tmp_path, suffix):
    path = write_yaml_config(tmp_path, document, suffix)
    repository = ConfigRepository(path)
    config = repository.load()

    repository.save(config)

    persisted = path.read_text()
    assert not persisted.lstrip().startswith("{")
    assert persisted.endswith("\n")
    assert yaml.safe_load(persisted) == config.persistence_document(path)
    assert repository.load() == config


def test_config_repository_yaml_save_rebases_paths_like_json(document, tmp_path):
    model = tmp_path / "model.onnx"
    model.write_bytes(b"test model")
    document["expression"]["enabled"] = True
    document["expression"]["local"]["model_path"] = "model.onnx"
    document["logging"]["file"] = None
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    destination = tmp_path / "nested"
    destination.mkdir()
    path = destination / "phos.yaml"
    repository = ConfigRepository(path)

    repository.save(config)

    reloaded = repository.load()
    assert reloaded.resolve_path(reloaded.expression_model_path) == model
    assert yaml.safe_load(path.read_text())["expression"]["local"]["model_path"] == "../model.onnx"


def test_config_repository_yaml_replace_failure_preserves_original(document, tmp_path, monkeypatch):
    path = write_yaml_config(tmp_path, document)
    repository = ConfigRepository(path)
    original = path.read_bytes()

    def fail(*args):
        raise OSError("simulated replace failure")

    monkeypatch.setattr("robot.config.os.replace", fail)
    with pytest.raises(OSError, match="simulated replace failure"):
        repository.save(repository.load())

    assert path.read_bytes() == original
    assert not list(path.parent.glob(".phos.yaml.*"))


@pytest.mark.parametrize("suffix", [".toml", ".txt", ""])
def test_config_repository_rejects_unsupported_explicit_path_extensions(tmp_path, suffix):
    with pytest.raises(ConfigurationError, match="Unsupported configuration file extension"):
        ConfigRepository(tmp_path / f"phos{suffix}")


def test_config_repository_discovers_only_the_canonical_default_yaml(document, tmp_path, monkeypatch):
    default_path = tmp_path / "phos.yaml"
    monkeypatch.setattr("robot.config.DEFAULT_CONFIG_PATH", default_path)
    default_path.write_text(yaml.safe_dump(document, default_flow_style=False, sort_keys=False))

    repository = ConfigRepository()

    assert repository.active_path == default_path.resolve()
    assert repository.load().to_dict() == document


def test_config_repository_explicit_path_overrides_discovered_yaml(document, tmp_path, monkeypatch):
    default_path = tmp_path / "phos.yaml"
    monkeypatch.setattr("robot.config.DEFAULT_CONFIG_PATH", default_path)
    default_path.write_text(yaml.safe_dump(document, sort_keys=False))
    (tmp_path / "phos.yaml").write_text(yaml.safe_dump(document, default_flow_style=False, sort_keys=False))

    repository = ConfigRepository(default_path)

    assert repository.active_path == default_path.resolve()
    assert repository.format == "yaml"


def test_discovered_active_path_is_fixed_and_save_preserves_selected_format(document, tmp_path, monkeypatch):
    default_path = tmp_path / "phos.yaml"
    selected_path = default_path
    monkeypatch.setattr("robot.config.DEFAULT_CONFIG_PATH", default_path)
    default_path.write_text(yaml.safe_dump(document, sort_keys=False))
    repository = ConfigRepository()
    active_path = repository.active_path
    default_path.write_text(yaml.safe_dump(document, default_flow_style=False, sort_keys=False))

    repository.save(repository.load())

    assert repository.active_path == active_path == selected_path.resolve()
    assert yaml.safe_load(selected_path.read_text()) == document


def test_config_repository_missing_default_reports_missing_yaml_file(tmp_path, monkeypatch):
    default_path = tmp_path / "phos.yaml"
    monkeypatch.setattr("robot.config.DEFAULT_CONFIG_PATH", default_path)
    repository = ConfigRepository()

    assert repository.active_path == default_path.resolve()
    with pytest.raises(ConfigurationError, match="Cannot read configuration file"):
        repository.document()


def test_shipped_canonical_yaml_is_selected():
    repository = ConfigRepository()

    assert repository.active_path.name == "phos.yaml"
    assert repository.format == "yaml"
    assert repository.load().to_dict() == load_document()


def test_startup_without_explicit_config_uses_discovered_yaml(document, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from robot import main

    document["logging"]["file"] = None
    default_path = tmp_path / "phos.yaml"
    yaml_path = tmp_path / "phos.yaml"
    default_path.write_text(yaml.safe_dump(document, sort_keys=False))
    yaml_path.write_text(yaml.safe_dump(document, default_flow_style=False, sort_keys=False))
    monkeypatch.setattr("robot.config.DEFAULT_CONFIG_PATH", default_path)
    seen = []

    class Worker:
        def __init__(self, repository, config):
            assert repository.active_path == yaml_path.resolve()
            self.lifecycle = SimpleNamespace(restart_at=None)
        def __enter__(self): return self
        def __exit__(self, *args): return False

    async def run(*, config, lifecycle=None, web_server=None):
        seen.append(config)

    monkeypatch.setattr("robot.web.server.WebServer", Worker)
    monkeypatch.setattr(main, "async_main", run)
    monkeypatch.setattr(main.logging, "basicConfig", lambda **kwargs: None)
    monkeypatch.setattr("sys.argv", ["phos"])

    main.main()

    assert seen and seen[-1].display_fps == document["display"]["fps"]


def test_missing_log_parent_and_detector_file_fail_early(document, tmp_path):
    document["logging"]["file"] = "missing-dir/phos.log"
    with pytest.raises(ConfigurationError, match="logging.file"):
        RuntimeConfig.from_file(write_config(tmp_path, document))
    document["logging"]["file"] = None
    document["vision"]["face_tracking_enabled"] = True
    document["vision"]["detector"]["cascade_path"] = "missing.xml"
    with pytest.raises(ConfigurationError, match="cascade_path"):
        RuntimeConfig.from_file(write_config(tmp_path, document))


def test_invalid_startup_never_constructs_application(tmp_path, monkeypatch):
    from robot import main
    path = tmp_path / "bad.json"
    path.write_text('{}')
    monkeypatch.setattr(main, "build_application", lambda **kwargs: pytest.fail("Application constructed before validation"))
    monkeypatch.setattr(main.logging, "FileHandler", lambda *a, **kw: pytest.fail("Log opened before validation"))
    monkeypatch.setattr("sys.argv", ["phos", "--config", str(path)])
    with pytest.raises(SystemExit) as error:
        main.main()
    assert error.value.code == 2


def test_cli_config_only_and_overrides_use_same_validation(document, tmp_path, monkeypatch, caplog):
    from robot import main
    document["logging"]["file"] = None
    document["display"]["fps"] = 19
    path = write_config(tmp_path, document)
    seen = []
    async def run(*, config, lifecycle=None, web_server=None):
        seen.append((config, lifecycle, web_server))
    monkeypatch.setattr(main, "async_main", run)
    monkeypatch.setattr(main.logging, "basicConfig", lambda **kw: None)
    monkeypatch.setattr("sys.argv", ["phos", "--config", str(path)])
    main.main()
    assert seen[-1][0].display_fps == 19 and not seen[-1][0].vision_enabled
    assert seen[-1][1] is not None and seen[-1][2] is not None
    monkeypatch.setattr("sys.argv", ["phos", "--config", str(path), "--expression-provider", "aws", "--expression-debug"])
    main.main()
    assert seen[-1][0].expression_enabled and seen[-1][0].expression_provider == "aws"
    assert seen[-1][0].expression_diagnostics and seen[-1][0].display_fps == 19
    assert "deprecated" in caplog.text
    assert yaml.safe_load(path.read_text()) == document


def test_explicit_file_loading_does_not_consult_another_default_file(document, tmp_path, monkeypatch):
    import robot.config as module
    path = write_config(tmp_path, document)
    monkeypatch.setattr(module, "DEFAULT_CONFIG_PATH", tmp_path / "missing-default.yaml")
    assert RuntimeConfig.from_file(path).display_fps == document["display"]["fps"]


def test_legacy_voice_document_receives_pre_roll_default(document, tmp_path):
    del document["voice"]["vad"]["pre_roll_ms"]
    config = RuntimeConfig.from_file(write_config(tmp_path, document))
    assert config.voice_pre_roll_ms == 300


def test_legacy_document_without_mcp_uses_the_safe_streamable_http_defaults(document, tmp_path):
    del document["mcp"]

    config = RuntimeConfig.from_file(write_config(tmp_path, document))

    assert (config.mcp_enabled, config.mcp_host, config.mcp_port, config.mcp_path) == (True, "127.0.0.1", 8001, "/mcp")


def test_legacy_voice_document_receives_debug_defaults(document, tmp_path):
    del document["voice"]["debug"]
    config = RuntimeConfig.from_file(write_config(tmp_path, document))
    assert not config.voice_debug_dump_utterance_wav
    assert config.voice_debug_utterance_wav_path == Path("/tmp/phos-last-utterance.wav")


@pytest.mark.parametrize("value", [-1, 1001, 1.5, "300"])
def test_voice_pre_roll_requires_integer_milliseconds_in_range(document, tmp_path, value):
    document["voice"]["vad"]["pre_roll_ms"] = value
    with pytest.raises(ConfigurationError): RuntimeConfig.from_file(write_config(tmp_path, document))


@pytest.mark.parametrize("key,value", [("dump_utterance_wav", "false"), ("utterance_wav_path", None), ("utterance_wav_path", "")])
def test_voice_debug_configuration_is_strict(document, tmp_path, key, value):
    document["voice"]["debug"][key] = value
    with pytest.raises(ConfigurationError): RuntimeConfig.from_file(write_config(tmp_path, document))
