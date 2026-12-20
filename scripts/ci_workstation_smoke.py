"""Exercise the installed PHOS wheel without importing from the checkout.

CI pre-provisions the observer through PHOS's existing credential services so
the production interactive-terminal issuance policy is not bypassed.
"""
from __future__ import annotations

import asyncio
from contextlib import nullcontext
import hashlib
import json
import os
from pathlib import Path
import re
import platform
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from zipfile import ZipFile
from email.parser import BytesParser
import traceback
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener
import http.cookiejar


class PipxUpgradeError(RuntimeError):
    """Safe diagnostic from pipx, which does not launch PHOS or handle its token."""


def redact_pip_diagnostics(value: str) -> str:
    value = re.sub(r"(?i)bearer\s+\S+", "Bearer [REDACTED]", value)
    value = re.sub(r"(https?://)[^/@\s]+:[^/@\s]+@", r"\1[REDACTED]@", value)
    return value[-2000:]


def canonical_machine(value: str) -> str:
    value = value.lower()
    return {"amd64": "x86_64", "x64": "x86_64", "arm64": "aarch64"}.get(value, value)


class OutputDrain:
    """Consume child output continuously without writing it into CI logs."""

    def __init__(self, process: subprocess.Popen[bytes], token: str):
        self.process = process
        self.token = token.encode("ascii")
        self.token_seen = False
        self._tail = b""
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        assert self.process.stdout is not None
        while chunk := self.process.stdout.read1(4096):
            contents = self._tail + chunk
            self.token_seen = self.token_seen or self.token in contents
            self._tail = contents[-max(len(self.token) - 1, 0):]

    def join(self) -> None:
        self._thread.join(timeout=3)


class HiddenFields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "input" and values.get("type") == "hidden" and values.get("name"):
            self.values[values["name"]] = values.get("value", "")


def create_config(root: Path):
    from robot.config import RuntimeConfig
    from robot.launcher import initialize_user_config
    from robot.secrets import SecretsService
    from robot.services import AgentCredentialService

    config_path = root / "path with spaces" / "PHOS café" / "phos.yaml"
    config, created = initialize_user_config(config_path)
    assert created
    original_config = config_path.read_bytes()
    loaded, created_again = initialize_user_config(config_path)
    assert not created_again and config_path.read_bytes() == original_config
    assert loaded.display_backend == "auto"
    assert not loaded.simulation_enabled
    assert not loaded.expression_enabled
    from robot.vision.model_store import MODEL_RELATIVE_PATH
    assert loaded.resolve_path(loaded.expression_model_path) == config_path.parent / MODEL_RELATIVE_PATH
    assert not (config_path.parent / MODEL_RELATIVE_PATH).exists()
    assert loaded.mcp_enabled and loaded.mcp_host in {"127.0.0.1", "localhost"}
    assert loaded.web_enabled and loaded.web_host in {"127.0.0.1", "::1"}
    catalog_path = loaded.resolve_path(loaded.appearance_catalog_file)
    assert catalog_path == config_path.parent / "skins.yaml"
    from robot.ui.skins import SkinRepository
    skin_ids = {skin.id for skin in SkinRepository(
        config_path, catalog_file=catalog_path).list()}
    assert {"phos-default", "minimal", "ambient"} <= skin_ids
    assert all(not sensor["enabled"] for sensor in loaded.to_dict()["sensors"].values())
    assert not loaded.hardware_controller_enabled
    assert not loaded.mqtt_enabled and not loaded.esphome_enabled

    with socket.socket() as probe:
        probe.bind((loaded.mcp_host, 0))
        port = probe.getsockname()[1]
    document = loaded.to_dict()
    document["mcp"]["port"] = port
    with socket.socket() as probe:
        probe.bind((loaded.web_host, 0))
        web_port = probe.getsockname()[1]
    document["web"]["port"] = web_port
    config = RuntimeConfig.from_dict(document, base_dir=config_path.parent)
    config.save(config_path)
    original_config = config_path.read_bytes()

    secret_store = SecretsService(config_path.parent / ".phos-secrets")
    credential_service = AgentCredentialService(config.agent_registry, secret_store)
    issued = credential_service.create("local-observer")
    from robot.launcher import CredentialDeliveryError, display_first_run_credential

    class InterruptedTerminal:
        @staticmethod
        def isatty():
            return True

        @staticmethod
        def write(_message):
            raise OSError("simulated terminal disconnect")

    try:
        display_first_run_credential(issued, config, config_path, InterruptedTerminal())
    except CredentialDeliveryError:
        pass
    else:
        raise AssertionError("interrupted terminal delivery unexpectedly succeeded")
    assert not credential_service.status("local-observer").active
    issued = credential_service.create("local-observer")
    token = issued.token
    assert issued.status.active
    assert token.encode("ascii") not in config_path.read_bytes()
    assert token.encode("ascii") not in secret_store.store_path.read_bytes()
    secret_before = secret_store.store_path.read_bytes()
    key_before = secret_store.key_path.read_bytes()
    if os.name == "posix":
        assert config_path.parent.stat().st_mode & 0o777 == 0o700
        assert secret_store.directory.stat().st_mode & 0o777 == 0o700
        assert secret_store.key_path.stat().st_mode & 0o777 == 0o600
        assert secret_store.store_path.stat().st_mode & 0o777 == 0o600
    else:
        # Windows does not honor POSIX chmod bits; inspect ACL inheritance at
        # the actual per-user profile storage boundary without logging ACEs.
        for path in (config_path.parent, secret_store.directory,
                     secret_store.key_path, secret_store.store_path):
            acl = subprocess.run(["icacls", str(path)], capture_output=True, text=True)
            assert acl.returncode == 0
    return config_path, config, token, original_config, secret_before, key_before


