# PHOS Cross-Platform Installation and Distribution Assessment

**Status:** Assessment complete; ADR-032 was subsequently approved by the maintainer. The P0.1 implementation and verification followup is recorded in [`p0.1-headless-runtime.md`](p0.1-headless-runtime.md).  
**Scope:** Runtime execution and distribution only. The existing deterministic simulation and Cookbook/Agents SDK workflows are protected and unchanged.  
**Evidence date:** 2026-12-10.  
**Repository state:** clean before this report was added; source version 1.10.0.

## Recommendation

Adopt **native Python as the reference installation** for ordinary computers and physical-I/O deployments. Treat a general Linux container as a secondary option for headless/server/CI use only if there is demonstrated demand; the current simulation Compose profile and all Cookbook examples remain separate and unchanged. Use one wheel/source distribution with platform-specific optional extras; do not maintain OS-specific PHOS codebases or build native installers now. This is native-first distribution with a possible hybrid deployment model, rather than a requirement to build both channels in the first release.

At assessment time, the missing non-simulation headless display mode was a blocker. The accepted P0.1 followup since removed that blocker: display auto-selection is independent of simulation, and the Cookbook preparation workflow explicitly selects memory for its deterministic headless use. This report's platform evidence and other limitations remain historical; current implementation and test results are recorded in [`p0.1-headless-runtime.md`](p0.1-headless-runtime.md). Real bearer credentials are still required before advertising a network-reachable MCP service; the default config's compatibility behavior is not a substitute for an authenticated first-run flow.

For maintainers and early adopters, the best immediate distribution is a checkout plus a standard venv and the existing Python module entry point. Once platform CI and the headless path exist, publish the same package as a wheel/source distribution and document `pipx` only if a stable user-facing command is added. Do not invent a CLI for this assessment. Docker may become a secondary deployment option; the current Docker image is specifically simulation-only and is not evidence that a non-simulated Docker runtime exists.

The proposed first-run target is still “Install PHOS → Start PHOS → Connect an AI agent.” It is not demonstrated as a five-minute experience. A configuration copy/edit and the administrator/agent credential bootstrap currently make the flow longer than a simple package install.

## Discovery and evidence

Inspected the repository instructions, `docs/decisions.md`, architecture and development guides, current-state and hardware records, installation docs and scripts, package metadata, runtime composition, providers, MCP/Web adapters, configuration and secrets code, simulation Docker files, CI, and prior installation/hardware audit records. In particular, the prior protected baseline is retained in `docs-audit/step-11-hardware-and-subsystems.md`; installation findings are in `docs-audit/step-05b-installation-reliability.md` and `docs-audit/step-06-quick-start-and-installation.md`. Those records distinguish source/test evidence from physical evidence and are reused here rather than repeated as new hardware acceptance.

The strategic product positioning is present in `docs/strategy/mcp-differentiation.md` and the repository's product/architecture documents. The container files (`Dockerfile.simulation`, `docker-compose.yml`, `docker/simulation-entrypoint.sh`) implement only the pre-existing deterministic simulation profile. `docs/headless-simulation.md`, README instructions and OpenAI integration docs describe that protected workflow. No general-purpose runtime image or published image workflow is present.

### Reproducible checks performed

