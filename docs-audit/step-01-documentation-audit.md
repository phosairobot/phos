# PHOS Documentation Audit — STEP 01

**Audit date:** 2026-12-03  
**Repository:** `phosairobot/phos` checkout, branch `refactor/review-documentation`  
**Scope:** source-of-truth review of repository documentation, implementation, configuration, scripts, tests and available validation evidence. This report is intentionally outside `docs/`, so it is not published by MkDocs.

## 1. Executive summary

The repository has a broad, mostly well-linked English documentation set and a strict MkDocs build currently succeeds. Recent documentation clearly states the system boundary: PHOS provides local physical context, validation, authorization and bounded output; an external host owns general reasoning and workflow orchestration. The ESPHome Native API guide and configuration migration guide are also substantially aligned with the current implementation.

The source audit found two potentially installation-blocking contradictions: the development guide describes a materially incomplete configuration schema, and `run_pi.sh` can skip seeding the YAML configuration when a legacy JSON file exists even though runtime configuration accepts YAML only and systemd explicitly starts with YAML. Other confirmed issues concern version/tag ambiguity, declared Python support versus optional dependency markers and installer checks, optional-camera onboarding, a stale Home Assistant implementation claim, and site-specific deployment identifiers in tracked text. The audit identifies **18 findings**: P0 2, P1 7, P2 6, P3 3.

No application, firmware, configuration, published documentation, test, build workflow or navigation file was changed. The only task output is this audit report. Step 02 is proposed below but has not been started.

## 2. Repository and version baseline

| Item | Observed state | Evidence / qualification |
|---|---|---|
| Branch and HEAD | `refactor/review-documentation`, `676620741574edefab0e8b73088e8b04c8e285ff` (`Align documentation`) | HEAD is 23 commits after the latest reachable version tag. |
| Latest available tag | `1.9.1` | `git describe --tags --abbrev=0 HEAD`; tag points to `346a66d79b8c7fdbe803cdd7b70cbbd5866b958f`. |
| Python package version | `1.9.0` | `src/robot/__init__.py`; `pyproject.toml` derives package version from this value. |
| Release documentation | `docs/releases.md` presents 1.9.0 as current and HEAD as untagged | Correct for this untagged checkout, but the existence of a reachable `1.9.1` tag and source still reporting 1.9.0 leave tag/version/release intent unresolved. |
| REST API | `/api/v1`; OpenAPI 3.1 document | `src/robot/web/api.py`, `docs/api.md`, `docs/api/openapi.yaml`. API document version is separately recorded as 1.9.0. |
| MCP | MCP protocol revision `2026-07-28`; Streamable HTTP implementation | `docs/mcp.md`, MCP server and tests. This is a protocol revision, not the PHOS package version. |
| Hardware controller protocol | `phos-hw` JSON Lines protocol v1 | `src/robot/hardware/controller_protocol.py`, `docs/hardware-controller.md`; JSON here is a wire protocol and is not obsolete PHOS configuration. |
| Vendor API version | Cartesia TTS API date `2026-08-14` | `src/robot/voice/tts.py`; distinct from PHOS and MCP version schemes. |
| Runtime configuration | Canonical YAML at `config/phos.yaml`, validated by `RuntimeConfig` | `src/robot/config.py`, `docs/configuration-migration.md`; JSON runtime configuration is rejected. The YAML has 23 top-level sections. |
| Python support metadata | `pyproject.toml` says `>=3.9`; MCP/ESPHome optional dependency markers require `>=3.11` | CI and installation guidance use Python 3.11+. Installer smoke-check imports optional ESPHome libraries unconditionally. Actual support on 3.9/3.10 therefore needs an explicit policy and executable matrix. |
| Hardware baseline | Raspberry Pi 3, 5-inch 800×600 display, microphone; camera and face tracking are documented operational | Root `AGENTS.md`, `docs/hardware.md`; exact supported parts and physical evidence are limited. Do not treat repository tests as hardware validation. |
| Firmware | `phos-esp32` is a companion repository, not a local tracked firmware tree | `docs/hardware-controller.md`, `docs/esphome-native-api.md`; this audit did not inspect the external repository. |

### Repository structure inspected

The main implementation is under `src/robot/`: `core`, `hardware`, `ui`, `vision`, `voice`, `ai`, `interaction`, `services`, `web`, and `mcp`. Other relevant roots are `config/`, `deploy/`, `scripts/`, `tests/`, `phos-protocol-test/`, `docs/`, and root-level README/security/contribution files. Runtime entry point is `robot.main`; Web Admin and REST adapters are under `src/robot/web`; MCP server is under `src/robot/mcp`. `run_pi.sh` transfers to a site-specific Pi destination. `deploy/phos.service` runs the checkout's virtualenv and explicitly selects `config/phos.yaml`.

The test tree contains 65 top-level `test_*.py` modules. Relevant areas include config/migration, release/OpenAPI/REST, Web Admin, MCP and permissions, voice/TTS, vision, physical context, controller protocol and ESPHome. CI uses Python 3.11 and has broader validation scripts; this audit did not run the Python regression suite.

## 3. Documentation inventory

MkDocs currently exposes **66 Markdown pages**. Its top-level navigation has Home, User & Maker Guide, Developer & Architecture, Roadmap and Releases; therefore the desired exactly-two-section structure has not yet been applied. `docs/assets/ASSETS.md` is explicitly excluded from the site and is the only Markdown document found under `docs/` that is not in the navigation. Root `README.md` is a separate repository landing page, not an MkDocs page. Actions below are recommendations only.

Audience abbreviations: **U** user/maker; **T** developer/integrator; **B** both. `U` and `T` in the nav column mean the current User & Maker or Developer & Architecture sections; `R` means Roadmap/Releases; `Home` is standalone. “Related / audit note” combines overlap, notable gap and visual inventory where applicable.

