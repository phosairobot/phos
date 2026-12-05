# STEP 12 — APIs, MCP, REST, MQTT and Protocol Documentation Audit

## 1. Executive summary

This documentation-only audit compared API and protocol pages with the registered MCP tools/resources, Flask `/api/v1` blueprint and OpenAPI document, agent identity/permission services, MCP subscription bridge, MQTT runtime/provider, and relevant existing tests. The repository currently implements **17 MCP tools, 5 MCP resources, and 30 authenticated REST method/path operations across 24 paths**. MQTT is also an active, optional observation provider in runtime, not merely a historical design or discovery parser.

Public documentation received focused MCP tool/resource and REST route inventories, a clearer static-discovery versus operation-authorization distinction, and a correction to the subscription notification security wording. The REST guide now documents the source-confirmed CSRF exemption as a security-review limitation. Detailed security assessment and the source evidence remain in this private, unpublished report. No API, protocol, permission, test, source, configuration, or runtime behavior was changed.

The focused subscription review confirms the provisional STEP08-IMPL-01 finding: the server authenticates subscription requests, but PHOS does not apply the requested resource's read permission to the subscription URI filter or the global `ResourceUpdated` publication path. The notification exposes only a URI and timing, not resource content; later reads independently enforce the required permission. This is a limited metadata disclosure, and no live security test was performed.

The REST `/api/v1` blueprint is behind Web Admin session authentication but is explicitly exempted from Flask-WTF CSRF validation. Web Admin form routes remain CSRF protected. Source establishes the exemption; this audit did not test exploitability. Track this separately for engineering/security review. PHOS-DOC-002, PHOS-DOC-003 and PHOS-DOC-009 remain unresolved; the Step 08 subscription finding remains confirmed by source review and needs separate engineering handling.

## 2. API documentation baseline

| Page | Purpose / audience | Existing coverage | Accuracy / gaps / action |
|---|---|---|---|
| `docs/mcp.md` | Technical MCP setup, protocol, auth, tools, resources, bridge and subscriptions | Detailed endpoint/authentication modes, permissions, examples, snapshots, assessment and change cues | Substantial source-aligned content. Added exact registered tool/resource inventories and clarified static discovery plus URI-change permission gap. External bridge implementation remains outside checkout. |
| `docs/mcp-overview.md` | User-facing MCP capability and connection guidance | Capability groups, client transport table, subscriptions and shared outputs | Correct audience-level summary and explicitly qualifies named client compatibility. No edit. |
| `docs/remote-api.md` | REST API integration guide | Authenticated session, read/control routes, voice/speech, error shape, events and examples | Examples mostly correspond to actual routes. Added full registered method/path inventory, versioning caveat, CSRF-exemption note, and clarified SSE exception. |
| `docs/api/openapi.yaml` | Detailed REST contract consumed by docs/Swagger | OpenAPI 3.1 paths, schemas, security scheme and common response definitions | Route inventory aligns with `/api/v1` blueprint at operation level. It is an API schema file and was not modified; exact contract gaps are listed below. |
| `docs/mqtt.md` | Current MQTT provider/config/discovery and observation contract | MQTT versions, provider lifecycle, topics, auth, freshness, mapping and tests | Current implementation is active and observation-only. Existing detail retained. |
| `docs/esphome-mqtt.md` | ESPHome-over-MQTT practical setup | Optional MQTT path and readings | User-facing guide; links to canonical MQTT contract. No edit. |
| `docs/architecture.md` | Adapter security and application service architecture | Separate MCP, REST and Web Admin paths; operations and lease ownership | Step 10 remains canonical for architecture. No edit. |
| `docs/architecture/mcp-semantic-contract.md` | Current contract plus proposed future compatibility rules | MCP boundary, permission mapping, data and security constraints | Accurate architectural/proposal distinction. No edit. |
| `docs/architecture/physical-context.md`, `physical-observation-model.md` | Internal semantic context and provenance | Read models, origins, freshness and data qualification | Retained as internal data semantics, not public schema replacement. No edit. |
| `docs/ai.md`, `docs/voice.md`, `docs/voice-commands.md`, `docs/skins/*` | User workflow and subsystem references | Agent boundary, finite voice, command catalog, appearance leases | Retained; avoids duplicating technical endpoint contracts. |
| `docs/current-state.md` and `docs-audit/step-08-phos-and-ai-agents.md` | Historical handoff and original finding | MCP counts/permissions and STEP08-IMPL-01 evidence | Read-only historical evidence; unchanged. |

Relevant earlier reports inspected: Steps 01, 02, 03, 04, 05, 05B, 06, 07, 08, 09, 10 and 11. Earlier reports and unrelated working-tree changes were preserved.

## 3. Interface implementation inventory

| Interface | Current implementation | Intended caller / boundary | Status and limits |
|---|---|---|---|
| MCP | `src/robot/mcp/server.py`, embedded Streamable HTTP listener | Agent client via MCP protocol and permission-checked `AgentApplicationService` | Active when configured/enabled; 17 tools, 5 resources, `subscriptions/listen`. No stdio server in PHOS. |
| REST `/api/v1` | `src/robot/web/api.py`, Flask blueprint and OpenAPI document | Authenticated local Web Admin/API client | Active, session-cookie authenticated; not a separate bearer agent API. Mutations are framework-CSRF exempt. |
| Web Admin | `src/robot/web/app.py` and domain routes | Human administrator | Session authentication, CSRF-protected form submissions (except explicit JSON API blueprint exemption); includes administration not exposed to MCP. |
| MQTT | `src/robot/hardware/mqtt_provider.py`, runtime reconciliation and config | PHOS subscribes to externally hosted MQTT brokers for approved observations | Active optional provider; observation ingestion only. PHOS does not publish state/commands as this interface. |
| Internal application services | `src/robot/services/application.py`, `agent_permissions.py` and related services | Adapter-neutral operations and read models | Not a network API. Adapters must preserve their own auth, validation and result mapping. |
| MCP Bridge | External `phos-mcp-bridge` repository, not this checkout | Optional stdio MCP client compatibility to PHOS HTTP server | Documentation and historical external validation exist; implementation is not independently auditable from this checkout. Not a cloud relay or security boundary. |