- Host: macOS 15.8.3, Intel x86_64, Python 3.11.6; Tkinter imports. This verifies only this host and interpreter.
- In `/tmp/phos-cross-platform-assessment-venv`, `pip install -e '.[mcp]'` succeeded, resolving a macOS x86_64 wheel for PyYAML and universal2 cryptography plus pure-Python MCP dependencies. It took roughly 17 seconds from the command/session observations with package-index access and warm package caches; this is not a clean-OS measurement or a reproducible installation benchmark.
- `RuntimeConfig.from_file()` accepted an isolated `/tmp` copy of canonical YAML with MCP enabled, simulation disabled, Web Admin disabled, and default physical providers disabled. The original configuration was not modified.
- Starting `python -m robot.main --config /tmp/phos-cross-platform-runtime.yaml` began runtime startup and logged PHOS 1.10.0, Core services and MCP composition, then exited with status 134 before readiness in this non-graphical session. No MCP interaction was completed. Source inspection identifies the mandatory Tk display selection as the current headless blocker; the exact abort point was not independently isolated.
- Docker CLI reports version 20.10.12, but `docker info` crashes in the local CLI's Go template before returning daemon information. Container build/run is therefore unverified. No Docker installation repair was attempted.
- No Windows, Linux x86_64, Linux ARM64, Apple Silicon, WSL2, Raspberry Pi, webcam, microphone, audio output, serial hardware, or container engine was available for direct testing. No new tests were added or run. Existing protected baseline results remain the sources cited above.

## Current minimum runtime and dependency audit

### Meaningful no-hardware runtime

The minimum useful no-hardware deployment is PHOS Core + canonical configuration loading/validation + the existing application service + MCP Streamable HTTP + its existing authorization boundary. It can expose status, expression/visual state, capability availability, and physical context with source observations reported unavailable when there are no providers. Absence of sensors must not be encoded as zero or as simulated data. Existing provider composition registers native and optional external providers separately; simulation is gated by `simulation.enabled` and is not necessary to build the service model.

The current practical dependency set for this profile is `.[mcp]`, not just package base requirements. Base dependencies are PyYAML and cryptography. MCP is a separate extra and requires Python 3.11 per its environment marker. The package metadata currently requires Python >=3.10, but CI and the documented full Pi install use 3.11. Compatibility with every declared Python version is not established.

Optional features should stay optional:

| Capability | Current dependency/group or system requirement | Portability finding |
|---|---|---|
| Core config, state and services | PyYAML, cryptography | Cross-platform Python packages; MCP is not part of base. |
| MCP HTTP transport | `mcp` extra; Python >=3.11 | Software path works in CI on Ubuntu/Python 3.11; only this macOS Intel install was additionally resolved here. |
| Web Admin and REST adapter | `web` extra: Flask, Flask-WTF, Werkzeug, Waitress, qrcode | Python dependencies are ordinary wheels; host binding, state paths and service supervision remain OS deployment concerns. Web is disabled in canonical config. |
| Serial controller | `hardware-controller` extra (`pyserial`) | Potentially portable over USB serial; device names, permissions and device access differ. Physical controller path is not a workstation support claim. |
| MQTT / ESPHome | `mqtt`, `esphome` extras | Network clients are portable in principle; broker discovery/firewalls/TLS/certificates and real devices are unverified cross-platform. |
| Local Pi sensors / LEDs | `imu`, `environmental`, `bmp280`, `bme280`, `led-ring`; Linux/Pi bus libraries | Raspberry Pi/Linux-specific capabilities. `rpi-ws281x` and I2C must not be in workstation default dependencies. |
| Camera and face tracking | `vision` contains Picamera2; Raspberry Pi OS supplies OpenCV via apt | Strong Pi OS coupling. Picamera2/libcamera and camera stack are not generic Windows/macOS dependencies. Camera remains opt-in. |
| Voice and speech | `voice` includes provider SDKs/Vosk/Piper; installer separately installs `python3-pyaudio` | Native audio libraries/device selection vary by OS; PyAudio is not declared in the `voice` extra even though the Pi installer supplies it. Do not claim portable capture/playback until this is reconciled and tested. |
| Eyes/display | Tkinter in Python runtime, and OS Tk packages as needed | Renderer code is Tk-based. Tk can be available cross-platform but requires a GUI session; no supported no-display runtime selection exists for ordinary non-simulation startup. |
| AWS expression provider | `aws` (`boto3`) | Portable client package; credentials remain external and cloud operation requires user configuration/network. |

