# STEP 08 — PHOS and AI Agents: User Documentation and Integration Workflows

## 1. Executive summary

Step 08 improves the user-facing explanation of connecting an external AI
agent to PHOS. The documentation now separates PHOS's local physical and
runtime responsibilities from the external host/model's reasoning and
workflow decisions; gives a credentialed first-connection procedure; explains
the two built-in permission profiles; and describes practical, multi-agent,
on-demand and notification workflows with their limits.

Implementation was inspected read-only. No application, configuration,
installer, test, firmware, dependency or CI files were changed. No named
third-party MCP client, browser rendering, physical device or live external
integration was tested. The strict documentation build and whitespace check
are the only validation commands in scope.

## 2. Agent documentation baseline

The Step 01–07 audit reports were reviewed: `step-01-documentation-audit.md`,
`step-02-technical-consistency.md`, `step-03-navigation-restructuring.md`,
`step-04-homepage-product-identity.md`, `step-05-hardware-and-bom.md`,
`step-05b-installation-reliability.md`, `step-06-quick-start-and-installation.md`
and `step-07-user-guide.md`. Prior reports and their unresolved findings were
preserved. Existing agent information was distributed among the conceptual
guide, MCP overview/reference, developer quickstart, Web Admin manual and use
cases. The overview/quickstart mixed user steps with protocol details and
included compatibility wording that exceeded repository evidence.

Canonical roles after this step:

| User task | Canonical page |
|---|---|
| Understand PHOS and an external agent | `docs/how-phos-works.md`, with the user capability guide in `docs/mcp-overview.md` |
| Configure agent identity and credential | `docs/web-administration.md` (`Settings → Agents`) |
| Connect and perform a first interaction | `docs/developer-quickstart.md` |
| Understand capabilities and user workflows | `docs/mcp-overview.md` and `docs/use-cases.md` |
| Protocol, authentication, schemas and implementation details | `docs/mcp.md` |

Pages remain at their existing paths and navigation is unchanged.

## 3. PHOS versus external AI agent responsibility analysis

`docs/how-phos-works.md` now describes PHOS as a physical interface with local
sensing, perception, semantic context, behavior, validation and physical
outputs. PHOS can run without an external agent. The external AI model/host
handles general reasoning, conversation, planning and deciding whether to
request a supported action. The MCP client connects the host to PHOS; host,
client and model may be components of one application or process. An external
agent cannot directly control PHOS GPIO, drivers or firmware through this
interface.

## 4. MCP conceptual explanation improvements

`docs/mcp-overview.md` introduces MCP as the compatible-system connection
through which PHOS exposes permitted information and supported actions. It
explains resources as information that can be read, tools as operations that
can be requested, and notifications as change cues. It links to `docs/mcp.md`
for protocol details rather than repeating the technical reference.

## 5. Supported agent capability summary

The user-facing capability table distinguishes optional hardware, settings,
permissions, evidence and limits. It does not imply that every local feature or
sensor is exposed to MCP.

| Agent capability | PHOS hardware requirements | Configuration requirements | Permission requirements | Implementation evidence | Limitations |
|---|---|---|---|---|---|
| Read runtime status | Running PHOS; no optional sensor | MCP enabled and reachable | `observer` or `standard` | `phos_get_status`, `phos://status`; agent application service | Reports state/availability, not proof all hardware is healthy |
| Read physical context/environment | None for the endpoint; configured sources determine available data | Configure a supported sensor/provider; separately authorize mapped external measurements | `observer` or `standard` | Physical-context tool/resources and source projections | Missing or unavailable readings are not fabricated; externally sourced measurements have separate mapping authorization |
| Read presence, attention and observed expression | Supported camera for camera-derived values | Vision enabled/configured | `observer` or `standard` (`read_perception`) | Perception tools/resources | These are system observations, not a diagnosis of a person's actual emotional state |
| Request visible-object labels | Camera and configured local model | Vision/object detection configured | `standard` (`read_perception`) | `phos_get_visible_objects` | On-demand labels/confidence; not continuous tracking or image delivery |
| Query retained measurement history/physical assessment | A configured source with retained history | History capability available | `standard` (`read_physical_history`) | `phos_query_measurements`, physical assessment and transition tools | In-memory retained data; discarded on restart; not every source supports history |
| Request a PHOS expression | Active display | MCP and display path available | `standard` (`act_expression`) | `phos_set_expression` | Local behavior/arbitration can supersede a temporary request |
| Request thinking visual/state | Active display for visible result | MCP available | `standard` (`act_state`) | `phos_set_state`; bounded state lease | Lease expires; local state has priority |
| Request spoken output | Speaker/audio output | TTS provider and speech path configured | `standard` (`act_speech`) | `phos_speak` | Bounded text; unavailable provider/device prevents speech; no microphone prerequisite |
| Signal user / sleep / wake | Depends on output and runtime state | Corresponding runtime capability | `standard` and action-specific permission | `phos_signal_user`, sleep/wake tools | PHOS validates current state/capability; output is shared with local behavior |

