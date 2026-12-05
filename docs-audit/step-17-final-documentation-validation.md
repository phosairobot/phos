# STEP 17 — PHOS Final Documentation Validation and Consolidated Audit

**Audit date:** 2026-12-04
**Scope:** Documentation-only validation. No published page, previous audit, source, configuration, script, test, asset, dependency, tooling, or CI file was edited in Step 17.
**Build:** `.venv/bin/mkdocs build --strict`
**Report location:** `docs-audit/step-17-final-documentation-validation.md` (outside MkDocs `docs/`; not published by the configured navigation).

## 1. Executive summary

The accumulated documentation is substantially clearer and better organized than the Step 01 baseline. It now has two audience sections, a more consistent PHOS identity, differentiated user and technical references, source-aligned MCP and REST inventories, a first-client workflow, hardware selection guidance, subsystem documentation, and symptom-oriented FAQ/troubleshooting content. All 66 unique navigation targets build into 66 indexed pages, and a generated-HTML audit resolved 7,305 local references with no missing local targets or fragments.

This is not a clean bill of publication or runtime readiness. The strict build succeeds, but it does not verify external links, browser appearance, Mermaid rendering, physical hardware, or live integrations. The current source still has unresolved implementation and policy items: the YAML transfer edge, Python compatibility policy, stale CCS811 installer output, source/package/tag version ambiguity, the MCP subscription metadata concern, the REST JSON API CSRF/session review, and voice transcript privacy behavior. These are recorded, not fixed, by this audit.

The current navigation contains **66 pages**: **22 User Guide**, **43 Technical Documentation**, and a separate **Home** entry. The docs tree contains 67 Markdown files; `docs/assets/ASSETS.md` is explicitly excluded from publication. `docs/website-audit.md` and `docs/LICENSE_AUDIT.md` are both explicitly included in navigation. This corrects the Step 15 report’s stale statement that `website-audit.md` is unlisted. No page, URL, navigation entry, or anchor was changed in Step 17.

Non-installation User Guide quality is **7.5/10** and Technical Documentation quality is **7.4/10**, using the rubric in §25–26. These are audit judgments, not standards certifications. The official installation material remains frozen by owner decision; its readiness is assessed separately and is not included in the non-installation User Guide score.

## 2. Original documentation baseline

Step 01 recorded 66 unique published pages and 68 navigation references, with two pages listed in more than one place. It identified five top-level navigation entries, overlapping audience categories, and substantial repeated material. Its strengths included extensive implementation-oriented subsystem documentation, an established Web Admin guide, hardware/provider references, and a useful security boundary. Its weaknesses included inconsistent configuration and support claims, onboarding friction, missing recovery procedures, implementation/status contradictions, uneven task prerequisites and expected outcomes, sparse authentic visuals, and unverified external links and browser output.

The original 18 findings remain the identifiers of record; their final dispositions are in §21. The key confirmed issues were not all editorial: PHOS-DOC-002, -003 and -009 involve implementation or support policy; PHOS-DOC-004/-015 concern release facts; -007 concerned environment-identifying literals; and -012/-014/-018 concern visual and link verification. Step 01 did not establish that documentation edits alone could resolve these issues.

## 3. Current documentation inventory

Inventory was derived from the current `mkdocs.yml`, the Markdown tree, and the strict-build output.

| Measure | Current result | Evidence / interpretation |
|---|---:|---|
| Navigation references | 66 | Flattened current MkDocs `nav`; all resolve to distinct Markdown sources. |
| Unique navigation targets | 66 | No duplicate source targets. |
| User Guide pages | 22 | Current nav section. |
| Technical Documentation pages | 43 | Current nav section. |
| Home | 1 | Separate entry point, outside the two audience sections. |
| Markdown source files under `docs/` | 67 | Includes one explicitly excluded internal asset index. |
| Generated indexed pages | 66 | `build-site` after strict build; 404 output is not counted as a page. |
| Excluded Markdown | 1 | `docs/assets/ASSETS.md`, excluded by `exclude_docs`. |
| Missing nav targets / duplicate nav targets | 0 / 0 | Static source comparison. |
| Additional or unexpected generated pages | 0 | The website and license audit pages are explicitly in navigation; they are not accidental MkDocs auto-inclusions. |

The current navigation includes `Website audit` and `License audit`. Both are generated pages with existing public URLs. Their audit-like titles do not make them private. Conversely, files in `docs-audit/` are outside the configured `docs/` tree and are not published by this MkDocs configuration.

### Inventory and audience placement

The User Guide covers product discovery, feature selection, hardware overview/BOM, installation entry and procedure, Web Admin, Vision, voice and deterministic commands, environmental and motion awareness, MCP onboarding, use cases, and skin use. Technical Documentation covers architecture and decisions, hardware/provider interfaces, configuration and development, MCP/REST/MQTT, voice/Vision and other subsystem references, runtime state and release/status records. The inventory includes focused pages as well as overview pages; the latter are justified when they orient rather than duplicate the complete canonical procedure or contract.

## 4. Completed-step summary

| Step | Objective | Completed work | Validation evidence | Remaining limitations | Status |
|---|---|---|---|---|---|
| 01 | Establish source-backed documentation baseline | Inventory, 18 findings, consistency and visual gaps | Source/docs audit recorded in Step 01 | Original limitations remain tracked below | Complete as baseline |
| 02 | Correct technical inconsistencies | Corrected schema guidance, capability status, examples and selected factual claims | Source/config/test inspection recorded in report | Implementation findings 002, 003 and 009 remain open | Complete; open findings retained |
| 03 | Restructure navigation | Home plus User Guide and Technical Documentation; retained source URLs | 66 unique targets and strict build recorded | Visual and browser checks not performed | Complete |
| 04 | Product identity and conceptual architecture | Clear local capability and external-agent boundary | Source review and strict build recorded | Home protected in this step; no visual verification | Complete |
| 05 | Hardware requirements and BOM | Documented evidence-bounded baseline, optional hardware and BOM | Source/history review recorded | No new physical validation; Pi 4/5 support unverified | Complete |
| 05B | Verify installation/development reliability | Clarified official installer versus `run_pi.sh`; captured implementation findings | Source/script/config/CI review recorded | Installer/transfer code issues remain; later installation freeze | Complete audit; findings open |
| 06 | Quick Start and installation update | Proposed changes were selectively rolled back by owner decision | Step 06 and rollback report record post-05B restoration | Installation work remains frozen | Deferred by owner |
| 07 | User Guide and standalone behavior | Expanded practical explanations and local-operation framing | Documentation/source review recorded | No procedures executed on a device | Complete |
| 08 | External AI-agent workflows | First-client, roles, permissions, multiple agents and notification limits | Source/contract review recorded | No independent bridge validation; STEP08-IMPL-01 open | Complete; engineering finding open |
| 09 | Skins and appearance | Confirmed selection, built-in inventory, appearance and lease semantics | Source/config review recorded | SVGs remain illustrations; no renderer/browser check | Complete |
| 10 | Architecture and runtime | Updated architecture, lifecycle, state and output-arbitration explanations | Source review and strict build recorded | No runtime or browser execution | Complete |
| 11 | Hardware and subsystems | Clarified historical CCS811 versus controller ENS160/AHT21 | Source/history/config review recorded | Installer summary remains stale; physical validation not repeated | Complete; PHOS-DOC-009 open |
| 12 | APIs and protocols | MCP/REST inventories, MQTT status and security-path distinctions | Current source and contract review recorded | No live protocol calls; security findings open | Complete audit; findings open |
| 13 | Developer workflows | Developer entry path, tools, testing and extension boundaries | Metadata/source/CI inspection recorded | Python support mismatch remains unresolved | Complete; PHOS-DOC-003 open |
| 14 | Diagram semantics and visual audit | Established palette and corrected role classes in selected diagrams | Source palette, diagram source and contrast arithmetic recorded | No browser, Mermaid renderer, screen-reader or user study | Complete audit; visual validation open |
| 15 | Deduplicate and establish canonical references | Reviewed overlap groups; consolidated one redundant Web Admin detail group; retained audience-specific context | Static analysis, strict build and diff validation reported | Report contains a page-inventory statement corrected by this audit; broad duplication remains | Complete; reassessed in §18 |
| 16 | FAQ and troubleshooting | Added 10 FAQs, 11 symptom cases and sanitized reporting guidance; disclosed transcript privacy behavior | Source/documentation review and strict build recorded | No inference/runtime tests; STEP16-PRIV-01 open | Complete; privacy review open |