The aggregate `all` extra recursively installs every optional family and is intentionally not a sensible workstation minimum: it includes Pi LEDs, vision, voice, cloud, sensors and transports. Do not use it as the recommended ordinary-computer install. The current Raspberry Pi installer is a Debian-family, `apt-get`, ARM-only script, installs system packages with sudo, creates a system-site-packages venv, installs `.[all]`, downloads/verifies a model, and runs an extensive hardware-oriented smoke check. It should remain the Pi path; it is not a cross-platform installer.

### Operating-system assumptions and state

- The Python package has no public console-script entry point. The current source/module command is `python -m robot.main --config ...`; installed package data includes `config/phos.yaml` through setuptools `data-files`. There is no package index/release workflow for ordinary workstation consumers in this checkout. The older Step 05B/06 installation reports quote Python >=3.9; current `pyproject.toml` says >=3.10, so this report uses the current checkout and flags the older audit as historical.
- Configuration is one canonical YAML file. There is no `phos init` command and no automatic per-user config migration. A user must obtain a complete canonical file, choose its path and edit it. Relative paths resolve against the config directory.
- MCP is enabled on loopback by the canonical config and uses bearer mode, but current first-time identity/credential compatibility semantics mean that a new install still needs an explicit credential/bootstrap workflow before remote use. The Web Admin is opt-in and uses a documented fixed bootstrap credential that must be changed on first login. The fixed bootstrap value and browser/admin setup are onboarding friction and must be treated carefully; the credential itself is deliberately not repeated here.
- Runtime-only MCP needs `.[mcp]`; the documented self-service route to create an agent bearer is Web Admin, so a first-time user currently needs `.[mcp,web]` plus Web Admin enabled during provisioning (or an operator-created credential through existing services). No standalone secure credential bootstrap command is documented. Thus `.[mcp]` is the minimum runtime dependency set, while `.[mcp,web]` is the practical self-service onboarding set.
- Secrets live separately in `.phos-secrets` adjacent to the runtime config path, with a Fernet-encrypted store and key in a mode-0700 directory and mode-0600 files where the OS honors POSIX modes. The encryption key is stored beside the ciphertext, so this provides local file protection and tamper detection, not protection against an account/process that can read the directory. Windows ACL behavior and backup/restore have not been verified. Do not place secrets in YAML or container image layers.
- Logging config is path-based. Runtime code uses signal handling with a Windows fallback for event loops that reject signal handlers; lifecycle and service management are not a cross-platform system service installer.
- REST routes are part of optional Web Admin, not an independent core service. Future adapters should continue to use existing app services and authorization.

## Strategy assessments

### A — Docker-first

Docker is useful for reproducible headless service deployment, CI and isolated server use. It can provide a consistent Linux userspace and persistent named volumes for config/secrets. It cannot provide universal access to host devices. On native Linux, explicit `--device` mappings, supplementary groups and narrowly scoped permissions can expose serial/video/audio devices; GPIO/I2C/SPI access is host/kernel specific and often requires privileged or specially configured containers. Those grants increase risk. A non-root user and loopback port binding can reduce exposure but do not solve the device model.

Docker Desktop on Windows and macOS runs Linux containers in a managed VM. The port-forwarded MCP/Web endpoints work in common configurations, but camera, microphone, audio output, GPIO, USB serial and host network discovery are limited or require special forwarding/permissions. Apple Silicon will run ARM64 images natively if published; x86 images may use emulation. Native Windows containers are a different target and are not represented by the checked-in Python Linux image. Container startup/upgrade/storage are easy for developers who already have Docker, but installing Docker Desktop is a substantial prerequisite for a first-time user. Images duplicate the Python runtime and dependencies and generally consume more disk/RAM than a venv; exact PHOS image size/start time is unmeasured because no general image exists.

Docker also does not confer security automatically: bind mounts expose host files, published ports can widen trust boundaries, secrets in environment/compose diagnostics may leak, and device flags can grant broad access. Uninstall must remove the container and named volumes separately if the user intends to retain or erase configuration.

