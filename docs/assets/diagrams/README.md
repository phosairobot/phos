# PHOS architecture diagram library

These seven standalone SVGs are the canonical diagram sources for GitHub, MkDocs, articles, and presentations. `mkdocs.yml` sets `docs_dir: docs`, so MkDocs publishes this directory at `assets/diagrams/`. The root README can reference the same files at `docs/assets/diagrams/<filename>.svg`. Do not copy them into `img/` or edit exported copies.

The diagrams describe **PHOS as the open-source physical I/O layer for external AI agents**. The robot is a physical reference implementation. The diagrams describe implemented software paths, not a guarantee that every optional device or model is installed or physically validated.

## Placement and traceability

| File | Priority | Purpose and audience | Root README placement | Existing website page | Main technical sources |
| --- | --- | --- | --- | --- | --- |
| `phos-overview.svg` | P0 | Platform boundary; new developers | Near introduction | `index.md` | `README.md`, `docs/architecture.md`, `docs/mcp.md` |
| `semantic-perception.svg` | P0 | Qualified context; agent developers | Why PHOS exists | `how-phos-works.md` | `docs/architecture/physical-world-model.md`, `docs/architecture/physical-observation-model.md`, `docs/mcp.md` |
| `event-driven-awareness.svg` | P0 | Resource cue and client decisions; MCP integrators | Event-driven awareness / MCP integration | `ai-agent-integration.md` | `docs/mcp.md` § Async resource-change subscriptions, `src/robot/mcp/server.py`, `tests/test_mcp_server.py` |
| `simulation-to-hardware.svg` | P0 | Hardware-free start; evaluators | Try PHOS without hardware | `headless-simulation.md`; optional `index.md` | `docs/headless-simulation.md`, `src/robot/simulation.py`, `tests/test_simulation.py` |
| `observation-lifecycle.svg` | P1 | Observation qualification; provider developers | Optional deeper link | `architecture/physical-observation-model.md` | `docs/architecture/physical-provider-interface.md`, `docs/architecture/physical-observation-model.md`, `src/robot/physical.py`, `src/robot/services/external_physical.py` |
| `universal-connectivity.svg` | P1 | Supported ingress; hardware integrators | Optional hardware section | `architecture/universal-connectivity.md`; optional `hardware-overview.md` | `docs/architecture/universal-connectivity.md`, `docs/mqtt.md`, `docs/esphome-native-api.md` |
| `separation-of-responsibilities.svg` | P1 | Agent/PHOS ownership; integrators | Optional architecture section | `ai-agent-integration.md`; optional `architecture.md` | `docs/mcp.md`, `docs/architecture.md`, `src/robot/services/application.py` |

The requested page names “Physical Observation Model,” “Universal Connectivity,” “Hardware Architecture,” and “AI Agent Integration” correspond to the existing pages above. There is no separate `hardware-architecture.md` route in `mkdocs.yml`. The README and website maintainers decide exact insertion points and alt text. They should reference these assets directly and leave the SVG sources here.

## Capability and claim ledger

| Capability | Classification | Diagram treatment and limit |
| --- | --- | --- |
| Streamable HTTP MCP tools and permission-checked resource reads | Implemented | Blue MCP path; credentials and permission profiles govern reads and supported actions. |
| `subscriptions/listen` resource update cues | Implemented, compatible clients only | `event-driven-awareness.svg` shows a URI-only best-effort cue followed by a separate read. Confirmed semantic transitions and selected availability/freshness transitions can cue; ordinary numeric samples and camera snapshots do not. |
| Subscription URI confidentiality | Known limitation | Current registration/broadcast does not apply the requested resource's read permission. Cue timing may reveal change metadata; resource content reads remain permission checked. See `docs/mcp.md` finding STEP08-IMPL-01. |
| Headless deterministic simulation | Implemented | Same PHOS runtime and MCP contracts; samples appear under `external_observations`. It does not prove a corresponding physical device. |
| Native Raspberry Pi sensors, camera perception, display, speech, phos-hw v1 serial telemetry and capable LED output | Implemented, configuration/hardware dependent | Only supported installed paths can operate. Optional model and device availability vary. |
| MQTT typed external observations | Implemented, optional, read only | Explicit/reviewed mappings, validation, freshness and authorization; no MQTT command output. |
| ESPHome Native API numeric/binary observations | Implemented, optional, read only | Explicit encrypted device setup, mapping and separate authorization; no switch/light/device-control API. ESPHome over MQTT uses the MQTT path. |
| Arbitrary hardware/protocol connectivity, automatic native/external fusion, Home Assistant integration, automatic agent invocation by notifications | Unsupported or deferred | Not depicted as current capabilities. “Universal” means normalization across the supported provider categories. |

`semantic-perception.svg` uses “28.4 °C” as a conceptual reading, not an API payload. Metadata varies by source: the shared external-observation projection includes source, value/unit, availability and freshness when available, while native domain views and internal validation have different shapes. `observation-lifecycle.svg` is a flow, not a universal persisted observation state machine. External current values are RAM-only; bounded native temporal evidence exists separately. No diagram promises automatic fusion or historical replay.

## Reusable visual standard

Use the [PHOS diagram style guide](STYLE_GUIDE.md) for all future diagrams. It records the website palette, transparent canvas, general layout patterns, accessibility requirements and validation rules. This README records the inventory and technical traceability of the seven current assets.

### References for the current assets

The seven user-supplied SVGs in `Desktop/example` informed component placement only; they are not copied into the repository. `download1.svg` and `download5.svg` show an agent/PHOS/physical-world stack; `download2.svg` shows parallel input cards merging into local processing; `download3.svg` shows a short event flow; `download4.svg` shows a simulation/hardware fork; `download6.svg` shows a vertical observation lifecycle; and `download7.svg` shows provider fan-in. The responsibility diagram uses the same compact component language in a left-to-right PHOS → MCP → agent layout, with physical hardware below PHOS. The checked-in diagrams retain the fuller, implementation-verified MCP, authorization and provider distinctions described above.

## Update and validation procedure

1. Recheck `AGENTS.md`, `docs/decisions.md`, relevant architecture/MCP/provider guides, implementation and tests. Classify each changed claim before editing. A roadmap entry alone is not evidence of implementation.
2. Follow [STYLE_GUIDE.md](STYLE_GUIDE.md) and edit the canonical SVG in this directory. Update this ledger and placement table if meaning changes.
3. Parse all seven files as XML, check no prohibited external references, render each SVG, and inspect complete renders for clipping, arrows, contrast and mobile readability. Use an SVG-capable renderer; XML parsing alone is insufficient for visual verification.
4. Run `mkdocs build --strict` and confirm `build-site/assets/diagrams/` contains all seven files. Check that the root README path is `docs/assets/diagrams/<filename>.svg` and that website pages use `assets/diagrams/<filename>.svg` or a correct relative equivalent.
5. Review `git diff` and `git status`. Keep runtime, MCP contracts, main README and website page edits with their respective maintainers.

## Handoff

- README maintainer: use `docs/assets/diagrams/phos-overview.svg` near the introduction, then the three remaining P0 assets where their topics already appear. Link each image to the same SVG for zoom. Describe the external agent as the decision maker.
- Website maintainer: use the “Existing website page” column. The MkDocs URL is `assets/diagrams/<filename>.svg` from the site root; choose page-relative paths or absolute site paths correctly. Keep the existing routes and preserve the simulation, subscription and provider limitations in nearby copy.
