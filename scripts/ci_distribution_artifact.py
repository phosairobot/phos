"""Check release artifacts for PHOS metadata, resources, and dependency scope."""
from __future__ import annotations

from email.parser import BytesParser
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tarfile
from zipfile import ZipFile

from packaging.requirements import Requirement


def fail(message: str) -> None:
    raise SystemExit(message)


def build_pipx_upgrade_fixture(repository: Path, directory: Path, version: str) -> None:
    """Build a lower-version test-only wheel and expose it via a local index."""
    files = subprocess.check_output(["git", "ls-files", "-z"], cwd=repository).split(b"\0")
    with tempfile.TemporaryDirectory(prefix="phos-pipx-upgrade-fixture-") as temporary:
        project = Path(temporary) / "project"
        project.mkdir()
        for encoded in files:
            if not encoded:
                continue
            relative = Path(encoded.decode())
            source = repository / relative
            if source.is_file():
                target = project / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)

        init = project / "src" / "robot" / "__init__.py"
        contents = init.read_text(encoding="utf-8")
        marker = f'__version__ = "{version}"'
        if marker not in contents:
            fail("could not find the authoritative package version for the pipx fixture")
        init.write_text(contents.replace(marker, '__version__ = "0.0.0"', 1), encoding="utf-8")
        wheel_directory = Path(temporary) / "wheel"
        wheel_directory.mkdir()
        result = subprocess.run(
            [sys.executable, "-m", "build", "--wheel", "--outdir", str(wheel_directory), str(project)],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            fail(f"test-only pipx upgrade fixture build failed: {result.stderr[-2000:]}")
        fixture = next(wheel_directory.glob("phos_robot-0.0.0-*.whl"))
        fixture_directory = directory / "pipx-upgrade-fixture"
        fixture_directory.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fixture, fixture_directory / fixture.name)
    print("pipx upgrade fixture built: phos-robot 0.0.0 (test-only; not publishable)")


def main(directory: Path, *, pipx_upgrade_fixture: bool = False) -> None:
    wheels = list(directory.glob("phos_robot-*.whl"))
    sdists = list(directory.glob("phos_robot-*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        fail("expected exactly one PHOS wheel and one source distribution")

    canonical_spec = Path(__file__).resolve().parents[1] / "docs" / "api" / "openapi.yaml"
    canonical_bytes = canonical_spec.read_bytes()
    with ZipFile(wheels[0]) as wheel:
        names = set(wheel.namelist())
        metadata_path = next((name for name in names if name.endswith(".dist-info/METADATA")), None)
        if metadata_path is None:
            fail("wheel METADATA is missing")
        metadata = BytesParser().parsebytes(wheel.read(metadata_path))
        if metadata.get("Name") != "phos-robot":
            fail("wheel project name does not match pyproject.toml")
        if metadata.get("License-Expression") != "Apache-2.0":
            fail("wheel does not declare the Apache-2.0 SPDX license expression")
        wheel_file_count = len(names)

        required_wheel_files = {
            "robot/launcher.py",
            "robot/assets/images/neon_phos_logo-startup-800x600.png",
            "robot/assets/audio/phos-startup.wav",
            "robot/web/templates/login.html",
            "robot/web/static/swagger-ui/swagger-ui-bundle.js",
            "robot/vision/opencv-zoo-LICENSE",
            "robot/web/openapi.yaml",
            f"phos_robot-{metadata['Version']}.data/data/share/phos/config/phos.yaml",
            f"phos_robot-{metadata['Version']}.data/data/share/phos/config/skins.yaml",
        }
        missing = required_wheel_files - names
        if missing:
            fail(f"wheel is missing required runtime resources: {sorted(missing)}")
        if any(name.lower().endswith(".onnx") for name in names):
            fail("the optional facial-expression model must not be bundled in the standard wheel")
        if wheel.read("robot/web/openapi.yaml") != canonical_bytes:
            fail("wheel OpenAPI resource does not match docs/api/openapi.yaml")
        if not any(name.endswith(".dist-info/licenses/LICENSE") for name in names):
            fail("wheel LICENSE is missing")
        if not any(name.endswith(".dist-info/licenses/NOTICE") for name in names):
            fail("wheel NOTICE is missing")
        entry_points = next((name for name in names if name.endswith(".dist-info/entry_points.txt")), None)
        if entry_points is None or "phos = robot.launcher:main" not in wheel.read(entry_points).decode():
            fail("wheel phos console entry point is missing")

        requirements = [Requirement(value) for value in metadata.get_all("Requires-Dist", [])]
        base = {
            requirement.name.lower().replace("_", "-")
            for requirement in requirements
            if requirement.marker is None or "extra" not in str(requirement.marker)
        }
        expected_base = {
            "pyyaml", "certifi", "cryptography", "mcp", "flask", "flask-wtf", "werkzeug", "waitress", "qrcode",
            "pillow",
        }
        if base != expected_base:
            fail(f"unexpected standard dependencies: {sorted(base)}")
        if not metadata.get("Requires-Python", "").startswith(">=3.11"):
            fail("standard interfaces require package metadata to declare Python >=3.11")
        extras = set(metadata.get_all("Provides-Extra", []))
        if not {"mcp", "web", "all"}.issubset(extras):
            fail(f"legacy dependency extras are missing: {sorted(extras)}")

    with tarfile.open(sdists[0], "r:gz") as sdist:
        names = {member.name for member in sdist.getmembers() if member.isfile()}
        root = f"phos_robot-{metadata['Version']}/"
        required_sdist_files = {
            f"{root}LICENSE",
            f"{root}NOTICE",
            f"{root}README.md",
            f"{root}pyproject.toml",
            f"{root}config/phos.yaml",
            f"{root}config/skins.yaml",
            f"{root}src/robot/launcher.py",
            f"{root}src/robot/assets/images/neon_phos_logo-startup-800x600.png",
            f"{root}src/robot/assets/audio/phos-startup.wav",
            f"{root}src/robot/web/templates/login.html",
            f"{root}src/robot/web/static/admin.css",
            f"{root}src/robot/web/static/swagger-ui/swagger-ui-bundle.js",
            f"{root}src/robot/vision/model_store.py",
            f"{root}src/robot/vision/opencv-zoo-LICENSE",
            f"{root}docs/api/openapi.yaml",
            f"{root}setup.py",
        }
        missing = required_sdist_files - names
        if missing:
            fail(f"source distribution is missing files: {sorted(missing)}")
        if any(name.lower().endswith(".onnx") for name in names):
            fail("the optional facial-expression model must not be bundled in the standard source distribution")
        spec_member = sdist.getmember(f"{root}docs/api/openapi.yaml")
        spec_file = sdist.extractfile(spec_member)
        if spec_file is None or spec_file.read() != canonical_bytes:
            fail("source distribution OpenAPI source does not match docs/api/openapi.yaml")

    print(
        f"distribution artifacts passed: {metadata['Name']} {metadata['Version']}; "
        f"standard dependencies={sorted(base)}; wheel_files={wheel_file_count}"
    )
    if pipx_upgrade_fixture:
        build_pipx_upgrade_fixture(Path.cwd(), directory, metadata["Version"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--pipx-upgrade-fixture", action="store_true")
    arguments = parser.parse_args()
    main(arguments.directory, pipx_upgrade_fixture=arguments.pipx_upgrade_fixture)