MCP and REST do not provide feature parity. MQTT is a sensor-input integration, not an action transport. Web Admin routes are administrative and should not be repackaged as public integration APIs. The application service is shared, but adapter authentication, authorization, error, and output semantics remain different.

## 4. Interface responsibility matrix

| Capability | MCP | REST | Web Admin | MQTT | Internal service |
|---|---|---|---|---|---|
| Semantic status/context reads | Permission-checked tools/resources | Session-authenticated GETs | Human-readable status pages | No | Read models |
| Perception and camera | Perception tools; dedicated camera permission for JPEG | Presence/attention/expression JSON; no raw camera route | Optional diagnostic/status surfaces | No | Vision/application read models |
| Expressive action / state | Profile-permissioned semantic tools; thinking lease is per-agent | Admin-session POSTs for state/expression/visual source | Human admin controls | No | Application/Core request methods |
| Speech/listening | MCP `phos_speak`; no microphone controls | Finite listen/stop/cancel; speak returns accepted/scheduled | Configuration/status only; no Listen/Speak buttons | No | Voice/TTS runtime services |
| Sensor input | Selected semantic context and history | Sensor/status reads | Sensors and provider administration | Optional subscribed observation source | Sensor services/physical context |
| Runtime configuration | No general configuration mutation | Session-authenticated API config routes | Main human administration surface | Broker settings in PHOS config/admin UI | Lifecycle/config repository |
| Authentication | Bearer, none, or mixed MCP mode | `phos_admin` Web Admin session cookie | Same administrator session | Broker-specific username/password stored through secret refs | Not itself a network identity boundary |
| Permissions | Built-in `standard` and `observer` profiles; operation checks | Administrator session gate, no MCP profile mapping | Administrator privileges plus CSRF for forms | Broker ACL plus PHOS source/mapping authorization | Domain/service checks |

## 5. MCP protocol support

The PHOS adapter registers the `MCPServer` tools/resources and embeds its
Streamable HTTP ASGI app in a listener managed by PHOS. The configured host,
port and path default to loopback `/mcp`; PHOS owns Uvicorn/listener lifecycle,
startup failure, rebind, and shutdown. It does not expose a PHOS stdio server.
The SDK manages per-HTTP-client MCP sessions. Every MCP request is authenticated
by middleware and gets an identity-bound service facade.

The dependency is declared as `mcp>=2.0,<3` on Python 3.11+. The focused
transport test asserts negotiated protocol revision `2026-07-28`, and current
documentation associates the subscription contract with SDK 2.3.0. This is
evidence of the tested installed SDK/revision, not a guarantee that every SDK
release in the broad dependency range has identical behavior. Tool/resource
definitions are registered; no PHOS prompts, sampling, roots, elicitation,
MCP Events, or generic hardware-control capability is registered. MCP SDK
internal support for a feature does not mean PHOS exposes that feature.

### Protocol capability matrix

| Feature | Implemented | Documentation evidence | Source evidence | Existing test evidence | Validation limitation |
|---|---|---|---|---|---|
| Initialization / negotiated protocol | Yes, Streamable HTTP MCP | `docs/mcp.md` protocol section | `MCPServer`, HTTP app in `server.py` | `tests/test_mcp_server.py` transport case asserts `2026-07-28` | No external client verification in this task |
| Streamable HTTP | Yes | MCP connection instructions | `McpHttpServer.serve()` | MCP server/transport integration tests | No live service started |
| PHOS stdio transport | No | Docs point to separate bridge | No stdio transport registered in PHOS | Not applicable | External bridge not in source checkout |
| Tools list/call | Yes; 17 static tools | Tool reference below and `docs/mcp.md` | `create_mcp_server()` decorators | `test_mcp_server.py` tool/list/call cases | Discovery is not authorization |
| Resources list/read | Yes; 5 static resources | Resource reference below | Resource decorators and adapter methods | `test_mcp_server.py` resource/read cases | Resource listing is not per-resource filtered |
| Resource templates | None registered | Not advertised as a PHOS feature | No PHOS template registrations | No PHOS template assertion found | SDK support alone is not PHOS support |
| Resource updates/listen | Yes: `subscriptions/listen` with URI-only ResourceUpdated notifications | `docs/mcp.md` subscription section | `McpSemanticEventBridge`, SDK `InMemorySubscriptionBus` | Bridge tests in `test_mcp_server.py` | Permission-filtering gap confirmed; no live cross-profile test |
| Legacy `resources/subscribe` | Not registered by PHOS | Docs correctly direct to `subscriptions/listen` | MCPServer configured with subscriptions bus; no PHOS legacy handler | Tests assert negotiated revision/listen path | Do not infer SDK protocol compatibility as PHOS behavior |
| List-changed notifications | No PHOS list mutation/notification path | No contract claimed | Static registration; no `notify_tools_list_changed`/resources equivalent in PHOS | No relevant PHOS list-change test | Config/permission changes may alter execution, not catalog |
| Prompts, sampling, roots, elicitation, MCP Events | Not registered/implemented as PHOS features | Not claimed | No PHOS handler registration | None identified | No live negotiation test needed to infer unregistered PHOS handlers |

## 6. MCP tool reference assessment

All 17 names are registered by `create_mcp_server()` and also enumerated by
`MCP_TOOL_NAMES`. Structured results are JSON tool results except the two
camera tools, which return image content and text metadata. Permission names
come from `OPERATION_PERMISSIONS`; the two camera tools share the dedicated
`read_camera_snapshot` permission. `standard` includes every defined
permission; `observer` includes only `read_status`, `read_physical_context`,
and `read_perception`.