## 5. Information architecture assessment

The current tree satisfies the agreed two-section model: the two audience-oriented headings are **User Guide** and **Technical Documentation**, with **Home** separate. The User Guide favors tasks and operational meaning; Technical Documentation contains contracts, implementation boundaries, parameters and source-level detail. Navigation targets are unique and the section counts remain those reported by Step 03/15.

Some boundary cases remain. `docs/developer-quickstart.md` is a first MCP-client workflow, not local PHOS development onboarding; its content and links explain that role. A few User Guide subsystem pages include technical semantics to prevent users from misreading unavailable data. Current-state, roadmap and release records necessarily overlap at a summary level, but their intended time horizons differ. No navigation change is recommended in this final audit. If owners later revisit placement, first review the audience and title of `docs/LICENSE_AUDIT.md` and the role of the two published audit-summary pages; they are currently valid, intentionally navigated pages rather than a build accident.

## 6. User Guide completeness and practical journeys

The User Guide now has an entry path for understanding PHOS and its independent operation; hardware overview and BOM; the operational Web Admin; supported expressions and local behavior; Vision, Voice, deterministic commands, environmental and motion semantics; external-agent onboarding; skin selection and appearance; use cases; FAQ and subsystem troubleshooting. Coverage is strongest for product identity, agent roles/permissions, physical-data limitations, actual Web Admin terminology, and visual/appearance behavior. Task prerequisites and expected results are better represented, but not uniform across every page.

| Area | Canonical reference | Coverage and accuracy | Remaining user gap |
|---|---|---|---|
| Minimum and optional hardware | `hardware-overview.md`, `hardware-bom.md`; technical detail in `hardware.md` | Evidence-bounded Pi 3/display baseline; required/optional items are distinguished | Exact panel revision, base power/storage BOM, Pi 4/5 compatibility and complete physical validation are not established. |
| Standalone operation | `discover.md`, `features.md`, `how-phos-works.md` | Explains useful local behavior without an external agent | Does not substitute for the frozen installation path. |
| Web Admin and lifecycle | `web-admin-overview.md`, `web-administration.md` | Actual controls, CSRF/session boundaries, Save/Reload/Restart distinctions | No device-level execution was performed in Step 17. |
| Expressions and local behaviors | `vision-expressions.md`, `features.md`, `use-cases.md` | Supported behavior is separated from general AI claims | Users may need technical page links for some semantic terminology. |
| Vision | `vision-expressions.md`; technical `vision.md` | Availability versus interpretation, optional camera/model boundaries and failure cases | No live camera/model accuracy validation. |
| Voice and deterministic commands | `voice.md`, `voice-commands.md`; technical `tts.md` | Finite capture, local deterministic command separation, STT/TTS limitations, transcript privacy | Physical microphone, model and speaker workflow not tested; privacy finding open. |
| Environmental and motion data | `environmental-awareness.md`, `motion-awareness.md` | Optional sensors, unavailable/freshness semantics and controller-backed ENS160/AHT21 distinctions | No sensor data/hardware check; eCO₂ is an estimate, not direct NDIR measurement. |
| Agent setup and first client | `mcp-overview.md`, `developer-quickstart.md`; technical `mcp.md` | Clear roles, credentials, permissions, network path and initial read/action | Named external client / MCP Bridge interoperability is not independently validated. |
| Multiple agents and shared output | `mcp-overview.md`, `skins/installing.md`; technical architecture | Explains shared PHOS resources and lease/permission boundaries | Current open MCP subscription metadata concern remains. |
| Skin and appearance | `skins/index.md`, `skins/built-in.md`, `skins/installing.md` | Four IDs and Global Appearance / Follow Active Agent concepts are documented | SVGs are static illustrations, not runtime captures; no browser rendering review. |
| FAQ and troubleshooting | `discover.md`, `vision-expressions.md`, `voice.md`, `hardware-controller.md`, `skins/troubleshooting.md` | Ten FAQs and 11 symptom-first cases, as recorded in Step 16 | Not a substitute for installation recovery; not every integration failure has a validated recovery path. |

### User-journey walkthrough (documentation-only)

The following paths were traced through existing pages and local links; none was executed against a running PHOS device.

| Journey | Documentation path | Assessment |
|---|---|---|
| Identify minimum hardware | Hardware Overview → BOM → technical Hardware | Understandable, with physical SKU and compatibility limits clearly qualified. |
| Understand standalone behavior | Discover → Features / How PHOS Works | Clear local capability and external-agent separation. |
| Access Web Admin and inspect status | Web Admin Overview → Web Administration | Login, status and actual control names are described; no live session tested. |
| Request a supported expression | Agent overview / first-client workflow → MCP overview and reference | Request and authorization concepts are findable; acceptance is not proof of resulting output. |
| Save, Reload and Restart | Web Administration lifecycle section | Saved versus active behavior is explained; no operation executed. |
| Select a built-in skin | Skin overview → built-in catalog → installing | User procedure exists; assets are illustrative only. |
| Configure/connect an agent | MCP overview → first-client guide → MCP contract | Prerequisites, permission profiles and local/remote distinction are covered. |
| Read physical context | Agent overview → MCP physical context contract | Missing/unauthorized/stale sources are not represented as fabricated values. |
| Request physical action | Use cases / supported MCP tools | Supported semantic requests and output arbitration are documented; no live action executed. |
| Understand Voice/Vision prerequisites | Voice, Vision and deterministic commands | Optional dependencies and limitations are explained; no hardware/model validation. |
| Diagnose missing optional data | Sensor/Vision/Controller guides and FAQ | Symptom-specific status and availability checks are provided without asserting a sensor defect. |
| Understand Follow Active Agent | Skin guide and skin troubleshooting | Activity lease differs from visual-state lease; disconnect/revocation does not immediately clear it. |
| Investigate integration problems | FAQ, MCP/REST contracts, subsystem troubleshooting | Useful starting paths; external client and bridge behavior remains unverified. |

