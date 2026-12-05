# STEP 16 — PHOS FAQ, User Troubleshooting and Technical Diagnostics

## 1. Executive summary

Step 16 reviewed the current user and technical documentation against the checked-out source and existing test files. No general FAQ page exists; the User Guide has a suitable existing entry page, `docs/discover.md`, so a concise **Common questions** section was added there rather than creating a published page or changing navigation. Ten FAQ entries answer product identity, independent operation, model invocation, PHOS and agent responsibilities, supported agent access, multiple agents, MCP client compatibility, private-network reachability, appearance leases, and anonymous presence/expression limits.

Symptom-first troubleshooting was added to the existing Vision and voice guides and the existing controller protocol guide. The entries point to existing status readouts and contracts and avoid introducing new diagnostics or speculative recovery steps. `docs/contributing.md` now explains what sanitized evidence helps with a reproducible report and directs suspected vulnerabilities to the repository’s established private reporting process.

Source inspection uncovered a privacy-relevant logging behavior: the voice session logs completed transcript text at INFO level, and the authenticated Voice API read model returns the last completed transcript. The voice privacy guidance now states this behavior and warns readers to protect and redact transcript data. No runtime change or security remediation was made. This finding is recorded for a separate engineering/security review.

Installation documentation and installation troubleshooting, Home, navigation, URLs, prior audit reports and protected assets were not changed. No application tests, runtime, API server, provider, broker or hardware were executed or contacted.

## 2. FAQ and troubleshooting baseline

The checked-out documentation has **no site-wide FAQ page**. `docs/skins/troubleshooting.md` is the only dedicated troubleshooting page; it already contains detailed skin package/catalog, Preview/Apply, appearance lease and rendering limitations. Additional practical troubleshooting exists in `docs/developer-quickstart.md`, `docs/voice-commands.md`, `docs/mqtt.md`, and `docs/web-administration.md`. Guides for vision, environment and motion describe availability and prerequisites but vary in how explicitly they present a user symptom and next check.

STEP 15 provides the canonical reference map used here. FAQ answers remain short and point to those references; detailed tool/resource schemas, REST operation inventories, hardware lists, configuration schemas and full subsystem architecture remain in their existing technical locations.

## 3. Existing documentation inventory

| Page | Audience | Existing questions/symptoms and diagnostics | Accuracy / missing expected result | Canonical reference | Step 16 action |
|---|---|---|---|---|---|
| `docs/discover.md` | Users | Standalone operation, optional features, unavailable readings, agent role; no FAQ heading | Accurate; common questions required readers to infer answers across pages | Discover for product/standalone; MCP overview for agents | Added concise Common questions section; no new page |
| `docs/features.md` | Users | Implemented/deferred capability summaries and links | Status summary, not troubleshooting | Dedicated subsystem guides; Current State/Roadmap | Inspected, unchanged |
| `docs/how-phos-works.md` | Users/integrators | PHOS/host/client boundaries and high-level flow | Accurate conceptual reference | Architecture and MCP reference | Inspected, unchanged |
| `docs/use-cases.md` | Agent users | Task examples and prerequisites | Examples are workflows, not generic troubleshooting | MCP overview and API references | Inspected, unchanged |
| `docs/web-admin-overview.md` | Administrators | Status/freshness, settings and lifecycle overview | Concise and points to canonical manual | `docs/web-administration.md` | Inspected, unchanged in Step 16 |
| `docs/web-administration.md` | Administrators | Login/CSRF, Save/Reload/Restart, saved/active state, settings, sensor status and provider errors | Broad coverage; actual labels and operational limits preserved | This manual | Inspected, unchanged |
| `docs/vision-expressions.md` | Users | Vision prerequisites, availability, camera/status checks and interpretation | Existing high-level guidance; no symptom matrix for independent states | This guide for use; `docs/vision.md` for provider details | Added three concise unavailable-observation cases |
| `docs/vision.md` | Developers | Camera/provider/model pipeline, preview and snapshot status/freshness, privacy and limitations | Detailed source-linked technical material; not a user troubleshooting page | This technical reference | Inspected, unchanged |
| `docs/voice.md` | Users/maintainers | Provider/configuration, API, logs, status, limitations and Pi evidence | Rich diagnostics but no compact symptom-led user section; privacy text omitted transcript log behavior | This guide; `docs/remote-api.md` for request/status contract; `docs/tts.md` for playback | Added four troubleshooting cases and transcript-log privacy note |
| `docs/voice-commands.md` | Users | Exact deterministic phrases, prerequisite and simple troubleshooting bullets | Accurate; distinguishes resolution from execution | This guide and `docs/voice.md` | Inspected, unchanged |
| `docs/tts.md` | Audio developers/operators | Provider unavailable errors, playback stages, logs and physical validation | Detailed technical path; not duplicated in user guide | This technical reference | Inspected, unchanged |
| `docs/environmental-awareness.md` | Users | Sensor path, status, warm-up, stale/unavailable behavior, expected readings | Accurate, including no synthetic zero and estimated eCO₂; has a try-it path | `docs/hardware.md` for wiring; manual for status | Inspected, unchanged |
| `docs/motion-awareness.md` | Users | Optional sensor, status, transient effects and expected state names | Accurate; warns that supplied config disables IMU and physical orientation matters | Hardware and architecture motion sections | Inspected, unchanged |
| `docs/hardware-controller.md` | Integrators | Protocol, controller status and recent-message diagnostics | Status mechanisms existed but had no symptom-to-check path | This page for protocol; Web Admin controller status | Added four controller/LED availability cases; no firmware claim |
| `docs/hardware.md` / `docs/hardware-overview.md` / `docs/hardware-bom.md` | Builders/integrators | Supported paths, electrical unknowns, part status and limits | Separates selection, wiring and evidence appropriately | BOM, overview and technical Hardware, respectively | Inspected; installation-related text unchanged |
| `docs/mcp-overview.md` | Agent users | Capabilities, routes, notifications, permissions, multiple agents and compatibility limits | Correctly distinguishes host/client/model; no named compatibility claim | `docs/mcp.md` for protocol | Inspected, unchanged |
| `docs/developer-quickstart.md` | MCP integrators | Connection, auth, tool/resource availability and notification troubleshooting | Useful and accurate; preserve first-client workflow | This workflow plus `docs/mcp.md` | Inspected, unchanged |
| `docs/mcp.md` | MCP developers | Transport, authentication, authorization, errors, subscriptions and security limits | Canonical technical contract | This page | Inspected, unchanged |
| `docs/remote-api.md` / `docs/api/openapi.yaml` | REST consumers | Session boundary, status/errors, operation inventory and request examples | Canonical REST behavior; session/CSRF finding is expressly open | Remote API and checked-in OpenAPI | Inspected, unchanged |
| `docs/mqtt.md` | MQTT users/integrators | Broker/provider diagnostics, freshness, mapping and end-to-end observation stages | Detailed, ordered diagnostics with bounded logging caveat | This provider reference | Inspected, unchanged |
| `docs/esphome-mqtt.md` / `docs/esphome-native-api.md` | ESPHome users | Mapping/onboarding and observation limitations | Transport-specific procedures remain separate | Each ESPHome reference and MQTT provider docs | Inspected, unchanged |
| `docs/skins/troubleshooting.md` | Skin users/authors | Discovery, manifest validation, rendering, preview/apply, deletion and leases | Extensive, specific and implementation-evidence-based | This existing page; `docs/skins/configuration.md` for fields | Inspected, unchanged |
| `docs/skins/index.md` / `docs/skins/installing.md` | Skin users | Preview/Apply, mode choice, custom skins and appearance leases | Accurate and contains activation expectations | User skin guide and skin architecture | Inspected; no installation-system text changed |
| `docs/contributing.md` | Contributors | Public issue channel and basic sanitized details | Did not enumerate useful standalone-vs-integration evidence or route security reports inline | Repository CONTRIBUTING/SECURITY policies | Expanded reporting guidance without inventing channels |
| `docs/development.md` | Contributors | Existing logs, commands, tests and security links | Commands and boundaries documented; install/runtime commands remain out of Step 16 scope | This developer guide | Inspected, unchanged |
| `docs/current-state.md` / `docs/roadmap.md` | Maintainers | Current evidence and deferred capabilities | Temporal status; not a user troubleshooting reference | Current State for present checkout; Roadmap for future | Inspected, unchanged |
| `docs/installation.md`, `docs/installation-overview.md`, installation sections elsewhere | Installers | Installation and setup troubleshooting | Frozen by owner instruction | Existing frozen pages | Read-only; no corrections made |

