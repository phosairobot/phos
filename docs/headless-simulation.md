---
hide:
  - toc
---

# Headless simulation

[![Deterministic simulation and supported hardware use the same PHOS runtime and MCP contracts](assets/diagrams/simulation-to-hardware.svg){ .phos-diagram }](assets/diagrams/simulation-to-hardware.svg)

**Expected result:** after starting the runtime below, a permitted MCP client
can call `phos_get_physical_context` and find scenario readings under
`external_observations`, with simulation provenance. For a first walkthrough,
start with `normal.json`, then restart with `poor_air_quality.json` and compare
the returned semantic values and freshness. Use the
[MCP client quickstart](developer-quickstart.md) for connection steps and the
[OpenAI Agents SDK example](openai-agents-sdk.md) for an optional agent workflow.

PHOS Headless Simulation runs the normal PHOS runtime and its normal Streamable
HTTP MCP server without a Raspberry Pi, display, camera, microphone, audio
device, GPIO, I2C, SPI, MQTT broker, or ESPHome node. It is intended for local
development and review—not as a replacement for hardware validation.

## Architecture

The explicit canonical `simulation` configuration enables a deterministic
`PhysicalProvider`. The provider submits immutable `PhysicalObservation` objects
through the existing Core lifecycle and canonical ingress validator. The normal
application service and MCP adapter then expose them as authorized
`external_observations`, with `provider.type` and `provenance` both set to
`simulation`. No second MCP server, protocol, semantic store, or permission
path exists.

Simulation republishes the scenario through the same provider sink every 30
seconds. This refreshes only observations whose scenario status is `available`;
configured stale ages remain stale according to the existing freshness rule,
and `unavailable`, `unknown`, and invalid observations keep their existing
semantics. The native hardware sensor fields remain unavailable in headless
configuration; agents should read simulated samples from `external_observations`.

This is provider simulation (Strategy B), rather than MQTT simulation. MQTT
would require an extra broker and mapping/approval lifecycle for deterministic
local fixture data; it is still independently supported by PHOS.

## Start locally

Use the local administrative helper to derive a complete canonical configuration
with an `observer` agent. From the repository root, create a Python 3.11+
environment and install the MCP extra first. The generated YAML has no secret
values:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[mcp]'
PYTHONPATH=src .venv/bin/python -m robot.simulation prepare \
  --output /absolute/path/to/simulation.yaml \
  --scenario "$PWD/simulation/scenarios/normal.json"
```

Issue the bearer locally; it prints exactly once and is stored encrypted outside
the YAML document. Put it in a shell variable, never in the scenario or config:

```bash
export PHOS_MCP_TOKEN="$(PYTHONPATH=src .venv/bin/python -m robot.simulation credential --config /absolute/path/to/simulation.yaml)"
PYTHONPATH=src .venv/bin/python -m robot.main --config /absolute/path/to/simulation.yaml
```

The preparation command explicitly writes `display.backend: memory` so this
Cookbook workflow is deterministic and does not open a graphical session. This
is a headless workflow choice; simulation itself can use graphical output when
`display.backend` is independently configured as `auto` or `tk`. MCP remains
loopback-only by default and bearer authentication remains enabled; do not
switch authentication off for a demo.

Rotate with `credential --rotate`; revoke with `credential --revoke`. Credentials
are stored only in PHOS's encrypted secret store and never in YAML or scenario files.

## Docker

Docker is optional and runs PHOS in a Linux container. It uses no privileged
mode, hardware device mounts, display server, or GPIO access. The MCP port is
mapped to host loopback only.

```bash
docker compose --profile simulation build
export PHOS_MCP_TOKEN="$(docker compose --profile simulation run --rm bootstrap)"
docker compose --profile simulation up phos-simulation
```

Command substitution keeps the one-time bootstrap credential out of terminal
output. Do not enable shell tracing. Wait for the container health check before
connecting to `http://127.0.0.1:8001/mcp`.

Select another scenario before either command with, for example,
`PHOS_SIMULATION_SCENARIO=poor_air_quality.json`. Stop, select the scenario, and
start again; the agent code and endpoint do not change. The named Docker volume
retains the encrypted credential store. Revoke it with a one-off `credential
--revoke` container command before deleting the volume.

## Scenarios

The JSON scenarios under `simulation/scenarios/` are deterministic:
`normal`, `poor_air_quality`, `high_temperature`, `no_presence`,
`sensor_unavailable`, `stale_observations`, `partial_observations`, and
`invalid_observations`. Select one by changing only `scenario_file` and restart
PHOS. `invalid_observations` intentionally reaches canonical ingress and is
rejected there; it does not fabricate an agent-visible value.

Each accepted observation includes `provenance: ["simulation"]`. `age_seconds`
and `stale_after_seconds` exercise the existing freshness projection. A scenario
does not emulate camera frames, audio, GPIO outputs, or sensor timing.

## OpenAI Agents SDK

The optional `examples/openai_agents_sdk/` example uses the Agents SDK's native
Streamable HTTP transport and a bearer header. It is not a
PHOS dependency and it requires an explicitly supplied OpenAI API key. Start
with the observer credential so any expressive tool request is denied by the
same `AgentApplicationService` permission checks used on hardware.

## Verification and limits

Run `python -m pytest -q tests/test_simulation.py` for deterministic provider,
stale/unavailable projection, and headless-runtime coverage. Existing MCP tests
remain the transport/authentication regression suite. `tests/test_mcp_simulation_integration.py`
is a real loopback Streamable HTTP test of the normal entry point; CI enables it
with `PHOS_SOCKET_INTEGRATION=1`. Hardware, camera, audio,
GPIO, I2C/SPI, real MQTT/ESPHome, Docker-host compatibility, and paid OpenAI
end-to-end execution are separate checks and are not established by simulation.

## Troubleshooting

- **Container is not healthy:** inspect `docker compose --profile simulation
  ps` and `docker compose --profile simulation logs phos-simulation`. Never
  include bearer credentials in logs or issue reports.
- **MCP reports a missing session ID:** initialize a Streamable HTTP MCP
  session with an MCP client. A plain `GET /mcp` is not a readiness or
  authentication check by itself.
- **Authentication is rejected:** confirm the observer token was bootstrapped
  into the same shell that runs the client, and rotate it through the documented
  credential command if needed. Do not disable bearer authentication.
- **No simulated readings appear:** confirm the selected scenario exists,
  `simulation.enabled` is true in the generated runtime configuration, and the
  client reads `external_observations`; native hardware sensor fields remain
  disabled in this environment.
- **A reading is stale or unavailable:** these are intentional observation
  states. Check the scenario and source status; reading context does not refresh
  timestamps or convert an unavailable sample into a current value.
