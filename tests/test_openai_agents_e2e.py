"""Opt-in paid OpenAI validation; never runs from the normal test suite."""
import os
import asyncio
import pytest


pytestmark = pytest.mark.skipif(os.environ.get("PHOS_OPENAI_E2E") != "1",
                                reason="set PHOS_OPENAI_E2E=1 to authorize paid OpenAI validation")


def test_openai_agent_can_interpret_phos_over_mcp():
    pytest.importorskip("agents")
    if not os.environ.get("OPENAI_API_KEY") or not os.environ.get("PHOS_MCP_TOKEN"):
        pytest.skip("OPENAI_API_KEY and PHOS_MCP_TOKEN are required")
    from examples.openai_agents_sdk.physical_awareness import main
    asyncio.run(main())
