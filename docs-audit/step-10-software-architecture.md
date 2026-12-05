# STEP 10 — PHOS Software Architecture and Runtime Documentation

**Date:** 2026-12-03
**Scope:** documentation-only architecture and runtime review. Source and tests were inspected read-only; the PHOS runtime, application tests, deployment tools and hardware were not run.

## 1. Executive summary

Updated the published Architecture entry page to describe the checked-out runtime rather than imply that AI provider scaffolding is a composed conversational runtime. Added system context and logical responsibility diagrams, clarified adapter/application-service boundaries, state ownership and semantic physical-context flow, documented one MCP expression action path, and traced process startup, optional subsystem startup, supervision and cleanup. The activity-lease text now distinguishes temporary visual-state requests from Follow Active Agent appearance selection and records the actual disconnect/revocation behavior.

The repository already has substantial subsystem references for Core/behavior, hardware providers, Vision, voice, MCP, REST, Web Admin, configuration, and output arbitration. Those details were retained; this step did not rewrite subsystem algorithms, change navigation, add pages to the published site, or claim browser rendering. No source, configuration, script, firmware, test, dependency, CI, Home page, navigation, or installation file was changed. Earlier audit reports were preserved.

## 2. Architecture documentation baseline

| Page | Purpose / audience | Existing coverage and source accuracy | Gaps / overlap | Step 10 action |
|---|---|---|---|---|
| `docs/architecture.md` | Technical architecture entry for developers and integrators | Extensive subsystem notes and diagrams for controller, Core/behavior, overlays, physical context, agent permissions, MCP, voice, Vision, configuration, Web Admin, sensors and LEDs. Most detailed references are source-specific. | Opening diagram implied an `RobotAgent → LLMProvider` production path; runtime section was too brief to explain actual startup/composition; service boundary generalized adapter security. Cross-reference roles needed a clearer entry summary. | Updated only the overview, runtime, AI status, service boundaries, state/physical-context flow and activity lease clarification; retained detailed subsystem references. |
| `docs/architecture/physical-provider-interface.md` | Provider lifecycle and observation-ingress technical reference | Documents provider-neutral lifecycle, Core behavior registry and event-bus ingress. | Focused provider contract, not overall runtime or sensor semantics. | Inspected as linked technical reference; retained. |
| `docs/architecture/physical-observation-model.md` | Observation identity, provenance and temporal evidence | Covers current model and design boundaries. | Not a complete runtime/state guide. | Inspected as linked reference; retained. |
| `docs/architecture/physical-world-model.md` | Semantic evidence and world-model design | More conceptual than the runtime coordinator. | Must remain distinguished from a single centralized persisted state store. | Inspected; retained. |
| `docs/architecture/physical-intelligence-vision.md` | Historical/proposed future architecture | Explicitly proposal/audit-oriented; not a current runtime specification. | Spatial/fusion proposals could be mistaken for shipped functionality if detached from status labels. | Retained and its proposal status at the top-level page preserved. |
| `docs/architecture/mcp-semantic-contract.md` | MCP semantic compatibility/design reference | Specialized adapter contract. | Detailed protocol/security belongs in `docs/mcp.md`. | Retained; linked documentation roles stay separated. |
| `docs/architecture/universal-connectivity.md` | Connectivity vision | A bounded proposal, not proof of universal integrations. | Not the current implemented component map. | Retained without presenting it as runtime architecture. |
| `docs/skins/architecture.md` | Skin-specific loading, validation and application | Step 09 source-checked loader, repository and reconciliation behavior. | Focused subsystem architecture. | Inspected through Step 09 report and retained. |
| `docs/how-phos-works.md` | User-facing product/system explanation | Correctly places general reasoning with an external host and local behavior with PHOS. | Conceptual rather than an implementation reference; overlaps architecture at a higher level. | Kept as the user-oriented counterpart; technical page links to it rather than duplicating its user instructions. |
| `docs/current-state.md` | Implementation handoff/status | Contains a detailed snapshot and qualified evidence. | Historical implementation notes remain long and status overlaps roadmap/features. | Inspected; retained as status source, not rewritten in this architecture increment. |
| `docs/development.md` | Canonical configuration, developer workflow and testing reference | Describes typed configuration and Save/Reload/Restart distinctions. | Detailed schema/reference belongs here, not duplicated in architecture. | Inspected; retained and architecture links to it. |
| `docs/decisions.md` | Accepted architecture decisions | ADRs record accepted constraints and historical scope. | Decision history is not identical to current implementation status. | Inspected; retained. |
| `docs/roadmap.md` | Current and deferred scope | Distinguishes completed and deferred work. | Status overlap with current-state/release pages. | Inspected; retained. |
| `docs/ai.md` | AI provider strategy | Explicitly marks the conversational model path proposed and not delivered. | Older diagrams elsewhere risked contradicting its status. | Confirmed as aligned; no edit needed. |
| `docs/mcp.md`, `docs/remote-api.md`, `docs/web-administration.md` | Detailed adapter contracts and operational guidance | Contain transport-specific details. | Not interchangeable security paths. | Inspected as canonical detailed references; retained. |

