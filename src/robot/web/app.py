# SPDX-License-Identifier: Apache-2.0
"""Small server-rendered administration adapter."""
from __future__ import annotations

from collections import deque
from datetime import timedelta
import logging
from pathlib import Path
import secrets
from threading import RLock
import time
import hashlib
import hmac

from flask import Flask, Response, abort, flash, jsonify, redirect, render_template, request, session, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect
from werkzeug.exceptions import HTTPException

from robot import __version__
from robot.config import ConfigurationError, RuntimeConfig
from robot.services import (AgentCredentialError, AgentCredentialService, AgentManagementError,
                            AgentManagementService, AgentRegistryProvider, AgentProfile, ApplicationError)
from robot.secrets import SecretsError, SecretsService
from robot.web.auth import PasswordStore
from robot.web.configuration import ConfigurationService
from robot.web.domains import DOMAINS, GROUPS, domain_sections, error_domain
from robot.web.secrets import WebSecretsService
from robot.vision.model_store import (LEGACY_DEFAULT_PATH, MODEL_RELATIVE_PATH,
                                      OBJECT_MODEL_RELATIVE_PATH, ExpressionModelStore,
                                      ObjectAwarenessModelStore, ModelDownloadError)

logger = logging.getLogger(__name__)


def _agent_skin_payload(form, *, existing: bool):
    """Translate the write-only form controls into canonical skin metadata."""
    skin_id = form.get("skin_id", "").strip()
    if form.get("skin_enabled") == "yes":
        if not skin_id:
            raise AgentManagementError("unknown_skin")
        return {"enabled": True, "id": skin_id}
    if existing:
        return {"enabled": False, "id": skin_id or None}
    return None


def _agent_appearance_payload(form):
    """Parse the complete policy; AgentIdentity remains the canonical validator."""
    if all(form.get(name) is None for name in ("appearance_participate", "appearance_priority", "appearance_timeout")):
        return None
    try:
        priority, timeout = int(form.get("appearance_priority", "")), int(form.get("appearance_timeout", ""))
    except (TypeError, ValueError) as error:
        raise AgentManagementError("invalid_appearance_policy") from error
    if not 0 <= priority <= 100 or not 5 <= timeout <= 3600:
        raise AgentManagementError("invalid_appearance_policy")
    return {"participate": form.get("appearance_participate") == "yes",
            "priority": priority, "activity_timeout_seconds": timeout}


class AuthenticationState:
    """Bounded server-side revocation and a single-account attempt budget."""
    lifetime = 1800

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.sessions = {}
        self.attempts = deque(maxlen=5)
        self.lock = RLock()

    def allow_attempt(self):
        now = self.clock()
        while self.attempts and now - self.attempts[0] >= 60:
            self.attempts.popleft()
        if len(self.attempts) >= 5:
            return False
        self.attempts.append(now)
        return True

    def valid(self, token):
        now = self.clock()
        self.sessions = {key: expiry for key, expiry in self.sessions.items() if expiry > now}
        return token in self.sessions

    def issue(self):
        self.valid(None)
        if len(self.sessions) >= 32:
            self.sessions.pop(next(iter(self.sessions)))
        token = secrets.token_urlsafe(32)
        self.sessions[token] = self.clock() + self.lifetime
        return token