Installation was not walked through or scored as if the Step 06 rewrite had been approved. See §24 and §37.

## 7. Technical Documentation completeness

Architecture, runtime responsibilities, configuration lifecycle, provider contracts, physical context, output arbitration, voice/Vision, hardware/controller paths, skin structure, MCP, REST, MQTT, development and testing references are present. The architecture entry page describes application-service boundaries, state ownership and lifecycle; detailed subsystem guides retain their own implementation contracts. API references include operation names, parameters, security boundaries and error/availability qualifications. The developer workflow distinguishes workstation work from Raspberry Pi acceptance and identifies existing tools without claiming an unconfigured linter or formatter.

Strongest areas are architecture/data-flow explanation, physical observation semantics, MCP operation/resource documentation, REST operation inventory, and hardware/provider boundary descriptions. Remaining limitations are the open Python compatibility policy, lack of independent companion firmware and external bridge inspection, potentially stale source/package/tag version facts, and lack of live protocol or hardware validation. Source presence verifies the code shape but does not establish deployed behavior.

## 8. Product identity, agent integration and terminology

The current Home and introductory pages consistently present PHOS as a locally capable physical interface, not a general-purpose autonomous AI agent. The AI reference labels provider/agent contracts as scaffolding and conversational composition as not delivered. Deterministic local voice commands remain separate from any general LLM conversation. External models/hosts make general reasoning and workflow decisions; PHOS retains implemented local behavior, validation, authorization and physical output management. MCP notifications are cues for a client to read again; they do not automatically invoke a model.

The agent documentation distinguishes an external AI agent, model, MCP host, MCP client and PHOS MCP server. Capability discovery is described as metadata rather than permission or runtime availability. The documentation preserves separate MCP authentication/permissions, session-authenticated REST, and Web Admin session plus CSRF form behavior. No Web Admin Listen/Speak controls, per-agent enable switch, or custom permission editor are claimed. Credential rotation/revocation is documented. Multiple agents share PHOS outputs, but available permission and appearance policies constrain their interaction.

Terminology is generally consistent across “physical context,” “physical observation,” “local behavior,” “supported action request,” “skin,” “expression,” “animation,” “visual-state lease,” and “appearance activity lease.” Audience-specific simplification remains reasonable. Some advanced User Guide content still introduces provider, freshness, lifecycle or semantic terms before defining them; this is one reason PHOS-DOC-017 remains partially resolved rather than closed.

## 9. API, protocol, hardware and configuration validation

### Current source inventories

| Contract | Current source count | Documentation status | Evidence and limits |
|---|---:|---|---|
| MCP tools | 17 | `docs/mcp.md` carries the complete tool contract | `MCP_TOOL_NAMES` and registered handlers in `src/robot/mcp/server.py`; source inspection only. |
| MCP resources | 5 | `docs/mcp.md` lists URI, content, permissions and cue behavior | `MCP_RESOURCE_URIS` and registered resources; source inspection only. |
| REST operations | 30 method/path pairs across 24 paths | `docs/remote-api.md` has the operation inventory and links to OpenAPI | Counted 30 route decorators in `src/robot/web/api.py`; no server was started or requests sent. |
| MQTT | Active optional provider | `docs/mqtt.md` describes observation behavior and lifecycle | Existing source and prior Step 12 inspection; not broker-tested in Step 17. |

The MCP counts reconcile with Step 12. The REST method/path count also matches. Contract review retains distinctions among discovery, authorization, accepted action requests, runtime availability, execution, and output. Subscription and event semantics are bounded and do not claim delivery/replay guarantees.

Hardware and configuration pages distinguish required baseline from optional sources, software support from physical validation, and historical from current hardware paths. Current environmental references use local BME280/BMP280 or controller-backed ENS160/AHT21; they do not reintroduce a direct Pi CCS811 provider. YAML runtime configuration and JSON API/payload documents are not conflated. Save/Reload/Restart are differentiated. The official installer is `./scripts/install-phos.sh`; `run_pi.sh` is a fixed-target development transfer helper. These were inspected in source/docs and prior reports; no installer was run.

### Current implementation conclusions rechecked

| Conclusion | Evidence reviewed | Result / limit |
|---|---|---|
| No general conversational LLM loop is composed in production runtime | Runtime entry points and AI composition references; `docs/ai.md` | Consistent: provider/agent scaffolding exists, but production does not compose the general conversation loop. Source inspection, not runtime execution. |
| Deterministic voice commands are separate | Voice command docs and interaction/source boundaries | Consistent; no voice session executed. |
| MCP, REST and Web Admin use distinct security paths | MCP server, API blueprint and Web Admin security/report references | Consistent; the REST CSRF/session issue remains open; no security test performed. |
| No unsupported Web Admin Listen/Speak or agent permission editor is claimed | Web Admin documentation reviewed | Consistent with prior source review; UI was not launched. |
| Credential rotation/revocation is supported | Agent credential service/docs | Consistent; operation not performed. |
| Visual-state and appearance activity leases differ | Appearance activity service and architecture/skin docs | Consistent. Ordinary disconnect/revocation does not immediately clear an appearance lease; deletion path is documented to forget the lease. No lifecycle runtime test performed. |
| Four skins are `phos-default`, `minimal`, `ambient`, `aurora` | Built-in catalog and docs | Consistent; availability qualification for catalog-based Aurora remains documented. |
| Pi CCS811 support was removed; ENS160/AHT21 is controller-backed | Current provider docs/source references and Step 11 evidence | Current docs are consistent. Installer output remains stale (PHOS-DOC-009). |
| `run_pi.sh` is not the official installer | Script/docs and Step 05B report | Consistent; official installer remains `scripts/install-phos.sh`. No script executed. |

## 10. Visual documentation, palette and assets

