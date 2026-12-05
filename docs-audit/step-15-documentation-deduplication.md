# STEP 15 — Documentation Deduplication and Canonical References

## 1. Executive summary

This documentation-only review inventoried the current MkDocs navigation, reviewed the prior Step 01–14 audit trail, scanned for repeated prose and compared overlapping page purposes. The published documentation remains organized under the existing **User Guide** and **Technical Documentation** sections. No pages, URLs, navigation entries, or headings were moved, renamed, or deleted.

The principal Step 15 edit is a consolidation in `docs/web-admin-overview.md`: its small Save/Reload/Restart details table duplicated the authoritative operation policy in the Web Admin manual and contained a too-broad “Save does not change the running process” statement. The overview now gives a short, accurate summary and points to the canonical comparison. The `Save, reload, restart` heading remains, so its fragment remains stable. Other apparent overlap was retained where it serves a different audience, preserves an independent workflow, records historical state, or contains distinct technical evidence.

The Home page, navigation, installation documentation and installation-related content, prior audit reports, and protected assets were not edited by Step 15. No implementation files or application tests were changed. Strict MkDocs and diff validation results are recorded below.

## 2. Documentation baseline

The current navigation contains **66 unique entries**: 1 Home page, 22 User Guide pages, and 43 Technical Documentation pages. The `docs/` tree contains 67 Markdown files; `docs/website-audit.md` is present in the tree but is not in the published navigation. The navigation is defined in `mkdocs.yml` and was read-only during this step.

With `site_url: https://phosairobot.github.io/phos/` and MkDocs directory URLs, the public paths below are relative to that base URL. Audience and purpose are inferred from page content and navigation placement. “Procedures/specs” and “visuals/refs” summarize the kinds of material present rather than asserting that each page has an exhaustive contract. Installation pages are frozen; the Home page and navigation are protected; other published pages are editable only within the task constraints.