| Path | Title | Current nav | Purpose / audience | Related / audit note; proposed action |
|---|---|---|---|---|
| `docs/LICENSE_AUDIT.md` | License audit inventory | T | License provenance / maintainers | Compliance inventory; link from contributor guidance. **KEEP** |
| `docs/ai.md` | AI and LLM Strategy | T | Provider abstraction and proposed model strategy / T | HA tools described as exposed although HA is deferred and not found in runtime. **UPDATE** |
| `docs/api.md` | Local REST API | T | REST contract / T | Overlaps `remote-api.md`; make this canonical API contract and link from user guide. **KEEP** |
| `docs/appearance/creating-skins.md` | Creating a Custom Skin | U | Skin authoring / U,T | Overlaps skin structure/configuration pages; preserve tutorial role. **KEEP** |
| `docs/architecture.md` | PHOS Architecture | T | Runtime and subsystem architecture / T | 18 Mermaid blocks; long and broad, candidates for linking to focused references. **SPLIT** |
| `docs/architecture/mcp-semantic-contract.md` | MCP semantic contract and compatibility strategy | T | Semantic compatibility proposal / T | Distinguish accepted/current contract from proposal status. **UPDATE** |
| `docs/architecture/physical-intelligence-vision.md` | Physical intelligence vision and architecture audit | T | Historical vision/audit / T | Explicitly historical; links to implemented physical context docs. **KEEP** |
| `docs/architecture/physical-observation-model.md` | Physical observations, provenance and temporal evidence | T | Observation design / T | Relates to world model, provider and MCP; confirm proposal/current labels remain clear. **KEEP** |
| `docs/architecture/physical-provider-interface.md` | Physical provider interface and lifecycle | T | Provider design / T | Relates to observation model and ESPHome; label design versus implementation. **UPDATE** |
| `docs/architecture/physical-world-model.md` | Physical world model and semantic evidence | T | Semantic evidence design / T | Relates to observations and MCP; Mermaid diagram. **KEEP** |
| `docs/architecture/universal-connectivity.md` | Universal connectivity within a bounded scope | T | Bounded integration vision / T | Proposal rather than a shipped universal connectivity feature. **UPDATE** |
| `docs/build-phos.md` | Build PHOS | U | Physical build overview / U | Overlaps BOM/hardware; centralize component detail in BOM. **UPDATE** |
| `docs/configuration-migration.md` | JSON to YAML configuration migration | T | Migration and formats / B,T | Correctly distinguishes runtime YAML from JSON protocols; retain as canonical migration page. **KEEP** |
| `docs/contributing.md` | Contributing and project status | T | Contribution entry and status / T | Status overlaps roadmap/current state/releases. **UPDATE** |
| `docs/current-state.md` | PHOS Current State | T | Implementation handoff / T | Status overlaps roadmap/releases; this is the best detailed current snapshot. **KEEP** |
| `docs/decisions.md` | Architecture Decisions | T | Accepted decisions / T | Canonical decision record; link rather than repeat. **KEEP** |
| `docs/developer-quickstart.md` | Developer quickstart | U | First MCP client connection / B,T | Shares endpoint/auth/client details with MCP pages; preserve short runnable path. **UPDATE** |
| `docs/development.md` | Development Guide | T | Config schema and tests / T | “Eight required sections” and no voice settings contradict YAML; P0. **UPDATE** |
| `docs/discover.md` | Discover PHOS | U | Product identity and boundary / U | Overlaps README/index/how-it-works; keep concise introductory summary. **KEEP** |
| `docs/documentation.md` | Documentation | T | Writing/build guidance / T | Relates to MkDocs and links; include Mermaid rendering and local checks. **UPDATE** |
| `docs/environmental-awareness.md` | Environmental awareness | U | Sensor interpretation / U | Relates to hardware/physical context; identify supported hardware and freshness. **KEEP** |
| `docs/esphome-mqtt.md` | ESPHome temperature over MQTT | U,T | Legacy/integration MQTT route / B | Overlaps MQTT and Native API docs; clarify route distinctions. **UPDATE** |
| `docs/esphome-native-api.md` | ESPHome Native API | T | Current ESPHome configuration and observations / T | Recent and detailed; retain canonical Native API reference. **KEEP** |
| `docs/features.md` | Features | U | Capabilities and status / U | Canonical user-facing implemented/deferred summary; reconcile `ai.md`. **UPDATE** |
| `docs/hardware-bom.md` | Hardware Bill of Materials (BOM) | U | Parts and wiring list / U | Overlaps hardware/build; Mermaid wiring map but little photo evidence. **UPDATE** |
| `docs/hardware-controller.md` | External hardware controllers — phos-hw v1 | T | Controller JSONL protocol / T | Wire JSONL is valid; distinguish from YAML runtime config. **KEEP** |
| `docs/hardware-overview.md` | Hardware & sensors | U | User hardware summary / U | Overlaps hardware/BOM; summarize and point to canonical details. **UPDATE** |
| `docs/hardware.md` | Hardware | U | Hardware compatibility and sensor detail / B | Overlaps BOM/controller/sensors; make part compatibility and pinout sources explicit. **UPDATE** |
| `docs/how-phos-works.md` | How PHOS works | U | System behavior and agent boundary / U | Overlaps architecture/intro but useful nontechnical overview. **KEEP** |
| `docs/index.md` | Bringing AI agents into the physical world | Home | Public site landing / U | Logo and two external video embeds; overlaps README/product intro. **UPDATE** |
| `docs/installation-overview.md` | Installation | U | Short install overview / U | Overlaps installation procedure; keep short and link canonical guide. **KEEP** |
| `docs/installation.md` | PHOS installation on Raspberry Pi | U | End-to-end install/setup / U | Detailed but camera check appears before minimum start path; no backup/restore or update procedure. **UPDATE** |
| `docs/mcp-overview.md` | MCP — Eyes, voice and senses for AI agents | U | MCP integration overview / U,T | Five Mermaid blocks; overlap with MCP reference/quickstart. **UPDATE** |
| `docs/mcp.md` | MCP reference — physical context and controlled expression | T | MCP protocol, tools, resources, security / T | Canonical MCP detail; contains private-address examples that require review. **UPDATE** |
| `docs/motion-awareness.md` | Motion awareness | U | Motion sensor use / U | Relates to hardware and behavior; make availability/prerequisite explicit. **KEEP** |
| `docs/mqtt.md` | MQTT physical observations | U,T | MQTT observations / B | Appears twice in nav; avoid duplicated detailed reference. **KEEP** |
| `docs/release-1.0.0.md` | PHOS 1.0.0 | R | Historical release / B | Retain historical record; verify its claims against release evidence. **KEEP** |
| `docs/release-1.1.0.md` | PHOS 1.1.0 | R | Historical release candidate record / B | Record says not ready to tag; distinguish candidate from release. **UPDATE** |
| `docs/release-1.2.0.md` | PHOS 1.2.0 | R | Historical release / B | Release status terminology may need normalization. **KEEP** |
| `docs/release-1.3.0.md` | PHOS 1.3.0 | R | Historical release / B | No specific mismatch established in this audit. **KEEP** |
| `docs/release-1.4.0.md` | PHOS 1.4.0 | R | Historical release / B | No specific mismatch established in this audit. **KEEP** |
| `docs/release-1.7.0.md` | PHOS 1.7.0 | R | Historical release / B | Published history omits 1.5.0 and 1.6.0 despite tags; clarify whether releases were unpublished. **UPDATE** |
| `docs/release-1.8.0.md` | PHOS 1.8.0 | R | Historical release / B | Current-state page may repeat this summary. **KEEP** |
| `docs/release-1.9.0.md` | PHOS 1.9.0 | R | Current source release record / B | Source still 1.9.0; latest tag 1.9.1 adds ambiguity. **UPDATE** |
| `docs/releases.md` | Releases | R | Release index / B | Canonical release/status index; reconcile tag/source and missing tag records. **UPDATE** |
| `docs/remote-api.md` | Remote API | U | User-oriented API setup / U,T | Overlaps `api.md`; retain setup and link canonical contract. **UPDATE** |
| `docs/roadmap.md` | Roadmap | R | Planned/deferred work / B | Status repeats current-state/features/releases; keep future scope canonical. **UPDATE** |
| `docs/skins/architecture.md` | Skin Architecture | U | Skin internals / T | Technical audience is under user nav; move to Technical Documentation. **MOVE** |
| `docs/skins/built-in.md` | Built-in Skins | U | Skin gallery / U | Four SVG skin images; useful user-facing catalog. **KEEP** |
| `docs/skins/configuration.md` | Configuration Reference | U | Skin options / B,T | More reference-oriented than user nav suggests. **MOVE** |
| `docs/skins/index.md` | Skins | U | Skin overview / U | Four SVG images also referenced by built-in catalog; keep overview. **KEEP** |
| `docs/skins/installing.md` | Installing and Activating Skins | U | Skin installation procedure / U | Relates to configuration/troubleshooting; verify expected result per step. **KEEP** |
| `docs/skins/structure.md` | Skin Structure | U | Skin file layout / T | Technical authoring detail under user nav. **MOVE** |
| `docs/skins/troubleshooting.md` | Troubleshooting | U | Skin issue resolution / U | Keep user-facing; link installation/configuration canonical detail. **KEEP** |
| `docs/strategy/mcp-differentiation.md` | MCP semantic differentiation | T | MCP positioning / T | Strategy, not user procedure; keep out of user guide. **KEEP** |
| `docs/tts.md` | TTS providers & playback | T | Provider and playback design / T | Relates to voice; do not imply configured providers are an end-to-end conversational pipeline. **UPDATE** |
| `docs/use-cases.md` | Use cases | U | Example workflows / U | Overlaps product introduction; keep examples, link capability constraints. **KEEP** |
| `docs/vision-expressions.md` | Expressive behaviors | U | Expression observation/reactions / U | Relates to vision and visual system; distinguish verified paths. **UPDATE** |
| `docs/vision-model-evaluation.md` | Vision model evaluation | T | Model evaluation procedure/results / T | Includes a private-host/account literal at line 8; mask/remove in later remediation. **UPDATE** |
| `docs/vision.md` | Vision | T | Vision pipeline / T | Long subsystem detail; pair with accessible optional-camera instructions. **KEEP** |
| `docs/visual-system.md` | Display & expressions | T | Renderer/arbitration detail / T | Relates to visual system and skin docs; technical reference. **KEEP** |
| `docs/voice-commands.md` | Voice commands | U | Local command interaction / U | Clarify minimum microphone/STT setup and expected local behavior. **UPDATE** |
| `docs/voice.md` | Voice (TTS & STT) | U | Voice use/capabilities / U | Overlaps TTS/commands; separate available local stages from future dialogue pipeline. **UPDATE** |
| `docs/web-admin-overview.md` | Web Admin overview | U | Web Admin feature overview / U | SSE noted correctly; overlaps detailed manual. **KEEP** |
| `docs/web-administration.md` | Web Admin manual | U | Configuration procedures / U | Canonical operational manual; verify all workflows against current UI. **UPDATE** |
| `docs/website-audit.md` | Website audit | T | Historical website review / T | Review date/scope to avoid presenting one audit as current continuous status. **UPDATE** |

