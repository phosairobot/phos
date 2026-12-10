---
hide:
  - toc
---

# AI Agent Integration

PHOS provides a physical I/O layer through the Model Context Protocol (MCP).
The external agent and its host decide what to ask and when to reason. PHOS
provides qualified physical context and executes supported, authorized requests
through its local runtime. PHOS does not automatically invoke an LLM when a
physical observation changes.

[![The external agent and host own reasoning while PHOS owns physical observation, authorization and execution](assets/diagrams/separation-of-responsibilities.svg){ .phos-diagram }](assets/diagrams/separation-of-responsibilities.svg)

## Host, client and PHOS

The **host** runs the agent workflow and decides whether to invoke its model.
Its **MCP client** connects to PHOS's Streamable HTTP MCP server, retrieves
Resources and calls tools. A client must support the relevant transport and
features; compatibility is not guaranteed for every MCP product. PHOS checks
the configured agent identity, permission profile and current capability before
returning protected data or executing a supported action. Device drivers and
GPIO remain behind PHOS services.

`phos_get_status` works as a first tool call. `phos_get_physical_context`
retrieves current semantic context, including separately authorized external
observations when present. Read-only Resources such as `phos://physical-context`
offer another retrieval path. A `standard` agent may request supported
expressive outputs such as `phos_set_expression` or `phos_speak`; an `observer`
agent cannot. See the [tool, Resource and permission inventory](mcp.md).

## React to changes

[![A PHOS resource change produces a URI-only cue; the MCP client rereads the resource and the external host decides whether to reason](assets/diagrams/event-driven-awareness.svg){ .phos-diagram }](assets/diagrams/event-driven-awareness.svg)

Clients that support MCP revision `2026-07-28` and `subscriptions/listen` can
listen for selected Resource changes. A notification contains a URI only. The
client must call `resources/read` for current data; the host then decides
whether to invoke the agent. Delivery is best effort, with no replay, and
ordinary numeric samples and camera snapshots do not generate these cues.
PHOS currently authenticates subscription requests but does not check the
requested URI's read permission at registration or broadcast. Cue timing can
therefore reveal change metadata; Resource reads remain permission checked.
See the [subscription contract and limitation](mcp.md#async-resource-change-subscriptions).

## Choose an integration path

- [Connect an MCP client](developer-quickstart.md) to a running PHOS instance.
- Read the [ChatGPT integration status](chatgpt-integration.md) before
  configuring a ChatGPT custom MCP connection. Transport reachability and
  PHOS bearer authentication are separate requirements.
- Follow the [OpenAI Agents SDK tutorial](openai-agents-sdk.md) for a Python
  agent using the SDK's Streamable HTTP MCP support and an explicit tool-call
  check. Its [interactive Jupyter notebook](https://github.com/phosairobot/phos/blob/main/examples/openai_agents_sdk/physical_awareness.ipynb)
  walks through the example.
- For a hardware-free local environment, use the
  [Headless Simulation guide](headless-simulation.md).

## MCP, authentication, and permissions

PHOS exposes tools and resources through Streamable HTTP MCP. A client can
discover tools, but discovery does not grant authorization. PHOS authenticates
the bearer credential to a registered agent and enforces the agent's
permissions when protected operations are used. Use a dedicated `observer`
profile for read-only access. It can read status and physical context; it cannot
request expressive outputs. The `standard` profile includes action permissions
as documented in the [MCP reference](mcp.md).

SDK-side tool filtering can constrain what a model receives, but it does not
replace server-side authorization. Keep tokens out of notebooks, source control,
URLs, and logs. See the [MCP client quickstart](developer-quickstart.md) for
credential creation and secure client setup.

## Read physical context conservatively

`phos_get_physical_context` returns structured native context and, where
configured and authorized, separate `external_observations`. It does not merge
providers or infer that distinct sources describe the same device.

- **Availability:** `available` observations may carry a value. An
  `unavailable` or `unknown` observation has no current value. Missing data is
  not a zero or an inferred measurement.
- **Freshness:** `age_seconds`, `fresh`, and `stale_after_seconds` describe
  receipt-time freshness. A stale observation suppresses its value. Reading the
  context does not refresh its timestamp.
- **Provenance:** the provider and provenance fields identify where the
  observation entered PHOS. `simulation` means deterministic fixture data, not
  native hardware sensing.
- **Authorization:** external observations are returned only for currently
  authorized sources. Revoked or unauthorized sources are excluded.

Native hardware fields and simulated `external_observations` are distinct. In
headless simulation, native hardware providers remain disabled while scenario
samples use the normal external observation ingress.

## Verify the tool call

The OpenAI Agents SDK example restricts the allowed MCP tools to
`phos_get_physical_context` and inspects the supported `RunResult.new_items`
types for a matching tool call and corresponding tool output. This verifies
that the SDK invoked the PHOS tool; generated prose alone is not evidence that
the tool ran. The notebook includes the same explicit check. Running its agent
cell sends a request to the configured OpenAI model and may incur API charges.

See the [SDK guide](openai-agents-sdk.md) for isolated installation and manual
execution steps. The [technical MCP reference](mcp.md) remains the contract for
all tool inputs, outputs, and permissions.