**Finding:** not a suitable primary reference for PHOS's physical-I/O positioning. Keep it as a secondary headless/server/CI distribution when a non-simulation container is separately implemented. The current simulation container remains untouched and proves only that scenario-driven simulation workflow.

### B — Native Python

One Python package with optional dependency groups is the lowest-maintenance route. A normal venv isolates Python packages and works on Linux, macOS and Windows. `pipx` is useful for a standalone command-line app, but PHOS presently requires a config path, has no console script, and opens a GUI by default; pipx adds little until a stable launcher or display/headless choice is designed. A source checkout currently gives the most complete and reviewable install. A published wheel would improve consumer experience after release automation covers supported wheels/dependencies.

The same codebase can cover MCP, state, expressions and network adapters across OSes. Hardware features remain opt-in and platform-gated. Picamera2 and Raspberry Pi buses stay Pi/Linux-specific; serial/MQTT/ESPHome can be offered as optional provider dependencies subject to real validation. Tk, OpenCV, PyAudio and Pi-native libraries need per-OS packaging instructions or extras. Native execution gives PHOS the best access to local display, camera/audio, serial and USB devices allowed by the host OS, though code and drivers still need OS-specific verification.

Upgrades use `pip install --upgrade` inside the venv (or recreate venv); config and secrets remain outside the environment. Uninstall removes the venv/package, while a separately located data directory can be retained or removed deliberately. Avoid a `--system-site-packages` venv outside the existing Pi installer because it weakens isolation and can make behavior depend on host packages.

**Finding:** best reference installation after display disablement/headless path and workstation bootstrap UX are defined. A single distribution with extras is appropriate; no separate codebases.

### C — Native application installers

PyInstaller/Nuitka-style executable bundles or OS packages can carry Python and dependencies but would produce multiple large release artifacts, require OS-specific build/signing/notarization and update procedures, and complicate dynamic optional providers, Tk, model assets and system libraries. macOS Developer ID/notarization and Windows signing/SmartScreen reputation are recurring costs. Linux packaging fragments across distributions and Raspberry Pi architectures. Bundling also does not remove permission needs for cameras, microphones, serial devices or GPIO. It could simplify onboarding for a proven non-technical audience, but no such adoption evidence is present.

**Finding:** defer. Reassess only with user research showing venvs are a material adoption barrier and after core portability/optional dependencies stabilize.

### D — Hybrid

Native Python uses the OS's actual device APIs; a container offers a reproducible server mode to operators who value isolation/deployment consistency. Both should invoke the same `robot` runtime, canonical configuration model, MCP implementation, app-service contracts and authorization semantics. The Compose simulation profile and Cookbook commands remain intact and separate. Platform-specific providers remain optional and no simulation fixture is activated by a headless display choice.

This is the best long-term balance for PHOS, provided “hybrid” means two ways to deploy one application, not two runtimes or a default proliferation of packaging systems. Native is the physical-I/O reference; container is a secondary headless service target.

## Weighted decision matrix

Scores are architectural estimates from source inspection, not user studies or benchmark results. Native and hybrid scores are conditional on the headless/display and onboarding changes identified above. Docker image metrics are unmeasured. Scores are therefore **provisional**.

| Criterion | Weight | Docker-first | Native Python | Native installers | Hybrid |
|---|---:|---:|---:|---:|---:|
| Installation simplicity | 25% | 6 | 7 | 5 | 7 |
| Physical device accessibility | 25% | 3 | 9 | 7 | 9 |
| Maintainability | 20% | 7 | 8 | 4 | 7 |
| Cross-platform portability | 15% | 8 | 8 | 7 | 8 |
| Security and isolation | 10% | 7 | 6 | 6 | 7 |
| Resource consumption | 5% | 6 | 9 | 7 | 8 |
| **Weighted result / 10** | **100%** | **5.85** | **7.85** | **5.80** | **7.70** |

Native Python scores highest on the proposed weights and satisfies essential physical access. Hybrid preserves those benefits but scores slightly lower due to added maintenance for an unbuilt container path; adopt it only if server/CI users need a general image. The selection is **native Python as reference, optional Docker secondary when justified**. Native installers score lower because packaging/signing/release cost is not offset by a demonstrated audience benefit.

