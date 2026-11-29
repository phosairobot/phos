# ESPHome Native API foundation (05A)

05A adds an optional, read-only connection foundation for explicitly configured
ESPHome Native API devices. It is not yet an end-user sensor integration: entity
mapping, authorization, canonical physical observations, MCP values, and Web
Admin configuration are deferred.

## Installation and configuration

Install the optional dependency on supported Python versions (aioesphomeapi
currently requires Python 3.11 or later):

```bash
pip install 'phos-robot[esphome]'
```

ESPHome is disabled by default. Add a device only after storing its ESPHome API
Noise encryption key in the existing encrypted secret store under the named
reference; the key itself never belongs in `phos.yaml`.

```yaml
esphome:
  enabled: true
  devices:
    - id: living-room-esphome
      display_name: Living Room ESPHome
      enabled: true
      host: 192.0.2.10
      port: 6053
      encryption_key_ref: esphome.living_room_key
      timeout_seconds: 10
      retry_initial_seconds: 1
      retry_max_seconds: 30
      mappings:
        - id: temperature
          entity_key: 1
          entity_type: numeric_sensor
          display_name: Temperature
          quantity: temperature_c
          unit: c
          enabled: true
          stale_after_seconds: 60
          value_map: null
```

At most eight explicit devices and 64 mappings per device are supported. Each
mapping has a stable PHOS ID, a Native API entity key and type, explicit
authorization (`enabled`), and a freshness timeout. Numeric mappings support
only canonical numeric quantities/units; binary mappings support only explicit
presence, occupancy, motion, contact, or proximity values through `value_map`.
Connections require a Noise encryption-key reference. There is
no discovery, unencrypted fallback, Home Assistant dependency, or automatic
authorization based on network presence.

## Lifecycle and inventory

Each device is registered through the existing physical-provider lifecycle and
connects independently. The provider authenticates an encrypted Native API
session, retrieves device metadata and a bounded inventory (up to 256 entity
descriptions), installs a state subscription, and reconnects with bounded
backoff after loss. Retired, disabled, removed, and replaced instances fence
their old callbacks before disconnecting.

Diagnostics provide connection state, sanitized failure code, connection times,
device identity when supplied by the protocol, and inventory count. They never
include the encryption key or entity state values.

The state subscription is deliberately inert in 05A. Initial snapshots and
later state callbacks are ignored after ownership validation: they do not enter
canonical ingress, native snapshots, measurement history, or MCP
`external_observations`. Entity inventory refreshes after every successful
reconnection.

## Security and remaining work

The provider never calls ESPHome command/service APIs. It does not control
switches, lights, climate, covers, buttons, firmware, or any arbitrary device
operation.

05B will add explicit semantic entity mapping and authorization before any
physical observation can enter PHOS. 05C will add the Web Admin workflow. 05D
will address later verification/operational work. A maintainer hardware check
for 05A should configure one encrypted device, confirm its identity and entity
inventory in sanitized diagnostics, restart or disconnect it to observe a new
connection generation, then confirm no native context, history, or MCP external
observation has changed.