`docs/assets/ASSETS.md` is excluded by `mkdocs.yml` (`exclude_docs`) and is not a public page; it documents assets. Root `README.md` is outside `docs/` and is a repository overview with logo and two video thumbnails. No other un-navigated Markdown page under `docs/` was identified.

## 4. Technical consistency findings

Confirmed issues and suspected items are separated. Line references refer to this checkout and should be rechecked when remediation is performed.

| ID | Priority / confidence | Evidence and affected files | Impact | Recommended correction / remediation |
|---|---|---|---|---|
| PHOS-DOC-001 | P0 — confirmed | `docs/development.md:32–36` says eight required sections and says there are no runtime/voice settings; `config/phos.yaml` has 23 top-level sections, including voice and TTS; `RuntimeConfig` models the canonical schema. | A developer following the guide can create an incomplete configuration or misunderstand supported settings. | Replace the stale schema prose with generated/checked references to the canonical YAML/model; add a test or doc check so the section count and claim cannot drift. |
| PHOS-DOC-002 | P0 — confirmed | `run_pi.sh:13–16` seeds YAML only when YAML/YML/JSON are all absent; `src/robot/config.py` rejects JSON configuration; `deploy/phos.service:19` selects YAML. | A destination containing only legacy JSON can skip YAML seeding and then fail when systemd starts. This is a transfer-script edge, not merely a wording issue. | Treat legacy JSON as migration input or seed canonical YAML independently; add a safe migration/transfer test and document backup/validation. Code correction is a separate authorized task. |
| PHOS-DOC-003 | P1 — confirmed policy mismatch; actual minimum needs validation | `pyproject.toml:6` declares Python `>=3.9`; ESPHome and MCP extras carry `python_version >= '3.11'` markers; `scripts/install-phos.sh:71–72` imports ESPHome libraries in smoke check; install docs require Python 3.11+ and CI uses 3.11. | Package metadata, supported install path and smoke-check expectations do not define one coherent support contract. | Choose and state a minimum supported Python version; align metadata, extras, installer checks and CI, then verify every advertised install path. |
| PHOS-DOC-004 | P1 — confirmed version ambiguity; intent unknown | Latest reachable tag is 1.9.1, while `src/robot/__init__.py` and `pyproject.toml` report 1.9.0; `docs/releases.md` describes 1.9.0 as current and HEAD as untagged; release pages omit 1.5/1.6. | Users cannot reliably tell whether 1.9.1 is an intentional release, stale tag or source mismatch. | Maintainers should resolve tag/release intent, then align source version, release notes and published index; do not infer release contents from tag name alone. |
| PHOS-DOC-005 | P1 — confirmed onboarding issue | `docs/installation.md:127–130` places a camera-connected `rpicam-hello` check in the setup flow; camera is optional and disabled by default, while the minimum display/eyes startup need not require it. | New users may mistake the camera for a prerequisite and be blocked from first startup. | Separate minimum startup from optional camera verification; clearly mark camera-specific path and expected output. |
| PHOS-DOC-006 | P1 — confirmed documentation gap | Installation and user onboarding pages provide installation and startup steps but no complete supported update and backup/restore procedure was found. | Users lack a safe recovery/upgrade path for their canonical configuration and local state. | Add a tested backup/restore/update procedure as a later user-guide task, covering config, secrets boundary and rollback without exposing secrets. |
| PHOS-DOC-007 | P1 — confirmed privacy hygiene concern; values intentionally omitted | `docs/vision-model-evaluation.md:8`, `docs/mcp.md:353,509,519`, and `run_pi.sh:6–15` contain a private host/account or deployment-specific literal. | Public docs or repository copies can reveal environment-identifying details and make examples look universally applicable. No credential/token exposure is asserted. | Replace with reserved example values/placeholders, review history/publication exposure, and use neutral configurable examples. The literal values are deliberately not reproduced here. |
| PHOS-DOC-008 | P1 — confirmed feature-status contradiction | `docs/ai.md:49` says Home Assistant actions are exposed as robot tools; `docs/features.md` marks Home Assistant deferred, and no corresponding current runtime/tool integration was found in the inspected source. | Readers can believe a planned integration is available and build unsafe or impossible workflows around it. | Label the text as a future design and state plainly that HA tool integration is not implemented; avoid implying a tool allow-list exists in shipped runtime. |
| PHOS-DOC-009 | P1 — confirmed stale installer output | `scripts/install-phos.sh:99` says the installed extras include CCS811; `pyproject.toml` defines no CCS811 extra/dependency and current configuration describes other sensor paths. | Installer output misrepresents installed capabilities. | Align summary with actual extras/configuration and add an assertion against supported extra names. |
| PHOS-DOC-010 | P2 — confirmed artifact ambiguity | `config/phos-pi.json` is tracked, while canonical config docs and `RuntimeConfig` describe YAML and reject JSON; repository references otherwise do not establish this JSON file as a runtime profile. | Users may mistake the file for supported active configuration. | Determine whether it is historical, test data or an obsolete profile; label/move/archive only in a separately reviewed change. |
| PHOS-DOC-011 | P2 — confirmed navigation mismatch | `mkdocs.yml` has five top-level entries (Home, User & Maker Guide, Developer & Architecture, Roadmap, Releases), not the planned two sections. MQTT and ESPHome MQTT pages appear in both guide sections. | Information architecture goal is unmet and duplicate navigation implies two canonical copies. | In a later approved navigation step, group landing/status/release pages within exactly the two requested sections and link duplicated references instead of listing them twice. |
| PHOS-DOC-012 | P2 — confirmed renderer configuration gap; browser appearance unverified | `mkdocs.yml` configures Mermaid fences through `pymdownx.superfences` as class `mermaid`; 39 Mermaid blocks occur in 17 pages; no Mermaid runtime/script configuration was found in MkDocs config, overrides or docs assets. | Generated output may retain Mermaid source without converting it to diagrams. | Add/choose a supported renderer only after checking deployment policy, then validate rendered pages in a browser; until then describe render status as unverified. |
| PHOS-DOC-013 | P2 — confirmed content duplication | Product identity/status, installation, hardware, MQTT/MCP, agent boundary, voice/TTS, skin structure and implementation status recur across README, landing pages, overview/reference pages and status documents. `mqtt.md` and `esphome-mqtt.md` are both in two nav sections. | Edits can diverge; users may encounter competing instructions. | Use the canonical-page map in §8; keep short summaries and link to one authoritative procedure/specification. |
| PHOS-DOC-014 | P2 — confirmed visual coverage gap | No current Web Admin screenshot or user installation workflow visual was found; wiring is largely represented as tables/text; hardware diagrams are limited. | Hardware assembly and UI setup are harder to follow, especially for first-time makers. | Capture real current screenshots and wiring visuals only when verified; label hardware revision and keep alt text. Do not fabricate images. |
| PHOS-DOC-015 | P2 — confirmed release history ambiguity | Git has reachable tags 1.5.0 and 1.6.0, but `mkdocs.yml` and release index have no corresponding pages; current tag/source mismatch is covered separately in PHOS-DOC-004. | Release history looks incomplete without explaining whether these tags were unpublished or intentionally omitted. | Determine publication status and either add truthful records or explain omission; avoid generating release notes from tags without validation. |
| PHOS-DOC-016 | P2 — confirmed status duplication | `docs/current-state.md`, `docs/roadmap.md`, `docs/features.md`, `docs/contributing.md` and `docs/releases.md` all communicate implementation/project status at different levels. | Status statements can diverge or become stale. | Define ownership: current-state for shipped snapshot, roadmap for future work, release pages for historical changes, feature page for user summary. Cross-link. |
| PHOS-DOC-017 | P3 — confirmed editorial opportunity | Terms such as semantic observation, provenance, arbitration, provider and lifecycle appear early in user-facing pages; prerequisites and expected results are uneven. | Makers may need to understand internals before following basic procedures. | Define terms once in a glossary/short callouts; use task-led steps with prerequisites and visible expected outcomes. |
| PHOS-DOC-018 | P3 — partial verification limitation | Strict MkDocs build checks local build/navigation but does not validate external URL availability or browser rendering. No separate external-link checker or browser result was evidenced in this audit. | Broken external links and rendered appearance can remain unnoticed. | Add periodic link and visual checks only in a separately reviewed workflow; report external status separately from local build. |