## 4. FAQ categories reviewed

The new Discover FAQ covers product identity, standalone/offline qualification, external-agent responsibilities, event handling, capability/authorization limits, multiple-agent shared outputs, MCP client compatibility and reachability, agent appearance timing, and anonymous Vision observations. Web Admin/voice controls and subsystem setup are answered in their authoritative guides rather than repeated in Discover.

No new FAQ page was created. FAQ inventory appears below. General development and issue reporting remains in `docs/contributing.md`, rather than a new FAQ entry.

## 5. Product identity and standalone FAQ assessment

PHOS is a locally capable physical interface, not a general-purpose autonomous AI agent. The production runtime does not compose a general conversational LLM loop. Local deterministic voice commands are distinct. PHOS owns implemented local behavior, validation, authorization and supported physical output management. External AI hosts/models supply general reasoning and workflow decisions; PHOS does not control an external agent runtime.

The basic local eyes/display and configured local behavior can operate without an external agent or continuous Internet connection. This does **not** make every optional feature offline: camera, sensors, speech, model assets, provider dependencies, cloud credentials and network access have separate prerequisites. The FAQ links to Standalone Operation and hardware guidance rather than claiming universal offline support.

## 6. General operation troubleshooting

The user guides already describe status/availability and state expectations. Missing optional functionality is not by itself a runtime defect: first determine whether the capability is implemented, enabled, configured, and currently available. Readings explicitly marked unavailable or stale are not current zero values. A visual request may be temporary and local behavior/arbitration may resolve another display state. The new FAQ and symptom tables direct users to those state distinctions; no generic reinstall/reset remedy was added.

## 7. Web Admin troubleshooting

The Web Admin manual remains authoritative and already covers the actual Basic/Advanced/Settings navigation, session/login behavior, CSRF/session-expiry recovery, status snapshots, field validation, saved-versus-active configuration, and Save/Reload/Restart effects. The lifecycle distinction remains: Save persists validated configuration; Reload applies only registered reload-safe areas; Restart PHOS is the confirmed managed-service operation for restart-required changes. Some settings have specific apply behavior documented by their page.

The review preserves actual interface labels. Voice & Speech provides configuration/status, not Listen or Speak buttons. There is no per-agent enable switch or arbitrary custom permission editor. An expected missing control should be checked against the documented interface contract rather than inferred to be a rendering failure.

## 8. Display and expression troubleshooting