| Tool | Input contract | Output contract | Permission | Hardware/configuration dependencies | Source evidence | Documentation status |
|---|---|---|---|---|---|---|
| `phos_get_status` | No args | Compact semantic status object | `read_status` | Running runtime for live status | `server.py`, `AgentApplicationService.status` | Documented |
| `phos_get_physical_context` | No args | Current physical context object | `read_physical_context` | Whatever configured sources are available | Adapter and application context read model | Documented |
| `phos_get_physical_assessment` | No args | Bounded assessment object | `read_physical_history` | Retained sensor history; current source statuses | `physical_assessment` adapter | Documented |
| `phos_query_measurements` | Required `metric:string`; optional `start/end` UTC timestamp strings; `limit:int` default 360, 1–360; six-hour max query window | `{metric,samples,count,summary}`; summary may be null | `read_physical_history` | In-memory history; metrics with retained samples | `server.py`, `temporal_history.py` | Documented; metric is not a closed enum |
| `phos_list_physical_transitions` | Optional `event_type:string`; `limit:int` default 100, 1–360 | `{transitions,count}` | `read_physical_history` | Bounded in-memory event history | `server.py`, `temporal_history.py` | Documented |
| `phos_get_presence` | No args | State, people count, confidence projection | `read_perception` | Vision/presence availability | `AgentApplicationService.presence` | Documented |
| `phos_get_attention` | No args | State, anonymous target coordinates/confidence and timestamps | `read_perception` | Vision/attention availability | `AgentApplicationService.attention` | Documented |
| `phos_get_observed_expression` | No args | Availability, label, confidence, observed time/reason | `read_perception` | Vision and selected-face classification | `AgentApplicationService.observed_expression` | Documented |
| `phos_get_visible_objects` | No args | Bounded object labels/confidence and frame metadata | `read_perception` | Active Vision pipeline and configured local object model | `visible_objects` path | Documented |
| `phos_get_camera_snapshot` | No args | JPEG `ImageContent` + capture metadata `TextContent`; 512 KiB bound and 1 request/sec/identity | `read_camera_snapshot` | Available cached Vision frame | `camera_snapshot_with_metadata`, limiter, `_snapshot_content` | Documented |
| `phos_capture_camera_snapshot` | No args | JPEG image + capture metadata; waits ≤3 s, max four pending, shared rate limit | `read_camera_snapshot` | Active Vision pipeline publishing a later frame | `capture_camera_snapshot_with_metadata` | Documented |
| `phos_set_expression` | `expression:string`, non-empty, schema enum from writable command catalog | Expression applied/result object | `control_expression` | Running behavior/display; may be visually superseded | Annotated `Expression`, adapter and app service | Documented |
| `phos_set_state` | `state` is `thinking` or `idle`; optional strict integer `duration_ms`; `thinking` requires 250–60000; unknown properties forbidden | Lease request result: accepted/requested/effective state, lease state, expiry and suppressor | `control_visual_state` | Running Core and composed agent visual lease manager | `VisualState`, tool function and adapter | Documented |
| `phos_speak` | `text:string`, non-empty, ≤500 characters | `{accepted:true}` after runtime accepts/schedules request | `control_voice` | TTS and playback available; speaker not implied | `SpeechText`, adapter and application service | Documented |
| `phos_sleep` | No args | State/application result | `control_sleep` | Valid state transition/runtime | Adapter sleep method | Documented |
| `phos_wake` | No args | State/application result | `control_sleep` | Valid state transition/runtime | Adapter wake method | Documented |
| `phos_signal_user` | `signal:string`: success, warning, error, attention | Intent/application result | `signal_user` | Runtime and available semantic output path | `SignalIntent`, adapter and service | Documented |

No tool schema accepts provider IDs, GPIO, raw frames, arbitrary LED payloads,
identity selection or configuration mutation. Validation/schema rejection,
permission errors, domain errors and internal failures are MCP/tool-layer
errors; they do not have REST HTTP status codes. Exact request/return schemas
remain in source because the public guide prioritizes operational semantics.

## 7. MCP resource reference assessment

All resources are static registrations with `application/json`, except the
snapshot resource with `image/jpeg`. Resource contents call a permission-checked
adapter method. Static resource discovery does not imply read access.

| Resource URI | Data contract | Read permission | Subscription support | Availability/freshness | Source evidence | Documentation status |
|---|---|---|---|---|---|---|
| `phos://status` | JSON semantic status projection: running/state, availability and degraded reasons; does not expose administrative diagnostics | `read_status` | URI-change cue on mapped status events | Optional subsystems explicitly unavailable/degraded | `server.py` decorator, `AgentApplicationService._semantic_status` | Documented |
| `phos://physical-context` | JSON provider-neutral physical context; sources/observations are qualified, with unavailable/null fields rather than fabricated zero | `read_physical_context` | Cue on mapped semantic transitions | Source-specific status, age and availability; external readings distinct | Resource adapter and application read model | Documented |
| `phos://physical-context/assessment` | JSON bounded retained evidence, metric coverage/gaps and availability, plus external-source limitations | `read_physical_history` | Cue on selected environment/air-quality evidence transitions | Six-hour RAM retention; PHOS receipt times; assessment status/reason | `physical_assessment` method | Documented |
| `phos://environment` | JSON environment section projected from physical context | `read_physical_context` | Cue on environment condition/availability transitions; no per-numeric-sample push | Sensor missing/stale/warming-up state remains explicit | `environment_resource` | Documented |
| `phos://vision/snapshot` | Binary JPEG Resource content | `read_camera_snapshot` | No cue | Current pipeline frame; camera availability/freshness is not fabricated | `camera_snapshot` Resource and service | Documented |

No MCP resource template, raw camera stream, runtime configuration resource,
or direct provider/broker resource is registered. Physical-context field detail
is maintained in its semantic model references; this audit does not claim that
all internal data is exposed by MCP.

