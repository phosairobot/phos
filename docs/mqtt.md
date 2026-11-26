# MQTT physical observations

PHOS optionally subscribes to explicitly configured or approved sensor topics on an external
MQTT broker. This is observation-only: no commands, PHOS state publishing,
or new MCP tools. Direct ESPHome Native API support
belongs to a separate milestone.

## Installation and boundaries

Install `phos-robot[mqtt]` in the PHOS environment. The selected client is
[aiomqtt 2.5](https://aiomqtt.bo3hm.com/developer-interface), an asyncio wrapper
around paho-mqtt supporting Python 3.8+; PHOS requires Python 3.9+. PHOS supports
MQTT 3.1.1 and 5. The dependency, network connections, and broker are optional.
The provider owns an asynchronously cancelled task and reconnects and restores
subscriptions with capped exponential backoff and jitter. The client queue holds
at most 128 messages; aiomqtt can discard messages when full and does not expose
the count here, so complete temporal coverage cannot be assumed.

### Discovery implementation status

Discovery is optional. A broker may opt into the candidate collector with
`discovery: {enabled: true, prefix:
homeassistant}`. It subscribes only to sensor, binary sensor and device
configuration topics within that prefix. Candidate records are bounded to 128
per broker. Administrators can inspect the current candidates on the dedicated
**Connectivity → MQTT Discovery** page or through `GET /api/v1/mqtt/discovery/candidates`; these
views require the existing administrator session. On that page,
review the candidate, edit its mapping JSON and display name as needed, then
approve or reject it. Approval saves the exact reviewed mapping and revision
in the broker's canonical `discovery_approvals` configuration. A changed
announcement invalidates an old review; approval also checks that the submitted
mapping still matches the current edit. Repeated approvals are idempotent.
Approvals can be revoked from the same page, including after restart when a
candidate is temporarily absent. Rejections and edits are process-local.

New approvals require a controlled PHOS restart. On each connection, PHOS
waits for a discovery announcement matching the approved revision before
subscribing to its state and availability topics. Missing discovery information
therefore leaves a mapping pending. A changed or withdrawn announcement
suspends the mapping; a changed revision requires explicit reapproval and a
restart. A detected revision change marks the saved approval invalid, including
across restarts. If that configuration write fails, the source remains suspended
in the running process and reports `invalidation_persistence_failed`; repair
configuration storage before restarting, because the failure cannot be recorded
durably. In particular, after such a failure a restart followed by the device
republishing the old approved revision may activate that mapping. In the running
process, PHOS keeps it suspended and retries the invalidation only on a later
announcement, at most once per five seconds per source. Display-only name
changes do not change the revision. Shared topics
remain subscribed while any authorized source needs them. Revocation waits for
in-flight message processing and removes subscriptions no longer needed before
reporting runtime deactivation. Broker disconnection is not discovery removal;
after reconnect, PHOS again waits for a current matching announcement. Retained
physical readings are still withheld. External observations remain isolated
from native state and existing public context and MCP responses.

aiomqtt 2.x does not expose MQTT 5 UNSUBACK reason codes. When a topic is no
longer needed, PHOS instead removes its local authorization and rebuilds the
affected provider's connection with a clean MQTT session. MQTT 3.1.1 explicitly
uses `clean_session=True`; MQTT 5 explicitly uses `clean_start=True`. PHOS
restores only authorized subscriptions. Shared topics do not cause a reconnect
while another source still needs them. Other sources on that broker experience
a temporary interruption during a rebuild; other providers are independent.
Revocation is not reported as broker-side reconciliation success until the new
clean connection and its subscriptions succeed. An explicit discovery removal
also invalidates the approval and requires reapproval.

The isolated `amqtt` broker tests exercise authenticated discovery approval,
restart, live ingress, sensitive changes and reapproval, revocation with a clean
session, shared manual topics, explicit removals and broker loss. They inspect
the test broker's subscription records; they do not inspect MQTT 5 UNSUBACK
reason codes. ESPHome and Zigbee2MQTT examples in the parser tests are synthetic;
physical interoperability and Mosquitto remain separate release validations.

The experimental parser accepts retained configuration metadata separately from
measurements and limits payloads to 16 KiB, 32 device components and eight JSON
nesting levels. It accepts only simple `{{ value_json.key }}` paths of up to four
components; unsupported expressions and unknown options are rejected. It never
evaluates templates. Unrecognized or ambiguous semantic classes are not mapped,
including carbon dioxide where discovery metadata does not establish whether a
reading is directly measured or estimated. This is not a claim of Home Assistant,
ESPHome or Zigbee2MQTT compatibility. See the official [Home Assistant MQTT
discovery](https://www.home-assistant.io/integrations/mqtt/), [ESPHome MQTT
component](https://esphome.io/components/mqtt/) and [Zigbee2MQTT Home Assistant
integration](https://www.zigbee2mqtt.io/guide/usage/integrations/home_assistant.html)
documentation for their respective formats.

Each live source observation goes through the existing physical provider
validation and Core event bus. Its provider, source, optional device/entity and
zone identities remain distinct. Existing runtime consumers deliberately bind
only native observations: **MQTT readings do not appear in existing physical
context, history, assessment, REST or MCP responses.** They do not change PHOS
motion, behavior, eyes, speech or signals. Internal consumers may subscribe to
validated Core events. No second measurement store is introduced.
Provider `capabilities` describe configured mapping quantities, not proof that
the broker, a device or sensor is currently available.

## Broker and security

Use a locally managed broker such as Mosquitto and follow its
[configuration reference](https://mosquitto.org/man/mosquitto-conf-5.html) for
listener, authentication, TLS and ACLs. Grant PHOS read-only access to its exact
mapped topics. PHOS does not run a broker. TLS uses certificate and hostname
verification; a local CA path is optional. With TLS disabled, communication and
credentials are unencrypted; use that only on a suitably protected local network.

`username_ref` and `password_ref` are non-secret logical names. Store values
separately with `SecretsService` in the active configuration's `.phos-secrets`
directory. Never place credentials in YAML, observations, logs or API payloads.
The existing Web secrets facade does not provide dynamic MQTT slots; use trusted
local administration for these references. On the PHOS machine, this prompts
for both values without placing them in shell history:

```bash
python - <<'PY'
from getpass import getpass
from pathlib import Path
from robot.config import RuntimeConfig
from robot.secrets import SecretsService

config = RuntimeConfig.from_file()
store = SecretsService(config.resolve_path(Path('.')) / '.phos-secrets')
for reference in ('mqtt.username', 'mqtt.password'):
    store.set_secret(reference, getpass(f'{reference}: '))
PY
```

Missing secrets or dependencies leave the provider unavailable until corrected
and PHOS is restarted.

## Canonical configuration

Add the following section to the active `config/phos.yaml`; legacy documents
without it receive a disabled empty section. Configuration is validated and
persisted through `RuntimeConfig` and `ConfigRepository`. Apply changes through
the shared restart path. At most four brokers and 64 sources per broker are
supported; topic wildcards are rejected. Secret references below are names only.

```yaml
mqtt:
  enabled: true
  brokers:
    - id: mqtt-room
      host: broker.local
      port: 8883
      client_id: phos-room
      username_ref: mqtt.username
      password_ref: mqtt.password
      protocol: "3.1.1"
      tls: {enabled: true, ca_file: certs/broker-ca.pem}
      keepalive: 60
      timeout_seconds: 5
      qos: 1
      retry_initial_seconds: 1
      retry_max_seconds: 60
      sources:
        - id: temperature
          topic: room/temperature
          quantity: temperature_c
          format: scalar
          unit: c
          expected_interval_seconds: 30
          stale_after_seconds: 120
          zone: room
        - id: humidity
          topic: room/environment
          quantity: humidity_percent
          format: json
          field: environment.humidity
          unit: "%rh"
          stale_after_seconds: 120
        - {id: co2, topic: room/co2, quantity: co2_ppm, format: scalar, unit: ppm, stale_after_seconds: 120}
        - {id: estimated-co2, topic: room/eco2, quantity: eco2_ppm, format: scalar, unit: ppm, stale_after_seconds: 120}
        - id: presence
          topic: room/presence
          quantity: presence
          format: mapped
          unit: null
          value_map: {"ON": present, "OFF": absent}
          stale_after_seconds: 120
          availability_topic: room/status
          available_payload: online
          unavailable_payload: offline
        - id: motion
          topic: room/motion
          quantity: motion
          format: mapped
          unit: null
          value_map: {"ON": moving, "OFF": stationary}
          stale_after_seconds: 120
        - {id: light, topic: room/light, quantity: illuminance_lux, format: scalar, unit: lx, stale_after_seconds: 120}
        - id: contact
          topic: room/contact
          quantity: contact
          format: json
          field: open
          unit: null
          value_map: {"true": open, "false": closed}
          stale_after_seconds: 120
```

`scalar` accepts UTF-8 numeric values, `mapped` maps exact text through
`value_map`, and `json` extracts a field using up to four dot-separated object
keys. JSON booleans map via lowercase `true`/`false`. The supported scalar and
enumerated quantities are listed in the
[observation model](architecture/physical-observation-model.md); MQTT vector
payloads are not supported. Optional source fields are `device_id`, `entity_id`,
`zone`, `timestamp_field`, `clock_domain`, `upstream_id_field`, and availability
settings. Expected interval is validation/documentation, not a polling schedule.
When an optional timestamp or upstream-ID JSON field is absent, the observation
remains valid with that metadata unknown. If present, each must be a string.
Maximum payload size is 4096 bytes. Malformed UTF-8/JSON, duplicate JSON keys,
missing fields, unsupported units and invalid values are rejected without
interpreting payloads as instructions. No templates or scripts are evaluated.

An ESPHome device can publish a configured sensor using its
[MQTT component](https://esphome.io/components/mqtt/); configure the device
separately and map its exact state topic and unit. No Home Assistant instance or
discovery message is required.

For example, an ESPHome device with a DHT22 sensor can publish the scalar
temperature topic above (this minimal fragment assumes its broker connection
has been configured for the local deployment):

```yaml
mqtt:
  broker: broker.local
sensor:
  - platform: dht
    pin: GPIO4
    model: DHT22
    temperature:
      name: Room temperature
      state_topic: room/temperature
```

## Identity, freshness and recovery

MQTT packet IDs and the DUP flag are not physical measurement identities.
Identical live readings remain valid. An explicitly mapped JSON upstream ID is
processed by canonical bounded duplicate/conflict detection. Broker reconnect is
not assumed to be a device restart; generation remains unchanged during the
PHOS process. Source timestamps are optional and untrusted by default. A broker
may explicitly set `trusted_clock_domains` and `max_clock_skew_seconds`, and a
source may map `timestamp_field` and `clock_domain`; the runtime-owned policy
independently checks skew. No capture time is fabricated from receipt time.

Retained state readings are withheld, including after reconnect. A retained
offline availability can mark a source unavailable; retained online alone is
an unknown hint. A live offline message produces an unavailable observation
without a value. Unavailable presence is not absence, and unavailable contact
is not closed. Disconnect clears source freshness and emits unavailable status;
reconnect starts unknown. Per-source staleness is evaluated from local monotonic
receipt time when diagnostics are read; no synthetic stale transition is emitted.

The internal `diagnostics()` reports connection state, last connection,
reconnection attempts, subscription/source counts, accepted/rejected/retained
counts, safe error category and per-source availability. It never retains raw
payloads or credentials. On connection failure check reachability, topic ACLs,
credential references, CA trust and hostname. On unknown/stale sources check
live data, exact topic, mapping, availability and freshness threshold. Error
details are intentionally not exposed. These are internal diagnostics, not new
dashboard or API interfaces.

Deterministic tests use a fake asynchronous client. An optional test also uses a
real local `amqtt` broker when its separate test-only dependencies are installed.
Mosquitto interoperability and Raspberry Pi hardware validation remain separate.
