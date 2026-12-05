# PHOS Home Page, Product Identity and Conceptual Architecture — STEP 04

**Audit date:** 2026-12-03
**Repository:** `phosairobot/phos`, branch `refactor/review-documentation`
**Scope:** Home-page content and conceptual explanation only. This report is outside `docs/` and is not published by MkDocs.

## 1. Executive summary

The Home page now introduces PHOS as an open-source Raspberry Pi physical interface that combines local behavior and expressive output with optional physical sensing and controlled connections to compatible external AI agents. It distinguishes PHOS from a general-purpose AI agent, explains standalone and agent-connected use, names the documented eyes-only hardware baseline, and provides direct entry points to both documentation sections.

The previous detailed architecture flow was replaced with one compact conceptual Mermaid diagram. It shows physical inputs and outputs, PHOS, a compatible MCP host/client, and an external agent; labeled arrows distinguish observations, context, supported output, and supported action requests. Existing logo and video demonstrations are retained. The page links to existing guides for implementation and setup details rather than repeating them.

The update is confined to `docs/index.md` and this report. Step 01, Step 02, and Step 03 reports, all previously corrected documents, and the two-section MkDocs navigation are preserved. No application or infrastructure changes were made.

## 2. Previous Home page assessment

The former page had useful brand assets and contextual links, but it required a reader to scan several overlapping explanations before understanding the product boundary. Its hero emphasized connection to agents without making standalone use equally visible. It described PHOS as a “bidirectional physical I/O layer” and moved quickly into MCP, provider names, resource notifications, authorization profiles, and implementation details.

It also contained a detailed provider-to-ingress-to-MCP flow, a separate distributed physical context section, a multi-agent access/security explanation, a capability-card set, hypothetical use cases, a starter table, an ecosystem table, and a final social/repository paragraph. Several parts repeated or exceeded the role of the existing `discover.md`, `features.md`, `how-phos-works.md`, `mcp-overview.md`, `mcp.md`, hardware guides, and User Guide entry point. The two authentic video demos and neon PHOS logo were useful and are retained.

The previous page’s useful technical information was not silently discarded: subsystem and protocol detail remains in the existing technical references, while the Home now links to the relevant overview or guide. Step 04 did not edit those other pages.

## 3. Revised product positioning

The headline is **“Give AI agents a physical presence.”** The supporting brand line remains **“Eyes, voice and senses for AI agents.”** The description now states that PHOS is an open-source Raspberry Pi project connecting compatible AI agents with physical context and supported actions, while also running local behaviors without an agent.

The page explicitly clarifies that PHOS is not a general-purpose AI agent or a replacement for one, does not require a particular AI provider, and retains local behavior independently of external-agent reasoning. It does not claim universal client compatibility, unrestricted hardware control, or an end-to-end conversational AI system.

The model is grounded in the current repository: local runtime composition and behavior are described in `docs/discover.md`, `docs/how-phos-works.md`, `docs/features.md`, and `docs/architecture.md`; MCP tools, context, and permission checks are described in `docs/mcp-overview.md` and `docs/mcp.md`; implementation boundaries reside in `src/robot/main.py`, `src/robot/mcp/server.py`, and `src/robot/services/agent_permissions.py`.

## 4. New Home page structure

The page is arranged for a first-time visitor:

1. A short hero with the existing logo, headline, supporting line, description, **Get Started** link to `discover.md`, and **Technical Documentation** link to `architecture.md`.
2. **What is PHOS?** — a plain-language product definition, provider-neutral positioning, and an initial introduction to MCP only after the agent connection is explained.
3. **Perceive, react and express** — three concise capability cards with links to the existing capability and interaction guidance.
4. **PHOS and AI agents** — local responsibility, external reasoning, checks before execution, and the new high-level diagram.
5. **Two ways to use PHOS** — standalone and agent-connected modes with explicit limitations.
6. **Start with the essentials** — the documented minimum baseline and a brief distinction between optional hardware.
7. **See PHOS in action** — the two existing authentic videos and a channel link.
8. **Explore the documentation** — two cards with the exact Step 03 labels, followed by concise open-source repository links.

The page remains a discovery surface, not an installation manual or architecture reference. It contains no installation commands, BOM table, configuration examples, protocol schemas, or implementation-class diagrams.

## 5. PHOS versus external AI agent responsibilities

The page summarizes the boundary as: **“The agent reasons and decides. PHOS provides physical context, runs local behaviors and handles supported, authorized physical requests.”**

