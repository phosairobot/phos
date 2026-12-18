# PHOS

**PHOS — The Open-Source Physical I/O Layer for AI Agents.**

Bringing AI agents into the physical world.

PHOS gives compatible external agents semantic physical context and supported physical outputs through MCP. The agent supplies reasoning and decisions; the PHOS runtime handles local perception, access checks, and authorized execution. Its Raspberry Pi robot is a physical reference implementation. **Bring your own agent. Bring your own hardware** within the [supported interfaces](#supported-hardware-and-connectivity).

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/phosairobot/phos?style=flat&logo=github)](https://github.com/phosairobot/phos/stargazers)
[![CI](https://img.shields.io/github/actions/workflow/status/phosairobot/phos/ci.yml?branch=main&label=CI)](https://github.com/phosairobot/phos/actions/workflows/ci.yml?query=branch%3Amain)
[![Documentation](https://img.shields.io/badge/docs-MkDocs-526CFE.svg)](https://phosairobot.github.io/phos/)
[![MCP Registry](https://img.shields.io/badge/MCP_Registry-Listed-brightgreen)](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.phosairobot/phos)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB.svg?logo=python&logoColor=white)](pyproject.toml)

<img src="img/neon_phos_logo.png" alt="PHOS neon logo" width="180">

**Start here:** [Installation options](docs/installation-overview.md) · [Try headless simulation](#try-phos-without-hardware) · [Connect an MCP client](docs/developer-quickstart.md) · [AI Agent Integration](docs/ai-agent-integration.md) · [Official documentation](https://phosairobot.github.io/phos/)

## Install PHOS

PHOS is a cross-platform physical I/O platform for AI agents. Python 3.11 is
the verified installation baseline. The standard package includes PHOS Core,
MCP, REST API and Web Admin; physical hardware and simulation are optional.
Installed-package CI has passed on Linux x86_64, Linux ARM64, macOS Intel,
macOS Apple Silicon and native Windows x86_64. This validates headless package
execution, not desktop rendering or physical peripherals.

### Method 1 — Simplified installation (Coming Soon)

**Available after the official PyPI release.** `phos-robot` is not currently
published to PyPI; this planned command cannot yet install it from the public
package index. After installing Python 3.11 and pipx:

```bash
pipx install --python 3.11 phos-robot
phos start
```

### Method 2 — Installation from source (Available Now)

The currently validated source installation uses the `cross-platform`
development branch. For Linux and macOS:

```bash
git clone https://github.com/phosairobot/phos.git
cd phos
git checkout cross-platform
python3.11 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/phos start
```

For Windows PowerShell, replace the final three commands with:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\phos.exe start
```

See the [installation guide](docs/installation-overview.md) for all platform
commands, first-run setup, service URLs, security, upgrades and removal, or the
[Raspberry Pi installation](docs/installation.md) for the physical reference
build. Update the branch command when this work reaches the production branch.

## What is PHOS?

[![Overview of external AI agent, MCP, PHOS runtime, and supported physical inputs and outputs](docs/assets/diagrams/phos-overview.svg)](docs/assets/diagrams/phos-overview.svg)

An external agent connects through PHOS's MCP interface. The local runtime turns configured sensor and camera inputs into qualified physical context, and executes permitted requests through its application services and hardware adapters. The agent remains responsible for deciding when to read, reason, or act. PHOS can also run local behaviors without an external agent.

## Why PHOS exists

Agents can use digital tools, but physical observations and outputs need an explicit interface. PHOS processes supported inputs locally and presents semantic observations, with source, availability, and freshness where applicable. Agents can use those observations without handling each device protocol. PHOS checks permissions before returning protected content or executing supported actions.

[![Supported physical inputs become qualified semantic context for an external agent](docs/assets/diagrams/semantic-perception.svg)](docs/assets/diagrams/semantic-perception.svg)

Different sources remain distinct; PHOS does not automatically fuse readings or establish that two devices describe the same place. [How PHOS works](docs/how-phos-works.md) explains the observation boundary.

## Try PHOS without hardware

[![Deterministic simulation and supported hardware share the PHOS runtime and MCP contracts](docs/assets/diagrams/simulation-to-hardware.svg)](docs/assets/diagrams/simulation-to-hardware.svg)

No Raspberry Pi is needed to start. Headless simulation runs the normal PHOS runtime and MCP server with deterministic scenarios. Simulated readings appear as `external_observations` with simulation provenance; native hardware fields remain unavailable. The same documented runtime, authorization, and MCP contracts are used when moving to supported hardware, though simulation does not validate physical devices.

The documented Docker path is a short way to start on a machine with Docker Compose:

```bash
git clone https://github.com/phosairobot/phos.git
cd phos
docker compose --profile simulation build
export PHOS_MCP_TOKEN="$(docker compose --profile simulation run --rm bootstrap)"
docker compose --profile simulation up phos-simulation
```

After the health check, connect a compatible MCP client to `http://127.0.0.1:8001/mcp` using the locally issued bearer. Read `phos_get_physical_context` and inspect `external_observations`; then restart with `PHOS_SIMULATION_SCENARIO=poor_air_quality.json` to compare a second scenario. The listener binds to host loopback. For the Python path, credential handling, scenario selection, and expected results, follow [Headless simulation](docs/headless-simulation.md) and the [MCP client quickstart](docs/developer-quickstart.md).

## See PHOS in action

[![Giving AI Agents Physical Senses with PHOS and MCP](https://img.youtube.com/vi/TgK_FGfqIG4/hqdefault.jpg)](https://www.youtube.com/watch?v=TgK_FGfqIG4)

**Featured:** [Giving AI Agents Physical Senses with PHOS and MCP](https://www.youtube.com/watch?v=TgK_FGfqIG4). More demonstrations: [local edge perception](https://www.youtube.com/watch?v=4wVs-dKRmZE) · [real-time context in ChatGPT](https://www.youtube.com/watch?v=FeNdXLksbAA) · [bounded sensor history](https://www.youtube.com/watch?v=KMd93sneYoE). See the [PHOS YouTube channel](https://www.youtube.com/@phosairobot) for hardware builds and eye expressions.

## Core capabilities

| Capability | Available interface and condition |
| --- | --- |
| **Perceive** | Read configured environmental, motion, presence, attention, and other supported observations. Camera perception and snapshots require an active camera/Vision path; authorized external providers can add observations. |
| **Context** | Read semantic context with availability and freshness. External observations retain source identity and are separate from native fields; bounded native history and assessment tools provide additional evidence. |
| **React** | Compatible clients can receive selected MCP resource update cues and retrieve current resources. The external host decides whether to invoke its agent. |
| **Express** | Request supported eye expressions and visual signals, configured speech, or controller-backed LEDs when the relevant output is available and the agent has permission. Local visual state can take priority. |
| **Extend** | Use supported Pi adapters, the optional `phos-hw` v1 controller, MQTT observations, or explicitly configured ESPHome Native API observations. Provider support does not imply support for arbitrary devices. |

See [features](docs/features.md) for user-facing behavior and [MCP tools and resources](docs/mcp.md) for exact contracts.

## Event-driven Physical Awareness

[![A PHOS observation change can cue a compatible MCP client to reread context before its host decides whether to react](docs/assets/diagrams/event-driven-awareness.svg)](docs/assets/diagrams/event-driven-awareness.svg)

PHOS detects or receives a supported physical change and updates its semantic context. A compatible client listening through MCP `subscriptions/listen` may receive a URI-only `notifications/resources/updated` cue, then calls `resources/read` for current context. Its external host decides whether the agent should reason; the agent may then request an authorized action. **PHOS does not automatically invoke an LLM.** Cues are best effort, coalesced, and have no replay. Ordinary numeric samples and camera snapshots do not produce update cues. Resource reads enforce permissions; [subscription URI timing has a documented permission limitation](docs/mcp.md#async-resource-change-subscriptions).

## Bidirectional architecture

```mermaid
flowchart TD
    native["Native Raspberry Pi adapters"]
    controller["phos-hw v1 USB Serial controller"]
    mqtt["MQTT broker and authorized devices"]
    ingress["Provider lifecycle and canonical observation ingress"]
    context["Native and external physical context"]
    resources["MCP resources and update notifications"]
    agent["External MCP client and agent"]
    tools["MCP tools and permission checks"]
    execution["PHOS runtime execution"]
    outputs["Authorized eyes, speech and visual signals"]
    native --> ingress
    controller --> ingress
    mqtt --> ingress
    ingress --> context --> resources --> agent
    agent --> tools --> execution --> outputs
```

The agent-facing MCP boundary sits above PHOS application services; hardware and provider protocols stay local. The robot is one reference build, while the supported provider interfaces define how other inputs enter. See the [architecture](docs/architecture.md) and [physical provider interface](docs/architecture/physical-provider-interface.md).

## MCP integration

PHOS exposes **17 tools and five resources** over Streamable HTTP at the default loopback endpoint `http://127.0.0.1:8001/mcp`. Start with `phos_get_status` or `phos://status`; use `phos_get_physical_context` or `phos://physical-context` for current observations. Other resources cover physical assessment, environment, and an on-demand protected JPEG camera snapshot. Tool and resource discovery is static; permission and capability checks occur when they are used.

Register separate agents and bearer credentials for the built-in `observer` (read-only) or `standard` (supported actions) profiles. The supplied bearer configuration retains a credential-free compatibility path until credential references are configured, so set up credentials before relying on independent identity. Camera snapshots require their specific permission and an available Vision frame. Subscription support requires a compatible client and MCP revision `2026-07-28`; it is not guaranteed by generic MCP compatibility.

The [official MCP Registry listing](https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.phosairobot/phos) is discovery metadata, **not a hosted public endpoint**. Native Streamable HTTP clients connect directly; local `stdio` clients may use the separately maintained [phos-mcp-bridge](https://github.com/phosairobot/phos-mcp-bridge) (Node.js 20+), which reads `PHOS_MCP_TOKEN` and does not automatically retry tool calls. See the [client compatibility guide](docs/mcp-overview.md#client-capabilities-and-transports), [MCP quickstart](docs/developer-quickstart.md), and [full reference](docs/mcp.md).

## Supported hardware and connectivity

PHOS targets a **Raspberry Pi 3 with a graphical desktop and 5-inch 800×600 display**. Project records report the display/eyes, Raspberry Pi Camera face tracking, and a Pi microphone path operating on hardware, but do not identify every component revision or prove all combinations. Ordinary automated tests run without Pi hardware. Optional paths include Pi I²C environmental and motion sensors, an ESP32 reference `phos-hw` v1 serial controller for ENS160/AHT21 telemetry and LED signals, MQTT mappings, and encrypted, explicitly mapped ESPHome Native API observations. The latter two are observation inputs, not general device-control APIs. Some external provider paths have maintainer-reported physical checks; see the [hardware validation table](docs/hardware.md#compatibility-and-validation-status) for evidence per device. Pi 4/5, arbitrary panels, and arbitrary controllers are not established compatibility targets.

Start with the [hardware guide](docs/hardware.md) and [BOM](docs/hardware-bom.md); integration details are in the [controller protocol](docs/hardware-controller.md), [MQTT guide](docs/mqtt.md), [ESPHome over MQTT tutorial](docs/esphome-mqtt.md), and [ESPHome Native API guide](docs/esphome-native-api.md). The reference ESP32 firmware is in [phosairobot/phos-esp32](https://github.com/phosairobot/phos-esp32).

## What you can build

| Example to build | PHOS interface | Your contribution |
| --- | --- | --- |
| Physically aware agent | Current physical context and selected update cues | Decide when observations warrant a response. |
| Environmental context assistant | Available measurements and bounded assessment/history | Interpret evidence and handle missing or stale data. |
| Expressive desktop interface | Eye expression, temporary thinking state, and configured speech | Map your workflow state to permitted outputs. |
| Edge perception experiment | Optional Vision semantics and protected snapshots | Configure compatible camera/model hardware and agent logic. |

These are integration patterns, not bundled end-to-end applications. Try the [OpenAI Agents SDK tutorial](docs/openai-agents-sdk.md) and its [notebook](examples/openai_agents_sdk/physical_awareness.ipynb), or browse [use cases](docs/use-cases.md). PHOS also supports [standalone local behaviors](docs/discover.md#standalone-operation); end-to-end local LLM conversation remains future work.

## Documentation and contributing

- **Start:** [Developer quickstart](docs/developer-quickstart.md) · [Headless simulation](docs/headless-simulation.md) · [Build PHOS](docs/build-phos.md) · [Full documentation](https://phosairobot.github.io/phos/)
- **Build:** [MCP reference](docs/mcp.md) · [AI Agent Integration](docs/ai-agent-integration.md) · [ChatGPT integration status](docs/chatgpt-integration.md) · [Architecture](docs/architecture.md) · [Hardware](docs/hardware.md) · [Development and testing](docs/development.md)
- **Contribute:** [Contribution guidelines](CONTRIBUTING.md) · [Contribution opportunities](docs/contributing.md) · [Security policy](SECURITY.md) · [Apache 2.0 license](LICENSE)

The [phos-mcp-bridge](https://github.com/phosairobot/phos-mcp-bridge) and [phos-esp32](https://github.com/phosairobot/phos-esp32) are companion repositories. Share a build or focused issue in [GitHub Issues](https://github.com/phosairobot/phos/issues), or follow the [YouTube channel](https://www.youtube.com/@phosairobot). Keep credentials, raw camera frames, and audio recordings out of issues and pull requests. See [NOTICE](NOTICE), [third-party license audit](docs/LICENSE_AUDIT.md), and [trademark guidance](TRADEMARKS.md).
