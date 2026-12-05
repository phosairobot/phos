# PHOS Documentation Navigation Restructuring — STEP 03

**Audit date:** 2026-12-03
**Repository:** `phosairobot/phos`, branch `refactor/review-documentation`
**Baseline HEAD:** `676620741574edefab0e8b73088e8b04c8e285ff` (`Align documentation`)
**Scope:** MkDocs navigation and a minimal Home-page entry point. This report is outside `docs/` and is not published by MkDocs.

## 1. Executive summary

The public MkDocs navigation now has exactly two documentation sections, **User Guide** and **Technical Documentation**, with **Home** as the separate landing page. All 66 published Markdown pages remain present and are each referenced exactly once. No page was moved, renamed or deleted; the existing page paths and MkDocs URL convention are unchanged.

The User Guide follows an onboarding sequence from orientation, hardware and installation through use, agent connection and personalization. Technical references, subsystem internals, development guidance and project history are under Technical Documentation. The page classification is an information-architecture change only: mixed-audience pages still need future content work and no content-level audience separation is claimed.

One strictly minimal Home-page addition provides an explicit link to Technical Documentation. The previous STEP 01 and STEP 02 reports and all STEP 02 documentation corrections remain unchanged. No application, firmware, installation script, runtime configuration, dependency, test or CI file was modified.

## 2. Repository baseline

| Item | Before STEP 03 |
|---|---|
| Branch / HEAD | `refactor/review-documentation` / `676620741574edefab0e8b73088e8b04c8e285ff` |
| Working tree | Step 02 documentation edits and the untracked Step 01/02 audit reports were already present. They were preserved. `mkdocs.yml` and `docs/index.md` had no prior changes. |
| MkDocs source / output | `docs/` / `build-site/` |
| Published Markdown pages | 66, matching the Step 01 inventory. |
| Unique Markdown files referenced by navigation | 66. Two files (`mqtt.md`, `esphome-mqtt.md`) were duplicated across the previous guide and technical sections, producing 68 page references. |
| Published Markdown outside navigation | None. `docs/assets/ASSETS.md` is explicitly excluded by `exclude_docs`; root `README.md` is outside `docs/` and is not an MkDocs page. |
| Previous top-level navigation | `Home`, `User & Maker Guide`, `Developer & Architecture`, `Roadmap`, `Releases` |
| Navigation theme settings | `navigation.tabs`, `navigation.tabs.sticky`, `navigation.sections`, `navigation.top`, `navigation.footer`; preserved. |
| URL convention | MkDocs Material default directory URLs; `site_url` remains `https://phosairobot.github.io/phos/`. No redirect configuration was present or introduced. |
| Existing section landing pages | No dedicated landing page for either nav section. `docs/index.md` is the Home page; the first pages in each section remain valid pages and no placeholder was created. |

The 66-page count is unchanged from Step 01: 65 pages are assigned to the two documentation sections and `docs/index.md` remains the separate Home page. `docs/assets/ASSETS.md` remains excluded, not a published page. There is no count discrepancy.

## 3. Previous navigation structure

- **Home:** `index.md`
- **User & Maker Guide:** Start here; Build & install; Connect & configure; Skins; Perception & interaction.
- **Developer & Architecture:** Architecture & runtime; Protocols & subsystem references; Physical intelligence proposals; Extend & contribute.
- **Roadmap:** `roadmap.md` as a separate top-level entry.
- **Releases:** release index and eight listed release pages as a separate top-level group.

`mqtt.md` and `esphome-mqtt.md` appeared in both the user/maker and developer sections. STEP 03 gives each a single technical location; contextual links in content remain available for cross-audience discovery.

## 4. New navigation structure

- **Home** — `index.md`, separate from the two documentation sections.
- **User Guide**
  - Getting Started
  - Hardware & Requirements
  - Installation & Setup
  - Using PHOS
  - Connect AI Agents
  - Personalization
- **Technical Documentation**
  - Architecture
  - Hardware & Electronics
  - Software & Configuration
  - Agent Integration & APIs
  - Subsystems
  - Skin Development
  - Development
  - Project Information