def verify_redirected_first_start(executable: str, root: Path) -> None:
    config_path = root / "redirected first run" / "PHOS café" / "phos.yaml"
    environment = dict(os.environ)
    environment.pop("PHOS_CONFIG", None)
    environment.pop("PYTHONPATH", None)
    result = subprocess.run(
        [executable, "start", "--config", str(config_path)],
        cwd=root,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=15,
    )
    assert result.returncode == 2
    assert not config_path.exists()
    assert not (config_path.parent / ".phos-secrets").exists()
    assert b"Bearer token:" not in result.stdout


def start_runtime(executable: str, config_path: Path, token: str, cwd: Path):
    environment = dict(os.environ)
    environment.pop("PHOS_CONFIG", None)
    environment.pop("PYTHONPATH", None)
    binary_dir = str(Path(executable).parent)
    environment["PATH"] = binary_dir + os.pathsep + environment.get("PATH", "")
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    process = subprocess.Popen(
        [executable, "start", "--config", str(config_path)],
        cwd=cwd,
        env=environment,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        **kwargs,
    )
    output = OutputDrain(process, token)
    return process, output


async def interact(url: str, token: str) -> float:
    from mcp.client import Client
    from mcp.client.streamable_http import httpx2 as httpx, streamable_http_client

    http = httpx.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    client = Client(streamable_http_client(url, http_client=http), cache=None)
    try:
        async with client:
            started = time.monotonic()
            status = await asyncio.wait_for(client.call_tool("phos_get_status", {}), 20)
            assert not status.is_error
            context_result = await asyncio.wait_for(
                client.call_tool("phos_get_physical_context", {}), 20)
            assert not context_result.is_error
            context = json.loads(context_result.content[0].text)
            assert context["external_observations"] == []
            for name, measurement in (
                ("environment", "temperature_c"),
                ("air_quality", "eco2_ppm"),
                ("motion", "motion_state"),
            ):
                assert context[name]["available"] is False
                assert context[name][measurement] is None
            denied = await asyncio.wait_for(
                client.call_tool("phos_set_expression", {"expression": "curious"}), 20)
            assert denied.is_error
            return time.monotonic() - started
    finally:
        await http.aclose()


async def wait_ready(process: subprocess.Popen[bytes], host: str, port: int) -> None:
    deadline = time.monotonic() + 40
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("PHOS exited before MCP readiness")
        try:
            with socket.create_connection((host, port), timeout=.2):
                return
        except OSError:
            await asyncio.sleep(.1)
    raise TimeoutError("PHOS MCP listener did not become ready")


