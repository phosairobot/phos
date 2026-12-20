---
hide:
  - toc
classes:
  - phos-home
---

# Install PHOS

<div class="phos-page-intro" markdown>

<span class="phos-kicker">GETTING STARTED</span>

PHOS is a cross-platform physical I/O platform for AI agents. Python **3.11**
is the verified installation baseline. The complete standard package includes
PHOS Core, MCP, REST API, Web Admin, configuration management, authentication,
and the required application assets. Optional hardware providers are installed
and enabled separately.

</div>

Choose the installation method available to you:

## Method 1 — Simplified installation

<div class="admonition warning">
<p class="admonition-title">Coming Soon — Available after the official PyPI release</p>
<p><code>phos-robot</code> has not been published to PyPI. The following is the planned standard installation and is not currently executable from the public package index.</p>
</div>

After installing Python 3.11 and [pipx](https://pipx.pypa.io/stable/how-to/install-pipx/), the published experience will be:

```bash
pipx install --python 3.11 phos-robot
phos start
```

pipx will manage an isolated environment. PHOS will install as a complete
application with no repository clone, manual virtual environment, dependency
extras, or manual YAML setup for standard first startup. MCP, REST API, and Web
Admin are included. Configuration and credentials persist in the user's
configuration directory outside the package environment.

After publication, use `pipx upgrade phos-robot` to upgrade and
`pipx uninstall phos-robot` to remove the application. Uninstalling preserves
the persistent configuration and credentials.

## Method 2 — Installation from source

<div class="admonition note">
<p class="admonition-title">Available now on the <code>cross-platform</code> branch</p>
<p>This is the currently validated development branch. Update these instructions when the work is integrated into the production branch.</p>
</div>

Install Git and Python 3.11, then use the commands for your platform.

### Linux and macOS

```bash
git clone https://github.com/phosairobot/phos.git
cd phos
git checkout cross-platform
python3.11 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/phos start
```

### Windows PowerShell

```powershell
git clone https://github.com/phosairobot/phos.git
cd phos
git checkout cross-platform
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\phos.exe start
```

This standard installation needs no `mcp`, `web`, or other dependency extras.
See the [workstation guide](workstation-installation.md) for first startup,
security, interfaces, persistence, upgrade and removal details. Raspberry Pi
users should follow the retained [Raspberry Pi installation procedure](installation.md).

## Platform support

The installed package passed the Python 3.11 CI matrix on all five listed
platforms. These checks cover installation and headless runtime/MCP behavior;
they do not establish graphical rendering or physical peripheral compatibility.

| Platform | Installed-package CI | Visible graphical rendering | Physical hardware |
|---|---|---|---|
| Linux x86_64 | Passed | Not verified across desktop environments | Optional providers require separate verification |
| Linux ARM64 | Passed | Not verified by this matrix | Existing Raspberry Pi claims remain in the [hardware guide](hardware.md) |
| macOS Intel | Passed | Not verified | Not verified |
| macOS Apple Silicon | Passed | Not verified | Not verified |
| Native Windows x86_64 | Passed | Not verified | Not verified |
| Windows on WSL2 | Not verified | Not verified | Not verified |

Camera, microphone, GPIO, USB/serial and other provider support depends on the
specific operating system, device, drivers and optional dependencies. The
matrix does not imply universal support for any of them.

## Interfaces and optional operation

New workstation configuration enables MCP, REST API, and Web Admin on loopback.
It selects the display automatically, while simulation and physical providers
are disabled. A display backend does not determine whether simulation is on;
desktop execution and headless execution are both independent of simulation.
You can run PHOS without physical hardware, enable deterministic simulation
using its [separate guide](headless-simulation.md), or configure optional
hardware integrations separately.

After startup, the default local interfaces are:

| Interface | Default URL |
|---|---|
| Web Admin | <http://127.0.0.1:8080/> |
| REST API | <http://127.0.0.1:8080/api/v1> |
| MCP Server | <http://127.0.0.1:8001/mcp> |

See [first-run details and secure MCP connection](workstation-installation.md#first-startup-and-mcp-connection), the [REST API guide](remote-api.md), and the [MCP guide](mcp-overview.md).