The navigation does not add a standalone Reference, Community, Releases or Developers top-level group. Roadmap, releases and audits are retained under Technical Documentation → Project Information. A one-row Home table addition explicitly links to the technical section; its existing links already expose user documentation. No other Home copy was rewritten.

## 5. Complete page classification and migration matrix

Every published page is listed once. `U` / `T` in the previous location means the former User & Maker Guide / Developer & Architecture section; `R` means the former standalone Roadmap or Releases area. “Future action” is a content/audit recommendation, not work performed in STEP 03. Finding identifiers refer to STEP 01/02.

| Existing file | Current navigation | New navigation | Primary audience | URL preserved | Future action | Related finding ID |
|---|---|---|---|---|---|---|
| `docs/LICENSE_AUDIT.md` | Developer & Architecture › Extend & contribute | Technical Documentation › Project Information › License audit | Technical / maintainers | Yes | Retain archival/compliance context; link from contributor guidance. | PHOS-DOC-013 |
| `docs/ai.md` | Developer & Architecture › Architecture & runtime | Technical Documentation › Agent Integration & APIs › AI provider strategy | Technical | Yes | Keep strategy and implemented status distinct. | PHOS-DOC-008, PHOS-DOC-013 |
| `docs/api.md` | Developer & Architecture › Protocols & subsystem references | Technical Documentation › Agent Integration & APIs › API contract | Technical | Yes | Keep as REST contract reference; avoid duplicating setup material. | PHOS-DOC-013 |
| `docs/appearance/creating-skins.md` | User & Maker Guide › Skins | Technical Documentation › Skin Development › Creating a custom skin | Technical / advanced maker | Yes | Keep authoring tutorial distinct from skin activation help. | PHOS-DOC-013 |
| `docs/architecture.md` | Developer & Architecture › Architecture & runtime | Technical Documentation › Architecture › Architecture overview | Technical | Yes | Consider splitting broad architecture detail in a later content pass. | PHOS-DOC-012, PHOS-DOC-013 |
| `docs/architecture/mcp-semantic-contract.md` | Developer & Architecture › Physical intelligence proposals | Technical Documentation › Architecture › MCP semantic contract | Technical | Yes | Maintain clear proposal/current-contract status. | PHOS-DOC-013 |
| `docs/architecture/physical-intelligence-vision.md` | Developer & Architecture › Physical intelligence proposals | Technical Documentation › Architecture › Physical intelligence vision | Technical / archival proposal | Yes | Preserve as historical vision/audit, not a promise of shipped scope. | PHOS-DOC-013 |
| `docs/architecture/physical-observation-model.md` | Developer & Architecture › Physical intelligence proposals | Technical Documentation › Architecture › Physical observation model | Technical | Yes | Preserve design status and links to current implementation. | PHOS-DOC-013 |
| `docs/architecture/physical-provider-interface.md` | Developer & Architecture › Physical intelligence proposals | Technical Documentation › Architecture › Physical provider interface | Technical | Yes | Keep proposed/implemented lifecycle details distinguishable. | PHOS-DOC-013 |
| `docs/architecture/physical-world-model.md` | Developer & Architecture › Physical intelligence proposals | Technical Documentation › Architecture › Physical world model | Technical | Yes | Maintain its relationship to the observation model and MCP. | PHOS-DOC-013 |
| `docs/architecture/universal-connectivity.md` | Developer & Architecture › Physical intelligence proposals | Technical Documentation › Architecture › Universal connectivity | Technical / proposal | Yes | Retain proposal framing; do not imply universal connectivity is shipped. | PHOS-DOC-013 |
| `docs/build-phos.md` | User & Maker Guide › Build & install | User Guide › Hardware & Requirements › Build overview | User / maker | Yes | Later consolidate overlapping component detail with BOM/hardware pages. | PHOS-DOC-013, PHOS-DOC-017 |
| `docs/configuration-migration.md` | Developer & Architecture › Architecture & runtime | Technical Documentation › Software & Configuration › Configuration migration | Technical / advanced user | Yes | Keep as canonical migration reference; separately resolve installer edge. | PHOS-DOC-002 |
| `docs/contributing.md` | Developer & Architecture › Extend & contribute | Technical Documentation › Development › Contributing | Technical / contributors | Yes | Keep project status ownership aligned with roadmap/current state. | PHOS-DOC-016 |
| `docs/current-state.md` | Developer & Architecture › Architecture & runtime | Technical Documentation › Project Information › Current implementation state | Technical / maintainers | Yes | Retain as detailed implementation handoff; avoid status duplication. | PHOS-DOC-016 |
| `docs/decisions.md` | Developer & Architecture › Architecture & runtime | Technical Documentation › Architecture › Accepted decisions | Technical | Yes | Retain as decision record. | — |
| `docs/developer-quickstart.md` | User & Maker Guide › Connect & configure | User Guide › Connect AI Agents › Connect your first MCP client | User with mixed technical detail | Yes | Later simplify the initial client path and move protocol/custom-client details to tech references. | PHOS-DOC-013, PHOS-DOC-017 |
| `docs/development.md` | Developer & Architecture › Architecture & runtime | Technical Documentation › Software & Configuration › Development, configuration & testing | Technical / developers | Yes | Keep canonical schema links; Python policy implementation mismatch remains open. | PHOS-DOC-001, PHOS-DOC-003 |
| `docs/discover.md` | User & Maker Guide › Start here | User Guide › Getting Started › Discover PHOS | User | Yes | Keep concise product introduction and point to capabilities/how-it-works. | PHOS-DOC-013 |
| `docs/documentation.md` | Developer & Architecture › Extend & contribute | Technical Documentation › Development › Documentation guide | Technical / contributors | Yes | Retain contributor-facing build guidance. | PHOS-DOC-012 |
| `docs/environmental-awareness.md` | User & Maker Guide › Perception & interaction | User Guide › Using PHOS › Environmental sensors | User | Yes | Clarify prerequisites and availability/freshness as later content work. | PHOS-DOC-017 |
| `docs/esphome-mqtt.md` | User & Maker Guide › Connect & configure; Developer & Architecture › Protocols & subsystem references | Technical Documentation › Hardware & Electronics › ESPHome over MQTT | Technical / integrators | Yes | Keep distinct from Native API route; single navigation assignment removes duplication. | PHOS-DOC-013 |
| `docs/esphome-native-api.md` | Developer & Architecture › Protocols & subsystem references | Technical Documentation › Hardware & Electronics › ESPHome Native API foundation | Technical / integrators | Yes | Retain current Native API setup and authorization reference. | — |
| `docs/features.md` | User & Maker Guide › Start here | User Guide › Getting Started › Core capabilities | User | Yes | Keep the canonical user-facing implemented/deferred overview. | PHOS-DOC-008, PHOS-DOC-016 |
| `docs/hardware-bom.md` | User & Maker Guide › Build & install | User Guide › Hardware & Requirements › Hardware BOM | User / maker | Yes | Later distinguish purchase/assembly guidance from wiring detail. | PHOS-DOC-013, PHOS-DOC-014 |
| `docs/hardware-controller.md` | Developer & Architecture › Protocols & subsystem references | Technical Documentation › Hardware & Electronics › Hardware controller protocol | Technical / integrators | Yes | Retain the protocol specification. | — |
| `docs/hardware-overview.md` | User & Maker Guide › Build & install | User Guide › Hardware & Requirements › Hardware requirements | User / maker | Yes | Keep the selection summary; link detailed electrical reference. | PHOS-DOC-013 |
| `docs/hardware.md` | User & Maker Guide › Build & install | Technical Documentation › Hardware & Electronics › Sensors, controllers & wiring | Technical / advanced maker | Yes | Later split selection guidance from electrical and compatibility reference. | PHOS-DOC-013, PHOS-DOC-014 |
| `docs/how-phos-works.md` | User & Maker Guide › Start here | User Guide › Getting Started › How PHOS works | User | Yes | Preserve conceptual explanation distinct from architecture internals. | PHOS-DOC-013 |
| `docs/index.md` | Home | Home (outside both sections) | User / all visitors | Yes | No content rewrite in Step 03; explicit User Guide and Technical Documentation links added. | PHOS-DOC-011 |
| `docs/installation-overview.md` | User & Maker Guide › Build & install | User Guide › Installation & Setup › Installation overview | User | Yes | Keep as concise entry point to full procedure. | PHOS-DOC-013 |
| `docs/installation.md` | User & Maker Guide › Build & install | User Guide › Installation & Setup › Installation & setup | User / maker | Yes | Future user-guide work should add verified update/backup/recovery; Python/seed fixes precede finalized Quick Start. | PHOS-DOC-002, PHOS-DOC-003, PHOS-DOC-005, PHOS-DOC-006 |
| `docs/mcp-overview.md` | User & Maker Guide › Connect & configure | User Guide › Connect AI Agents › Agent integration overview | User with mixed technical detail | Yes | Later keep conceptual onboarding and move transport/schema detail to MCP reference. | PHOS-DOC-013, PHOS-DOC-017 |
| `docs/mcp.md` | Developer & Architecture › Protocols & subsystem references | Technical Documentation › Agent Integration & APIs › MCP protocol reference | Technical / agent developers | Yes | Retain security, tools, resources and protocol details; avoid duplicating overview. | PHOS-DOC-007, PHOS-DOC-013 |
| `docs/motion-awareness.md` | User & Maker Guide › Perception & interaction | User Guide › Using PHOS › Motion sensors | User | Yes | Clarify prerequisites and supported availability in a later content pass. | PHOS-DOC-017 |
| `docs/mqtt.md` | User & Maker Guide › Connect & configure; Developer & Architecture › Protocols & subsystem references | Technical Documentation › Hardware & Electronics › MQTT observations | Technical / integrators | Yes | Keep one canonical technical entry; contextual user links remain in prose. | PHOS-DOC-003, PHOS-DOC-013 |
| `docs/release-1.0.0.md` | Releases › PHOS 1.0.0 | Technical Documentation › Project Information › PHOS 1.0.0 | Technical / historical | Yes | Retain as historical release record. | PHOS-DOC-015 |
| `docs/release-1.1.0.md` | Releases › PHOS 1.1.0 | Technical Documentation › Project Information › PHOS 1.1.0 | Technical / historical | Yes | Preserve candidate/historical qualification. | PHOS-DOC-004, PHOS-DOC-015 |
| `docs/release-1.2.0.md` | Releases › PHOS 1.2.0 | Technical Documentation › Project Information › PHOS 1.2.0 | Technical / historical | Yes | Retain historical release record. | PHOS-DOC-015 |
| `docs/release-1.3.0.md` | Releases › PHOS 1.3.0 | Technical Documentation › Project Information › PHOS 1.3.0 | Technical / historical | Yes | Retain historical release record. | — |
| `docs/release-1.4.0.md` | Releases › PHOS 1.4.0 | Technical Documentation › Project Information › PHOS 1.4.0 | Technical / historical | Yes | Retain historical release record. | — |
| `docs/release-1.7.0.md` | Releases › PHOS 1.7.0 | Technical Documentation › Project Information › PHOS 1.7.0 | Technical / historical | Yes | Reconcile omitted tags only when release evidence is verified. | PHOS-DOC-004, PHOS-DOC-015 |
| `docs/release-1.8.0.md` | Releases › PHOS 1.8.0 | Technical Documentation › Project Information › PHOS 1.8.0 | Technical / historical | Yes | Retain historical snapshot. | PHOS-DOC-016 |
| `docs/release-1.9.0.md` | Releases › PHOS 1.9.0 | Technical Documentation › Project Information › PHOS 1.9.0 | Technical / historical | Yes | Keep source/tag version ambiguity open pending maintainer decision. | PHOS-DOC-004, PHOS-DOC-015 |
| `docs/releases.md` | Releases › Releases overview | Technical Documentation › Project Information › Releases overview | Technical / maintainers | Yes | Retain index; do not infer missing release history. | PHOS-DOC-004, PHOS-DOC-015, PHOS-DOC-016 |
| `docs/remote-api.md` | User & Maker Guide › Connect & configure | Technical Documentation › Agent Integration & APIs › REST API setup | Technical / advanced integrator | Yes | Later separate introductory remote setup from API contract if user demand warrants. | PHOS-DOC-013 |
| `docs/roadmap.md` | Roadmap | Technical Documentation › Project Information › Roadmap | Technical / project readers | Yes | Retain canonical future-scope status; avoid reintroducing duplicated status claims. | PHOS-DOC-016 |
| `docs/skins/architecture.md` | User & Maker Guide › Skins | Technical Documentation › Skin Development › Skin architecture | Technical / skin developers | Yes | Retain implementation/extension detail outside user personalization path. | PHOS-DOC-013 |
| `docs/skins/built-in.md` | User & Maker Guide › Skins | User Guide › Personalization › Built-in Skins | User | Yes | Retain visual catalog. | — |
| `docs/skins/configuration.md` | User & Maker Guide › Skins | Technical Documentation › Skin Development › Skin configuration reference | Technical / advanced user | Yes | Keep reference detail separate from activation procedure. | PHOS-DOC-013 |
| `docs/skins/index.md` | User & Maker Guide › Skins | User Guide › Personalization › Overview | User | Yes | Retain user-facing personalization overview. | — |
| `docs/skins/installing.md` | User & Maker Guide › Skins | User Guide › Personalization › Installing and Activating Skins | User | Yes | Keep procedure and link technical configuration only where needed. | — |
| `docs/skins/structure.md` | User & Maker Guide › Skins | Technical Documentation › Skin Development › Skin structure | Technical / skin developers | Yes | Retain file-layout/authoring detail for developers. | PHOS-DOC-013 |
| `docs/skins/troubleshooting.md` | User & Maker Guide › Skins | User Guide › Personalization › Troubleshooting | User | Yes | Retain user-facing issue resolution. | — |
| `docs/strategy/mcp-differentiation.md` | Developer & Architecture › Physical intelligence proposals | Technical Documentation › Architecture › MCP differentiation | Technical / historical strategy | Yes | Retain as strategy, distinct from current MCP contract. | PHOS-DOC-013 |
| `docs/tts.md` | Developer & Architecture › Protocols & subsystem references | Technical Documentation › Subsystems › TTS providers & playback | Technical | Yes | Keep subsystem scope distinct from a full conversational pipeline. | PHOS-DOC-013 |
| `docs/use-cases.md` | User & Maker Guide › Start here | User Guide › Getting Started › Use cases | User | Yes | Preserve examples and link capability constraints. | PHOS-DOC-013 |
| `docs/vision-expressions.md` | User & Maker Guide › Perception & interaction | User Guide › Using PHOS › Expressive behaviors | User | Yes | Maintain distinction between verified behavior and proposal. | PHOS-DOC-017 |
| `docs/vision-model-evaluation.md` | Developer & Architecture › Protocols & subsystem references | Technical Documentation › Subsystems › Vision model evaluation | Technical / historical evaluation | Yes | Preserve evaluation context; any future evidence refresh is a separate task. | PHOS-DOC-007, PHOS-DOC-014 |
| `docs/vision.md` | Developer & Architecture › Protocols & subsystem references | Technical Documentation › Subsystems › Vision pipeline | Technical | Yes | Retain implementation and model detail. | PHOS-DOC-005 |
| `docs/visual-system.md` | Developer & Architecture › Protocols & subsystem references | Technical Documentation › Subsystems › Display & expressions | Technical | Yes | Retain renderer and arbitration detail. | PHOS-DOC-013 |
| `docs/voice-commands.md` | User & Maker Guide › Perception & interaction | User Guide › Using PHOS › Voice commands | User | Yes | Keep local command-use instructions distinct from implementation. | PHOS-DOC-017 |
| `docs/voice.md` | User & Maker Guide › Perception & interaction | User Guide › Using PHOS › Voice (TTS & STT) | User with technical subsystem detail | Yes | Future split may separate usable voice capabilities from STT/TTS architecture. | PHOS-DOC-013, PHOS-DOC-017 |
| `docs/web-admin-overview.md` | User & Maker Guide › Connect & configure | User Guide › Using PHOS › Web Admin overview | User | Yes | Keep as a concise feature overview. | PHOS-DOC-013 |
| `docs/web-administration.md` | User & Maker Guide › Connect & configure | User Guide › Using PHOS › Web Admin manual | User / administrator | Yes | Later align procedures and details to current Web Admin workflows. | PHOS-DOC-006, PHOS-DOC-013 |
| `docs/website-audit.md` | Developer & Architecture › Extend & contribute | Technical Documentation › Project Information › Website audit | Technical / archival | Yes | Keep clearly dated and scoped as an audit snapshot. | PHOS-DOC-013 |