It explains that PHOS collects and interprets configured physical information; a compatible MCP host/client makes supported context available to an external agent; and the agent and host decide how to use it. If they request an exposed action, PHOS validates it against identity and permissions before delegating to its local runtime. The external agent does not directly access PHOS sensors, drivers, or GPIO. Local behavior does not wait for agent reasoning.

This is consistent with the permission-checked MCP facade and application-service boundary. A context update alone is explicitly not described as an automatic agent invocation. Deeper interaction and security semantics remain linked to `mcp-overview.md`, `mcp.md`, and `architecture.md`; no duplicated responsibility matrix was added.

## 6. Conceptual diagram changes

The previous detailed Home diagram showed native adapters, a controller protocol, MQTT ingress, semantic context, resources, update notifications, tools, services, and runtime outputs. That diagram was too implementation-oriented for the landing page; relevant detail remains in `how-phos-works.md`, `architecture.md`, `mcp-overview.md`, and the hardware references.

The replacement Mermaid diagram has five conceptual nodes: physical inputs, PHOS on Raspberry Pi, physical outputs, a compatible MCP host/client, and an external AI agent. Its arrows are labeled:

- physical inputs to PHOS: observations;
- PHOS to physical outputs: supported output;
- PHOS to the client: physical context;
- client to PHOS: supported action request;
- client and agent: agent interaction.

An adjacent paragraph provides an equivalent text explanation, so color or diagram rendering is not the sole carrier of meaning. The diagram does not show direct external hardware control, unrestricted access, automatic agent reasoning, or an AI model running within PHOS. The existing MkDocs Mermaid fence support was reused; no plugin or asset was added.

## 7. Operating modes

**Standalone mode** describes local animated eyes and supported local behaviors, including touch and configured sensor responses. It states that voice commands require microphone and speech services, speech output requires an output device and configured provider, and optional devices add corresponding features. It explicitly avoids claiming that all features work offline.

**Agent-connected mode** describes a compatible MCP host/client exposing PHOS context and supported action requests to an external agent. It states that compatibility depends on the client and connection path, and that connecting an agent does not provide continuous conversation/listening, unrestricted control, or automatic reasoning after sensor updates. The existing first-client guide remains linked.

The descriptions follow `docs/discover.md`, `docs/features.md`, `docs/voice-commands.md`, `docs/mcp-overview.md`, and `docs/mcp.md`. Conversational LLM operation, wake-word activation, and continuous listening remain documented as deferred in the existing feature and roadmap material and are not presented as available.

## 8. Capability claims and supporting repository evidence

| Home claim | Repository evidence / qualification |
|---|---|
| Raspberry Pi local runtime, animated eyes and local behavior | `docs/build-phos.md`, `docs/installation.md`, `docs/discover.md`, `config/phos.yaml`, and runtime composition in `src/robot/main.py`. |
| Minimum documented eyes-only baseline is Pi 3, 800×600 display, active graphical desktop | `docs/build-phos.md` and `docs/installation.md`; no wider Pi 4/5 support claim is made. Network is needed for installation/updates, not asserted as needed for installed local eyes. |
| Sensors and local perception depend on configured supported hardware/features | `docs/hardware-overview.md`, `docs/features.md`, `docs/vision.md`, environmental and motion guides, and provider configuration. No particular sensor is implied as part of the minimum baseline. |
| Local touch behavior is supported | `docs/discover.md`, `docs/features.md`, `src/robot/ui/touch.py`, and current touch/interaction tests. It is stated as a supported local behavior, not as universally available without a touch-capable display. |
| Voice features have hardware/service prerequisites | `docs/voice.md`, `docs/voice-commands.md`, and `docs/installation.md`; microphone, output device, and configured services are described as prerequisites. No continuous listening or conversational LLM pipeline is claimed. |
| MCP clients can read supported context and request exposed operations | `docs/mcp-overview.md`, `docs/mcp.md`, and `src/robot/mcp/server.py`. The Home qualifies connection compatibility and does not name a required AI provider. |
| PHOS checks identity/permissions and mediates execution | `docs/mcp.md`, `docs/architecture.md`, `src/robot/mcp/server.py`, and `src/robot/services/agent_permissions.py`. The Home makes no guarantee of physical success when an output or provider is unavailable. |
| Speech and LED outputs are optional/configured | `docs/features.md`, `docs/voice.md`, `docs/tts.md`, `docs/hardware-controller.md`, and configuration. LED output is explicitly described as optional and controller-backed. |

