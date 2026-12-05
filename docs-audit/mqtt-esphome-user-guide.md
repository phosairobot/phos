# MQTT and ESPHome User Guide — Implementation and Evidence Audit

## Summary

Added a user-facing path for using an external MQTT sensor with PHOS, with an
ESPHome ESP32/DHT22 temperature example. The example pins an explicit state
topic and disables retained sensor state because the PHOS provider discards
retained measurement packets. Broker, source, quantity, unit, TLS and freshness
values were checked against the current source model and configuration
validation. PHOS is shown as an MQTT subscriber and MCP server, not a broker or
an actuator gateway.

This is documentation and source review only. No runtime, broker, ESPHome
compiler, device or hardware test was performed.

## Implementation findings

| Area | Finding | Source evidence |
| --- | --- | --- |
| Provider role | `MqttPhysicalProvider` is an optional observation-only MQTT client. It subscribes to externally hosted brokers and passes mapped messages to canonical physical observation ingress. | `src/robot/hardware/mqtt_provider.py`; STEP 12 protocol audit |
| Broker configuration | Up to four brokers; MQTT 3.1.1 or 5; host, port, client ID, username/password secret references, TLS/CA, keepalive, timeouts, QoS and bounded reconnect settings. | `src/robot/mqtt_config.py`; `docs/mqtt.md`; MQTT Web Admin template |
| Source mapping | Up to 64 sources per broker. Each source has a unique ID, exact non-wildcard topic, supported quantity, format, unit and stale timeout. Optional source identity, zone, timestamp, upstream ID and availability fields are validated. | `src/robot/mqtt_config.py` |
| Payload formats | `scalar` accepts UTF-8 numeric text for numeric quantities; `json` parses an object and extracts the configured dot path (maximum four components); `mapped` maps exact text for supported enumerated quantities. Payload limit is 4096 bytes; duplicate JSON keys, malformed input, unsupported units and invalid values are rejected. | `src/robot/hardware/mqtt_provider.py`; `src/robot/mqtt_config.py` |
| Retained messages | Retained measurement packets are withheld. Retained availability is handled separately; retained online is only an unknown hint. | `MqttPhysicalProvider._message`; `tests/test_mqtt_provider.py::test_connection_lifecycle_retained_availability_and_reconnect` |
| Freshness | Freshness uses local monotonic receipt time and each mapping's `stale_after_seconds`. Availability and freshness remain distinct. No capture timestamp is fabricated. | `src/robot/hardware/mqtt_provider.py`; `src/robot/services/external_physical.py` |
| MCP exposure | Accepted observations are projected into `external_observations` in `phos_get_physical_context` and `phos://physical-context`, filtered against the current authorized source state. The MCP read requires `read_physical_context`. These observations are not native environment fields or native measurement history. | `src/robot/services/external_physical.py`; `src/robot/mcp/server.py`; `docs/mcp.md` |
| Web Admin | **Connectivity → MQTT** supports provider enablement and broker forms, credentials, TLS, discovery, test and apply. The broker forms do not edit manual per-source mappings; those remain in canonical MQTT configuration. Test Connection checks broker reachability only. | `src/robot/web/templates/mqtt_editor.html`; `src/robot/web/app.py`; `docs/mqtt.md` |

Supported numeric quantities follow `MEASUREMENT_UNITS`, including
temperature, humidity, pressure, direct/estimated CO₂, VOC/TVOC, AQI, light,
distance, particulate, acceleration, angular velocity and vibration quantities.
Supported enumerated quantities are `presence`, `occupancy`, `motion`,
`contact` and `proximity`, with closed value sets in `src/robot/mqtt_config.py`.
This list describes validated semantics, not an assertion that any particular
external device supports or accurately measures them.

## ESPHome compatibility assessment