## 6. Page count comparison

| Measure | Before | After |
|---|---:|---:|
| Published Markdown pages | 66 | 66 |
| Page references in navigation | 68 | 66 |
| Unique navigation page paths | 66 | 66 |
| Duplicate navigation references | 2 extra references (`mqtt.md`, `esphome-mqtt.md`) | 0 |
| Pages assigned to User Guide | Former user section included duplicated pages | 22 |
| Pages assigned to Technical Documentation | Former technical plus Roadmap/Releases included duplicated pages | 43 |
| Pages outside both sections | Home: 1 | Home: 1 (`docs/index.md`) |
| Pages not represented in navigation | 0 | 0 |

The 22 + 43 + 1 split accounts for all 66 published pages. The one page outside the two sections is intentionally the requested separate Home landing page.

## 7. Published URL preservation verification

No Markdown paths were moved, renamed or deleted. MkDocs `docs_dir`, `site_url`, `site_dir` and URL-related settings were not changed. The navigation audit compared the new path set with the pre-change set recorded in STEP 01: all 66 paths are present, with no extras or missing paths. Under the existing MkDocs directory-URL convention, preserving each source path preserves each page URL. No redirects were needed or added. Strict build validation below confirms the navigation resolves to existing source pages; this does not assert that a deployed website was inspected.

