"""Camera resolution remains editable through the canonical Web Admin form."""
import pytest
import yaml

from robot.config import load_document
from robot.web.configuration import ConfigurationService
from robot.web.domains import domain_sections


def _vision_form(service, resolution):
    document = service.read()
    form = {"revision": service.revision(document)}
    for group in domain_sections(document, "runtime_vision"):
        for field in group["fields"]:
            value = field["value"]
            if field["kind"] == "checkbox":
                value = "on" if value else ""
            elif field["kind"] in {"number", "text", "array", "structured", "camera_resolution"}:
                value = "" if value is None else str(value)
            form[field["name"]] = value
    form["vision.camera_resolution"] = resolution
    return form


@pytest.mark.parametrize("resolution,expected", [
    ("auto", "auto"),
    ("[800, 600]", [800, 600]),
])
def test_web_admin_vision_form_accepts_auto_and_manual_resolution(tmp_path, resolution, expected):
    path = tmp_path / "phos.yaml"
    path.write_text(yaml.safe_dump(load_document(), sort_keys=False), encoding="utf-8")
    service = ConfigurationService(path)

    groups = domain_sections(service.read(), "runtime_vision")
    field = next(field for group in groups for field in group["fields"]
                 if field["name"] == "vision.camera_resolution")
    assert field["kind"] == "camera_resolution"
    assert "auto" in field["help"].lower()
    prepared = service.prepare_form_update(
        _vision_form(service, resolution), area="runtime_vision")
    assert prepared.document["vision"]["camera_resolution"] == expected
