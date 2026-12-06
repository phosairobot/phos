# OpenAI Agents SDK + PHOS

This example connects the official OpenAI Agents SDK to PHOS's authenticated
Streamable HTTP MCP endpoint. It adds no OpenAI dependency to the PHOS runtime
and needs no Raspberry Pi or physical sensors.

## Compatibility

The reported end-to-end example run used Python 3.11 in a virtual environment
separate from PHOS. The installed SDK set in that environment is:

| Package | Version |
| --- | ---: |
| `openai-agents` | `0.26.2` |
| `mcp` | `2.3.0` |
| `openai` | `3.65.0` |

These versions are pinned in `requirements.txt` to make the example reproducible.
The MCP transport and tool filtering use the Agents SDK's `MCPServerStreamableHttp`
and `tool_filter` APIs. The explicit tool-call check reads `RunResult.new_items`
using the public `ToolCallItem` and `ToolCallOutputItem` types.
See the [Agents SDK MCP guide](https://openai.github.io/openai-agents-python/mcp/)
and [run results reference](https://openai.github.io/openai-agents-python/results/)
for the supported interfaces.

## Start PHOS

Follow the canonical [Headless Simulation guide](../../docs/headless-simulation.md)
for Docker build and startup, observer credential bootstrap, health checks,
scenario selection, and troubleshooting. Run the SDK setup below in a separate
virtual environment. Docker build and container startup are separate commands.

## Create an isolated Agents SDK environment

Run these commands from the repository root. This virtual environment is
separate from PHOS and from any existing Python environment:

```bash
python3.11 -m venv .venv-openai-agents
source .venv-openai-agents/bin/activate
python -m pip install --upgrade pip
python -m pip install -r examples/openai_agents_sdk/requirements.txt jupyterlab ipykernel
python -m ipykernel install --user --name phos-openai-agents --display-name 'Python 3.11 (PHOS OpenAI Agents)'
```

Set secrets in the environment that will launch Jupyter. The API key is used
only when an agent-run cell executes and may incur OpenAI API charges.

```bash
read -s OPENAI_API_KEY
export OPENAI_API_KEY
export PHOS_MCP_URL='http://127.0.0.1:8001/mcp'
export OPENAI_MODEL='gpt-4.1-mini'
```

Paste the API key when the silent `read` waits for input, then press Enter.

Keep the `PHOS_MCP_TOKEN` variable set in the same shell from the Docker
bootstrap step; do not print or paste the token into source files.

Launch the notebook:

```bash
python -m jupyter lab examples/openai_agents_sdk/physical_awareness.ipynb
```

Choose the **Python 3.11 (PHOS OpenAI Agents)** kernel if Jupyter asks. Run all
cells from top to bottom. The notebook verifies package versions and MCP tool
discovery. Its final agent cell makes a paid model request, filters the model's
MCP tools to `phos_get_physical_context`, and checks the SDK run items for both
the matching tool call and a corresponding tool output. No notebook output is
checked in, and model prose is not treated as deterministic expected output.

## What this example demonstrates

- **Freshness:** `age_seconds` is based on receipt time. A stale fixture remains
  stale; reading context does not refresh its timestamp.
- **Provenance:** `simulation` identifies scenario data. It does not claim that
  native hardware produced the readings.
- **Authorization:** the bearer identifies the observer agent, and PHOS enforces
  its permissions at the server. SDK tool filtering narrows tools exposed to
  this agent but does not replace PHOS authorization.
- **No hardware requirement:** native sensor providers and hardware fields are
  disabled for the headless scenario. Only simulated external observations are
  available.

## Manual validation record

The PHOS maintainer reports that the full suite passed on Mac (1,862 passed,
2 skipped), targeted tests passed (13 passed), Docker remained healthy, the
authenticated MCP endpoint exposed 17 tools, observer permissions and periodic
refresh were verified, and 42 of 42 expected observations were available in an
extended Docker run. The maintainer also reports successful execution of
`physical_awareness.py` with the separate Agents SDK environment. These are
reported manual results; running this README or opening the notebook in another
environment does not imply those checks were repeated there.

See [`physical_awareness.ipynb`](physical_awareness.ipynb) for the tutorial and
[`../../docs/headless-simulation.md`](../../docs/headless-simulation.md) for the
PHOS simulation lifecycle, scenario semantics, and automated test boundaries.