## 8. Capability discovery behavior

Tool and Resource catalogs are statically registered and **not filtered by
agent profile**. The `MCPServer` list handlers return the registered catalog;
PHOS middleware authenticates the request but does not apply a tool/resource
permission filter to list responses. Per-operation permission is enforced
when a tool executes; resource permission is enforced when content is read.
Unavailable camera/model/audio/LED hardware does not unregister a capability.
There is no PHOS tools/resources list-changed notification when runtime
configuration or agent profiles change.

Therefore distinguish: (1) discovery tells a client that a name is registered;
(2) an authenticated identity resolves for a request; (3) the selected profile
may authorize the operation; (4) runtime capability/configuration/hardware may
be unavailable; and (5) only successful execution returns its application
result. Clients should handle permission and availability errors despite
discovery.

## 9. MCP authentication

The middleware authenticates each MCP request and sets an immutable
`AgentIdentity` in request context. Modes are `bearer`, `none`, and `mixed`;
bearer is default. Bearer format is the HTTP `Authorization: Bearer <token>`
header. Identity resolution uses configured `secret_ref` values through
`SecretsService`; token comparison is constant-time. Invalid/missing credentials
are rejected when credential references require bearer authentication. If no
credential references exist, the compatibility resolver returns the configured
default agent without credential proof. In `none` mode, callers share the
configured anonymous profile; in `mixed`, absent auth is anonymous but invalid
explicit bearer is rejected (no downgrade).

Creation/rotation displays a bearer once; token material remains in the secret
store, not runtime config or errors. Rotation/revocation affects subsequent
request authentication because the secret is resolved per request. Existing
sessions are not actively terminated and an already-authorized in-flight
request is not retroactively undone. Revocation does not immediately clear an
appearance activity lease; agent deletion explicitly clears the relevant lease.
Credential lifecycle is maintained by agent-management services and Web Admin,
not by MCP tools.

## 10. MCP authorization

The in-code identifiers are `read_status`, `read_physical_context`,
`read_physical_history`, `read_perception`, `read_camera_snapshot`,
`control_expression`, `control_visual_state`, `control_voice`, `control_sleep`,
and `signal_user`. `standard` is the full defined set. `observer` comprises
`read_status`, `read_physical_context`, and `read_perception`; it does not gain
history, camera, or action permissions. Profiles are assigned through the
trusted agent registry. Web Admin has no per-agent enable switch or custom
permission editor.

The adapter calls `AgentApplicationService`, whose `_require()` maps each
`AgentOperation` to an `AgentPermission` (`src/robot/services/agent_permissions.py`).
MCP tool and resource reads enforce these checks individually. Static discovery
does not. Subscription registration/notification filtering is a separate path
and has the finding below. REST uses the Web Admin session gate, not these
agent profiles; Web Admin uses its administrator session and CSRF-protected
forms (with the `/api/v1` exception called out below).

## 11. STEP 08 subscription-permission finding reassessment

**Disposition: source-confirmed metadata disclosure; keep the existing finding
open for separate engineering/security review. No fix is claimed.**

Read, subscription and notification paths were inspected; no request was sent
and no exploit test was performed.

- Resource content read: each resource handler invokes the adapter, which calls
  a permission-checked `AgentApplicationService` method. For example,
  `phos://physical-context/assessment` reaches `get_physical_assessment()` and
  requires `read_physical_history`.
- Subscription identity: `authenticate_request()` runs MCP auth middleware for
  each MCP request, including `subscriptions/listen`; it resolves an identity
  but does not create a permission-aware per-URI subscription object.
- Filter registration: installed SDK `ListenHandler` honors resource URI
  filters and subscribes the stream to the shared bus. PHOS passes the bus into
  `MCPServer`; its subscription bridge has no identity or permission callback.
- Event publication: `McpSemanticEventBridge._on_semantic_event()` maps semantic
  events to a global set of resource URIs; `_drain()` publishes
  `ResourceUpdated(uri=...)` without client identity or per-resource permission
  filtering. Environment/air-quality events include the assessment URI.
- Delivery: SDK filtering matches URI subscription and sends a URI-only
  `notifications/resources/updated`. It does not read or send the resource
  content. The client must issue a separate `resources/read`, which is
  independently authenticated and permission-checked.
- Unsubscription/disconnect: the SDK listen handler removes the subscription
  when its response stream ends; PHOS closes its event observer on listener
  shutdown. There is no durable replay. Credential revocation does not
  proactively close every SDK-owned session/stream; future requests authenticate
  again, while existing streams may remain until their transport ends.
- Existing tests: `tests/test_mcp_server.py` contains ordinary resource read
  permission cases and standard-profile subscription bridge/listen cases. The
  source/test search found no test proving per-URI observer permission filtering
  for subscription acknowledgements or notifications. Tests were inspected,
  not run.

An authenticated observer can therefore receive URI/timing metadata for a
resource that observer cannot read. Assessment changes are an example because
the URI is published by mapped environment/air-quality events while assessment
requires history permission. The evidence supports a narrow information
disclosure finding; it does not support a claim that the observer receives
protected measurement content. Severity/impact scope and remediation design
need a separate security review. Do not rely on MCP resource subscriptions as
a per-resource confidentiality boundary. This finding is the existing
STEP08-IMPL-01; it is not silently resolved by the documentation update.

## 12. MCP notifications and subscriptions

PHOS uses the tested `subscriptions/listen` revision, not the legacy
`resources/subscribe` path described by older MCP protocol eras. The bridge maps
selected semantic transitions to a coalesced set of five-or-fewer static URI
cues: status, physical context, assessment, and environment (snapshot is never
announced). `ResourceUpdated` carries the URI only. Clients must reread the
resource to obtain current state; a cue neither contains data nor invokes a
model. Notifications are best effort/coalesced, non-durable, without replay or
ordering guarantees. Changes while disconnected are not replayed. The SDK
owns per-listen-stream filtering and cleanup; PHOS owns a single semantic-event
observer and pending-URI coalescing set. There are no PHOS MCP Events methods.

