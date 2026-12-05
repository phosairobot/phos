---
hide:
  - toc
classes:
  - phos-home
---

<div class="phos-landing-hero phos-purple-hero phos-entrance" markdown>

![PHOS neon logo](assets/images/neon_phos_logo.png){ .phos-landing-logo width="128" height="128" }

# Give AI agents a physical presence.

**Eyes, voice and senses for AI agents.**

<p class="phos-hero-lede">PHOS is an open-source Raspberry Pi project that connects compatible AI agents with physical context and supported actions. It also runs local behaviors without an AI agent.</p>

<div class="phos-actions" markdown>

[Get Started](discover.md){ .md-button .md-button--primary }
[Technical Documentation](architecture.md){ .md-button }

</div>

</div>

## What is PHOS?

PHOS is local software for a Raspberry Pi that connects a display and optional
physical devices to supported software interfaces, such as AI Agents or MCP clients. Its animated eyes and local
behaviors run on PHOS; configured sensors can provide information about the
physical environment. A compatible external AI agent can read selected context
and request supported actions. PHOS checks access and handles local execution.

PHOS is not a general-purpose AI agent or a replacement for one. It does not
require a particular AI provider, and its local behaviors do not depend on an
external agent. When connecting an agent, PHOS uses the
[Model Context Protocol (MCP)](mcp-overview.md) through a compatible host or
client. See [how PHOS works](how-phos-works.md) for a plain-language overview.

## Perceive, react and express

Physical context means information PHOS can provide about its surroundings,
such as configured sensor readings, camera images and snapshots, and local
observations like presence, attention, and motion. Available information
depends on the hardware, services, and permissions in use. External MQTT
sensors can add explicitly mapped observations; see
[External Devices — MQTT & ESPHome](external-devices.md).

<div class="grid cards phos-home-cards phos-purple-cards phos-entrance" markdown>

-   :material-eye-outline: **Perceive**

    ---

    PHOS makes available information from configured, supported sensors and
    local perception features. Optional hardware and configuration determine
    what is available; reported context includes availability and freshness
    where supported.

    [Explore capabilities](features.md)

