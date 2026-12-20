"""Authenticated MCP contract on the real non-simulation headless runtime."""
import asyncio
import json
import os
import socket
import time

import pytest

pytest.importorskip("mcp")

from robot.config import RuntimeConfig, load_document
from robot.main import async_main
from robot.secrets import SecretsService
from robot.services import AgentCredentialService


def _reserve_port() -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", 0))
    return listener


async def _connect(url, token):
    from mcp.client import Client
    from mcp.client.streamable_http import httpx2 as httpx, streamable_http_client

    http = httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    return http, Client(streamable_http_client(url, http_client=http), cache=None)


async def _wait_for_listener(host, port, task):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if task.done():
            task.result()
            raise AssertionError("PHOS exited before MCP became ready")
        try:
            _reader, writer = await asyncio.wait_for(asyncio.open_connection(host, port), .2)
        except (OSError, asyncio.TimeoutError):
            await asyncio.sleep(.05)
        else:
            writer.close()
            await writer.wait_closed()
            return
    raise TimeoutError("PHOS MCP listener did not become ready")


@pytest.mark.skipif(os.environ.get("PHOS_SOCKET_INTEGRATION") != "1",
                    reason="requires an environment that permits loopback sockets")
def test_authenticated_mcp_without_simulation_or_physical_providers(tmp_path):
    reservation = _reserve_port()
    port = reservation.getsockname()[1]
    document = load_document()
    document["simulation"] = {"enabled": False, "scenario_file": None}
    document["display"]["backend"] = "memory"
    document["mcp"].update({"enabled": True, "host": "127.0.0.1", "port": port, "path": "/mcp",
                            "authentication": {"mode": "bearer", "anonymous_permission_profile": "observer"}})
    document["agents"] = {"default_agent": "observer", "entries": [{
        "id": "observer", "display_name": "Observer", "permission_profile": "observer",
        "credential": {"type": "bearer", "secret_ref": "mcp.p01_observer.token"}}, {
        "id": "expressive", "display_name": "Expressive", "permission_profile": "standard",
        "credential": {"type": "bearer", "secret_ref": "mcp.p01_expressive.token"}}]}
    for section in ("hardware_controller", "mqtt", "esphome"):
        document[section]["enabled"] = False
    for sensor in document["sensors"].values():
        sensor["enabled"] = False
    document["vision"]["face_tracking_enabled"] = False
    document["vision"]["camera_preview"]["enabled"] = False
    document["expression"]["enabled"] = False
    document["voice"]["enabled"] = False
    document["startup"]["ready_sound"]["enabled"] = False
    document["web"]["enabled"] = False
    document["logging"]["file"] = None
    config = RuntimeConfig.from_dict(document, base_dir=tmp_path)
    credential_service = AgentCredentialService(
        config.agent_registry, SecretsService(tmp_path / ".phos-secrets"))
    token = credential_service.create("observer").token
    expressive_token = credential_service.create("expressive").token
    reservation.close()

    async def exercise():
        task = asyncio.create_task(async_main(config=config))
        url = f"http://127.0.0.1:{port}/mcp"
        try:
            await _wait_for_listener("127.0.0.1", port, task)
            http, client = await _connect(url, token)
            try:
                async with client:
                    status = await client.call_tool("phos_get_status", {})
                    assert not status.is_error
                    context_result = await client.call_tool("phos_get_physical_context", {})
                    assert not context_result.is_error
                    context = json.loads(context_result.content[0].text)
                    assert context["external_observations"] == []
                    assert not any(row.get("provenance") == ["simulation"]
                                   for row in context["external_observations"])
                    for observation_name in ("environment", "air_quality", "motion"):
                        observation = context[observation_name]
                        assert observation["status"] in {"disabled", "unavailable"}
                        assert observation["available"] is False
                    assert context["environment"]["temperature_c"] is None
                    assert context["air_quality"]["eco2_ppm"] is None
                    assert context["motion"]["motion_state"] is None
                    denied = await client.call_tool("phos_set_expression", {"expression": "curious"})
                    assert denied.is_error
                    denied_eye = await client.call_tool("phos_set_eye_gaze", {
                        "x": .5, "y": -.4, "duration_ms": 1000, "transition_ms": 200})
                    assert denied_eye.is_error
            finally:
                await http.aclose()
            http, client = await _connect(url, expressive_token)
            try:
                async with client:
                    for name, arguments in (
                        ("phos_set_eye_gaze", {"x": .5, "y": -.4, "duration_ms": 1000, "transition_ms": 200}),
                        ("phos_set_pupil_size", {"scale": 1.25, "duration_ms": 800, "transition_ms": 200}),
                        ("phos_blink", {"count": 2, "interval_ms": 350}),
                    ):
                        result = await client.call_tool(name, arguments)
                        assert not result.is_error
                        data = json.loads(result.content[0].text)
                        assert data["accepted"] is True
                        assert data["output_mode"] == "memory"
                    result = await client.call_tool("phos_set_eye_gaze", {
                        "x": 1, "y": 0, "duration_ms": 250, "transition_ms": 200})
                    assert result.is_error
            finally:
                await http.aclose()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(exercise())