## 8. Documentation accessibility verification

- Every previously navigated page remains in navigation exactly once.
- No Markdown page was intentionally hidden or orphaned.
- `docs/assets/ASSETS.md` remains excluded and is not a published page by the existing configuration.
- Root `README.md` remains repository documentation, outside the MkDocs site.
- MQTT and ESPHome-over-MQTT remain discoverable as technical references and retain existing contextual in-page links from Home and other docs.
- Home now has labeled direct entry points to the User Guide (`discover.md`) and Technical Documentation (`architecture.md`).
- Roadmap, releases, licensing and audits remain accessible under Technical Documentation → Project Information.

Structural accessibility was checked from MkDocs configuration and page-set comparison. Browser rendering and actual tab/sidebar interaction were not checked.

## 9. Mixed-audience pages requiring future content splitting

These pages were placed according to their primary task, even where current content includes secondary-audience detail. STEP 03 did not rewrite or split them.

- `docs/build-phos.md`, `docs/hardware-bom.md`, `docs/hardware-overview.md`, `docs/hardware.md`: separate purchase/assembly decisions from electrical wiring and detailed compatibility.
- `docs/installation.md`: keep the installation procedure user-first while moving script/configuration internals to technical references. Installer reliability fixes are a prerequisite to finalizing a new Quick Start.
- `docs/mcp-overview.md` and `docs/developer-quickstart.md`: retain conceptual integration and first-client connection for users; relocate custom client, transport and protocol details to Technical Documentation.
- `docs/remote-api.md`: currently placed in Technical Documentation due API/remote setup detail; a later user-oriented remote access procedure may be separated if needed.
- `docs/voice.md`: distinguish user-visible supported voice paths from low-level STT/TTS/provider architecture.
- `docs/web-administration.md`: keep operational tasks prominent and move implementation/API detail to technical material if present.
- `docs/skins/configuration.md`: placed in technical reference; link selected user-relevant options from Personalization rather than duplicating the page.
- `docs/appearance/creating-skins.md`: placed with technical skin development; its tutorial aspects may later benefit from separate beginner and authoring paths.