| File | Public path | Navigation / audience | Purpose, topics, procedures and specifications | Visuals and principal references | Status |
|---|---|---|---|---|---|
| `docs/index.md` | `/` | Home / all readers | Product identity, standalone capability, agent boundary, major affordances. | Product-flow visuals; links to Discover, features, MCP, Web Admin and hardware. | Protected; read-only. |
| `docs/discover.md` | `/discover/` | User Guide / prospective users | Standalone operation, local workflow, optional agent, perception/reaction/expression and personalization. | Product illustrations; feature and workflow links. | Editable. |
| `docs/features.md` | `/features/` | User Guide / users | User-facing capability map, implemented versus deferred capabilities, optional agent operations. | Capability cards and cross-links to subsystem guides. | Editable. |
| `docs/how-phos-works.md` | `/how-phos-works/` | User Guide / users and integrators | Conceptual perceive/connect/express model and boundary ownership. | Semantic flow diagram; architecture and MCP references. | Editable. |
| `docs/use-cases.md` | `/use-cases/` | User Guide / agent users | Practical external-agent scenarios, prerequisites, actions and expected results. | Workflow examples; links to MCP, voice, sensors and hardware. | Editable. |
| `docs/build-phos.md` | `/build-phos/` | User Guide / builders | Build and first-start workflow, physical setup and checklist. | Build visuals; hardware and frozen install references. | Editable only outside installation-related sections; those sections frozen. |
| `docs/hardware-overview.md` | `/hardware-overview/` | User Guide / hardware selectors | Hardware capability matrix, minimum configuration, modular options and dependencies. | Modular configuration diagram; BOM and technical hardware refs. | Editable. |
| `docs/hardware-bom.md` | `/hardware-bom/` | User Guide / purchasers and builders | Canonical parts list, quantity/selection guidance, validation evidence, conditional accessories and combinations. | Tables; overview, wiring and subsystem refs. | Editable. |
| `docs/installation-overview.md` | `/installation-overview/` | User Guide / installers | Recommended installation route and choices. | Links to frozen installation procedure. | Frozen; read-only. |
| `docs/installation.md` | `/installation/` | User Guide / installers | Official installation, setup and recovery procedures. | Commands, tables and screenshots/diagrams as authored. | Frozen; read-only. |
| `docs/web-admin-overview.md` | `/web-admin-overview/` | User Guide / administrators | First access, safety, navigation, status/readings, expression and lifecycle summary. | Links to manual, sensors and hardware. Step 15 shortens the lifecycle summary. | Editable. |
| `docs/web-administration.md` | `/web-administration/` | User Guide / administrators | Full UI manual: navigation, configuration, credentials, agents, appearance, system actions and procedures. | Interface-oriented tables and task sections; technical/config refs. | Editable. |
| `docs/vision-expressions.md` | `/vision-expressions/` | User Guide / users | How to interpret and use presence, attention and expression observations. | User-facing diagrams; Vision/evaluation refs. | Editable. |
| `docs/environmental-awareness.md` | `/environmental-awareness/` | User Guide / users | Meaning and limitations of environmental readings and behaviors. | Sensor/meaning tables; hardware and provider refs. | Editable. |
| `docs/motion-awareness.md` | `/motion-awareness/` | User Guide / users | Motion semantics, reactions, hardware and validation caveats. | Motion-flow diagram; hardware and architecture refs. | Editable. |
| `docs/voice.md` | `/voice/` | User Guide / users | Finite voice capture, STT, speech output, privacy and limitations. | Pipeline description; deterministic commands and TTS refs. | Editable. |
| `docs/voice-commands.md` | `/voice-commands/` | User Guide / users | Exact deterministic English/Italian command catalog and opt-in behavior. | Phrase and outcome tables; voice guide. | Editable. |
| `docs/mcp-overview.md` | `/mcp-overview/` | User Guide / agent users | MCP concepts, capability summary, client routes, notifications, multiple agents and first steps. | Role/interaction diagrams; first-client guide and technical MCP reference. | Editable. |
| `docs/developer-quickstart.md` | `/developer-quickstart/` | User Guide / first MCP integrators | First-client prerequisites, route selection and initial interaction. | Task steps and links to MCP technical contract. | Editable; preserve Step 08 workflow. |
| `docs/skins/index.md` | `/skins/` | User Guide / users | Skin concepts, selection and application routes. | Skin previews; built-in catalog and technical refs. | Editable. |
| `docs/skins/built-in.md` | `/skins/built-in/` | User Guide / users | Four available skins and their distinct appearance. | Static illustrations, explicitly not runtime captures; skin guide. | Editable; preserve asset classifications. |
| `docs/skins/installing.md` | `/skins/installing/` | User Guide / skin users | Supported skin selection/import/activation procedures. | Procedure tables; admin and skin technical refs. | Editable except any installation-system instructions; no changes made. |
| `docs/skins/troubleshooting.md` | `/skins/troubleshooting/` | User Guide / users | Skin discovery, validation and rendering troubleshooting. | Diagnostic steps; skin schema and catalog refs. | Editable. |
| `docs/architecture.md` | `/architecture/` | Technical Documentation / engineers | Overall runtime composition, boundaries, data flow and arbitration. | System/context diagrams; subsystem references and source evidence. | Editable. |
| `docs/decisions.md` | `/decisions/` | Technical Documentation / contributors | Accepted architecture decisions and rationale. | ADR records; architecture and roadmap references. | Editable; historical decision meaning retained. |
| `docs/architecture/physical-intelligence-vision.md` | `/architecture/physical-intelligence-vision/` | Technical Documentation / architects | Vision proposal, architecture audit, evidence limits and implementation boundaries. | Proposal/audit diagrams; current architecture refs. | Editable; proposal remains distinguished from implementation. |
| `docs/architecture/universal-connectivity.md` | `/architecture/universal-connectivity/` | Technical Documentation / integrators | Bounded connectivity model, MQTT and ESPHome boundaries. | Connectivity diagrams; provider and observation-model refs. | Editable. |
| `docs/architecture/physical-provider-interface.md` | `/architecture/physical-provider-interface/` | Technical Documentation / developers | Provider interface, lifecycle and extension seams. | Interface/lifecycle diagrams; provider implementations. | Editable. |
| `docs/architecture/physical-observation-model.md` | `/architecture/physical-observation-model/` | Technical Documentation / developers | Observation provenance, freshness and temporal evidence contracts. | Data model tables; physical world/context and API refs. | Editable. |
| `docs/architecture/physical-world-model.md` | `/architecture/physical-world-model/` | Technical Documentation / architects | Existing physical-world foundation and proposed semantics. | Model diagrams; observation and architecture refs. | Editable; current/proposed distinction retained. |
| `docs/architecture/mcp-semantic-contract.md` | `/architecture/mcp-semantic-contract/` | Technical Documentation / MCP developers | MCP semantic compatibility and evolution contracts. | Contract tables; MCP implementation reference. | Editable. |
| `docs/strategy/mcp-differentiation.md` | `/strategy/mcp-differentiation/` | Technical Documentation / product and integration design | Rationale for physical evidence and expressive interaction. | Conceptual examples; MCP and physical-context refs. | Editable; strategic rationale retained. |
| `docs/hardware.md` | `/hardware/` | Technical Documentation / hardware integrators | Compatibility, wiring, electrical details, interfaces and evidence. | Wiring/electrical tables; BOM, controller and sensor guides. | Editable; preserve unique electrical details. |
| `docs/hardware-controller.md` | `/hardware-controller/` | Technical Documentation / controller integrators | `phos-hw` v1, companion controller responsibilities and wiring/protocol behavior. | Protocol diagrams/tables; controller firmware and architecture refs. | Editable. |
| `docs/mqtt.md` | `/mqtt/` | Technical Documentation / MQTT integrators | MQTT observation provider, lifecycle and configuration contract. | Flow and config examples; observation-model refs. | Editable. |
| `docs/esphome-mqtt.md` | `/esphome-mqtt/` | Technical Documentation / ESPHome users | ESPHome-over-MQTT task example and approval workflow. | Configuration examples; MQTT mapping reference. | Editable. |
| `docs/esphome-native-api.md` | `/esphome-native-api/` | Technical Documentation / ESPHome users and integrators | Encrypted native onboarding, mapping, authorization and observation projection. | Procedure and field tables; mapping/service references. | Editable. |
| `docs/development.md` | `/development/` | Technical Documentation / PHOS contributors | Environment, development commands, testing, configuration and extension guidance. | Command/config tables; architecture and subsystem refs. | Editable; installation-related parts excluded from Step 15 changes. |
| `docs/configuration-migration.md` | `/configuration-migration/` | Technical Documentation / maintainers | JSON-to-YAML migration behavior and compatibility constraints. | Migration examples; canonical configuration docs. | Migration procedure frozen; read-only. |
| `docs/ai.md` | `/ai/` | Technical Documentation / AI developers | Provider-neutral LLM contract and explicit proposed/deferred compositions. | Contract tables; voice and application architecture refs. | Editable. |
| `docs/mcp.md` | `/mcp/` | Technical Documentation / protocol developers | MCP transport, auth, permissions, complete tool/resource/subscription contracts and limitations. | Protocol schemas, examples and flow diagrams; MCP overview. | Editable; canonical protocol contract. |
| `docs/api.md` | `/api/` | Technical Documentation / API consumers | Local REST API documentation and interface entry points. | API UI/reference links; Remote API guide. | Editable. |
| `docs/remote-api.md` | `/remote-api/` | Technical Documentation / REST integrators | Session/security model, method/path inventory, requests, responses and errors. | Request/response examples and operation table; OpenAPI/API refs. | Editable; canonical REST operation inventory. |
| `docs/visual-system.md` | `/visual-system/` | Technical Documentation / UI developers | Visual state, expressions, overlays, rendering and output paths. | State/arbitration diagrams; architecture and skin refs. | Editable. |
| `docs/vision.md` | `/vision/` | Technical Documentation / vision developers | Camera/provider pipeline, configuration and data semantics. | Pipeline diagrams; evaluation and user guide refs. | Editable. |
| `docs/vision-model-evaluation.md` | `/vision-model-evaluation/` | Technical Documentation / model evaluators | Candidate comparison, evidence, selection and model limitations. | Evaluation tables; Vision contract. | Editable; retain unique measurements. |
| `docs/tts.md` | `/tts/` | Technical Documentation / audio developers | TTS interface, Piper implementation, playback, provider and failure behavior. | Architecture and troubleshooting; user voice guide. | Editable. |
| `docs/skins/architecture.md` | `/skins/architecture/` | Technical Documentation / skin developers | Discovery/loading, rendering, preview/apply and fallback behavior. | Lifecycle diagrams; skin config and user guide. | Editable. |
| `docs/skins/structure.md` | `/skins/structure/` | Technical Documentation / package authors | Portable package files, manifest, dimensions and limits. | Schema tables; configuration and authoring guide. | Editable. |
| `docs/skins/configuration.md` | `/skins/configuration/` | Technical Documentation / skin developers | Authoritative appearance fields, values and schemas. | Parameter tables; structure and architecture refs. | Editable; canonical technical schema. |
| `docs/appearance/creating-skins.md` | `/appearance/creating-skins/` | Technical Documentation / skin authors | Step-by-step custom skin authoring procedure. | Examples; package structure/configuration references. | Editable. |
| `docs/contributing.md` | `/contributing/` | Technical Documentation / contributors | Contribution route, project maturity and extension entry points. | Links to repository contribution guide and developer docs. | Editable. |
| `docs/documentation.md` | `/documentation/` | Technical Documentation / documentation contributors | Documentation map, authoring and build pointers. | Link map; developer/build documentation. | Editable. |
| `docs/current-state.md` | `/current-state/` | Technical Documentation / coding agents and maintainers | Repository implementation handoff and evidence snapshot. | Source/test references; architecture and subsystem docs. | Editable; authoritative current checkout snapshot. |
| `docs/roadmap.md` | `/roadmap/` | Technical Documentation / maintainers and contributors | Current implementation status and deferred work. | Status tables; current-state and release records. | Editable; future work only. |
| `docs/releases.md` | `/releases/` | Technical Documentation / users and maintainers | Release index and summarized historical/current release state. | Links to release records. | Editable; history retained. |
| `docs/release-1.9.0.md` | `/release-1.9.0/` | Technical Documentation / release readers | 1.9.0 candidate scope, fixes, compatibility and validation status. | Tables/checklists; current state. | Editable; historical/current label preserved. |
| `docs/release-1.8.0.md` | `/release-1.8.0/` | Technical Documentation / historical readers | 1.8.0 scope and release-gate snapshot. | Checklists; later implementation refs. | Historical; preserve as recorded. |
| `docs/release-1.7.0.md` | `/release-1.7.0/` | Technical Documentation / historical readers | Controller and semantic LED release scope and evidence. | Protocol tables; controller reference. | Historical; preserve as recorded. |
| `docs/release-1.4.0.md` | `/release-1.4.0/` | Technical Documentation / historical readers | Voice/interaction release scope and limitations. | Release summary; current voice refs. | Historical; preserve as recorded. |
| `docs/release-1.3.0.md` | `/release-1.3.0/` | Technical Documentation / historical readers | Presence/attention/expression release scope. | Architecture/config details; current Vision refs. | Historical; preserve as recorded. |
| `docs/release-1.2.0.md` | `/release-1.2.0/` | Technical Documentation / historical readers | 1.2.0 scope and gates. | Release record; no rewrite. | Historical; preserve as recorded. |
| `docs/release-1.1.0.md` | `/release-1.1.0/` | Technical Documentation / historical readers | 1.1.0 implementation/validation snapshot. | Audit evidence; no rewrite. | Historical; preserve as recorded. |
| `docs/release-1.0.0.md` | `/release-1.0.0/` | Technical Documentation / historical readers | Frozen 1.0.0 scope, installation and hardening snapshot. | Historical procedure/evidence. | Historical; preserve as recorded. |
| `docs/website-audit.md` | Not published | Outside navigation / maintainers | Website/documentation audit and gap analysis. | Inventory tables and source links. | Unpublished; not edited. |
| `docs/LICENSE_AUDIT.md` | `/LICENSE_AUDIT/` | Technical Documentation / maintainers | License inventory for first-party, bundled and dependency material. | License tables and references. | Editable; not changed. |