-   :material-connection: **React locally**

    ---

    PHOS runs its local eye animation and supported behaviors without an
    external AI agent. Configured sensor responses, touch interaction and voice
    commands depend on their corresponding hardware and services.

    [See standalone operation](discover.md#standalone-operation)

-   :material-account-voice: **Express**

    ---

    PHOS communicates through its expressive eyes. Configured speech playback
    and optional controller-backed LED signals add other forms of output.

    [See how PHOS works](how-phos-works.md)

</div>

## PHOS and AI agents

**The agent reasons and decides. PHOS provides physical context, runs local
behaviors and handles supported, authorized physical requests.**

PHOS collects and interprets information from configured devices. A compatible
MCP host or client makes supported context available to an external AI agent;
the agent and its host decide how to use it. They may request an action PHOS
supports. PHOS validates the request against the configured identity and
permissions, then asks its local runtime to execute it. The agent does not
access PHOS sensors, drivers or GPIO directly.

```mermaid
flowchart TD
    inputs["Physical inputs"] -->|observations| phos["PHOS on Raspberry Pi"]
    phos -->|supported output| outputs["Physical outputs"]
    phos -->|physical context| client["Compatible MCP host / client"]
    client -->|supported action request| phos
    client <-->|agent interaction| agent["External AI agent"]
```

The diagram shows PHOS reading configured inputs and controlling supported
outputs. PHOS shares physical context with a compatible client; action requests
return through that client for PHOS to validate. A context update does not by
itself make an external agent reason or act. For integration details, see
[Connect AI Agents](mcp-overview.md) and
[Technical Documentation](architecture.md).

## Two ways to use PHOS

### Standalone mode

Run PHOS without connecting an AI agent. The local runtime renders animated
eyes and supports local behaviors, including touch and configured sensor
responses. Voice commands require a microphone and configured speech services;
speech playback requires an output device and a configured provider. Optional
peripherals add their corresponding capabilities. This does not mean every
feature works offline.

### Agent-connected mode

A compatible MCP host or client can let an external AI agent read supported
physical context and request actions PHOS exposes. PHOS remains responsible for
permission checks, validation and local execution. Connecting an agent does not
enable continuous conversation or listening, unrestricted hardware control, or
automatic agent reasoning after every sensor update. Compatibility depends on
the client and its supported MCP connection path.

[Connect your first MCP client](developer-quickstart.md).
For example workflows, see [Use cases](use-cases.md).

## Start with the essentials

The documented eyes-only baseline is a **Raspberry Pi 3**, an attached
**800×600 display**, and an active graphical desktop. The repository does not
establish Raspberry Pi 4 or 5 as supported replacements. You do not need to
buy every optional component to begin.

A camera, microphone, speaker or other audio output, environmental or motion
sensors, external hardware controller and LED ring each enable additional
features. Their support depends on the device, configuration and any required
service. Browse [Hardware & Requirements](hardware-overview.md) and the
[Hardware BOM](hardware-bom.md) before choosing components; find exact setup
and wiring details in the guides.

## See PHOS in action { #watch-phos-in-action }

These existing demonstrations show PHOS with configured devices and a
compatible external client. Availability depends on the hardware and services
used in each setup.

<div class="video-grid">
  <figure class="video-card">
    <div class="video-wrapper">
      <iframe src="https://www.youtube-nocookie.com/embed/FeNdXLksbAA?rel=0" title="How to integrate Raspberry Pi with ChatGPT using MCP" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
    </div>
    <figcaption>
      <strong>Physical context through MCP</strong>
      <span class="video-description">A demonstration of an external AI client reading available environmental measurements through PHOS.</span>
    </figcaption>
  </figure>
  <figure class="video-card">
    <div class="video-wrapper">
      <iframe src="https://www.youtube-nocookie.com/embed/KMd93sneYoE?rel=0" title="Giving AI Agents Access to Real Sensor History | Raspberry Pi + ESP32 + MCP" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
    </div>
    <figcaption>
      <strong>Reading physical measurement history</strong>
      <span class="video-description">A demonstration of an agent querying bounded recent sensor history from a PHOS and ESP32 setup.</span>
    </figcaption>
  </figure>
  <figure class="video-card">
    <div class="video-wrapper">
      <iframe src="https://www.youtube-nocookie.com/embed/4wVs-dKRmZE?rel=0" title="Your LLM Doesn't Need Every Camera Frame | Raspberry Pi + Edge AI + MCP" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
    </div>
    <figcaption>
      <strong>Your LLM Doesn't Need Every Camera Frame | Raspberry Pi + Edge AI + MCP</strong>
      <span class="video-description">What if your Raspberry Pi could handle visual perception locally, while an external LLM agent focuses on reasoning?</span>
    </figcaption>
  </figure>
  <figure class="video-card">
    <div class="video-wrapper">
      <iframe src="https://www.youtube-nocookie.com/embed/TgK_FGfqIG4?rel=0" title="Giving AI Agents Physical Senses with PHOS and MCP" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
    </div>
    <figcaption>
      <strong>Giving AI Agents Physical Senses with PHOS and MCP</strong>
      <span class="video-description">AI Agents can reason, analyze information, and use digital tools. But without a physical interface, they cannot perceive their surrounding environment directly.</span>
    </figcaption>
  </figure>
</div>

[More videos on the PHOS YouTube channel](https://www.youtube.com/@phosairobot){ .md-button }

## Explore the documentation

<div class="grid cards phos-purple-cards" markdown>

-   **User Guide**

    ---

    Build, install, configure, personalize and use PHOS.

    [Open the User Guide](discover.md)

-   **Technical Documentation**

    ---

    Understand PHOS architecture, integrate hardware and AI agents, and extend
    the software.

    [Open Technical Documentation](architecture.md)

</div>

PHOS is open source. Explore the
[PHOS repository](https://github.com/phosairobot/phos), the optional
[MCP bridge](https://github.com/phosairobot/phos-mcp-bridge), and the
[ESP32 reference firmware](https://github.com/phosairobot/phos-esp32).
