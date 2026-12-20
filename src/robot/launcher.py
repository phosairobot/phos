# SPDX-License-Identifier: Apache-2.0
"""Minimal native workstation launcher for PHOS."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import sys
import tempfile

from robot.config import ConfigRepository, ConfigurationError, DEFAULT_CONFIG_PATH, RuntimeConfig, load_document
from robot.secrets import SecretsService
from robot.services import AgentCredentialError, AgentCredentialService
from robot.vision.model_store import MODEL_RELATIVE_PATH


class CredentialDeliveryError(RuntimeError):
    """A workstation observer credential cannot be safely disclosed."""


def default_user_config_path() -> Path:
    """Return the platform's persistent per-user PHOS configuration path."""
    if sys.platform == "win32":
        root = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
        return root / "PHOS" / "phos.yaml"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "PHOS" / "phos.yaml"
    root = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")).expanduser()
    if not root.is_absolute():
        root = Path.home() / ".config"
    return root / "phos" / "phos.yaml"


def _initial_config(path: Path) -> RuntimeConfig:
    """Build safe workstation defaults from the canonical configuration."""
    document = load_document(DEFAULT_CONFIG_PATH)
    document["web"].update({"enabled": True, "host": "127.0.0.1"})
    document["mqtt"]["enabled"] = False
    document["esphome"]["enabled"] = False
    document["simulation"] = {"enabled": False, "scenario_file": None}
    document["mcp"].update({
        "enabled": True,
        "host": "127.0.0.1",
        "authentication": {"mode": "bearer", "anonymous_permission_profile": "observer"},
    })
    document["agents"] = {
        "default_agent": "local-observer",
        "entries": [{
            "id": "local-observer",
            "display_name": "Local PHOS observer",
            "permission_profile": "observer",
            "credential": {"type": "bearer", "secret_ref": "mcp.local_observer.token"},
        }],
    }
    document["display"].update({"backend": "auto", "fullscreen": False})
    # Workstation model assets live with persistent user data, not relative to
    # the source checkout or the disposable package environment. This only
    # affects newly generated workstation configuration.
    document["expression"]["local"]["model_path"] = MODEL_RELATIVE_PATH.as_posix()
    # Workstation users should not need to know their camera's supported modes.
    document["vision"]["camera_resolution"] = "auto"
    document["vision"]["camera_provider"] = "auto"
    document["hardware_controller"]["enabled"] = False
    for sensor in document["sensors"].values():
        sensor["enabled"] = False
    document["led_ring"]["enabled"] = False
    document["touch"]["enabled"] = False
    document["voice"]["enabled"] = False
    document["tts"]["enabled"] = False
    document["vision"]["face_tracking_enabled"] = False
    document["vision"]["camera_preview"]["enabled"] = False
    document["expression"]["enabled"] = False
    document["object_awareness"]["enabled"] = False
    document["startup"]["ready_sound"]["enabled"] = False
    document["logging"]["file"] = None
    return RuntimeConfig.from_dict(document, base_dir=path.parent)


def _install_default_skin_catalog(config: RuntimeConfig, config_path: Path) -> None:
    """Seed the canonical catalog beside a workstation config without overwriting it.

    Relative runtime paths are based on the user's persistent config directory.
    The packaged canonical catalog therefore needs a persistent copy there; an
    existing catalog remains an operator-owned override.
    """
    configured = config.appearance_catalog_file
    if configured is None:
        return
    catalog_path = config.resolve_path(configured)
    expected_path = config_path.parent / "skins.yaml"
    if catalog_path != expected_path.resolve() or catalog_path.exists():
        return

    from robot.config import DEFAULT_CONFIG_PATH

    source = DEFAULT_CONFIG_PATH.parent / "skins.yaml"
    if not source.is_file():
        raise ConfigurationError("The packaged PHOS skin catalog is unavailable.")
    descriptor, candidate_name = tempfile.mkstemp(
        prefix=".phos-skins-", suffix=".yaml", dir=config_path.parent)
    os.close(descriptor)
    candidate = Path(candidate_name)
    try:
        shutil.copyfile(source, candidate)
        try:
            os.link(candidate, catalog_path)
        except FileExistsError:
            # Another PHOS process or the user supplied the catalog concurrently.
            if not catalog_path.is_file():
                raise ConfigurationError("The workstation skin catalog path is not a regular file.")
    finally:
        candidate.unlink(missing_ok=True)