The page avoids claims of facial identification or emotion knowledge. It does not say all MCP clients are supported, that external events automatically invoke agents, or that all hardware configurations have been physically validated. These qualifications are consistent with the Step 01/02 findings and current feature-status pages.

## 9. Existing visual assets preserved or reused

- The authentic `docs/assets/images/neon_phos_logo.png` hero asset and its existing alt text remain.
- Both existing `youtube-nocookie.com` video embeds are retained with their IDs, iframe titles, lazy loading, privacy-enhanced host, and accessible captions. Captions are now concise descriptions of the demonstrations rather than broad capability claims.
- The existing responsive `.video-grid` / `.video-card` styling remains in use.
- Mermaid support already configured in `mkdocs.yml` is reused for the conceptual diagram.
- No image, screenshot, animation, external media dependency, CSS, or theme template was added.

Video playback and the diagram’s visual rendering were not browser-verified.

## 10. Content removed, summarized or retained

- **Retained and shortened:** product slogan/identity; local-versus-agent distinction; capability themes; standalone and agent-connected paths; use-case discoverability; minimum hardware; repository links; authentic videos and logo.
- **Replaced:** the technical Home flow diagram with the conceptual diagram described above.
- **Removed from Home because existing docs are the appropriate source:** detailed sensor/provider ingress and provenance, Native API/MQTT details, MCP subscriptions and notification behavior, multi-agent identity profiles and permissions, camera snapshot permissions, detailed device stack, and hypothetical build examples. Corresponding references remain in `docs/how-phos-works.md`, `docs/mcp-overview.md`, `docs/mcp.md`, `docs/esphome-native-api.md`, `docs/mqtt.md`, `docs/vision.md`, and `docs/use-cases.md`.
- **Condensed:** the hardware component list became a distinction between the documented baseline and optional categories; exact parts and assembly remain in `hardware-overview.md`, `hardware-bom.md`, `hardware.md`, and `installation.md`.
- **Repository links:** the PHOS repository, optional `phos-mcp-bridge`, and ESP32 reference firmware remain linked. Their implementation roles are not expanded into an ecosystem table on the Home page.
- **Social links:** the YouTube channel remains linked with the demonstrations. Instagram and X promotional links were removed from the landing-page ending to keep focus on product discovery and documentation; project links remain discoverable through the site metadata and repository.

No other published page was changed. No unique procedural or technical reference was deleted from the documentation set.

## 11. Internal link changes

The hero keeps the current User Guide onboarding target (`discover.md`) and technical entry target (`architecture.md`), now with the requested labels **Get Started** and **Technical Documentation**. The Home’s lower section repeats both entry points using the exact Step 03 section labels. Additional links direct readers to existing feature, hardware, standalone, first-client, MCP overview, conceptual architecture, and use-case pages. The former `#watch-phos-in-action` fragment was retained as an explicit heading ID so the existing link from `discover.md` continues to work. No future Quick Start or new page is referenced.

The Step 03 navigation configuration was not modified. Strict MkDocs build validates local references; the complete external-link set and actual deployed URLs were not crawled.

## 12. Updated original finding dispositions

Only PHOS-DOC-017 receives a Step 04 disposition change: the Home page’s own scanability and introductory language were improved, so that finding is **partially resolved for the Home page only**. Broad terminology/readability work across the docs remains deferred. PHOS-DOC-013 content duplication is not resolved by shortening this page. PHOS-DOC-011 remains resolved for navigation structure only from Step 03. All other statuses remain as recorded in Step 02.