The new FAQ links to the existing visual semantics and agent boundaries. A requested expression may be transient; the resolved persistent source and local behavior can resume. External requests are permission-checked and use shared physical outputs. The latest request does not necessarily win because visual-source priority/arbitration remains authoritative. Appearance activity selection is separate from visual-state leases, and disconnect/revoke does not imply immediate visual restoration.

No arbitration behavior was changed. Existing user and technical visual-system/architecture references remain canonical.

## 9. Skin and appearance troubleshooting

`docs/skins/troubleshooting.md` already provides detailed actionable tables for skin discovery, catalog/package validation, rendering, LED palettes, live Preview versus Apply, deletion and agent appearance. The selected display can differ from a saved global skin under Follow Active Agent. A Preview has no countdown. Disconnecting a client or revoking a credential does not immediately clear an existing appearance activity lease; it expires under configured inactivity timing. Deleting the agent explicitly forgets its lease. These appearance leases differ from bounded visual-state leases.

The FAQ surfaces the disconnect/revocation distinction and links to the existing skin guide. Four skin IDs remain `phos-default`, `minimal`, `ambient`, and `aurora`; SVGs remain static illustrations, not verified runtime captures. No skin file or installation procedure changed.

## 10. Vision troubleshooting

The user-facing Vision guide now distinguishes three observable cases: Presence/Attention unavailable; Observed Expression unavailable while another camera-derived state exists; and a visible Camera Preview without expression data. It directs users to **Dashboard** or **PHOS Status** and the actual **Settings → Runtime → Vision** controls. Camera/tracking configuration requires Restart PHOS, while Camera Preview is separate. A missing/stale expression classification does not imply no person is present.

No individual identity, internal emotion, camera/model compatibility, or classifier performance is promised. `docs/vision.md` remains the canonical provider/model/pipeline reference. No models were downloaded and no inference was run.

## 11. Voice input and STT troubleshooting

The Voice guide now separates session start, empty/no transcript, deterministic command resolution and execution. It uses existing Voice API state and events: `enabled`, `state`, `stt_available`, `last_error`, `last_transcript`, `voice_empty_utterance`, and `voice_error`. An empty recognizer result (`last_transcript: null` without a provider error) is not falsely described as provider failure. A configured resolver does not imply execution; the exact documented phrase and separate execution enablement still apply.

Web Admin has no Listen control; listening is an explicit finite Voice API session. No wake word, continuous listening or general conversation was added. Local Vosk needs its installed model/dependency; cloud STT requires the selected service/network/credential. The existing Voice Commands page remains the exact phrase catalog.

## 12. TTS and audio playback troubleshooting

The Voice guide now distinguishes HTTP request acceptance from synthesis and playback. A `202` from `/api/v1/speak` means the main runtime accepted and scheduled the utterance; it does not prove synthesis or audible completion. The documented `409 tts_busy` and `503 tts_unavailable` semantics are linked to the detailed Remote API/TTS references. Provider selection and audio output are separate responsibilities. No cancellation/retry or Web Admin Speak control is claimed.

## 13. Environmental sensor troubleshooting

The existing Environmental Awareness guide already provides a user task path and expected result: inspect Sensors status, account for disabled-by-default optional paths, conditioning/warm-up and per-measurement freshness, and preserve partial availability. It explicitly states missing/stale/unavailable data does not become zero or create an alarm. The Web Admin manual contains sensor-specific active-vs-saved state, status categories, driver/hardware availability and eCO₂ interpretation. Those procedures were reviewed and not duplicated.

Direct Raspberry Pi CCS811 support remains removed in favor of controller-backed ENS160/AHT21. eCO₂ is an estimate, not direct NDIR CO₂. PHOS-DOC-009 remains unresolved as required.

## 14. IMU and motion troubleshooting

The existing Motion Awareness guide explains that the feature is optional, disabled in supplied configuration, and requires a supported configured MPU-6050/GY-521 path. Users are directed to Sensors status and warned that missing/stale data is not evidence that motion was detected. Orientation and confirmation timing affect expected state; no generic calibration procedure, absolute positioning or sensor fusion is claimed. The technical Hardware guide owns electrical and compatibility evidence. No new sensor procedure was justified.

## 15. Controller and LED troubleshooting

The existing Hardware Controller guide now maps symptoms to its actual status read model: **State**, **Configured device**, **Active device**, **Protocol**, **Last heartbeat**, **Capabilities**, bounded **Recent messages**, and LED output status. Added entries cover a missing connection/active device, absent protocol/capability report, absent/stale controller measurement, and unavailable LED output. Actions are limited to comparing configured and active port/status, refreshing enumerated ports, checking the configured serial settings, using a compatible protocol implementation, and reviewing the official companion firmware's own instructions.

PHOS host-side protocol/reconnect/diagnostic evidence is not proof of companion firmware, wiring, electrical assembly or physical LED behavior. The firmware repository was not independently audited, built or flashed. No pin, electrical, firmware command or reconnect guarantee was invented.

## 16. External AI agent FAQs

The FAQ explains that PHOS does not host/control an external model, agents can only use implemented and authorized operations with available capabilities, and multiple identities share physical outputs without PHOS coordinating their workflow. Capability discovery is distinct from authentication, authorization and current availability. No named external client is independently validated; client support depends on required Streamable HTTP/authentication behavior. A cloud service cannot reach a private loopback endpoint by default, and PHOS provides no cloud relay.

## 17. MCP connectivity troubleshooting

The existing `developer-quickstart.md` troubleshooting table already checks the actual Settings → Network → MCP status/endpoint, loopback reachability, Streamable HTTP support and bearer identity. A private endpoint is not directly reachable from another machine merely because the client supports MCP. The separate `phos-mcp-bridge` is independently maintained and was not audited. No direct public-Internet exposure is recommended.

