# SPDX-License-Identifier: Apache-2.0
"""Bounded local process channel for application lifecycle operations."""
import logging
from threading import Lock
import time


logger = logging.getLogger(__name__)
LIFECYCLE_REQUEST_TIMEOUT_SECONDS = 30


class LifecycleClient:
    def __init__(self, connection, *, timeout_seconds=LIFECYCLE_REQUEST_TIMEOUT_SECONDS):
        self.connection = connection
        self.lock = Lock()
        self.available = True
        self._timeout_seconds = timeout_seconds

    def execute(self, operation, payload=None):
        request = ({"operation": operation, "payload": payload}
                   if isinstance(operation, str) and operation.startswith("application.")
                   else operation if payload is None else {"operation": operation, "payload": payload})
        allowed = {"status", "reload", "restart"}
        application = {"application.status", "application.state", "application.environment", "application.motion",
                       "application.presence", "application.attention", "application.observed_expression", "application.health", "application.capabilities", "application.config", "application.update_config", "application.expression",
                       "application.set_state", "application.visual_source", "application.signal_user", "application.overlay", "application.set_overlay", "application.clear_overlay", "application.voice", "application.start_listening", "application.stop_listening", "application.cancel_voice_session", "application.speak"}
        application.update({"application.configure_runtime", "application.configure_stt", "application.configure_tts", "application.configure_audio_output", "application.configure_backgrounds", "application.configure_eyes", "application.configure_eye_safe_layer", "application.appearance_preview", "application.configure_state_effects", "application.background_assets", "application.upload_background", "application.delete_background", "application.skins", "application.create_skin", "application.delete_skin", "application.preview_skin", "application.apply_skin", "application.import_skin", "application.export_skin"})
        application.update({"application.request_admin_password_recovery", "application.verify_admin_recovery_code", "application.clear_admin_overlay", "application.get_admin_network_info", "application.show_admin_access_overlay"})
        application.update({"application.controller_status", "application.controller_serial_ports", "application.controller_recent_messages", "application.clear_controller_recent_messages"})
        application.update({"application.mqtt_explorer", "application.configure_mqtt", "application.mqtt_test_connection", "application.mqtt_diagnostics", "application.mqtt_discovery_candidates", "application.mqtt_discovery_action"})
        application.update({"application.esphome_devices", "application.esphome_mapping_options", "application.configure_esphome", "application.esphome_mapping_action", "application.esphome_mapping_batch", "application.esphome_device_action", "application.esphome_device_location_action", "application.esphome_credentials", "application.set_esphome_credential", "application.remove_esphome_credential", "application.esphome_credential_impact", "application.esphome_candidates", "application.esphome_discovery_action", "application.esphome_candidate_proposal", "application.esphome_test_connection", "application.configure_esphome_candidate"})
        application.update({"application.mcp_settings", "application.configure_mcp"})
        application.update({"application.agents", "application.agent_skins", "application.create_agent", "application.update_agent", "application.set_default_agent", "application.delete_agent", "application.create_agent_credential", "application.rotate_agent_credential", "application.revoke_agent_credential", "application.presentation_owner", "application.set_presentation_owner", "application.clear_presentation_owner", "application.effective_skin", "application.presentation_activation", "application.appearance_arbitration", "application.appearance_mode", "application.set_appearance_mode", "application.anonymous_mcp_appearance", "application.set_anonymous_mcp_appearance"})
        if not ((isinstance(request, str) and request in allowed)
                or (isinstance(request, dict) and request.get("operation") in application)):
            return {"ok": False, "error": "Unsupported lifecycle operation."}
        with self.lock:
            if not self.available:
                return self._unavailable()
            try:
                started = time.monotonic()
                self.connection.send(request)
                if not self.connection.poll(self._timeout_seconds):
                    # Retiring the channel avoids interpreting a late reply as
                    # the response to a different operation.
                    self.available = False
                    logger.warning("Lifecycle request timed out operation=%s duration_seconds=%.3f",
                                   request.get("operation") if isinstance(request, dict) else request,
                                   time.monotonic() - started)
                    return self._unavailable()
                response = self.connection.recv()
                logger.debug("Lifecycle request returned operation=%s duration_seconds=%.3f",
                             request.get("operation") if isinstance(request, dict) else request,
                             time.monotonic() - started)
                return response
            except (OSError, EOFError):
                self.available = False
                return self._unavailable()

    @staticmethod
    def _unavailable():
        return {"ok": False, "error": "Runtime lifecycle service is unavailable. An in-flight request may have completed; check PHOS locally before retrying."}


def serve_lifecycle(connection, service, stop, ready=None):
    try:
        if ready is not None:
            ready.set()
        while not stop.is_set():
            if connection.poll(.2):
                try:
                    operation = connection.recv()
                except (EOFError, OSError):
                    return
                try:
                    started = time.monotonic()
                    operation_name = (operation.get("operation") if isinstance(operation, dict) else operation)
                    logger.debug("Lifecycle operation received operation=%s", operation_name)
                    result = service.execute(operation)
                except Exception:
                    logger.exception("Lifecycle dispatcher failed")
                    result = {"ok": False, "error": "PHOS could not process the lifecycle request.", "status": 500}
                try:
                    connection.send(result)
                    logger.debug("Lifecycle operation response sent operation=%s duration_seconds=%.3f",
                                 operation_name, time.monotonic() - started)
                except (EOFError, OSError):
                    return
    except (EOFError, OSError):
        pass
    finally:
        connection.close()
