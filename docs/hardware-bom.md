---
hide:
  - toc
classes:
  - phos-home
---

# Hardware Bill of Materials (BOM)

This is the canonical purchasing and selection guide for the documented PHOS
hardware paths. It separates the local eyes-only baseline from optional
features. A listed part with automated test coverage is not thereby physically
validated; validation status is stated per row.

For the user-facing capability matrix and modular configuration examples, see
[Hardware & sensors](hardware-overview.md). For exact wiring, addresses and
electrical checks, see the [technical hardware reference](hardware.md).

## Required base hardware

| Component | Required or optional | Supported specification or model | Quantity | Enables / dependency | Validation status and reference |
|---|---|---|---:|---|---|
| Raspberry Pi | Required | Raspberry Pi 3 is the documented target. Exact board revision is not recorded. Pi 4/5 are not established as supported. | 1 | Runs the local PHOS runtime. Requires a graphical desktop for the face display. | **HARDWARE VERIFIED** at project-baseline level; exact board revision and reproducible test record are not present. See [Build PHOS](build-phos.md). |
| Display | Required | Reference display: 5-inch, 800×600. Exact model, interface and power arrangement are not recorded here. | 1 | Renders PHOS eyes and interface through the operating system graphical desktop; no panel-specific PHOS driver. | **HARDWARE VERIFIED** at project-baseline level; alternative display models/interfaces are **NOT VERIFIED**. See [Hardware & sensors](hardware-overview.md). |
| Boot storage | Required | Raspberry Pi OS-compatible boot media. A 16 GB or larger Class 10 microSD is a planning recommendation, not an enforced or physically verified minimum. | 1 | Holds the OS and PHOS checkout/models. Capacity depends on installed packages and optional local models. | **UNKNOWN** minimum capacity; see [installation](installation.md). |
| Power supply and required cables | Required | Supply and cable suitable for the selected Raspberry Pi and attached load. Exact rating/model is not recorded. A display may require separate power according to its own specification. | As required by selected Pi/display | Powers the base hardware. Do not infer the supply specification for an unidentified display or Pi revision. | **UNKNOWN** exact reference supply. Select from the actual board/display documentation. |

Network access is needed during the documented install/update process. Access
from another host for Web Admin or an MCP client also needs a suitable local
connection. After installation, local eyes do not require a continuous Internet
connection. External services such as cloud speech providers do require their
own network access.

## Optional hardware

