import asyncio
from dataclasses import replace
from pathlib import Path

from robot.config import RuntimeConfig
from robot.runtime import build_runtime
import robot.runtime as runtime_module
from robot.simulation import SimulationPhysicalProvider, bootstrap_observer, load_scenario, prepare_config
from robot.ui import MemoryEyeDisplay


SCENARIOS = Path(__file__).parents[1] / "simulation" / "scenarios"


def test_scenario_catalogue_is_loadable():
    for path in SCENARIOS.glob("*.json"):
        assert load_scenario(path)["id"]


def test_simulation_uses_headless_display_and_canonical_external_context():
    config = RuntimeConfig(simulation_enabled=True, simulation_scenario_file=SCENARIOS / "normal.json",
                           display_backend="memory", mcp_enabled=False,
                           startup_ready_sound_enabled=False)
    runtime = build_runtime(config=config)

    async def exercise():
        await runtime.start()
        context = runtime._application_service.get_physical_context()
        await runtime.stop()
        return context

    context = asyncio.run(exercise())
    assert isinstance(runtime._eye_render_loop._display, MemoryEyeDisplay)
    rows = context["external_observations"]
    assert {row["quantity"] for row in rows} == {"temperature_c", "humidity_percent", "pressure_hpa", "eco2_ppm", "tvoc_ppb", "presence"}
    assert all(row["provider"]["type"] == "simulation" and row["provenance"] == ["simulation"] for row in rows)


def test_stale_and_unavailable_scenarios_preserve_existing_status_rules():
    async def context(name):
        runtime = build_runtime(config=RuntimeConfig(simulation_enabled=True, simulation_scenario_file=SCENARIOS / name,
                                                     mcp_enabled=False, startup_ready_sound_enabled=False),
                                eye_display=MemoryEyeDisplay())
        await runtime.start()
        result = runtime._application_service.get_physical_context()["external_observations"]
        await runtime.stop()
        return result

    assert asyncio.run(context("stale_observations.json"))[0]["status"] == "stale"
    unavailable = asyncio.run(context("sensor_unavailable.json"))[0]
    assert unavailable["status"] == "unavailable" and unavailable["value"] is None


def test_invalid_observation_is_rejected_by_canonical_ingress():
    from robot.core.runtime import RobotCore
    from robot.physical import PHYSICAL_OBSERVATION, register_physical_provider

    async def exercise():
        core = RobotCore()
        provider = SimulationPhysicalProvider(SCENARIOS / "invalid_observations.json", refresh_interval_seconds=.01)
        accepted = []
        core.events.subscribe(PHYSICAL_OBSERVATION, lambda event: accepted.append(event.data["observation"]))
        behavior = register_physical_provider(core, provider)
        await core.start()
        assert accepted == []
        assert any(item["reason"] == "invalid_observation" for item in behavior.diagnostics())
        await core.stop()

    asyncio.run(exercise())


