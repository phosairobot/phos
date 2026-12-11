---
hide:
  - navigation
  - toc
classes:
  - phos-home
---

# Installation

<div class="phos-page-intro" markdown>

<span class="phos-kicker">GETTING STARTED</span>

The documented full-install baseline is Raspberry Pi OS **with a graphical
desktop**, Python 3.11 or newer and the 800×600 display on Raspberry Pi 3.
Raspberry Pi OS Lite alone is not sufficient because the eye renderer needs an
active graphical display. The project metadata permits Python 3.10+ for the
base package; MCP and ESPHome require Python 3.11+, which is also the CI and
documented full-install baseline. The exact Raspberry Pi OS release is not
pinned.

</div>

For native installation on an ordinary computer, see the
[workstation installation guide](workstation-installation.md). The intended
package route uses pipx with Python 3.11 and does not install Raspberry Pi
dependencies. The PyPI package is not published yet, so the guide also
documents the verified local-artifact and source-checkout paths. The Raspberry
Pi installation below remains the hardware reference procedure.

## Recommended path

1. Clone PHOS and run `./scripts/install-phos.sh` as documented in the canonical [Raspberry Pi installation procedure](installation.md).
2. Run the display eye demo. Test a camera separately only if you will enable
   camera-dependent Vision features; it is not required for eyes-only startup.
3. Edit the complete canonical `config/phos.yaml`; its defaults safely start eyes only.
4. Validate configuration, then start PHOS with the documented foreground command.
5. Use the documented user systemd service for production startup and browser-initiated PHOS restart.

Web Admin is disabled by default. Enable it in the canonical `web` section only
on a trusted LAN, then complete bootstrap password rotation. Optional expression,
environmental, IMU and LED paths each have dependencies and physical checks in
the full guide.

No installation commands are repeated here, so the [canonical installation
reference](installation.md) remains the single source of truth.