## Platform support matrix

“Verified” below is narrow and names the actual evidence; potential compatibility is not support. “Core-only” assumes the missing non-simulation headless display mode is implemented.

| Platform | Verified in repository/environment | Potential compatibility | Required work and unsupported/unverified areas |
|---|---|---|---|
| Linux x86_64 | CI runs Ubuntu/Python 3.11 software suite. This assessment did not execute it. | High for core/MCP/Web/network providers. | Add Linux x86_64 runtime smoke CI and headless mode. Camera/Pi buses unsupported unless a specific compatible adapter/device is added. Audio/Tk packages need documented system dependencies. |
| Linux ARM64 | Debian-family aarch64 accepted by Pi installer source; actual Raspberry Pi baseline documented separately. | High for core/network services; physical features vary by board. | Do not generalize Pi acceptance to generic ARM64. Add aarch64 package/runtime CI. Pi camera, I2C/SPI and GPIO require exact supported distro/device. |
| macOS Intel | Verified isolated `.[mcp]` install on macOS 15.8.3/Python 3.11.6; Tk module imported. Runtime did not reach readiness in a non-GUI session (status 134). | High for core/MCP, likely Web; selected serial/network providers are plausible. | Headless path and macOS GUI-session test; test current `cryptography`, MCP, Tk, Web and audio stack. Picamera2/local Pi sensors unsupported. |
| macOS Apple Silicon | Not tested. | High for pure Python/MCP; wheel availability must be checked for each optional dependency. | Add arm64 CI/install evidence and Tk/audio/serial checks. No Raspberry Pi-specific local providers. |
| Native Windows | Not tested. | Core/MCP/Web likely portable in principle; PySerial/network integrations plausible. | Add Windows CI; check event loop/signal/shutdown, path/ACL/secret handling, Tk, wheels and optional SDKs. Pi camera, I2C and GPIO providers unsupported. |
| Windows with WSL2 | Not tested. | Core/MCP/Web likely under Linux userland. | Validate networking/port forwarding and lifecycle. USB serial/camera/mic require WSL device passthrough and are not a supported default; GPIO/Pi camera unsupported. Docker Desktop is not WSL2-native PHOS runtime. |
| Existing supported Raspberry Pi configurations | Current source and docs installer target Debian-family `armv7l`/`aarch64`; protected physical evidence is recorded in hardware/current-state docs. | Supported reference remains Raspberry Pi OS with its documented panel/camera/audio/controller specifics. | Preserve installer and current verification claims. Reuse system OpenCV/Picamera2 setup; do not replace with generic workstation packaging. Full optional install remains large and system-integrated. |
| Linux containers | Existing simulation image only; no container execution verified here. | High for headless core/MCP after display disablement. | Add separate non-simulation image, non-root runtime, volume/migration docs, health/readiness and image scan/release checks. Host physical device access is constrained and needs per-device deployments. |
| Docker Desktop on macOS/Windows | CLI present but local `docker info` crashed before daemon status. | MCP port forwarding likely; physical I/O limited. | No current support claim. Test engine separately; document VM/device boundaries. |

## Installation procedures and onboarding complexity

The procedures below describe a future supported workstation installation. They do not replace current Raspberry Pi or Cookbook docs. The package is not currently published to PyPI, so the reproducible source-of-truth path starts from Git. All counts exclude package-manager internals unless stated. A “manual config step” means editing/copying canonical YAML or entering a password/credential in UI.

### Native Python reference flow (all desktop OSes, core/MCP only)

