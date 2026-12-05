# STEP 14 — Visual Documentation and Diagram Review

## Executive summary

This documentation-only visual pass establishes a semantic color language for diagrams involving PHOS, external AI reasoning, MCP transport roles, hardware, user interfaces, and external services. It is derived from the existing PHOS palette: the logo and documentation use deep navy, white, cyan/blue, and a violet accent; MkDocs Material uses blue/cyan accents and supports both `default` and `slate` schemes. The diagrams previously reused violet nodes for PHOS runtime elements and external agents, obscuring the boundary. Relevant Mermaid flowcharts now distinguish those roles with named classes and explicit labels. The PHOS MCP server remains a PHOS component.

No application code, CSS/JavaScript theme infrastructure, runtime graphics, logo, screenshots, Home page, or installation pages were changed. The audit records color calculations but does not claim browser or full accessibility verification.

## Existing palette review

- `docs/assets/images/neon_phos_logo.png` was inspected visually. It uses white lettering and robot details on deep navy, bright cyan/blue eyes and accents, and violet highlights. The logo was not edited.
- `mkdocs.yml` configures the Material palette with `primary: blue`, `accent: cyan`, and dark `slate` as the default scheme, with a light `default` scheme also available.
- `docs/assets/css/phos.css` defines existing deep navy surfaces, cyan/blue text accents, and a violet accent family. It contains light-scheme adjustments. It was inspected but not changed.
- Existing diagrams had several `#2e1065` / `#a855f7` node treatments applied to both PHOS components and external actors. The old treatment was replaced in the reviewed diagrams with explicit role classes. Runtime visual palettes and authored skin colors are separate contracts and were left unchanged.
- Documentation illustrations are primarily editable Mermaid diagrams. Logo art and built-in skin SVG previews are authentic brand/runtime assets and were left unchanged.

## Semantic palette reference

| Semantic role | Fill / line HEX | Border / accent HEX | Usage |
| --- | --- | --- | --- |
| PHOS runtime, application services, and adapters | `#0F4C5C` | `#49E7FF` | Dark cyan/teal fill with PHOS cyan edge; PHOS labels remain explicit |
| External AI agents and models | `#5B21B6` | `#C4B5FD` | Violet identifies external reasoning systems, distinct from PHOS's cyan/teal nodes |
| MCP hosts and clients | `#312E81` | `#818CF8` | Related indigo grouping for protocol transport roles; labels distinguish host from client and agent |
| Physical hardware and peripherals | `#334155` | `#94A3B8` | Slate grouping for sensors, controller boards, displays, speakers and LEDs |
| External non-agent services | `#78350F` | `#FBBF24` | Dark amber grouping for external provider/bridge services |
| User-facing interfaces | `#1E40AF` | `#60A5FA` | Blue grouping for human-facing entry points |
| Optional elements | No separate fill | Dashed outline plus an “optional” label | Optionality overlays the element's actual role color rather than replacing it |
| Data flow | No separate node color | Solid directed, labeled arrow | Arrow direction and label identify observation/data/result flow |
| Action/tool request | No separate node color | Dashed directed, labeled arrow | Distinguishes a request from component ownership or data return |
| Resource change cue | No separate node color | Dotted/dashed directed arrow labeled “URI-only notification” | Calls out that the cue is not a measurement payload |

White text on the six dark fills has calculated WCAG contrast ratios of at least
8.72:1 (`#1E40AF`), above the 4.5:1 AA text threshold. Values were computed
from the selected HEX colors; this does not evaluate every border/background
pair or rendered SVG. Node text names the component role, while arrow labels
and line patterns carry flow meaning, so color is not the sole signal. Color
vision deficiency performance was considered through these redundant cues but
was not user-tested.

## Theme considerations

The selected node fills are intentionally dark with white labels, so node text
contrast does not depend on whether the surrounding page uses the light or dark
Material scheme. Brighter borders use existing cyan/blue, violet, indigo, slate,
and amber families to keep groups visually distinct. No global Mermaid
configuration or theme token changed. No browser check was performed, so actual
rendered contrast, text sizing, line weight, and visual balance in both themes
remain unverified.

## Mermaid styling conventions

- Use per-diagram `classDef` / `class` rules for nodes; keep role names and component labels in node text.
- Use PHOS teal/cyan for PHOS-owned runtime/service/adapter components, not external callers.
- Use violet for external AI reasoning, indigo for host/client transport roles, slate for hardware, amber for external non-agent services, and blue for user interfaces.
- Keep an optional component's role color and add a dashed border plus an explicit optional label.
- Use solid labeled arrows for data/results, dashed labeled arrows for requests, and a dotted/dashed label for URI-only resource cues.
- Do not use global CSS/theme rules or recolor authentic screenshots, photographs, logos, or runtime skin graphics.
- Keep sequence-diagram participants explicitly named. Mermaid sequence participant styling is not added here; no global theme or potentially theme-dependent sequence box styling was introduced.

## Diagrams updated

