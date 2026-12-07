---
hide:
  - toc
---

# AI Agent Integration

PHOS provides **Physical I/O for AI Agents** through the Model Context
Protocol (MCP). An agent connects through a standard MCP client; PHOS keeps
device access, observation validation, and supported physical outputs inside
its runtime. PHOS is an integration boundary, not an agent orchestrator.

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