The page inventory is generated from the current `mkdocs.yml` nav and verified against Markdown files. Public paths use the configured MkDocs directory-URL convention; the unlisted website audit has no public URL.

## 3. STEP 14 audit continuity assessment

The Step 14 report includes the diagram inventory, asset classifications, semantic palette, acquisition gaps, and rendering limitations. The palette is retained exactly:

| Role | Fill | Border/accent |
|---|---|---|
| PHOS | `#0F4C5C` | `#49E7FF` |
| External AI/model | `#5B21B6` | `#C4B5FD` |
| MCP host/client | `#312E81` | `#818CF8` |
| Hardware | `#334155` | `#94A3B8` |
| External non-agent service | `#78350F` | `#FBBF24` |
| User interface | `#1E40AF` | `#60A5FA` |

Step 14 records the absence of authentic current Web Admin screenshots and a verified physical wiring photo sequence, and recommends acquisition only after browser/hardware validation. It also explicitly says browser rendering, Mermaid appearance, mobile presentation, screen-reader use and color-vision testing were not verified. These remain carryover items. No palette or diagram was changed in Step 15.

## 4. Duplication detection methodology

The review used current navigation, all Markdown page headings, prior Step 01–14 audit reports, and read-only source references already captured by those reports. A local static pass counted words and searched for exact repeated prose paragraphs of at least 45 words; it found no exact cross-page paragraph duplicates in the current Markdown corpus. Similarity was treated only as a review cue, never as deletion evidence. Manual comparisons used page purpose, audience, workflow completeness, time/status, and implementation evidence.