| Documentation file | Visual changes |
| --- | --- |
| `docs/architecture.md` | System context now separates PHOS runtime/services, external AI model, MCP host/client, hardware, user-facing interfaces, and optional external services. The logical architecture, physical-context flow, agent permission boundary, MCP adapter boundary, and output arbitration distinguish PHOS components from agents and hardware. Relevant older PHOS-only diagrams now use the PHOS role color; the error state uses its existing red semantic. Tool requests are shown as requests, with results/data returned separately in the high-level interaction flow. |
| `docs/mcp-overview.md` | MCP topology and on-demand/event-cue flow use distinct role classes; tool requests and URI-only cues use different line patterns. Added a two-agent/two-client diagram showing separate identities sharing one PHOS runtime and physical outputs, with permission checks in PHOS. |
| `docs/how-phos-works.md` | External model/agent, host/client, PHOS server/runtime, user interface, and physical input/output roles are differentiated. Action requests are shown as requests rather than direct hardware control. |
| `docs/mcp.md` | The bridge is colored as a separate external service; client/transport roles and PHOS authentication, identity, permission, and application layers are distinct. |
| `docs/hardware-controller.md` | External agent/client, PHOS application boundary, and physical controller hardware are differentiated; tool requests use a dashed arrow. |
| `docs/architecture/physical-intelligence-vision.md` | Existing proposal diagram distinguishes external agent, PHOS software, and hardware without changing its proposed/implemented status. Optional provider nodes retain their role color and dashed outline. |
| `docs/skins/architecture.md` | The mixed activity input is split into global appearance mode and an agent identity activity lease selecting the assigned skin; the agent-activity input is visually distinct from PHOS skin/application services and controller hardware. |
| `docs/motion-awareness.md`, `docs/vision-expressions.md` | PHOS behavior/interpreter/result nodes use the PHOS role; the physical output in the motion diagram uses the hardware role. |

## Protected diagrams and assets left unchanged

- `docs/index.md` and `README.md` were not edited; the Home page flow remains as it was before this step.
- `docs/installation.md` and `docs/installation-overview.md` were not edited; installation documentation remains frozen.
- `mkdocs.yml`, `docs/assets/css/phos.css`, JavaScript, and all global rendering infrastructure were not changed.
- The PHOS logo, social/touch/favicons, built-in skin previews, screenshots, and photographs were not recolored or modified.
- Physical world model, provider-interface, universal-connectivity, hardware overview, and skin diagrams unrelated to external-agent identity were inspected and retained without color changes.
- Sequence diagrams retain their existing semantic participants and call labels; there is no global Mermaid theme change. Agent and PHOS identity is made explicit in the companion flowcharts.

## Architecture meaning preserved

- PHOS is shown as independently operational, with local behavior and physical output ownership.
- External agents/models are optional reasoning systems that request supported operations.
- MCP hosts and clients are protocol roles, not PHOS server components and not physical controllers.
- PHOS validates and authorizes requests through its own services; no external agent points directly to a GPIO, driver, renderer, firmware, or hardware output.
- Multiple identities can use the same runtime and physical outputs; the diagram does not imply coordination or exclusive ownership.
- Agent-specific appearance/activity is mediated by PHOS management and lifecycle services. The agent activity lease is a selection signal, not authorization or physical-output ownership.
- Flow direction and text labels retain request, result, observation, and URI-notification semantics.

## Accessibility and visual-validation limits

The light/dark palette was reviewed from configuration and CSS, and white-text contrast against node fills was calculated. Labels and arrow types duplicate color meaning. No color vision user study, automated complete component contrast audit, browser rendering, screen-reader review, mobile layout check, or screenshot comparison was performed. These limitations must remain explicit; the strict MkDocs build validates document processing, not the appearance or accessibility of Mermaid output.

## Files changed by STEP 14

- `docs/architecture.md`
- `docs/architecture/physical-intelligence-vision.md`
- `docs/hardware-controller.md`
- `docs/how-phos-works.md`
- `docs/mcp-overview.md`
- `docs/mcp.md`
- `docs/motion-awareness.md`
- `docs/skins/architecture.md`
- `docs/vision-expressions.md`
- `docs-audit/step-14-visual-documentation.md` (this report; outside published docs)

`docs/architecture.md`, `docs/how-phos-works.md`, `docs/mcp-overview.md`,
`docs/mcp.md`, `docs/motion-awareness.md`, and `docs/vision-expressions.md`
already had working-tree changes before Step 14. The targeted edits to
`docs/architecture/physical-intelligence-vision.md`,
`docs/hardware-controller.md`, and `docs/skins/architecture.md` are new in this
step. Other pre-existing changes were preserved. No implementation or theme
files were changed.

## Validation

- Source palette review: performed from `mkdocs.yml`, `docs/assets/css/phos.css`, image assets, and Mermaid source.
- Local image inspection: PHOS logo viewed; unchanged.
- Color contrast arithmetic: white text versus selected node fills calculated; full browser/WCAG component validation not claimed.
- Mermaid diagram review: source inspected and targeted node/arrow styles updated; no browser rendering claim.
- `.venv/bin/mkdocs build --strict`: **passed**, built `build-site` in 3.29 seconds. MkDocs emitted the upstream Material/MkDocs 2.0 informational warning; there were no build errors.
- `git diff --check`: **passed**, exit code 0. The untracked report was separately scanned for trailing whitespace; none found.
- Application tests: not run; this is a documentation-only change.
- Protected paths/assets: not edited by Step 14.