### Other technical areas checked

- **Configuration formats:** Runtime is YAML-only; JSON used for APIs, MCP messages, `phos-hw` JSONL, or illustrative fragments is not obsolete merely because runtime config is YAML. `docs/configuration-migration.md` explains this distinction correctly. `docs/development.md` contains JSON-looking fragments explicitly described as fragments for the full YAML file; that distinction should remain conspicuous.
- **Installer and startup:** `docs/installation.md` documents the unified installer, virtual environment, model preparation, foreground diagnostic launch, and user systemd service. `deploy/phos.service` uses the YAML config. OS release support is not pinned to a concrete matrix; install metadata currently describes Debian/Raspberry Pi OS ARM broadly.
- **Web Admin and REST:** Web Admin is configurable/disabled by default per canonical configuration and documentation. REST is versioned under `/api/v1`; event transport is SSE, not WebSocket. The API contract is OpenAPI 3.1. The reviewed docs distinguish remote access/security considerations.
- **MCP:** Streamable HTTP is the PHOS server transport; resources/tools/listen and subscription behavior are documented. Notifications are cues to reread current state, not durable replay or automatic agent invocation. Default listener/auth settings and compatibility behavior need careful reading alongside `SECURITY.md`; a private listener is not inherently Internet-accessible to arbitrary MCP clients.
- **Tools/resources:** README advertises 17 tools and 5 Resources; importing the MCP server confirms these counts for this checkout. Current resources include status, physical context, its assessment, environment and vision snapshot. Tests cover permissions and MCP behavior. Counts are volatile and should preferably be generated or verified in CI.
- **Multi-agent behavior:** PHOS exposes a shared runtime and output arbitration/permission boundary; external hosts may have multiple agents. No claim that PHOS itself schedules a general multi-agent reasoning system is supported by the inspected runtime.
- **Voice/STT/TTS:** Local command/interaction, capture/VAD, Vosk STT and provider-backed TTS components exist in source. The complete microphone → conversational RobotAgent/LLM → TTS → speaker path is not shown as composed in the current runtime entry point. Available modules do not prove a fully delivered conversational assistant.
- **Vision and sensors:** Camera/face tracking, expression observation, sensors and physical-context paths are documented and partly covered by automated tests; tests do not establish Pi camera/display or every sensor's physical operation. Current configuration, freshness and authorization determine the runtime observations.
- **Expressions and output:** Behavior, FaceState/rendering and output-source arbitration are represented in architecture/source. More direct user explanation of priority and expected visible behavior would help, but no specific contradiction was established in this pass.
- **ESPHome / physical context:** `docs/esphome-native-api.md` is the current Native API reference; it documents manual onboarding, stable entity/mapping identities, authorization, canonical units and optional zone metadata. Automated Web Admin/provider/physical-context/MCP tests exist. Maintainer-reported hardware workflow is not equivalent to a retained independent hardware acceptance log; this audit does not claim per-entity hardware validation.
- **Credentials and security:** `SECURITY.md`, Web Admin documentation and ESPHome docs describe authentication/CSRF/write-only credential handling and authorization boundaries. This audit found environment-identifying literals (PHOS-DOC-007), not a demonstrated password/token disclosure. Avoid copying secrets or production identifiers into examples/tests.