1. Install Python 3.11+ from python.org on macOS/Windows; on Linux use the distro package plus venv support. Git is required for the checkout. These prerequisite installs are separate and may require admin rights on managed machines.
2. Clone repository; create venv; install `.[mcp]` (three shell commands after prerequisites).
3. Copy canonical `config/phos.yaml` to a user data/config directory and change only chosen MCP port/path and any deliberately enabled providers (one manual config step). A future init workflow should do this through the existing canonical loader/repository, not a second schema.
4. Start `python -m robot.main --config <path>`; readiness must be explicitly reported or verified through MCP initialization (one command).
5. For self-service credential provisioning on current source, install `.[mcp,web]`, enable Web Admin in config, start PHOS, change the documented bootstrap password, create an observer agent and issue/store its bearer once. This is at least three manual UI actions plus credential storage. Keep MCP loopback unless remote reachability and a bearer are deliberately configured. A first successful authenticated MCP interaction requires this or an operator-provisioned bearer.
6. Connect an MCP client to the loopback endpoint with the bearer and call `phos_get_status` / `phos_get_physical_context`; no sensor values should appear as fabricated measurements.
7. Ctrl+C to stop; repeat step 4 to restart. Upgrade by activating the venv and `pip install --upgrade` the pinned/tagged package; uninstall by removing the venv/checkout and separately choosing whether to retain config and secrets.

**Count:** 4 PHOS shell commands (clone, venv create, install, start) plus shutdown, restart and upgrade commands; 2–3 manual configuration/UI credential steps; Git and Python external prerequisites; admin permission may be needed to install Python or OS libraries. Required downloads: Python, Git/repo, Python wheels. Likely failure points: missing venv module, unavailable wheel/native dependency, wrong config path, Tk/GUI absence, port conflict, credential not issued, OS firewall/client network path. Linux/macOS/Windows commands differ for venv activation and path separators; document platform snippets without branching the runtime.

**Observed completion time:** isolated editable package + MCP dependency installation took roughly 17 seconds on this already-provisioned Mac with working network and warm cache. No full first-run time was measured. A clean OS including Python/Git installation and credential setup was not measured; no five-minute claim is supported.

### Platform-specific prerequisites and command differences

The PHOS steps above stay the same after prerequisites. The following are proposed setup commands for a future supported release; they were not executed here, and exact package names/permissions vary by OS release. Use Python 3.11+ and Git. macOS examples assume Homebrew; the python.org installer is another route. Windows examples use PowerShell.

| Target | Prerequisite installation / preparation | PHOS install and operation |
|---|---|---|
| Linux x86_64 (Ubuntu/Debian example) | `sudo apt install python3 python3-venv python3-pip git` | `python3 -m venv .venv`; `.venv/bin/python -m pip install -e '.[mcp]'`; `.venv/bin/python -m robot.main --config /path/to/phos.yaml`; Ctrl+C; restart with the same start command; upgrade with `.venv/bin/python -m pip install --upgrade phos-robot[mcp]` after publication; uninstall package with `.venv/bin/python -m pip uninstall phos-robot`, then optionally remove venv/checkout and config/secrets separately. |
| Linux ARM64 ordinary PC | Same distro package-manager command where available; verify Python >=3.11 and wheel availability. | Same Linux commands. This does not imply Pi GPIO/camera support. |
| macOS Intel / Apple Silicon | `brew install python@3.11 git` (or install Python and Git through official installers). | `python3 -m venv .venv`; `.venv/bin/python -m pip install -e '.[mcp]'`; `.venv/bin/python -m robot.main --config /path/to/phos.yaml`; Ctrl+C; same-command restart; upgrade/uninstall as Linux. Run from a logged-in GUI session if Tk display remains enabled. |
| Native Windows | Install Python 3.11+ with PATH enabled and Git for Windows; standard user install usually avoids admin rights. | `py -3.11 -m venv .venv`; `.venv\\Scripts\\python -m pip install -e ".[mcp]"`; `.venv\\Scripts\\python -m robot.main --config C:\\path\\to\\phos.yaml`; Ctrl+C; repeat start; upgrade/uninstall via `.venv\\Scripts\\python -m pip ...`. Validate venv path quoting, signals, permissions and Tk first. |
| Windows with WSL2 | Install/enable WSL2 and a supported Ubuntu image, then install Python/Git in that Linux environment (`sudo apt install python3 python3-venv python3-pip git`). | Use Linux venv commands inside WSL. MCP client can run in Windows if port forwarding is available; local USB/camera/audio device passthrough is not assumed. |
| Raspberry Pi OS (existing supported configurations) | Keep the current documented setup and `./scripts/install-phos.sh`; it uses apt/sudo, Pi system packages, `.[all]`, and the verified model download. | Keep current `PYTHONPATH=src .venv/bin/python -m robot.main --config config/phos.yaml` foreground route and current service instructions. Do not replace it with the workstation minimum or remove its system-site-packages arrangement. |
| Linux container | Install Docker Engine/Compose and verify daemon availability; exact steps are distro-specific. | No general-runtime command exists in this checkout. The existing `docker compose --profile simulation ...` commands remain simulation only. A future general image needs separate build/pull, config/secret volume, start/readiness, stop/restart, upgrade and volume-retention instructions. |