The Step 14 palette remains present in its report and the reviewed Mermaid flowchart classes: PHOS teal/cyan (`#0F4C5C` / `#49E7FF`), external AI/model violet (`#5B21B6` / `#C4B5FD`), MCP host/client indigo (`#312E81` / `#818CF8`), hardware slate (`#334155` / `#94A3B8`), external non-agent services amber (`#78350F` / `#FBBF24`), and user interfaces blue (`#1E40AF` / `#60A5FA`). Labels and arrow semantics accompany color. The PHOS MCP server is a PHOS component, not an external AI agent. Reviewed diagrams distinguish request and data-flow roles by labels/arrows as well as color. No global theme or authentic image was changed.

Step 14 contains a diagram inventory and semantic palette, but the complete reusable visual-asset inventory and missing authentic capture acquisition plan are not sufficiently complete as a project-wide checklist. Its required visual validation limitations are explicit: no browser/Mermaid rendering, mobile review, screen-reader check, color-vision study or full contrast audit. This audit independently confirms those limits, not diagram appearance.

Current docs reference local image assets; the strict build and local-reference check found no missing local image paths. The four skin SVGs remain static illustrations, not verified runtime captures. No fabricated assets or benchmark values were added. Authentic assets still useful to acquire, with hardware revision/provenance and consent where applicable:

- Current reference-build photographs showing the Pi/display assembly, cable/power arrangement, and optional controller/sensor wiring.
- Current Web Admin screenshots for the primary status/configuration/agent/appearance workflows, with secrets and personal data removed.
- Runtime captures of each skin on the documented display, labeled with PHOS version/configuration and separated from SVG illustrations.
- A verified real-device image/video of the normal local expression and optional sensor flows, only if owners want media beyond the documented UI/hardware set.

These are recommendations, not existing evidence. External media references and online sources were not checked.

## 11. Internal links, anchors and canonical references

After the strict build, a read-only Python `HTMLParser` audit inspected generated local `href`, `src` and `link` references, target files, and element IDs for fragments. It covered **66 indexed pages**, checked **7,305 local references**, and found **0 broken local targets/fragments**. It counted **733 external references** as unverified, not successful. This is a static generated-output check; it does not follow redirects, evaluate JavaScript, check remote servers, assess link meaning, or prove that a page’s procedure is complete. MkDocs strict output itself had no missing-reference warning.

Canonical references remain present for product identity (`index.md`), standalone behavior (`discover.md`/`features.md`), hardware selection and parts (`hardware-overview.md`/`hardware-bom.md`), Web Admin (`web-administration.md`), local subsystems (their User Guide pages plus technical `vision.md`, `voice.md`, `tts.md` and controller references), agent onboarding (`mcp-overview.md` and `developer-quickstart.md`), protocol contracts (`mcp.md`, `remote-api.md`, `mqtt.md`), physical context/observation semantics (`architecture/physical-observation-model.md` and MCP reference), skin use/catalog (`skins/index.md`, `skins/built-in.md`) and implementation (`architecture.md`, `development.md`, `decisions.md`). Existing canonical sections resolve in built HTML. This selection is a useful map, not a claim that every link is editorially optimal.

## 12. Duplication and Step 15 reassessment

Step 15 recorded 24 overlap groups, 32 canonical topic references, one consolidated redundant group, three frozen groups and a net 15-word reduction. The consolidation of the Save/Reload/Restart overview table is supported: the full operational policy remains in `web-administration.md`, and the overview gives orientation with a contextual link. Short identity, hardware, agent-boundary and subsystem summaries remain necessary for independent pages. User explanations and technical contract tables serve different readers. Release history and ADR repetition is historical/contextual rather than automatically redundant.

The large-scale overlap inventory remains a useful review record, but its final inventory paragraph conflicts with current nav: it says `website-audit.md` is not published, while the current `mkdocs.yml` explicitly lists it. It also labels that page “Not published” in the table. The current build confirms it is published. This report does not modify Step 15; the corrected current fact is recorded here. `docs/LICENSE_AUDIT.md` is also explicitly in nav. Both have stable generated pages.

Residual repetition remains in high-level identity/capability summaries, current status and future roadmap summaries, hardware capability descriptions, MCP overview versus protocol reference, and Web Admin orientation versus manual. Most instances are useful or audience-specific. Further consolidation candidates should be reviewed only with context and completeness checks; a word-count reduction is not itself a quality measure. Step 17 made no content consolidation.

### PHOS-DOC-017 reassessment

Original concern: advanced terms can appear early in user-facing content, and prerequisites/expected results are uneven. Steps 04–16 improved local phrasing and task guidance in selected pages (hardware, MCP onboarding, skins, architecture, Voice/Vision and troubleshooting). The site now has clearer entry points and FAQs. However, the User Guide still mixes user-level explanation and some technical semantics; no full plain-language/accessibility review or new-user browser walkthrough was performed. **Final disposition: Partially resolved.** Remaining action: an owner-approved editorial review focused on the exact passages and task prerequisites/expected outcomes, without removing useful technical qualifications.

## 13. FAQ, troubleshooting and developer documentation

Step 16 added 10 FAQs in the existing Discover page and 11 symptom-based cases across existing Vision, voice and controller references. It also added sanitized issue-reporting guidance and privacy wording for voice transcripts. This provides findable starting diagnostics without suggesting resets, authentication bypasses or unsupported recovery. It does not replace the frozen installation troubleshooting page or establish that a device-specific recovery path has been physically validated.

Step 13’s developer baseline remains recognizable: Python venv/pytest/compileall/MkDocs and Makefile guidance, workstation versus Pi responsibilities, logging, extension boundaries and contribution workflows. It does not claim unconfigured formatting/lint/type-check/pre-commit tools. Current package metadata still declares Python `>=3.9`, while MCP/ESPHome optional dependencies are constrained to Python 3.11+ and CI evidence uses Python 3.11; the intended support contract is not established by this audit. PHOS-DOC-003 remains open.

## 14. Original finding disposition matrix

Statuses use the agreed vocabulary. “Remediation steps” refers to the documentation steps already recorded, not a claim that every issue was fixed.