| Component | Required or optional | Supported specification or model | Quantity | Enables / connection or dependency | Validation status and reference |
|---|---|---|---:|---|---|
| Raspberry Pi Camera | Optional | Raspberry Pi Camera supported by Picamera2/libcamera. Exact module and ribbon revision are not recorded; arbitrary USB/CSI camera support is not established. | 1 camera; ribbon as required by selected parts | Configured Vision features such as face tracking, anonymous presence/attention, and camera observations. Vision must be enabled. | **HARDWARE VERIFIED** for the project-reported Pi Camera/face-tracking baseline; exact camera model and alternative compatibility **UNKNOWN**. See [Vision](vision.md). |
| Touch-capable display/input | Optional | Input recognized by the graphical desktop; exact panel/touch controller is not recorded. | 1 if touch is wanted | Local touch gestures. Touch input is not required for eyes or base runtime. | Automated touch-path tests exist; exact physical touch panel is **NOT VERIFIED**. See [Build PHOS](build-phos.md). |
| Microphone | Optional | USB microphone was used for the documented Raspberry Pi 3 capture validation; exact model is not recorded. Other audio input must be recognized by the configured capture provider. | 1 | Finite speech capture/STT. Local commands additionally need command execution enabled. Local Vosk requires its model; Cartesia STT requires the external service and credential. No continuous listening. | **HARDWARE VERIFIED** for a USB microphone capture path on Pi 3; device model not recorded. See [Voice](voice.md) and [Voice commands](voice-commands.md). |
| Audio output device / speaker | Optional | Output recognized by the selected ALSA or PipeWire playback path. Exact speaker/device is not recorded. Passive speakers need a suitable amplifier as specified by their manufacturer. | 1 output path/device | TTS playback, independently configurable from microphone input. Local Piper needs its package and model; Cartesia/ElevenLabs need external services and credentials. | Current-state records physical TTS validations; exact output device/model and wiring are **UNKNOWN**. See [TTS](tts.md). |
| BME280 breakout | Optional | BME280 on Pi I²C bus 1 at configured address `0x76` or `0x77`; use a breakout whose supply/logic is compatible with the Pi. | 1 | Temperature, relative humidity and station pressure. Requires I²C, selected BME280 provider and optional environmental dependencies. | **AUTOMATED TEST VERIFIED**; actual breakout, wiring, address, accuracy and Pi field operation are **NOT VERIFIED**. See [Hardware](hardware.md#environmental-sensors). |
| BMP280 breakout | Optional | BMP280 on Pi I²C bus 1 at configured address `0x76` or `0x77`; use a breakout whose supply/logic is compatible with the Pi. | 1 | Temperature and station pressure; it has no humidity measurement. Requires I²C, selected BMP280 provider and optional dependencies. | **AUTOMATED TEST VERIFIED**; actual breakout, wiring, address, accuracy and Pi field operation are **NOT VERIFIED**. See [Hardware](hardware.md#environmental-sensors). |
| MPU-6050 / GY-521 breakout | Optional | MPU-6050 on Pi I²C bus 1, configured at `0x68` or `0x69`; verify the specific breakout's supply and logic requirements. | 1 | Acceleration, angular velocity and PHOS-interpreted motion/tilt. Requires I²C, enabled IMU provider and `smbus2`. | **AUTOMATED TEST VERIFIED**; exact board, mounting and physical operation are **NOT VERIFIED**. See [Hardware](hardware.md#inertial-sensor). |
| ESP32 controller and USB data cable | Optional | Controller running the supported PHOS companion firmware implementing `phos-hw` v1. The repository does not validate every ESP32 board or arbitrary firmware. | 1 controller; 1 cable | Required for the documented controller-backed ENS160/AHT21 sensors and WS2812B output. Configure the serial device and enable the controller. | Protocol/service paths are **AUTOMATED TEST VERIFIED**; selected board/firmware and field integration remain **NOT VERIFIED**. See [controller reference](hardware-controller.md). |
| ENS160 + AHT21 | Optional | One sensor of each type on the ESP32 I²C bus; documented addresses are ENS160 `0x53` or `0x52`, AHT21 `0x38`. | 1 each | Controller-backed TVOC, AQI-UBA, estimated eCO₂, and temperature/humidity; requires the enabled ESP32 controller and reference firmware. eCO₂ is not direct CO₂. | **AUTOMATED TEST VERIFIED**; physical modules, bus wiring, compensation and readings are **NOT VERIFIED**. See [Hardware](hardware.md#ens160-and-aht21-through-the-esp32-controller). |
| WS2812B addressable RGB LED ring | Optional | WS2812B ring advertised by the active controller firmware; firmware selects the data output, pixel count and channel mapping. | 1 ring | Controller-backed semantic LED output. Requires ESP32, compatible firmware, active serial session, and advertised LED capability. | **AUTOMATED TEST VERIFIED** for protocol/arbitration; exact ring, pin, count, power and physical behavior are **NOT VERIFIED**. See [Hardware](hardware.md#ws2812b-rgb-led-ring). |

## Conditional accessories

| Accessory | When needed | Selection notes | Validation status / reference |
|---|---|---|---|
| Display power adapter and cable | If required by the selected panel | Follow that display's manufacturer specification; its requirement cannot be determined without the exact panel. | Exact reference arrangement **UNKNOWN**. |
| Camera ribbon/cable | If required by the selected supported Pi Camera | Match the connectors on the camera and selected Pi revision. The exact reference parts are not recorded. | Exact reference parts **UNKNOWN**. |
| Breakout jumpers/connectors and mounting | For local I²C sensor add-ons | Match the exact board labels, schematic, connector and mounting orientation. Verify shared-bus address compatibility. | Assembly is installation-specific; physical configuration **NOT VERIFIED**. |
| USB data cable for ESP32 | Only when using the external controller | A charge-only cable is insufficient; use a cable that exposes the controller's serial interface. | Protocol path automated-tested; selected cable **UNKNOWN**. |
| LED supply, data level shifter and data-line protection | Only when required by the fitted ring/controller | Size and connect according to the actual ring and firmware/controller specifications. Keep LED current off Pi GPIO. Grounds and signal conditioning must follow the actual hardware documentation. | Exact ring supply and level-shifter configuration **NOT VERIFIED**; see [LED electrical considerations](hardware.md#electrical-considerations). |
| Enclosure, mounts and additional power distribution | As needed for the chosen physical assembly | Choose for the exact display, boards, cables, ventilation and power arrangement. No official enclosure or kit is specified. | User-selected; no project validation claim. |

## Modular build combinations

These combinations are examples, not named PHOS product editions. Add-ons are
independent unless a dependency is stated.

| Configuration | Add to the required base | Dependency |
|---|---|---|
| Eyes-only base | Nothing beyond required base hardware | Active graphical desktop. No external AI agent, camera, microphone, speaker, sensor, ESP32 or LED ring is required. |
| Vision | Supported Raspberry Pi Camera | Picamera2/libcamera software and the desired Vision setting enabled. |
| Voice input | Microphone | Voice capture and STT configured; local Vosk model or external STT service as selected. Local command execution is separately opt-in. |
| Voice output | Audio output device/speaker | TTS provider and playback configured; local Piper model or external synthesis provider as selected. |
| Local environmental or motion sensing | BME280/BMP280 or MPU-6050/GY-521, independently or together | Pi I²C bus and each corresponding provider enabled; check actual breakout and address compatibility. |
| Controller sensors | ESP32, compatible firmware, ENS160 and AHT21 | Controller serial enabled; both sensors attach to the ESP32 bus. |
| Controller-backed LED output | ESP32, compatible firmware and WS2812B ring | Active `phos-hw` v1 serial connection and advertised LED capability; conditional LED power and signal accessories depend on the ring. |

## What is not established

- No model-specific Raspberry Pi 4 or Pi 5 support is recorded. Broad installer
  architecture checks do not establish board compatibility.
- The exact Raspberry Pi 3 board revision, display model/interface, storage
  minimum, base supply, camera model, microphone model and audio output device
  are not captured as a reproducible reference parts list.
- A software adapter or automated test does not establish physical support for
  a breakout, wiring arrangement, sensor accuracy, long-term reliability or
  simultaneous operation with the display.
- The full installer is documented for Raspberry Pi OS with desktop and
  Python 3.11+, while package metadata and installer checks have the unresolved
  policy discrepancy tracked as PHOS-DOC-003. The separate YAML transfer issue
  PHOS-DOC-002 is also unresolved. See the [installation guide](installation.md)
  and the remediation report; do not treat this BOM as a fresh-install test.

The detailed technical wiring map is maintained in [Hardware](hardware.md).
The modular overview diagram is in [Hardware & sensors](hardware-overview.md).