These are content-level audience concerns, not navigation defects, and are not marked resolved by this change.

## 10. Duplicate content requiring future consolidation

No content was removed or merged. Existing overlap remains, including product introduction (`discover.md`, `how-phos-works.md`, `features.md`, Home), build/hardware/install guidance, MCP overview/quickstart/reference, REST setup/contract, MQTT/ESPHome routes, voice/commands/TTS, Web Admin overview/manual, and status across `current-state.md`, `features.md`, `roadmap.md`, `contributing.md` and release pages. STEP 03 only removed duplicated **navigation entries** for `mqtt.md` and `esphome-mqtt.md`; it does not resolve duplicate page content or status ownership. Canonical-page/content consolidation remains future work (PHOS-DOC-013 and PHOS-DOC-016).

## 11. Remaining user onboarding gaps

- No dedicated, newly authored Quick Start was created. Existing `installation-overview.md` and `installation.md` remain in place.
- A complete verified update, backup and restore procedure remains absent (PHOS-DOC-006).
- First startup and standalone operation are covered across existing pages rather than a single end-to-end quick path.
- Hardware selection and assembly guidance still overlaps with detailed wiring and compatibility content.
- Some first-agent and voice instructions contain technical detail and may need a later audience split.
- Troubleshooting coverage is narrow (skin troubleshooting only); no general recovery guide was added.
- Step 02’s unresolved installation-script/YAML seeding and Python support issues are not fixed here; see required Step 05B sequence below.