def create_app(config_path: Path, *, active_document=None, password_store=None, clock=time.monotonic,
               lifecycle=None, application_service=None, secrets_service=None):
    app = Flask(__name__)
    config = ConfigurationService(config_path)
    expression_model_store = ExpressionModelStore(config.path.parent)
    object_awareness_model_store = ObjectAwarenessModelStore(config.path.parent)
    max_upload_bytes = config.read()["display"]["backgrounds"]["max_upload_bytes"]
    # Multipart framing is bounded separately while the canonical image limit
    # remains the service's source of truth.
    max_request_bytes = max_upload_bytes + 8 * 1024
    app.config.update(SECRET_KEY=secrets.token_bytes(32), MAX_CONTENT_LENGTH=max_request_bytes,
                      MAX_FORM_MEMORY_SIZE=max_request_bytes, MAX_FORM_PARTS=256,
                      SESSION_COOKIE_NAME="phos_admin", SESSION_COOKIE_HTTPONLY=True,
                      SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_SECURE=False,
                      SESSION_REFRESH_EACH_REQUEST=False,
                      PERMANENT_SESSION_LIFETIME=timedelta(minutes=30))
    passwords = password_store or PasswordStore(config.path.parent / ".phos-admin")
    secret_store = secrets_service or SecretsService(config.path.parent / ".phos-secrets")
    web_secrets = WebSecretsService(secret_store)
    auth = AuthenticationState(clock)
    app.extensions.update(phos_auth=auth, phos_passwords=passwords, phos_config=config, phos_secrets=web_secrets,
                          phos_expression_model_store=expression_model_store,
                          phos_object_awareness_model_store=object_awareness_model_store)
    if lifecycle is None:
        initial_registry = RuntimeConfig.from_dict(config.read(), base_dir=config.path.parent,
                                                   check_paths=False).agent_registry
        local_registry_provider = AgentRegistryProvider(initial_registry)
        agent_management = AgentManagementService(config.repository, local_registry_provider,
                                                  AgentCredentialService(local_registry_provider, secret_store))
    else:
        agent_management = None

    def manage_agents(operation, payload=None):
        """Use the owner process for live updates; local apps use the same service."""
        if lifecycle is not None:
            reply = lifecycle.execute(f"application.{operation}", payload or {})
            if not reply.get("ok"):
                error = reply.get("error", {})
                raise AgentManagementError(error.get("code", "operation_failed") if isinstance(error, dict) else "operation_failed")
            return reply.get("result")
        handlers = {
            "agents": agent_management.list_agents,
            "agent_skins": agent_management.available_skins,
            "create_agent": lambda: agent_management.create_agent(**payload),
            "update_agent": lambda: agent_management.update_agent(**payload),
            "set_default_agent": lambda: agent_management.set_default_agent(payload["agent_id"]),
            "delete_agent": lambda: agent_management.delete_agent(payload["agent_id"]),
            "create_agent_credential": lambda: agent_management.create_credential(payload["agent_id"]),
            "rotate_agent_credential": lambda: agent_management.rotate_credential(payload["agent_id"]),
            "revoke_agent_credential": lambda: agent_management.revoke_credential(payload["agent_id"]),
            "presentation_owner": agent_management.presentation_owner,
            "set_presentation_owner": lambda: agent_management.set_presentation_owner(payload["agent_id"]),
            "clear_presentation_owner": agent_management.clear_presentation_owner,
            "effective_skin": agent_management.effective_skin,
            "presentation_activation": lambda: {"state": "unavailable", "message": "Runtime lifecycle is not attached."},
            "appearance_arbitration": agent_management.appearance_arbitration,
            "appearance_mode": agent_management.appearance_mode,
            "set_appearance_mode": lambda: agent_management.set_appearance_mode(payload["mode"]),
            "anonymous_mcp_appearance": agent_management.anonymous_mcp_appearance,
            "set_anonymous_mcp_appearance": lambda: agent_management.set_anonymous_mcp_appearance(payload["enabled"]),
        }
        return handlers[operation]()
    csrf = CSRFProtect(app)

    def wants_json_response():
        """Recognize fetch clients on protected form routes as well as /api."""
        return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"
    if application_service is not None:
        from robot.web.api import create_api
        from robot.web.openapi import load_spec
        api = create_api(application_service)
        # JSON clients do not carry the admin form CSRF token.  Network access
        # is still guarded by the surrounding administration authentication.
        csrf.exempt(api)
        app.register_blueprint(api)

        @app.get("/openapi.json")
        def openapi_document():
            return jsonify(load_spec())

        @app.get("/docs")
        def api_docs():
            response = app.response_class("""<!doctype html><html lang="en"><head>
<meta charset="utf-8"><title>PHOS API documentation</title>
<link rel="icon" type="image/png" sizes="64x64" href="/static/images/neon_phos_logo-favicon.png">
<link rel="stylesheet" href="/static/swagger-ui/swagger-ui.css"></head><body>
<div id="swagger-ui"></div><script src="/static/swagger-ui/swagger-ui-bundle.js"></script>
<script src="/static/swagger-ui/swagger-init.js"></script></body></html>""", mimetype="text/html")
            response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:"
            return response

    @app.context_processor
    def navigation():
        def configuration_url(area):
            if area.startswith("runtime_"):
                return url_for("runtime_configuration", section=area.removeprefix("runtime_").replace("_", "-"))
            return url_for("configuration", area=area)
        return {"domains": DOMAINS, "phos_version": __version__, "configuration_url": configuration_url}

    @app.before_request
    def require_authentication():
        if request.endpoint in {None, "login", "recovery_page", "static"}:
            return None
        with auth.lock:
            if not auth.valid(session.get("sid")):
                # An unrelated browser request must not erase a login form
                # token (for example a favicon or another unauthenticated tab).
                session.pop("sid", None)
                if wants_json_response():
                    return jsonify({"error": {"code": "unauthorized", "message": "Authentication required.",
                                               "details": {}}}), 401
                return redirect(url_for("login"))
            if passwords.must_change and request.endpoint not in {"password", "logout"}:
                if wants_json_response():
                    return jsonify({"error": {"code": "forbidden", "message": "Complete the required password change first.",
                                               "details": {}}}), 403
                return redirect(url_for("password"))

    @app.post("/configuration/runtime/expression/model")
    def download_expression_model():
        """Download the one trusted model on a Web worker, outside PHOS's runtime loop."""
        if set(request.form) - {"csrf_token"}:
            abort(400)
        if passwords.must_change:
            abort(403)
        try:
            expression_model_store.install()
            # Preserve custom paths. Only an unset path or the former
            # repository-relative workstation default is migrated.
            with config.lock:
                document = config.repository.document()
                configured_path = document["expression"]["local"].get("model_path")
                if configured_path in (None, LEGACY_DEFAULT_PATH,
                                       MODEL_RELATIVE_PATH.as_posix()):
                    document["expression"]["local"]["model_path"] = MODEL_RELATIVE_PATH.as_posix()
                    candidate = RuntimeConfig.from_dict(document, base_dir=config.path.parent)
                    config.repository.save(candidate)
                    flash("Verified MobileFaceNet model downloaded and configured. Camera and expression recognition remain unchanged until explicitly enabled and PHOS is restarted.")
                else:
                    flash("Verified MobileFaceNet model downloaded. Your existing custom model path was preserved; select the managed model explicitly if desired.")
            return redirect(url_for("runtime_configuration", section="expression"))
        except ModelDownloadError as error:
            flash(str(error), "error")
            return redirect(url_for("runtime_configuration", section="expression"))
        except (ConfigurationError, OSError):
            logger.exception("PHOS WEB: verified expression model could not be configured")
            flash("The model is verified and stored, but PHOS could not update the configuration. Check local file permissions and retry.", "error")
            return redirect(url_for("runtime_configuration", section="expression"))

    @app.post("/configuration/runtime/vision/object-model")
    def download_object_awareness_model():
        """Install the one trusted NanoDet model outside PHOS's runtime loop."""
        if set(request.form) - {"csrf_token"}:
            abort(400)
        if passwords.must_change:
            abort(403)
        try:
            object_awareness_model_store.install()
            with config.lock:
                document = config.repository.document()
                configured_path = document["object_awareness"].get("model_path")
                if configured_path in (None, OBJECT_MODEL_RELATIVE_PATH.as_posix()):
                    document["object_awareness"]["model_path"] = OBJECT_MODEL_RELATIVE_PATH.as_posix()
                    candidate = RuntimeConfig.from_dict(document, base_dir=config.path.parent)
                    config.repository.save(candidate)
                    flash("Verified NanoDet model downloaded and configured. Object Awareness and camera capture remain unchanged until explicitly enabled.")
                else:
                    flash("Verified NanoDet model downloaded. Your existing custom model path was preserved; select the managed model explicitly if desired.")
            return redirect(url_for("runtime_configuration", section="vision"))
        except ModelDownloadError as error:
            flash(str(error), "error")
            return redirect(url_for("runtime_configuration", section="vision"))
        except (ConfigurationError, OSError):
            logger.exception("PHOS WEB: verified NanoDet model could not be configured")
            flash("The model is verified and stored, but PHOS could not update the configuration. Check local file permissions and retry.", "error")
            return redirect(url_for("runtime_configuration", section="vision"))

    @app.after_request
    def security_headers(response):
        response.headers.update({"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                 "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer"})
        response.headers.setdefault("Content-Security-Policy",
                                    "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        return response

    @app.route("/login", methods=["GET", "POST"])
    def login():
        error = None
        status = 200
        if request.method == "POST":
            with auth.lock:
                if not auth.allow_attempt():
                    return render_template("login.html", error="Too many attempts. Wait one minute."), 429, {"Retry-After": "60"}
                if passwords.verify(request.form.get("password", "")):
                    auth.sessions.pop(session.get("sid"), None)
                    session.clear()
                    session.permanent = True
                    session["sid"] = auth.issue()
                    return redirect(url_for("password" if passwords.must_change else "configuration"))
            error, status = "Incorrect password.", 401
        return render_template("login.html", error=error), status

    @app.route("/recovery", methods=["GET", "POST"])
    def recovery_page():
        error = None
        if request.method == "POST":
            action = request.form.get("action")
            try:
                if action == "request":
                    if application_service is None:
                        raise ApplicationError("service_unavailable", "Recovery display is unavailable.", status=503)
                    application_service.request_admin_password_recovery()
                    flash("Recovery code requested. Check the PHOS display.")
                elif action == "reset":
                    if application_service is None: raise ApplicationError("service_unavailable", "Recovery service is unavailable.", status=503)
                    application_service.verify_admin_recovery_code(request.form.get("code", ""))
                    passwords.reset(request.form.get("new", ""), request.form.get("confirmation", ""))
                    auth.sessions.clear(); session.clear()
                    if application_service is not None: application_service.clear_admin_overlay()
                    logger.info("PHOS ADMIN: password recovery completed")
                    flash("Password updated. Sign in again.")
                    return redirect(url_for("login"))
                else: abort(400)
            except ValueError as exc:
                messages = {"recovery_code_invalid": "Invalid recovery code.", "recovery_code_expired": "Recovery code expired.",
                            "recovery_attempts_exceeded": "Too many failed attempts.", "recovery_rate_limited": "Recovery request rate limited.",
                            "recovery_not_active": "Invalid recovery code."}
                error = messages.get(str(exc), str(exc))
                status = 429 if str(exc) == "recovery_rate_limited" else 400
            except ApplicationError as exc:
                error, status = exc.message, exc.status
            except OSError:
                error, status = "Password could not be saved.", 503
        return render_template("recovery.html", error=error), locals().get("status", 200)

    @app.route("/password", methods=["GET", "POST"])
    def password():
        error = None
        status = 200
        if request.method == "POST":
            with auth.lock:
                # Recheck under the mutation lock: a concurrent password change
                # may have invalidated a request after before_request ran.
                if not auth.valid(session.get("sid")):
                    return redirect(url_for("login"))
                if not auth.allow_attempt():
                    return render_template("password.html", required=passwords.must_change,
                                           error="Too many attempts. Wait one minute."), 429
                try:
                    passwords.change(request.form.get("current", ""), request.form.get("new", ""),
                                     request.form.get("confirmation", ""))
                except ValueError as exc:
                    error, status = str(exc), 400
                except OSError:
                    error, status = "Password could not be saved. Check local filesystem permissions.", 503
                else:
                    auth.sessions.clear()
                    session.clear()
                    flash("Password changed. All sessions ended. Log in with your new password.")
                    return redirect(url_for("login"))
        return render_template("password.html", required=passwords.must_change, error=error), status

    @app.post("/logout")
    def logout():
        with auth.lock:
            auth.sessions.pop(session.get("sid"), None)
            session.clear()
        return redirect(url_for("login"))

    @app.route("/credentials", methods=["GET", "POST"])
    def credentials():
        error = None
        if request.method == "POST":
            action, name = request.form.get("action"), request.form.get("name")
            allowed = {"csrf_token", "action", "name", "value", "confirm_remove"}
            if set(request.form) - allowed or action not in {"set", "remove"}:
                abort(400)
            with auth.lock:
                if not auth.valid(session.get("sid")) or passwords.must_change:
                    return redirect(url_for("login"))
                try:
                    if action == "set":
                        web_secrets.set_secret(name, request.form.get("value", ""))
                        flash("Credential configured.")
                    else:
                        if request.form.get("confirm_remove") != "yes":
                            raise SecretsError("Confirm credential removal before continuing.")
                        web_secrets.remove_secret(name)
                        flash("Credential removed.")
                except (SecretsError, ValueError) as exc:
                    error = str(exc)
                except OSError:
                    logger.exception("Credential persistence failed for slot %s", name)
                    error = "Credential could not be saved. Check local filesystem permissions."
                else:
                    return redirect(url_for("credentials"))
        return render_template("credentials.html", slots=web_secrets.slots(), error=error), 400 if error else 200

    @app.route("/agents", methods=["GET", "POST"])
    def agents():
        """Manage live MCP identities and write-only bearer lifecycle."""
        error = issued = appearance_warning = None
        if request.method == "POST":
            allowed = {"csrf_token", "action", "agent_id", "display_name", "permission_profile", "confirm",
                       "skin_enabled", "skin_id", "skin_present", "appearance_participate", "appearance_priority", "appearance_timeout"}
            action = request.form.get("action")
            if set(request.form) - allowed or action not in {"create_agent", "update_agent", "set_default_agent", "delete_agent", "create", "rotate", "revoke"}:
                abort(400)
            agent_id = request.form.get("agent_id", "")
            if action in {"rotate", "revoke", "delete_agent"} and request.form.get("confirm") != "yes":
                error = "Confirm this credential operation before continuing."
            else:
                try:
                    if action == "create_agent":
                        skin = _agent_skin_payload(request.form, existing=False)
                        payload = {"agent_id": agent_id, "display_name": request.form.get("display_name", ""), "permission_profile": request.form.get("permission_profile", "")}
                        if skin is not None:
                            payload["skin"] = skin
                        appearance = _agent_appearance_payload(request.form)
                        if appearance is not None: payload["appearance"] = appearance
                        manage_agents("create_agent", payload)
                        flash("Agent created. Create a credential when this identity should authenticate.")
                        return redirect(url_for("agents"))
                    if action == "update_agent":
                        skin = _agent_skin_payload(request.form, existing=request.form.get("skin_present") == "yes")
                        payload = {"agent_id": agent_id, "display_name": request.form.get("display_name", ""), "permission_profile": request.form.get("permission_profile", "")}
                        if skin is not None:
                            payload["skin"] = skin
                        appearance = _agent_appearance_payload(request.form)
                        if appearance is not None: payload["appearance"] = appearance
                        manage_agents("update_agent", payload)
                        flash("Agent updated. New permissions apply to subsequent requests.")
                        return redirect(url_for("agents"))
                    if action == "set_default_agent":
                        manage_agents("set_default_agent", {"agent_id": agent_id})
                        flash("Default agent updated. New compatibility requests use this identity.")
                        return redirect(url_for("agents"))
                    if action == "delete_agent":
                        manage_agents("delete_agent", {"agent_id": agent_id})
                        flash("Agent deleted and its credential revoked.")
                        return redirect(url_for("agents"))
                    if action == "create":
                        issued = manage_agents("create_agent_credential", {"agent_id": agent_id})
                    elif action == "rotate":
                        issued = manage_agents("rotate_agent_credential", {"agent_id": agent_id})
                    else:
                        manage_agents("revoke_agent_credential", {"agent_id": agent_id})
                        flash("Credential revoked. This agent can no longer authenticate until a new credential is created.")
                        return redirect(url_for("agents"))
                except (AgentCredentialError, AgentManagementError) as exc:
                    fallback_error = "Credential operation could not be completed."
                    error = {
                        "unknown_agent": "Unknown configured agent.",
                        "duplicate_agent": "Agent ID already exists.",
                        "invalid_agent": "Agent ID, display name, or permission profile is invalid.",
                        "default_agent": "Default agent cannot be deleted. Select another default agent first.",
                        "credential_not_configured": "This agent has no configured credential reference.",
                        "credential_already_exists": "A credential is already active; rotate it instead.",
                        "credential_not_active": "No active credential is available to rotate.",
                        "unknown_skin": "Select a skin from the available catalog.",
                        "invalid_appearance_policy": "Appearance priority must be 0–100 and timeout must be 5–3600 seconds.",
                    }.get(str(exc), fallback_error)
        try:
            # Listing identities is the only essential read for this page.
            # Optional appearance metadata must degrade locally: a missing
            # external catalog or unavailable renderer must never hide agents.
            agent_rows = manage_agents("agents")
        except AgentManagementError:
            return render_template("error.html", error="Cannot load configured agents."), 503
        skins = []
        activation = {"state": "unavailable", "message": "Runtime appearance status is unavailable."}
        arbitration = {"mode": "global", "selected_agent_id": None, "selection_reason": "unavailable", "agents": [],
                       "effective_priority": None, "remaining_lease_seconds": None}
        try:
            skins = manage_agents("agent_skins")
            activation = manage_agents("presentation_activation")
            arbitration = manage_agents("appearance_arbitration")
        except AgentManagementError:
            appearance_warning = "Appearance details are unavailable. Agents and credentials remain manageable."
        summary = {"count": len(agent_rows), "active_credentials": sum(agent["credential_active"] is True for agent in agent_rows),
                   "default": next((agent["display_name"] or agent["agent_id"] for agent in agent_rows if agent["default"]), "Unknown")}
        mcp_authentication = config.read()["mcp"]["authentication"]
        return render_template("agents.html", agents=agent_rows, skins=skins, profiles=[item.value for item in AgentProfile], summary=summary,
                               mcp_authentication=mcp_authentication, activation=activation, issued=issued, error=error,
                               arbitration=arbitration, appearance_warning=appearance_warning), 400 if error else 200

    @app.route("/configuration/editor", methods=["GET", "POST"])
    def configuration_editor():
        error, valid, dirty = None, None, False
        try:
            source = config.editable_yaml()
            revision = config.revision(config.read())
        except (ConfigurationError, OSError):
            return render_template("error.html", error="Cannot load configuration. Repair the configuration file locally and reload."), 503
        if request.method == "POST":
            action = request.form.get("action")
            source = request.form.get("configuration", "")
            revision = request.form.get("revision", "")
            dirty = action == "validate"
            if set(request.form) - {"csrf_token", "action", "configuration", "revision"} or action not in {"validate", "save"}:
                abort(400)
            with auth.lock:
                if not auth.valid(session.get("sid")) or passwords.must_change:
                    return redirect(url_for("login"))
                try:
                    if action == "validate":
                        config.validate_yaml(source)
                        valid = "Configuration is valid."
                    else:
                        config.save_yaml(source, revision)
                except ConfigurationError as exc:
                    error = str(exc)
                except OSError:
                    error = "Configuration could not be saved. Check local filesystem permissions."
                else:
                    if action == "save":
                        flash("Configuration saved successfully. Restart PHOS to apply changes.")
                        return redirect(url_for("configuration_editor"))
        return render_template("configuration_editor.html", source=source, revision=revision,
                               config_path=config.path, storage_format=config.repository.format.upper(),
                               error=error, valid=valid, dirty=dirty), 400 if error else 200

    @app.post("/appearance/backgrounds/upload")
    def upload_background():
        if application_service is None:
            abort(503)
        with auth.lock:
            if not auth.valid(session.get("sid")) or passwords.must_change:
                return redirect(url_for("login"))
            uploaded = request.files.get("background")
            if uploaded is None:
                abort(400)
            try:
                application_service.upload_background({"content": uploaded.read(), "name": uploaded.filename})
            except Exception as error:
                flash(getattr(error, "message", "Background upload was rejected."))
            else:
                flash("Background uploaded.")
        return redirect(url_for("appearance_backgrounds"))

    @app.post("/appearance/backgrounds/delete")
    def delete_background():
        if application_service is None:
            abort(503)
        with auth.lock:
            if not auth.valid(session.get("sid")) or passwords.must_change:
                return redirect(url_for("login"))
            try:
                result = application_service.delete_background(request.form.get("name", ""))
                flash(f'Background "{result["name"]}" deleted. {len(result["reset_states"])} state assignments were reset to default.')
            except Exception as error:
                flash(getattr(error, "message", "Background deletion was rejected."))
        return redirect(url_for("appearance_backgrounds"))

    @app.route("/appearance/backgrounds", methods=["GET", "POST"])
    def appearance_backgrounds():
        return configuration("backgrounds")

    @app.route("/appearance/eye-safe-layer", methods=["GET", "POST"])
    def appearance_eye_safe_layer():
        error, status = None, 200
        if request.method == "POST":
            if application_service is None:
                abort(503)
            with auth.lock:
                if not auth.valid(session.get("sid")) or passwords.must_change:
                    return redirect(url_for("login"))
                mode = request.form.get("eye-safe-layer-mode", "")
                if mode not in {"subtle", "balanced", "expressive"}:
                    error, status = "Choose a supported eye safe layer mode.", 400
                else:
                    try:
                        application_service.configure_eye_safe_layer({"enabled": request.form.get("eye-safe-layer-enabled") == "on", "mode": mode})
                    except Exception as exc:
                        error, status = getattr(exc, "message", "Eye safe layer could not be applied."), 400
                    else:
                        flash("Eye safe layer saved and applied live.")
                        return redirect(url_for("appearance_eye_safe_layer"))
        try:
            document = config.read()
        except (ConfigurationError, OSError):
            return render_template("error.html", error="Cannot load configuration. Repair the configuration file locally and reload."), 503
        return render_template("eye_safe_layer.html", document=document, error=error, config_path=config.path), status

    @app.get("/appearance/preview.svg")
    def appearance_preview():
        if application_service is None:
            abort(503)
        options = {"state": request.args.get("state", "idle"), "expression": request.args.get("expression", "neutral"),
                   "eye_safe_enabled": request.args.get("eye_safe", "1") == "1",
                   "eye_safe_mode": request.args.get("eye_safe_mode", "balanced"),
                   "state_effects_enabled": request.args.get("effects", "1") == "1",
                   "skin_id": request.args.get("skin")}
        try:
            result = application_service.appearance_preview(options)
        except Exception as error:
            return Response(getattr(error, "message", "Appearance preview is unavailable."), status=400, mimetype="text/plain")
        return Response(result["svg"], mimetype="image/svg+xml")

    @app.get("/appearance/preview")
    def appearance_preview_page():
        from robot.ui.state import FaceExpression
        return render_template("appearance_preview.html", state=request.args.get("state", "idle"),
                               expression=request.args.get("expression", "neutral"),
                               eye_safe=request.args.get("eye_safe", "1") == "1",
                               eye_safe_mode=request.args.get("eye_safe_mode", "balanced"),
                               effects=request.args.get("effects", "1") == "1", skin=request.args.get("skin"),
                               expressions=[item.value for item in FaceExpression])

    @app.route("/appearance/skins", methods=["GET", "POST"])
    def appearance_skins():
        error = None
        if request.method == "POST":
            if application_service is None: abort(503)
            with auth.lock:
                if not auth.valid(session.get("sid")) or passwords.must_change: return redirect(url_for("login"))
                action, skin_id = request.form.get("action"), request.form.get("skin_id", "")
                try:
                    if action == "set_appearance_mode":
                        if set(request.form) - {"csrf_token", "action", "appearance_mode"}: abort(400)
                        manage_agents("set_appearance_mode", {"mode": request.form.get("appearance_mode")})
                        flash("Appearance mode saved and runtime reconciliation requested.")
                    elif action == "set_anonymous_mcp_appearance":
                        if set(request.form) - {"csrf_token", "action", "anonymous_mcp_use_default_agent_skin"}: abort(400)
                        manage_agents("set_anonymous_mcp_appearance", {
                            "enabled": request.form.get("anonymous_mcp_use_default_agent_skin") == "on"})
                        flash("Anonymous MCP appearance fallback saved and runtime reconciliation requested.")
                    elif action == "create": application_service.create_skin({"name": request.form.get("name", ""), "description": request.form.get("description", "")}); flash("Skin created from current appearance.")
                    elif action == "import":
                        upload = request.files.get("skin")
                        if upload is None or not upload.filename.lower().endswith((".phos-skin", ".zip")): raise ConfigurationError("Choose a Skin package (.phos-skin or .zip).")
                        application_service.import_skin({"content": upload.read()}); flash("Skin imported as a custom skin.")
                    elif action == "preview": application_service.preview_skin(skin_id); flash("Skin preview applied live temporarily. Apply to save it.")
                    elif action == "apply": application_service.apply_skin(skin_id); flash("Skin applied and saved.")
                    elif action == "delete": application_service.delete_skin(skin_id); flash("Skin deleted.")
                    else: raise ConfigurationError("Unsupported skin action.")
                    return redirect(url_for("appearance_skins"))
                except HTTPException:
                    raise
                except Exception as exc:
                    error = getattr(exc, "message", str(exc))
        try:
            skins = application_service.skins() if application_service is not None else []
            appearance_mode = manage_agents("appearance_mode")
            anonymous_mcp_appearance = manage_agents("anonymous_mcp_appearance")
            arbitration = manage_agents("appearance_arbitration")
            activation = manage_agents("presentation_activation")
            try:
                runtime_status = application_service.status() if application_service is not None else {}
                semantic_led = runtime_status.get("semantic_led", {}) if isinstance(runtime_status, dict) else {}
            except Exception:
                semantic_led = {}
        except Exception as exc:
            skins, appearance_mode, anonymous_mcp_appearance, arbitration, activation, semantic_led = [], {"mode": "global"}, {"enabled": False, "skin": {"state": "unavailable"}}, {"selected_agent_id": None, "selection_reason": "unavailable"}, {"state": "unavailable", "message": "Runtime appearance status is unavailable."}, {}
            error = getattr(exc, "message", "Skins are unavailable.")
        return render_template("skins.html", skins=skins, error=error, appearance_mode=appearance_mode,
                               anonymous_mcp_appearance=anonymous_mcp_appearance,
                               arbitration=arbitration, activation=activation, semantic_led=semantic_led)

    @app.get("/appearance/skins/<skin_id>/export")
    def appearance_skin_export(skin_id):
        if application_service is None: abort(503)
        try:
            content = application_service.export_skin(skin_id)["content"]
        except Exception as exc:
            return Response(getattr(exc, "message", "Skin export is unavailable."), status=400, mimetype="text/plain")
        return Response(content, mimetype="application/zip", headers={"Content-Disposition": f'attachment; filename="{skin_id}.phos-skin"'})

    @app.route("/appearance/state-effects", methods=["GET", "POST"])
    def appearance_state_effects():
        """Configure only the canonical State Effects values via the app boundary."""
        error, status = None, 200
        if request.method == "POST":
            if application_service is None:
                abort(503)
            with auth.lock:
                if not auth.valid(session.get("sid")) or passwords.must_change:
                    return redirect(url_for("login"))
                preset = request.form.get("state-effects-preset", "")
                palette = request.form.get("state-effects-palette", "")
                if preset not in {"subtle", "balanced", "expressive"} or palette not in {"phos", "cyan", "blue", "violet", "aqua", "amber", "white", "green"}:
                    error, status = "Choose supported state-effects options.", 400
                else:
                    payload = {
                        "enabled": request.form.get("state-effects-enabled") == "on",
                        "preset": preset,
                        "palette": palette,
                        "reduce_motion": request.form.get("state-effects-reduce-motion") == "on",
                    }
                    try:
                        application_service.configure_state_effects(payload)
                    except Exception as exc:
                        error, status = getattr(exc, "message", "State effects could not be applied."), 400
                    else:
                        flash("State effects saved and applied live.")
                        return redirect(url_for("appearance_state_effects"))
        try:
            document = config.read()
        except (ConfigurationError, OSError):
            return render_template("error.html", error="Cannot load configuration. Repair the configuration file locally and reload."), 503
        return render_template("state_effects.html", document=document, error=error,
                               config_path=config.path), status

    @app.route("/configuration/runtime")
    def runtime_parent():
        """Runtime is navigation only; start with its focused Vision page."""
        return redirect(url_for("runtime_configuration", section="vision"))

    @app.route("/api/admin/mqtt/explorer", methods=["GET", "POST"])
    def mqtt_topic_explorer():
        if application_service is None:
            return jsonify({"error": "Topic Explorer requires the running PHOS application."}), 503
        if request.method == "POST":
            action = request.form.get("action", "")
            if action not in {"start", "stop"}:
                abort(400)
            payload = {"action": action, "broker_id": request.form.get("broker_id", ""),
                       "filter": request.form.get("filter", ""),
                       "confirm_broad": request.form.get("confirm_broad") == "on"}
        else:
            payload = {"action": "status"}
        try:
            return jsonify(application_service.mqtt_explorer(payload))
        except ApplicationError as error:
            return jsonify({"error": error.message}), error.status
        except Exception:
            return jsonify({"error": "Topic Explorer is unavailable."}), 503

    @app.post("/configuration/mqtt-discovery/review")
    @app.post("/configuration/integrations/discovery")
    def mqtt_discovery_review():
        import json
        wants_json = wants_json_response()
        if application_service is None:
            if wants_json:
                return jsonify({"error": {"code": "service_unavailable", "message": "MQTT discovery requires the running PHOS application.", "details": {}}}), 503
            abort(503)
        try:
            operation = {key: request.form.get(key, "") for key in ("action", "provider_id", "candidate_id", "revision", "provider_token")}
            operation["config_revision"] = request.form.get("config_revision", "")
            requested_action = operation["action"]
            if requested_action not in {"edit", "approve", "save_approve", "reject", "revoke", "delete", "location"}:
                raise ApplicationError("invalid_request", "Invalid discovery action.")
            if requested_action in {"approve", "save_approve", "location"}:
                operation["location_id"] = request.form.get("location_id", "")
            if requested_action in {"edit", "approve", "save_approve"}:
                if "mapping" in request.form:
                    mapping = json.loads(request.form.get("mapping", ""))
                else:
                    from robot.web.discovery_form import mapping_from_form
                    candidates = application_service.mqtt_discovery_candidates()
                    candidate = next((c for c in candidates if c["candidate_id"] == operation["candidate_id"] and c["provider_id"] == operation["provider_id"]), None)
                    if candidate is None or candidate["revision"] != operation["revision"]:
                        raise ApplicationError("stale_review", "Candidate changed. Reload before reviewing.", status=409)
                    mapping = mapping_from_form(request.form, candidate)
                if requested_action in {"edit", "save_approve"}:
                    operation["action"] = "edit"
                    operation["edit"] = {"mapping": mapping, "display_name": request.form.get("display_name") or None}
                else:
                    operation["mapping"] = mapping
            if operation["provider_token"] and requested_action in {"edit", "save_approve"}:
                candidates = application_service.mqtt_discovery_candidates()
                current = next((c for c in candidates if c["candidate_id"] == operation["candidate_id"] and c["provider_id"] == operation["provider_id"]), None)
                if (current is None or current["revision"] != operation["revision"] or
                        current.get("provider_token", "") != operation["provider_token"]):
                    raise ApplicationError("stale_review", "Broker or candidate changed. Reload before reviewing.", status=409)
            result = application_service.mqtt_discovery_action(operation)
            if requested_action == "save_approve":
                # The existing edit operation validates and commits an in-memory
                # proposal under the candidate revision lock. Re-read it before
                # approval; the approval transaction independently rechecks the
                # exact revision and mapping under the same provider lock.
                candidates = application_service.mqtt_discovery_candidates()
                saved = next((c for c in candidates if c["candidate_id"] == operation["candidate_id"] and c["provider_id"] == operation["provider_id"]), None)
                if (saved is None or saved["revision"] != operation["revision"] or
                        saved.get("provider_token", "") != operation["provider_token"] or
                        not saved.get("edit") or saved["edit"]["mapping"] != mapping):
                    raise ApplicationError("stale_review", "Mapping was saved but the candidate changed. Review it again before approval.", status=409)
                approval = {key: operation[key] for key in ("provider_id", "candidate_id", "provider_token", "config_revision", "location_id")}
                # Saving the proposal can advance the YAML revision before the
                # approval half of this existing two-step action runs.
                approval["config_revision"] = config.revision(config.read())
                approval.update(action="approve", revision=saved["revision"], mapping=mapping)
                try:
                    result = application_service.mqtt_discovery_action(approval)
                except ApplicationError as error:
                    raise ApplicationError(error.code, "Changes were saved for review, but approval failed: " + error.message,
                                           status=error.status) from error
            if wants_json:
                candidates = application_service.mqtt_discovery_candidates()
                current = next((c for c in candidates if c["candidate_id"] == operation["candidate_id"] and c["provider_id"] == operation["provider_id"]), None)
                return jsonify({"result": result, "candidate": current,
                                "config_revision": config.revision(config.read())})
            flash("Discovery source " + result["status"] + ("; activation is pending." if result.get("activation") == "pending" else "."))
        except ApplicationError as error:
            if wants_json:
                return jsonify({"error": error.message}), error.status
            flash(error.message, "error")
        except (ValueError, TypeError, KeyError):
            message = "Mapping is incomplete or invalid. Check the required fields and numeric values."
            if wants_json:
                return jsonify({"error": message}), 400
            flash(message, "error")
        except Exception:
            logger.exception("MQTT discovery review failed")
            message = "Discovery action failed before it could be confirmed. Check MQTT status and retry."
            if wants_json:
                return jsonify({"error": {"code": "discovery_failed", "message": message, "details": {}}}), 503
            flash(message, "error")
        return redirect(url_for("configuration", area="mqtt_discovery"))

    @app.post("/configuration/esphome/action")
    def esphome_action():
        if application_service is None:
            abort(503)
        action = request.form.get("action", "")
        onboarding_device, onboarding_location = None, None
        try:
            if action in {"manual_onboard", "device_edit"} and "zone" in request.form:
                raise ApplicationError("legacy_zone", "ESPHome Zone is no longer supported. Assign mapped measurements in Physical Context.")
            if action in {"device_enable", "device_test"} and request.form.get("onboarding_location"):
                hint = request.form["onboarding_location"]
                if hint in {item["id"] for item in config.read()["physical_context"]["locations"]}:
                    onboarding_device, onboarding_location = request.form.get("provider_id"), hint
            if action == "manual":
                application_service.esphome_discovery_action({"action": "manual", "host": request.form.get("host", ""),
                    "port": int(request.form.get("port", "6053")), "display_name": request.form.get("display_name") or None})
            elif action == "manual_onboard":
                location_id = request.form.get("location_id", "")
                if location_id and location_id not in {item["id"] for item in config.read()["physical_context"]["locations"]}:
                    raise ApplicationError("invalid_location", "Select a configured location or Unassigned.")
                candidate = application_service.esphome_discovery_action({"action": "manual", "host": request.form.get("host", ""),
                    "port": int(request.form.get("port", "6053")), "display_name": request.form.get("display_name") or None})
                proposal = application_service.esphome_candidate_proposal({"candidate_id": candidate["candidate_id"]})
                device = dict(proposal["device"], display_name=request.form.get("display_name", "").strip(),
                              host=request.form.get("host", "").strip(), port=int(request.form.get("port", "0")))
                result = application_service.configure_esphome_candidate({"candidate_id": proposal["candidate_id"],
                    "candidate_last_seen": proposal["candidate_last_seen"], "device": device,
                    "encryption_key": request.form.get("encryption_key", ""), "revision": request.form.get("revision", "")})
                if result.get("saved") and location_id:
                    onboarding_device, onboarding_location = result.get("provider_id") or device["id"], location_id
                flash("ESPHome device was added disabled with no authorized measurements." if result.get("saved") else "ESPHome device could not be applied.")
            elif action in {"mdns_start", "mdns_stop", "dismiss"}:
                payload = {"action": action, "candidate_id": request.form.get("candidate_id")}
                application_service.esphome_discovery_action(payload)
            elif action in {"device_enable", "device_disable", "device_remove", "device_edit"}:
                payload = {"provider_id": request.form.get("provider_id", ""), "revision": request.form.get("revision", ""),
                           "action": action.removeprefix("device_")}
                if payload["action"] == "edit":
                    payload["device"] = {"display_name": request.form.get("display_name", ""),
                                         "host": request.form.get("host", ""), "port": int(request.form.get("port", "0"))}
                result = application_service.esphome_device_action(payload)
                if result.get("applied"):
                    flash("Configuration saved.", "success")
                elif action == "device_enable" and result.get("saved"):
                    flash("Enable request was saved, but runtime did not apply it. Check ESPHome status and retry.", "error")
                elif action == "device_enable":
                    flash("Device could not be enabled. Check its configuration and retry.", "error")
                else:
                    flash("Configuration saved but runtime application is pending.", "error")
            elif action == "device_test":
                result = application_service.esphome_test_connection({"provider_id": request.form.get("provider_id", "")})
                session["esphome_device_test"] = result
                flash("Connection test " + ("succeeded." if result.get("ok") else "failed."), "success" if result.get("ok") else "error")
            elif action == "replace_key":
                payload = {"provider_id": request.form.get("provider_id", ""),
                    "revision": request.form.get("revision", ""), "value": request.form.get("encryption_key", "")}
                if request.form.get("confirmed_scope"):
                    if request.form.get("confirm") != "yes":
                        raise ApplicationError("confirmation_required", "Confirm every affected device before replacing this credential.")
                    payload["confirmed_scope"] = request.form.get("confirmed_scope")
                application_service.set_esphome_credential(payload)
                flash("Encryption key replaced.")
            elif action in {"mapping_approve", "mapping_reapprove", "mapping_revoke"}:
                if action == "mapping_revoke" and request.form.get("confirm") != "yes":
                    raise ApplicationError("confirmation_required", "Confirm revocation before continuing.")
                operation = {"mapping_approve": "approve", "mapping_reapprove": "reapprove", "mapping_revoke": "revoke"}[action]
                result = application_service.esphome_mapping_action({"provider_id": request.form.get("provider_id", ""),
                    "mapping_id": request.form.get("mapping_id", ""), "revision": request.form.get("revision", ""), "action": operation})
                if result.get("applied"):
                    flash("Mapping authorization " + ("revoked." if operation == "revoke" else "applied."), "success")
                else:
                    flash("Configuration was saved but runtime authorization is pending.", "error")
            elif action == "mapping_create":
                mapping = {"id": request.form.get("mapping_id", ""), "entity_key": int(request.form.get("entity_key", "-1")),
                    "entity_type": request.form.get("entity_type", ""), "display_name": request.form.get("mapping_name", ""),
                    "quantity": request.form.get("quantity", ""), "unit": (application_service.esphome_mapping_options()["numeric"].get(request.form.get("quantity", "")) if request.form.get("entity_type") == "numeric_sensor" else None),
                    "enabled": False, "stale_after_seconds": float(request.form.get("stale_after_seconds", "0")),
                    "value_map": ({"true": request.form.get("true_value", ""), "false": request.form.get("false_value", "")} if request.form.get("entity_type") == "binary_sensor" else None)}
                payload = {"provider_id": request.form.get("provider_id", ""),
                    "mapping_id": mapping["id"], "action": "create", "revision": request.form.get("revision", ""), "mapping": mapping}
                if "location_id" in request.form:
                    payload["location_id"] = request.form["location_id"]
                application_service.esphome_mapping_action(payload)
                flash("Mapping saved for review. It is not authorized.")
            elif action == "mapping_edit":
                mapping = {"id": request.form.get("mapping_id", ""), "entity_key": int(request.form.get("entity_key", "-1")),
                    "entity_type": request.form.get("entity_type", ""), "display_name": request.form.get("mapping_name", ""),
                    "quantity": request.form.get("quantity", ""), "unit": (application_service.esphome_mapping_options()["numeric"].get(request.form.get("quantity", "")) if request.form.get("entity_type") == "numeric_sensor" else None),
                    "enabled": False, "stale_after_seconds": float(request.form.get("stale_after_seconds", "0")), "value_map": ({"true": request.form.get("true_value", ""), "false": request.form.get("false_value", "")} if request.form.get("entity_type") == "binary_sensor" else None)}
                application_service.esphome_mapping_action({"provider_id": request.form.get("provider_id", ""), "mapping_id": mapping["id"], "action": "edit", "revision": request.form.get("revision", ""), "mapping": mapping})
                flash("Mapping updated for review. Authorization was not restored.")
            elif action == "mapping_batch":
                provider_id = request.form.get("provider_id", "")
                selected = set(request.form.getlist("selected_mapping"))
                if not selected:
                    raise ApplicationError("no_mappings_selected", "Select at least one supported entity to save.")
                mappings = []
                numeric = application_service.esphome_mapping_options()["numeric"]
                for index in selected:
                    prefix = f"mapping_{index}_"
                    entity_key = int(request.form.get(prefix + "entity_key", "-1"))
                    entity_type = request.form.get(prefix + "entity_type", "")
                    quantity = request.form.get(prefix + "quantity", "")
                    mappings.append({"id": request.form.get(prefix + "id", ""), "entity_key": entity_key,
                        "entity_type": entity_type, "display_name": request.form.get(prefix + "name", ""),
                        "quantity": quantity, "unit": numeric.get(quantity) if entity_type == "numeric_sensor" else None,
                        "enabled": False, "stale_after_seconds": float(request.form.get(prefix + "freshness", "0")),
                        "value_map": ({"true": request.form.get(prefix + "true", ""), "false": request.form.get(prefix + "false", "")} if entity_type == "binary_sensor" else None)})
                payload = {"provider_id": provider_id, "revision": request.form.get("revision", ""), "mappings": mappings}
                selected_locations = {request.form.get(f"mapping_{index}_id", ""):
                    request.form[f"mapping_{index}_location_id"] for index in selected
                    if f"mapping_{index}_location_id" in request.form}
                if selected_locations:
                    payload["mapping_locations"] = selected_locations
                result = application_service.esphome_mapping_batch(payload)
                flash(f"{result['updated']} mapping(s) saved for review; authorization was not restored.")
            elif action == "proposal":
                proposal = application_service.esphome_candidate_proposal({"candidate_id": request.form.get("candidate_id", "")})
                session["esphome_proposal"] = proposal
                session.pop("esphome_test", None); session.pop("esphome_test_context", None)
            elif action in {"test", "save"}:
                proposal = session.get("esphome_proposal")
                if not isinstance(proposal, dict):
                    raise ApplicationError("proposal_missing", "Review the candidate again before testing or saving.", status=409)
                device = dict(proposal["device"], display_name=request.form.get("display_name", "").strip(),
                              host=request.form.get("host", "").strip(), port=int(request.form.get("port", "0")))
                key = request.form.get("encryption_key", "")
                if action == "test":
                    result = application_service.esphome_test_connection({"device": device, "encryption_key": key,
                        "advertised_identity": proposal.get("advertised_identity")})
                    session["esphome_test"] = result
                    # One-way marker only: plaintext credentials never enter session state.
                    context = device["host"] + ":" + str(device["port"]) + "\0" + key + "\0" + str(session.get("sid", ""))
                    session["esphome_test_context"] = hmac.new(
                        app.secret_key.encode() if isinstance(app.secret_key, str) else app.secret_key,
                        context.encode(), hashlib.sha256).hexdigest()
                    session["esphome_proposal"] = dict(proposal, device=device)
                    flash("Connection test " + ("succeeded." if result.get("ok") else "failed."), "success" if result.get("ok") else "error")
                else:
                    result = application_service.configure_esphome_candidate({"candidate_id": proposal["candidate_id"],
                        "candidate_last_seen": proposal["candidate_last_seen"], "device": device, "encryption_key": key,
                        "revision": request.form.get("revision", "")})
                    session.pop("esphome_proposal", None); session.pop("esphome_test", None); session.pop("esphome_test_context", None)
                    flash("ESPHome device was saved disabled with no authorized entities.")
            else:
                raise ApplicationError("invalid_action", "ESPHome action is unsupported.")
            flash("ESPHome action completed.")
        except (ApplicationError, ValueError) as error:
            flash(getattr(error, "message", "ESPHome request is invalid."), "error")
        if onboarding_device and onboarding_location:
            return redirect(url_for("configuration", area="esphome", onboarding_device=onboarding_device,
                                    onboarding_location=onboarding_location))
        return redirect(url_for("configuration", area="esphome"))

    @app.get("/configuration/esphome/status")
    def esphome_status():
        if application_service is None:
            return jsonify({"error": {"code": "service_unavailable", "message": "ESPHome status is unavailable."}}), 503
        try:
            devices = application_service.esphome_devices()
            candidates = application_service.esphome_candidates()
        except ApplicationError as error:
            return jsonify(error.document()), error.status
        view = []
        for device in devices.get("devices", ()):
            diagnostics = device.get("diagnostics") or {}
            enabled = device.get("enabled") is True
            connection = diagnostics.get("connection", "unavailable")
            status_mappings = []
            for mapping in device.get("mappings", ()):
                observation = mapping.get("observation")
                if observation is not None:
                    observation = {key: observation.get(key) for key in
                                   ("value", "unit", "status", "available", "fresh", "age_seconds",
                                    "received_at", "authorization")}
                    observable = (enabled and connection == "connected"
                                  and mapping.get("authorization") == "authorized"
                                  and observation.get("authorization") == "authorized"
                                  and observation.get("status") == "available"
                                  and observation.get("available") is True
                                  and observation.get("fresh") is True
                                  and observation.get("value") is not None)
                    if not observable:
                        observation["value"] = None
                status_mappings.append({"id": mapping.get("id"), "authorization": mapping.get("authorization"),
                                        "observation": observation})
            view.append({"id": device.get("id"), "enabled": device.get("enabled"),
                         "connection": connection,
                         "inventory_count": len(device.get("inventory", ())),
                         "authorized_count": sum(1 for item in device.get("mappings", ()) if item.get("enabled")),
                         "mappings": status_mappings})
        return jsonify({"summary": {"configured": len(view),
                                     "connected": sum(item["enabled"] is True and item["connection"] == "connected" for item in view),
                                     "candidates": len(candidates.get("candidates", ())),
                                     "authorized": sum(item["authorized_count"] for item in view)},
                        "revision": config.revision(config.read()),
                        "discovery": {key: candidates.get("session", {}).get(key) for key in
                                      ("state", "error", "services_seen", "services_resolved",
                                       "candidates_registered", "resolution_failures", "rejected")},
                        "candidates": [{key: candidate.get(key) for key in ("candidate_id", "display_name", "host", "port", "mechanism", "last_seen")}
                                       for candidate in candidates.get("candidates", ())], "devices": view})

    @app.route("/configuration/runtime/<section>", methods=["GET", "POST"])
    def runtime_configuration(section):
        area = f"runtime_{section.replace('-', '_')}"
        if area not in {"runtime_vision", "runtime_camera_preview", "runtime_expression", "runtime_logging"}:
            abort(404)
        return configuration(area)

    @app.route("/", methods=["GET", "POST"])
    @app.route("/configuration/<area>", methods=["GET", "POST"])
    def configuration(area="general"):
        aliases = {"settings": "appearance", "display": "appearance", "vision": "runtime_vision",
                   "expression": "runtime_expression", "logging": "runtime_logging", "security": "integrations"}
        if area in aliases:
            target = aliases[area]
            if target.startswith("runtime_"):
                return redirect(url_for("runtime_configuration", section=target.removeprefix("runtime_").replace("_", "-")))
            return redirect(url_for("configuration", area=target) + f"#{area}")
        if area == "backgrounds" and request.method == "GET" and request.path == "/configuration/backgrounds":
            return redirect(url_for("appearance_backgrounds"))
        # Keep the original save URL usable with a page's explicit area value.
        if request.method == "POST" and request.path == "/":
            area = request.form.get("area", "general")
        if area not in DOMAINS:
            abort(404)
        if request.method == "POST" and area not in GROUPS:
            abort(405)
        error, status = None, 200
        if request.method == "POST":
            with auth.lock:
                if not auth.valid(session.get("sid")) or passwords.must_change:
                    return redirect(url_for("login"))
                try:
                    if area == "physical_context":
                        from robot.web.physical_context import save_action
                        save_action(config, request.form)
                        flash("Physical Context saved.")
                        return redirect(url_for("configuration", area=area))
                    if area == "mqtt":
                        if request.form.get("action") == "test":
                            if application_service is None:
                                raise ApplicationError("service_unavailable", "Connection testing requires the running PHOS application service.", status=503)
                            result = application_service.mqtt_test_connection({"provider_id": request.form.get("original_id")})
                            messages = {"connected": "Connection successful (MQTT handshake). Sensor availability is separate.",
                                "connection_refused": "Connection refused.", "timeout": "Connection timeout.",
                                "authentication_failed": "Authentication failure. Check stored credentials.",
                                "tls_verification_failed": "TLS verification failure. Check CA and broker hostname.",
                                "invalid_configuration": "Invalid configuration or missing credential.",
                                "dependency_unavailable": "Optional MQTT dependency unavailable.",
                                "connection_failed": "Connection failed. Check broker address and network."}
                            flash(messages.get(result.get("status"), "Connection test unavailable."))
                            return redirect(url_for("configuration", area=area))
                        from robot.web.mqtt import prepare, prepare_source
                        with config.lock:
                            source_action = request.form.get("action") in {"source_save", "source_remove"}
                            if source_action:
                                candidate, mapping_locations = prepare_source(config, request.form)
                                writes = []
                            else:
                                candidate, writes = prepare(config, request.form)
                                mapping_locations = None
                            written, dispatched = [], False
                            try:
                                for ref, value in writes:
                                    web_secrets.set_mqtt_secret(ref, value)
                                    written.append(ref)
                                if application_service is not None:
                                    dispatched = True
                                    payload = {"mqtt": candidate.to_dict()["mqtt"], "revision": request.form.get("revision")}
                                    if mapping_locations is not None:
                                        payload["mapping_locations"] = mapping_locations
                                    result = application_service.configure_mqtt(payload)
                                else:
                                    config.repository.save(candidate)
                                    result = {"saved": True, "applied": False}
                            except Exception as exc:
                                # A timed-out IPC operation may already have
                                # persisted these references. Retain slots when
                                # acceptance is uncertain; never break a save.
                                rejected = isinstance(exc, ApplicationError) and exc.code in {
                                    "stale_configuration", "invalid_configuration", "persistence_failed", "invalid_request"}
                                if not dispatched or rejected:
                                    for ref in written:
                                        web_secrets.remove_mqtt_secret(ref)
                                raise
                        if source_action and result.get("saved"):
                            flash("MQTT source saved." if request.form.get("action") == "source_save" else "MQTT source removed.")
                        elif result.get("applied"):
                            flash("MQTT configuration applied. Broker connection and sensor availability are reported separately below.")
                        else:
                            flash(result.get("error") or "MQTT configuration saved; runtime application is pending or failed. Check status and retry Apply MQTT. No PHOS restart is required.")
                        return redirect(url_for("configuration", area=area))
                    if area == "backgrounds" and application_service is not None:
                        assets = {item["name"] for item in application_service.background_assets()}
                        assignments = {}
                        for state in ("idle", "listening", "thinking", "speaking", "sleeping", "error"):
                            name = request.form.get(f"background-{state}", "").strip()
                            if name and name not in assets:
                                raise ConfigurationError("Selected background asset is unavailable.")
                            assignments[state] = f"backgrounds/{name}" if name else None
                        result = application_service.configure_backgrounds({"enabled": request.form.get("backgrounds-enabled") == "on", **assignments})
                        flash("State backgrounds saved and applied live.")
                        return redirect(url_for("configuration", area=area))
                    if area == "voice" and application_service is not None:
                        prepared = config.prepare_form_update(request.form, area=area)
                        current = config.read()
                        tts_payload = dict(prepared.document["tts"])
                        tts_previous = dict(current["tts"])
                        # Audio output has its own transaction and must not
                        # rebuild the TTS provider when it alone changes.
                        tts_payload.pop("audio_output")
                        tts_previous.pop("audio_output")
                        # Each subsystem is independently transactional in the
                        # main process. Never infer a subsystem from a provider
                        # name: Cartesia is valid for both STT and TTS.
                        results = []
                        for label, method, payload, previous in (
                            ("Speech to text", application_service.configure_stt,
                             prepared.document["voice"], current["voice"]),
                            ("Text to speech", application_service.configure_tts,
                             tts_payload, tts_previous),
                            ("Audio output", application_service.configure_audio_output,
                             prepared.document["tts"]["audio_output"], current["tts"]["audio_output"]),
                        ):
                            if payload == previous:
                                continue
                            try:
                                result = method(payload)
                                results.append(f"{label}: applied ({result.get('active_provider') or 'active'})")
                            except Exception:
                                results.append(f"{label}: activation failed")
                        flash("; ".join(results) or "No Voice & Speech settings changed.")
                        return redirect(url_for("configuration", area=area))
                    if area == "eyes":
                        if application_service is None:
                            raise ApplicationError("service_unavailable", "Eyes configuration service is unavailable.", status=503)
                        prepared = config.prepare_form_update(request.form, area=area)
                        display = prepared.config.to_dict()["display"]
                        application_service.configure_eyes({
                            "iris_color": display["iris_color"],
                            "base_visual_source": display["base_visual_source"],
                            "environment_overlays_enabled": display["environment_overlays_enabled"],
                        })
                        flash("Eyes saved and applied live.")
                        return redirect(url_for("configuration", area=area))
                    if area == "mcp":
                        if application_service is None:
                            raise ApplicationError("service_unavailable", "MCP configuration service is unavailable.", status=503)
                        prepared = config.prepare_form_update(request.form, area=area)
                        mcp = prepared.document["mcp"]
                        application_service.configure_mcp({"enabled": mcp["enabled"], "port": mcp["port"],
                            "authentication": mcp["authentication"],
                            "confirm_anonymous_mcp": request.form.get("confirm_anonymous_mcp") == "on"})
                        flash("MCP listener settings saved. Authentication changes apply immediately; affected clients must reconnect.")
                        return redirect(url_for("configuration", area=area))
                    if area in {"runtime_vision", "runtime_camera_preview", "runtime_expression", "runtime_logging"}:
                        prepared = config.prepare_form_update(request.form, area=area)
                        if application_service is None:
                            # The standalone editor has no PHOS runtime to
                            # reconfigure, so it only persists the candidate.
                            config.repository.save(prepared.config)
                            result = {"applied": [], "pending": ["runtime unavailable"]}
                        else:
                            result = application_service.configure_runtime(prepared.document)
                        pending = result.get("pending", [])
                        object_applied = "object_awareness.enabled" in result.get("applied", [])
                        if object_applied:
                            message = ("Object Recognition enabled for on-demand use. "
                                       "NanoDet initializes on the first authorized observation."
                                       if prepared.document["object_awareness"]["enabled"]
                                       else "Object Recognition disabled live.")
                        else:
                            message = ("Runtime settings saved; applicable settings were applied immediately."
                                       if result.get("applied") else "Runtime settings saved.")
                        if pending:
                            message += " Other changed settings require Restart PHOS."
                        flash(message)
                        return redirect(url_for("runtime_configuration", section=area.removeprefix("runtime_").replace("_", "-")))
                    if area == "controller":
                        if application_service is None:
                            raise ApplicationError("service_unavailable", "Hardware controller service is unavailable.", status=503)
                        prepared = config.prepare_form_update(request.form, area=area)
                        application_service.update_config({"hardware_controller": prepared.document["hardware_controller"]})
                        flash("Hardware Controller settings saved and applied live.")
                        return redirect(url_for("configuration", area=area))
                    config.save_form(request.form, area=area)
                except ConfigurationError as exc:
                    error, status = str(exc), 400
                except ApplicationError as exc:
                    error, status = exc.message, exc.status
                except SecretsError:
                    error, status = "MQTT credentials could not be saved.", 503
                except OSError:
                    error, status = "Configuration could not be saved or applied. Check that PHOS is running and local filesystem permissions.", 503
                except Exception:
                    logger.exception("PHOS WEB: operation=appearance_eyes_update failed")
                    error, status = "Internal Server Error", 500
                else:
                    flash("Configuration saved. Use System actions to reload eligible settings, or restart PHOS for hardware and other pending changes.")
                    return redirect(url_for("configuration", area=area))
        try:
            document = config.read()
        except (ConfigurationError, OSError):
            return render_template("error.html", error="Cannot load configuration. Repair the configuration file locally and reload."), 503
        if area == "physical_context":
            from robot.web.physical_context import sources
            assignments = document["physical_context"]["source_locations"]
            return render_template("physical_context.html", area=area, document=document,
                                   physical_sources=sources(document),
                                   assigned_ids={item["location_id"] for item in assignments},
                                   revision=config.revision(document), error=error,
                                   submitted=request.form if error else None), status
        # Sensors are a read-only status view just like System / Status.  The
        # lifecycle status service owns the cross-process, provider-neutral
        # runtime snapshot; the web worker must not reach into sensor adapters.
        runtime_state = lifecycle.execute("status") if area in {"status", "sensors", "diagnostics", "voice", "mqtt"} and lifecycle is not None else None
        mcp_status = None
        if area == "mcp" and application_service is not None:
            try:
                mcp_status = application_service.mcp_settings()
            except ApplicationError:
                mcp_status = {"status": "error", "error": "MCP runtime status is unavailable."}
        controller_status, controller_ports, controller_messages = None, [], []
        controller_filter = {"type": request.args.get("message_type", ""), "direction": request.args.get("direction", ""),
                             "show_heartbeat": request.args.get("show_heartbeat") == "1"}
        if area == "controller" and application_service is not None:
            try:
                controller_status = application_service.controller_status()
                controller_ports = application_service.controller_serial_ports()
                controller_messages = application_service.controller_recent_messages()
                controller_filter["types"] = sorted({item.get("type") for item in controller_messages if item.get("type")})
                controller_messages = [item for item in controller_messages if (
                    (controller_filter["show_heartbeat"] or item.get("type") != "heartbeat")
                    and (not controller_filter["type"] or item.get("type") == controller_filter["type"])
                    and (not controller_filter["direction"] or item.get("direction") == controller_filter["direction"]))]
            except ApplicationError:
                controller_status = {"state": "unavailable"}
        admin_network = None
        mqtt_candidates, mqtt_diagnostics = [], []
        esphome_devices = {"enabled": False, "devices": []}
        esphome_mapping_options = {"numeric": {}, "binary": {}}
        esphome_credential_impacts = {}
        if area == "esphome" and application_service is not None:
            try:
                esphome_devices = application_service.esphome_devices()
                esphome_mapping_options = application_service.esphome_mapping_options()
                for item in esphome_devices.get("devices", ()):
                    esphome_credential_impacts[item["id"]] = application_service.esphome_credential_impact(item["id"])
            except (ApplicationError, AttributeError):
                pass
        esphome_summary = {"configured": len(esphome_devices.get("devices", ())),
                            "connected": sum(1 for item in esphome_devices.get("devices", ())
                                             if (item.get("diagnostics") or {}).get("connection") == "connected"),
                            "authorized": sum(1 for item in esphome_devices.get("devices", ())
                                              for mapping in item.get("mappings", ()) if mapping.get("enabled"))}
        if area == "mqtt_discovery" and application_service is not None:
            try:
                mqtt_candidates = application_service.mqtt_discovery_candidates()
            except (ApplicationError, AttributeError):
                pass
        if area == "mqtt" and application_service is not None:
            try:
                mqtt_diagnostics = application_service.mqtt_diagnostics()
            except (ApplicationError, AttributeError):
                pass
        if area in {"general", "network"} and application_service is not None:
            try:
                admin_network = application_service.get_admin_network_info()
            except Exception:
                admin_network = {"hostname": "Not available", "ip_address": None, "interface": None,
                                 "admin_url": None, "status": "unavailable"}
        if area == "backgrounds":
            assets, status_view = [], {"enabled": document["display"]["backgrounds"]["enabled"],
                                       "current_state": None, "current_asset": None,
                                       "available": False, "reason": None}
            if application_service is not None:
                try:
                    assets = application_service.background_assets()
                    status_view = application_service.status().get("backgrounds", status_view)
                except Exception:
                    # The editor is a configuration view. A temporarily
                    # unavailable runtime IPC endpoint must not make its
                    # canonical persisted settings inaccessible.
                    logger.warning("Background runtime status is unavailable")
            return render_template("backgrounds.html", document=document, assets=assets, status=status_view,
                                   error=error, config_path=config.path), status
        current = runtime_state["active"] if runtime_state and runtime_state["ok"] else active_document
        related_area, error_group = error_domain(document, error) if error else (None, None)
        related_page = DOMAINS.get(related_area) if related_area is not None else None
        from robot.iris_colors import IrisColorResolver
        from robot.physical import MEASUREMENT_UNITS
        from robot.mqtt_config import _ENUMS
        discovery_units = {key: sorted({unit, *({'f'} if unit == 'c' else {'pa'} if unit == 'hpa' else {'cm'} if unit == 'm' else set())})
                           for key, unit in MEASUREMENT_UNITS.items()}
        from robot.web.mqtt import new_broker, broker_view
        return render_template("configuration.html", sections=domain_sections(document, area),
                               area=area, page=DOMAINS[area], related_area=related_area,
                               related_page=related_page,
                               error_group=error_group,
                               revision=request.form.get("revision", config.revision(document)),
                               submitted=request.form if request.method == "POST" else None,
                               error=error, config_path=config.path, document=document,
                               active=current, runtime_state=runtime_state,
                               mcp_status=mcp_status,
                               admin_network=admin_network,
                               elevenlabs_credential_configured=any(slot["name"] == "tts.elevenlabs.api_key" and slot["configured"]
                                                                    for slot in web_secrets.slots()),
                               cartesia_credential_configured=any(slot["name"] == "tts.cartesia.api_key" and slot["configured"]
                                                                  for slot in web_secrets.slots()),
                               pending=current is not None and document != current,
                               controller_status=controller_status, controller_ports=controller_ports,
                               controller_messages=controller_messages, controller_filter=controller_filter,
                               mqtt_candidates=mqtt_candidates,
                               expression_model=(expression_model_store.state(
                                   document["expression"]["local"]["model_path"], base_dir=config.path.parent)
                                   if area == "runtime_expression" else None),
                               object_awareness_model=(object_awareness_model_store.state(
                                   document["object_awareness"]["model_path"], base_dir=config.path.parent)
                                   if area == "runtime_vision" else None),
                               discovery_quantities=sorted(set(MEASUREMENT_UNITS) | set(_ENUMS)),
                               discovery_units=discovery_units, discovery_states=_ENUMS,
                               mqtt_diagnostics=mqtt_diagnostics,
                               mqtt_locations=document["physical_context"]["locations"],
                               mqtt_assignment_lookup={(entry["provider_id"], entry["source_key"]): entry["location_id"]
                                                       for entry in document["physical_context"]["source_locations"]},
                               esphome_devices=esphome_devices,
                               esphome_locations=document["physical_context"]["locations"],
                               esphome_assignment_lookup={(entry["provider_id"], entry["source_key"]): entry["location_id"]
                                                           for entry in document["physical_context"]["source_locations"]},
                               esphome_onboarding_device=request.args.get("onboarding_device", ""),
                               esphome_onboarding_location=request.args.get("onboarding_location", ""),
                               esphome_summary=esphome_summary,
                               esphome_mapping_options=esphome_mapping_options,
                               esphome_credential_impacts=esphome_credential_impacts,
                               esphome_proposal=session.get("esphome_proposal"), esphome_test=session.get("esphome_test"),
                               esphome_device_test=session.pop("esphome_device_test", None),
                               esphome_quantities=sorted(MEASUREMENT_UNITS), esphome_units=MEASUREMENT_UNITS,
                               mqtt_new_broker=new_broker(), mqtt_broker_view=broker_view,
                               iris_resolver=IrisColorResolver), status

    @app.post("/controller/diagnostics/clear")
    def clear_controller_diagnostics():
        with auth.lock:
            if not auth.valid(session.get("sid")) or passwords.must_change:
                return redirect(url_for("login"))
            if set(request.form) - {"csrf_token"}:
                abort(400)
            if application_service is None:
                abort(503)
            application_service.clear_controller_recent_messages()
            flash("Controller diagnostic buffer cleared.")
        return redirect(url_for("configuration", area="controller"))

    @app.get("/controller/diagnostics")
    def controller_diagnostics():
        if not auth.valid(session.get("sid")) or passwords.must_change:
            return jsonify({"error": {"code": "unauthorized", "message": "Authentication required."}}), 401
        if application_service is None:
            return jsonify({"error": {"code": "service_unavailable", "message": "Controller diagnostics are unavailable."}}), 503
        try:
            messages = application_service.controller_recent_messages()
            status_view = application_service.controller_status()
        except ApplicationError as exc:
            return jsonify(exc.document()), exc.status
        return jsonify({"status": status_view, "messages": messages})

    @app.post("/admin-access/show")
    def show_admin_access():
        if application_service is None:
            abort(503)
        try:
            application_service.show_admin_access_overlay()
        except ApplicationError as exc:
            flash(exc.message)
        else:
            flash("Admin access QR is shown on PHOS.")
        return redirect(url_for("configuration", area="general"))

    @app.route("/system", methods=["GET"])
    def system():
        state = lifecycle.execute("status") if lifecycle is not None else {
            "ok": False, "error": "Runtime lifecycle service is unavailable in this standalone administration instance."}
        return render_template("system.html", state=state, error=None), 200 if state["ok"] else 503

    @app.post("/system/reload")
    def reload_configuration():
        with auth.lock:
            if not auth.valid(session.get("sid")) or passwords.must_change:
                return redirect(url_for("login"))
            if set(request.form) - {"csrf_token"}:
                abort(400)
            if lifecycle is None:
                return render_template("error.html", error="Runtime lifecycle service is unavailable."), 503
            result = lifecycle.execute("reload")
            if not result["ok"]:
                return render_template("error.html", error=result["error"]), 400
            return render_template("system.html", state=result, reloaded=True, error=None)

    @app.route("/system/restart", methods=["GET", "POST"])
    def restart_phos():
        with auth.lock:
            if not auth.valid(session.get("sid")) or passwords.must_change:
                return redirect(url_for("login"))
            if lifecycle is None:
                return render_template("error.html", error="Runtime lifecycle service is unavailable."), 503
            if request.method == "GET":
                state = lifecycle.execute("status")
                if not state["ok"]:
                    return render_template("error.html", error=state["error"]), 400
                if not state["restart_supported"]:
                    return render_template("error.html", error="Restart PHOS requires the documented user systemd service."), 409
                session["restart_confirmation"] = secrets.token_urlsafe(32)
                return render_template("restart.html", error=None)
            token = session.pop("restart_confirmation", None)
            if (set(request.form) - {"csrf_token", "confirmation", "confirm"}
                    or not token or request.form.get("confirmation") != token
                    or request.form.get("confirm") != "restart"):
                return render_template("error.html", error="Open Restart PHOS and explicitly confirm the restart."), 400
            result = lifecycle.execute("restart")
            if not result["ok"]:
                return render_template("error.html", error=result["error"]), 400
            return render_template("restart.html", requested=True, error=None), 202

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        # Framework-generated reasons contain no submitted credentials/tokens.
        app.logger.warning("Administration CSRF rejection: %s", error.description)
        message = ("Login or form session expired or could not be verified. "
                   "Reload the page, allow cookies for this address, and try again.")
        if wants_json_response():
            return jsonify({"error": {"code": "csrf_failed", "message": message, "details": {}}}), 400
        return render_template("error.html", error=message), 400

    @app.errorhandler(400)
    @app.errorhandler(413)
    def bad_request(error):
        if wants_json_response():
            return jsonify({"error": {"code": "bad_request", "message": "Request rejected. Reload the page and try again.", "details": {}}}), error.code
        return render_template("error.html", error="Request rejected. Reload the page and try again."), error.code

    return app