No page was moved, renamed, merged, deleted or added to navigation. Public URLs remain stable.

## 3. Actual repository architecture

The application package is `src/robot/` and remains in the `robot` namespace. The runtime has a composition root and multiple responsibility groups, but source inspection does not support describing it as strictly layered, hexagonal, clean or wholly event-driven. `robot.runtime.build_runtime()` composes concrete implementations. Some dependencies point inward through provider-neutral contracts; composition and callbacks also wire concrete subsystem objects. Core events are used for selected asynchronous state changes, while services also make ordinary direct calls.

### Component responsibility matrix

| Component | Source location | Responsibility | Inputs | Outputs | Dependencies | Technical reference |
|---|---|---|---|---|---|---|
| Process entry and composition | `src/robot/main.py` (`main`, `async_main`, `build_application`) | Load validated settings; own process-level server/service lifecycle; compose runtime and optional MCP; coordinate stop/restart exit. | CLI config path and deprecated overrides, OS signals, lifecycle readiness. | Running runtime, optional MCP and Web Admin lifecycle; process exit status. | `ConfigRepository`, `build_runtime`, `WebServer`, `LifecycleService`, MCP manager. | This page; `docs/development.md`; `docs/web-administration.md`. |
| Runtime composition and coordination | `src/robot/runtime.py` (`build_runtime`, `PhosRuntime`) | Construct Core, behavior, typed services, providers and render loop; start/stop and supervise selected critical loops; expose runtime read models/operations. | Validated `RuntimeConfig`, injected optional provider factories, device/provider callbacks. | Runtime state/status, semantic events, output requests and cleanup. | Core, hardware, UI, Vision, voice, interaction and services modules. | This page; `docs/current-state.md`. |
| Robot Core and events | `src/robot/core/runtime.py` (`RobotCore`); `src/robot/core/events.py` (`EventBus`); `src/robot/core/state.py` | Own explicit robot lifecycle state, registered behaviors and in-process event dispatch. | State transitions and semantic events from runtime/subsystems. | State snapshots, transition events, behavior lifecycle. | Behavior contract and registered behavior instances. | This page; `docs/visual-system.md`. |
| Local behavior | `src/robot/core/behavior_engine.py` (`BehaviorEngine`), `src/robot/core/behaviors.py` | Convert Core state, stable Vision/perception, motion, touch and environmental semantics into UI-neutral visual intent and local reactions. | Core state/events, stable observations, injected clock/randomness and settings. | `FaceState`, visual state and semantic intent. | EventBus, `RobotState`, UI-neutral state types; no drawing or hardware driver. | This page; `docs/vision.md`, `docs/motion-awareness.md`. |
| Runtime state/presentation leases | `src/robot/core/agent_visual_state.py` (`AgentVisualStateLeaseManager`); `src/robot/services/agent_appearance_activity.py` | Keep bounded temporary thinking presentation separate from actual Core state; select Follow Active Agent appearance from accepted MCP activity, policy and timeout. | Authenticated agent identity/activity, actual state, monotonic deadlines. | Effective presentation state or selected appearance read model. | Timer/lock, identity registry, appearance policy and lifecycle callback. | This page; `docs/skins/installing.md`; `docs/mcp.md`. |
| Application services | `src/robot/services/application.py` (`PhosApplicationService`, `RemoteApplicationService`) | Expose supported semantic operations and read models, coordinate runtime/lifecycle actions, validate domain operations and project errors/status. | Adapter requests and runtime-owned current state. | Semantic outcomes and sanitized application errors/read models. | `PhosRuntime`, lifecycle/config and physical-context services. | This page; `docs/remote-api.md`. |
| Agent identity and permission facade | `src/robot/services/agent_identity.py`; `src/robot/services/agent_permissions.py` (`AgentApplicationService`, permission service); `src/robot/services/agent_credentials.py` | Resolve identity/authentication and enforce explicit semantic permissions before delegating MCP-accessible operations. | MCP request context, configured registry and write-only secret reference resolution. | Identity-bound operation results or permission denial. | `SecretsService`, registry provider, `PhosApplicationService`. | `docs/mcp.md`; this page. |
| Configuration and lifecycle | `src/robot/config.py` (`ConfigRepository`, `RuntimeConfig`, `load_document`); `src/robot/lifecycle.py` (`LifecycleService`) | Validate canonical YAML/settings, provide atomic persistence and classify/apply allowed reloads or managed restart requests. | YAML document, candidate edits, expected active state/revision. | Typed config, persisted file and applied/pending/error status. | PyYAML, filesystem, registered runtime appliers and IPC. | `docs/development.md`; `docs/configuration-migration.md`; this page. |
| Physical observation and context | `src/robot/physical.py`; `src/robot/services/external_physical.py`; `src/robot/services/physical_context.py` (`SemanticPhysicalContextService`); `src/robot/services/temporal_history.py` | Validate/provider-scope observation ingress, retain accepted current external observations, and build semantic context/history views. | Typed provider events/current sensor/vision/status projections. | Availability/freshness-bearing read models and bounded RAM history. | Core events, semantic services and application-service projection. | `docs/architecture/physical-observation-model.md`; `docs/esphome-native-api.md`; `docs/mcp.md`. |
| Hardware providers | `src/robot/hardware/`; notably `native_provider.py`, `mqtt_provider.py`, `esphome_provider.py`, `serial_controller.py`, sensor adapters | Isolate device/protocol APIs, acquire/validate telemetry and perform configured external-controller outputs. | Runtime configuration and physical device/network input. | Typed snapshots, events, provider health and bounded commands. | Device SDKs, serial/I2C/network clients, semantic service callbacks. | `docs/hardware.md`; `docs/hardware-controller.md`; `docs/mqtt.md`; `docs/esphome-native-api.md`. |
| Vision | `src/robot/vision/` (`VisionPipeline`, camera/detector/provider/smoother, object awareness) | Capture/process selected frames and publish provider-neutral observations/events. | Camera frames and configured detector/expression/object providers. | Face position, uncertain visible-expression observations/events, object labels and preview snapshot. | Picamera2/OpenCV/optional cloud provider and runtime event bus. | `docs/vision.md`; `docs/vision-expressions.md`. |
| Voice and interaction | `src/robot/voice/`, `src/robot/interaction/` (`VoiceCaptureSession`, resolvers, router, executor, coordinator) | Bounded audio capture/VAD/transcription; deterministic or configured intent resolution; optional allowlisted semantic execution and response speech. | Microphone frames/transcript and explicit configuration. | Transcript, interaction events/outcomes, semantic commands, synthesized/playback output. | Audio devices, STT/TTS providers, runtime and application service. | `docs/voice.md`; `docs/voice-commands.md`. |
| UI/rendering/output arbitration | `src/robot/ui/` (`FaceState`, `EyeRenderer`, `EyeRenderLoop`, display); `src/robot/core/semantic_led.py` | Render resolved visual intent at its own cadence and arbitrate semantic controller LED requests. | `FaceState`, appearance/config updates, state/environment/temporary output intents. | Display frames and selected semantic LED commands. | Tk/display adapter, render-loop queue, optional controller sender. | `docs/visual-system.md`; `docs/skins/architecture.md`; this page. |
| REST and Web Admin adapters | `src/robot/web/api.py`, `auth.py`, `app.py`, `server.py`, domain modules/templates | Parse and authenticate REST/Web requests; enforce adapter-specific CSRF/session/domain rules; render admin UI and use parent lifecycle/application channel. | HTTP requests and browser session/form values. | API responses, HTML, events/status and application-service calls. | Flask/Werkzeug/Waitress, auth/session/CSRF, lifecycle IPC and application services. | `docs/api.md`; `docs/remote-api.md`; `docs/web-administration.md`. |
| MCP adapter | `src/robot/mcp/server.py` | Register MCP tools/resources and event subscriptions, authenticate requests, delegate through agent permission facade and convert application outcomes. | Streamable HTTP MCP requests and optional subscriptions. | MCP resources/tool results/errors and resource-change notifications. | MCP SDK, `AgentApplicationService`, auth and activity tracker. | `docs/mcp.md`; `docs/mcp-overview.md`. |
| LLM abstraction/scaffolding | `src/robot/ai/` (`LLMProvider`, `RobotAgent`, vendor/local adapters) | Provide provider-neutral contracts and adapter implementations in source. | Neutral messages/tools, if called by an integrating client. | Neutral model responses/tool-call structures. | Optional model SDK/network/local endpoint. | `docs/ai.md`; this page. |

