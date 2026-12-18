"""Verify mandatory PHOS resources and user-relative paths from an installed artifact."""
from __future__ import annotations

from importlib import resources
from pathlib import Path
import os
import tempfile

import robot
from robot.config import DEFAULT_CONFIG_PATH, RuntimeConfig
from robot.launcher import initialize_user_config
from robot.ui.skins import SkinRepository
from robot.vision.model_store import (MODEL_RELATIVE_PATH, MODEL_SHA256,
                                      OBJECT_MODEL_RELATIVE_PATH, OBJECT_MODEL_SHA256,
                                      OBJECT_MODEL_REVISION,
                                      SUPPORTED_MODEL, SUPPORTED_OBJECT_MODEL,
                                      ExpressionModelStore, ObjectAwarenessModelStore)
from robot.web.openapi import load_spec, validate


def main() -> None:
    checkout = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    package_path = Path(robot.__file__).resolve()
    assert not package_path.is_relative_to(checkout), "resource check imported PHOS from the source checkout"

    config = RuntimeConfig.from_file()
    packaged_config = DEFAULT_CONFIG_PATH.resolve()
    assert packaged_config.is_file()
    assert (packaged_config.parent / "skins.yaml").is_file()
    assert config.resolve_startup_splash_image().is_file()
    assert config.resolve_startup_ready_sound().is_file()
    assert resources.files("robot.web").joinpath("templates/login.html").is_file()
    assert resources.files("robot.web").joinpath("static/admin.css").is_file()
    assert resources.files("robot.web").joinpath("static/swagger-ui/swagger-ui-bundle.js").is_file()
    assert resources.files("robot.vision").joinpath("opencv-zoo-LICENSE").is_file()
    assert SUPPORTED_OBJECT_MODEL.sha256 == OBJECT_MODEL_SHA256
    assert SUPPORTED_OBJECT_MODEL.filename == OBJECT_MODEL_RELATIVE_PATH.name
    assert OBJECT_MODEL_REVISION in SUPPORTED_OBJECT_MODEL.source_url
    assert SUPPORTED_MODEL.sha256 == MODEL_SHA256
    assert SUPPORTED_MODEL.filename == MODEL_RELATIVE_PATH.name
    openapi_resource = resources.files("robot.web").joinpath("openapi.yaml")
    assert openapi_resource.is_file()
    spec = validate()
    assert load_spec() == spec and spec["openapi"].startswith("3.1.")
    canonical_spec = checkout / "docs" / "api" / "openapi.yaml"
    assert openapi_resource.read_bytes() == canonical_spec.read_bytes()

    config_path = Path(tempfile.mkdtemp(prefix="PHOS resources café ")) / "user data" / "phos.yaml"
    user_config, created = initialize_user_config(config_path)
    assert created and not user_config.simulation_enabled
    assert not user_config.expression_enabled
    assert user_config.resolve_path(user_config.expression_model_path) == (config_path.parent / MODEL_RELATIVE_PATH).resolve()
    model_state = ExpressionModelStore(config_path.parent).state(
        user_config.expression_model_path, base_dir=config_path.parent)
    assert not model_state["managed_available"]
    object_state = ObjectAwarenessModelStore(config_path.parent).state(
        user_config.object_awareness_model_path, base_dir=config_path.parent)
    assert not object_state["managed_available"]
    assert not (config_path.parent / OBJECT_MODEL_RELATIVE_PATH).exists()
    catalog_path = user_config.resolve_path(user_config.appearance_catalog_file)
    assert catalog_path == (config_path.parent / "skins.yaml").resolve()
    skin_ids = {skin.id for skin in SkinRepository(config_path, catalog_file=catalog_path).list()}
    assert {"phos-default", "minimal", "ambient", "aurora"} <= skin_ids
    print("installed PHOS runtime resources and user-relative skin catalog passed")


if __name__ == "__main__":
    main()