## 5. PHOS versus external AI agent boundary

The boundary is generally documented correctly in `docs/discover.md`, `docs/how-phos-works.md`, `docs/mcp-overview.md` and `docs/mcp.md`:

| PHOS owns | External agent/host owns |
|---|---|
| Physical sensing adapters, local perception outputs, semantic physical context and provenance/freshness | General reasoning, conversational intelligence and task planning |
| Runtime lifecycle/state, local deterministic/touch/voice-command behavior and hardware abstraction | Workflow orchestration, MCP client behavior, agent invocation and event-driven policy |
| Request validation, permission checks, authorization and output arbitration | Decisions about whether to request an allowed physical action and when to reread observations |
| Execution of requests that pass PHOS validation, permissions and arbitration | Any broader tool-use policy outside PHOS; it cannot bypass PHOS authorization |

PHOS can operate standalone for supported local behavior and display/interaction paths; MCP connection adds an external client path. MCP notifications signal change and clients should reread current state; documentation correctly warns they do not automatically cause an agent to reason. Remote use requires an intentionally reachable, authenticated route/tunnel and must follow `SECURITY.md`; MCP compatibility alone does not grant network reachability or permission.

`src/robot/ai/` contains provider-neutral LLM contracts and provider/agent scaffolding, but this audit did not find the general conversational LLM pipeline composed into the production entry point. `docs/features.md` treats conversational LLM and Home Assistant as deferred. The clearest boundary defect is `docs/ai.md`'s current-tense Home Assistant tool claim (PHOS-DOC-008). The normal/complex/offline model sections also mix design direction and future modes with source locations; they should be labeled strategy/proposal rather than available runtime modes. No evidence supports describing PHOS as a generally autonomous agent or a fully deployed multiple-agent orchestrator.

## 6. Feature implementation matrix

Evidence distinguishes source/tests from physical verification. “Automated test verified” does not imply hardware verified.

| Feature | Documented behavior | Actual implementation | Status | Validation evidence | Source reference | Required documentation action |
|---|---|---|---|---|---|---|
| Runtime configuration | Complete canonical YAML and validated startup | RuntimeConfig loads/validates YAML; JSON config rejected | IMPLEMENTED | AUTOMATED TEST VERIFIED | `src/robot/config.py`, `tests/test_config.py` | Fix stale schema description (001) |
| Raspberry Pi eyes/display | Tk/display and expression output | Runtime/display/render paths exist | IMPLEMENTED | HARDWARE VERIFIED (reported baseline only); automated tests also exist | `src/robot/ui/`, `docs/hardware.md` | Separate minimum setup from optional camera |
| Camera face tracking | Optional camera and local tracking | Vision pipeline and camera configuration exist | IMPLEMENTED | HARDWARE VERIFIED (documented operational; detailed evidence not independently reviewed) | `src/robot/vision/`, `docs/vision.md` | Mark optional and state evidence scope |
| Expression observation | Local/cloud model options and reactions | Provider and observation/reaction components exist | PARTIALLY IMPLEMENTED | AUTOMATED TEST VERIFIED; hardware/model-specific status varies | `src/robot/vision/`, `tests/test_vision*.py` | Keep model availability separate from validated behavior |
| Environmental/motion sensing | Local and controller-backed measurements | Adapters/services and config are present | IMPLEMENTED | AUTOMATED TEST VERIFIED; hardware varies | `src/robot/hardware/`, `tests/test_physical*.py` | Add per-device support/validation table |
| ESPHome Native API | Manual device onboarding, mapped authorized entities and zone | Provider, Web Admin, service and physical-context path exist | IMPLEMENTED | AUTOMATED TEST VERIFIED; maintainer hardware report only | `src/robot/hardware/`, `src/robot/web/`, `docs/esphome-native-api.md` | Preserve distinction between automated and hardware acceptance |
| phos-hw controller | JSONL v1 capabilities/sensor/LED contract | Protocol and controller adapter exist | IMPLEMENTED | AUTOMATED TEST VERIFIED; physical controller validation not audited | `src/robot/hardware/controller_protocol.py` | Clarify companion firmware repo and hardware evidence |
| Web Admin | Admin configuration and device management | Authenticated Web UI/service routes exist | IMPLEMENTED | AUTOMATED TEST VERIFIED | `src/robot/web/`, Web Admin tests | Add real current screenshots after browser capture |
| REST/OpenAPI | `/api/v1` authenticated REST and documented schema | REST routes and OpenAPI exist | IMPLEMENTED | AUTOMATED TEST VERIFIED | `src/robot/web/api.py`, `docs/api/openapi.yaml`, `tests/test_api.py` | Keep API contract canonical |
| MCP server | Streamable HTTP tools, Resources, permissions | MCP server and permission boundary implemented | IMPLEMENTED | AUTOMATED TEST VERIFIED | `src/robot/mcp/`, `tests/test_mcp_server.py`, `tests/test_agent_permissions.py` | State volatile tool/resource counts carefully |
| MCP subscriptions/notifications | Change notifications cue rereads | Subscription/notification paths; no durable replay or agent invocation | IMPLEMENTED | AUTOMATED TEST VERIFIED | `src/robot/mcp/`, `docs/mcp.md` | Keep cue semantics explicit |
| External MCP Bridge | Optional external stdio bridge/client convenience | Separate companion repo, not part of PHOS runtime checkout | UNKNOWN (external dependency) | NOT VERIFIED in this audit | `docs/developer-quickstart.md` | Keep clearly external; verify version separately |
| Local voice commands | Local command/interaction without external LLM | Interaction/voice components exist, feature is configurable | PARTIALLY IMPLEMENTED | AUTOMATED TEST VERIFIED; physical audio path not independently verified | `src/robot/interaction/`, `src/robot/voice/` | Document exact enabled configuration and expected result |
| STT | Provider-neutral local Vosk baseline | Capture/VAD/STT modules exist | PARTIALLY IMPLEMENTED | AUTOMATED TEST VERIFIED; hardware/model paths vary | `src/robot/voice/` | State audio prerequisites/model limits |
| TTS | Multiple provider adapters and playback | TTS providers/playback components exist | PARTIALLY IMPLEMENTED | AUTOMATED TEST VERIFIED; provider credentials/hardware not audited | `src/robot/voice/tts.py`, `docs/tts.md` | Separate provider capability from composed voice assistant |
| Conversational LLM | Provider-neutral pipeline described as strategy | Contracts/provider/agent scaffolding exist; no production composition found | PLANNED / PARTIALLY IMPLEMENTED scaffolding | NOT VERIFIED as an end-to-end runtime | `src/robot/ai/`, `docs/ai.md`, `docs/features.md` | Label strategy/future status |
| Home Assistant tools | `docs/ai.md` implies available tools | Deferred; no current integration found | NOT IMPLEMENTED | NOT VERIFIED | `docs/features.md`, `docs/ai.md` | Correct current-tense claim (008) |
| Skins | Configure, install, create and activate skins | Skin assets/catalog/configuration paths exist | IMPLEMENTED | AUTOMATED TEST VERIFIED; visual display not checked here | `src/robot/ui/`, `tests/test_skin*.py` | Add current screenshots if useful |

