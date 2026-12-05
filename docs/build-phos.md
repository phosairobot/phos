---
hide:
  - toc
classes:
  - phos-home
---

# Build PHOS

PHOS is a modular Raspberry Pi project: start with the local display and add
only the peripherals needed for the features you want. The canonical
[hardware capability matrix](hardware-overview.md#hardware-capability-matrix)
and [Hardware BOM](hardware-bom.md) identify required and optional parts; this
page summarizes the build and first-run path.

## Prepare

The documented eyes-only baseline is a **Raspberry Pi 3** running Raspberry Pi
OS with an active graphical desktop and the reference **5-inch 800×600
display**. Boot storage and suitable power are also required; the exact board
revision, panel/interface, storage minimum and supply rating are not recorded
as a verified parts list. Raspberry Pi OS Lite alone is insufficient for the
graphical face. Raspberry Pi 4 and 5 have no model-specific support or hardware
validation recorded here. The documented full-install software baseline is
Python 3.11+, subject to the unresolved installer/package policy issue noted
in the [installation guide](installation.md).

Optional camera, microphone, audio output, sensors and controller hardware are
not required to start the eyes-only runtime. Choose them from the
[capability matrix](hardware-overview.md#hardware-capability-matrix) and
[BOM](hardware-bom.md). Exact wiring, voltages and I²C addresses are in the
[technical hardware reference](hardware.md). Choose enclosures and mounts for
the parts actually selected.

## Assemble and install

1. Connect the display and confirm that Raspberry Pi OS has an active local
   graphical desktop.
2. Follow the [canonical installation procedure](installation.md) exactly. It
   contains the documented package, display, optional camera, service, and
   security steps.
3. Start with the supplied complete `config/phos.yaml`. It safely enables eyes
   only; YAML is the only supported runtime configuration format.
4. Run the documented foreground command before enabling the managed service.
5. Add one optional capability at a time and perform its linked physical check.

## First boot checklist

- PHOS starts without a configuration-validation error.
- The local display shows the animated eyes.
- The startup output identifies the configuration file you edited.
- If enabled, Web Admin is reachable only on your trusted LAN and its bootstrap
  password is changed at first access.
- Optional camera, controller, sensor, and audio status are checked separately;
  an unavailable optional device must not be assumed healthy because eyes run.

See [installation](installation.md) for commands and troubleshooting, and
[Web Admin](web-administration.md) for safe configuration changes.

## First experiments

### 1. See an expression

**Requires:** the display baseline. **Expected result:** a supported expression
appears through the normal PHOS visual system. Use the Web Admin Controls page
or the documented [Remote API expression endpoint](remote-api.md), rather than
trying to access a renderer directly.

### 2. Read the environment

**Requires:** a configured, available supported sensor. **Expected result:**
Web Admin or the semantic API reports measurement availability and freshness.
BMP280 intentionally has no humidity value; ENS160 eCO2 is an estimate, not a
direct CO2 measurement. See [environmental awareness](environmental-awareness.md).

### 3. Request a semantic signal

**Requires:** a running PHOS instance; an LED ring is optional. **Expected
result:** PHOS accepts a semantic signal through the [Remote API](remote-api.md)
or a permitted MCP request. Hardware output is resolved by PHOS and may be
unavailable when no LED controller is installed.

### 4. Connect an Agent

**Requires:** MCP enabled and a compatible client. **Expected result:** the
client reads status or physical context, then performs only an action authorized
for its profile. Continue with the [developer quickstart](developer-quickstart.md).
