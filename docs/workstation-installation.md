---
hide:
  - toc
classes:
  - phos-home
---

# Install PHOS on a workstation

PHOS uses one native Python runtime on Linux, macOS, and Windows. This
workstation path installs only the runtime and MCP dependencies; it does not
install Raspberry Pi drivers, camera/audio providers, Web Admin, Docker, or
simulation. The first run creates a validated user configuration and an
observer credential, then starts the existing MCP server.

Python **3.11** is the initial workstation baseline. The package is named
`phos-robot`; `phos` is its installed startup command. PHOS is not currently
published to PyPI, so these instructions install from a source checkout. A
maintainer-built wheel can be installed the same way by replacing `.` with the
wheel path.

## Install from a checkout

Install Python 3.11 and Git using your operating system's standard package or
installer. No administrator privileges are required for the PHOS install.
From a terminal:

```bash
git clone https://github.com/phosairobot/phos.git
cd phos
python3.11 -m venv .venv
.venv/bin/python -m pip install '.[mcp]'
.venv/bin/phos start
```

The venv keeps PHOS and its MCP dependencies isolated. No `all` extra is
installed. Python and dependency downloads are separate prerequisites and their
time depends on your network and package cache. The existing Raspberry Pi
procedure remains in [Installation & setup](installation.md).

On Windows PowerShell, use the Python launcher and venv scripts directory:

```powershell
git clone https://github.com/phosairobot/phos.git
Set-Location phos
py -3.11 -m venv .venv
.venv\Scripts\python -m pip install ".[mcp]"
.venv\Scripts\phos.exe start
```

## First startup and MCP connection

On first startup, `phos start` creates a complete configuration through PHOS's
canonical `RuntimeConfig` validation and persistence path. It does not replace
an existing config. The workstation defaults use `display.backend: auto`, keep
simulation and physical providers disabled, and enable bearer-authenticated MCP
on `127.0.0.1:8001`.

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

Configure the client for Streamable HTTP at:

```text
http://127.0.0.1:8001/mcp
```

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

From the checkout, upgrade the environment after updating the source:

```bash
.venv/bin/python -m pip install --upgrade '.[mcp]'
```

Use the corresponding `.venv\Scripts\python` path on Windows. Remove the venv
or uninstall `phos-robot` to remove the installed runtime. Keep the user config
and `.phos-secrets` to retain settings and credentials; remove that directory
separately only when you intend to erase them.

## Credential recovery and lifecycle

PHOS does not provide a read-back operation for a stored bearer. If the
one-time display is lost, use the existing authenticated Web Admin at
**Settings → Agents** to rotate or revoke the local observer credential. A
rotation invalidates the old bearer and displays its replacement once; update
the MCP client immediately. Revocation leaves the observer identity in place
but blocks that bearer. Web Admin is disabled in workstation defaults. To use
it for recovery, enable it only for a trusted local administration session,
bind it to loopback, and follow [Web Admin's first-login and password-change
procedure](web-administration.md#first-login-and-password-changes). Do not
expose its bootstrap password or bearer on an untrusted network. On any PHOS
instance with Web Admin already enabled, use its existing authenticated
Settings → Agents page; no second credential store or CLI is needed.

If startup runs without a TTY and the configured local observer credential is
missing, PHOS does not issue one and exits with these recovery directions. It
preserves an existing active credential and preserves the configuration file.

## Platform status

| Platform | P0.3 status |
|---|---|
| macOS Intel | Experimental; Python 3.11 wheel installation, headless startup, authenticated status/context, observer authorization, Ctrl+C shutdown and restart verified. |
| Linux x86_64 | Unverified |
| macOS Apple Silicon | Unverified |
| Native Windows | Unverified; ACL, console signal, and Tk behavior need testing |
| Windows through WSL2 | Unverified; not a native Windows support claim |
| Raspberry Pi OS | Existing documented installation remains the hardware reference; this workstation route does not replace it |

The package is not published to PyPI. The source-checkout workflow above is
currently the reproducible installation route; the local wheel used for
maintainer verification is not a public release artifact.