### Repository structure

| Repository location | Role |
|---|---|
| `src/robot/` | Python application package and adapters; existing public import namespace is `robot`. |
| `config/` | Canonical YAML runtime settings and appearance catalog; not a secret store. |
| `deploy/` | Service/deployment definitions, including process supervision boundary. |
| `scripts/`, `run_pi.sh` | Installer and development/deployment utilities; `run_pi.sh` is distinct from the official installer. |
| `firmware/` (when present) / companion repository | Hardware firmware is separately owned; PHOS runtime repository does not treat provider code as firmware. |
| `tests/` | Hardware-free/unit/application/integration-oriented automated tests; an existing test is evidence in source, not evidence that it ran in this audit. |
| `docs/`, `docs-audit/` | Published technical/user documentation and non-published audit records respectively. |
| `pyproject.toml`, `mkdocs.yml` | Package/dependency metadata and documentation build/navigation configuration. |

There is no claim here that every checkout has a tracked local `firmware/` source tree; companion ESP32 firmware is in its separately identified repository. Detailed installer/developer procedures remain in their current canonical pages and are out of scope.

## 4. Runtime lifecycle

Source trace: `robot.main.main()` → `ConfigRepository` and `RuntimeConfig` → `WebServer`/`LifecycleService` → `asyncio.run(async_main())` → `build_runtime()` → `PhosRuntime.start()` → `PhosRuntime.run()` → `PhosRuntime.stop()`.

