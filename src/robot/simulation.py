# SPDX-License-Identifier: Apache-2.0
"""Deterministic, hardware-free physical observations for PHOS simulation."""
from __future__ import annotations

import json
import argparse
import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import yaml

from robot.physical import (ObservationKind, ObservationSink, ObservationStatus,
                            PhysicalConnection, PhysicalObservation, PhysicalProviderStatus,
                            PhysicalSource)

logger = logging.getLogger(__name__)


def prepare_config(source: Path, output: Path, scenario: Path, *, mcp_host: str = "127.0.0.1") -> None:
    """Materialize a complete, secret-free simulation configuration.

    This is an administrative setup helper, not a second configuration system:
    it derives a normal canonical RuntimeConfig document and validates it before
    writing.  The observer credential remains in SecretsService.
    """
    from robot.config import RuntimeConfig, atomic_write_text, load_document
    document = load_document(source)
    document["simulation"] = {"enabled": True, "scenario_file": str(Path(scenario).resolve())}
    document["display"]["backend"] = "memory"
    document["mcp"]["host"] = mcp_host
    document["mcp"]["authentication"] = {"mode": "bearer", "anonymous_permission_profile": "observer"}
    document["agents"] = {"default_agent": "simulation-observer", "entries": [{
        "id": "simulation-observer", "display_name": "PHOS simulation observer",
        "permission_profile": "observer", "credential": {"type": "bearer", "secret_ref": "mcp.simulation_observer.token"},
    }]}
    for section in ("hardware_controller", "mqtt", "esphome"):
        document[section]["enabled"] = False
    document["display"]["fullscreen"] = False
    document["touch"]["enabled"] = False
    document["startup"]["ready_sound"]["enabled"] = False
    document["voice"]["enabled"] = False
    document["tts"]["enabled"] = False
    document["vision"]["face_tracking_enabled"] = False
    document["vision"]["camera_preview"]["enabled"] = False
    document["expression"]["enabled"] = False
    document["object_awareness"]["enabled"] = False
    for sensor in document["sensors"].values():
        sensor["enabled"] = False
    document["led_ring"]["enabled"] = False
    document["logging"]["file"] = None
    config = RuntimeConfig.from_dict(document, base_dir=Path(output).resolve().parent)
    payload = yaml.safe_dump(config.persistence_document(Path(output)), sort_keys=False, allow_unicode=True)
    atomic_write_text(Path(output), payload)


def bootstrap_observer(config_path: Path, *, rotate: bool = False, revoke: bool = False) -> str | None:
    """Issue, rotate, or revoke only the configured simulation observer bearer."""
    from robot.config import RuntimeConfig
    from robot.secrets import SecretsService
    from robot.services import AgentCredentialService
    config = RuntimeConfig.from_file(config_path)
    identity = config.agent_registry.default_identity
    if identity.permission_profile.value != "observer":
        raise SimulationScenarioError("simulation_default_agent_must_be_observer")
    store = SecretsService(config.resolve_path(Path(".")) / ".phos-secrets")
    service = AgentCredentialService(config.agent_registry, store)
    if revoke:
        service.revoke(identity.id)
        return None
    issued = service.rotate(identity.id) if rotate else service.create(identity.id)
    return issued.token


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare and administer a PHOS headless simulation.")
    subcommands = parser.add_subparsers(dest="command", required=True)
    prepare = subcommands.add_parser("prepare")
    prepare.add_argument("--source", type=Path, default=Path("config/phos.yaml"))
    prepare.add_argument("--output", type=Path, required=True)
    prepare.add_argument("--scenario", type=Path, required=True)
    prepare.add_argument("--mcp-host", default="127.0.0.1")
    credential = subcommands.add_parser("credential")
    credential.add_argument("--config", type=Path, required=True)
    action = credential.add_mutually_exclusive_group()
    action.add_argument("--rotate", action="store_true")
    action.add_argument("--revoke", action="store_true")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare_config(args.source, args.output, args.scenario, mcp_host=args.mcp_host)
        return
    token = bootstrap_observer(args.config, rotate=args.rotate, revoke=args.revoke)
    if token is not None:
        # This is intentional one-time credential disclosure, matching the
        # existing credential service. Callers must store it outside config.
        print(token)


class SimulationScenarioError(ValueError):
    """A scenario is malformed before it can enter the PHOS runtime."""