## 7. User onboarding gap analysis

| Journey step | Existing sources | Audit result / missing element | Recommended improvement |
|---|---|---|---|
| 1. Understand PHOS | README, `discover.md`, `index.md` | Present, but product identity repeats across landing pages. | One concise canonical “what it is” summary; link elsewhere. |
| 2. Understand what it is not | `how-phos-works.md`, `mcp-overview.md`, `features.md` | Agent boundary is generally clear; deferred AI/HA details conflict in `ai.md`. | Add a short “PHOS does not reason automatically” statement and correct HA claim. |
| 3. Minimum hardware | `hardware-overview.md`, `hardware-bom.md`, `hardware.md`, `installation.md` | Pi3/display baseline exists, but minimum versus full optional BOM is distributed. | Mark a minimum kit and optional components in one table. |
| 4. Optional components | Hardware, vision, voice, environmental pages | Camera, sensors, voice and controllers are spread across technical detail. | Provide a single optional-component matrix with dependency/config and evidence status. |
| 5. Prepare supported OS | `installation.md` | Raspberry Pi OS/Debian ARM path is described; exact OS release matrix is not stated. | Publish only tested OS/Python combinations and indicate unknowns. |
| 6. Install PHOS | `installation.md`, `build-phos.md` | Unified installer is clear; installer metadata/runtime support mismatch exists. | Resolve Python policy and test a clean install in the published baseline. |
| 7. Minimum startup | `installation.md` | Foreground/systemd paths exist; optional camera check appears before startup and may imply camera prerequisite. | Make the eyes-only minimum flow first; camera path later. |
| 8. Verify operation | `installation.md`, troubleshooting pages | Commands and some log checks exist; a concise expected first screen/status checklist would help. | Add expected output/screen and failure branches for each minimum step. |
| 9. Access Web Admin | `web-admin-overview.md`, `web-administration.md`, installation | Config and security details exist; a current screenshot/first-login path is limited. | Add a verified walkthrough and expected URL/auth state. |
| 10. Expressions and skins | Skin pages, `vision-expressions.md`, `visual-system.md` | Procedures exist but details span user and technical material. | Give a user quick path and link to authoring/reference material. |
| 11. Use without external agent | `discover.md`, `how-phos-works.md`, voice/installation docs | Standalone local behavior is described but no concise supported minimum usage walkthrough. | Add standalone first-use example with no MCP/LLM prerequisites. |
| 12. Configure an external agent | `developer-quickstart.md`, `mcp-overview.md`, `mcp.md` | Authenticated MCP path exists; duplicated setup details and external Bridge boundary add complexity. | Keep one first-client walkthrough; separate server from optional bridge. |
| 13. Verify MCP interaction | `developer-quickstart.md`, MCP docs | Tools/resources/permissions described; no single expected request/response exercise for a beginner. | Add a harmless read-only smoke interaction and expected result. |
| 14. Enable optional services | Installation, voice, vision, hardware, ESPHome | Detailed options exist but users must assemble prerequisites across pages. | Add a capability-to-dependency/config/verification table. |
| 15. Update PHOS | Installation and `run_pi.sh` mention transfer; no clear canonical user upgrade workflow | Incomplete and deployment-specific; migration edge confirmed in finding 002. | Design and test a backup-first upgrade/rollback procedure before documenting it. |
| 16. Back up/restore | No complete user procedure found | Missing explicit procedure for YAML, local assets, secrets references and restore validation. | Add a safe backup/restore page after defining state/secret boundaries. |
| 17. Troubleshoot | Skin, installation, voice, model docs | Subsystem tips exist but no unified first diagnostic path or symptom index. | Provide symptom → check → expected result → escalation links. |

## 8. Duplicate content analysis