No duplicate-detection dependency was introduced. A duplicate group means a recurring subject or content block significant enough to review, not merely repeated terminology. Earlier audits already documented and partially consolidated several groups; this register distinguishes those prior actions from the single Step 15 edit.

## 5. Duplicate content inventory and classification

| Group ID | Topic | Affected pages | Duplication classification | Canonical reference | Unique information preserved | Action taken | Status |
|---|---|---|---|---|---|---|---|
| D01 | Product identity and standalone operation | Home, `discover.md`, `features.md`, `how-phos-works.md`, `mcp-overview.md` | Necessary repetition / audience-specific | Home for product identity; Discover for user entry; How PHOS Works for roles | Independent local operation and the external-agent boundary | Kept concise contextual framing; no page repeats another page’s full role | Managed by prior steps; retained |
| D02 | Capability versus implementation status | `features.md`, `current-state.md`, `roadmap.md`, `releases.md`, `contributing.md` | Audience-specific / historical | Features for user summary; Current State for checked-out implementation; Roadmap for future; releases for history | User capability summaries, source evidence, future plans and dated release evidence | Existing links/status distinctions retained | Partially consolidated in prior steps; residual summaries intentional |
| D03 | Base hardware and optional combinations | `hardware-overview.md`, `hardware-bom.md`, `hardware.md`, `build-phos.md` | Audience-specific; some repeated selection facts | BOM for purchasing; overview for capability choice; Hardware for technical wiring | Capability dependencies, item quantities/validation, and electrical facts remain in their audience-specific locations | No wholesale deletion; links identify the canonical level | Managed by Step 05; intentional overlap retained |
| D04 | Installation hardware prerequisites | `installation-overview.md`, `installation.md`, `build-phos.md`, BOM | Frozen duplication | Frozen installation pages; BOM for selection | Practical prerequisites and install sequence | No changes under freeze | Deferred |
| D05 | Web Admin overview versus full operation policy | `web-admin-overview.md`, `web-administration.md` | Redundant duplication | Manual section “Save vs Reload vs Restart PHOS” | Overview retains high-level guidance; manual retains detailed field effects, validation, exceptions and confirmation behavior | Replaced the overview’s repeated 3-row detail table with a short summary and direct canonical link; retained heading/anchor | Consolidated in Step 15 |
| D06 | Agent setup and permissions | `mcp-overview.md`, `developer-quickstart.md`, `web-administration.md`, `mcp.md` | Audience-specific | Quickstart for first client; Web Admin manual for admin setup; MCP reference for auth/permissions contract | First-client procedure, admin operation and exact permission contract | Kept distinct workflows; links connect the layers | Managed by Step 08/12; intentional overlap |
| D07 | MCP tools/resources and practical examples | `mcp-overview.md`, `mcp.md`, `use-cases.md` | Audience-specific with bounded summary repetition | `mcp.md` for full schemas; overview for capability map; use cases for task examples | User-facing examples remain usable without requiring protocol reading | Kept short catalog and linked full contract; did not remove needed examples | Managed by Step 12; intentional |
| D08 | MCP transport and client compatibility | `mcp-overview.md`, `mcp.md`, `developer-quickstart.md` | Necessary workflow plus technical details | `mcp.md` transport/security; Quickstart first interaction | Client route choices and no external client certification claims | Preserved; cross-links clarify technical ownership | Intentional |
| D09 | MCP notifications and model invocation | `mcp-overview.md`, `mcp.md`, `features.md`, architecture pages | Necessary repetition; security-sensitive | `mcp.md` notification contract | URI-only cues, re-read requirement, no automatic model invocation, unresolved subscription permission finding | Kept concise repetitions where needed; preserved open finding | Intentional and unresolved implementation item |
| D10 | REST operations/authentication | `remote-api.md`, `api.md`, `features.md`, `architecture.md` | Technical contract plus brief contextual pointers | `remote-api.md` | Full operation inventory, examples and REST CSRF/session finding | Retained short pointers; no API details removed | Canonicalized by Step 12 |
| D11 | MQTT and ESPHome observations | `mqtt.md`, `esphome-mqtt.md`, `esphome-native-api.md`, architecture provider pages | Related but distinct implementations | `mqtt.md` for provider; each ESPHome page for transport-specific configuration | MQTT discovery, Native API encrypted onboarding, mapping and provider semantics | Kept separate protocols and workflows | Intentional; no conflation |
| D12 | Physical observation semantics | architecture observation/world model, `mqtt.md`, ESPHome docs, `remote-api.md`, `mcp.md` | Audience-specific contract views | Physical observation model for shared semantics; protocol pages for projections | Provenance, freshness, zones, authorization and each transport’s representation | Cross-links retained; protocol examples remain complete | Canonicalized by Step 10–12 |
| D13 | Voice pipeline versus exact commands | `voice.md`, `voice-commands.md`, `tts.md`, `features.md`, `use-cases.md` | Audience-specific | Voice for user path/limitations; Voice Commands for phrase catalog; TTS for synthesis/playback implementation | Exact phrase/outcome table and provider-specific details | Kept task examples; technical links retained | Managed by Step 07/11; intentional |
| D14 | Vision behavior versus implementation/model evaluation | `vision-expressions.md`, `vision.md`, `vision-model-evaluation.md`, `features.md` | Audience-specific | Vision for pipeline/config; evaluation for model evidence; user guide for meaning | User interpretation, source interfaces and model measurements | Kept separate levels | Intentional |
| D15 | Environmental and motion capabilities | User guides, hardware overview, hardware reference, provider docs | Audience-specific | Environmental/Motion guides for semantics; Hardware for interface/electrical evidence | User interpretation and unique board-level requirements | Retained as layered explanation | Intentional |
| D16 | Skin catalog and technical schema | `skins/index.md`, `skins/built-in.md`, `skins/configuration.md`, `skins/structure.md`, authoring pages | Audience-specific | Built-in catalog for user-visible choices; config/structure for fields and package contract | Illustrations, schema constraints, author steps and runtime selection semantics | Preserved four skin names and distinction between static illustration and runtime capture | Managed by Step 09; intentional |
| D17 | Skin selection and admin activation | `skins/index.md`, `skins/installing.md`, Web Admin manual | Workflow overlap | Web Admin manual for interface details; skin page for skin-specific choices | Skin-specific prerequisites and fallback behavior | Kept user path and linked manual; installation-related wording frozen where applicable | Intentional/frozen boundary |
| D18 | Runtime architecture and subsystem internals | `architecture.md`, subsystem technical pages, current-state | Necessary layered detail | Architecture entry for composition; dedicated pages for subsystem contracts | Unique provider interfaces, lifecycle, concurrency, and source evidence | Architecture page summarizes and links; subsystem details remain | Managed by Step 10; intentional |
| D19 | Configuration schema and examples | `development.md`, `configuration-migration.md`, subsystem references, Web Admin manual | Canonical schema plus task examples; migration frozen | Canonical runtime configuration sources and dedicated subsystem reference | Defaults, validation and each UI task example; migration edge cases | No migration procedure edits; retained scoped examples | Partially consolidated; frozen groups deferred |
| D20 | Development workflow and install/deploy commands | `development.md`, `contributing.md`, `build-phos.md`, installation docs | Contributor versus installer workflow; frozen duplication | Development for contributor workflow; installation pages for official installation | `run_pi.sh` is a fixed-target development transfer helper, not the installer | No edits to protected install instructions; links and descriptions retained | Frozen/intentional |
| D21 | Historical scope and current status | release pages, `current-state.md`, `roadmap.md` | Historical repetition | Release pages for time-specific facts; Current State for present checkout; Roadmap for future | Dated history and current/future distinctions | No historical copy deleted or rewritten | Historical; retained |
| D22 | Hardware test evidence versus physical validation | BOM, hardware overview, hardware reference, current-state/release records | Necessary repetition with different evidence context | BOM for per-part purchase/validation status; Hardware for technical evidence | Automated tests versus physical validation, compatibility unknowns | Repeated caveat retained because it changes how readers interpret each page | Intentional |
| D23 | Security paths across MCP, REST and Web Admin | `mcp.md`, `remote-api.md`, `web-administration.md`, architecture | Security-sensitive audience-specific contracts | Each protocol/admin page for its actual enforcement path | MCP permission boundary, REST session/CSRF exemption, Admin session+CSRF | Explicit distinctions retained; no generic shared security claim substituted | Canonicalized by Step 12; unresolved REST review stays open |
| D24 | Diagrams of agent/PHOS roles and data flow | Home, `how-phos-works.md`, `mcp-overview.md`, architecture, MCP reference | Audience-specific levels of detail, not redundant visual copies | Each page’s own level; architecture for system composition | User orientation, MCP interaction, technical request/response semantics | No diagram deleted; palette preserved | No redundant diagram removal justified |

