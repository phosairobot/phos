---
hide:
  - toc
classes:
  - phos-home
---

# Install PHOS on a workstation

PHOS uses one native Python runtime on Linux, macOS, and Windows. Its complete
standard package includes PHOS Core, MCP, REST API, Web Admin and required
application assets, without Raspberry Pi drivers or optional camera/audio
providers. The first run creates a validated user configuration and observer
credential, then starts all enabled standard interfaces. For the two
installation methods, start at [Installation options](installation-overview.md).

Python **3.11** is the verified workstation baseline. The package is named
`phos-robot`; `phos` is its installed startup command. The package has not been
published to PyPI, so the public-index command below is a future release target
and is not installable from PyPI today.

## Method 1 — Simplified installation (Coming Soon)

**Coming Soon — Available after the official PyPI release.** The package
`phos-robot` has not been published to PyPI; do not treat this as an available
public-index installation. Python 3.11 and pipx are prerequisites. Install
pipx using its [official instructions](https://pipx.pypa.io/stable/how-to/install-pipx/)
for your operating system and ensure its app directory is on `PATH`.

No administrator privileges are required to install PHOS itself.

After publication, install and start PHOS:

```bash
pipx install --python 3.11 phos-robot
phos start
```

pipx manages an isolated Python environment. PHOS is installed as a complete
application without a repository clone, manual virtual environment, dependency
extras or manual YAML setup for standard first startup. MCP, REST API and Web
Admin are included. Configuration and credentials remain persistent outside
the package environment. Hardware-specific dependencies remain optional.

## Method 2 — Installation from source (Available Now)

The currently validated source installation is on the `cross-platform`
development branch. Update these commands when the feature reaches the
production branch.

Install Python 3.11 and Git using your operating system's standard package or
installer. No administrator privileges are required for the PHOS install.
From a terminal:

```bash
git clone https://github.com/phosairobot/phos.git
cd phos
git checkout cross-platform
python3.11 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/phos start
```

The venv keeps PHOS and its standard service dependencies isolated. No `all`
extra is installed. Python and dependency downloads are separate prerequisites
and their time depends on your network and package cache. The existing Raspberry Pi
procedure remains in [Installation & setup](installation.md).

On Windows PowerShell, use the Python launcher and venv scripts directory for
the source-checkout fallback:

```powershell
git clone https://github.com/phosairobot/phos.git
cd phos
git checkout cross-platform
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\phos.exe start
```

## First startup and MCP connection

On first startup, `phos start` creates a complete configuration through PHOS's
canonical `RuntimeConfig` validation and persistence path. It does not replace
an existing config. The workstation defaults use `display.backend: auto`, keep
simulation and physical providers disabled, and enable bearer-authenticated MCP
on `127.0.0.1:8001`, plus REST API and Web Admin on `127.0.0.1:8080`. All
service interfaces are loopback-bound by default. Camera and microphone remain
disabled. The packaged default skin catalog is installed with PHOS and seeded
beside a new persistent configuration so its relative path works from any
working directory. An existing `skins.yaml` is preserved as a user override.

## Optional workstation webcam

Camera and face tracking stay disabled until explicitly enabled. To activate a
workstation webcam, install PHOS with its optional OpenCV headless dependency;
this wheel is not part of the standard package and does not add GUI libraries.
For a future PyPI install:

```bash
pipx install --python 3.11 'phos-robot[webcam]'
```

For the currently available source workflow, install the same extra in the
project environment:

```bash
.venv/bin/python -m pip install '.[webcam]'
```

Then use Web Admin → Runtime → Vision to enable Camera Preview or face
tracking. Automatic provider selection chooses OpenCV on workstations and
Picamera2 on Raspberry Pi; the default webcam and automatic resolution need no
provider, device-index or resolution edits. The OpenCV adapter reports the
negotiated frame dimensions. Existing Raspberry Pi installs must continue to
use their documented `python3-opencv` package and Picamera2 setup; do not
install the workstation webcam extra into the Pi system-site venv.

Operating-system privacy controls still apply. On macOS, grant camera access
to the terminal or IDE hosting PHOS in System Settings → Privacy & Security →
Camera, then restart that terminal or IDE. PHOS sets
`OPENCV_AVFOUNDATION_SKIP_AUTH=1` internally only for the AVFoundation camera
open call, so users do not need to set it. macOS TCC still enforces the grant;
OpenCV does not expose the TCC authorization status, and PHOS reports actual
frame acquisition separately. On Windows, allow camera access for desktop
apps. On Linux, ensure the PHOS user has permission to access the video device.
Permission handling and visible camera rendering require manual verification
on the target computer.

The initial Web Admin password is **`phos`**. On the first login PHOS requires
an immediate password change before granting access to administrative pages or
privileged operations; while the change is pending, the password-change flow
is available but normal administration is restricted.
Because this is a shared, publicly documented bootstrap password, another
local process or person with access to the workstation could log in before
you change it. Complete the change immediately from a private local browser
session. The Web Admin and REST listener also refuses non-loopback binding
while the change is pending. Do not expose PHOS through a network interface,
proxy or tunnel before changing the password. Afterward, any network binding
must be an intentional, trusted-network configuration.

The initial agent has the **observer** permission profile. PHOS creates its
bearer through the existing `AgentCredentialService`, stores it in the
encrypted `.phos-secrets` store, and displays it once in the interactive
terminal. If the credential is missing, first startup requires an interactive
terminal; PHOS will not issue a bearer into a redirected stdout stream or
stderr. Copy it into your MCP client's secure credential field immediately.
PHOS will not reveal or replace an active credential on later starts. The
token is never written to YAML or application logs.

TTY detection only avoids automatic delivery to redirected output. It does not
protect against terminal scrollback, screen capture, shell/session recording,
or a compromised host. Use a private session and clear recorded output under
your organization's credential-handling policy.

PHOS logs the actual MCP, REST API, and Web Admin endpoints after startup. The
default endpoints are:

```text
http://127.0.0.1:8001/mcp
```

REST API: `http://127.0.0.1:8080/api/v1`; Web Admin:
`http://127.0.0.1:8080/`.

Supply the one-time token as `Authorization: Bearer <token>`. Read
`phos://status` or call `phos_get_status` to verify the authenticated
connection. The observer can read status and physical context; it cannot
request expressive actions. Enable a broader profile only through an explicit
operator configuration change. See [Connect your first MCP
client](developer-quickstart.md) and the [MCP
reference](mcp.md) for client and authorization details.

Press **Ctrl+C** to request graceful shutdown. Restart with the same
`phos start` command; the config and credential remain in the user directory.
The CLI also accepts an optional `--config PATH` for an alternate canonical
YAML file. An existing file is validated and preserved without modification.

## Persistent files and lifecycle

| Platform | Default user configuration and credential data |
|---|---|
| Linux | `$XDG_CONFIG_HOME/phos/` or `~/.config/phos/` |
| macOS | `~/Library/Application Support/PHOS/` |
| Windows | `%APPDATA%\PHOS\` |

The config is `phos.yaml`. The MCP observer bearer is kept in `.phos-secrets`,
and the Web Admin password hash and first-login state are kept in
`.phos-admin/`. Both stores sit beside the config and outside the disposable
virtual environment. The MCP store and key are protected by the PHOS secret
service; on Windows, file protection follows the user profile's inherited
ACLs.

After PyPI publication, upgrade a pipx installation with:

```bash
pipx upgrade phos-robot
```

For a source-checkout venv, run these commands from the repository directory
to fetch and install the latest `cross-platform` source, in order:

```bash
git pull --ff-only origin cross-platform
.venv/bin/python -m pip install --upgrade .
```

In Windows PowerShell, run the corresponding commands in order:

```powershell
git pull --ff-only origin cross-platform
.\.venv\Scripts\python.exe -m pip install --upgrade .
```

Remove an installed package from the source venv with the platform command:

```bash
.venv/bin/python -m pip uninstall phos-robot
```

```powershell
.\.venv\Scripts\python.exe -m pip uninstall phos-robot
```

Remove `.venv` only if you intend to erase the entire isolated environment.
After PyPI publication, uninstall the pipx application with
`pipx uninstall phos-robot`; this removes the application environment and
`phos` entry point. Uninstalling PHOS does not remove the
persistent user configuration or `.phos-secrets` directory. Keep those files
to preserve settings and credentials; remove that data directory separately
only when you intend to erase it. Venv-based installs may instead use
`pip uninstall phos-robot` and remove their venv.

## Credential recovery and lifecycle

PHOS does not provide a read-back operation for a stored bearer. If the
one-time display is lost, use the existing authenticated Web Admin at
**Settings → Agents** to rotate or revoke the local observer credential. A
rotation invalidates the old bearer and displays its replacement once; update
the MCP client immediately. Revocation leaves the observer identity in place
but blocks that bearer. Web Admin is enabled in workstation defaults and
remains bound to loopback until its mandatory first-login password change is
complete. Use its existing authenticated Settings → Agents page; no second
credential store or CLI is needed.

If startup runs without a TTY and the configured local observer credential is
missing, PHOS does not issue one and exits with these recovery directions. It
preserves an existing active credential and preserves the configuration file.

## Platform support and validation limits

| Platform | Installed-package CI | Headless runtime and MCP | Visible graphical rendering | Physical hardware |
|---|---|---|---|---|
| Linux x86_64 | Passed | Passed | Not verified across desktop environments | Not established by CI |
| Linux ARM64 | Passed | Passed | Not verified | Not implied for Raspberry Pi hardware |
| macOS Intel | Passed | Passed | Not verified | Not verified |
| macOS Apple Silicon | Passed | Passed | Not verified | Not verified |
| Native Windows x86_64 | Passed | Passed | Not verified | Not verified |
| Windows through WSL2 | Not verified | Not verified | Not verified | Not verified |
| Raspberry Pi OS | Existing separate procedure and claims | Existing separate evidence | See [hardware validation](hardware.md#compatibility-and-validation-status) | See [hardware validation](hardware.md#compatibility-and-validation-status) |

The five CI targets passed installed-package validation with Python 3.11,
including headless authenticated MCP startup, shutdown/restart and persistence.
These checks do not verify visible Tk rendering, camera/microphone/USB access,
GPIO, physical sensors, or other physical peripherals. Provider support is
optional and device/driver-specific. The package is not published to PyPI, so
use the source installation on `cross-platform` today.
