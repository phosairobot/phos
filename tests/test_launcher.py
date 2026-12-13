import io
from pathlib import Path
import sys

import pytest

from robot.config import RuntimeConfig
from robot.launcher import (
    CredentialDeliveryError,
    default_user_config_path,
    display_first_run_credential,
    initialize_user_config,
    issue_first_run_credential,
    main,
)
from robot.secrets import SecretsService
from robot.services import AgentCredentialError, AgentCredentialService


def test_default_config_path_uses_platform_user_locations(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(tmp_path / "roaming"))
    assert default_user_config_path() == tmp_path / "roaming" / "PHOS" / "phos.yaml"

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.delenv("APPDATA")
    assert default_user_config_path() == Path.home() / "Library" / "Application Support" / "PHOS" / "phos.yaml"

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    assert default_user_config_path() == tmp_path / "xdg" / "phos" / "phos.yaml"


def test_first_run_configuration_is_safe_canonical_and_persistent(tmp_path):
    path = tmp_path / "user-data" / "config" / "phos.yaml"
    config, created = initialize_user_config(path)

    assert created
    assert path.is_file()
    assert config.display_backend == "auto"
    assert config.camera_provider == "auto"
    assert config.camera_resolution == "auto"
    assert config.simulation_enabled is False
    assert config.mcp_enabled and config.mcp_host == "127.0.0.1"
    assert config.mcp_authentication_mode == "bearer"
    assert config.agent_registry.default_identity.permission_profile.value == "observer"
    assert config.agent_registry.credential_refs == {"local-observer": "mcp.local_observer.token"}
    assert config.web_enabled is True
    assert config.web_host == "127.0.0.1"
    assert config.hardware_controller_enabled is False
    assert config.mqtt_enabled is False and config.esphome_enabled is False
    assert not config.voice_enabled and not config.tts_enabled
    assert not config.face_tracking_enabled and not config.camera_preview_enabled
    assert not config.expression_enabled and not config.object_awareness_enabled
    assert config.resolve_path(config.expression_model_path) == (path.parent / "models/expression/facial_expression_recognition_mobilefacenet_2022july.onnx").resolve()
    assert not config.resolve_path(config.expression_model_path).exists()
    assert all(not sensor["enabled"] for sensor in config.to_dict()["sensors"].values())
    assert "mcp.local_observer.token" in path.read_text()


def test_first_run_seeds_packaged_skin_catalog_for_user_relative_path(tmp_path, monkeypatch):
    from robot.config import DEFAULT_CONFIG_PATH
    from robot.ui.skins import SkinRepository

    unrelated_cwd = tmp_path / "unrelated working directory"
    unrelated_cwd.mkdir()
    monkeypatch.chdir(unrelated_cwd)
    path = tmp_path / "persistent user data" / "PHOS café" / "phos.yaml"

    config, created = initialize_user_config(path)

    catalog = path.parent / "skins.yaml"
    assert created
    assert catalog.is_file()
    assert catalog.read_bytes() == (DEFAULT_CONFIG_PATH.parent / "skins.yaml").read_bytes()
    assert config.resolve_path(config.appearance_catalog_file) == catalog.resolve()
    skin_ids = {skin.id for skin in SkinRepository(path, catalog_file=catalog).list()}
    assert {"phos-default", "minimal", "ambient"} <= skin_ids


def test_existing_skin_catalog_override_is_preserved_on_configuration_load(tmp_path):
    path = tmp_path / "user data" / "phos.yaml"
    initialize_user_config(path)
    catalog = path.parent / "skins.yaml"
    catalog.write_text("schema_version: 1\nskins: []\n", encoding="utf-8")
    override = catalog.read_bytes()

    config, created = initialize_user_config(path)

    assert not created
    assert config.resolve_path(config.appearance_catalog_file) == catalog.resolve()
    assert catalog.read_bytes() == override


def test_existing_user_configuration_is_never_replaced(tmp_path):
    path = tmp_path / "phos.yaml"
    config, created = initialize_user_config(path)
    assert created
    customized = config.to_dict()
    customized["display"]["backend"] = "memory"
    customized["mcp"]["port"] = 8123
    RuntimeConfig.from_dict(customized, base_dir=path.parent).save(path)
    original = path.read_bytes()

    loaded, created_again = initialize_user_config(path)

    assert not created_again
    assert loaded.display_backend == "memory"
    assert loaded.mcp_port == 8123
    assert path.read_bytes() == original


def test_unavailable_configuration_directory_creates_no_secret_store(tmp_path):
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("occupied", encoding="utf-8")
    path = blocker / "phos.yaml"

    with pytest.raises(OSError):
        initialize_user_config(path)

    assert not (tmp_path / ".phos-secrets").exists()


def test_interrupted_atomic_config_publication_can_be_retried(tmp_path, monkeypatch):
    path = tmp_path / "config" / "phos.yaml"
    def fail_link(*_args):
        raise OSError("link unavailable")

    monkeypatch.setattr("robot.launcher.os.link", fail_link)

    with pytest.raises(OSError, match="link unavailable"):
        initialize_user_config(path)

    assert not path.exists()
    assert not (path.parent / ".phos-secrets").exists()
    assert list(path.parent.iterdir()) == []

    monkeypatch.undo()
    config, created = initialize_user_config(path)
    assert created and path.is_file()
    assert config.mcp_authentication_mode == "bearer"