## 18. MCP authentication and authorization troubleshooting

The quickstart and technical reference distinguish authentication rejection, permission denial, tool/resource discovery, capability availability and request acceptance. A listed tool can still be unauthorized or unavailable. The fixed `observer` and `standard` profiles remain; Web Admin does not expose a custom per-tool permission editor. No bypass or anonymous-mode workaround was added.

Per Step 12, MCP has 17 tools and 5 resources. The number is cited as the existing Step 12 inventory; Step 16 did not re-enumerate the endpoint contract. STEP08-IMPL-01 remains an open subscription permission finding confirmed through source inspection; troubleshooting does not describe exploit steps.

## 19. Notification and subscription troubleshooting

The existing guide explains that `subscriptions/listen` sends selected URI-only, best-effort cues; clients must read the resource again and the external host decides whether to invoke a model. There is no replay/history guarantee, and client/host orchestration is outside PHOS. No polling, retry, delivery, or automatic-recovery guarantee was introduced. STEP08-IMPL-01 remains open.

## 20. REST API troubleshooting

The Remote API and OpenAPI remain canonical for authenticated Web Admin session behavior, request schemas, registered operations, response/error contracts and examples. Unauthenticated `/api/...` requests return JSON `401`, distinct from MCP bearer authentication and Web Admin form redirects. The `/api/v1` blueprint is exempt from Flask-WTF CSRF validation, an open engineering/security review finding; documentation does not recommend disabling or bypassing controls. Step 12 records 30 REST method/path operations across 24 paths; no full inventory was duplicated here.

## 21. MQTT troubleshooting

MQTT is an active optional observation provider. The existing MQTT troubleshooting section verifies provider dependency, broker/TLS/auth/client ID, discovery approval, source availability, retained-message withholding, payload/mapping validity, freshness and authorization/removal states. Its documented bounded diagnostics follow acceptance/event/store/context/MCP projection stages; readers are told not to infer broker state from one empty array and not to log secrets or arbitrary payloads. No live broker was contacted.

## 22. Multiple-agent troubleshooting

Separate agents can share one PHOS runtime and outputs. PHOS applies each identity's permissions; external hosts coordinate competing workflows. Follow Active Agent is based on accepted-activity leases. Disconnect/revocation does not immediately clear an existing lease; timeout/reconciliation governs expiry. Agent deletion explicitly calls the appearance activity tracker to forget that agent. Appearance leases remain distinct from temporary visual-state leases. These facts are source-inspected in `src/robot/services/agent_management.py` and `src/robot/services/agent_appearance_activity.py`; no timing/arbitration code changed.

## 23. Technical diagnostics and logging

| Problem area | Existing diagnostic mechanism inspected | Limits / safe use |
|---|---|---|
| Runtime/configuration | Web Admin Diagnostics and saved/active state; `logging.level` / optional `logging.file`; startup logs | No universal command or service manager applies to every environment. Do not copy secret-bearing config. |
| Web Admin | Status/configuration pages and sanitized server messages, including CSRF/session errors | Authentication and CSRF controls remain enabled; no advice to bypass them. |
| Voice | `GET /api/v1/voice` status/events and existing session/capture/STT log categories | Completed transcript is logged at INFO and returned in status; treat as sensitive and redact. Audio debug dump is separate opt-in. |
| Vision | Dashboard/PHOS Status availability; configured provider/model status; existing preview diagnostics | No inference was run. Preview/diagnostic settings do not prove model accuracy. |
| Environmental/motion | Sensors semantic status, value age/freshness, controller-provenance fields | Missing/stale values stay unavailable; Web worker does not directly probe hardware. |
| Controller | Hardware Controller state, configured/active device, protocol, heartbeat, capabilities and bounded Recent messages | Host-side evidence only; companion firmware and physical outputs unverified. |
| MCP | Settings → Network → MCP status/endpoint and protocol errors | No named external client independently validated; notification cues are best effort. |
| MQTT | Provider Diagnostics, Topic Explorer and bounded observation pipeline logs | No live broker contact; keep credentials and arbitrary payloads out of logs/issues. |
| REST | OpenAPI and structured `error.code`/message/details contract | Session-authenticated; REST CSRF/session finding remains open. |
| Existing automated evidence | Relevant test files listed below | Tests were inspected as evidence references only; none were run for this task. |

`docs/development.md` remains the canonical developer logging guide. Exact commands were not added where the action would start the PHOS runtime, connect a provider, invoke inference, or assume a service manager. Existing `PYTHONPATH=src ... robot.main` invocation was not run.

## 24. Configuration troubleshooting

Web Admin’s canonical manual describes complete-configuration validation, stale-page revision handling, per-page Save, saved versus active values, and which actions use Reload or Restart. The supported corrective action is to correct the rejected field and follow the affected setting’s stated activation policy. No configuration reset/deletion, migration edit, or generic reinstall is recommended. YAML app configuration remains distinct from JSON API payloads.

## 25. Issue-reporting guidance

The existing GitHub issue tracker remains the ordinary reproducible-defect/improvement channel. `docs/contributing.md` now asks for PHOS version/commit, relevant Pi/OS and optional hardware, provider/config state without secrets, symptom/expected behavior, reproduction steps, sanitized errors, recent configuration changes, and whether standalone operation or an integration is affected. It warns against posting credentials, voice transcripts, audio, images or debug WAVs.

