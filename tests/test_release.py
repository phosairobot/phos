"""Release metadata and packaged canonical configuration remain consistent."""
import importlib.util
from pathlib import Path
import shutil
import sys
import yaml

from robot import __version__
from robot.config import ConfigRepository, DEFAULT_CONFIG_PATH
from robot.web.openapi import load_spec


def test_authoritative_version_and_package_metadata():
    project = (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text()
    assert 'dynamic = ["version"]' in project
    assert 'version = {attr = "robot.__version__"}' in project
    assert '"share/phos/config" = ["config/phos.yaml", "config/skins.yaml"]' in project
    assert load_spec()["info"]["version"] == __version__


def test_python_compatibility_declarations_match_the_supported_feature_matrix():
    root = Path(__file__).resolve().parents[1]
    project = (root / "pyproject.toml").read_text(encoding="utf-8")
    installer = (root / "scripts" / "install-phos.sh").read_text(encoding="utf-8")

    # The standard MCP and Web interfaces require Python 3.11+; hardware and
    # external integration extras remain independent of this baseline.
    assert 'requires-python = ">=3.11"' in project
    assert "python_version >= '3.11'" in project
    assert "sys.version_info < (3, 11)" in installer


def test_installed_package_uses_shipped_canonical_yaml(tmp_path, monkeypatch):
    # Mimic a venv install with no source-checkout config/ directory.
    source = Path(__file__).resolve().parents[1] / "src/robot/config.py"
    module_path = tmp_path / "lib/robot/config.py"
    module_path.parent.mkdir(parents=True)
    shutil.copyfile(source, module_path)
    config_directory = tmp_path / "share/phos/config"
    config_directory.mkdir(parents=True)
    shutil.copyfile(Path(__file__).resolve().parents[1] / "config/phos.yaml", config_directory / "phos.yaml")
    monkeypatch.setattr(sys, "prefix", str(tmp_path))
    spec = importlib.util.spec_from_file_location("packaged_robot_config", module_path)
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)
    spec.loader.exec_module(module)
    assert module.DEFAULT_CONFIG_PATH == config_directory / "phos.yaml"
    assert module.ConfigRepository().active_path == config_directory / "phos.yaml"
    assert module.ConfigRepository().load().display_width == 800
    assert module.RuntimeConfig.from_file().display_width == 800