def test_first_run_credential_uses_existing_service_and_is_not_redisclosed(tmp_path):
    path = tmp_path / "phos.yaml"
    config, created = initialize_user_config(path)
    assert created

    issued = issue_first_run_credential(config, path, terminal_available=True)
    assert issued.agent_id == "local-observer"
    assert issued.token
    assert issued.status.active
    assert issued.token not in path.read_text()

    store = SecretsService(path.parent / ".phos-secrets")
    credentials = AgentCredentialService(config.agent_registry, store)
    with pytest.raises(AgentCredentialError, match="credential_already_exists"):
        credentials.create("local-observer")
    loaded, created_again = initialize_user_config(path)
    assert not created_again
    assert credentials.status("local-observer").active
    assert loaded.agent_registry.default_identity.permission_profile.value == "observer"
    assert issue_first_run_credential(loaded, path, terminal_available=True) is None


class _Terminal(io.StringIO):
    def isatty(self):
        return True


class _FailingTerminal(_Terminal):
    def write(self, value):
        raise OSError("terminal disconnected")


def test_missing_credential_requires_terminal_and_does_not_issue(tmp_path):
    path = tmp_path / "phos.yaml"
    config, _ = initialize_user_config(path)

    with pytest.raises(CredentialDeliveryError, match="No credential was issued"):
        issue_first_run_credential(config, path, terminal_available=False)

    assert not AgentCredentialService(
        config.agent_registry, SecretsService(path.parent / ".phos-secrets")
    ).status("local-observer").active


def test_credential_issue_failure_is_retried_without_replacing_config(tmp_path, monkeypatch):
    path = tmp_path / "phos.yaml"
    config, created = initialize_user_config(path)
    assert created
    original_config = path.read_bytes()
    real_create = AgentCredentialService.create

    def fail_once(service, agent_id):
        monkeypatch.setattr(AgentCredentialService, "create", real_create)
        raise AgentCredentialError("credential_creation_failed")

    monkeypatch.setattr(AgentCredentialService, "create", fail_once)
    with pytest.raises(AgentCredentialError, match="credential_creation_failed"):
        issue_first_run_credential(config, path, terminal_available=True)
    assert path.read_bytes() == original_config
    assert not AgentCredentialService(
        config.agent_registry, SecretsService(path.parent / ".phos-secrets")
    ).status("local-observer").active

    retried = issue_first_run_credential(config, path, terminal_available=True)
    assert retried is not None
    assert retried.token not in path.read_text()


def test_terminal_delivery_failure_revokes_only_new_credential(tmp_path):
    path = tmp_path / "phos.yaml"
    config, _ = initialize_user_config(path)
    issued = issue_first_run_credential(config, path, terminal_available=True)

    with pytest.raises(CredentialDeliveryError, match="newly issued credential was revoked"):
        display_first_run_credential(issued, config, path, _FailingTerminal())

    credentials = AgentCredentialService(config.agent_registry, SecretsService(path.parent / ".phos-secrets"))
    assert not credentials.status("local-observer").active
    replacement = issue_first_run_credential(config, path, terminal_available=True)
    assert replacement is not None


def test_terminal_delivery_is_once_and_never_uses_non_tty(tmp_path):
    path = tmp_path / "phos.yaml"
    config, _ = initialize_user_config(path)
    issued = issue_first_run_credential(config, path, terminal_available=True)
    terminal = _Terminal()

    display_first_run_credential(issued, config, path, terminal)

    assert terminal.getvalue().count(issued.token) == 1
    assert issued.token not in path.read_text()
    assert issued.token not in (path.parent / ".phos-secrets" / "secrets.enc").read_text()

    with pytest.raises(CredentialDeliveryError):
        display_first_run_credential(issued, config, path, io.StringIO())


def test_noninteractive_first_start_does_not_create_config_or_credential(tmp_path, monkeypatch):
    path = tmp_path / "phos.yaml"
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)

    with pytest.raises(SystemExit) as error:
        main(["start", "--config", str(path)])

    assert error.value.code == 2
    assert not path.exists()
    assert not (tmp_path / ".phos-secrets").exists()


def test_noninteractive_recovery_does_not_issue_into_existing_config(tmp_path, monkeypatch, capsys):
    path = tmp_path / "phos.yaml"
    config, _ = initialize_user_config(path)
    secrets = SecretsService(path.parent / ".phos-secrets")
    assert not AgentCredentialService(config.agent_registry, secrets).status("local-observer").active
    monkeypatch.setattr(sys.stdout, "isatty", lambda: False)

    with pytest.raises(SystemExit) as error:
        main(["start", "--config", str(path)])

    assert error.value.code == 2
    assert "No credential was issued" in capsys.readouterr().err
    assert not AgentCredentialService(config.agent_registry, secrets).status("local-observer").active