## 13. MCP Bridge documentation

The optional `phos-mcp-bridge` is a separate Node.js project described by its
own repository link and historical validation record. Its documented role is
client-side stdio ↔ PHOS Streamable HTTP transport adaptation, forwarding MCP
requests/responses/notifications and an already-issued bearer in an HTTP
Authorization header. PHOS remains responsible for authentication, identity,
permission, and application execution. The bridge is not a PHOS cloud relay,
network tunnel, policy gateway, credential issuer, or security boundary.

The Bridge source is not present in this checkout, so its Node version, CLI,
token environment variable, exact forwarding/error semantics, lifecycle and
retry policy could not be independently verified against current source in
Step 12. Existing public instructions are based on recorded external
validation and were preserved. No client software was installed; no bridge or
named third-party client was run during this task. Treat external client/bridge
compatibility as separately validated evidence, not PHOS repository coverage.

## 14. REST endpoint inventory

`create_api()` in `src/robot/web/api.py` registers 30 method/path operations
under `/api/v1` across 24 route paths. `docs/remote-api.md` now contains the
operation list. The OpenAPI document remains at `docs/api/openapi.yaml` and is
served at authenticated `/openapi.json`; `/docs` is the authenticated Swagger
UI. These docs are session-authenticated surfaces, not blueprint operations.

| HTTP method | Path | Authentication | Request contract | Response contract | Errors | Source evidence | Documentation status |
|---|---|---|---|---|---|---|---|
| GET | `/api/v1/status` | Admin session | None | Consolidated status JSON | 500 internal envelope | `api.py`, application `status()` | Documented |
| GET/PATCH | `/api/v1/settings/mcp` | Admin session | PATCH JSON: only enabled bool and port integer 1–65535 | MCP listener config/status | 400 invalid settings, 409 bind conflict, 503/500 | `api.py`, service, OpenAPI | Documented |
| GET/POST | `/api/v1/state` | Admin session | POST `{state}` in writable state enum | Current/applied state | 400 invalid, 409 transition conflict, 503 unavailable | `api.py`, app service | Documented |
| GET | `/api/v1/environment` | Admin session | None | Sensor availability/measurements | Service snapshot | route/service | Documented |
| GET | `/api/v1/motion` | Admin session | None | Motion/IMU status | Service snapshot | route/service | Documented |
| GET | `/api/v1/presence` | Admin session | None | Presence model | Service snapshot | route/service | Documented |
| GET | `/api/v1/attention` | Admin session | None | Attention model | Service snapshot | route/service | Documented |
| GET | `/api/v1/voice` | Admin session | None | Voice/STT and transcript metadata; no raw audio | Service snapshot | route/service | Documented |
| POST | `/api/v1/voice/listen` | Admin session | No body | Session status; starts finite capture | 503 unavailable | route/service, OpenAPI | Documented |
| POST | `/api/v1/voice/stop` | Admin session | No body | Session status after stop | Application errors | route/service | Documented |
| POST | `/api/v1/voice/cancel` | Admin session | No body | Session status after cancel/discard | Application errors | route/service | Documented |
| POST | `/api/v1/speak` | Admin session | JSON `{text:string}`, trimmed nonempty, ≤500 chars | 202 `{status:"accepted"}` after acceptance/scheduling | 400 invalid; 409 busy; 503 unavailable; 500 internal | `api.py`, `application.py`, OpenAPI | Documented |
| GET | `/api/v1/observed-expression` | Admin session | None | Uncertain observation/unavailable status | Service snapshot | route/service | Documented |
| GET | `/api/v1/health` | Admin session | None | Health summary | Service snapshot | route/service | Documented |
| GET | `/api/v1/capabilities` | Admin session | None | Commands and observable vocabulary | Service snapshot | route/service, OpenAPI | Documented |
| GET/POST/DELETE | `/api/v1/overlay` | Admin session | POST semantic overlay object; DELETE no body | Current/resolved overlay state | 400 invalid fields/value; runtime errors as applicable | route, app service, OpenAPI | Documented |
| GET/PATCH | `/api/v1/config` | Admin session | PATCH partial canonical config; unknown fields/schema invalid | Saved/active/applied/pending config | 400 invalid; 503 runtime unavailable | route, app service, OpenAPI | Documented |
| GET/POST | `/api/v1/mqtt/discovery/candidates` | Admin session | POST action/review object | Candidate list or administrative result | 400 invalid; 503 provider unavailable | route, MQTT application service, OpenAPI | Documented; administrative rather than generic MQTT API |
| GET | `/api/v1/backgrounds/assets` | Admin session | None | Safe managed asset metadata | Service errors | route/service, OpenAPI | Documented |
| POST | `/api/v1/backgrounds` | Admin session | JSON supported backgrounds partial config | Applied/saved background result | 400 invalid; 503 unavailable | route/service, OpenAPI | Documented |
| POST | `/api/v1/expression` | Admin session | JSON `{expression}` in writable enum | Expression/application state | 400 invalid/unsupported; 503 unavailable | route/service, OpenAPI | Documented |
| POST | `/api/v1/visual-source` | Admin session | JSON `{source}` enum manual/environment/state | Persisted/applied source result | 400 invalid; lifecycle errors | route/service, OpenAPI | Documented |
| POST | `/api/v1/signal` | Admin session | JSON object with only `{signal}`; enum success/warning/error/attention | Semantic LED arbitration status | 400 invalid; 503 output/runtime unavailable | route/service, OpenAPI | Documented |
| GET | `/api/v1/events` | Admin session | SSE stream; no request body | `text/event-stream` semantic events and keepalives | Disconnect ends client stream; bounded queue drops on overflow | route `_offer()` and event service | Documented |

