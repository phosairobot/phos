---
hide:
  - toc
---

# OpenAI Agents SDK

The [PHOS physical awareness example](https://github.com/phosairobot/phos/tree/main/examples/openai_agents_sdk)
connects the OpenAI Agents SDK to PHOS's authenticated Streamable HTTP MCP
endpoint. It works with headless simulation and does not require Raspberry Pi
hardware. The example is optional and its dependencies are not installed with
PHOS.

The documented compatible environment is Python 3.11 in a separate virtual
environment, with these pinned packages:

| Package | Version |
| --- | ---: |
| `openai-agents` | `0.26.2` |
| `mcp` | `2.3.0` |
| `openai` | `3.65.0` |

The exact setup commands, Docker bootstrap reference, scenario selection, and
notebook launch procedure are maintained in the example
[README](https://github.com/phosairobot/phos/blob/main/examples/openai_agents_sdk/README.md). It launches Jupyter with the
notebook's dedicated kernel. The notebook has no saved cell outputs and is
intended to run sequentially from a clean environment.

The example filters the SDK tool list to `phos_get_physical_context`, then
checks `RunResult.new_items` for the matching `ToolCallItem` and
`ToolCallOutputItem`. This confirms actual invocation and returned tool data;
it does not assume generated model text proves a call. A model-run cell sends a
real OpenAI API request and may incur charges. No API key is needed to install
dependencies, start PHOS, or inspect the notebook.

The example README records maintainer-reported manual validation results.
Those reports are maintainer evidence, not checks rerun by every notebook user.