1. `main()` parses the optional YAML path and deprecated explicit compatibility overrides. It reads YAML, applies the supported override mapping and validates the typed config before starting the application. Runtime configuration does not merge an arbitrary second file.
2. Logging and safe startup diagnostics are configured. `WebServer` starts the optional/administrative worker and owns the lifecycle service; `main()` ensures it is closed after the runtime exits.
3. `build_runtime()` validates the `RuntimeConfig` and active paths, creates `RobotCore`, `BehaviorEngine`, runtime-owned state/services, configured provider adapters, and the eye render loop. It constructs but does not start the runtime graph.
4. `async_main()` creates or reuses the composed `PhosApplicationService`. When MCP is enabled/configured, it builds the registry, secret-backed authentication facade, activity tracking and MCP manager, then registers callbacks. It binds lifecycle appliers before runtime start.
5. `PhosRuntime.start()` registers event observers and loop handles; starts Core, which starts its registered `Behavior` instances; starts configured local sensor services and controller outputs; starts Vision only when it is configured/forced and a pipeline exists. Optional subsystem readiness is represented as unavailable when disabled. Specific provider construction failures such as STT/TTS can be caught and represented as unavailable instead of aborting the whole process.
6. Runtime-started callbacks mark lifecycle readiness and attach/start MCP on the runtime event loop. Startup sound is best-effort after startup readiness.
7. `run()` waits on the stop signal and supervises the BehaviorEngine, eye render loop and optional Vision supervisor. An unexpected supervised exit becomes Core `ERROR` where possible and proceeds to cleanup. This is not a supervisor for every independently created operation.
8. Shutdown retires MQTT/ESPHome provider sets under reconciliation locks, cancels and awaits owned tasks, stops voice/speech and preview/object-awareness tasks, stops sensor services and Vision, stops Core behaviors/rendering, closes ephemeral state leases and event subscriptions, then returns to `main()` so Web Admin is stopped. Lifecycle restart is a supervisor-owned process exit code, not a self-spawning request handler.