Invalid JSON-object bodies use `invalid_request`; `ApplicationError` maps to
`{"error":{"code","message","details"}}` with its status. The catch-all
returns a sanitized `internal_error` 500. Authentication returns JSON 401 and
required initial-password change returns 403. Not every route has the same
possible error set, and OpenAPI's common response definitions are not an
exhaustive typed error catalog for every handler.

## 15. REST request/response examples and OpenAPI

Existing `remote-api.md` examples use JSON fields and supported enum values;
examples are illustrative, not captured runtime responses. `api/openapi.yaml`
is OpenAPI 3.1 and describes the session cookie security scheme. The same file
is loaded by `src/robot/web/openapi.py`, returned from `/openapi.json`, and
served by `/docs`; there is no generated contract from route code.

The route/method inventory aligns with current blueprint registration. Source
review found schema-level precision limitations that should not be confused
with route absence: some request schemas are generic objects rather than fully
closed field schemas (`/backgrounds`, MQTT candidate review); several runtime
read models use dynamic dictionaries; and route-specific errors may be broader
or narrower than reusable OpenAPI response lists. These are documentation
contract limitations, not implementation changes in Step 12. No live request
was issued to compare serialized output.

## 16. REST authentication and security distinctions

The global Web Admin `before_request` gate authenticates all non-exempt
endpoints, including the REST blueprint, using the `phos_admin` session. JSON
clients receive a JSON 401 rather than an HTML redirect. It is not MCP bearer
authentication and has no `AgentIdentity` or `observer` profile. The API
blueprint is explicitly passed to `csrf.exempt(api)` in `src/robot/web/app.py`.
Administrator form routes retain the CSRF middleware. Thus REST write routes
have a different security path from both MCP profile checks and Web Admin
form CSRF handling.

**Private source finding STEP12-SEC-01:** source confirms authenticated,
cookie-backed JSON mutation routes skip Flask-WTF CSRF validation. The session
cookie is configured `HttpOnly`, `SameSite=Strict`; source inspection alone
does not establish the practical cross-site exploitability or deployment
exposure. Recommend a separate security review of the exemption and intended
API client trust boundary. No live test or fix was made. Public documentation
states the boundary without a reproduction procedure.

The REST listener uses `web.host`/`web.port`; loopback is the committed default
and reachability is separate from authentication. The docs describe trusted
reverse-proxy/TLS policy and do not recommend direct public exposure. No TLS is
implemented by the Flask route itself. MCP has its own listener/authentication
configuration, and MQTT has broker credentials/ACLs; these identities are not
interchangeable.

## 17. Voice and speech API semantics

REST `POST /api/v1/voice/listen` starts one explicit session; stop ends it and
cancel discards it. These calls do not return a transcript as proof of completed
recognition; `GET /api/v1/voice` exposes the later session/transcription
read-model. SSE reports lifecycle edges. A completed transcript may pass into
the optional deterministic command resolver; execution is separately gated by
`interaction.execution_enabled`. This is not a general LLM conversation path.

REST `POST /api/v1/speak` returns HTTP 202 after the main runtime accepts and
schedules a request; it does not await TTS synthesis/playback. MCP
`phos_speak` returns `{accepted:true}` after service acceptance/scheduling.
Neither response proves audible speech. Web Admin offers no Listen/Speak
button. MCP has no voice capture/session tools, only semantic speech action.

## 18. Expression and appearance API semantics

REST `/expression` triggers a writable semantic expression; `/visual-source`
persists/applies a visual source; `/state` requests an actual shared robot
lifecycle transition. MCP `phos_set_expression` requests an expression, while
`phos_set_state` creates/releases a bounded visual lease scoped to authenticated
agent identity and does not change `RobotCore.state`. MCP profiles and REST
administrator sessions are different. MCP does not expose global skin
configuration, agent skin assignment, Follow Active Agent settings, or
appearance activity configuration as tools.

## 19. Output ownership and conflict semantics

Visual output remains shared. Local robot states/behavior and renderer policy
may supersede an expression or visual request. MCP thinking leases expire and
may be suppressed by higher-priority state. Accepted requests indicate semantic
acceptance, not pixel completion. REST visual-source configuration persistence
and activation result are reported by its application response; output is not
per-agent. Persistent appearance/skin editing remains an administrative
configuration path, not an MCP control tool.

Speech has its own busy/acceptance/playback lifecycle; no universal visual/audio
arbitration is claimed. LED signals are semantic and pass through LED
arbitration; MCP/REST do not accept arbitrary GPIO/pixel payloads. Controller
transport success is not necessarily a physical LED execution acknowledgment.
The internal rules remain in `docs/architecture.md`; API docs describe only
these caller-visible consequences.

## 20. MQTT implementation status

MQTT is currently implemented and runtime-reachable when configured and the
optional client dependency is installed. `PhosRuntime._reconcile_mqtt()` creates
and owns `MqttPhysicalProvider` instances; configuration includes multiple
brokers, credentials by secret reference, subscriptions, QoS/version and
source mappings. The provider connects/subscribes, validates incoming values,
applies mapping authorization and freshness, and sends accepted external
observations into PHOS physical context. MQTT discovery parses supported
announcement metadata as untrusted candidates for explicit admin review.

The current provider is observation-only: no PHOS state command publishing or
arbitrary MQTT publish API is exposed. It supports the documented MQTT 3.1.1
and MQTT 5 client modes through optional aiomqtt; runtime handling, topic
filters and error behavior are in `docs/mqtt.md`. No specific MQTT topic/payload
is invented in this audit. `docs/esphome-mqtt.md` is an example of a specific
external device integration and does not imply all ESPHome devices or Home
Assistant commands are supported. Existing tests include an isolated broker
path where optional test dependencies are installed; none were run here.

## 21. Data schemas and field semantics

