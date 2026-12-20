# SPDX-License-Identifier: Apache-2.0
"""Start the PHOS robot runtime.

The default renderer opens the face fullscreen on the Pi's HDMI desktop.
"""

from __future__ import annotations

import asyncio
import argparse
import logging
import os
import signal
import shutil
import subprocess
import sys
from pathlib import Path
from robot import __version__
from robot.config import ConfigRepository, ConfigurationError, RuntimeConfig
from robot.runtime import PhosRuntime, build_runtime
from robot.lifecycle import RESTART_EXIT_CODE

logger = logging.getLogger(__name__)


def _configure_controller_debug_from_environment() -> bool:
    """Configure independent controller-frame and high-rate IMU diagnostics."""
    enabled = os.environ.get("PHOS_CONTROLLER_DEBUG", "").strip().lower() in {"1", "true", "yes"}
    imu_enabled = os.environ.get("PHOS_CONTROLLER_IMU_DEBUG", "").strip().lower() in {"1", "true", "yes"}
    controller_logger = logging.getLogger("robot.hardware.serial_controller")
    imu_logger = logging.getLogger("robot.hardware.serial_controller.imu")
    if enabled:
        controller_logger.setLevel(logging.DEBUG)
        logger.info("PHOS CONTROLLER: targeted debug diagnostics enabled")
    # A child otherwise inherits controller DEBUG.  Give IMU telemetry an
    # explicit floor so malformed-frame investigation stays quiet.
    imu_logger.setLevel(logging.DEBUG if imu_enabled else logging.WARNING)
    if imu_enabled:
        logger.info("PHOS CONTROLLER: targeted IMU debug diagnostics enabled")
    return enabled


def _log_graphical_session() -> None:
    """Log only safe, deployment-bound graphical-session identifiers."""
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    display = os.environ.get("DISPLAY", "")
    source = os.environ.get("PHOS_DISPLAY_SOURCE", "manager")
    safe_type = session_type if session_type in {"x11", "wayland"} else "unknown"
    safe_source = source if source == "local-seat0" else "manager"
    if safe_type == "x11" and display.startswith(":") and display[1:].replace(".", "").isdigit():
        safe_display = display
    elif safe_type == "wayland" and display == "":
        safe_display = os.environ.get("WAYLAND_DISPLAY", "") if os.environ.get("WAYLAND_DISPLAY", "").startswith("wayland-") else "unavailable"
    else:
        safe_display = "unavailable"
    logger.info("PHOS DISPLAY: session_type=%s display=%s source=%s", safe_type, safe_display, safe_source)


def _configure_x11_display_power() -> None:
    """Keep the reference X11 face display awake for this PHOS process.

    The user service inherits DISPLAY and, where needed, XAUTHORITY from the
    graphical session.  Do not guess either value here: xset must address the
    same X11 server that Tk uses for the face display.
    """
    session_type = os.environ.get("XDG_SESSION_TYPE", "").lower()
    if session_type != "x11":
        logger.info(
            "PHOS DISPLAY: session_type=%s; skipping X11 keep-awake setup",
            session_type or "unknown",
        )
        return
    if not os.environ.get("DISPLAY"):
        logger.debug("PHOS DISPLAY: DISPLAY is unavailable; skipping X11 keep-awake setup")
        return

    xset = shutil.which("xset")
    if xset is None:
        logger.warning("PHOS DISPLAY: xset is unavailable; could not disable screen blanking and DPMS")
        return

    logger.info("PHOS DISPLAY: disabling screen blanking and DPMS")
    failures: list[str] = []
    for arguments in (("s", "off"), ("-dpms",), ("s", "noblank")):
        try:
            result = subprocess.run((xset, *arguments), check=False, timeout=5)
        except (OSError, subprocess.SubprocessError) as error:
            failures.append(f"{' '.join(arguments)} ({error})")
            continue
        if result.returncode != 0:
            failures.append(f"{' '.join(arguments)} (status {result.returncode})")
    if failures:
        logger.warning(
            "PHOS DISPLAY: xset could not fully apply display keep-awake (%s); PHOS will continue",
            "; ".join(failures),
        )