The repository `SECURITY.md` establishes GitHub Private Vulnerability Reporting and expressly forbids public issue disclosure of vulnerabilities. The documentation links to that actual private process; it does not invent an email address or response SLA. Security reporting is separate from ordinary defect reports.

## 26. Known limitations distinguished from recoverable problems

| Limitation | Affected capability | Source evidence | User impact | Documentation status | Engineering action required |
|---|---|---|---|---|---|
| No general conversational LLM composition | General AI conversation | `docs/ai.md`, `docs/current-state.md`, runtime composition | Not a recoverable configuration error | FAQ states unavailable capability | Only if separately approved roadmap scope changes |
| Deterministic limited voice command catalog; no wake word/continuous listening | Voice | Voice session/application service and command resolver; `docs/voice-commands.md` | Unsupported phrases do not resolve | Voice guide/FAQ accurately distinguish | No current defect implied |
| Transcript text is written to INFO log and exposed as last transcript in authenticated Voice API | Voice privacy/log collection | `src/robot/voice/session.py` INFO transcript log; `docs/remote-api.md` Voice status; no runtime edit | Local stdout/configured log and status can contain personal speech | Newly documented in `docs/voice.md`; finding STEP16-PRIV-01 | Separate engineering/security review of transcript logging, consent and test coverage; no fix in Step 16 |
| Optional camera/models/providers may be disabled, missing, stale or unavailable | Vision | Vision pipeline/config/provider read model | Observation may be absent without implying no person | User/technical guidance distinguishes states | Hardware/provider-specific investigation only |
| Visible expression is not identity or internal emotion | Vision | Vision semantics/read model | Classifier cannot answer identity/emotional-state questions | Repeated concise caveat retained | None |
| Local direct Raspberry Pi CCS811 is removed; controller ENS160/AHT21 path is current | Environmental | Current source and historical ADR/release references; PHOS-DOC-009 | Old references can confuse capability selection | Current guides warn; finding remains unresolved | Existing PHOS-DOC-009 reconciliation remains open |
| IMU/controller/LED code/test evidence does not establish exact assembly or field behavior | Hardware | Hardware support/evidence docs and status read models | Compatible wiring/firmware and field validation may still be needed | Explicit evidence caveats retained | Hardware acceptance when authorized |
| Companion firmware and external MCP Bridge not independently audited | Controller/MCP | Separate repositories not inspected/verified here | PHOS-side protocol evidence is not an end-to-end guarantee | Existing limitation retained | Separate review/acceptance |
| No named third-party MCP client independently validated | MCP clients | Step 08/12 reports; `mcp-overview.md` | Client support cannot be inferred from “MCP compatible” branding | FAQ and guide state no guarantee | External client validation if selected |
| MCP subscription permission finding STEP08-IMPL-01 remains open | MCP subscriptions | Source inspection and Step 12 audit | URI/timing metadata concern remains for engineering review | No exploit guidance; remains open | Separate security remediation/review |
| REST API session/CSRF finding remains open | REST mutation security | `src/robot/web/app.py` exempts REST blueprint from Flask-WTF CSRF; Step 12 | Authenticated API mutations have different path from Admin forms | Existing technical note retained | Separate engineering/security review |
| MCP cues do not invoke model, are URI-only and best effort without replay | Event orchestration | MCP docs/source | Host must reread and decide; clients can miss cues | FAQ and MCP guide state this | No PHOS-side guarantee claimed |
| Shared physical outputs and priority/lease behavior can appear to override one agent | Multi-agent/appearance | Visual arbitration and appearance activity services | One request may not remain visible; disconnect/revoke does not instantly clear appearance lease | FAQ links to canonical details; deletion clears activity lease | No arbitration change |
| Skin SVG previews are static; static preview has documented renderer/catalog limitations | Appearance | `docs/skins/troubleshooting.md`, preview implementation docs | Static image may differ from active display | Existing warnings retained | Browser/hardware validation as separately approved |
| Web Admin has no Listen/Speak buttons or custom per-agent permission editor | Web Admin | Actual interface docs/read models | Users use supported APIs/config screens instead | Explicitly preserved | None |
| PHOS-DOC-002, -003 and -009 remain unresolved; PHOS-DOC-017 partial | Installation/runtime policy/editorial | Prior reports and owner instruction | Documentation cannot imply resolution | Remains open | Separate authorized engineering/editorial work |

## 27. Troubleshooting diagram changes

No troubleshooting diagram was necessary. Existing paths are short and subsystem-specific; a shared decision flow could falsely imply a universal execution path. Existing diagrams were preserved and the Step 14 palette was not changed: PHOS teal/cyan `#0F4C5C` / `#49E7FF`; external AI violet `#5B21B6` / `#C4B5FD`; MCP host/client indigo `#312E81` / `#818CF8`; hardware slate `#334155` / `#94A3B8`; external service amber `#78350F` / `#FBBF24`; user interface blue `#1E40AF` / `#60A5FA`. Labels and arrow styles remain important; rendering was not tested.

## 28. FAQ inventory