## 12. Remaining technical documentation gaps

- Python package metadata, optional dependency markers, installer checks and CI do not yet define one consistent supported minimum (PHOS-DOC-003).
- The `run_pi.sh` YAML seeding edge remains an implementation defect (PHOS-DOC-002).
- Version/tag intent and missing release records need maintainer evidence (PHOS-DOC-004/015).
- Full backup/restore and rollback behavior is not documented or verified.
- Mermaid rendering, remote links, and actual browser appearance were not validated.
- Several architecture, status, protocol and subsystem pages remain overlapping; the technical hierarchy does not replace content review.
- No hardware, firmware or external MCP-client validation was performed for this navigation task.

## 13. Updated finding dispositions

Only PHOS-DOC-011 is addressed by this step, and only for its navigation-structure scope: navigation now has the requested two sections, Home remains separate, and duplicate navigation entries are removed. The underlying content-duplication finding PHOS-DOC-013 and the mixed/duplicated status concern in PHOS-DOC-016 remain open/partial as recorded in STEP 02.

| Finding | STEP 02 disposition | STEP 03 disposition |
|---|---|---|
| PHOS-DOC-001 | RESOLVED | Unchanged; canonical config guidance remains in place. |
| PHOS-DOC-002 | IMPLEMENTATION FIX REQUIRED | Unchanged; P0 seeding behavior not modified. |
| PHOS-DOC-003 | IMPLEMENTATION FIX REQUIRED | Unchanged; installer/Python policy not modified. |
| PHOS-DOC-004 | REQUIRES VERIFICATION | Unchanged; release/tag intent still needs maintainer verification. |
| PHOS-DOC-005 | RESOLVED | Unchanged. |
| PHOS-DOC-006 | DEFERRED | Unchanged; recovery/update guidance remains missing. |
| PHOS-DOC-007 | PARTIALLY RESOLVED | Unchanged; documentation examples were corrected in Step 02, script hygiene remains outside this step. |
| PHOS-DOC-008 | RESOLVED | Unchanged. |
| PHOS-DOC-009 | NO LONGER APPLICABLE | Unchanged. |
| PHOS-DOC-010 | REQUIRES VERIFICATION | Unchanged; ambiguous tracked config artifact not touched. |
| PHOS-DOC-011 | DEFERRED | **RESOLVED for navigation structure only**; two sections, separate Home, no repeated nav targets. |
| PHOS-DOC-012 | DEFERRED | Unchanged; diagrams/browser rendering not checked. |
| PHOS-DOC-013 | DEFERRED | Unchanged; content overlap remains. |
| PHOS-DOC-014 | DEFERRED | Unchanged; no visual evidence added. |
| PHOS-DOC-015 | PARTIALLY RESOLVED | Unchanged; release-history evidence remains incomplete. |
| PHOS-DOC-016 | PARTIALLY RESOLVED | Unchanged; repeated status content remains. |
| PHOS-DOC-017 | DEFERRED | Unchanged; no broad editorial rewrite. |
| PHOS-DOC-018 | REQUIRES VERIFICATION | Unchanged; external links and deployed rendering not checked. |