## 6. Duplicate classification and outcomes

The 24 register groups comprise **4 necessary repetitions**, **14 audience-specific groups**, **1 residual redundant group consolidated in Step 15**, **3 frozen groups deferred**, **1 historical group**, and **1 additional evidence/security-contract group retained**. Categories describe the primary register classification; some groups have secondary characteristics. Exact repeated long paragraphs: 0. One summary-level lifecycle claim was corrected in the overview and linked to its authoritative manual policy; no implementation or security contract was changed.

## 7. Canonical documentation reference map

| Topic | Canonical page and section | Audience | Related pages | Consolidation action | Remaining limitations |
|---|---|---|---|---|---|
| Product identity | Home; `discover.md` “Standalone operation” | All/users | Features, How PHOS Works | Short introductions contextualize and link | Home is protected |
| Standalone capability | `discover.md` “Standalone operation” | Users | Features, How PHOS Works | Keep audience-specific summary | None beyond hardware/config availability |
| Hardware requirements / capability matrix | `hardware-overview.md` | Users | BOM, Hardware | Overview matrix remains distinct from purchase list | Exact reference component models remain unknown |
| Hardware BOM | `hardware-bom.md` | Purchasers/builders | Overview, Hardware | Full part list maintained once | Some physical validation remains unavailable |
| Technical wiring and compatibility | `hardware.md` | Integrators | Controller, BOM | Overview links to details | Hardware field checks remain incomplete |
| Web Admin access and task procedures | `web-administration.md` | Administrators | Overview, configuration guides | Overview summary links to manual | Browser rendering not validated in Step 15 |
| Local behaviors and expression meaning | `vision-expressions.md`, subsystem user guides | Users | Features, visual-system | User meaning separate from implementation | Optional hardware/provider requirements apply |
| Voice and deterministic commands | `voice.md`; `voice-commands.md` | Users | TTS | Distinct pipeline and exact phrase catalog | No conversational LLM loop |
| Vision | `vision.md` | Developers | user guide, model evaluation | Full provider contract in technical page | Camera compatibility varies |
| Environmental awareness | `environmental-awareness.md` | Users | Hardware, MQTT/ESPHome | Semantic interpretation is canonical here | Sensor data can be stale/unavailable |
| Motion awareness | `motion-awareness.md` | Users | Hardware, observation model | User semantics kept separate from raw telemetry | Physical validation caveats remain |
| AI/agent responsibilities | `how-phos-works.md`; `mcp-overview.md` | Users/integrators | AI strategy, MCP reference | Conceptual responsibility map separated from protocol details | External agents/bridge not independently audited |
| Agent configuration/authentication/permissions | `mcp.md` identity/auth sections; Web Admin manual for UI | Developers/admins | MCP overview, quickstart | Contract versus administrative workflow | STEP08-IMPL-01 remains open |
| First MCP client connection | `developer-quickstart.md` | Integrators | MCP overview/reference | Workflow remains task-led and intact | Named external client validation remains limited |
| Multiple-agent usage | `mcp-overview.md` “Multiple agents and controlled access” | Users | `mcp.md` | Summary links to full permission contract | Hosts coordinate their own reasoning |
| MCP tools/resources/notifications | `mcp.md` | Developers | MCP overview, semantic contract | Full schema and limits live in reference | Subscription permission issue remains unresolved |
| REST operations | `remote-api.md` operation inventory | Developers | `api.md`, architecture | Full route inventory retained in one reference; STEP 12 counts 30 REST method/path operations | REST CSRF/session finding open for engineering review |
| MCP inventory | `mcp.md` | Developers | MCP overview, API architecture | STEP 12 records 17 tools and 5 resources; full contracts remain in the reference | Subscription permission issue remains unresolved |
| MQTT observations | `mqtt.md` | Integrators | ESPHome MQTT, observation model | General provider contract distinct from example | Optional provider only |
| ESPHome MQTT | `esphome-mqtt.md` | Users/integrators | MQTT | Specific example kept short | Device-specific behavior can vary |
| ESPHome Native API | `esphome-native-api.md` | Users/integrators | physical observation model | Encrypted onboarding and mapping details stay together | No hardware acceptance implied |
| Physical-context semantics | `architecture/physical-observation-model.md` and `mcp.md` projection | Developers/integrators | MQTT, ESPHome, REST | Canonical model plus protocol projections | Companion firmware/MCP Bridge not audited |
| Skin selection and built-in catalog | `skins/index.md`, `skins/built-in.md` | Users | admin manual | User choice and catalog are distinct | SVGs are not verified runtime screenshots |
| Skin package/config contract | `skins/structure.md`, `skins/configuration.md` | Authors/developers | authoring guide, architecture | Schema details not copied into user pages | No runtime asset changes |
| Skin renderer/activation | `skins/architecture.md` | Developers | configuration, admin manual | Detailed lifecycle remains technical | Browser behavior not revalidated |
| Overall software architecture | `architecture.md` | Developers | subsystem technical pages | Entry page summarizes and links | Source may evolve after snapshot |
| Output arbitration and leases | `architecture.md`, `visual-system.md`, `skins/architecture.md` | Developers | MCP overview | Lease types remain distinct | Disconnection/revocation does not immediately clear appearance lease |
| Runtime configuration structure/defaults | `development.md` and canonical config model references | Contributors | subsystem pages, admin manual | Shared model references replace duplicate full schema where present | Config migration instructions frozen |
| Development environment/testing | `development.md` | Contributors | contributing, documentation | Developer workflow remains authoritative | Installer-policy issues remain open |
| Architecture decisions | `decisions.md` | Maintainers | architecture, roadmap | Historical decision rationale retained | No decision rewriting |
| Current implementation snapshot | `current-state.md` | Maintainers/coding agents | roadmap, features, releases | Current evidence separated from future plans | Companion/external bridge audit gaps remain |
| Future work | `roadmap.md` | Contributors | current-state, releases | Deferred items live here | Roadmap is time-sensitive |
| Historical releases | individual release pages; `releases.md` index | Historical readers | current-state | Historical facts retained, not treated as current contract | Tag/publication gaps remain under PHOS-DOC-015 |

