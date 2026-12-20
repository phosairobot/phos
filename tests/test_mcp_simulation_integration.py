"""Real loopback MCP regression for the normal PHOS simulation entry point."""
import asyncio
import os
import socket
import time
from pathlib import Path

import pytest

pytest.importorskip("mcp")

from robot.config import RuntimeConfig, load_document
from robot.main import async_main
from robot.secrets import SecretsService
from robot.services import AgentCredentialService


def _exception_leaves(error: BaseException):
    """Yield nested exception leaves without treating an outer group as evidence."""
    if isinstance(error, BaseExceptionGroup):
        for nested in error.exceptions:
            yield from _exception_leaves(nested)
    else:
        yield error


def _is_authentication_rejection(error: BaseException) -> bool:
    """Accept only explicit authentication/policy rejection, never transport failure."""
    from httpx2 import HTTPStatusError

    leaves = tuple(_exception_leaves(error))
    if not leaves:
        return False
    for leaf in leaves:
        if isinstance(leaf, HTTPStatusError):
            if leaf.response.status_code not in {401, 403}:
                return False
            try:
                payload = leaf.response.json()
            except Exception:
                return False
            if "authentication_failed" not in str(payload):
                return False
        elif isinstance(leaf, PermissionError):
            if "authentication_failed" not in str(leaf).lower():
                return False
        elif isinstance(leaf, (OSError, TimeoutError, asyncio.TimeoutError)):
            return False
        elif "authentication_failed" not in str(leaf).lower():
            return False
    return True


def test_nested_exception_analysis_requires_authentication_failure():
    assert _is_authentication_rejection(ExceptionGroup(
        "unhandled errors in a TaskGroup", [PermissionError("authentication_failed")]))
    assert not _is_authentication_rejection(ExceptionGroup(
        "unhandled errors in a TaskGroup", [ConnectionError("connection refused")]))
    assert not _is_authentication_rejection(ExceptionGroup(
        "unhandled errors in a TaskGroup", [PermissionError("other policy error")]))


def _reserve_port() -> socket.socket:
    """Keep the ephemeral port reserved until immediately before runtime start."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    return listener


def _simulation_config(tmp_path, scenario: str, port: int) -> RuntimeConfig:
    document = load_document()
    document["simulation"] = {"enabled": True, "scenario_file": str((Path.cwd() / "simulation/scenarios" / scenario).resolve())}
    # This transport regression exercises deterministic headless execution;
    # simulation itself does not imply a display backend.
    document["display"]["backend"] = "memory"
    document["mcp"].update({"enabled": True, "host": "127.0.0.1", "port": port, "path": "/mcp",
                            "authentication": {"mode": "bearer", "anonymous_permission_profile": "observer"}})
    document["agents"] = {"default_agent": "observer", "entries": [{"id": "observer", "display_name": "Observer",
        "permission_profile": "observer", "credential": {"type": "bearer", "secret_ref": "mcp.simulation_observer.token"}}]}
    for section in ("hardware_controller", "mqtt", "esphome"):
        document[section]["enabled"] = False
    for sensor in document["sensors"].values(): sensor["enabled"] = False
    document["startup"]["ready_sound"]["enabled"] = False
    document["logging"]["file"] = None
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    service = AgentCredentialService(config.agent_registry, SecretsService(tmp_path / ".phos-secrets"))
    return config, service.create("observer").token


async def _connect(url, token):
    from mcp.client import Client
    from mcp.client.streamable_http import httpx2 as httpx, streamable_http_client
    client_http = httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    return client_http, Client(streamable_http_client(url, http_client=client_http), cache=None)


async def _wait_for_listener(host: str, port: int, runtime_task: asyncio.Task, timeout: float = 10.0) -> None:
    """Wait for the actual TCP listener and surface startup failures immediately."""
    deadline = time.monotonic() + timeout
    while True:
        if runtime_task.done():
            # result() propagates the original startup exception, if present.
            runtime_task.result()
            raise AssertionError("PHOS runtime exited before MCP became ready")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError(f"PHOS MCP listener did not become ready within {timeout:g}s")
        try:
            _reader, writer = await asyncio.wait_for(
                asyncio.open_connection(host, port), timeout=min(0.25, remaining))
        except (OSError, asyncio.TimeoutError):
            await asyncio.sleep(min(0.05, remaining))
        else:
            writer.close()
            await writer.wait_closed()
            return


@pytest.mark.parametrize(("scenario", "expected_status"), [
    ("normal.json", "available"), ("stale_observations.json", "stale"), ("sensor_unavailable.json", "unavailable"),
])
@pytest.mark.skipif(
    os.environ.get("PHOS_SOCKET_INTEGRATION") != "1",
    reason="requires an environment that permits loopback sockets",
)
def test_real_mcp_simulation_bearer_context_and_observer_permissions(tmp_path, scenario, expected_status):
    reservation = _reserve_port()
    port = reservation.getsockname()[1]
    config, token = _simulation_config(tmp_path, scenario, port)
    reservation.close()

    async def exercise():
        task = asyncio.create_task(async_main(config=config))
        url = f"http://127.0.0.1:{port}/mcp"
        try:
            await _wait_for_listener("127.0.0.1", port, task)
            http, client = await _connect(url, token)
            try:
                async with client:
                    tools = await client.list_tools()
                    assert "phos_get_physical_context" in {tool.name for tool in tools.tools}
                    result = await client.call_tool("phos_get_physical_context", {})
                    import json
                    context = json.loads(result.content[0].text)
                    rows = context["external_observations"]
                    assert rows and all(row["provider"]["type"] == "simulation" for row in rows)
                    assert rows[0]["status"] == expected_status
                    denied = await client.call_tool("phos_set_expression", {"expression": "happy"})
                    assert denied.is_error
            finally:
                await http.aclose()
            rejected_http, rejected = await _connect(url, "invalid-token")
            try:
                with pytest.raises(BaseException) as rejection:
                    async with rejected:
                        pass
                assert _is_authentication_rejection(rejection.value)
                assert rejected._session is None
            finally:
                await rejected_http.aclose()

            # Bearer-only mode has no anonymous fallback: absent credentials
            # must fail authentication during initialize as well.
            anonymous_http, anonymous = await _connect(url, "")
            anonymous_http.headers.pop("Authorization", None)
            try:
                with pytest.raises(BaseException) as anonymous_rejection:
                    async with anonymous:
                        pass
                assert _is_authentication_rejection(anonymous_rejection.value)
                assert anonymous._session is None
            finally:
                await anonymous_http.aclose()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(exercise())