def _request(opener, url, *, data=None):
    request = Request(url, data=data, headers={"Accept": "text/html,application/json"})
    try:
        with opener.open(request, timeout=10) as response:
            return response.status, response.read(), response.geturl()
    except HTTPError as error:
        return error.code, error.read(), error.geturl()


def _csrf(opener, url):
    status, body, _ = _request(opener, url)
    assert status == 200
    parser = HiddenFields()
    parser.feed(body.decode("utf-8"))
    assert "csrf_token" in parser.values
    return parser.values["csrf_token"]


def post_camera_preview(opener, base_url: str, config, *, enabled: bool, position: str):
    url = base_url + "/configuration/runtime/camera-preview"
    status, page, _ = _request(opener, url)
    assert status == 200
    parser = HiddenFields()
    parser.feed(page.decode("utf-8"))
    vision = config.to_dict()["vision"]["camera_preview"]
    values = {
        "area": "runtime_camera_preview",
        "csrf_token": parser.values["csrf_token"],
        "revision": parser.values["revision"],
        "vision.camera_preview.enabled": "on" if enabled else "",
        "vision.camera_preview.position": position,
        "vision.camera_preview.scale": str(vision["scale"]),
        "vision.camera_preview.max_fps": str(vision["max_fps"]),
        "vision.camera_preview.show_face_box": "on" if vision["show_face_box"] else "",
        "vision.camera_preview.show_expression": "on" if vision["show_expression"] else "",
        "vision.camera_preview.show_confidence": "on" if vision["show_confidence"] else "",
    }
    return _request(opener, url, data=urlencode(values).encode())


def verify_camera_preview_failure(opener, base_url: str, config_path: Path, config, token: str) -> None:
    from robot.config import RuntimeConfig

    vision = config.to_dict()["vision"]["camera_preview"]
    status, body, _ = post_camera_preview(
        opener, base_url, config, enabled=True, position=vision["position"])
    assert status == 503
    assert b"Camera Preview could not be activated" in body
    assert not RuntimeConfig.from_file(config_path).camera_preview_enabled
    assert RuntimeConfig.from_file(config_path).camera_preview_position == vision["position"]
    assert _request(opener, base_url + "/api/v1/status")[0] == 200
    asyncio.run(interact(f"http://{config.mcp_host}:{config.mcp_port}{config.mcp_path}", token))