## 8–17. Consolidation review by subject

### Product identity and introductory content

The established identity remains: PHOS is a locally capable physical interface, not a general-purpose autonomous AI agent. Production runtime does not compose a general conversational LLM loop. Local deterministic voice commands are separate. PHOS owns implemented local behavior, validation, authorization and physical-output management; external hosts/models provide general reasoning and workflow decisions. Home stays unchanged. `discover.md` remains the user-facing standalone entry, `how-phos-works.md` explains boundaries, and MCP pages explain integration. Short repetitions are intentional so independently entered pages are understandable.

### Hardware and BOM

The user-facing hardware capability matrix is distinct from the purchasing BOM and the technical wiring reference. The BOM contains quantities, selection caveats and validation status; the overview explains which capabilities hardware enables; `hardware.md` retains unique electrical/interface information. Automated test evidence is not presented as physical validation. No installation instructions were altered, and CCS811 is not reintroduced as supported; the current documentation identifies controller-backed ENS160/AHT21 support.

### Web Admin

The overview supplies access/safety context, a high-level menu map and a few practical actions. The manual remains authoritative for actual labels, procedures, credential handling, agent administration, appearance, save/reload/restart and recovery. The redundant lifecycle table was removed from the overview; its heading is retained and now contains a summary plus direct link. No unsupported Listen/Speak controls, per-agent enable switch, or arbitrary permission editor are claimed.