## 6. Agent configuration procedures

The Web Admin instructions use actual `Settings → Agents` operations: create an
immutable Agent ID, display name and built-in profile; edit display name,
profile and optional appearance settings; set the default; create, rotate or
revoke credentials; and delete a non-default agent after confirmation. A new
bearer is shown once and cannot be retrieved later. Rotation invalidates the
old bearer; revocation blocks that credential but leaves the identity/profile.
There is no per-agent enable switch or custom permission editor. Registry and
credential changes apply to subsequent requests without Reload/Restart.

## 7. First-client connection procedure

`docs/developer-quickstart.md` now directs users to confirm the MCP listener
under `Settings → Network → MCP`, create a dedicated credential-backed agent,
select a compatible client route, discover capabilities, read status, and
(with `standard`) optionally request `curious`. The minimal read needs no
optional sensor, microphone, speaker, ESP32 or Internet connection. The
expected result is described as a procedure expectation, not hardware-test
evidence. The guide links to the technical reference for full endpoint and
authentication details.

The configured endpoint is loopback by default. A remote client cannot reach a
loopback address directly. The docs describe the existing operator-managed SSH
forwarding example without claiming that it or any public relay is a PHOS
managed feature. Public exposure is not recommended.

## 8. Client compatibility and validation matrix

| Client or connection method | Required transport | Authentication requirements | Network requirements | Evidence | Validation status | Limitations |
|---|---|---|---|---|---|---|
| PHOS MCP server with an MCP SDK client in repository tests | Streamable HTTP | Test-configured identity/profile; auth cases covered by server tests | In-process test transport | `tests/test_mcp_server.py` and auth/permission tests | Automated server-contract tests; not an external product | Does not establish compatibility of a named commercial client |
| Generic compatible client on PHOS host | Streamable HTTP | Valid configured bearer recommended | Reach endpoint on same host; default is loopback | PHOS server implementation and documented default | Documented; not independently client-tested | Client must implement required MCP transport/auth safely |
| Generic client on another local-network host | Streamable HTTP | Valid bearer and agent profile | Listener must be reachable on trusted network; loopback default is insufficient | Config/read model and technical network docs | Architecture documented, no live network check | No network deployment procedure added here |
| Operator-managed SSH local forwarding | Streamable HTTP over forwarded local endpoint | PHOS bearer remains required | Operator establishes forwarding to a reachable PHOS endpoint | Existing example in `docs/mcp.md` | Documented, not experimentally validated in Step 08 | No PHOS-managed remote relay; forwarding security remains operator responsibility |
| `phos-mcp-bridge` plus a compatible stdio client | Client side stdio; upstream Streamable HTTP | Bridge uses `PHOS_MCP_TOKEN`; PHOS still authenticates | Bridge host must reach PHOS | Separate bridge repository/documented integration | Documented only; bridge and client not independently tested here | External component; follow its version-specific instructions |
| ChatGPT, Claude Desktop, Cursor or another named product | Product-specific | Product-specific | Product-specific | No current repository test/evidence proving product compatibility | Unknown / not independently validated | No product-specific setup or compatibility claim is made |

Architectural compatibility is not presented as tested client compatibility.

## 9. Local and remote connection limitations

The docs state the default `http://127.0.0.1:8001/mcp` endpoint and the
loopback reachability limit. The Web Admin MCP page exposes listener state and
port; the host and `/mcp` path are not edited there. A cloud-hosted agent
service cannot necessarily initiate a connection to a private Raspberry Pi.
An operator must provide a reviewed, reachable network path while preserving
PHOS authentication. No reverse tunnel, relay or public deployment procedure
was invented.

## 10. Authentication and permission documentation