def test_simulation_provider_refreshes_through_core_ingress_and_stops_cleanly(tmp_path):
    import json
    from robot.core.runtime import RobotCore
    from robot.physical import PHYSICAL_OBSERVATION, register_physical_provider
    from robot.services.external_physical import ExternalPhysicalObservationService

    scenario = tmp_path / "refresh.json"
    scenario.write_text(json.dumps({"id": "refresh", "observations": [
        {"source_id": "environment", "quantity": "temperature_c", "value": 21.5, "unit": "c",
         "stale_after_seconds": .08}
    ]}))
    provider = SimulationPhysicalProvider(scenario, refresh_interval_seconds=.01)
    deliveries = []
    observation_clock = [0.0]
    observation_state = ExternalPhysicalObservationService(clock=lambda: observation_clock[0])
    delivered_three = asyncio.Event()
    ages_at_delivery = []

    def accept(event):
        observation = event.data["observation"]
        deliveries.append(observation)
        observation_state.accept(observation)
        if not ages_at_delivery:
            observation_clock[0] = observation.received_at + .06
        ages_at_delivery.append(observation_state.document(
            lambda item: provider.external_observation_state(item.source_id))[0]["age_seconds"])
        if len(deliveries) >= 3:
            delivered_three.set()

    async def exercise():
        core = RobotCore()
        core.events.subscribe(PHYSICAL_OBSERVATION, accept)
        behavior = register_physical_provider(core, provider)
        await core.start()
        await asyncio.wait_for(delivered_three.wait(), timeout=1)
        first_three = tuple(deliveries[:3])
        assert len({item.upstream_id for item in first_three}) == 3
        assert len({item.source_id for item in first_three}) == 1
        assert len({item.generation for item in first_three}) == 1
        assert [dict(item.values) for item in first_three] == [dict(first_three[0].values)] * 3
        assert first_three[0].received_at < first_three[1].received_at < first_three[2].received_at
        assert all(item.provenance == ("simulation",) for item in first_three)
        assert ages_at_delivery[0] > ages_at_delivery[1] > ages_at_delivery[2]

        # Wait beyond the original freshness window. The active refresh must
        # keep the latest value fresh through actual ingress deliveries.
        await asyncio.sleep(.09)
        latest = deliveries[-1]
        observation_clock[0] = latest.received_at + .04
        fresh = observation_state.document(lambda observation: provider.external_observation_state(observation.source_id))
        assert fresh[0]["status"] == "available"
        assert fresh[0]["age_seconds"] < .08
        assert fresh[0]["provenance"] == ["simulation"]
        current = next(item for item in deliveries if item.timestamp == fresh[0]["received_at"])
        assert current.received_at > first_three[-1].received_at

        await core.stop()
        count_at_stop = len(deliveries)
        await asyncio.sleep(.02)
        assert len(deliveries) == count_at_stop
        assert provider._task is None
        assert not behavior.snapshot().available

    asyncio.run(exercise())


def test_simulation_refresh_retries_after_ingress_exception(caplog, tmp_path):
    import json
    from robot.physical import IngressResult

    scenario = tmp_path / "retry.json"
    scenario.write_text(json.dumps({"id": "retry", "observations": [
        {"source_id": "environment", "quantity": "temperature_c", "value": 21.5, "unit": "c"}
    ]}))
    provider = SimulationPhysicalProvider(scenario, refresh_interval_seconds=.01)
    calls = 0
    accepted = asyncio.Event()

    async def sink(_observation):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("temporary ingress failure")
        if calls >= 3:
            accepted.set()
        return IngressResult(True, "accepted")

    async def exercise():
        await provider.start(sink)
        await asyncio.wait_for(accepted.wait(), timeout=1)
        await provider.stop()

    asyncio.run(exercise())
    assert calls >= 3
    assert "PHOS simulation observation refresh failed scenario=retry" in caplog.text


def test_prepare_config_and_bootstrap_use_an_observer_and_secret_store(tmp_path):
    output = tmp_path / "simulation.yaml"
    prepare_config(Path("config/phos.yaml"), output, SCENARIOS / "normal.json")
    config = RuntimeConfig.from_file(output)
    assert config.simulation_enabled and config.agent_registry.default_identity.permission_profile.value == "observer"
    token = bootstrap_observer(output)
    assert token and token not in output.read_text()
    assert bootstrap_observer(output, revoke=True) is None


def test_prepared_simulation_config_explicitly_selects_headless_display(tmp_path, monkeypatch):
    output = tmp_path / "headless-simulation.yaml"
    prepare_config(Path("config/phos.yaml"), output, SCENARIOS / "normal.json")
    config = RuntimeConfig.from_file(output)
    assert config.simulation_enabled
    assert config.display_backend == "memory"

    # This workflow must never consult GUI availability, regardless of whether
    # a GUI exists on the host. Exercise startup and normal simulation ingress.
    config = replace(config, mcp_enabled=False)

    def fail_probe(**kwargs):
        raise AssertionError("explicit memory backend must not probe GUI")

    monkeypatch.setattr(runtime_module, "graphical_environment_available", fail_probe)
    runtime = build_runtime(config=config)

    async def exercise():
        await runtime.start()
        context = runtime._application_service.get_physical_context()
        await runtime.stop()
        return context

    context = asyncio.run(exercise())
    assert isinstance(runtime._eye_render_loop._display, MemoryEyeDisplay)
    observations = context["external_observations"]
    assert observations
    assert all(row["provider"]["type"] == "simulation"
               and row["provenance"] == ["simulation"] for row in observations)