| Finding ID | Original priority | Original issue | Remediation steps | Current evidence | Final status | Remaining action |
|---|---|---|---|---|---|---|
| PHOS-DOC-001 | P0 | Config guide claimed an obsolete eight-section schema/no voice settings | Step 02 corrected canonical schema guidance | Current development guide links to YAML/model; source remains canonical | Resolved | Keep the schema reference synchronized; generated contract check is optional future work. |
| PHOS-DOC-002 | P0 | `run_pi.sh` legacy JSON case can skip YAML seeding although runtime expects YAML | Step 05B documented distinction; installer/update docs remain frozen | Transfer predicate and YAML-only runtime evidence remain in Step 01/05B; no implementation changed | Implementation fix required | Separately authorize safe transfer/migration correction and targeted verification. |
| PHOS-DOC-003 | P1 | Metadata, optional extras, installer and CI disagree on Python support | Steps 02/13 clarified evidence and preserved distinction | `pyproject.toml` still says >=3.9; relevant extras need >=3.11; policy unresolved | Verification required | Maintainer selects supported policy, then aligns package, extras, installer and CI. |
| PHOS-DOC-004 | P1 | Tag/source/release version ambiguity | Step 02 corrected wording and preserved discrepancy | `git describe` reports `1.9.1-23-g6766207`; package literal is 1.9.0; release page reports 1.9.0 current | Verification required | Maintainer resolves release/tag intent and aligns records. |
| PHOS-DOC-005 | P1 | Optional camera check appeared in onboarding path | Step 02 separated optional camera check | Step 02 records correction; current general hardware path does not make camera baseline | Resolved | Keep camera prerequisites conditional. |
| PHOS-DOC-006 | P1 | No complete supported update and backup/restore procedure | Steps 05B/07 recorded safe recovery gap; Step 06 deferred | No complete, verified update/backup/restore workflow established | Deferred by owner | Request authorization after installation documentation freeze is lifted; preserve secrets boundary. |
| PHOS-DOC-007 | P1 | Environment-identifying literals in docs/script text | Step 02 redacted/neutralized editable examples; reports redact values | Documentation corrections recorded; `run_pi.sh` was protected and not rewritten; no values repeated here | Partially resolved | Separate reviewed script/history/publication hygiene action; do not expose values in reports. |
| PHOS-DOC-008 | P1 | Home Assistant tool claim conflicted with deferred capability | Step 02 corrected; later AI/architecture pages reinforce boundary | Current `docs/ai.md` says deferred/not exposed; source review found no composed integration | Resolved | Preserve current/future distinction. |
| PHOS-DOC-009 | P1 | Installer summary says CCS811 although no current direct provider/extra exists | Steps 02/11 clarified current and historical support; installer protected | Current documentation says controller ENS160/AHT21; installer output remains stale per 05B/11 | Implementation fix required | Separately authorize installer wording correction and verification. |
| PHOS-DOC-010 | P2 | `config/phos-pi.json` purpose ambiguous against YAML runtime | Steps 02–16 preserved distinction and recorded artifact | JSON runtime is not canonical; artifact remains present and no authoritative purpose is established here | Verification required | Maintainer classifies the file without treating it as supported runtime configuration. |
| PHOS-DOC-011 | P2 | Five top-level sections and duplicate nav listings | Step 03 restructured to two audience sections and separate Home | Current nav has exactly those two sections; 66 unique entries | Resolved | No nav action needed for Step 17. |
| PHOS-DOC-012 | P2 | Mermaid renderer/browser appearance unverified | Step 14 introduced semantic classes and documented limits | Source builds; no parser or browser rendering was run | Verification required | Validate rendered diagrams with existing browser/Mermaid tooling when available. |
| PHOS-DOC-013 | P2 | Significant content repeated across overviews/references/status pages | Steps 03–15 clarified page roles and consolidated one redundant group | Step 15 register has 24 groups and canonical map; useful repetition remains | Partially resolved | Future changes should target specific redundant groups only. |
| PHOS-DOC-014 | P2 | Missing authentic current UI/hardware visuals | Step 05/14 documented evidence boundaries; skin SVGs labeled illustrations | No new authentic hardware/UI captures; acquisition plan incomplete | Verification required | Acquire approved, provenance-labeled real photos/screenshots/runtime captures. |
| PHOS-DOC-015 | P2 | Release pages omitted tags 1.5/1.6 | Step 02 clarified historical status only | Current `releases.md` index still does not establish those missing release records | Verification required | Determine publication status from maintainers and add/annotate only with verified history. |
| PHOS-DOC-016 | P2 | Status duplicated across current-state/roadmap/features/contributing/releases | Steps 02/10/13/15 described roles and links | Different horizons are clearer but status summaries still overlap | Partially resolved | Maintain source-of-truth ownership and review summaries on future status changes. |
| PHOS-DOC-017 | P3 | Technical vocabulary and uneven prerequisites/results hinder users | Steps 04–16 improved selected pages and added FAQs | Better orientation and targeted guidance; no full editorial/user walkthrough | Partially resolved | Focused owner-approved clarity and accessibility review. |
| PHOS-DOC-018 | P3 | Strict build does not verify external links or browser rendering | Steps 14–17 documented limits; Step 17 checked generated local links | 7,305 local refs clean; 733 external refs/browser remain unverified | Verification required | Establish a reviewed periodic link and visual check only if maintainers authorize tooling/process. |

**Disposition totals:** Resolved 4; Partially resolved 4; Deferred by owner 1; Implementation fix required 2; Verification required 7; Unresolved / No longer applicable 0.

## 15. Engineering, security and privacy findings

These findings are not documentation defects alone. Step 17 performs no exploitability testing, privacy assessment interview, or remediation.

| ID | Component and evidence | Potential impact | Validation status | Current documentation treatment | Recommended next action |
|---|---|---|---|---|---|
| STEP08-IMPL-01 | MCP resource subscriptions: source review found subscription URI filtering/global `ResourceUpdated` publication does not apply the protected resource read permission as resource reads do. The notification exposes URI/timing metadata; later content reads remain permission-checked. | Authenticated client without content-read permission may learn limited resource-change metadata. | Source-confirmed by Step 12; no live exploit/security test. | Public MCP docs describe notification limits; detailed evidence retained in audit reports. | Separate security review of subscription authorization and notification contract. |
| STEP12-SEC-01 — REST CSRF/session review | `/api/v1` blueprint is session-authenticated and explicitly exempted from Flask-WTF CSRF; Web Admin forms retain CSRF protection. | Browser-cookie mutation threat model may differ from form routes. This report does not assert exploitability or severity. | Source-confirmed exemption; no attack test. | `remote-api.md` documents the exemption and session boundary. | Engineering/security owner reviews intended client model, session/cookie controls and CSRF policy. |
| STEP16-PRIV-01 — voice transcript privacy | `src/robot/voice/session.py` logs completed transcript text at INFO; Voice status read model includes `last_transcript`. | Speech may appear in local logs/status and in log collection or administrative observation; handling depends on deployment/log access. | Source-inspected; no live data capture or privacy impact assessment. | `voice.md` documents transcript handling; Step 16 report captures evidence. | Separate privacy/security review of logging, consent, retention, access and tests. |

Audit reports live outside the MkDocs `docs/` directory, but that placement does **not** make them confidential if later committed to a public repository. Review repository visibility and report contents before publication; do not rely on this location as an access-control boundary. No reproduction steps, personal values, credentials, or private paths are included here.

## 16. Installation freeze verification

Step 06’s report records the owner decision and selective rollback to the post-Step-05B content, including the Home Get Started destination and prior navigation label/order. Current Home still links Get Started to `discover.md`; current navigation still has the two-section structure and restored label/order recorded in the rollback report. The installation overview, detailed installation guide and configuration migration remain in their current protected locations; no Step 17 edit touched those files. Installation-related build instructions and troubleshooting remain outside this audit’s edit scope.