The user pages distinguish authentication (which agent identity is presented)
from authorization (what its profile permits). `observer` permits status,
physical-context and perception reads. `standard` includes currently defined
history, camera and action permissions. Profiles are fixed groups, not a
custom permission editor. Tool discovery does not grant permission, and
resource/tool calls are individually checked.

The supplied config selects bearer mode, loopback and a `standard` anonymous
profile. Source inspection found a compatibility behavior when there are no
credential references: default identity resolution can occur without a bearer.
The guide warns users to create credential-backed identities before any
network-reachable listener and not to rely on that clean-config fallback. No
token or secret was added to documentation.

## 11. First successful interaction example

The documented example is `phos_get_status` or a read of `phos://status`,
followed optionally by `phos_set_expression(expression=curious)` with a
credentialed `standard` agent. The read-only step is the minimum-hardware path;
the display is required only to observe the expression. Source and automated
tests establish the PHOS-side contract. No external MCP client or physical
display action was exercised during this step.

## 12. Practical agent use cases

`docs/use-cases.md` now has task-based scenarios with purpose, prerequisites,
workflow, expected result and limits: status/expression, thinking state and
user signal, interpretation of available environmental observations, presence
change cues, speech output, multiple configured agents, and a supported
physical controller. It does not claim unsupported Home Assistant or CCS811
capabilities, and retains the standalone local-use section.

## 13. Multiple-agent operation

Multiple identities and concurrent MCP sessions are supported, each with its
own credential/profile. They share PHOS's display, speaker and controller
outputs; separate identities do not create an orchestrated collaboration
system. PHOS applies its local state/output rules. Thinking visuals have
bounded per-agent leases; other outputs follow shared runtime behavior. A
disconnect does not guarantee action cancellation or reversal. No global
exclusive-output lock or general action queue is promised.

## 14. On-demand versus event-driven interaction

On-demand means a user/workflow invokes the external host, which reads or calls
PHOS through its MCP client. The event-driven diagram shows a client listening
for a resource change cue, rereading the resource, and leaving any model
invocation decision to the host/application. Notifications are URI-only,
best-effort/coalesced cues; they contain no value and do not invoke an AI model.
They have no replay, and the snapshot resource has no change cues. Clients
must explicitly reread current data.

### Provisional implementation finding STEP08-IMPL-01

Read-only inspection found that subscription authentication is present, but
the subscription filter path does not apply the per-resource read permission
check used by resource reads. A lower-privilege client may learn that a
protected resource changed (URI/timing) without permission to read its
contents. Evidence: `McpSemanticEventBridge` and subscription handling in
`src/robot/mcp/server.py`, contrasted with permission checks in the agent
application/read path; existing subscription tests cover standard-profile
flows but not per-URI permission enforcement. Recommended engineering action:
review permission filtering for subscriptions and add focused tests before
relying on subscriptions across profiles. This is a documented finding only;
no implementation fix was made. It is not assigned a PHOS-DOC identifier.

## 15. Agent disconnection and unavailable-feature behavior

The guides avoid promising reconnection, delivery, rollback or automatic
recovery. Invalid credentials and missing permissions are rejected. Optional
hardware and unavailable/stale observations are represented as unavailable,
not fabricated. Speech depends on configured TTS/audio. Expression requests
may be superseded by local behavior. PHOS local operation remains independent
of the external model/host. The exact action state after a dropped response
may be uncertain; users are directed to inspect status before retrying.

## 16. Integration troubleshooting

The first-client guide provides symptom, safe checks and expected outcome for
unreachable endpoints, authentication/permission errors, transport mismatch,
missing resources/tools, unavailable optional hardware, expression
arbitration, speech prerequisites and notifications that do not invoke an
agent. It links to the MCP technical reference and does not advise bypassing
security controls.

## 17. Diagram changes

Added/updated user-level Mermaid diagrams in `docs/how-phos-works.md` and
`docs/mcp-overview.md` for responsibility boundaries, PHOS context/action
flow, multiple clients sharing PHOS and notification reread flow. Existing
Home conceptual diagram was not duplicated or changed in this step. Mermaid
source is present, but browser rendering was not visually checked.

## 18. User Guide versus Technical Documentation separation

User-facing pages explain setup, capability, permissions, workflow and limits.
`docs/mcp.md` remains authoritative for transport, auth modes, tool/resource
contracts, notifications and detailed networking. It received narrow
compatibility wording corrections, not a comprehensive protocol rewrite.
Further migration of mixed technical material is deferred to the scheduled
technical-reference work; no page was moved or renamed.

