---
hide:
  - toc
classes:
  - phos-home
---

<div class="phos-discover-hero" markdown>

# Discover PHOS

**An expressive local robot with an MCP server for optional AI-agent connections.**

PHOS is an open-source physical interface. It runs its display and configured
local behaviors without an external AI agent. When connected through a
compatible MCP client, PHOS's MCP server lets authorized agents read available
physical context, including supported sensor readings, camera snapshots and
local perception observations, and request supported expressions, temporary
visual states, speech or user signals. PHOS checks permissions and handles
local execution; available capabilities depend on hardware, services and
configuration.

</div>

## Give an external agent a physical interface

<span class="phos-text-lilac">An agent can read selected physical context and communicate through a local
expressive face, configured speech, and supported LED signals.</span> People can notice
activity or a request for attention beyond a chat window. PHOS handles devices,
context, permissions, and execution; your agent supplies reasoning and decisions.

**Bring your own agent. Bring your own hardware.** Connect through a compatible
MCP client. Use supported Raspberry Pi peripherals or an external controller
implementing the `phos-hw` v1 protocol. The runtime targets Raspberry Pi 3;
controller extensibility does not imply support for every board or sensor.

## Perceive, react, express

<div class="phos-discover-grid" markdown>

### Perceive physical context

Read available temperature, humidity, pressure, air-quality indicators, motion,
anonymous presence, attention, and observed expressions. Measurements are
accompanied by availability and semantic context where implemented. Authorized
camera snapshots and optional on-demand object labels are separate interfaces.
Network-connected sensors can add explicitly mapped MQTT observations; see the
[external-device guide](external-devices.md). See [core capabilities](features.md)
for the broader capability map.

### React to meaningful changes

Subscription-capable clients receive resource change cues and read updated
context. PHOS reports selected semantic transitions rather than pushing every
sensor sample. The external host or agent decides whether to reason or act;
notifications are best-effort and have no replay. See [MCP integration](mcp-overview.md).

### Express through a physical presence

Animated eyes combine blink, local gaze behavior, expressions, and state
visuals. Agents can request supported expressions and temporary thinking
visuals, speak through configured TTS, or signal through available controller
LEDs. There is no direct MCP gaze or raw LED control. See [how PHOS works](how-phos-works.md).

### Share controlled access

Register distinct agent identities and credentials with `observer` or `standard`
profiles. PHOS checks resource reads and tool operations through application
services. Agents share the physical outputs; external applications coordinate
their own tasks. See [agent access](mcp-overview.md#multiple-agents-and-controlled-access).

</div>

## Standalone operation

Once the runtime is running in the graphical desktop, PHOS can animate its eyes
and apply its configured idle behavior without an Internet connection or an
external agent. The default configuration enables the display and blink/gaze
behavior; optional camera, sensor, controller, voice and cloud-provider features
are separate. The supplied configuration leaves camera tracking, environmental
sensing, voice and interaction-command execution disabled. A feature that uses a
local model still needs its model files and software dependencies.

You do not need to speak to PHOS or connect an agent for the eyes to operate.
Touch gestures, face tracking, environmental or motion reactions, voice input,
and speech output require their respective hardware and configuration. Internet
access is needed for selected cloud providers, but not for the basic local eye
display or local deterministic command resolver once its voice/model
requirements are met. Standalone does not mean every optional feature is
available offline.

### Try a local workflow

1. Observe the running display. Blinking and idle gaze are local behaviors.
2. If a supported camera is installed and tracking is enabled, PHOS can track a
   face and report anonymous presence/attention. It does not identify a person.
3. Use **Controls → Expression** in Web Admin to request an expression. Local
   behavior may resume after a temporary visual reaction.
4. Configure a microphone, STT and command execution to try one of the exact
   [English or Italian voice commands](voice-commands.md). Voice is disabled by
   default; the command list explains prerequisites and results.

If optional hardware or a provider is unavailable, its status is reported as
unavailable; it does not create a measurement or observation. The base eye
display does not require the optional devices listed in the
[hardware guide](hardware-overview.md).

## Web Admin and personalization

Use [Web Admin](web-administration.md) to inspect status and configure supported
features. Its access and initial setup are documented in the existing
[administration manual](web-administration.md). Personalize the face with
[skins](appearance/creating-skins.md). See the [standalone operation guide](features.md)
for the capability summary and links to the detailed user procedures.

## Common questions

### Is PHOS an AI agent?

No. PHOS is a local physical interface with its own behavior, validation and
control of supported physical outputs. A compatible external host/model may
provide general reasoning and workflow decisions. See [How PHOS works](how-phos-works.md).

### Does PHOS need an external AI agent or an Internet connection?

No for the basic local display and configured local behavior. Optional camera,
sensors, microphone, speaker, models and cloud providers have separate hardware,
software, configuration and network requirements. Offline operation does not
make every optional feature available; see [Standalone operation](#standalone-operation)
and the [hardware guide](hardware-overview.md).

### Does PHOS run general conversations or automatically ask an AI model to react?

No. Production runtime does not compose a general conversational LLM loop.
Local deterministic voice commands are a separate, bounded feature. MCP change
notifications are URI-only cues; the external host decides whether to read the
resource or invoke its model. See [Voice Commands](voice-commands.md) and
[MCP notifications](mcp-overview.md#react-to-changes).

### Does PHOS control an external AI agent?

No. The external host/model owns its reasoning and workflow decisions. PHOS
provides bounded information and actions through its supported interfaces; it
does not control another agent's runtime.

### Can an external agent control any connected device?

No. PHOS exposes only implemented operations and available information, checks
the agent's authorization, and retains physical execution and local behavior.
Capability discovery does not grant permission or guarantee that optional
hardware is available. See [agent capabilities](mcp-overview.md#agent-capability-summary).

### Can multiple agents use the same PHOS device?

Yes, separate configured identities can connect to one runtime. They share its
physical outputs; PHOS checks each request, while the external hosts coordinate
their own workflows. See [multiple agents](mcp-overview.md#multiple-agents-and-controlled-access).

### Does every MCP client work with PHOS?

No compatibility is guaranteed for every client. PHOS provides Streamable HTTP;
a client must implement the required transport and authentication behavior.
No named external client has been independently validated. See the [first-client
guide](developer-quickstart.md) and its [compatibility limitations](mcp-overview.md#client-capabilities-and-transports).

### Can a cloud-hosted agent connect to a private PHOS address?

Not by default. A loopback listener is local to the PHOS host, and PHOS does not
provide a cloud relay. Any remote network route must be separately configured
and secured. See [MCP client connectivity](mcp-overview.md#client-capabilities-and-transports).

### Does a disconnected agent immediately release its appearance?

Not necessarily. In **Follow Active Agent** mode, an existing appearance
activity lease can remain until its configured inactivity timeout. Credential
revocation does not immediately clear it; deleting the agent does. These
appearance leases are distinct from temporary visual-state leases. See
[skin appearance behavior](skins/installing.md#runtime-switching-and-per-agent-appearance).

### Does PHOS identify people or know how they feel?

No. Presence is anonymous, and expression labels describe uncertain visible
facial-expression observations, not identity or internal emotion. See
[Vision and expressions](vision-expressions.md).

## See PHOS and choose a path

Watch the [official demonstrations on the homepage](index.md#watch-phos-in-action)
or visit the [PHOS YouTube channel](https://www.youtube.com/@phosairobot).

- [Connect your first MCP client](developer-quickstart.md)
- [Explore use cases](use-cases.md)
- [Build PHOS](build-phos.md)
- [Understand hardware integration](hardware-overview.md)
- [Build integrations and contribute](contributing.md)