The rollback record and current content agree on the intended restoration. A byte-for-byte comparison against a saved post-Step-05B tree was not possible because no independent snapshot/hash is recorded in this working tree, and the repository was already dirty before Step 17. Therefore this is a consistency check against the rollback report, not a cryptographic proof of exact historical bytes. PHOS-DOC-006 and any installation-related duplicate content remain deferred until owner authorization lifts the freeze.

## 17. User Guide scoring

Rubric: 0–2 absent/fundamentally unusable; 3–4 significant gaps; 5–6 usable but incomplete; 7–8 good with identifiable improvements; 9 comprehensive and strongly supported; 10 meets all criteria with appropriate validation. The score evaluates non-installation content. Installation is separately marked deferred.

| Criterion | Score / 10 | Evidence and strengths | Weaknesses / limitations | Recommended improvement |
|---|---:|---|---|---|
| Content completeness | 8 | Broad local behavior, optional subsystems, agents, skins, hardware, FAQ | Update/backup/recovery and installation refresh deferred; hardware evidence limited | Revisit frozen installation and recovery only with owner approval. |
| Technical accuracy | 8 | Source-informed capability, freshness, permission and output qualifications | Version, Python and installer mismatches remain | Resolve implementation/policy findings before claims are treated as fully closed. |
| Language clarity | 7 | Stronger entry paths, labels, task-oriented explanations | Terms/prerequisites/results still uneven across specialist pages | Focused plain-language review (PHOS-DOC-017). |
| Information architecture | 8 | User tasks are grouped; overview/manual roles mostly distinct | Some technical detail remains in User Guide; title/role edges exist | Keep changes incremental and audience-tested. |
| Navigation | 8 | Two sections, 22 User Guide pages, unique targets | Several focused pages make breadth substantial; no browser check | Browser review when available. |
| Practical procedures | 7 | Web Admin, first-client, skin and subsystem procedures exist | No install rewrite; walkthroughs were traced, not executed | Validate task completion on current supported system when permitted. |
| Examples and use cases | 7 | Practical agent/use cases and supported request examples | No independently validated external client interoperability | Capture qualified client/version evidence when available. |
| Diagrams and visual assets | 6 | Semantic colors and local illustrations; paths resolve | No authentic current hardware/UI captures; no Mermaid/browser validation | Obtain real, provenance-labeled assets and render-check. |
| Duplication and maintainability | 7 | Canonical roles and 24-group Step 15 register; one redundant group consolidated | Status/overview summaries still recur; Step 15 inventory error | Correct inventory in future approved report/page maintenance; audit specific groups. |
| FAQ and troubleshooting | 8 | Ten FAQs, 11 symptom cases across useful guides | Not exhaustive; no runtime validation and installation remains frozen | Review against support cases, keeping unsupported workarounds out. |
| Overall maintainability | 7 | Good references, retained history, useful two-audience split | Several source-of-truth/policy findings and audit report drift | Maintain canonical links and reconcile status when facts change. |

**Overall non-installation User Guide score: 7.5/10.** This is a good and usable guide with remaining evidence, clarity and recovery limitations; it is not a claim of tested installation or device operation. **Installation readiness: Deferred by owner**, not scored as a failed Step 17 deliverable.

## 18. Technical Documentation scoring

| Criterion | Score / 10 | Evidence and strengths | Weaknesses / limitations | Recommended improvement |
|---|---:|---|---|---|
| Content completeness | 8 | Architecture, providers, physical data, APIs, configuration, subsystems and development | Companion firmware and external bridge are outside repository evidence | Keep explicit boundary and obtain upstream evidence if needed. |
| Technical accuracy | 8 | MCP 17/5 and REST 30/24 reconcile with source; boundaries are qualified | Version/Python/installer issues remain; no live or full test run | Resolve policy/version defects separately. |
| Language clarity | 7 | Contracts and distinctions are explicit | Some subsystem pages are dense and assume technical vocabulary | Improve task/context summaries without deleting contract details. |
| Information architecture | 8 | Technical reference grouped under dedicated section | Several overlapping status/architecture overviews remain | Preserve canonical ownership as documentation evolves. |
| Navigation | 8 | 43 technical targets are unique and generated | No browser/keyboard visual review | Check rendered nav in a supported browser when available. |
| Practical procedures | 7 | Development commands, API/MCP examples and configuration flows documented | Procedures are not executed in this audit; no installation test | Validate examples in a controlled environment in a separately authorized task. |
| Examples and use cases | 8 | MCP/REST payloads, workflows and error/availability semantics present | No live named-client validation; no bridge implementation inspection | Label test evidence and external compatibility precisely. |
| Diagrams and visual assets | 6 | Architecture/provider/MCP diagrams and semantic palette exist | Mermaid rendering, dark/light display and accessibility unverified | Use existing renderer/browser if available; acquire authentic media. |
| Duplication and maintainability | 7 | Canonical API/schema/architecture references identified | Some status summaries recur; Step 15 inventory discrepancy | Review drift during future source changes. |
| FAQ and troubleshooting | 7 | User diagnostics and technical error contracts cross-reference | Technical diagnostic coverage cannot prove recovery behavior | Add only source-backed cases from real support evidence. |
| Overall maintainability | 7 | Clear source-oriented technical structure and scoped references | Version/support/security/privacy findings remain open | Maintain audit trail and accurately distinguish current/historical/proposed behavior. |

**Overall Technical Documentation score: 7.4/10.** The reference set is good and relatively precise, but source inspection cannot establish deployed behavior, external interoperability, hardware correctness, complete security posture, or rendered diagram accessibility.

## 19. Before-and-after comparison and metrics

Word counts are not comparable: Step 01 did not record a reproducible corpus word-count method. Step 15 recorded only the 15-word net change in its focused consolidation. No reduction percentage is claimed.