The MCP contracts use typed semantic projections, not a universal generated
JSON Schema/OpenAPI. Resource and tool structures vary by operation. In
physical context, absent/stale values remain unavailable/null and source
provenance/freshness remain explicit. ENS160 eCO2 is estimated equivalent CO2,
not direct NDIR CO2. Camera metadata distinguishes frame receipt/capture time
from request/JPEG time, uses UTC ISO timestamp and monotonic age; image freshness
is fresh through two seconds then stale. Presence confidence may be null if no
detector confidence is supplied; position values are normalized. History uses
PHOS receipt timestamps and six-hour RAM retention; it is not a durable log.

REST output is specified by `docs/api/openapi.yaml` but several read models are
open/dynamic objects, so the file does not describe every optional field or
runtime status in exhaustive generated form. The OpenAPI contract is not an
MCP schema and not a promise that MCP and REST fields are identical.

## 22. Error contracts

| Layer | Verified error form | Notes |
|---|---|---|
| REST authentication | HTTP 401 JSON API error envelope | Session missing/invalid. |
| REST password gate | HTTP 403 JSON API error envelope | Initial password change required. |
| REST validation/domain | `ApplicationError` JSON `{error:{code,message,details}}` and its HTTP status | Codes/status vary by operation; invalid body often 400, service unavailable 503, state conflict 409. |
| REST unexpected exception | Sanitized HTTP 500 `internal_error` envelope | Server logs exception; client receives generic message. |
| MCP authentication | Protocol request failure/rejection before tool/resource handler | No HTTP-vs-MCP numeric contract promised for every transport path. |
| MCP permission | Tool/resource error text includes `permission_denied`, operation and required permission | A tool failure, not an HTTP 403 JSON envelope. |
| MCP application validation/capability/runtime | Sanitized MCP tool/resource error category (e.g. invalid_argument, unsupported_capability, service_unavailable, runtime_failure, semantic_error) | No stable numeric error code or universal retryability contract. |
| MQTT provider | Internal bounded status/error and rejected observation reason; not an external REST response | Network and payload errors do not imply command retry safety. |
| MCP notification | No durable error/event queue contract | Lost/disconnected cues require new read after reconnect. |

Clients should not automatically retry uncertain side effects (speech, state,
signals) merely because the response was lost. MCP Bridge docs explicitly say
it does not automatically retry `tools/call`; PHOS REST likewise exposes no
idempotency key contract.

## 23. Transport and connectivity limitations

MCP defaults to local loopback Streamable HTTP `/mcp`; REST/Web Admin share the
configured Web listener; MQTT PHOS acts as a client connecting to configured
brokers. These are separate sockets and trust boundaries. Loopback is not
reachable from another host absent a deliberate route; PHOS provides no cloud
relay. TLS/reverse proxy/network access policy is deployment-managed for REST
and MCP. No public Internet exposure or named tunnel is certified here. No
broker-to-PHOS public inbound HTTP endpoint is implied by MQTT ingestion.

## 24. Compatibility and versioning evidence

`/api/v1` is an implemented path version. No repository-wide backward
compatibility SLA or negotiation header was found. OpenAPI declares 3.1.0 and
package metadata reports PHOS 1.9.0; neither establishes stability guarantees
for all fields. MCP dependency range is `mcp>=2.0,<3`; the checked test asserts
the 2026-07-28 protocol revision using its installed SDK. Do not infer every
compatible revision from the SDK range. MQTT protocol modes are explicitly
configured, but source-specific payload/announcement support remains a PHOS
subset. External MCP client compatibility is not certified based solely on
protocol conformance; bridge/client claims in docs derive from separately
recorded external evidence unavailable for reproduction in this task.

## 25. Diagram inventory and corrections

| Diagram | Location | Purpose | Evidence | Action | Limitation |
|---|---|---|---|---|---|
| MCP client/PHOS/agent permission boundary | `docs/mcp.md` | Show client → bridge → HTTP → identity/profile/service | MCP middleware, bridge docs, Step 10 | Preserved | Bridge is external; no visual rendering check |
| MCP event cue and reread sequence | `docs/mcp-overview.md`, `mcp.md`, `architecture/mcp-semantic-contract.md` | Show URI notification followed by client read/host decision | MCP event bridge and SDK listener | Retained; public security text corrected | Does not diagram per-URI permission flaw; audit explains privately |
| REST processing/endpoint details | `docs/remote-api.md`, OpenAPI | Human-facing REST and request contract | Flask blueprint/application service | Added endpoint inventory, no new diagram | No live request/schema comparison |
| Output/agent interaction | `docs/architecture.md`, `mcp.md` | Shared outputs and leases | Application service/lease managers | Preserved | No output execution |
| MQTT observation flow | `docs/mqtt.md`, architecture observation model | Broker input to qualified physical context | MQTT provider/runtime | Preserved | No live broker |

No diagram was added or redrawn. Existing sequence and architecture diagrams
match their intended abstract responsibilities; no Mermaid/browser visual
validation was claimed.

## 26. Canonical technical references

| Contract | Canonical technical reference |
|---|---|
| MCP transport, auth, tools/resources, subscriptions and bridge boundary | `docs/mcp.md` |
| User integration workflow and client limitations | `docs/mcp-overview.md` |
| REST paths, request examples, session security and SSE | `docs/remote-api.md` |
| REST schema/API documentation | `docs/api/openapi.yaml` |
| MQTT provider/config/discovery/source observations | `docs/mqtt.md` |
| ESPHome via MQTT example | `docs/esphome-mqtt.md` |
| Security adapter architecture/output ownership | `docs/architecture.md` |
| Physical context / measurement semantics | `docs/architecture/physical-context.md`, `physical-observation-model.md` |

## 27. Duplicate content reduced or retained