## 14. Outstanding implementation issues and required future sequence

- **PHOS-DOC-002 (P0):** fix and test YAML configuration seeding/transfer behavior in `run_pi.sh` and its deployment path. STEP 03 does not change the script.
- **PHOS-DOC-003 (P1):** decide supported Python minimum and align package metadata, extras, installer checks/smoke tests and CI.
- **PHOS-DOC-007:** site-specific deployment identifier remediation remains outside this navigation change.
- Tag/version mismatch, release-page evidence and `config/phos-pi.json` intent remain unresolved as recorded previously.

Required future remediation milestone: **STEP 05B — Installation Reliability Fixes**. Execute it **after the hardware documentation review and before the Quick Start is finalized**. It must handle the YAML seeding and Python support inconsistencies with implementation and deterministic validation. STEP 05B was not executed in this task.

## 15. Validation results

| Validation | Result |
|---|---|
| Navigation page-set audit | **PASS** — 66 published Markdown paths, 66 navigation references, 66 unique paths, no duplicates, no missing pages and no navigation targets missing from `docs/`. |
| Top-level structure | **PASS** — Home plus exactly `User Guide` and `Technical Documentation`. |
| Empty sections | **PASS** — each section and subsection has page entries. |
| Physical page changes | **PASS** — no page move, rename or deletion was made. |
| Public source URL paths | **PASS by source/config inspection** — paths and URL settings unchanged; no deployment inspection is claimed. |
| STEP 02 correction preservation | **PASS by working-tree preservation** — Step 02 edited docs were not changed by this task. Previous reports are unchanged. |
| `.venv/bin/mkdocs build --strict` | **PASS** — documentation built successfully in 2.38 seconds. MkDocs Material emitted its upstream MkDocs 2 compatibility notice; it was not a build error. |
| `git diff --check` | **PASS** — no whitespace errors in tracked changes. The new untracked report was separately scanned for trailing whitespace and passed. |
| Browser/desktop/mobile validation | Not run; no browser tooling was introduced. A successful build alone does not establish visual rendering or interaction. |
| App/Python tests or compilation | Not run; application code was not modified and this is a documentation navigation task. |