| Question | Audience | Authoritative reference | Action taken | Remaining limitations |
|---|---|---|---|---|
| Is PHOS an AI agent? | Users | Discover; How PHOS Works | Added concise answer | No general LLM composition |
| Does PHOS need an agent or Internet? | Users | Discover standalone; Hardware overview | Added qualified answer | Optional feature prerequisites vary |
| Does PHOS automatically invoke a model? | Users/agent users | MCP overview notifications; Voice Commands | Added answer | External orchestration is outside PHOS |
| Does PHOS control an external agent? | Users | How PHOS Works; AI strategy | Added responsibility boundary | Client/host products vary |
| Can an agent control any device? | Agent users | MCP capability/permission reference | Added answer | Capability and runtime availability vary |
| Can multiple agents share one device? | Agent users | MCP multiple agents; skin appearance | Added answer | Shared physical outputs; host coordination required |
| Does every MCP client work? | Integrators | Quickstart; MCP client transport matrix | Added compatibility limitation | No named client validated |
| Can a cloud agent reach private PHOS? | Integrators | MCP client routes | Added loopback/network qualification | PHOS has no cloud relay |
| Does disconnect/revocation immediately release appearance? | Agent users | Skin activation/lease reference | Added answer, including deletion distinction | Lease expiry depends on configured timeout |
| Does PHOS identify people or infer feelings? | Users | Vision user guide | Added answer | Visible expression is uncertain/non-clinical |

## 29. Troubleshooting matrix

| Symptom | Possible verified cause | Diagnostic mechanism | Supported corrective action | Expected result | Canonical reference |
|---|---|---|---|---|---|
| Basic eyes work, but an optional feature does not | Optional hardware/provider/config is absent or disabled | Feature-specific availability/status, not general “robot running” status | Enable/configure its documented prerequisite; do not infer universal offline support | Only the configured available capability appears | Discover; hardware overview |
| Requested expression is not persistent | Temporary reaction or another higher-priority visual source | Controls state/source and visual status | Check the selected persistent source and documented behavior timing | Persistent source/local behavior can resume | Visual system; How PHOS Works |
| Web Admin cannot be reached | Network/bind/port or disabled listener are possible; cause must be checked, not assumed | Existing configured address, Diagnostics/status and documented host settings | Follow existing Web Admin access guidance; do not expose listener publicly or reset config | Browser reaches login on the configured trusted interface if listener/network are available | Web Administration |
| Web Admin login/session rejected | Wrong password, expired/restarted session, invalid form token, or login throttle | Visible form error; manual’s CSRF/session message and documented server log category | Reload page, allow same-origin cookies, sign in again; follow documented wait after throttling | Fresh session/token works when credentials and service are valid | Web Administration, “Login request rejected” |
| Configuration saves but behavior does not change | Setting is pending activation or saved page became stale | Diagnostics saved-versus-active state; page’s Save result | Follow field-specific Reload/Restart policy; reload stale editor before resubmitting | Setting becomes active only through the supported activation path | Web Administration, Save vs Reload vs Restart |
| Expected Web Admin control is absent | The interface does not provide that control | Check documented page/menu contract | Use supported API/configuration path; do not assume Listen, Speak, agent enable or custom-permission controls exist | Only documented controls are available | Web Administration; Voice; MCP overview |
| Presence/Attention unavailable | Camera/tracking disabled, missing/unavailable camera, or no current observation | Dashboard/PHOS Status availability; Vision settings | Configure supported camera/tracking and restart as required | Available observations appear; unavailable does not mean no person | Vision & Expressions; Vision |
| Expression unavailable while Presence works | Classifier/provider/model unavailable or expression observation stale | Observed Expression availability/provider/model/status | Configure supported expression path; investigate model/provider prerequisites | Classification may become available independently of Presence | Vision & Expressions; Vision |
| A skin is not listed | It is not a built-in, configured YAML catalog entry or managed skin | Available Skins/catalog validation and existing error | Import supported package or configure supported catalog; do not place arbitrary folder expecting discovery | Supported skin source appears when valid/available | Skin Troubleshooting; Skin Structure |
| Skin preview differs from live output | Static preview limitations, Preview scope, Follow Active Agent or local arbitration | Active Appearance and documented Preview/Apply mode | Check mode/effective skin; use live display for runtime comparison | Active appearance follows its documented source; SVG remains one static frame | Skin Troubleshooting; Installing and Activating Skins |
| Voice session will not start | Voice disabled, STT unavailable, or capture device unavailable | `GET /api/v1/voice`: enabled/state/stt_available/last_error; API error/event | Use explicit Voice API; verify selected input and active provider/model | A finite session starts only when capture/STT prerequisites are available | Voice; Remote API Voice capture |
| Voice ends without transcript | Empty recognizer result, too-short utterance, or provider/capture failure are distinct | `last_transcript`, `last_error`, `voice_empty_utterance` / `voice_error` event | Check microphone capture and selected STT provider/model/network/credential as applicable | Empty result remains distinct from provider error | Voice; Remote API |
| Transcript exists but command did not run | Unsupported phrase or local execution not enabled | Exact command catalog and interaction configuration | Use documented phrase and enable execution explicitly if intended | Only recognized supported commands execute | Voice Commands; Remote API |
| Speak returns 202 but no sound | Request is scheduled; synthesis/playback may not have completed | API response plus configured/active TTS and sanitized logs | Check provider and audio output; use TTS stage diagnostics | 202 is acceptance, not audible completion | Remote API Speak; TTS |
| Speak returns 409 or 503 | Already speaking (`tts_busy`) or TTS disabled/unavailable (`tts_unavailable`) | Structured API error | Wait for current utterance to finish or correct provider/output availability | Request can be accepted when prior speech ends and TTS is available | Remote API Speak |
| Environmental value missing/stale | Optional provider disabled, warming, unavailable, stale or partially available | Sensors status, age and per-measurement availability | Check matching supported source and provider; honor warm-up/freshness | Current available values appear; unavailable is not zero | Environmental Awareness; Web Administration Sensors |
| Air-quality estimate surprises user | ENS160 eCO₂ is estimated equivalent CO₂; warm-up/validity affects use | ENS160 validity/usability and freshness | Interpret eCO₂ as estimate and consult sensor guide | No direct CO₂/health guarantee is implied | Environmental Awareness; Hardware |
| Motion status missing or unexpected | Optional IMU disabled/unavailable/stale; mounting/confirmation timing influences interpretation | Sensors motion status and hardware configuration | Configure supported path; compare mounting/orientation and documented state meaning | Fresh samples can produce supported interpreted states; no absolute position is promised | Motion Awareness; Hardware |
| Controller not connected/no active port | Serial config, port selection, transport or controller report may be unavailable | Hardware Controller State/configured/active device/protocol/heartbeat | Refresh ports, compare configured serial device/baud, follow companion firmware instructions | Valid compatible session may report protocol/capabilities; not guaranteed by port presence alone | Hardware Controller |
| Controller connected but no capability/measurement | No valid capability/data report for current session or optional sensor path unavailable | Protocol, Capabilities, Recent messages and Sensors status | Verify supported `phos-hw` v1 implementation and sensor report path | Only reported supported capabilities/readings become available | Hardware Controller; Environmental Awareness |
| Controller LED output unavailable | Disconnected or LED capability not advertised | LED Output and active Capabilities status | Use controller with advertised LED capability and documented semantic path | PHOS sends supported semantic LED output only when available | Hardware Controller |
| MCP client cannot connect | Endpoint, loopback/network route or Streamable HTTP support mismatch | Settings → Network → MCP status and displayed endpoint; client transport support | Use actual endpoint from PHOS and a supported secured route | Client completes MCP initialization if reachable/compatible | Quickstart; MCP overview |
| MCP authentication rejected | Missing/invalid bearer when credential references are configured | MCP client error and configured authentication mode | Use current issued credential securely; rotate/reconfigure if revoked | Valid identity is resolved before application operation | MCP reference; Security Policy |
| MCP permission denied | Identity profile lacks operation permission | Exact `permission_denied` tool error/profile docs | Ask an administrator to configure an appropriate built-in profile if authorized | Permitted operation proceeds only if its capability is available | MCP reference |
| Tool listed but invocation unavailable/fails | Capability exists but optional prerequisite/runtime availability is absent | Tool result/error plus PHOS status/capability | Check runtime state and required hardware/provider | Discovery remains distinct from runtime availability | MCP overview/reference |
| MCP notification not received or no agent response | Client may not implement `subscriptions/listen`; cue is URI-only, best-effort; host decides model use | Client subscription state; read current resource independently | Read current resource through the client; check host orchestration | No replay/delivery/model invocation is promised | MCP reference; MCP overview |
| REST request returns 401 | No valid Web Admin session or session expired | JSON `error.code` and login session | Authenticate through Web Admin and retry with same-origin session | Authenticated request is processed under admin session rules | Remote API |
| REST request rejected | Method/path/schema/parameter or application validation may be invalid | OpenAPI contract and structured error object | Match documented operation schema; do not assume MCP auth or Admin CSRF applies to JSON API | Valid operation may be accepted; exact status is operation-specific | Remote API; OpenAPI |
| MQTT observation absent | Provider/broker/discovery/mapping/availability/freshness/authorization stage may withhold it | Connectivity → MQTT diagnostics, Discovery, mapped-source status, bounded logs | Trace the documented acceptance-to-context stages; correct the identified config/approval issue | Fresh authorized observation becomes visible only after all stages pass | MQTT Troubleshooting |
| Two agents appear to replace each other's visual output | Shared outputs and priority/arbitration; agent display selection can be temporary | Active Appearance and PHOS visual state/source | Coordinate external workflows; inspect configured mode/priority/lease | Resolved output follows PHOS policy, not last request guarantee | MCP overview; Skin activation; Architecture |
| Appearance remains after disconnect/revoke | Existing activity lease has not expired | Active Appearance lease state/remaining timing | Wait for configured expiry or another eligible higher-priority agent; deletion clears the deleted agent’s lease | Selection changes after expiry/reconciliation | Skin Troubleshooting; agent management docs |

