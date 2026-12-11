---
hide:
  - toc
classes:
  - phos-home
---

# Install PHOS on a workstation

PHOS uses one native Python runtime on Linux, macOS, and Windows. The
workstation install uses pipx to isolate the application and installs the
standard PHOS runtime, MCP server, REST API, and Web Admin dependencies. It does
not install Raspberry Pi drivers or optional camera/audio providers. The first
run creates a validated user configuration and observer credential, then starts
all enabled standard interfaces.

Python **3.11** is the initial workstation baseline. The package is named
`phos-robot`; `phos` is its installed startup command. The PyPI project does
not exist yet, so the public-index command below is a release target and is
not installable today. Locally built wheel and source artifacts have been
verified with pipx and pip.

## Recommended workstation installation after publication

Install Python 3.11 and pipx using the official
[pipx installation instructions](https://pipx.pypa.io/stable/how-to/install-pipx/)
for your operating system, then ensure the pipx app directory is on `PATH`.
No administrator privileges are required to install PHOS itself.

After the maintainer publishes the package to PyPI, install and start PHOS:

```bash
pipx install --python 3.11 phos-robot
phos start
```

MCP, REST API, and Web Admin are included by default. Do not install the
aggregate `all` extra on a workstation; hardware and external integrations
remain optional.

Until PyPI publication, install a maintainer-built local wheel with:

```bash
pipx install --python 3.11 "/path/to/phos_robot-<version>-py3-none-any.whl"
phos start
```

Replace the placeholder with the actual wheel path. The current source version
and existing `1.10.0` GitHub release/tag are not yet cleared for PyPI
publication. Maintainers should select a new version and review the repository
distribution readiness report before publishing.

## Install from a checkout (maintainer and development fallback)

Install Python 3.11 and Git using your operating system's standard package or
installer. No administrator privileges are required for the PHOS install.
From a terminal:

```bash
git clone https://github.com/phosairobot/phos.git
cd phos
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
Set-Location phos
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install .
.venv\Scripts\phos.exe start
```

## First startup and MCP connection

On first startup, `phos start` creates a complete configuration through PHOS's
canonical `RuntimeConfig` validation and persistence path. It does not replace
an existing config. The workstation defaults use `display.backend: auto`, keep
simulation and physical providers disabled, and enable bearer-authenticated MCP
on `127.0.0.1:8001`, plus REST API and Web Admin on `127.0.0.1:8080`. All
service interfaces are loopback-bound by default. Camera and microphone remain
disabled.

The initial Web Admin password is **`phos`**. On the first login PHOS requires
an immediate password change before granting access to administrative pages or
operations. The Web Admin and REST listener refuses non-loopback binding while
this mandatory change is pending. After changing the password locally, a
trusted-LAN bind can be configured explicitly using the existing Web Admin
network settings; restart PHOS to apply it. Do not expose the interface to the
Internet.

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

| Platform | Default user configuration and encrypted credential store |
|---|---|
| Linux | `$XDG_CONFIG_HOME/phos/` or `~/.config/phos/` |
| macOS | `~/Library/Application Support/PHOS/` |
| Windows | `%APPDATA%\PHOS\` |

The config is `phos.yaml`; `.phos-secrets` is stored beside it. Both remain
outside the disposable virtual environment. The encrypted store and key are
protected by the PHOS secret service; on Windows, file protection follows the
user profile's inherited ACLs.

Upgrade a published pipx installation with:

```bash
pipx upgrade phos-robot
```

For a source-checkout venv, upgrade after updating the source:

```bash
.venv/bin/python -m pip install --upgrade .
```

Use the corresponding `.venv\Scripts\python` path on Windows. Uninstall the
pipx application with `pipx uninstall phos-robot`; this removes the application
environment and `phos` entry point. Uninstalling PHOS does not remove the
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

## Platform status

| Platform | P0.4 package/runtime status |
|---|---|
| Linux x86_64 | Python 3.11 headless installed-wheel runtime and authenticated MCP verified in CI. |
| macOS Intel | Python 3.11 headless installed-wheel runtime and authenticated MCP verified locally and in CI. |
| macOS Apple Silicon | Python 3.11 headless installed-wheel runtime and authenticated MCP verified in CI. |
| Native Windows x86_64 | Python 3.11 headless installed-wheel runtime and authenticated MCP verified in CI. |
| Linux ARM64 | Python 3.11 headless installed-wheel runtime and authenticated MCP verified in CI; Raspberry Pi hardware is not implied. |
| Windows through WSL2 | Unverified; not a native Windows support claim |
| Raspberry Pi OS | Existing documented installation remains the hardware reference; this workstation route does not replace it |

These are headless package/runtime checks. They do not verify visible Tk
rendering, camera/audio/USB access, physical sensors, or Raspberry Pi hardware.
The package is not published to PyPI, so the source-checkout fallback or a
maintainer-built local artifact is currently required.