## 16. Modified files

- `mkdocs.yml` — replaced the previous five top-level navigation entries with Home plus the two requested sections; assigned each published page once.
- `docs/index.md` — added two Home table rows linking directly to User Guide and Technical Documentation. This minimal addition makes both section entry points explicit; no broader Home rewrite was performed.
- `docs-audit/step-03-navigation-restructuring.md` — this requested audit report, outside the published docs tree.

Preserved without modification: `docs-audit/step-01-documentation-audit.md`, `docs-audit/step-02-technical-consistency.md`, and all Step 02 content corrections. No files were committed.

## 17. Known limitations

- This change classifies pages and reorganizes navigation; it does not separate audiences within mixed-purpose content.
- Browser navigation, keyboard interaction, current-page selection, sidebar behavior, desktop/mobile appearance and external links were not tested.
- Existing Home links and contextual links were not comprehensively crawled; strict MkDocs build checks local source processing, not remote availability.
- Public URL preservation is inferred from unchanged source paths and URL settings, not measured against a deployed site or historical generated URL manifest.
- No physical hardware, firmware, runtime service, or external agent behavior was exercised.

## 18. Recommended scope for STEP 04

Revise the Home landing page as a separate, content-focused step: clarify the first-time user path, link the User Guide and Technical Documentation with clear labels, distinguish supported capabilities from optional/deferred paths, and streamline overlapping introductory copy. Keep public page paths unchanged and validate all cross-links. Do not start that work automatically. Before finalizing a new Quick Start, schedule **STEP 05B — Installation Reliability Fixes** after hardware documentation review as stated above.