## 30. Canonical reference usage and duplication avoided

The Step 15 matrix was used as the page ownership map. Discover holds short conceptual answers; subsystem user guides own symptoms and user checks; Web Admin, MCP, REST, MQTT, hardware, configuration and developer references retain detailed procedures/contracts. No new FAQ page or generic troubleshooting hub was added. No complete tool/resource schema, REST inventory, configuration schema, BOM, skin inventory or architecture description was copied.

## 31. Important repository evidence

| Claim | Evidence inspected | Evidence type / limitation |
|---|---|---|
| Voice transcript text is logged | `src/robot/voice/session.py` logs successful transcript text at INFO; `tests/test_voice.py` was searched for related assertions | Source inspection only; no test execution |
| Voice status exposes completed transcript and differentiated empty/error events | `docs/remote-api.md`, `src/robot/web/api.py`, voice session/status code | Source/reference inspection; no live API request |
| Speak acceptance is not playback completion | Remote API contract and application service scheduling/error branches | Source/reference inspection; no audio played |
| Vision read models can be independently available/stale | Remote API/OpenAPI contract, web status JavaScript and Vision pipeline freshness | Source inspection; no model/camera run |
| Sensors preserve unavailable/stale/warm-up rather than fabricating data | Web Admin template/read model plus sensor docs and tests such as `tests/test_web.py` | Existing tests inspected; not executed |
| Controller status exposes configured/active port, protocol, heartbeat/capabilities and bounded diagnostics | Controller service/template/status model; `src/robot/hardware/serial_controller.py` | Source inspection; no serial device contacted |
| Agent deletion clears activity lease; credential revoke does not directly forget it | `src/robot/services/agent_management.py`, `src/robot/services/agent_appearance_activity.py` | Source inspection; no live agent session |
| MCP/REST counts and security findings | STEP 12 report plus current MCP/API boundaries | Counts carried from STEP 12; REST CSRF exemption source-inspected; no security test |
| Ordinary and private security reporting routes | Root `CONTRIBUTING.md`, `SECURITY.md` | Repository policy read-only |