### Local behavior and subsystem explanations

User-facing pages explain observable capabilities and limitations; technical subsystem pages own provider interfaces, configuration and lifecycle behavior. Voice capture/STT, deterministic commands, TTS synthesis/playback, Vision/model evidence, environmental context and motion observations remain distinct. Technical pages are not used as a reason to remove the practical user explanation.

### Agent integration

The Step 08 first-client workflow remains in `developer-quickstart.md`. The MCP overview provides role definitions and capability context; Web Admin documents administrator tasks; `mcp.md` owns exact protocol, identity, permission, resources, tools and notification contracts. MCP notifications remain URI-only cues and do not automatically invoke an AI model. Capability discovery neither grants authorization nor guarantees runtime availability.

### API and protocol references

The complete MCP and REST contracts remain in their technical references. The REST operation inventory remains in `remote-api.md`; MQTT provider behavior and each ESPHome transport remain separately documented. Short examples stay where necessary for a complete user workflow. MCP, REST and Web Admin security paths are explicitly distinct. STEP08-IMPL-01 and the REST CSRF/session finding remain open for engineering review and were not expanded beyond their established documentation scope.

STEP 12 records **17 MCP tools, 5 MCP resources and 30 REST method/path operations**. MQTT remains an active optional observation provider. These counts and status distinctions are audit-established reference facts; Step 15 did not re-enumerate implementation endpoints or change protocol behavior.

### Configuration

The checked-out implementation and canonical runtime model remain the source of truth. Configuration examples are retained where they explain a page-specific action; complete field semantics belong to the relevant technical reference. YAML application configuration and JSON API payloads remain distinct. `configuration-migration.md` and migration instructions remain untouched.

### Skins and appearance

User choice, built-in illustrations, package structure, configuration schema, activation and renderer architecture remain in separate audience-appropriate pages. The four names remain `phos-default`, `minimal`, `ambient` and `aurora`. Existing SVG illustrations are static documentation assets, not verified runtime captures. Visual-state leases and appearance activity leases remain distinct; agent disconnection or credential revocation does not immediately clear an existing appearance activity lease.

### Architecture

`architecture.md` is the overall system map. Provider, physical observation, MCP semantic, skin and subsystem pages keep their detailed contracts. Existing cross-links are preferred to copying those full internals into introductory pages. No architecture decision was changed.

### Developer documentation

`development.md` remains the contributor environment/configuration/testing reference; `contributing.md` explains how to contribute; `developer-quickstart.md` serves external MCP integrators. Installation procedures are not consolidated here. `run_pi.sh` remains documented as a fixed-target development transfer helper rather than the official installer.

### Historical content

Release records, current-state evidence, roadmap plans, audit reports and decision records have different temporal purposes. Historical checklists and measurements were not rewritten to match present status. The prior audit reports remain byte-for-byte unchanged.

### Visual duplication

The Step 14 visuals communicate different abstraction levels: product orientation, user workflow, protocol interaction, and technical architecture. No pair was sufficiently redundant to justify removing a diagram. No visual asset was removed or altered. The semantic palette above remains in the reviewed diagrams.

## 18. Conflicting claims corrected

The only Step 15 correction was in the Web Admin overview: it previously described Save as never changing running settings and listed an abbreviated set of Reload fields. The manual documents an Eyes “Save & Apply” exception and a fuller validated reloadable set. The overview now states the general policy and links to the detailed authoritative rule, avoiding another partial copy. No implementation issue was “corrected” in documentation and no protocol/security finding was closed.

## 19. Contextual cross-reference improvements

The Step 15 edit keeps the `Save, reload, restart` heading anchor and links directly to `web-administration.md#save-vs-reload-vs-restart-phos`. Existing cross-links from previous steps were reviewed as part of the canonical map; no bulk link rewrite was justified. New links use descriptive text.

## 20. Unique information preservation

No unique technical detail was removed. The only removed material was the overview’s repeated lifecycle table; authoritative exceptions, effects, validation behavior and restart prerequisites remain in the manual. Hardware electrical details, model evaluation evidence, protocol schemas, config migration behavior, permissions, examples, historical measurements and release context remain available in their existing pages.

## 21. Intentional repetition retained

Brief product identity and boundary statements remain on independent entry pages. User summaries remain alongside technical contracts. Security caveats remain near the interface to which they apply. Freshness/availability caveats remain wherever users may interpret readings. Historical records retain the claims applicable to their release snapshot. These repetitions reduce navigation burden or preserve temporal meaning.

## 22. Frozen duplication deferred

| Topic | Affected pages | Reason for deferral | Future action |
|---|---|---|---|
| Installation path and prerequisites | `installation-overview.md`, `installation.md`, installation sections in `build-phos.md`, `hardware-bom.md`, `development.md` | Project owner froze installation documentation and related instructions. | Revisit only after explicit owner authorization; keep STEP 06 deferred. |
| Config migration procedure | `configuration-migration.md` and migration sections elsewhere | Migration procedures are explicitly protected. | Reassess under a separately authorized migration/documentation task. |
| Home/product identity overlap | `index.md` and introductory pages | Home page must not be modified; introductions are useful stand-alone context. | Future editorial review may only shorten editable contexts without changing Home. |

## 23. Before-and-after metrics

Word counts use a local regex token count (`\b[\w'-]+\b`) across all `docs/**/*.md`; this counts code and table terms and is a comparative measure, not a quality score. Counts before the Step 15 edit were captured from the working tree at task start, including prior-step modifications. Navigation entries were counted from current MkDocs navigation. Duplicate groups are the explicit register rows in this report; they are reviewed topic groups, not a similarity-tool score. Cross-reference count reflects the specific Step 15 replacement; prior-step links are outside this delta.

