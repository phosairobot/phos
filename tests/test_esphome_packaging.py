from pathlib import Path


ROOT = Path(__file__).parents[1]


def test_esphome_extra_declares_native_api_and_mdns_dependencies():
    metadata = (ROOT / "pyproject.toml").read_text()

    assert 'cryptography>=48,<49' in metadata
    assert 'esphome = ["aioesphomeapi>=46,<46.29; python_version >= \'3.11\'", "zeroconf>=0.131,<1; python_version >= \'3.11\'"]' in metadata


def test_unified_installer_smoke_checks_esphome_extra():
    installer = (ROOT / "scripts/install-phos.sh").read_text()

    assert '"$VENV/bin/python" -m pip install -e \'.[all]\'' in installer
    assert '"$VENV/bin/pip" install -e \'.[all]\'' not in installer
    assert "import aioesphomeapi" in installer
    assert "import zeroconf" in installer


def test_ci_installs_and_checks_optional_mqtt_and_esphome_integration_dependencies():
    workflow = (ROOT / ".github/workflows/ci.yml").read_text()

    assert workflow.count(".[web,mcp,aws,voice,mqtt,mqtt-test,esphome") == 2
    assert "pipx inject phos-robot 'opencv-python-headless>=4.10,<5'" in workflow
    assert workflow.count("from aioesphomeapi.model import SensorInfo") == 2
    assert workflow.count("import zeroconf, aiomqtt, amqtt.broker") == 2
