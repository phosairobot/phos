import json

import pytest

from robot.mqtt_discovery import DiscoveryError, parse_discovery


def parse(data, *, topic="homeassistant/sensor/room/temp/config", provider="broker"):
    return parse_discovery(provider, "homeassistant", topic, json.dumps(data).encode())


def test_abbreviated_sensor_translates_only_static_field():
    result = parse(
        {
            "stat_t": "~/state",
            "~": "room",
            "dev_cla": "temperature",
            "unit_of_meas": "°C",
            "val_tpl": "{{ value_json.environment.temperature }}",
            "uniq_id": "room-temp",
            "dev": {"ids": ["room-1"]},
        }
    )[0]
    assert result.diagnostic is None
    assert result.mapping["topic"] == "room/state"
    assert result.mapping["field"] == "environment.temperature"
    assert result.mapping["device_id"] == "room-1"
    assert result.mapping["quantity"] == "temperature_c"


def test_binary_motion_stays_motion_and_scoped_identity():
    data = {"stat_t": "room/motion", "dev_cla": "motion"}
    topic = "homeassistant/binary_sensor/room/motion/config"
    candidate = parse(data, topic=topic)[0]
    assert candidate.mapping["value_map"] == {"ON": "moving", "OFF": "stationary"}
    assert candidate.candidate_id == parse(data, topic=topic)[0].candidate_id
    assert (
        candidate.candidate_id
        != parse(data, topic=topic, provider="other")[0].candidate_id
    )


def test_device_components_and_removal():
    topic = "homeassistant/device/room/config"
    result = parse(
        {
            "dev": {"ids": "room"},
            "stat_t": "room/state",
            "cmps": {
                "temp": {
                    "p": "sensor",
                    "dev_cla": "temperature",
                    "unit_of_meas": "°C",
                    "val_tpl": "{{ value_json.temperature }}",
                },
                "old": {"p": "sensor"},
            },
        },
        topic=topic,
    )
    assert len(result) == 2
    assert result[0].component_id == "temp"
    assert result[1].diagnostic == "component_removed"
    assert parse_discovery("broker", "homeassistant", topic, b"") == ()


@pytest.mark.parametrize(
    "template",
    [
        "{{ value_json.temperature | float }}",
        "{{ cycler.__init__() }}",
        "{{ value_json.a.b.c.d.e }}",
    ],
)
def test_templates_are_never_executed(template):
    result = parse(
        {
            "stat_t": "room",
            "dev_cla": "temperature",
            "unit_of_meas": "°C",
            "val_tpl": template,
        }
    )[0]
    assert result.mapping is None and result.diagnostic == "unsupported_template"


def test_rejects_untrusted_topics_and_duplicate_keys():
    result = parse({"stat_t": "#", "dev_cla": "temperature", "unit_of_meas": "°C"})[0]
    assert result.mapping is None and result.diagnostic == "invalid_topic"
    with pytest.raises(DiscoveryError):
        parse_discovery(
            "broker", "homeassistant", "homeassistant/sensor/a/config", b'{"x":1,"x":2}'
        )


def test_bounded_inputs_and_unsupported_units():
    with pytest.raises(DiscoveryError):
        parse_discovery(
            "broker", "homeassistant", "homeassistant/sensor/a/config", b"x" * 16385
        )
    with pytest.raises(DiscoveryError):
        parse(
            {"cmps": {str(i): {"p": "sensor"} for i in range(33)}},
            topic="homeassistant/device/a/config",
        )
    result = parse({"stat_t": "room", "dev_cla": "temperature", "unit_of_meas": "K"})[0]
    assert result.mapping is None and result.diagnostic == "unsupported_unit"


def test_co2_measurement_method_must_not_be_guessed():
    result = parse(
        {"stat_t": "room/co2", "dev_cla": "carbon_dioxide", "unit_of_meas": "ppm"}
    )[0]
    assert result.mapping is None and result.diagnostic == "ambiguous_semantics"


def test_unknown_configuration_does_not_silently_change_interpretation():
    result = parse(
        {
            "stat_t": "room",
            "dev_cla": "temperature",
            "unit_of_meas": "°C",
            "unknown_option": True,
        }
    )[0]
    assert result.mapping is None and result.diagnostic == "unsupported_feature"


def test_alias_collisions_and_wrong_prefix_are_rejected():
    with pytest.raises(DiscoveryError):
        parse({"stat_t": "one", "state_topic": "two"})
    with pytest.raises(DiscoveryError):
        parse_discovery("broker", "homeassistant", "other/sensor/a/config", b"{}")


def test_candidate_revision_tracks_mapping_but_not_display_name():
    from robot.mqtt_discovery import candidate_revision

    base = {
        "stat_t": "room/temp",
        "dev_cla": "temperature",
        "unit_of_meas": "°C",
        "name": "Room",
    }
    first = parse(base)[0]
    renamed = parse({**base, "name": "Kitchen"})[0]
    moved = parse({**base, "stat_t": "other/temp"})[0]
    assert candidate_revision(first) == candidate_revision(renamed)
    assert candidate_revision(first) != candidate_revision(moved)


def test_discovery_configuration_topic_is_bounded():
    with pytest.raises(DiscoveryError):
        parse_discovery(
            "broker",
            "homeassistant",
            "homeassistant/sensor/" + "a" * 256 + "/config",
            b"{}",
        )