The official ESPHome MQTT component supports per-entity MQTT options including
`state_topic` and `retain`. ESPHome documents the default entity state topic as
`<TOPIC_PREFIX>/<COMPONENT_TYPE>/<COMPONENT_NAME>/state` and documents the
default state-message retention setting as `true`. Therefore, an ordinary
ESPHome sensor can be aligned with PHOS's scalar mapping by assigning the same
explicit `state_topic` in ESPHome and PHOS and setting that entity's `retain:
false`. This is important: PHOS intentionally withholds retained measurement
messages.

The authored example uses the documented ESPHome DHT platform on an ESP32 and
publishes a numeric temperature reading at `phos/room-sensor/temperature`.
The matching PHOS source uses `quantity: temperature_c`, `format: scalar`,
`unit: c`, `expected_interval_seconds: 30`, and
`stale_after_seconds: 120`. ESPHome's standard sensor path supplies a numeric
scalar; no JSON transform is needed. The example disables Home Assistant
discovery and does not depend on Home Assistant. It is an illustrative,
source-reviewed configuration, not an official compatibility certification or
a compile/flash result.

Official references consulted:

- [ESPHome MQTT component](https://esphome.io/components/mqtt/) — state topic,
  entity-level options, retention defaults, credentials and ESP32 TLS support.
- [ESPHome DHT sensor](https://esphome.io/components/sensor/dht/) — DHT11/DHT22
  support, configuration shape and wiring note about pull-up resistor.
- [ESPHome sensor component](https://esphome.io/components/sensor/) — sensor
  entity model and numeric readings.

## Example mapping evidence

The page's PHOS YAML example uses only keys validated by
`src/robot/mqtt_config.py`: `enabled`, broker `id`, `host`, `port`,
`client_id`, `username_ref`, `password_ref`, `protocol`, `tls`, `keepalive`,
`timeout_seconds`, `qos`, reconnect bounds and `sources`. Source keys are
`id`, `topic`, `quantity`, `format`, `unit`, `expected_interval_seconds`, and
`stale_after_seconds`. The selected protocol is `"3.1.1"`; the chosen `c` unit
is canonical for `temperature_c`; and the expected interval is below the stale
threshold. The example uses system certificate trust (`ca_file: null`); custom
CA paths are configuration-relative. Secret reference values are names only;
no credential is included.

The Web Admin broker editor does not provide manual source-field editing. The
new User Guide says so and directs operators to the canonical configuration
path for mapping changes. Broker settings are applied dynamically by the
existing lifecycle path; after local configuration-file edits, use the
documented configuration reload path. No application behavior was changed.

## Observation and MCP exposure

The data path documented is:

`external sensor → ESPHome device → external MQTT broker → PHOS MQTT provider → validated external physical observation → authorized PHOS physical context → MCP read by an AI agent`.

The diagram keeps the sensor/device, broker and agent outside the PHOS boundary.
The PHOS MCP server remains a PHOS component. The user-facing example identifies
`phos://physical-context` and `phos_get_physical_context`, with
`read_physical_context` permission. A compatible MCP identity must be
authenticated and authorized. MCP notifications, if used, are cues to reread;
they do not carry measurement payloads or invoke an AI model automatically.
The MQTT integration does not expose arbitrary payloads, audio/video streams,
or remote actuator commands.

## Existing automated evidence inspected

Relevant existing tests were read, not executed for this documentation task:

- `tests/test_mqtt_provider.py` — migration/round-trip and validation, fake
  async MQTT client, scalar and JSON ingestion, retained-message rejection,
  availability, reconnect, staleness and canonical ingress behavior. The local
  broker cases are separately conditional on test-only dependencies.
- `tests/test_external_physical_context.py` — authorized external observation
  projection, stale values withheld, and source revocation exclusion.
- `tests/test_physical_providers.py` — provider integrations and canonical
  observation behavior.
- `tests/fixtures/mqtt/esphome_temperature.json` — captured ESPHome-style
  temperature discovery metadata used by tests. It is not a physical
  interoperability test.

The existing evidence is automated/source evidence. It does not show a live
ESPHome device, real MQTT broker, Mosquitto interoperability, or physical sensor
accuracy. Prior STEP 11, 12 and 17 reports likewise keep hardware and live MQTT
validation separate.

## Documentation changes

- Created `docs/external-devices.md` with user-oriented concepts, prerequisites,
  matching ESPHome and PHOS examples, the PHOS/MQTT/MCP flow, verification
  stages, troubleshooting, limitations and evidence status.
- Added the page to the existing User Guide **Using PHOS** navigation beside
  Environmental and Motion Awareness.
- Added concise contextual links in Discover, Features, How PHOS Works,
  Environmental Awareness, Motion Awareness, Hardware Overview, MCP Overview
  and the Home page's physical-context introduction.
- Kept `docs/mqtt.md` as the detailed MQTT contract and linked to its
  configuration and troubleshooting sections.
- No previous audit report was edited. Installation documentation, source,
  runtime configuration, tests, dependencies and CI were not changed by this
  task.

## Validation and limitations

| Check | Result |
| --- | --- |
| Strict MkDocs build | Passed: `.venv/bin/mkdocs build --strict` |
| `git diff --check` | Passed: `git diff --check` |
| Internal links and anchors | Passed strict MkDocs validation; generated Home, Discover, MCP Overview and External Devices HTML was checked for the new route and content. |
| Mermaid parser/rendering | No standalone CLI/parser is configured. The bundled renderer is browser-oriented and could not be loaded as a Node module. Source syntax was reviewed, but parser/render validation remains unverified. |
| Official ESPHome documentation | Consulted for MQTT state topic/retention options and DHT configuration; page links to primary docs. |
| MQTT tests | Inspected only; not run per documentation-only scope. |
| Live broker/device | Not performed; no credentials, broker or hardware connection made. |
| ESPHome compile/flash | Not performed. |
| Browser rendering | Not performed. |

Recommended future hardware acceptance: on a controlled local broker, compile
and flash the documented ESP32/DHT22 example, verify the exact non-retained
topic and numeric payload, verify PHOS acceptance/freshness, then read the
authorized observation through a real MCP client. Confirm stale and broker
loss behavior before treating the path as physically validated.