Relevant existing test files inspected as evidence pointers include `tests/test_voice.py`, `tests/test_tts.py`, `tests/test_api.py`, `tests/test_web.py`, `tests/test_mcp_server.py`, `tests/test_mcp_authentication_modes.py`, `tests/test_mqtt_provider.py`, `tests/test_imu.py`, `tests/test_controller_protocol.py`, `tests/ui/test_skins.py`, and `tests/vision/`. **No tests were run.** Test presence is not runtime or hardware acceptance evidence.

## 32. Updated original finding dispositions

| Finding | Step 16 disposition |
|---|---|
| PHOS-DOC-002 | Unresolved; installation/config transfer not changed. |
| PHOS-DOC-003 | Unresolved; Python/package/installer policy not changed. |
| PHOS-DOC-009 | Unresolved; no CCS811 implementation or historical-install reconciliation performed. |
| PHOS-DOC-017 | Partially addressed and still open; concise FAQs and symptom guidance help entry/diagnosis but do not complete site-wide readability/accessibility review. |
| STEP08-IMPL-01 | Preserved as open; source-inspected, no remediation or exploit instructions. |
| REST CSRF/session finding | Preserved open for engineering/security review; no implementation change. |
| PHOS-DOC-018 | Requires browser/external-link verification; strict build is not visual or external-link proof. |

## 33. New implementation finding

### STEP16-PRIV-01 — Completed voice transcript is written to runtime logs

- **Evidence:** `src/robot/voice/session.py` emits the successful transcript text at INFO level. The Voice API read model exposes `last_transcript` to an authenticated administrator, as documented in `docs/remote-api.md`.
- **Impact:** When voice input is enabled and a transcript completes, personal speech can be present in stdout or a configured log file and in the current voice status response. People collecting or sharing logs/status must treat them as sensitive. This is separate from raw-audio persistence; the normal capture path does not thereby persist audio.
- **Classification:** Confirmed privacy-relevant implementation behavior, discovered by source inspection. No exploit scenario or live data was used.
- **Documentation action:** `docs/voice.md` now states the behavior and redaction/access warning; `docs/contributing.md` excludes transcripts and audio from public issues.
- **Recommended future engineering action:** Review transcript logging level/content, intended retention/access, user notice and test coverage through the established private security reporting/review path. Step 16 makes no code change and does not claim the concern resolved.

No other new implementation defect was established during this documentation review. The known STEP08-IMPL-01 and REST CSRF/session findings remain separately tracked.

## 34. Modified and created files

- Modified: `docs/discover.md` — added ten concise FAQs in the existing user entry page.
- Modified: `docs/vision-expressions.md` — added three Vision availability troubleshooting cases.
- Modified: `docs/voice.md` — added four voice/TTS troubleshooting cases and documented transcript-log privacy behavior.
- Modified: `docs/hardware-controller.md` — added four status-based controller/LED troubleshooting cases.
- Modified: `docs/contributing.md` — expanded sanitized reproducible-report guidance and linked the existing private security process.
- Created: `docs-audit/step-16-faq-and-troubleshooting.md` — this unpublished audit report.

No prior audit report, Home page, navigation, installation page/section, configuration migration procedure, source file, script, firmware, configuration/schema, runtime asset, test, dependency, tooling, CI, CSS or JavaScript file was changed. Existing unrelated working-tree modifications were preserved.

## 35. Validation results

- `.venv/bin/mkdocs build --strict` — **PASS**; final execution result recorded before completion.
- `git diff --check` — **PASS**; final execution result recorded before completion.
- New audit report trailing-whitespace scan — **PASS** if confirmed after writing; untracked report checked separately.
- Application tests — not run, as required.
- PHOS runtime, API server, external providers/broker, camera/model and hardware — not run or contacted.
- Existing test files — inspected as source evidence only, not executed.
- Internal links/anchors — subject to MkDocs strict build; no browser link activation test.
- Working-tree baseline — captured before edits; all pre-existing changes preserved.
- Installation pages/troubleshooting, Home, navigation, URLs and Step 01–15 reports — not changed by Step 16.
- Browser and Mermaid visual checks — unavailable/not performed; build does not verify rendering.

## 36. Known limitations

The audit is based on repository docs, source and test inspection; it is not live operational diagnosis. Provider error rates, the selected hardware, user’s exact configuration and current network state were not observed. The external MCP Bridge and companion firmware remain unaudited. No named client was validated. Hardware and browser/Mermaid rendering require separate acceptance. The voice transcript logging finding remains an engineering concern, not a documentation-only resolution.

## 37. Recommended STEP 17 scope

After owner review, validate the complete two-section navigation, anchors, internal links, publication paths, frozen-file integrity, source/doc consistency and audit findings in one bounded documentation acceptance pass. Include browser desktop/mobile and Mermaid inspection only if an existing browser tool/environment is available; keep hardware acceptance separate. Reassess original findings without treating documentation changes as implementation fixes. Do not begin Step 17 automatically.