def build_application(*, config: RuntimeConfig | None = None) -> PhosRuntime:
    """Compose the single PHOS application/runtime coordinator."""
    return build_runtime(config=config)


def _install_shutdown_handlers(loop: asyncio.AbstractEventLoop, stop_event: asyncio.Event) -> None:
    for shutdown_signal in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(shutdown_signal, stop_event.set)
        except NotImplementedError:
            # Signal handlers are unavailable on some event-loop platforms.
            pass
    # asyncio's Proactor event loop on Windows cannot register signal handlers.
    # The console's Ctrl+Break event is delivered as SIGBREAK by Python; bridge
    # it back to the event loop so normal component cleanup still runs.
    if sys.platform == "win32" and hasattr(signal, "SIGBREAK"):
        signal.signal(
            signal.SIGBREAK,
            lambda *_args: loop.call_soon_threadsafe(stop_event.set),
        )


async def async_main(*, config: RuntimeConfig | None = None, lifecycle=None, web_server=None) -> None:
    stop_event = asyncio.Event()
    _install_shutdown_handlers(asyncio.get_running_loop(), stop_event)
    async def watch_restart():
        while not stop_event.is_set():
            if web_server is not None:
                try:
                    web_server.check_running()
                except RuntimeError:
                    stop_event.set()
                    raise
            if lifecycle is not None and lifecycle.restart_due:
                logger.info("PHOS MAIN: restart_due detected")
                stop_event.set()
                return
            await asyncio.sleep(.1)
    watcher = asyncio.create_task(watch_restart()) if lifecycle is not None or web_server is not None else None
    application_service = None
    mcp_manager = None
    mcp_start_task = None

    def endpoint_host(host: str) -> str:
        return f"[{host}]" if ":" in host else host

    def log_service_readiness():
        if config is None:
            logger.info("PHOS runtime ready")
            return
        logger.info("PHOS runtime ready")
        if config.mcp_enabled:
            logger.info("PHOS MCP endpoint: http://%s:%s%s", endpoint_host(config.mcp_host),
                        config.mcp_port, config.mcp_path)
        if config.web_enabled:
            base = f"http://{endpoint_host(config.web_host)}:{config.web_port}"
            logger.info("PHOS REST API: %s/api/v1", base)
            logger.info("PHOS Web Admin: %s/", base)
            logger.info("PHOS Web Admin first access uses the documented bootstrap password and requires an immediate change")

    async def start_mcp_and_report_readiness():
        await mcp_manager.start()
        log_service_readiness()
    try:
        runtime = build_application(config=config)
        if hasattr(runtime, "core"):
            from pathlib import Path
            from robot.secrets import SecretsError, SecretsService
            from robot.services import (AgentApplicationService, AgentAppearanceActivityTracker, AgentCredentialService, AgentManagementService,
                                        AgentRegistryProvider, BearerAgentAuthenticator, ConfiguredAgentAuthenticator,
                                        McpAuthenticationModeAuthenticator,
                                        PhosApplicationService)
            # Runtime composition creates the sole Core-event observer for
            # semantic application events. Reusing it prevents MCP/lifecycle
            # startup from recording every transition a second time.
            application_service = getattr(runtime, "_application_service", None)
            if application_service is None:
                # Small injected runtimes used by compatibility tests may not
                # use the production composition path.
                application_service = PhosApplicationService(runtime, lifecycle=lifecycle)
                runtime._application_service = application_service
            elif lifecycle is not None:
                application_service.attach_lifecycle(lifecycle)
            if config is not None:
                from robot.mcp import McpServerManager
                registry_provider = AgentRegistryProvider(config.agent_registry)
                secret_store_path = config.resolve_path(Path(".")) / ".phos-secrets"
                secret_store = SecretsService(secret_store_path)
                agent_management = AgentManagementService(
                    lifecycle.config_repository if lifecycle is not None else ConfigRepository(),
                    registry_provider, AgentCredentialService(registry_provider, secret_store))
                agent_management.register_eye_intent_revoker(application_service.clear_agent_eye_intents)
                appearance_activity = AgentAppearanceActivityTracker(
                    registry_provider, agent_management.appearance_arbitration_candidates)
                agent_management.register_appearance_activity_tracker(appearance_activity)
                logger.info("PHOS MCP: agent registry loaded agents=%s credential_agents=%s",
                            len(config.agent_registry.entries), len(config.agent_registry.credential_refs))
                for agent_id, secret_ref in config.agent_registry.credential_refs.items():
                    logger.info("PHOS MCP: credential agent=%s secret_ref=%s", agent_id, secret_ref)
                if config.agent_registry.credential_refs:
                    logger.info("PHOS MCP: secret_store_directory=%s", secret_store_path)
                    for agent_id, secret_ref in config.agent_registry.credential_refs.items():
                        try:
                            present = secret_store.has_secret(secret_ref)
                        except (SecretsError, OSError):
                            logger.warning("PHOS MCP: credential status agent=%s secret_ref=%s present=unknown",
                                           agent_id, secret_ref)
                        else:
                            logger.info("PHOS MCP: credential status agent=%s secret_ref=%s present=%s",
                                        agent_id, secret_ref, present)
                # Bearer mode fails closed until an administrator configures and
                # issues a credential. Anonymous operation is explicit in the
                # MCP authentication mode, never inferred from loopback binding.
                authenticator = McpAuthenticationModeAuthenticator(
                    BearerAgentAuthenticator(registry_provider, secret_store),
                    mode=config.mcp_authentication_mode,
                    anonymous_permission_profile=config.mcp_anonymous_permission_profile,
                )
                mcp_manager = McpServerManager(
                    AgentApplicationService(application_service, config.agent_registry.default_identity),
                    host=config.mcp_host, port=config.mcp_port, path=config.mcp_path,
                    authenticator=authenticator,
                    enabled=config.mcp_enabled,
                    timing_enabled=config.mcp_timing_diagnostics,
                    activity_tracker=appearance_activity,
                )
                application_service.register_mcp_manager(mcp_manager)

        def start_mcp_after_runtime_start() -> None:
            nonlocal mcp_start_task
            if mcp_manager is not None:
                mcp_manager.attach_loop()
                mcp_start_task = asyncio.create_task(start_mcp_and_report_readiness(), name="mcp-supervisor")

        register_mcp_start = getattr(runtime, "register_started_callback", None)
        if mcp_manager is not None and callable(register_mcp_start):
            register_mcp_start(start_mcp_after_runtime_start)
        if lifecycle is not None:
            if application_service is not None:
                lifecycle.register_application_service(application_service)
                if config is not None:
                    lifecycle.register_agent_management_service(agent_management)
                    lifecycle.register_appearance_activity_tracker(appearance_activity)
            register_started = getattr(runtime, "register_started_callback", None)
            if callable(register_started):
                def mark_started_and_reconcile() -> None:
                    lifecycle.mark_application_ready()
                    if config is not None:
                        result = lifecycle.reconcile_effective_appearance()
                        if not result.get("ok"):
                            logger.warning("PHOS APPEARANCE: startup reconciliation pending reason=%s", result.get("error"))
                register_started(mark_started_and_reconcile)
            mqtt_applier = getattr(runtime, "apply_mqtt", None)
            if callable(mqtt_applier):
                lifecycle.register_mqtt_applier(mqtt_applier)
            esphome_applier = getattr(runtime, "apply_esphome", None)
            if callable(esphome_applier):
                lifecycle.register_esphome_applier(esphome_applier)
            lifecycle.register_appearance_applier(runtime.apply_appearance)
            backgrounds_applier = getattr(runtime, "apply_backgrounds", None)
            if backgrounds_applier is not None:
                lifecycle.register_backgrounds_applier(backgrounds_applier)
            eye_safe_applier = getattr(runtime, "apply_eye_safe_layer", None)
            if eye_safe_applier is not None:
                lifecycle.register_eye_safe_layer_applier(eye_safe_applier)
            effects_applier = getattr(runtime, "apply_state_effects", None)
            if effects_applier is not None:
                lifecycle.register_state_effects_applier(effects_applier)
            palette_applier = getattr(runtime, "apply_semantic_led_palette", None)
            if palette_applier is not None:
                lifecycle.register_semantic_led_palette_applier(palette_applier)
            personality_applier = getattr(runtime, "apply_physical_personality", None)
            if personality_applier is not None:
                lifecycle.register_physical_personality_applier(personality_applier)
            source_applier = getattr(runtime, "apply_base_visual_source", None)
            if source_applier is not None:
                lifecycle.register_base_visual_source_applier(source_applier)
            overlay_applier = getattr(runtime, "apply_environment_overlays", None)
            if overlay_applier is not None:
                lifecycle.register_environment_overlays_applier(overlay_applier)
            if config is not None:
                # Restore an explicitly persisted Presentation Owner only after
                # every render-loop applier has been registered.
                result = lifecycle.reconcile_effective_appearance()
                if not result.get("ok"):
                    logger.warning("PHOS APPEARANCE: effective presentation pending reason=%s", result.get("error"))
            preview_applier = getattr(runtime, "apply_camera_preview", None)
            if preview_applier is not None:
                lifecycle.register_camera_preview_applier(preview_applier)
            object_awareness_applier = getattr(runtime, "apply_object_awareness", None)
            if object_awareness_applier is not None:
                lifecycle.register_object_awareness_applier(object_awareness_applier)
            motion_applier = getattr(runtime, "apply_imu_motion", None)
            if motion_applier is not None:
                lifecycle.register_imu_motion_applier(motion_applier)
            behavior_applier = getattr(runtime, "apply_imu_behavior", None)
            if behavior_applier is not None:
                lifecycle.register_imu_behavior_applier(behavior_applier)
            led_ring_applier = getattr(runtime, "apply_led_ring", None)
            if led_ring_applier is not None:
                lifecycle.register_led_ring_applier(led_ring_applier)
            environmental_applier = getattr(runtime, "apply_environmental_behavior", None)
            if environmental_applier is not None:
                lifecycle.register_environmental_behavior_applier(environmental_applier)
            controller_applier = getattr(runtime, "apply_hardware_controller", None)
            if controller_applier is not None:
                lifecycle.register_hardware_controller_applier(controller_applier)
            sensor_status = getattr(runtime, "sensor_status", None)
            if sensor_status is not None:
                lifecycle.register_sensor_status(sensor_status)
            application_status = getattr(runtime, "application_status", None)
            if application_status is not None:
                lifecycle.register_application_status(application_status)
        await runtime.run(stop_event)
        if stop_event.is_set():
            logger.info("PHOS MAIN: stop_event received")
        if watcher is not None and watcher.done():
            watcher.result()
    finally:
        if mcp_start_task is not None:
            await asyncio.gather(mcp_start_task, return_exceptions=True)
        if mcp_manager is not None:
            await mcp_manager.close()
        if 'appearance_activity' in locals():
            appearance_activity.close()
        if application_service is not None:
            await application_service.aclose()
        if lifecycle is not None:
            lifecycle.clear_application_ready()
        if watcher is not None:
            watcher.cancel()
            await asyncio.gather(watcher, return_exceptions=True)


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the PHOS robot runtime.",
                                     argument_default=argparse.SUPPRESS,
                                     epilog="All individual setting flags are deprecated overrides; edit the active configuration file instead.")
    parser.add_argument("--config", type=Path, help="explicit PHOS YAML configuration file; otherwise use phos.yaml")
    parser.add_argument("--expression-provider", choices=("local", "aws"), help="deprecated: override expression.provider and enable expressions")
    parser.add_argument("--aws-region", help="deprecated: override expression.aws.region")
    parser.add_argument(
        "--face-tracking",
        action="store_true",
        help="enable Raspberry Pi Camera face tracking without expression classification",
    )
    parser.add_argument(
        "--expression-model",
        type=Path,
        help="path to an ONNX visible-expression model; also enables camera Vision",
    )
    parser.add_argument(
        "--expression-labels",
        help="comma-separated output labels, in the exact model-output order",
    )
    parser.add_argument(
        "--expression-input-size",
        help="ONNX model input size as WIDTHxHEIGHT (overrides expression.local.input_size)",
    )
    parser.add_argument(
        "--expression-scale",
        type=float,
        help="OpenCV DNN image scale for the expression model (overrides expression.local.scale)",
    )
    parser.add_argument(
        "--expression-mean",
        help="three OpenCV DNN image-mean values (overrides expression.local.mean)",
    )
    parser.add_argument(
        "--expression-no-swap-rb",
        action="store_true",
        help="do not swap BGR camera channels to RGB before expression inference",
    )
    parser.add_argument(
        "--expression-grayscale",
        action="store_true",
        help="convert RGB face crops to one-channel grayscale before expression inference",
    )
    parser.add_argument(
        "--expression-debug",
        action="store_true",
        help="log in-memory face-crop, blob, output, and smoothing diagnostics; no images are saved",
    )
    parser.add_argument(
        "--expression-crop-margin", type=float,
        help="square face crop margin per side, as a face-size fraction (0 to 0.5)",
    )
    arguments = vars(parser.parse_args())
    config_path = arguments.pop("config", None)
    try:
            # Compatibility flags become typed overrides of the one YAML model.
        # No flag supplies a separate default or persists its override.
        aliases = {"face_tracking": "face_tracking_enabled", "expression_model": "expression_model_path",
                   "expression_debug": "expression_diagnostics"}
        overrides = {aliases.get(name, name): value for name, value in arguments.items()}
        if "expression_labels" in overrides:
            overrides["expression_labels"] = tuple(v.strip() for v in overrides["expression_labels"].split(",") if v.strip())
        if "expression_input_size" in overrides:
            overrides["expression_input_size"] = tuple(int(v) for v in overrides["expression_input_size"].lower().split("x"))
        if "expression_mean" in overrides:
            overrides["expression_mean"] = tuple(float(v) for v in overrides["expression_mean"].split(","))
        if "expression_no_swap_rb" in overrides:
            overrides["expression_swap_rb"] = not overrides.pop("expression_no_swap_rb")
        if "expression_model_path" in overrides:
            overrides["expression_model_path"] = overrides["expression_model_path"].resolve()
            overrides["expression_enabled"] = True
        if "expression_provider" in overrides:
            overrides["expression_enabled"] = True
        # Region is an ordinary nested setting, resolved before model construction.
        repository = ConfigRepository(config_path)
        document = repository.document()
        if "aws_region" in overrides:
            if not isinstance(document, dict) or not isinstance(document.get("expression"), dict) or not isinstance(document["expression"].get("aws"), dict):
                raise ConfigurationError("expression.aws section is required")
            document["expression"]["aws"]["region"] = overrides.pop("aws_region")
        config = repository.load(document, overrides=overrides)
    except (ValueError, TypeError, OSError) as error:
        parser.error(str(error))
    handlers = [logging.StreamHandler(sys.stdout)]
    if config.log_file is not None:
        try:
            handlers.append(logging.FileHandler(config.resolve_path(config.log_file), encoding="utf-8"))
        except OSError:
            parser.error("Cannot open logging.file; check its path and permissions")
    logging.basicConfig(level=config.log_level, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    _configure_controller_debug_from_environment()
    # Prevent SDK debug logs from exposing credential/signature details even when
    # PHOS diagnostics are enabled. Adapter logs contain only sanitized metadata.
    logging.getLogger("boto3").setLevel(logging.WARNING)
    logging.getLogger("botocore").setLevel(logging.WARNING)
    if arguments:
        logger.warning("Individual runtime CLI flags are deprecated; edit %s instead", repository.active_path)
    logger.info("PHOS %s starting", __version__)
    logger.info("PHOS startup package_path=%s config_path=%s", Path(__file__).resolve().parent, repository.active_path)
    _log_graphical_session()
    _configure_x11_display_power()
    # The optional web worker is isolated from camera/rendering and is stopped
    # even when runtime startup or execution fails.
    from robot.web.server import WebServer
    with WebServer(repository, config) as web:
        run_arguments = {"config": config, "lifecycle": web.lifecycle, "web_server": web}
        asyncio.run(async_main(**run_arguments))
    if web.lifecycle.restart_at is not None:
        logger.info("PHOS MAIN: exiting for managed restart exit_code=%s", RESTART_EXIT_CODE)
        raise SystemExit(RESTART_EXIT_CODE)



if __name__ == "__main__":
    main()