For all targets, configuration initialization, credential bootstrap, first MCP readiness, interaction and data-preserving uninstall are the same decision points described above. A general package release should provide an unambiguous default config location and upgrade story before advertising one-line installation. The existing `install-phos.sh` is a Pi-specific procedure and must not be presented as a generic platform installer.

### Docker secondary flow (future non-simulation service)

Prerequisite: install Docker Engine on Linux or Docker Desktop on Windows/macOS and ensure the daemon is running. Then pull/build the general PHOS image, create a persistent config/data volume, provide the external credential store through a protected mount/secret mechanism, start the container, verify readiness and connect an MCP client to the published loopback port. Stop with `docker compose down`; restart with `up`; upgrade by pulling/building the new image; uninstall image/container separately from named volume. This path is not currently implementable from checked-in files without adding a distinct general runtime image/compose service.

**Count estimate:** 4–6 PHOS Docker commands plus Docker installation; 2–3 manual config/secret steps; Docker/Compose and administrator access often required for installation/device groups; Python base image plus dependencies and image pulls. Failure points include daemon/virtualization setup, volume permissions, port publishing/firewall, secret mount, architecture mismatch and physical device passthrough. Docker installation time is distinct and unmeasured; Desktop is likely the main time cost.

### Existing protected Cookbook simulation

Continue using the exact current docs (`docs/headless-simulation.md`) and Compose profile. It is the existing hardware-free demonstration, not the reference distribution proposal. No migration or changes are required for its users. Simulation output has simulation provenance and must not be conflated with unavailable physical observations.

## Security, compatibility and maintenance

- Preserve Bearer Token Only as the default policy, loopback listener defaults, profiles and per-operation authorization. Do not weaken authentication for setup convenience. A new install must make credential creation practical without exposing a long-lived bootstrap credential or writing secrets to YAML, logs, command arguments, API responses or image layers.
- Keep secrets outside runtime configuration. Current adjacent-key Fernet storage is filesystem-account protection, not OS keychain integration. Test file permissions and backup/restore on Windows and macOS. A future OS keychain provider would need to remain behind `SecretsService` and retain current write-only Web façade behavior.
- Keep config and secrets out of the venv/container image; explicitly preserve them on upgrade and explain deliberate removal on uninstall. Container bind mounts and device grants need least privilege.
- Same MCP tools, resources, observation semantics and authorization apply in each deployment. A headless display backend must not create simulation observations, change expression arbitration, or expose Vision internals to the renderer.
- Dependency extras need ownership and CI. Keep minimum MCP profile small; separate platform-native packages and test each intended extra set. Consider locking release artifacts/hashes for reproducibility after a published package exists. Do not install `all` by default on computers.
- Docker support adds image build, vulnerability scanning, base-image updates, multi-architecture manifests, SBOM/license, health and release-signing obligations. That work should be justified by server/CI adoption, not inherited from the simulation workflow.

## Proposed implementation roadmap

