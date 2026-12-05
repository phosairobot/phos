# ESPHome Native API User Guide Audit

## Summary

Created a user-facing guide for the direct encrypted ESPHome Native API path.
It is documented as separate from MQTT and REST, uses existing PHOS Web Admin
workflows, and describes only read-only numeric and binary sensor observations.
No application source, runtime configuration, firmware, or test files were
changed.

## Implementation evidence

- `src/robot/hardware/esphome_provider.py`: uses `aioesphomeapi.APIClient` with
  `noise_psk`, performs authenticated connection, reads device information and
  entity inventory, subscribes to states, and emits accepted sensor updates.
  The provider exposes only numeric `SensorInfo` and `BinarySensorInfo` states
  to mappings. It does not call ESPHome device actions. Test connections
  disconnect after retrieving metadata and inventory. Runtime retries use
  bounded backoff. Freshness uses PHOS receipt time; a short initial connection
  grace period withholds early states.
- `src/robot/esphome_config.py`, `src/robot/config.py`, and `config/phos.yaml`:
  confirm the canonical `esphome` section, default port presented by onboarding,
  secret reference, timeout/retry fields, optional descriptive zone, and
  mapping schema. The key is validated as a 32-byte Base64 Noise PSK and remains
  outside canonical YAML.
- `src/robot/services/application.py` and `src/robot/runtime.py`: confirm
  enabled device/provider reconciliation, mapping option projection, entity
  key/type binding, authorization eligibility, unit validation, persisted
  mapping edits, and runtime application without a full PHOS restart.
- `src/robot/web/templates/esphome_editor.html` and `src/robot/web/app.py`:
  confirm manual Add device, Enable device, Test connection, entity mapping,
  selected mapping save, and separate Authorize/Revoke actions. Unsupported
  entities remain inventory-only. The encryption-key input is write-only.
- `src/robot/services/external_physical.py` and
  `src/robot/services/application.py`: confirm authorized external observations
  are filtered for current provider state, freshness, and authorization, then
  projected under `external_observations` with ESPHome provenance and configured
  device metadata.
- `src/robot/mcp` implementation and `docs/mcp.md`: confirm the existing
  `phos_get_physical_context` tool and `phos://physical-context` resource are
  permission-checked; there is no ESPHome-specific MCP operation.

Relevant existing tests were inspected, including
`tests/test_esphome_provider.py`,
`tests/test_esphome_web_device_management.py`,
`tests/test_esphome_web_entity_mapping.py`,
`tests/test_external_physical_context.py`, and
`tests/test_mcp_server.py`. Application tests were not run for this
documentation-only change.

## Supported Native API capabilities

- Direct encrypted connection from PHOS to explicitly configured device host
  and API port (ESPHome default `6053`); no MQTT broker is involved.
- Authenticated device information/entity inventory retrieval and Native API
  state subscription.
- Numeric sensor and binary sensor mappings only. Other entity types may appear
  in inventory but cannot become PHOS observations or be controlled.
- Numeric measurement quantities and canonical units are validated using the
  PHOS measurement registry. Binary mappings use fixed source identities
  `true`/`false` and a bounded supported semantic vocabulary.
- Mapping persistence is separate from authorization. Only currently enabled,
  connected, authorized, fresh observations appear in physical context.
- Existing MCP context tool/resource only; access requires the PHOS identity's
  physical-context read permission. Sensor updates do not invoke an AI model.

## Configuration and examples

The guide describes the existing Web Admin sequence: manually add display name,
optional zone, reachable host/IP, port, and encryption key; enable the device;
test the endpoint independently; edit and save supported entity mappings; then
authorize each eligible mapping separately. It states that runtime config is
applied through the current lifecycle without a full PHOS restart.

The ESPHome example uses ESP32, Wi-Fi secrets, `api.port: 6053`, the Native API
`encryption.key`, and DHT22 temperature/humidity sensors. It includes no MQTT
settings. It was checked against official ESPHome API, DHT, and Wi-Fi
documentation and has not been compiled, flashed, or physically validated.
The PHOS YAML example matches the canonical `esphome` schema, keeps the secret
external, and labels entity keys as illustrative because real keys come from
the device inventory. The embedded PHOS YAML example was parsed and accepted
by the current `validate_esphome_settings` validator. The ESPHome YAML was not
compiled with ESPHome CLI.

## Documentation changes

- Created `docs/esphome-api.md` as the user guide.
- Added it immediately after the MQTT/external-device guide under the existing
  **User Guide → Sensors and External Devices** navigation group.
- Added contextual links from `docs/external-devices.md`, `docs/esphome-mqtt.md`,
  `docs/esphome-native-api.md`, `docs/features.md`, `docs/hardware-overview.md`,
  and `docs/mcp-overview.md`.
- No published URLs were renamed or removed.

## Validation and limitations

- `.venv/bin/mkdocs build --strict` — passed; MkDocs emitted the installed
  Material theme's upstream MkDocs 2.0 warning.
- `.venv/bin/python -c 'import re,yaml; from pathlib import Path; from robot.esphome_config import validate_esphome_settings; text=Path("docs/esphome-api.md").read_text(); block=re.findall(r"```yaml\n(.*?)```", text, re.S)[1]; config=yaml.safe_load(block)["esphome"]; validate_esphome_settings(config["enabled"], config["devices"]); print("PHOS ESPHome YAML example passes the current ESPHome settings validator")'`
  — passed for the PHOS YAML example (parsed with PyYAML and checked against
  the current ESPHome settings validator).
- `git diff --check` — passed.
- The strict build validated local navigation and documentation links and
  generated the page at `build-site/esphome-api/index.html`.
- The repository includes a browser-side Mermaid bundle, but no browser or
  Mermaid CLI was available. A Node parsing attempt could not initialize that
  browser bundle, so Mermaid rendering/syntax was not independently verified.
- No ESPHome CLI compilation, hardware connection, firmware flash, or live
  observation test was performed. No application tests were run.