def load_scenario(path: Path) -> dict[str, Any]:
    """Load a bounded JSON scenario; semantic value validation remains ingress-owned."""
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise SimulationScenarioError("scenario_file_unreadable") from error
    if (not isinstance(document, dict) or set(document) != {"id", "observations"}
            or not isinstance(document["id"], str) or not document["id"].strip()
            or not isinstance(document["observations"], list) or not document["observations"]
            or len(document["observations"]) > 64):
        raise SimulationScenarioError("scenario_shape_invalid")
    for item in document["observations"]:
        if not isinstance(item, dict) or set(item) - {"source_id", "quantity", "value", "unit", "status", "age_seconds", "stale_after_seconds"}:
            raise SimulationScenarioError("scenario_observation_invalid")
        if not isinstance(item.get("source_id"), str) or not item["source_id"].strip() or not isinstance(item.get("quantity"), str):
            raise SimulationScenarioError("scenario_observation_invalid")
        if item.get("status", "available") not in {"available", "unavailable", "unknown"}:
            raise SimulationScenarioError("scenario_observation_invalid")
        for key in ("age_seconds", "stale_after_seconds"):
            if key in item and (isinstance(item[key], bool) or not isinstance(item[key], (int, float)) or item[key] < 0):
                raise SimulationScenarioError("scenario_observation_invalid")
    return document


class SimulationPhysicalProvider:
    """Periodic deterministic provider using ordinary ingress and no devices."""
    provider_id = "simulation"

    def __init__(self, scenario_file: Path, *, refresh_interval_seconds: float = 30.0) -> None:
        self._scenario = load_scenario(scenario_file)
        if (isinstance(refresh_interval_seconds, bool) or not isinstance(refresh_interval_seconds, (int, float))
                or refresh_interval_seconds <= 0):
            raise ValueError("refresh_interval_seconds must be positive")
        self._refresh_interval_seconds = float(refresh_interval_seconds)
        self._active = False
        self._task: asyncio.Task | None = None
        self._publication_sequence = 0
        self._states = {f"{item['source_id']}/{item['quantity']}": item for item in self._scenario["observations"]}

    async def start(self, sink: ObservationSink) -> None:
        if self._active:
            return
        self._active = True
        self._sink = sink
        try:
            await self._publish_scenario()
            self._task = asyncio.create_task(self._refresh(), name="phos-simulation-observation-refresh")
        except BaseException:
            self._active = False
            raise

    async def _publish_scenario(self) -> None:
        now_utc, now_monotonic = datetime.now(timezone.utc), time.monotonic()
        for index, item in enumerate(self._scenario["observations"]):
            self._publication_sequence += 1
            age = float(item.get("age_seconds", 0))
            status = ObservationStatus(item.get("status", "available"))
            value = item.get("value")
            values = {"quantity": item["quantity"], "value": value, "unit": item.get("unit")}
            # Deliberately submit invalid values too: the existing ingress makes
            # the acceptance/rejection decision and records diagnostics.
            await self._sink(PhysicalObservation(self.provider_id, f"simulation/{item['source_id']}/{item['quantity']}", 1,
                                           ObservationKind.MEASUREMENT, values,
                                           received_at=now_monotonic - age,
                                           timestamp=(now_utc - timedelta(seconds=age)).isoformat(),
                                           entity_id=item["source_id"], status=status,
                                           provenance=("simulation",),
                                           # upstream_id identifies this publication, not its stable source.
                                           upstream_id=f"simulation-{self._publication_sequence}"))

    async def _refresh(self) -> None:
        try:
            while self._active:
                await asyncio.sleep(self._refresh_interval_seconds)
                if self._active:
                    try:
                        await self._publish_scenario()
                    except asyncio.CancelledError:
                        raise
                    except Exception:
                        # Keep the periodic worker alive so transient ingress errors
                        # can recover on the next cycle. Never log observation values.
                        logger.exception("PHOS simulation observation refresh failed scenario=%s",
                                         self._scenario["id"])
        except asyncio.CancelledError:
            raise

    async def stop(self) -> None:
        self._active = False
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def snapshot(self) -> PhysicalProviderStatus:
        sources = tuple(PhysicalSource(f"simulation/{source}", (str(item["quantity"]),))
                        for source, item in self._states.items())
        return PhysicalProviderStatus(self.provider_id,
                                      PhysicalConnection.CONNECTED if self._active else PhysicalConnection.DISABLED,
                                      self._active, 1, tuple(q for source in sources for q in source.quantities), sources)

    def external_observation_state(self, source_id: str) -> dict | None:
        if not self._active or not source_id.startswith("simulation/"):
            return None
        item = self._states.get(source_id.removeprefix("simulation/"))
        if item is None:
            return None
        return {"authorized": True, "provider_type": "simulation", "availability": "online",
                "display_name": f"Simulation: {self._scenario['id']}",
                "stale_after_seconds": item.get("stale_after_seconds")}


if __name__ == "__main__":
    main()