1. **Portability contract:** decide minimum supported OS/Python set and define headless behavior. Add an explicit non-simulation disabled/headless display mode using the existing renderer/display boundary; retain Tk on supported graphical deployments and leave simulation's memory renderer behavior intact. Confirm status and observations remain explicitly unavailable. No sensors/camera/mic auto-enable.
2. **Native workstation smoke path:** add CI jobs for Ubuntu x86_64, ARM64 where available, macOS Intel/Apple Silicon, and Windows Python 3.11; validate core/MCP startup, readiness, MCP status/context behavior, auth and graceful shutdown with physical providers disabled. Keep platform/hardware tests distinct from Cookbook simulation tests.
3. **First-run/auth UX:** define config copy/initialization and safe first credential issuance using canonical config and existing services. Prefer a low-friction flow that never disables authentication or introduces credential leaks; require maintainer architecture approval before adding any CLI. Retain the current Web Admin route as optional.
4. **Packaging:** test wheel and sdist installs in clean venvs, include canonical config correctly, publish only after version/release automation and dependency extras are validated. Keep `scripts/install-phos.sh` as Raspberry Pi path.
5. **Optional Linux runtime container:** only after native minimum is stable; add a separate non-simulation image and deployment docs. Do not alter existing Compose simulation service/profile, entrypoint, volumes or Cookbook workflows.
6. **Broaden platform claims incrementally:** add a platform only when CI, package install, MCP readiness and relevant optional provider checks pass. Record physical verification separately for actual device access.
7. **Reassess native installers** after onboarding feedback and adoption evidence.

## Proposed Architecture Decision Record

### ADR-032 — Native Python as the cross-platform reference distribution

**Status: PROPOSED — maintainer acceptance required.**

**Decision proposed:** PHOS remains one Python codebase and one canonical runtime. Native Python with feature-specific optional dependencies is the reference installation for ordinary computers and physical-I/O deployments. A Linux container may be offered as a secondary headless/server/CI deployment if there is demonstrated demand and after a non-simulation headless mode is established. The existing Cookbook/Agents SDK simulation environment remains unchanged and is not a required installation mode. No native OS installer is planned until adoption evidence demonstrates its value.

**Rationale:** Native execution provides the most direct access to desktop display, camera/audio permissions, USB/serial and platform hardware. Python venvs and one package keep distribution and maintenance simpler than per-OS application bundles. Containers offer useful reproducibility for servers but constrain physical I/O and add virtualization/device/security maintenance. One package with optional dependency groups suits PHOS's provider boundaries while keeping Pi-only libraries off workstation installs.

**Consequences:** PHOS must add a non-simulation headless/display-disabled runtime choice, platform CI and MCP readiness/auth onboarding evidence before claiming workstation support. The supported OS/Python matrix remains explicit and evidence-based. Linux container support, if added, must invoke the same runtime/application/auth contracts, run non-root by default and persist config/secrets outside image layers. Simulation assets and workflows are protected.

**Alternatives considered:** Docker-first; native Python only without a container; per-OS native installers. Scores and evidence are in this report.

## Explicit maintainer decisions required

1. Accept, amend or reject proposed ADR-032.
2. Choose the supported workstation baseline for the first release: Linux x86_64 only, or Linux x86_64 + macOS + Windows once CI coverage exists; define Python floor (recommend 3.11 for MCP profile, while current package metadata says >=3.10).
3. Approve an implementation milestone for a non-simulation headless/display-disabled mode and specify whether “optional graphical output” means disabled display or a memory-only renderer.
4. Decide the supported first-run credential path and whether Web Admin's current bootstrap flow is acceptable for local workstation onboarding.
5. Decide whether a general headless Linux container is needed now or should wait until native distribution is verified; current matrix recommends deferring implementation until demand is clear.
6. Confirm whether the package should be published to PyPI and who owns signing, release artifacts and optional dependency support.

Until these decisions are made, ADR-032 remains proposed and no platform support expansion is implied by this report.
