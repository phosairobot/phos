---
hide:
  - toc
classes:
  - phos-home
---

# Web Admin

Web Admin is PHOS’s optional, single-administrator control and configuration
page for a trusted local network. Use it to check whether PHOS is running,
inspect available sensors, request a supported expression, and change
configuration. An external AI agent is not required.

## First access and safety

If Web Admin is already enabled, open its configured address in a browser on
the same trusted network. The [administration manual](web-administration.md)
describes the first login, password change, local display access and the
available pages. There is no username. The bootstrap password must be changed
before administration is available. If Web Admin is not enabled, refer to the
existing [Web Admin setup reference](web-administration.md#install-and-enable);
this overview does not replace deployment instructions.

!!! warning "Trusted LAN access"

    Web Admin uses HTTP for a trusted LAN. It is not a public Internet service.

## What to do in Web Admin

The sidebar is grouped into **Basic**, **Advanced** and **Settings**. Dashboard
is the starting page. **PHOS Status** and **Sensors** are read-only views;
**Controls** contains explicit Robot State, Expression, Visual Source and
Overlay actions. Connectivity pages configure Native Controller, MQTT, MQTT
Discovery and ESPHome. Settings pages cover credentials, agents, configuration,
appearance, network/MCP, runtime Vision/Camera Preview/Expression/Logging,
Voice & Speech, Behavior and Integrations. The exact menu labels are in the
[manual](web-administration.md#navigation).

### Check status and readings

Dashboard, PHOS Status and Sensors show the latest available status. A
connection or update warning means the browser may not have received a fresh
snapshot; a last valid value can remain visible during reconnect. Check the
field’s availability and freshness before treating a value as current. An
unavailable value is not a zero reading. The page reports PHOS observations and
configured state; it does not prove that every physical device is healthy.

Sensors can show local BME280/BMP280 readings, controller-backed ENS160/AHT21
readings, and motion status when the corresponding hardware is configured.
ENS160 eCO₂ is an estimate, not direct CO₂ measurement. BME280 measures
humidity; BMP280 does not. Read the [sensor guide](environmental-awareness.md)
for interpreting readings and [hardware guide](hardware-overview.md) for
requirements.

### Request a visual change

Open **Controls → Expression**, choose one of the expressions offered by the
page, and select **Apply expression**. Robot State, Visual Source and Overlay
are separate controls. Loading the Controls page does not itself send a command.
Current values and a result message appear with each control. Local or higher
priority behavior can temporarily affect the displayed face.

### Change settings safely

Use the focused Settings page for the feature you need. **Save** validates and
stores changes; it does not automatically restart PHOS. Some settings apply
immediately, while others are listed as pending restart in Diagnostics. Use
**System Actions → Reload configuration** only for settings documented as
reloadable. **Restart PHOS** is available only under the supported managed
service and interrupts the runtime; it does not reboot the Pi. See
[Save, reload, restart](web-administration.md#save-vs-reload-vs-restart-phos).

## Save, reload, restart

Save validates and persists configuration; activation depends on the setting's
documented policy. Reload applies only registered reload-safe settings.
Restart PHOS is available through the supported managed service and requires
confirmation; it does not reboot the Pi. For the authoritative operation
effects and exceptions, see [Save vs Reload vs Restart](web-administration.md#save-vs-reload-vs-restart-phos).

## Security and limitations

Use Web Admin only on a trusted local network. It uses HTTP, is not intended for
public Internet access, and does not provide encrypted transport. Sessions and
form actions are protected by the administrator login and CSRF checks. See the
[manual](web-administration.md) for password, security and recovery details.