## 19. Duplicate content reduced or retained

The first-client page now points to the MCP overview, Web Admin procedure and
technical reference instead of repeating protocol catalogs. The use-case page
contains practical workflows; the overview summarizes capabilities. Existing
technical detail and cross-document overlap remain for the later project-wide
duplication review (PHOS-DOC-013/STEP 15).

## 20. Missing screenshots and visual assets

No authentic Web Admin or external-client screenshot was available or created.
The report records the gap rather than fabricating visuals. Needed evidence is
a current `Settings → Agents` flow and a real supported-client connection,
captured with credentials and private network details removed. Mermaid source
rendering also needs browser review.

## 21. Important repository evidence

Read-only evidence included `src/robot/mcp/server.py`,
`src/robot/services/agent_management.py`,
`src/robot/services/agent_permissions.py`, MCP application/read services,
`src/robot/web/templates/agents.html`, MCP/Web Admin templates,
`config/phos.yaml`, and `tests/test_mcp_server.py`,
`tests/test_agent_credentials.py`, `tests/test_agent_permissions.py` and
`tests/test_mcp_authentication_modes.py`. Evidence confirms server-side
Streamable HTTP test coverage and agent controls; it does not prove a named
external client's compatibility or physical behavior.

## 22. Updated original finding dispositions

| Finding | Step 08 disposition |
|---|---|
| PHOS-DOC-002 | Unresolved implementation issue; unchanged |
| PHOS-DOC-003 | Unresolved Python support policy; unchanged |
| PHOS-DOC-009 | Unresolved source/installer discrepancy; unchanged |
| PHOS-DOC-013 | Partially addressed for agent integration page roles and cross-links; project-wide duplication remains open |
| PHOS-DOC-017 | Partially addressed for agent integration terminology and task-led procedures; broad editorial work remains open |
| PHOS-DOC-018 | Strict build checks local docs only; external links and browser output remain unverified |

All other findings retain the latest Step 07/Step 05B dispositions. In
particular, PHOS-DOC-002, PHOS-DOC-003 and PHOS-DOC-009 remain unresolved as
directed. Step 08 documentation does not close an implementation finding.

## 23. New implementation issues

Only provisional `STEP08-IMPL-01` is recorded: subscription URI filters do not
appear to enforce per-resource read permissions. See §14 for evidence, impact
and recommended future engineering action. No fix is included in this
documentation-only step.

## 24. Complete list of modified and created files

Step 08 edited:

- `docs/how-phos-works.md`
- `docs/mcp-overview.md`
- `docs/developer-quickstart.md`
- `docs/use-cases.md`
- `docs/web-administration.md`
- `docs/mcp.md`
- `docs-audit/step-08-phos-and-ai-agents.md` (created)

`docs/use-cases.md`, `docs/web-administration.md` and `docs/mcp.md` already
had working-tree modifications before Step 08; this work preserved and
extended them. The repository has other pre-existing documentation changes,
including `docs/index.md`, `mkdocs.yml` and the frozen installation pages;
they were not edited during Step 08. No source, test, config, script, firmware,
dependency or CI file was edited.

## 25. Validation results

- `.venv/bin/mkdocs build --strict` — passed; documentation built successfully
  (MkDocs emitted its upstream Material/MkDocs 2.0 informational warning).
- `git diff --check` — passed with no whitespace errors.

No application tests, installer, hardware, browser or external MCP client were
run, as required by scope. The audit report is untracked at creation time, so
the Git diff whitespace check covers tracked modifications; the new report
was also reviewed as plain Markdown.

## 26. Known limitations

- No named external MCP client compatibility was validated.
- No physical PHOS hardware or live agent session was used.
- Browser layout and Mermaid output were not inspected.
- External URLs were not availability-checked.
- Subscription permission filtering requires engineering review.
- Existing STEP 01–07 working-tree changes and audit reports predate this step
  and remain preserved.

## 27. Recommended scope for STEP 09

Wait for owner review before selecting a next step. A suitable later
documentation-only scope could address a distinct user workflow or the
remaining canonical-page/duplication backlog, but it must preserve the frozen
installation docs and must not proceed automatically. The subscription
permission finding should be routed as a separate engineering review; it is
outside this documentation step.