| Topic | Overlapping pages | Recommended canonical page | Keep as summaries / action |
|---|---|---|---|
| Identity/capabilities | README, `index.md`, `discover.md`, `features.md`, `use-cases.md` | `discover.md` for explanation; `features.md` for capability status | README/index stay short landing pages; link to canonical capability list. |
| Hardware requirements/BOM/wiring | `build-phos.md`, `hardware-overview.md`, `hardware-bom.md`, `hardware.md`, controller page | `hardware-bom.md` for parts; `hardware.md` for supported wiring/sensor detail | Overview/build pages summarize and cross-link. |
| Install/start/config | `installation-overview.md`, `installation.md`, `development.md`, `configuration-migration.md` | `installation.md` for users; `development.md` for contributors; migration page for formats | Avoid alternate incomplete config examples. |
| Web Admin | `web-admin-overview.md`, `web-administration.md`, installation | `web-administration.md` for procedures | Overview remains orientation only. |
| MCP/agent setup | `mcp-overview.md`, `developer-quickstart.md`, `mcp.md`, `remote-api.md`, README | `mcp.md` protocol/security contract; `developer-quickstart.md` first client | Keep overview short; separate REST from MCP. |
| PHOS vs agent roles | README, `discover.md`, `how-phos-works.md`, MCP pages, `ai.md` | `how-phos-works.md` for conceptual boundary; `mcp.md` for enforcement | `ai.md` should describe provider strategy, not restate current integration claims. |
| Voice/STT/TTS | `voice.md`, `voice-commands.md`, `tts.md`, `ai.md`, features | `voice.md` user behavior; `tts.md` provider/playback reference | Link stages, clearly distinguish uncomposed LLM path. |
| Vision/expression | `vision.md`, `vision-expressions.md`, `visual-system.md`, model evaluation | `vision.md` pipeline; `vision-expressions.md` user-facing behavior | Keep evaluation reproducibility in technical section. |
| Sensors/physical context | environmental, motion, hardware, MQTT, ESPHome, physical architecture | Provider-specific protocol page plus common physical observation contract | Overview pages summarize; avoid duplicating freshness/authorization semantics. |
| ESP32 | hardware controller, ESPHome MQTT, ESPHome Native API, BOM/hardware | Separate phos-hw and ESPHome protocol references | Clearly distinguish firmware/controller and ESPHome routes. |
| Skins | skins index/built-in/architecture/structure/configuration/creation/install/troubleshooting | `skins/index.md` user entry; `skins/configuration.md` technical options | Gallery and architecture have different audiences; link rather than repeat. |
| Architecture/status | architecture, decisions, current-state, roadmap, features, contributing, releases | Architecture/decisions for design; current-state for implementation; roadmap for future | Keep each page's temporal scope explicit. |

## 9. Diagram and image inventory

### Existing assets

- **Mermaid:** 39 fenced diagrams across 17 pages. `docs/architecture.md` alone has 18; `docs/mcp-overview.md` has 5; `docs/architecture/physical-provider-interface.md` has 2; 14 other pages have one each: `vision-expressions.md`, `architecture/physical-world-model.md`, `architecture/physical-intelligence-vision.md`, `architecture/mcp-semantic-contract.md`, `architecture/universal-connectivity.md`, `architecture/physical-observation-model.md`, `hardware-bom.md`, `how-phos-works.md`, `index.md`, `motion-awareness.md`, `hardware-controller.md`, `skins/architecture.md`, `web-admin-overview.md`, and `mcp.md`. These serve T/B audiences, but generated HTML has no configured Mermaid JS renderer found. Source syntax/build acceptance is not equivalent to visual diagram rendering.
- **Logo/brand:** Four PHOS logo variants in `docs/assets/images/`; theme logo/favicon configured in `mkdocs.yml`; README and landing page use brand imagery. Copies also exist outside docs in `img/` or web static assets, which can drift.
- **Skins:** Four SVG skin illustrations/catalog images in `docs/assets/images/` and skin pages (`skins/index.md`, `skins/built-in.md`). Useful user visuals; visual output was not browser-checked.
- **Video:** Root README includes two local video thumbnail images; `docs/index.md` embeds two `youtube-nocookie.com` videos. These overlap in purpose and depend on external video availability.
- **Hardware diagrams:** `hardware-bom.md` contains a Mermaid wiring map; other wiring and pinout content is predominantly tables/text. No verified physical wiring photograph set was found in the reviewed docs.
- **Web Admin:** No current Web Admin screenshot was found in the public docs reviewed.

### Accuracy, readability and gaps

The diagrams' source describes architecture, MCP interaction, providers, physical observations, vision, motion, skin and Web Admin concepts. Their semantic accuracy was compared against current docs/source at a high level, but not every node/edge was exhaustively diffed. Proposal pages need visible proposed/current labeling. Dense Mermaid diagrams in `architecture.md` may be hard to scan; subdividing is preferable to shrinking. Missing high-value visuals are: verified minimum hardware overview, labeled wiring/pinout images, a first-install flow, screenshots of the current Admin, MCP server/client/optional Bridge topology, notification reread sequence, multi-client arbitration, lifecycle, and a concise voice pipeline. Any hardware/user-interface images should be captured from real validated hardware/current software and include revision/context; none should be invented.

| Visual audit area | Finding / action |
|---|---|
| PHOS/external agent boundary | Concept is described in prose and architecture diagrams; add one concise authoritative context/action diagram if current diagrams do not clearly show both directions. |
| MCP/auth/Bridge | MCP overview/reference contain sequence diagrams; confirm any Bridge diagram makes the separate external process and authentication boundary explicit. |
| Notifications and multiple clients | Subscription semantics are documented; a reread cue and arbitration sequence would help prevent misinterpretation. |
| Runtime/vision/voice lifecycle | Architecture diagrams exist, but 18 blocks in one page overload navigation; split by subsystem and label runtime versus proposal. |
| Hardware and installation | BOM/wiring map exists; no complete visual beginner path or verified photographic pinout sequence. |
| Rendering | MkDocs strict build passed, but Mermaid visual rendering/browser state was not verified. |

## 10. Technical writing assessment

**Strengths:** English is consistent; page titles and internal links are generally descriptive; the canonical YAML and security boundaries are called out; operational references distinguish source code, plans and some test evidence; the documentation has a usable user/developer split even though its top-level structure exceeds the target.

**Improvements:** several user pages introduce internal terms (semantic observation, provenance, arbitration, provider, lifecycle) before a task needs them. Status and release claims recur across several pages. Some procedures lack an explicit expected result or a concise failure branch. JSON-looking configuration fragments need to stay labeled as fragments inside the YAML file. Avoid describing modules/providers as end-to-end user capabilities unless the production entry point composes them. Proposal and historical pages should have persistent status/date callouts. Use one term consistently for device, provider, entity, mapping, authorization and freshness. Prefer “what you need / do / expect to see” in user guides, and link to design rationale.

## 11. Security and privacy documentation gaps

`SECURITY.md` gives useful deployment/auth guidance, and the docs describe authenticated Admin/API paths, CSRF, ESPHome write-only key entry, mapping authorization and fail-closed behavior. No credential value is reproduced in this report and no password/token exposure was established.

Confirmed review item PHOS-DOC-007 is limited to environment-identifying private host/account or deployment literals in tracked documentation/script text; the values are intentionally redacted here. Before public publication, use neutral placeholders and inspect the repository/history exposure policy. Additional documentation improvements (not confirmed vulnerabilities): state that MCP listener reachability is separate from authentication; distinguish server default identity compatibility from a configured credential; make remote access require explicit network/tunnel setup; and explain safe backup/restore without copying secret material into YAML or logs. Do not state that MCP clients can bypass server permissions or output arbitration.

