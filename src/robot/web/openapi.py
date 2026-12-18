# SPDX-License-Identifier: Apache-2.0
"""Validate the checked-in OpenAPI contract without a runtime dependency."""
from __future__ import annotations
import json
from importlib import resources
from pathlib import Path


def _specification_resource():
    """Use the packaged resource; fall back only for a repository checkout."""
    resource = resources.files("robot.web").joinpath("openapi.yaml")
    if resource.is_file():
        return resource

    # docs/api/openapi.yaml is the canonical source and remains directly
    # loadable when running from a source checkout. Builds copy it into the
    # package; installed wheels and sdists never rely on this repository path.
    repository = Path(__file__).resolve().parents[3]
    source = repository / "docs" / "api" / "openapi.yaml"
    if (repository / "pyproject.toml").is_file() and source.is_file():
        return source
    raise FileNotFoundError("PHOS OpenAPI resource robot.web/openapi.yaml is missing")


SPEC_PATH = _specification_resource()

def load_spec():
    # JSON is valid YAML 1.2, keeping validation available on the Pi without
    # adding a parser dependency to the robot runtime.
    return json.loads(SPEC_PATH.read_text(encoding="utf-8"))

def validate():
    spec = load_spec()
    assert spec["openapi"].startswith("3.1."), "OpenAPI 3.1 is required"
    assert spec["info"]["title"] and spec["info"]["version"]
    assert isinstance(spec["paths"], dict) and spec["components"]["schemas"]
    for path, operations in spec["paths"].items():
        assert path.startswith("/api/v1/") and isinstance(operations, dict)
        for method, operation in operations.items():
            assert method in {"get", "post", "patch", "put", "delete"}
            assert "responses" in operation
    for reference in _references(spec):
        assert _resolve(spec, reference) is not None, f"unresolved OpenAPI reference: {reference}"
    return spec


def _references(value):
    if isinstance(value, dict):
        if "$ref" in value:
            yield value["$ref"]
        for item in value.values():
            yield from _references(item)
    elif isinstance(value, list):
        for item in value:
            yield from _references(item)


def _resolve(document, reference):
    if not isinstance(reference, str) or not reference.startswith("#/"):
        return None
    current = document
    for part in reference[2:].split("/"):
        if not isinstance(current, dict):
            return None
        current = current.get(part.replace("~1", "/").replace("~0", "~"))
        if current is None:
            return None
    return current

if __name__ == "__main__":
    validate()
    print(f"valid OpenAPI 3.1 document: {SPEC_PATH}")