def verify_web_bootstrap_and_rest(base_url: str, config_path: Path, config, token: str):
    opener = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    login_url = base_url + "/login"
    password_url = base_url + "/password"
    assert _request(opener, base_url + "/api/v1/status")[0] == 401
    status, _, final_url = _request(opener, base_url + "/")
    assert status == 200 and final_url.endswith("/login")
    status, _, final_url = _request(opener, login_url, data=urlencode({
        "csrf_token": _csrf(opener, login_url), "password": "phos"
    }).encode())
    assert status == 200 and final_url.endswith("/password")
    assert _request(opener, base_url + "/api/v1/status")[0] == 403
    assert _request(opener, base_url + "/")[2].endswith("/password")

    # This test-only value is never printed or written into PHOS configuration.
    replacement = "ci-only secure administrator phrase 2026"
    status, _, final_url = _request(opener, password_url, data=urlencode({
        "csrf_token": _csrf(opener, password_url), "current": "phos",
        "new": replacement, "confirmation": replacement,
    }).encode())
    assert status == 200 and final_url.endswith("/login")
    old_status, _, _ = _request(opener, login_url, data=urlencode({
        "csrf_token": _csrf(opener, login_url), "password": "phos"
    }).encode())
    assert old_status == 401
    status, _, final_url = _request(opener, login_url, data=urlencode({
        "csrf_token": _csrf(opener, login_url), "password": replacement
    }).encode())
    assert status == 200 and final_url.endswith("/")
    status, body, _ = _request(opener, base_url + "/api/v1/status")
    assert status == 200 and json.loads(body)
    status, body, _ = _request(opener, base_url + "/api/v1/config")
    assert status == 200 and json.loads(body)
    status, expression_page, _ = _request(opener, base_url + "/configuration/runtime/expression")
    assert status == 200
    assert b"OpenCV Zoo MobileFaceNet facial expression model" in expression_page
    assert b"Download verified model" in expression_page
    assert b"never enables the camera or recognition" in expression_page
    status, vision_page, _ = _request(opener, base_url + "/configuration/runtime/vision")
    assert status == 200
    assert b"OpenCV Zoo NanoDet-m-plus-1.5x_416 object detection model" in vision_page
    assert b"Download verified model" in vision_page
    assert b"does not enable Object Awareness or camera capture" in vision_page
    # The new managed action is an authenticated, CSRF-protected POST.
    rejected_status, _, _ = _request(opener, base_url + "/configuration/runtime/vision/object-model",
                                     data=b"")
    assert rejected_status == 400
    status, body, _ = _request(opener, base_url + "/openapi.json")
    assert status == 200
    openapi_document = json.loads(body)
    assert openapi_document["openapi"].startswith("3.1.")
    from robot.web.openapi import load_spec, validate
    assert openapi_document == validate() == load_spec()
    status, body, _ = _request(opener, base_url + "/docs")
    assert status == 200
    docs_html = body.decode("utf-8")
    for asset in ("/static/swagger-ui/swagger-ui.css",
                  "/static/swagger-ui/swagger-ui-bundle.js",
                  "/static/swagger-ui/swagger-init.js"):
        assert asset in docs_html
        asset_status, asset_body, _ = _request(opener, base_url + asset)
        assert asset_status == 200 and asset_body
    init_status, init_body, _ = _request(opener, base_url + "/static/swagger-ui/swagger-init.js")
    assert init_status == 200 and b'url: "/openapi.json"' in init_body
    status, body, _ = _request(opener, base_url + "/")
    assert status == 200 and b"PHOS" in body
    status, body, _ = _request(opener, base_url + "/static/admin.css")
    assert status == 200 and b"" != body
    verify_camera_preview_failure(opener, base_url, config_path, config, token)
    return replacement


def verify_web_restart_and_rest(base_url: str, replacement: str):
    opener = build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))
    login_url = base_url + "/login"
    old_status, _, _ = _request(opener, login_url, data=urlencode({
        "csrf_token": _csrf(opener, login_url), "password": "phos"
    }).encode())
    assert old_status == 401
    status, _, final_url = _request(opener, login_url, data=urlencode({
        "csrf_token": _csrf(opener, login_url), "password": replacement
    }).encode())
    assert status == 200 and final_url.endswith("/")
    assert _request(opener, base_url + "/api/v1/status")[0] == 200
    assert _request(opener, base_url + "/api/v1/config")[0] == 200
    assert _request(opener, base_url + "/static/admin.css")[0] == 200


def verify_bootstrap_bind_guard(root: Path):
    from robot.config import ConfigRepository, RuntimeConfig
    from robot.launcher import initialize_user_config
    from robot.web.auth import PasswordStore
    from robot.web.server import WebServer

    path = root / "bootstrap bind guard" / "PHOS café" / "phos.yaml"
    config, _ = initialize_user_config(path)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    document = config.to_dict()
    document["web"].update(enabled=True, host="0.0.0.0", port=port)
    config = RuntimeConfig.from_dict(document, base_dir=path.parent)
    config.save(path)
    worker = WebServer(ConfigRepository(path), config)
    try:
        worker.__enter__()
    except RuntimeError as error:
        if "default administrator password" not in str(error):
            raise AssertionError(
                f"bootstrap network bind was rejected for an unexpected reason ({type(error).__name__})"
            ) from None
    else:
        worker.__exit__(None, None, None)
        raise AssertionError("Web Admin started on a network interface with the bootstrap password")
    passwords = PasswordStore(path.parent / ".phos-admin")
    assert passwords.must_change and passwords.verify("phos")
    with socket.socket() as sock:
        sock.bind(("0.0.0.0", port))