## 12. Documentation build baseline

| Check | Result | Limits |
|---|---|---|
| `.venv/bin/mkdocs build --strict` | **PASS**; build completed successfully in approximately 2.7 seconds. No MkDocs page/nav/link warnings or errors were emitted. | Material for MkDocs printed an upstream notice about future MkDocs 2 compatibility; not a build failure. Build checks local MkDocs processing, not remote URL availability or browser appearance. |
| Navigation/page targets | **PASS**; all 66 public Markdown pages are in nav; zero unresolved nav targets. Two protocol pages are listed twice. | Does not establish desired two-section information architecture. |
| Excluded Markdown | `docs/assets/ASSETS.md` excluded intentionally. | Root README is not in MkDocs nav by design. |
| Mermaid syntax/render | **PARTIAL / NOT VISUALLY VERIFIED**; fenced blocks pass through the configured fence extension. | No Mermaid runtime was found in configuration/assets; this build does not prove that browsers render diagrams. |
| External links/assets | **NOT CHECKED** by the local build. | No external-link checker or browser session was used. |
| Python/firmware/hardware tests | **NOT RUN** as part of this documentation-only audit. | Existing tests/source were inspected selectively; no new test or physical validation is claimed. |

Existing CI uses Python 3.11 and broader test/compile/docs validation; GitHub Pages workflow also builds strict MkDocs. This report does not claim CI was run during this audit.

## 13. Recommended exactly-two-section structure

The target top-level information architecture should have exactly these two sections. This is a proposal only; `mkdocs.yml` was not changed.

### User Guide

1. **Start here:** PHOS identity, what it is/is not, minimum kit, capability/status summary.
2. **Build and install:** minimum hardware, optional hardware matrix, reproducible OS/Python baseline, install, first start/verification, update, backup/restore, troubleshooting.
3. **Configure and use:** Web Admin, expressions/skins, local voice commands, optional sensor/ESPHome setup, MQTT only where user needs it.
4. **Connect an agent:** one safe first MCP client walkthrough, then link to the technical MCP reference; explain the external-agent boundary.

### Technical Documentation

1. **Architecture and decisions:** architecture, accepted decisions, current implementation state, roadmap/release history.
2. **Runtime and development:** canonical config/schema/migration, tests, development/contribution, deployment and security.
3. **Interfaces and integrations:** MCP contract/security, REST/OpenAPI, phos-hw JSONL, MQTT/ESPHome Native API, provider lifecycle.
4. **Subsystem references:** vision/model evaluation, voice/STT/TTS, display/arbitration, physical observation/context, skin internals.
5. **Historical/proposal/audit material:** explicitly labeled proposals, audits, license/website records.

Home, roadmap and releases can remain landing pages within one of these two sections; they need not be additional top-level sections. Retain the README as the GitHub project entry and keep it short with links into the guide.

## 14. Prioritized remediation backlog

The 18 unique findings in §4 form the actionable backlog. Recommended order:

| Order | IDs | Priority | Proposed remediation batch |
|---:|---|---|---|
| 1 | PHOS-DOC-002, PHOS-DOC-001 | P0 | Fix the YAML migration/transfer edge and correct the canonical schema guide; add targeted tests/checks in a separately authorized implementation task. |
| 2 | PHOS-DOC-003, PHOS-DOC-004, PHOS-DOC-007, PHOS-DOC-008, PHOS-DOC-009 | P1 | Resolve support/release facts with maintainers, redact environment literals, and align shipped/deferred capability descriptions and installer output. |
| 3 | PHOS-DOC-005, PHOS-DOC-006 | P1 | Make a verified minimal camera-free onboarding path and create backup/update/restore procedure after behavior is agreed and tested. |
| 4 | PHOS-DOC-010, PHOS-DOC-015, PHOS-DOC-016 | P2 | Resolve orphan config/release history and establish a single owner for each kind of status. |
| 5 | PHOS-DOC-011, PHOS-DOC-013 | P2 | Design and then implement the two-section navigation, canonical page map and cross-links. |
| 6 | PHOS-DOC-012, PHOS-DOC-014 | P2 | Decide Mermaid rendering and obtain verified current UI/hardware visuals; browser-check published output. |
| 7 | PHOS-DOC-017, PHOS-DOC-018 | P3 | Editorial simplification, expected-result improvements and separately scoped external-link/visual maintenance. |

P0 items should be resolved before treating docs as reliable deployment instructions. Finding 002 includes an implementation defect and cannot be fully resolved through prose alone.

## 15. Proposed scope for STEP 02

After review and explicit approval, STEP 02 should be a bounded documentation correction and information-architecture change:

1. Resolve maintainer questions about Python support, version/tag intent, skipped release tags and `config/phos-pi.json` purpose.
2. Correct only confirmed P0/P1 statements, remove or neutralize environment-identifying literals, and align installer output/HA status. Any code fix for `run_pi.sh` or installer behavior should be separately authorized and tested, not smuggled into a docs-only change.
3. Draft the two-section MkDocs navigation and page ownership/cross-link map; preserve all pages and historical material pending review.
4. Improve minimum install, optional camera path, first startup verification, update and backup/restore guidance only where behavior has been validated.
5. Decide how Mermaid is rendered and obtain genuine screenshots/photos only through browser/hardware validation.
6. Re-run strict MkDocs build and focused checks; report any unresolved external or hardware verification distinctly.

STEP 02 has **not** been started in this task.

## 16. Known limitations and unverified findings

- No Raspberry Pi, camera, display, microphone, ESP32, sensors or physical wiring was exercised during this audit. Hardware claims rely only on repository documentation/maintainer-reported state.
- The companion `phos-esp32` firmware and external `phos-mcp-bridge` repositories were not checked out or independently tested.
- The test suite was not run. Existing source and test references are evidence of implementation/automated coverage, not a current full regression result.
- No browser was used to inspect published MkDocs output or confirm Mermaid rendering, video embeds, responsive appearance or Web Admin screenshots.
- External URLs were not fetched or link-checked; strict MkDocs success does not establish their availability.
- The tag/source mismatch is factual, but whether the tag is stale, erroneous or intentionally ahead of the package version requires maintainer/release-policy confirmation.
- The exact Python support minimum and compatibility of optional extras below 3.11 require a declared policy and environment matrix. Metadata and current installer checks conflict; runtime support should not be inferred solely from metadata.
- The migration failure mode in PHOS-DOC-002 follows from the observed script predicate and runtime/service configuration. It was not reproduced against a Raspberry Pi installation in this audit.
- The privacy finding records locations and category only; potentially identifying values are deliberately omitted. No credential leak is asserted.