| Metric | Original baseline | Final state | Change | Evidence / method |
|---|---|---|---|---|
| Published pages | 66 unique pages | 66 indexed pages | 0 | Step 01 page inventory vs current nav/build. |
| Navigation references | 68 references / 66 unique | 66 / 66 unique | 2 duplicate references removed | Step 01 and current flattened nav. |
| Audience structure | Five top-level sections | Home + User Guide (22) + Technical Documentation (43) | Two main audience sections established | Current `mkdocs.yml`. |
| Product identity | Mixed/ambiguous agent and local claims | Clear local physical interface / external reasoning boundary | Qualitative improvement | Current introductory/AI docs and source review. |
| API inventories | Incomplete/less consolidated | 17 tools, 5 resources, 30 REST method/path operations across 24 paths | Source-backed contract coverage improved | Current MCP constants/handlers and 30 Flask route decorators. |
| User troubleshooting | No dedicated 10-question/11-case additions | 10 FAQs, 11 symptom cases | Added in Step 16 | Step 16 report; not runtime tested. |
| Canonical references | Repeated detail and ambiguous ownership | 32 topics mapped in Step 15 | Mapping established | Step 15 matrix; current paths checked. |
| Duplicate groups | Not consistently measured | 24 identified; one redundant group consolidated; 3 frozen | Quantified, mostly intentionally retained | Step 15 register; no new edits in Step 17. |
| Visual semantics | PHOS and external agents sometimes shared violet | Six-role palette recorded and selected diagrams updated | Semantic distinction improved at source level | Step 14 source review; rendering unverified. |
| Local link integrity | External/browser validation gap | 7,305 local refs checked; 0 missing local target/fragments | Local generated output verified | Custom HTMLParser audit. |
| External links | Unverified | 733 remain unverified | No change | Not fetched or tested. |
| Hardware/browser evidence | Missing authentic UI captures and limited wiring visuals | Still missing; static SVG status explicit | No new evidence | Asset/source inspection only. |
| Original findings | 18 open findings across editorial/technical/visual issues | 4 resolved, 4 partial, 1 owner-deferred, 2 implementation fixes, 7 verification | More are clarified; unresolved issues preserved | §21 disposition matrix. |
| Corpus word count | Not measured reproducibly | Not measured reproducibly | N/A | No comparable method/baseline. |

## 20. Final build, Git and scope validation

### MkDocs strict build

Command: `.venv/bin/mkdocs build --strict`
Result: **PASS, exit code 0**.
Output: generated site at `build-site`; build completed. No documentation-specific warning or missing local reference was reported by MkDocs. Material for MkDocs printed an upstream notice about planned MkDocs 2.0 compatibility changes; this is an informational upstream notice, not a documentation warning. No dependency was changed to suppress it.

### Git and scope

The pre-Step-17 working tree was already dirty: many documentation files, `mkdocs.yml`, and the existing `docs-audit/` directory were modified/untracked before this audit began. Step 17 preserved those changes. No tracked file was edited by this step; the only Step 17 file is this new report. No Python, script, installer, firmware, driver, runtime/application configuration, model, runtime skin, application asset, test, dependency/tooling, CI, or theme file was changed by Step 17. The source and project were inspected read-only. Home/navigation/public URL content was not edited.

Command: `git diff --check`
Result: **PASS, exit code 0**. The report-specific trailing-whitespace scan also passes after removing Markdown hard-break spaces. Ordinary `git diff --check` does not include untracked files, so the report was checked separately. Prior reports were not edited by Step 17; because they were already untracked and no pre-task content hashes were recorded, this is a working-process statement, not an independent hash comparison.

## 21. Final validation evidence matrix

| Validation category | Performed | Method | Result | Remaining limitations |
|---|---|---|---|---|
| Source inspection | Yes | Read-only targeted inspection of current runtime, MCP, REST, voice, appearance, config and related docs | Important counts/boundaries reconcile except explicitly open findings | Not a complete code audit or runtime execution. |
| Existing test inspection | Yes, via prior reports and references | Reviewed previous audit claims and test references; no application suite executed | No new test evidence claimed | Tests inspected are not tests executed. |
| Newly executed application tests | No | Prohibited by Step 17 scope | None | No application behavior regression claim. |
| Static documentation review | Yes | Current nav/tree, audit reports, canonical docs and source-backed claims | 66 unique nav targets; Step 15 inventory error identified | Editorial quality remains judgment-based. |
| MkDocs strict build | Yes | `.venv/bin/mkdocs build --strict` | PASS, exit 0 | Build is not browser/render correctness. |
| Git diff checks | Yes | `git diff --check`, plus report-specific whitespace scan | PASS, see final completion output | Existing unrelated diff content is not attributed to this step. |
| Internal link/anchor validation | Yes | Read-only parser over generated HTML target paths and IDs | 7,305 local refs; 0 broken targets/fragments | Does not validate semantic correctness, redirects or external destinations. |
| Mermaid source review | Yes | Read Step 14 palette/inventory and current diagram source | Role labels/palette remain documented | Source only, not rendering. |
| Mermaid parser validation | No | No existing parser was available on PATH/resolved Node modules | Not performed | Syntax/rendering may still fail in target theme/browser. |
| Browser rendering validation | No | No existing browser/playwright/puppeteer tooling was available | Not performed | Desktop/mobile, light/dark, keyboard/screen-reader appearance remain unverified. |
| Physical hardware validation | No | No device/runtime access in this audit | Not performed | Hardware compatibility and physical results remain as prior evidence only. |
| External MCP client validation | No | No live clients launched | Not performed | External client compatibility remains unverified. |
| Live REST validation | No | No API server/request | Not performed | Source inventory only. |
| Live MQTT validation | No | No broker/device access | Not performed | Existing source/test evidence only. |
| External MCP Bridge implementation inspection | No | External implementation is outside this repository/audit scope | Not performed | Keep bridge claims qualified. |
| Companion firmware inspection | No | Firmware implementation was not independently audited here | Not performed | Hardware protocol conclusions retain prior evidence limits. |

## 22. Remaining backlog and recommended priorities

Priorities below are audit recommendations only, not approved work. Any protected/implementation work requires separate owner authorization.

### Documentation backlog

| ID | Category | Description | Evidence | Impact | Suggested priority | Required next action |
|---|---|---|---|---|---|---|
| PHOS-DOC-017 | Documentation | Finish focused plain-language, prerequisite and expected-result review | Site still has specialist terms in some user pages | User may need technical context for basic tasks | Medium | Owner review specific sections; keep useful precision. |
| PHOS-DOC-013/016 | Documentation | Continue targeted duplication/status ownership review | Step 15 has 24 groups; summary repetition remains | Drift/maintenance cost | Low | Address only verified redundant groups when adjacent content is edited. |
| STEP17-IA-01 | Documentation governance | Review audience/role labels for published audit-summary pages | Current nav publishes `Website audit` and `License audit` | User-facing nav may expose audit artifacts as ordinary reference pages | Low | Owner decides whether these public summaries are intentional; no change in Step 17. |

### Deferred installation backlog

| ID | Category | Description | Evidence | Impact | Suggested priority | Required next action |
|---|---|---|---|---|---|---|
| PHOS-DOC-006 | Deferred installation documentation | Create supported update and backup/restore guidance | Step 01 gap; installation freeze | Recovery and upgrades lack a complete documented safe path | High | Wait for explicit owner authorization to unfreeze installation docs. |
| PHOS-DOC-005 | Deferred installation documentation | Maintain clear minimum startup versus optional camera path | Step 02 corrected; frozen pages cannot be casually revised | Optional hardware could again be mistaken for prerequisite | Low | Recheck only during authorized install review. |
| STEP06-DEFERRED | Deferred installation documentation | Revisit Quick Start and frozen overview/procedure/build/migration/troubleshooting sections | Owner rollback retained Step 05B content | First-use friction remains by choice | Owner-controlled | Wait for project owner authorization; no automatic continuation. |