def stop_runtime(process: subprocess.Popen[bytes], output: OutputDrain, host: str, port: int,
                 web_host: str, web_port: int) -> None:
    if os.name == "nt":
        process.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        process.send_signal(signal.SIGINT)
    try:
        code = process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        output.join()
        raise TimeoutError("PHOS did not stop after the platform interrupt") from None
    output.join()
    if code != 0:
        print(f"PHOS shutdown process exit code: {code}", file=sys.stderr)
    assert code == 0, f"PHOS exited with unexpected shutdown status {code}"
    assert not output.token_seen, "PHOS wrote the bearer credential to process output"
    for service_host, service_port, name in ((host, port, "MCP"), (web_host, web_port, "Web/REST")):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                with socket.create_connection((service_host, service_port), timeout=.1):
                    pass
            except OSError:
                break
            time.sleep(.1)
        else:
            raise AssertionError(f"PHOS {name} port remained open after shutdown")


def main() -> None:
    expected = os.environ["PHOS_CI_EXPECTED_MACHINE"]
    actual = canonical_machine(platform.machine())
    assert actual == expected, f"runner architecture mismatch: expected {expected}, got {actual}"
    import robot
    from robot.launcher import default_user_config_path

    home = Path.home()
    if os.name == "nt":
        expected_config = Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming") / "PHOS" / "phos.yaml"
    elif sys.platform == "darwin":
        expected_config = home / "Library" / "Application Support" / "PHOS" / "phos.yaml"
    else:
        xdg = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config")).expanduser()
        if not xdg.is_absolute():
            xdg = home / ".config"
        expected_config = xdg / "phos" / "phos.yaml"
    assert default_user_config_path() == expected_config

    package_path = Path(robot.__file__).resolve()
    checkout = Path(os.environ["GITHUB_WORKSPACE"]).resolve()
    assert not package_path.is_relative_to(checkout), "runtime imported from the source checkout"
    entry_name = "phos.exe" if os.name == "nt" else "phos"
    entry = Path(os.environ["PHOS_CI_ENTRYPOINT"]) if os.environ.get("PHOS_CI_ENTRYPOINT") else (
        Path(sys.executable).absolute().parent / entry_name)
    executable = str(entry) if entry.is_file() else shutil.which("phos")
    assert executable is not None, "installed phos entry point not found"
    help_result = subprocess.run([executable, "start", "--help"], capture_output=True, text=True)
    assert help_result.returncode == 0

    temporary_parent = None
    if os.name == "nt":
        temporary_parent = Path(os.environ["APPDATA"])
        assert temporary_parent.is_dir()
    persistent_root = Path(os.environ["PHOS_CI_PERSIST_ROOT"]).resolve() if os.environ.get("PHOS_CI_PERSIST_ROOT") else None
    if persistent_root is not None:
        persistent_root.mkdir(parents=True, exist_ok=True)
        temporary_directory = nullcontext(str(persistent_root))
    else:
        temporary_directory = tempfile.TemporaryDirectory(prefix="PHOS workstation café ", dir=temporary_parent)

    with temporary_directory as directory:
        root = Path(directory)
        verify_redirected_first_start(executable, root)
        verify_bootstrap_bind_guard(root)
        config_path, config, token, original_config, secret_before, key_before = create_config(root)
        catalog_path = config.resolve_path(config.appearance_catalog_file)
        assert catalog_path is not None and catalog_path.is_file()
        catalog_before = catalog_path.read_bytes()
        host, port = config.mcp_host, config.mcp_port
        web_host, web_port = config.web_host, config.web_port
        web_base = f"http://{web_host}:{web_port}"
        first_start = time.monotonic()
        process, output = start_runtime(executable, config_path, token, root)
        try:
            asyncio.run(wait_ready(process, host, port))
            first_ready = time.monotonic() - first_start
            first_context = asyncio.run(interact(f"http://{host}:{port}{config.mcp_path}", token))
            admin_password = verify_web_bootstrap_and_rest(web_base, config_path, config, token)
            first_total = time.monotonic() - first_start
            stop_runtime(process, output, host, port, web_host, web_port)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

        assert config_path.read_bytes() == original_config
        assert catalog_path.read_bytes() == catalog_before
        secret_dir = config_path.parent / ".phos-secrets"
        admin_path = config_path.parent / ".phos-admin" / "password.json"
        admin_before = admin_path.read_bytes()
        assert (secret_dir / "secrets.enc").read_bytes() == secret_before
        assert (secret_dir / "secret.key").read_bytes() == key_before

        pipx = os.environ.get("PHOS_CI_PIPX")
        if pipx:
            upgrade_wheel = Path(os.environ["PHOS_CI_UPGRADE_WHEEL"])
            wheelhouse = Path(os.environ["PHOS_CI_PIPX_WHEELHOUSE"])
            shutil.copy2(upgrade_wheel, wheelhouse / upgrade_wheel.name)
            with ZipFile(upgrade_wheel) as archive:
                metadata_file = next(name for name in archive.namelist() if name.endswith(".dist-info/METADATA"))
                expected_version = BytesParser().parsebytes(archive.read(metadata_file))["Version"]
            upgrade = subprocess.run(
                [
                    pipx,
                    "upgrade",
                    "--skip-maintenance",
                    "--backend",
                    "pip",
                    "--python",
                    os.environ["PHOS_CI_PYTHON"],
                    "phos-robot",
                ],
                capture_output=True,
                text=True,
                timeout=120,
                env={
                    **os.environ,
                    "PIP_NO_INDEX": "1",
                    "PIP_FIND_LINKS": str(wheelhouse),
                },
            )
            if upgrade.returncode != 0:
                output = "\n".join(part for part in (upgrade.stdout, upgrade.stderr) if part)
                raise PipxUpgradeError(
                    f"pipx upgrade exited with status {upgrade.returncode}: "
                    f"{redact_pip_diagnostics(output)}"
                )
            installed = subprocess.run(
                [pipx, "runpip", "phos-robot", "show", "phos-robot"],
                capture_output=True,
                text=True,
                timeout=30,
            )
            if installed.returncode != 0 or f"Version: {expected_version}" not in installed.stdout:
                raise RuntimeError("pipx did not install the expected upgraded PHOS version")
            assert config_path.read_bytes() == original_config
            assert catalog_path.read_bytes() == catalog_before
            assert (secret_dir / "secrets.enc").read_bytes() == secret_before
            assert (secret_dir / "secret.key").read_bytes() == key_before
            assert admin_path.read_bytes() == admin_before

        restart_start = time.monotonic()
        process, output = start_runtime(executable, config_path, token, root)
        try:
            asyncio.run(wait_ready(process, host, port))
            restart_ready = time.monotonic() - restart_start
            asyncio.run(interact(f"http://{host}:{port}{config.mcp_path}", token))
            verify_web_restart_and_rest(web_base, admin_password)
            stop_runtime(process, output, host, port, web_host, web_port)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        assert config_path.read_bytes() == original_config
        assert catalog_path.read_bytes() == catalog_before
        assert (secret_dir / "secrets.enc").read_bytes() == secret_before
        assert (secret_dir / "secret.key").read_bytes() == key_before
        assert admin_path.read_bytes() == admin_before
        assert not output.token_seen

        if persistent_root is not None:
            tracked_files = {
                "config": config_path,
                "skin_catalog": catalog_path,
                "secrets": secret_dir / "secrets.enc",
                "key": secret_dir / "secret.key",
                "admin": admin_path,
            }
            (persistent_root / "ci-persistence.json").write_text(
                json.dumps({
                    key: {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
                    for key, path in tracked_files.items()
                }),
                encoding="utf-8",
            )

    print(
        f"workstation wheel smoke passed: {expected}; "
        f"first_start_ready_s={first_ready:.2f}; "
        f"start_to_authenticated_context_s={first_total:.2f}; "
        f"status_context_authorization_s={first_context:.2f}; "
        f"restart_ready_s={restart_ready:.2f}"
    )


if __name__ == "__main__":
    try:
        main()
    except BaseException as error:
        # Do not echo subprocess output or exception text into CI logs.
        print(f"workstation smoke failed: {type(error).__name__}", file=sys.stderr)
        if isinstance(error, PipxUpgradeError):
            print(str(error), file=sys.stderr)
        # A traceback identifies the failing assertion without serializing its
        # value. This keeps credential-bearing assertion messages out of logs.
        traceback.print_tb(error.__traceback__, file=sys.stderr)
        raise SystemExit(1) from None