Fatal configuration validation occurs before runtime device startup. Required runtime startup exceptions are cleaned up and propagated. Optional disabled services are reported unavailable; some configured provider failures are recoverable or explicitly surfaced by the service status. The exact restart/reload appliers are listed in the [configuration lifecycle section](#reload-live-activation-and-restart) and canonical details are in `docs/development.md`.

## 5. Robot Core and local behavior

`RobotCore` owns a `RobotStateMachine`, `EventBus`, registered behaviors and task shutdown. The current states are `IDLE`, `LISTENING`, `THINKING`, `SPEAKING`, `SLEEPING` and `ERROR`; transitions are checked against an explicit graph. It does not own all sensor snapshots, configuration or renderer state.

`BehaviorEngine` is registered as a Core behavior. It consumes Core state plus selected stable Vision, motion, environmental, touch, presence/attention, explicit expression and overlay events/settings. It updates internal semantic visual intent and produces normalized `FaceState` for the renderer. Timing includes idle blink/gaze scheduling and bounded reaction expiry/decay. State priorities, cooldowns and environmental/IMU/Vision behavior are documented in the existing Visual/behavior path section and focused subsystem pages. The precise reaction priority is not a general FSM: source code uses explicit state checks and independent policy/arbiter mechanisms.

Local reactions are deterministic or bounded policy responses to available events, with timing/random variation in idle eye animation; they are not general-purpose AI reasoning. Facial-expression output remains an uncertain observation and PHOS chooses its own visual response rather than mirroring a person's internal state. Optional camera or sensors unavailable means their events are absent/unavailable; it does not create an observation. See the existing Vision and Core references for thresholds and state effects.

## 6. State management and physical context

State ownership is distributed:

- Raw current sensor readings and their availability/freshness are held by sensor services and provider-owned projections.
- Provider-neutral physical observations are validated and retained by the external observation service according to mapping authorization, freshness and source lifecycle.
- Derived motion/environment/presence/attention/expression semantics are held by their interpreters/services and events.
- `RobotCore` owns explicit interaction state; it is not presentation or configuration state.
- `BehaviorEngine` owns evolving local visual intent; `FaceState` is the render-facing value. `EyeRenderer` and display adapters own drawing/composition.
- Agent identities and permissions are configured separately; authentication credentials remain in `SecretsService`; appearance activity and temporary thinking requests are in-memory leases.
- `RuntimeConfig` is the validated settings model; `ConfigRepository` persists YAML. Temporal history is bounded RAM state and is discarded on process restart.

`SemanticPhysicalContextService.build()` constructs an immutable read model from supplied current robot, sensor, presence, attention, observed-expression and authorized external-observation snapshots. It does not poll physical providers or load configuration once per observation. Sections retain individual availability/freshness fields. Missing, stale, unavailable and unauthorized data do not become fabricated current measurements. Raw camera frames, provider/device identity, renderer state, GPIO and controller health are not part of the semantic context contract. MCP and REST expose their own projections; neither is a direct serialization of all physical state.

## 7. External action request flow

The architecture page now traces a supported MCP expression request. MCP authentication middleware resolves request identity; the adapter binds an `AgentApplicationService`; that facade authorizes `CONTROL_EXPRESSION`; semantic validation and execution are delegated to `PhosApplicationService`; runtime/Core behavior supplies `FaceState`; the independent render loop later presents it. MCP converts application and permission failures to protocol-level errors. REST action routes use REST authentication/route adaptation and the application service but do not use MCP's agent permission facade. Web Admin uses session/CSRF and lifecycle/application operations, including administrative functions unavailable to MCP. A semantic acknowledgement does not prove a physical pixel update.

Source references: `src/robot/mcp/server.py` (`authenticate_request`, `McpSemanticAdapter`, `create_mcp_server`); `src/robot/services/agent_permissions.py` (`AgentApplicationService`); `src/robot/services/application.py` (`PhosApplicationService`); `src/robot/runtime.py` (`PhosRuntime`); `src/robot/core/behavior_engine.py`; `src/robot/ui/runtime.py` and renderer modules. The diagram is an architectural trace, not a claim that every adapter shares an identical pipeline.

## 8. Output arbitration and activity leases

Output mechanisms are separate. The eye path resolves Core state, local Vision/motion/touch/environment reactions, manual expression state, semantic overlays and any applicable visual-state lease into `FaceState`; it does not share the LED priority table. External controller LEDs are resolved separately by `SemanticLedService`, which uses source-scoped requests, explicit intent priorities, expiration and command deduplication. Semantic overlays have source-scoped requests and their own priority/tie rules. Therefore a visual request does not imply the same winner or timing for LED/audio output.

Two agent-related leases must not be conflated:

1. `AgentVisualStateLeaseManager` owns temporary per-agent `thinking` visual leases. A caller's `idle` request releases its lease; the latest active sequence wins among these leases. The result is a presentation projection and never mutates Core's actual state. Core `ERROR`, `SLEEPING`, `SPEAKING` and `LISTENING` retain priority over the lease.
2. `AgentAppearanceActivityTracker` owns accepted-MCP-activity leases used only when administrators select Follow Active Agent. Eligibility uses configured participation/skin assignment, highest configured priority wins, and equal priorities retain the prior winner if still eligible or use a deterministic ID ordering. The activity timeout expires the lease.

Ordinary connection loss and credential revocation do not clear an already-recorded Follow Active Agent activity lease in the inspected code; the lease can influence appearance until its configured timeout or another eligible winner. Agent deletion explicitly calls `forget()`. This affects temporary appearance selection only and does not let a revoked identity continue making authenticated requests. This source-verified limitation preserves the finding documented in Step 09.

## 9. Concurrency and execution model

The main runtime uses an asyncio loop for Core behaviors, render loop, Vision pipeline/supervision, provider orchestration, MCP serving, freshness monitors and selected interaction tasks. Some hardware sensor providers use dedicated worker threads. The PyAudio capture adapter uses a capture worker and loop-safe scheduling; external Web Admin runs across a worker process/server boundary with a lifecycle thread; MCP event bridge and application services use explicit locks/queues where required; `asyncio.to_thread` is used for blocking speech synthesis/playback. Agent appearance/state deadlines use `threading.Timer` and locks. Vision independently schedules capture/inference work; display render cadence is separate from sensor/inference cadence.

The repository does not establish a universal thread-safety guarantee, hard real-time behavior, general cancellation guarantee for a blocked native call, or universal retry policy. Synchronization and cleanup are component-specific. For example, environmental sensor services serialize provider calls and bound stop waiting; Web Admin uses a channel timeout; a native call may outlast that wait. Asynchronous API syntax alone is not evidence that all work is nonblocking. No concurrency implementation defect was changed in this audit.

## 10. Configuration architecture

`config/phos.yaml` is the canonical non-secret settings input. `ConfigRepository` reads one YAML file; `load_document` applies explicitly supported schema evolution, `RuntimeConfig.from_dict` validates the complete settings structure and path constraints, and `build_runtime()` validates again before composition. Deprecated explicit CLI values override only corresponding loaded values and are not a second persisted configuration source. Settings are persisted by validated canonical serialization/atomic file replacement. Credentials resolve through `SecretsService`; Web Admin has only a write-only secret facade.

Persistence and activation are distinct. General configuration Save persists but does not apply all runtime changes. Lifecycle Reload applies only registered reload-safe operations; Voice/TTS and selected provider/settings paths have their own supported runtime-aware activation. Other saved settings remain pending process restart. Restart is requested through the lifecycle boundary and completed by the deployment supervisor. See `docs/development.md` for current per-domain policy and migration behavior. PHOS-DOC-002, PHOS-DOC-003 and PHOS-DOC-009 remain open by owner instruction; this step did not alter installer/configuration procedures or their implementation.

## 11. Subsystems, providers and failures

| Subsystem | Role and main source | Inputs → outputs | Runtime dependency / failure boundary | Detailed reference |
|---|---|---|---|---|
| Display and rendering | `robot.ui` | FaceState/config → frames and optional preview composition | Required visible output path; renderer runs independently from perception. | `docs/visual-system.md`, `docs/skins/architecture.md` |
| Vision | `robot.vision` | Camera frames → face/position/expression/object observations | Optional/configured; provider failures/status are represented by pipeline/read models, not synthetic observations. | `docs/vision.md` |
| Environment and motion | `robot.sensors`, `robot.hardware`, `robot.motion` | Typed device/controller samples → current snapshots and derived state | Optional; workers/providers report unavailable/stale state, and local/controller providers are selected by config. | `docs/environmental-awareness.md`, `docs/motion-awareness.md`, `docs/hardware.md` |
| Voice input and deterministic commands | `robot.voice`, `robot.interaction` | Audio → transcript → resolved/unresolved intent → optionally allowlisted application request | Optional; STT/provider initialization can yield unavailable status; command execution is disabled unless configured. | `docs/voice.md`, `docs/voice-commands.md` |
| TTS and playback | `robot.voice.tts` | Text → synthesized audio → output device | Optional provider, credentials/model/executable/device; failure is surfaced by speech status/outcome. | `docs/voice.md` |
| Hardware controller and LEDs | `robot.hardware.serial_controller`, `robot.core.semantic_led` | Serial JSONL/capabilities and semantic intent → bounded command | Optional controller session; LED capability is session-specific and controller executes timing. | `docs/hardware-controller.md` |
| MQTT / ESPHome external observations | `robot.hardware.mqtt_provider`, `esphome_provider`, `robot.services.external_physical` | Configured external telemetry → mapped, authorized, fresh semantic observation | Optional network/provider integration; policy fences and status retain unavailable/reconciliation states. | `docs/mqtt.md`, `docs/esphome-native-api.md` |
| REST / MCP / Web Admin | `robot.web`, `robot.mcp` | Authenticated HTTP or MCP requests → approved semantic operations/read models | Separate auth/permission/CSRF/error handling by adapter. | `docs/api.md`, `docs/mcp.md`, `docs/web-administration.md` |

Failure handling differs by component: invalid config is rejected before device construction; selected optional services can be disabled or report unavailable; sensor snapshot freshness and provider health are explicitly represented; runtime-supervised critical task failures transition Core to `ERROR`; individual operations return application/protocol errors. Source inspection does not justify a claim that every external service is retried, every provider recovers automatically, or every error is visible through every surface. Detailed hardware behavior is reserved for STEP 11.

## 12. Security and trust boundaries

Web Admin session authentication and CSRF are implemented in the Web adapter; REST bearer authentication and request validation are in REST auth/routes; MCP request authentication resolves an `AgentIdentity`, then `AgentApplicationService` enforces semantic permissions. These are related boundaries but not identical policies. Reading semantic context and requesting actions are distinct permission operations. Administrative configuration, credential management, hardware/provider control and raw renderer/GPIO controls are not exposed through the agent facade. Secrets are external to runtime configuration and the Web secret facade is write-only.

MCP notification subscription filtering remains provisional: Step 08 reported that subscription authentication exists but the per-resource read permission check may not be applied to change notifications in the same way as resource reads. This was not re-audited as a resolved contract in Step 10 and remains an open implementation finding (`STEP08-IMPL-01`). Do not claim per-resource subscription permissions are guaranteed until separately verified/remediated. Network reachability, TLS and host/OS isolation are deployment boundaries outside the semantic service.

## 13. Architecture decisions, status and diagrams

`docs/decisions.md` remains the accepted-decision/history source; `docs/roadmap.md` distinguishes planned/deferred work; `docs/current-state.md` is the implementation handoff; `docs/features.md` is the user feature summary; release pages remain historical records. AI ADR/interface/provider source presence does not mean the conversational runtime is active. The AI and LLM interfaces, `RobotAgent` and adapters exist in `src/robot/ai/`, but `main`/`build_runtime` do not compose them as a general conversational loop. Deterministic local voice command resolution is a separate implemented path. Home Assistant remains deferred. Historical release/status claims were not rewritten here.

| Diagram | Documentation location | Purpose | Source evidence | Action taken | Remaining validation |
|---|---|---|---|---|---|
| System context | `docs/architecture.md` opening overview | Bound PHOS runtime, local user/hardware, Web Admin/REST, MCP host/client, external services/controllers. | `robot.main`, `robot.web`, `robot.mcp`, runtime/provider composition. | Replaced the misleading generic component/AI diagram. | Mermaid/browser rendering remains unverified. |
| Logical responsibilities | `docs/architecture.md` | Show adapter, app service, lifecycle, runtime, Core, semantic services, subsystems and providers without claiming strict layering. | Import/composition paths in `robot.runtime`, `robot.main`, services and adapters. | Added responsibility-group diagram; arrows are editorial communication/dependency summaries, not package layering. | Mermaid visual and arrow-by-arrow review remains unverified in browser. |
| Physical context | `docs/architecture.md`; `docs/architecture/physical-observation-model.md` | Provider to typed state to semantic context/read adapters. | `SemanticPhysicalContextService`, external observation service and `PhosApplicationService`. | Existing context diagram retained; overview flow added. | Detailed source-specific freshness policies remain in subsystem pages. |
| MCP action sequence | `docs/architecture.md` | Authenticated, authorized expression request to asynchronous visual intent/render. | `McpSemanticAdapter`, `AgentApplicationService`, `PhosApplicationService`, `PhosRuntime`, `BehaviorEngine`, UI loop. | Added source-based sequence diagram. | It is conceptual; browser rendering and exact timing not runtime-traced. |
| Runtime lifecycle | `docs/architecture.md` | Config/process setup, composition/start, callbacks, stop/cleanup. | `main()`, `async_main()`, `build_runtime()`, `PhosRuntime.start/run/stop()`. | Added sequence diagram and prose lifecycle trace. | No runtime execution performed. |
| Visual/behavior path | `docs/architecture.md` | Vision/event/Core/BehaviorEngine/FaceState/render/display. | Vision pipeline, Core and UI source. | Preserved. | Browser rendering not checked. |
| Semantic overlays / environmental path | `docs/architecture.md` | Source-scoped overlay priorities and semantic context. | `SemanticOverlayService`, overlay arbiter and behavior sources. | Preserved; tied to distributed state description. | None beyond browser rendering. |
| Controller LED arbitration | `docs/architecture.md` | Semantic intent arbitration and controller execution. | `SemanticLedService` priority/expiry and controller sender. | Preserved; separate from visual arbitration. | Hardware execution not tested. |
| Agent permission / lease views | `docs/architecture.md` | Permission facade and temporary visual state. | Agent permission facade, visual-state lease manager, activity tracker and management service. | Preserved; clarified two lease meanings and revocation/disconnect effect. | No live MCP/browser test. |
| Voice pipeline | `docs/architecture.md` | Bounded capture/STT/interaction/execution/TTS path. | `robot.voice`, `robot.interaction`, application service. | Preserved; deterministic command path separated from LLM. | No audio hardware test. |
| Vision pipeline | `docs/architecture.md` | Camera/detection/expression/smoothing. | `VisionPipeline`, providers and smoother. | Preserved. | No camera/model run. |
| Configuration lifecycle | `docs/architecture.md`, `docs/development.md` | Validate/save/apply/restart distinction. | `ConfigRepository`, `RuntimeConfig`, `LifecycleService` and appliers. | Existing detailed text retained and linked. | No save/reload operation run. |

No class/state diagram was added: the current state and lease mechanisms are distributed and the sequence/flow views communicate this scope more accurately. Mermaid source is not proof of visual rendering; PHOS-DOC-012 remains open.

## 14. Canonical page roles and duplication

- Overall responsibility map and runtime entry: `docs/architecture.md`.
- Current implementation handoff: `docs/current-state.md`.
- Accepted decisions: `docs/decisions.md`.
- Planned/deferred status: `docs/roadmap.md`.
- Canonical config schema/lifecycle and developer validation: `docs/development.md`.
- REST: `docs/api.md` for contract and `docs/remote-api.md` for supported remote-use guidance.
- MCP protocol, auth, permissions and notification details: `docs/mcp.md`; conceptual host responsibilities: `docs/mcp-overview.md` and `docs/how-phos-works.md`.
- Web Admin operation: `docs/web-administration.md`; user-level orientation: `docs/web-admin-overview.md`.
- Hardware/provider specifics: the corresponding hardware/controller/environmental/motion/MQTT/ESPHome/Vision/Voice pages.

The architecture page now summarizes and links rather than reproducing schemas, protocol payloads or installation procedures. Some cross-page status and subsystem overlap remains intentionally; no unique detail was silently removed. Project-wide duplication remains PHOS-DOC-013 / STEP 15 work.

## 15. Important repository evidence and test evidence

Source inspection included the actual entry, composition, lifecycle and state files (`src/robot/main.py`, `runtime.py`, `lifecycle.py`, `config.py`, `core/runtime.py`, `core/state.py`, `core/events.py`, `core/behavior_engine.py`); service and identity/permission/lease modules; physical context and history; provider, voice, interaction, UI, Vision, REST, Web Admin and MCP source. Package structure was enumerated from `src/robot/`. Nested source guidance for Core, AI, UI, Vision and Voice was read for boundary context.

Existing test files were identified as supporting automated evidence, but **not executed**: `tests/test_runtime.py`, `tests/test_lifecycle.py`, `tests/test_application_service.py`, `tests/test_physical_context.py`, `tests/test_external_physical_context.py`, `tests/test_agent_permissions.py`, `tests/test_agent_visual_state.py`, `tests/test_agent_visual_application.py`, `tests/test_agent_credentials.py`, `tests/test_mcp_server.py`, `tests/test_mcp_authentication_modes.py`, `tests/test_config.py`, `tests/test_voice.py`, and focused tests under `tests/vision/`. Their presence does not establish passing results in this task. No physical Pi, camera, audio, sensor, LED/controller, external MCP client, browser, or service deployment validation was performed.

## 16. Updated original finding dispositions

Only dispositions actually addressed by this step are changed here; no earlier audit report was edited.

| Finding | Step 10 disposition |
|---|---|
| PHOS-DOC-002 | Unresolved; installation/config transfer behavior was out of scope. |
| PHOS-DOC-003 | Unresolved; Python support/installer mismatch was not changed. |
| PHOS-DOC-009 | Preserved as unresolved per project-owner instruction; installer/source discrepancy was not changed or adjudicated here. |
| PHOS-DOC-008 | Architecture page reinforces the already-corrected boundary: LLM conversation is not composed and Home Assistant remains deferred; prior resolved status not otherwise changed. |
| PHOS-DOC-012 | Unresolved; no Mermaid browser check or renderer implementation. |
| PHOS-DOC-013 | Partially addressed for the architecture entry point's role and contextual links; project-wide duplication remains open. |
| PHOS-DOC-016 | No disposition change; status-page ownership is described, but no project-wide status reconciliation was performed. |
| PHOS-DOC-017 | Partially addressed for technical terminology and source-linked architecture explanation; broad editorial work remains open. |
| PHOS-DOC-018 | Unresolved; external links and browser output were not checked. |
| PHOS-DOC-001, 004–007, 010–011, 014–015 | No disposition change; their previous records remain authoritative. |
| STEP08-IMPL-01 | Preserved as provisional and unresolved; no subscription authorization code or contract was changed. |

## 17. New implementation/documentation findings

No new implementation defect was fixed. The following limits are directly evidenced and should remain visible to future engineering work:

1. **Not all created tasks are supervised uniformly.** `PhosRuntime.run()` explicitly supervises Core behavior, eye-render and optional Vision supervisor waits, while other task families have their own ownership/cancellation paths. Impact: avoid describing one global task supervisor or universal task-failure policy. Future engineering action: review task ownership/supervision as a dedicated runtime reliability task if broader guarantees are required.
2. **Thread/concurrency guarantees are component-specific.** The runtime combines asyncio, worker threads, process/thread server boundaries, locks, timers and `to_thread`; some native I/O can outlast bounded waits. Impact: no global thread-safety or hard real-time claim is supported. Future engineering action: audit shared state and shutdown behavior per subsystem before making broader guarantees.
3. **Credential revocation does not immediately clear Follow Active Agent activity.** `AgentManagementService.revoke_credential()` revokes credentials but does not call `AgentAppearanceActivityTracker.forget()`; deletion does. Impact: appearance selection may persist until configured timeout, while authentication for new requests is revoked. This matches the established Step 09 finding, not a newly introduced defect.
4. **Subscription permission filtering remains provisional.** Preserve Step 08's finding; it was not revalidated as fixed.

## 18. Modified and created files

Modified:

- `docs/architecture.md`

Created:

- `docs-audit/step-10-software-architecture.md`

All previous audit reports and other existing working-tree modifications were preserved. `docs/index.md`, `mkdocs.yml`, all installation/development deployment procedures, configuration, source code, tests, scripts, firmware, dependencies and CI were not changed by Step 10.

## 19. Validation results

Validation commands required by Step 10:

- `.venv/bin/mkdocs build --strict` — pending final execution.
- `git diff --check` — pending final execution.

No application tests were run and the PHOS runtime was not executed, as required. No claim is made about test pass results or physical behavior from source inspection alone.

## 20. Known limitations

- No browser rendering/Mermaid visual validation was available or performed; PHOS-DOC-012 and PHOS-DOC-018 remain open.
- No external link check was run.
- No application tests were run; listed test modules were inspected as source evidence only.
- No physical hardware, actual deployment, camera, microphone, speakers, sensor, LED output, or external provider was exercised.
- Architecture arrows summarize communication/dependency and must not be interpreted as strict layering or a single shared request pipeline.
- The broad architecture page retains detailed subsystem content to avoid losing unique current references; STEP 11–15 should continue the planned subsystem, API and duplication reviews without moving URLs.
- PHOS-DOC-002, PHOS-DOC-003, PHOS-DOC-009, PHOS-DOC-012 and provisional STEP08-IMPL-01 remain unresolved.

## 21. Recommended scope for STEP 11

After owner review, Step 11 should audit detailed hardware and subsystem references against current provider implementations: supported parts and wiring, sensor acquisition/freshness, controller protocol and hardware execution, Vision camera/model constraints, audio devices/providers, and documented Raspberry Pi evidence. Keep implementation changes, installer changes, MCP/REST contract changes, frozen installation docs, and unrelated UI work out of that documentation step unless separately authorized. Do not start it automatically.
