# ESPHome Native API foundation (05A)

05A adds an optional, read-only connection foundation for explicitly configured
ESPHome Native API devices. It is not yet an end-user sensor integration: entity
mapping, authorization, canonical physical observations, MCP values, and Web
Admin configuration are deferred.

## Installation and configuration

Install the optional ESPHome extra on supported Python versions (the Native API
client currently requires Python 3.11 or later). It installs both
`aioesphomeapi` and the optional `zeroconf` mDNS discovery library:

```bash
pip install 'phos-robot[esphome]'
```

From a PHOS source checkout, use the project virtual environment instead:

```bash
.venv/bin/python -m pip install -e '.[esphome]'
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
no unencrypted fallback, Home Assistant dependency, or automatic authorization
based on network presence.

## Lifecycle and inventory

Configured MQTT brokers can optionally enable `mqtt.discovery.esphome_announcements`.
That adds only the bounded `esphome/discover/+` subscription and forwards valid
announcement metadata into the transient ESPHome candidate registry with broker
provenance. Retained announcements are metadata only; they never connect,
authorize, configure, or create a physical observation.

An administrator can also start a single bounded mDNS scan for
`_esphomelib._tcp.local.` through the application lifecycle transport. The scan
uses the optional `zeroconf.asyncio` dependency when present, stops after at
most 30 seconds (or earlier on request), and reports an unavailable dependency
with a sanitized status. mDNS and MQTT records share the same bounded candidate
registry and are correlated only by a supplied stable device identity; hostname
or address alone never joins records across discovery transports. This metadata
does not alter configured endpoints or establish Native API connections.

## Candidate handoff and diagnostics

Administrative clients can request a detached proposal for a current candidate.
It contains the candidate and advertised identity, provenance, a generated provider
ID and managed secret reference, plus a disabled device configuration with no
mappings. The administrator must review the endpoint and provide a write-only
Noise key. A proposal neither stores a secret nor opens a connection.

The explicit connection test makes one bounded encrypted Native API connection,
retrieves sanitized device information and at most 256 entity descriptions, then
disconnects. It does not subscribe to state or create observations. A configured
device may use its existing secret reference; a proposal or manual endpoint uses
the supplied transient key. The reported identity is protocol-reported metadata,
not cryptographic hardware attestation; advertised and authenticated identities
are returned separately and disagreements are explicit.

Configuration handoff requires an unchanged candidate `last_seen` value and the
normal configuration revision. It writes a dedicated key then persists through
the existing configuration/reconciliation path, with the device disabled and no
authorized mappings. Failed persistence or reconciliation is reported as failed;
PHOS makes a best-effort removal of the newly-created dedicated secret, after
which the administrator can correct the failure and retry.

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
