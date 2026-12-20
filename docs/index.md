---
title: PHOS — Physical I/O for AI Agents
description: Give AI agents a physical presence. Explore semantic physical context through MCP and try PHOS with deterministic headless simulation.
hide:
  - toc
classes:
  - phos-home
---

<div class="phos-landing-hero phos-purple-hero" markdown>

![PHOS neon logo](assets/images/neon_phos_logo.png){ .phos-landing-logo width="96" height="96" }

<span class="phos-kicker">OPEN-SOURCE PHYSICAL I/O LAYER</span>

# Give AI agents a physical presence.

<p class="phos-hero-lede">Connect existing AI agents to semantic physical context and supported physical outputs through MCP, without building hardware-specific agent integrations.</p>

[![Overview of an external AI agent connecting through MCP to PHOS and supported physical inputs and outputs](assets/diagrams/phos-overview.svg){ .phos-diagram }](assets/diagrams/phos-overview.svg)

<div class="phos-actions" markdown>

[Install PHOS](installation-overview.md){ .md-button .md-button--primary }
[Try without hardware](headless-simulation.md){ .md-button }
[Explore architecture](architecture.md){ .md-button }
[View GitHub](https://github.com/phosairobot/phos){ .md-button }

</div>
</div>

## What is PHOS?

PHOS is a local physical I/O layer for AI agents. It turns supported device observations into useful physical context and exposes that context, along with supported actions, through the [Model Context Protocol (MCP)](mcp-overview.md). Its Raspberry Pi robot is a physical reference implementation. The agent and its host supply reasoning and decide when to read or act; PHOS owns local perception, permissions, behavior and execution.

## Why PHOS?

A device reading alone leaves an agent to guess what it means, whether it is current and where it came from. PHOS exposes qualified context from configured sources and gives clients semantic requests for supported outputs.

<div class="grid cards phos-home-cards" markdown>

-   :material-eye-outline: **Perceive**

    ---

    Read supported observations from configured local or external sources, including environmental and perception context when available.

-   :material-connection: **Context**

    ---

    Use semantic meaning, source provenance, availability and freshness to decide whether a reading is useful. [See the observation model](architecture/physical-observation-model.md).

-   :material-account-voice: **Express**

    ---

    Request supported expressions, speech or signals through permission-checked tools. Actual output depends on configured capabilities. [See MCP capabilities](mcp-overview.md).

</div>

## How PHOS works

Supported providers feed local observations into PHOS. Its runtime validates and interprets them, then serves current context through MCP tools and resources. A compatible MCP client connects an external agent; the host decides whether to invoke its model. PHOS validates authorized action requests and executes supported outputs through its local services. Resource change cues can prompt a client to reread current context; they do not invoke an LLM automatically.

[Explore the diagram and runtime boundaries](how-phos-works.md){ .md-button }

## Start without hardware

[![Deterministic simulation and supported hardware share the PHOS runtime and MCP contracts](assets/diagrams/simulation-to-hardware.svg){ .phos-diagram }](assets/diagrams/simulation-to-hardware.svg)

Run deterministic scenarios through the documented PHOS runtime and MCP server on a development machine. No Raspberry Pi, display or sensor is needed for initial evaluation. Simulated readings appear as authorized external observations; the same agent integration can later connect to supported physical hardware. Simulation does not emulate camera frames, audio or physical outputs.

[Start the headless simulation](headless-simulation.md){ .md-button .md-button--primary }
[Connect an MCP client](developer-quickstart.md){ .md-button }

## What you can build

These are application ideas using supported PHOS capabilities, not shipped products.

| Application | Problem and PHOS contribution |
| --- | --- |
| Physically aware AI agents | Give an existing agent permission-checked, current physical context instead of wiring device protocols into its own code. |
| Edge perception applications | Use local perception results such as presence or attention when configured, then retrieve their semantic state through MCP. |
| Expressive physical interfaces | Let a permitted agent request an expression, speech or signal through PHOS's local output services. |
| AI and robotics education | Start with deterministic scenarios, inspect freshness and authorization, then move to the documented Raspberry Pi reference build. |

[Explore more use cases](use-cases.md).

## See PHOS in action { #watch-phos-in-action }

The [physical context through MCP demonstration](https://www.youtube.com/watch?v=FeNdXLksbAA) shows an external AI client reading available environmental measurements from a configured PHOS setup. It is a hardware demonstration, separate from the headless quickstart.

<div class="phos-demo-video video-wrapper">
  <iframe src="https://www.youtube-nocookie.com/embed/FeNdXLksbAA?rel=0" title="PHOS physical context through MCP demonstration" loading="lazy" referrerpolicy="strict-origin-when-cross-origin" allow="encrypted-media; picture-in-picture; fullscreen" allowfullscreen></iframe>
</div>

More demonstrations: [local camera perception](https://www.youtube.com/watch?v=4wVs-dKRmZE) · [sensor history](https://www.youtube.com/watch?v=KMd93sneYoE) · [PHOS YouTube channel](https://www.youtube.com/@phosairobot).

## Developer resources

| Start | Explore | Build |
| --- | --- | --- |
| [Developer Quickstart](developer-quickstart.md) | [AI Agent Integration](ai-agent-integration.md) | [Hardware and Connectivity](hardware-overview.md) |
| [Headless Simulation](headless-simulation.md) | [MCP Reference](mcp.md) | [Contributing](contributing.md) |
| [How PHOS Works](how-phos-works.md) | [Architecture](architecture.md) | [GitHub repository](https://github.com/phosairobot/phos) |

New to PHOS? Start with [installation options](installation-overview.md): the
complete package runs across supported desktop platforms, and Raspberry Pi
remains a physical reference implementation.

PHOS is [Apache 2.0 licensed](https://github.com/phosairobot/phos/blob/main/LICENSE). See the [project repository](https://github.com/phosairobot/phos), optional [MCP bridge](https://github.com/phosairobot/phos-mcp-bridge) and [ESP32 reference firmware](https://github.com/phosairobot/phos-esp32).