### Implementation and engineering backlog

| ID | Category | Description | Evidence | Impact | Suggested priority | Required next action |
|---|---|---|---|---|---|---|
| PHOS-DOC-002 | Implementation | Fix/validate `run_pi.sh` legacy JSON-to-YAML seeding edge | Step 01/05B source analysis | A deployment transfer may leave service without required YAML | High | Separate authorized code change and targeted test. |
| PHOS-DOC-003 | Implementation/policy | Resolve Python minimum support contract | Metadata/extras/CI evidence conflict | Installability and support expectations unclear | High | Maintainer decides policy; align metadata/install checks/CI separately. |
| PHOS-DOC-009 | Implementation | Correct stale installer CCS811 output | Installer text vs current provider/config support | Users may expect an unsupported direct sensor path | High | Separate authorized installer-only correction plus verification. |
| PHOS-DOC-004/015 | Release management | Resolve source/tag version and missing 1.5/1.6 publication history | Current tag ancestry, source version and release index | Release provenance ambiguity | Medium | Maintainer verifies release intent/history before editing records. |
| PHOS-DOC-010 | Configuration artifact | Classify `config/phos-pi.json` | Tracked artifact vs YAML-only runtime | Users may misread it as active profile | Low | Maintainer decides historical/test/deprecated role. |

### Security and privacy backlog

| ID | Category | Description | Evidence | Impact | Suggested priority | Required next action |
|---|---|---|---|---|---|---|
| STEP08-IMPL-01 | Security | Review per-resource authorization for MCP change subscriptions | Source-confirmed metadata concern; not live tested | Authenticated metadata disclosure possibility | High | Separate security review and contract decision. |
| STEP12-SEC-01 | Security | Review REST JSON session/CSRF policy | `/api/v1` CSRF exemption, session auth retained | Browser-cookie mutation threat model needs explicit assessment | High | Security owner reviews client model and mitigations; do not infer severity here. |
| STEP16-PRIV-01 | Privacy | Review transcript logging/status retention and access | INFO transcript log and `last_transcript` status | Personal speech may persist in logs/status | High | Privacy/security review covering consent, retention, access and test coverage. |
| PHOS-DOC-007 | Privacy hygiene | Reassess protected script/history literals without reproducing them | Step 01/02 findings; script edits prohibited | Environment-identifying information may remain in protected text/history | Medium | Separate authorized repository hygiene review; assess public exposure. |

### Visual, validation, external and governance backlog

| ID | Category | Description | Evidence | Impact | Suggested priority | Required next action |
|---|---|---|---|---|---|---|
| PHOS-DOC-012 | Visual validation | Validate Mermaid syntax/rendering in supported output | No parser/browser evidence | Diagrams may render as source or differently by theme | Medium | Use existing approved browser/parser if available; no dependency added. |
| PHOS-DOC-014 | Visual documentation | Obtain authentic hardware, UI and runtime skin evidence | Existing asset inventory; no captures | Harder hardware/UI orientation | Medium | Acquire real assets with provenance, revision and privacy review. |
| PHOS-DOC-018 | Validation | Check external links and browser output | 733 external refs not checked | Dead links/rendering defects may remain | Medium | Owner may approve a periodic existing-tool workflow. |
| STEP17-EXT-01 | External dependency | Inspect/validate companion firmware and external MCP Bridge | Not independently audited | Protocol/interoperability assumptions may not hold externally | Medium | Coordinate separate evidence review with maintainers/upstream owners. |
| STEP17-HW-01 | Hardware validation | Reconfirm reference assembly, optional sensors and controller on physical hardware | Step 17 did not run hardware | Source compatibility is not physical validation | Medium | Schedule hardware acceptance separately; do not treat this report as result. |
| STEP17-IA-02 | Audit governance | Correct the Step 15 website-audit inventory statement in a future report/maintenance change | Current nav includes website audit | Audit trail conflict can confuse page counts | Low | Preserve Step 15 unchanged; carry correction in this final report and decide later whether an erratum is warranted. |

## 23. Final documentation readiness assessment

| Area | Readiness status | Supporting evidence | Remaining blockers or limitations |
|---|---|---|---|
| User Guide excluding frozen installation | Ready with documented limitations | 22-page section, task guides, 10 FAQs, 11 cases, local link validation | No browser/user study/hardware journey; PHOS-DOC-017 remains partial. |
| Technical Documentation | Ready with documented limitations | 43-page section; contracts and architecture cross-checked against source | Open support/version/security/privacy issues; no live protocol/hardware validation. |
| Static documentation build | Ready | Strict MkDocs build passes; 66 pages generated | Upstream MkDocs 2.0 notice only; no visual claim. |
| Technical accuracy via source review | Ready with documented limitations | Key inventories and implementation conclusions reconcile with source | Source review is not complete end-to-end testing; specific open findings remain. |
| Public documentation publishing readiness | Further review required | Local links and static build clean | Published audit pages should be consciously retained; external links and browser appearance unverified; unresolved technical facts/security/privacy need owner decision. |
| Visual rendering readiness | Further validation required | Semantic palette and source-level diagrams reviewed | No Mermaid parser/browser, mobile, contrast-complete or accessibility validation. |
| Hardware validation | Further validation required | Historical/source evidence bounded in docs | No new physical acceptance. |
| External integration validation | Further validation required | MCP/REST/MQTT source references reviewed | No live client, REST request, broker, bridge or companion firmware validation. |
| Installation documentation | Deferred by owner | Step 06 selective rollback record; no Step 17 edits | Frozen until explicit owner authorization. |
| Overall initiative | Not fully complete | Steps 01–05B and 07–16 recorded; Step 06 intentionally deferred | Do not declare the initiative fully complete while the owner-deferred step remains. |

## 24. Final conclusion and next actions

The documentation initiative has materially improved orientation, audience separation, technical qualification and canonical references without changing PHOS implementation. The current static site is internally link-complete by generated-output check and passes strict MkDocs. The documentation is ready for owner review as an audit result, with limitations clearly recorded; public publishing readiness is not granted by the build alone.

Recommended next actions, in order of audit priority, are to review STEP08-IMPL-01, the REST CSRF/session finding and STEP16-PRIV-01 with the appropriate engineering/security/privacy owners; resolve Python support, version/release, transfer and stale installer facts in separately authorized work; maintain the installation freeze until explicit approval; and schedule browser/Mermaid plus hardware/external integration verification only when existing tooling and devices are available. These are recommendations, not approval to start another milestone.

Step 17 changed only this new audit report. Installation docs remain frozen and were not edited; Home, navigation and existing URLs were not edited; no implementation or CI files were changed. No application tests, runtime, browser, physical hardware, external MCP/REST/MQTT client, or companion firmware were executed. No commit or publication was created.