def initialize_user_config(path: Path | None = None) -> tuple[RuntimeConfig, bool]:
    """Load an existing config or persist canonical workstation defaults once.

    A same-directory hard link publishes a fully validated temporary config
    without replacing a file another process created concurrently.
    """
    target = Path(path or default_user_config_path()).expanduser().resolve()
    repository = ConfigRepository(target)
    if target.exists():
        config = repository.load()
        _install_default_skin_catalog(config, target)
        return config, False

    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = _initial_config(target)
    descriptor, candidate_name = tempfile.mkstemp(
        prefix=".phos-initial-", suffix=".yaml", dir=target.parent)
    os.close(descriptor)
    candidate = Path(candidate_name)
    try:
        candidate.unlink()
        config.save(candidate)
        try:
            os.link(candidate, target)
        except FileExistsError:
            if not target.exists():
                raise ConfigurationError("The user configuration path is not a regular file.")
            config = repository.load()
            _install_default_skin_catalog(config, target)
            return config, False
        _install_default_skin_catalog(config, target)
        return config, True
    finally:
        candidate.unlink(missing_ok=True)


def issue_first_run_credential(config: RuntimeConfig, config_path: Path, *, terminal_available: bool):
    """Create the workstation observer bearer only when absent and deliverable."""
    if not config.mcp_enabled or config.mcp_authentication_mode != "bearer":
        return None
    identity = config.agent_registry.default_identity
    if identity.permission_profile.value != "observer":
        return None
    if (identity.id != "local-observer"
            or config.agent_registry.credential_refs.get(identity.id) != "mcp.local_observer.token"):
        return None
    secret_store = SecretsService(Path(config_path).parent / ".phos-secrets")
    credentials = AgentCredentialService(config.agent_registry, secret_store)
    if credentials.status(identity.id).active:
        return None
    if not terminal_available:
        raise CredentialDeliveryError(
            "The workstation observer credential is not configured. Start `phos start` "
            "in an interactive terminal to issue it, or use the existing authenticated "
            "Web Admin Settings → Agents credential workflow. No credential was issued."
        )
    return credentials.create(identity.id)


def display_first_run_credential(credential, config: RuntimeConfig, config_path: Path, stream=None) -> None:
    """Disclose the newly issued bearer once to a TTY, rolling it back on write failure."""
    stream = stream or sys.stdout
    credentials = AgentCredentialService(
        config.agent_registry,
        SecretsService(Path(config_path).parent / ".phos-secrets"),
    )
    try:
        if not stream.isatty():
            raise OSError("interactive terminal unavailable")
        endpoint = f"http://{config.mcp_host}:{config.mcp_port}{config.mcp_path}"
        message = (
            "PHOS first-run MCP observer credential — shown once; copy it to your client now.\n"
            f"Endpoint: {endpoint}\n"
            f"Bearer token: {credential.token}\n"
            "The token is stored in PHOS's encrypted local secret store and is not saved in YAML.\n"
        )
        stream.write(message)
        stream.flush()
    except (BrokenPipeError, OSError, KeyboardInterrupt) as error:
        try:
            credentials.revoke(credential.agent_id)
        except AgentCredentialError:
            raise CredentialDeliveryError(
                "Credential delivery failed. Use the existing authenticated Web Admin "
                "Settings → Agents workflow to rotate or revoke the local observer credential."
            ) from None
        raise CredentialDeliveryError(
            "Credential delivery failed; the newly issued credential was revoked. "
            "Retry `phos start` in an interactive terminal."
        ) from None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Start PHOS with persistent per-user configuration.")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start", help="initialize first-run defaults if needed and start PHOS")
    start.add_argument("--config", type=Path, help="use this YAML path instead of the default user configuration")
    arguments = parser.parse_args(argv)
    config_path = Path(arguments.config or default_user_config_path()).expanduser().resolve()

    if not config_path.exists() and not sys.stdout.isatty():
        parser.error(
            "First startup must run in an interactive terminal. No configuration or "
            "credential was created. Retry `phos start` in a terminal, or provision "
            "the configured observer through the existing authenticated Web Admin "
            "Settings → Agents workflow."
        )

    try:
        config, _created = initialize_user_config(config_path)
        credential = issue_first_run_credential(
            config, config_path, terminal_available=sys.stdout.isatty())
    except (ConfigurationError, CredentialDeliveryError, AgentCredentialError, OSError, TypeError, ValueError) as error:
        parser.error(str(error))

    if credential is not None:
        try:
            display_first_run_credential(credential, config, config_path)
        except CredentialDeliveryError as error:
            parser.error(str(error))

    from robot.main import main as runtime_main

    previous_argv = sys.argv
    sys.argv = [previous_argv[0], "--config", str(config_path)]
    try:
        runtime_main()
    finally:
        sys.argv = previous_argv


if __name__ == "__main__":
    main()