No pages were moved, merged, renamed or removed. `mcp-overview.md` remains a
user workflow page; exact tool/resource/security contracts stay in `mcp.md`.
`remote-api.md` links the OpenAPI contract and gives selected semantics rather
than copying every response schema. MQTT operational detail stays in
`mqtt.md`; the ESPHome example remains short and links to it. Architecture
remains canonical for internal service and output arbitration rules. Prior
audit reports were not rewritten.

## 28. Important repository evidence

- MCP registration, middleware, URI event mapping and HTTP lifecycle:
  `src/robot/mcp/server.py`; exported catalogs `MCP_TOOL_NAMES` and
  `MCP_RESOURCE_URIS` in the same file/module.
- MCP identity/authentication: `src/robot/services/agent_identity.py`;
  credential lifecycle services in `agent_credentials.py` and `agent_management.py`.
- Permission IDs/profiles/operation mapping and service enforcement:
  `src/robot/services/agent_permissions.py`.
- Physical history validation/retention: `src/robot/services/temporal_history.py`.
- REST route registration/body parsing/error mapping: `src/robot/web/api.py`.
- Web Admin session, global auth, CSRF setup and blueprint exemption:
  `src/robot/web/app.py` (`require_authentication`, `CSRFProtect`, `csrf.exempt(api)`).
- REST schema served by app: `src/robot/web/openapi.py`, `docs/api/openapi.yaml`.
- MQTT runtime/provider/config: `src/robot/runtime.py`,
  `src/robot/hardware/mqtt_provider.py`, `src/robot/mqtt_config.py`,
  `src/robot/mqtt_discovery.py`.
- Existing tests inspected, not run: `tests/test_mcp_server.py`,
  `tests/test_mcp_authentication_modes.py`, `tests/test_agent_permissions.py`,
  `tests/test_agent_credentials.py`, `tests/test_web.py`,
  `tests/test_mqtt_provider.py`, `tests/test_mqtt_discovery.py`,
  `tests/test_mqtt_reconfiguration.py`, and `tests/test_mqtt_live.py`.
- Installed SDK source was read to confirm the `ListenHandler` URI filter
  behavior; SDK behavior is not a PHOS-specific permission check.
- External `phos-mcp-bridge` implementation is absent from this checkout.

## 29. Updated original finding dispositions

| Finding | Step 12 disposition |
|---|---|
| PHOS-DOC-002 | Remains **UNRESOLVED** as instructed. |
| PHOS-DOC-003 | Remains **UNRESOLVED** as instructed. |
| PHOS-DOC-009 | Remains **UNRESOLVED** as instructed; Step 11 source/history reconciliation did not repair the frozen installer summary. |
| STEP08-IMPL-01 subscription permission | Source review confirms URI/timing metadata can reach an authenticated client lacking the resource read permission; content reads remain permission-checked. Keep open for separate security review. |

## 30. New implementation or security findings

### STEP12-SEC-01 — REST JSON API CSRF exemption

- **Interface:** REST `/api/v1` mutation routes.
- **Source evidence:** `src/robot/web/app.py` installs `CSRFProtect(app)` and
  calls `csrf.exempt(api)` for the API blueprint; the same global session gate
  authenticates the routes. The session cookie is configured HttpOnly and
  SameSite Strict.
- **Behavior:** authenticated session-cookie JSON mutations do not pass through
  Flask-WTF CSRF validation; this differs from Web Admin form routes.
- **Impact/uncertainty:** cross-site exploitability is not established by this
  source review; JSON content-type, SameSite behavior, browser policy, network
  exposure and deployment are relevant. No live test was performed.
- **Recommendation:** conduct a separate security review of the intended
  browser/API trust boundary and CSRF policy. No implementation change here.

### STEP08-IMPL-01 — MCP subscription URI metadata

Detailed evidence and limits are in §11. URI/timing metadata is not content,
but is protected-resource change information. Engineering/security review
should decide whether to filter subscription acknowledgements/events by the
request identity's resource permissions. Do not treat this documentation step
as remediation.

## 31. Complete list of modified and created files

Modified by Step 12:

- `docs/mcp.md` — added tool/resource inventories and static-discovery
  distinction; corrected subscription notification permission wording.
- `docs/remote-api.md` — added all registered REST method/path operations,
  session/CSRF distinction, versioning qualification and SSE exception.

Created:

- `docs-audit/step-12-apis-and-protocols.md` — this unpublished audit.

No implementation source, protocol schema, application configuration, test,
dependency, script, firmware or CI file was modified. `mkdocs.yml`, Home page,
installation docs and public URLs were not edited in this step. Several were
already modified in the working tree; those pre-existing edits were preserved.

## 32. Validation results

- `.venv/bin/mkdocs build --strict`: **passed**; documentation generated successfully in 3.91 seconds. MkDocs emitted the upstream Material/MkDocs 2.0 notice; it did not prevent the strict build.
- `git diff --check`: **passed** with no whitespace errors. The untracked audit report was separately scanned for trailing whitespace.
- Application tests: **not run by instruction**; relevant tests were inspected
  only and no passing result is claimed.
- Live MCP/REST, Web Admin browser, MQTT broker, named client, or external
  bridge validation: **not performed**.

## 33. Known limitations

No live server/API requests, security tests, browser rendering, bridge/client
test, or MQTT broker connection was performed. Existing test code was inspected
for scope, not executed. The external bridge source was unavailable. The
OpenAPI file has generic/dynamic schema areas and route error lists are not
exhaustive per handler. MCP SDK subscription semantics were read from the
installed dependency source; no independent spec-conformance suite was run.

## 34. Recommended scope for STEP 13

Proceed only after review/authorization. STEP 13 should focus on developer
environment and contribution procedures: reconcile setup commands, supported
Python/tool versions, reproducible test/lint/build commands, optional hardware
dependencies, secret handling and contribution workflow against repository
configuration and CI. Preserve frozen installation documentation and all
unresolved findings. Do not include implementation fixes, security remediation,
or the comprehensive visual review reserved for Step 14 unless separately
authorized.