def test_unsupported_candidate_revision_tracks_changes_without_raw_payload():
    from dataclasses import asdict
    from robot.mqtt_discovery import candidate_revision

    first = parse(
        {"stat_t": "room/co2", "dev_cla": "carbon_dioxide", "unit_of_meas": "ppm"}
    )[0]
    second = parse(
        {"stat_t": "other/co2", "dev_cla": "carbon_dioxide", "unit_of_meas": "ppm"}
    )[0]
    assert first.diagnostic == second.diagnostic == "ambiguous_semantics"
    assert candidate_revision(first) != candidate_revision(second)
    assert "room/co2" not in str(asdict(first))


@pytest.mark.parametrize(
    "topic,payload,quantity,field",
    [
        # Synthetic HA sensor using the documented abbreviated fields.
        (
            "homeassistant/sensor/kitchen/temp/config",
            {
                "stat_t": "kitchen/temperature",
                "dev_cla": "temperature",
                "unit_of_meas": "°C",
                "uniq_id": "kitchen-temp",
            },
            "temperature_c",
            None,
        ),
        # Synthetic binary sensor, using MQTT discovery's ON/OFF convention.
        (
            "homeassistant/binary_sensor/hall/motion/config",
            {
                "stat_t": "hall/motion",
                "dev_cla": "motion",
                "pl_on": "ON",
                "pl_off": "OFF",
            },
            "motion",
            None,
        ),
        # Synthetic ESPHome-style per-entity topic and metadata; not a capture.
        (
            "homeassistant/sensor/esphome_node/temperature/config",
            {
                "stat_t": "esphome_node/sensor/temperature/state",
                "dev_cla": "temperature",
                "unit_of_meas": "°C",
                "uniq_id": "esphome-temp",
                "dev": {"ids": "esphome-node", "mf": "ESPHome"},
            },
            "temperature_c",
            None,
        ),
        # Synthetic Zigbee2MQTT-style shared JSON state; not a capture.
        (
            "homeassistant/sensor/zigbee_node/humidity/config",
            {
                "stat_t": "zigbee2mqtt/room",
                "dev_cla": "humidity",
                "unit_of_meas": "%",
                "val_tpl": "{{ value_json.humidity }}",
                "uniq_id": "zigbee-humidity",
            },
            "humidity_percent",
            "humidity",
        ),
    ],
)
def test_synthetic_ecosystem_discovery_subset(topic, payload, quantity, field):
    candidate = parse(payload, topic=topic)[0]
    assert candidate.diagnostic is None
    assert candidate.mapping["quantity"] == quantity
    assert candidate.mapping.get("field") == field


def test_captured_esphome_temperature_discovery_mapping():
    from pathlib import Path
    payload = Path('tests/fixtures/mqtt/esphome_temperature.json').read_bytes()
    topic = 'homeassistant/sensor/phos-esp32-test/phos_test_temperature/config'
    candidate = parse_discovery('mqtt-room', 'homeassistant', topic, payload)[0]
    assert candidate.diagnostic is None
    assert candidate.metadata == {'name': 'PHOS Test Temperature', 'device_name': 'phos-esp32-test', 'identifiers': '246f28829d70',
                                  'manufacturer': 'Espressif', 'model': 'esp32dev',
                                  'device_class': 'temperature', 'state_class': 'measurement'}
    assert candidate.mapping == {
        'id': 'discovery-' + candidate.candidate_id, 'topic': 'phos-lab/esp32/temperature',
        'quantity': 'temperature_c', 'unit': 'c', 'format': 'scalar',
        'stale_after_seconds': 120, 'device_id': '246f28829d70',
        'entity_id': 'ESPsensorphos_test_temperature',
        'availability_topic': 'phos-esp32-test/status',
        'available_payload': 'online', 'unavailable_payload': 'offline'}
    assert 'expected_interval_seconds' not in candidate.mapping
    assert 'timestamp_field' not in candidate.mapping


def test_display_precision_does_not_affect_authorization_but_operational_fields_do():
    from pathlib import Path
    from robot.mqtt_discovery import candidate_revision
    data = json.loads(Path('tests/fixtures/mqtt/esphome_temperature.json').read_text())
    topic = 'homeassistant/sensor/phos-esp32-test/phos_test_temperature/config'
    original = parse(data, topic=topic)[0]
    assert candidate_revision(original) == candidate_revision(parse({**data, 'sug_dsp_prc': 2}, topic=topic)[0])
    assert candidate_revision(original) != candidate_revision(parse({**data, 'stat_t': 'other/state'}, topic=topic)[0])
    for field in ('availability_template', 'expire_after', 'unknown_operation'):
        result = parse({**data, field: 'unexpected'}, topic=topic)[0]
        assert result.mapping is None and result.diagnostic == 'unsupported_feature'
    assert parse({**data, 'sug_dsp_prc': '1'}, topic=topic)[0].diagnostic == 'invalid_metadata'
    with pytest.raises(DiscoveryError, match='ambiguous_alias'):
        parse({**data, 'suggested_display_precision': 1}, topic=topic)


def test_device_display_name_does_not_change_revision():
    from robot.mqtt_discovery import candidate_revision
    data = {"stat_t": "room/temp", "dev_cla": "temperature", "unit_of_meas": "°C",
            "dev": {"ids": "device-id", "name": "Kitchen"}}
    first = parse(data)[0]
    renamed = parse({**data, "dev": {"ids": "device-id", "name": "Bedroom"}})[0]
    assert first.metadata["device_name"] == "Kitchen"
    assert candidate_revision(first) == candidate_revision(renamed)