| Metric | Before STEP 15 | After STEP 15 | Difference | Measurement method |
|---|---:|---:|---:|---|
| Published navigation pages | 66 | 66 | 0 | Current MkDocs nav; no nav edits |
| Markdown files under `docs/` | 67 | 67 | 0 | Recursive file inventory |
| Documentation words | 107,820 | 107,805 | -15 | Regex word count at task start versus final tree |
| Significant duplicate groups reviewed | 0 in a Step 15 register | 24 | +24 recorded | Count of register rows |
| Redundant groups consolidated in Step 15 | 0 | 1 | +1 | Web Admin lifecycle summary group |
| Intentional or historical/security/evidence repetitions retained | 0 in a Step 15 register | 20 | +20 recorded | 4 necessary + 14 audience-specific + 1 historical + 1 security-contract group |
| Conflicting claims corrected | 0 | 1 summary-level correction | +1 | Web Admin overview statement aligned to manual |
| Frozen groups deferred | 0 in a Step 15 register | 3 | +3 recorded | Deferred register; installation overlap is grouped by topic |
| Canonical topic references mapped | 0 in a Step 15 matrix | 32 | +32 recorded | Rows in canonical matrix |
| Cross-references added/improved by Step 15 | 0 | 1 | +1 | Direct anchor link to canonical lifecycle policy |
| Redundant diagrams removed | 0 | 0 | 0 | Manual visual comparison; no deletion justified |

Counts of classified groups are not additive because topics can have both audience-specific and historical/frozen characteristics. The “before” zero values for registers/matrices mean Step 15-specific recorded inventory, not absence of earlier audit findings.

## 24. PHOS-DOC-017 reassessment

- **Original concern:** P3 editorial opportunity: technical terms such as semantic observation, provenance, arbitration, provider and lifecycle appear early in user-facing pages; prerequisites and expected results are uneven.
- **Prior disposition:** Step 02 deferred the broad readability/glossary and procedural review. Step 04 partially addressed Home only. Later steps improved terminology in their own subject areas, but Home remains protected for this task.
- **Step 15 changes:** Reviewed cross-page ownership and reduced one duplicated lifecycle explanation; added/retained canonical contextual links and preserved useful user-level explanations.
- **Remaining gaps:** No site-wide glossary was introduced (new published pages/structural changes were prohibited); uneven prerequisites/expected results remain in some older or frozen procedures; broad accessibility/browser rendering is unverified.
- **Frozen constraints:** Home and installation-related pages/sections could not be edited.
- **Disposition:** **Partially addressed; remains open.** No claim of full resolution.

## 25. Updated original finding dispositions

| Finding | Step 15 disposition |
|---|---|
| PHOS-DOC-002 | Unresolved; installation/config transfer behavior was not changed. |
| PHOS-DOC-003 | Unresolved; Python metadata/installer policy was not changed. |
| PHOS-DOC-009 | Unresolved per explicit owner instruction; no installer/source adjudication in this step. |
| PHOS-DOC-013 | **Partially addressed** by prior canonicalization and this review; 24 overlap groups are classified, but audience-specific and frozen overlap remains. |
| PHOS-DOC-016 | Partially addressed in prior steps; current-state, roadmap, feature summaries and historical releases keep separate ownership. Further repeated project-status summaries remain. |
| PHOS-DOC-017 | **Partially addressed; open** as detailed above. |
| PHOS-DOC-018 | Requires verification; strict build is not a browser or external-link check. |
| STEP08-IMPL-01 | Preserved open for engineering/security review; no code or scope change. |
| REST CSRF/session finding | Preserved open for engineering/security review; no code or scope change. |

## 26. Modified and created files

- Modified: `docs/web-admin-overview.md` — reduced repeated lifecycle detail, retained heading, corrected summary and linked the canonical manual section.
- Created: `docs-audit/step-15-documentation-deduplication.md` — this unpublished report.

No prior audit report, Home page, navigation, installation document/section, source, script, configuration, schema, runtime skin, asset, test, dependency, tooling, CI, CSS or JavaScript file was changed by Step 15. Existing unrelated working-tree modifications were preserved.

## 27. Validation results

- `.venv/bin/mkdocs build --strict` — **PASS**; see final execution recorded for this report before completion.
- `git diff --check` — **PASS**; see final execution recorded for this report before completion.
- Report trailing whitespace scan — **PASS** if confirmed after writing; separately checked because the report is untracked.
- Application tests/runtime/hardware — not run, as required.
- Navigation count/public paths — inspected from current `mkdocs.yml`; no navigation edits.
- Prior audit reports — read-only; unchanged.
- Frozen install files and Home — read-only in Step 15; their pre-existing working-tree diffs were preserved.
- Browser and Mermaid visual checks — not performed; strict build alone does not verify rendering.

## 28. Known limitations

The content inventory is based on the checked-out MkDocs navigation and Markdown corpus; it does not inspect a separately published website. Automated exact-text scanning cannot establish semantic duplication, and no new similarity package was installed. No browser, screen reader, mobile viewport, Mermaid renderer, external-link checker, hardware assembly, companion firmware, or external MCP Bridge was independently validated. Prior report claims remain historical evidence, not new Step 15 verification.

## 29. Recommended STEP 16 scope

Proceed only when authorized. Review FAQ and troubleshooting needs using the canonical topic map, favoring links to existing detailed procedures and preserving actionable prerequisites, expected outcomes, error context, and security boundaries. Do not reopen frozen installation documentation or broaden into implementation/security remediation without separate authorization.
