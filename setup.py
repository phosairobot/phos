# SPDX-License-Identifier: Apache-2.0
"""Build the package copy of the canonical documentation OpenAPI contract."""
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py


class BuildPyWithOpenAPI(build_py):
    """Package the one canonical spec without keeping an editable duplicate."""

    def run(self):
        super().run()
        source = Path(__file__).resolve().parent / "docs" / "api" / "openapi.yaml"
        if not source.is_file():
            raise FileNotFoundError(f"Canonical OpenAPI specification is missing: {source}")
        destination = Path(self.build_lib) / "robot" / "web" / "openapi.yaml"
        self.mkpath(str(destination.parent))
        self.copy_file(str(source), str(destination))

    def get_outputs(self, include_bytecode=1):
        outputs = super().get_outputs(include_bytecode)
        destination = str(Path(self.build_lib) / "robot" / "web" / "openapi.yaml")
        if not self.editable_mode and destination not in outputs:
            outputs.append(destination)
        return outputs


setup(cmdclass={"build_py": BuildPyWithOpenAPI})