| Finding | Current disposition after Step 04 | Step 04 effect |
|---|---|---|
| PHOS-DOC-001 | RESOLVED | Unchanged. |
| PHOS-DOC-002 | IMPLEMENTATION FIX REQUIRED (P0) | Unchanged; no installation scripts/config transfer behavior modified. |
| PHOS-DOC-003 | IMPLEMENTATION FIX REQUIRED (P1) | Unchanged; Python support/installer mismatch not addressed. |
| PHOS-DOC-004 | REQUIRES VERIFICATION | Unchanged; version/tag intent remains open. |
| PHOS-DOC-005 | RESOLVED | Unchanged. |
| PHOS-DOC-006 | DEFERRED | Unchanged; backup/restore/update/rollback guidance remains absent. |
| PHOS-DOC-007 | PARTIALLY RESOLVED | Unchanged from Step 02. |
| PHOS-DOC-008 | RESOLVED | Unchanged; no Home Assistant implementation claim was reintroduced. |
| PHOS-DOC-009 | NO LONGER APPLICABLE | Unchanged. |
| PHOS-DOC-010 | REQUIRES VERIFICATION | Unchanged. |
| PHOS-DOC-011 | RESOLVED for navigation structure only | Unchanged from Step 03; not a Step 04 content disposition. |
| PHOS-DOC-012 | DEFERRED | Unchanged; Mermaid/browser rendering remains unverified. |
| PHOS-DOC-013 | DEFERRED | Unchanged; cross-document content duplication remains. |
| PHOS-DOC-014 | DEFERRED | Unchanged; no new visuals were fabricated or captured. |
| PHOS-DOC-015 | PARTIALLY RESOLVED | Unchanged. |
| PHOS-DOC-016 | PARTIALLY RESOLVED | Unchanged; project-status duplication remains. |
| PHOS-DOC-017 | PARTIALLY RESOLVED for Home only | The Home scanability and audience framing were revised; broader editorial work remains deferred. |
| PHOS-DOC-018 | REQUIRES VERIFICATION | Unchanged; external links and browser output were not checked. |

## 13. Modified files

- `docs/index.md` — the only published documentation page modified.
- `docs-audit/step-04-homepage-product-identity.md` — this audit report, outside the published docs directory.

Preserved without modification: Step 01, Step 02, and Step 03 audit reports; Step 02 documentation corrections; Step 03 `mkdocs.yml` navigation. Existing unrelated working-tree changes were preserved. No code, tests, configuration, firmware, scripts, dependencies, CI, CSS, or theme templates were modified. No commit was created.

## 14. Validation results

| Check | Result |
|---|---|
| `.venv/bin/mkdocs build --strict` | **PASS** — documentation built successfully in 2.33 seconds. The existing MkDocs Material upstream MkDocs 2 compatibility notice was printed; it was not a build error. |
| `git diff --check` | **PASS** — no whitespace errors in tracked changes. The untracked Step 04 report was separately scanned for trailing whitespace and passed. |
| Home local links and assets | **PASS** — strict build resolved local links/assets. Generated Home HTML contains the retained `watch-phos-in-action` anchor, preserving the existing inbound link from `discover.md`. |
| Public paths / navigation | No navigation or source path was changed; the Home URL remains `index.md` under the same MkDocs settings. |
| Browser desktop/mobile/light/dark review | Not run; no browser automation tool is available in this session. |
| Video playback | Not run. |
| Hardware/MCP client verification | Not run; this is a documentation change and makes no new physical validation claim. |

## 15. Known limitations

- No real browser was used to verify hero/card layout, Mermaid rendering, video playback, keyboard behavior, mobile overflow, sidebar navigation, or light/dark presentation. A successful strict build is structural validation, not visual acceptance.
- No external link checker was run. Existing video URLs are retained but playback was not checked.
- The minimum hardware description reflects repository documentation and current configuration, not a new Pi installation or hardware test.
- Shortening the Home page does not consolidate all duplicated product, capability, status, or protocol material elsewhere in the docs.
- The Home page does not claim the open/compatibility of every MCP host or client; connection behavior remains client- and configuration-dependent.

## 16. Outstanding implementation issues

- **PHOS-DOC-002 (P0):** YAML configuration seeding/transfer in `run_pi.sh` still needs an implementation fix and deterministic validation.
- **PHOS-DOC-003 (P1):** package metadata, optional dependency markers, installer checks and CI still need one supported Python policy.
- **STEP 05B — Installation Reliability Fixes** remains required after the hardware documentation review and before a new Quick Start is finalized. It was not executed in this step.
- Release/tag ambiguity, the ambiguous JSON configuration artifact, complete recovery guidance, external links, browser/Mermaid rendering, hardware visuals, and content consolidation remain open as previously tracked.

## 17. Recommended scope for STEP 05

Proceed with the planned hardware documentation review: reconcile the minimum baseline and optional feature prerequisites across build, BOM, installation and detailed hardware pages; identify verified wiring/electrical evidence and remaining physical-validation gaps; preserve the distinction between documented support and tested hardware. Keep content ownership and navigation consistent. Schedule **STEP 05B — Installation Reliability Fixes** after that hardware review and before finalizing any Quick Start. Do not treat this Home-page update as completing those tasks.
