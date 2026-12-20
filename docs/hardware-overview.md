---
hide:
  - navigation
  - toc
classes:
  - phos-home
---

# Hardware & sensors

[![Supported native Pi, phos-hw, MQTT and ESPHome observation paths converge on PHOS provider boundaries](assets/diagrams/universal-connectivity.svg){ .phos-diagram }](assets/diagrams/universal-connectivity.svg)

The diagram shows supported integration paths, not compatibility with arbitrary
boards or controllers. MQTT and ESPHome observations require explicit mapping
and authorization. The Native API path is read-only; controller output is
limited to supported `phos-hw` capabilities. See
[connectivity architecture](architecture/universal-connectivity.md) and each
provider guide for implementation and verification status.

## Start with the local face

The documented eyes-only baseline is a **Raspberry Pi 3**, an attached
**800×600 display**, boot storage, suitable power, and an active graphical
desktop. The display is part of the running PHOS experience; a camera,
microphone, speaker, sensors, ESP32 and LED ring are add-ons. Exact Pi revision,
display model, display connection, storage minimum and power-supply rating are
not recorded as a verified parts list. Raspberry Pi 4 and 5 have no
model-specific support or hardware validation recorded here.

A USB microphone is included in the documented physical reference build for
voice work, but microphone hardware is not required for the eyes-only base.

PHOS renders through the operating system's graphical desktop and has no
panel-specific driver. Touch gestures additionally require touch input that the
desktop recognizes; touchscreen input is not required for the base display.
See the [Hardware BOM](hardware-bom.md) for what to obtain and the
[installation guide](installation.md) for software prerequisites and setup.

## Hardware capability matrix

Choose only the hardware for the capabilities you plan to use. Optional
subsystems are disabled by default in the supplied configuration. A compatible
external AI agent is optional software; it does not replace missing physical
devices or enable their features.

For networked ESPHome sensor devices, PHOS supports both MQTT through a broker
and a separate encrypted Native API connection. See the [ESPHome Native API
guide](esphome-api.md) and [MQTT external-device guide](external-devices.md)
for the distinct setup paths.

| Hardware component | Required for base PHOS | Additional capabilities | Other requirements |
|---|---|---|---|
| Raspberry Pi 3, boot storage, display and suitable power | Yes | Runs PHOS and its animated face | Active graphical desktop. The 5-inch 800×600 display is the documented reference; exact board revision, panel model, storage minimum and supply rating are not recorded. |
| Touch-capable display/input | No | Local tap, swipe and other supported touch gestures | Input must be recognized by the graphical desktop and touch must be enabled. The exact reference panel's touch hardware is not identified. |
| Raspberry Pi Camera supported by Picamera2 | No | Configured face tracking, anonymous presence/attention, optional expression observations and camera features | Vision configuration and Raspberry Pi OS Picamera2/libcamera support. No claim is made for arbitrary USB cameras or every CSI module. See [Vision](vision.md). |
| Microphone | No | Explicit voice capture and speech recognition; supported local voice commands can use the transcript | Enable voice and configure an STT provider. Local Vosk needs its separately installed model; Cartesia STT needs its external service and credential. Command execution is separately opt-in. No continuous listening is provided. |
| Audio output device / speaker | No | TTS playback, including supported agent-requested speech | Enable TTS, configure a synthesis provider and a supported ALSA or PipeWire output. Local Piper needs its model; Cartesia and ElevenLabs need their external service and credentials. Input and output can be configured independently. |
| BME280 or BMP280 breakout | No | Local temperature and pressure; BME280 also supplies humidity | Optional provider, Pi I²C bus 1, I²C enabled, configured address and environmental package. BMP280 does not measure humidity. |
| MPU-6050 / GY-521 breakout | No | Local acceleration/angular-velocity readings and interpreted motion/tilt behavior | Optional IMU provider, Pi I²C bus 1, I²C enabled and configured address. Mounting and board-specific electrical details must be checked. |
| ESP32 controller with supported `phos-esp32` firmware | No | Controller-backed ENS160/AHT21 readings and controller-mediated LED output | Enable and configure the serial `phos-hw` v1 connection. The reference firmware is optional; arbitrary ESP32 boards/firmware are not automatically compatible. |
| ENS160 and AHT21 | No | Controller-backed air-quality and temperature/humidity context | Both sensors connect to the ESP32 I²C bus and require the enabled controller. ENS160 eCO₂ is an estimate, not direct CO₂. |
| WS2812B addressable RGB LED ring | No | PHOS-resolved semantic LED signals and behaviors | ESP32 with firmware advertising LED capability, configured ring, and conditional external power/level shifting according to the actual ring. The Pi does not drive the ring directly. |

For supported parts, quantity, selection notes and validation status, see the
[canonical BOM](hardware-bom.md). Detailed interfaces, wiring and electrical
checks remain in [Hardware](hardware.md), the
[controller reference](hardware-controller.md), and subsystem guides.
Network-connected MQTT sensors are an additional external-device option; see
[External Devices — MQTT & ESPHome](external-devices.md).

## Modular configurations

These are descriptive combinations, not official product editions. Add-ons
can be combined where their interfaces and configuration allow.

### Minimum configuration

Use the Raspberry Pi 3, graphical desktop, reference display, boot storage and
suitable power. This supports local eyes and local runtime behavior without a
camera, microphone, speaker, sensor, ESP32 or external AI agent.

### With Vision

Add a Raspberry Pi Camera supported by the installed Picamera2/libcamera
stack, then enable the relevant Vision feature. Camera model and alternative
camera compatibility are not specified by the recorded hardware evidence.

### With voice input or output

For voice input, add a microphone and configure voice capture plus an STT
provider. For speech output, add an audio output device and configure TTS and
playback. These paths are independent; using both requires both hardware paths.
Local models and external providers have different software, model, network and
credential requirements; see [Voice](voice.md) and [TTS](tts.md).

### With local environmental or motion sensors

Add a BME280 or BMP280, or an MPU-6050/GY-521, to the Raspberry Pi I²C bus as
appropriate. Enable and configure each provider. These modules can be combined
only when the actual bus addresses and wiring are compatible. Their exact
breakout wiring and physical operation must be verified on the assembled
hardware.

### With an external controller and LEDs

Add an ESP32 running the supported reference `phos-esp32` firmware and connect
it to the Pi over USB serial using `phos-hw` v1. This is required for the
documented ENS160/AHT21 controller sensors and WS2812B LED output. The controller
is not required for base PHOS or the direct Pi I²C sensor options. Check the
actual ring's power and signal requirements before connecting it.

## Modular hardware diagram

The diagram distinguishes required base components from optional devices and
labels the software/data interface where one is documented. It is not a wiring
or power-distribution diagram; use the technical references before assembly.

```mermaid
flowchart LR
  subgraph base["Required base configuration"]
    power["Suitable power"] --> pi["Raspberry Pi 3<br/>boot storage"]
    pi -->|graphical desktop| display["Display<br/>reference 800 × 600"]
  end

  subgraph addons["Optional hardware"]
    camera["Pi Camera supported by Picamera2"]
    mic["Microphone"]
    audio["Audio output / speaker"]
    local["BME280 / BMP280<br/>MPU-6050"]
    esp["ESP32<br/>supported phos-esp32 firmware"]
    air["ENS160 + AHT21"]
    ring["WS2812B LED ring<br/>conditional separate power"]
  end

  camera -. "configured Vision" .-> pi
  mic -. "configured voice input" .-> pi
  pi -. "configured speech playback" .-> audio
  local -. "Pi I²C bus 1" .-> pi
  pi <-->|"USB serial · phos-hw v1"| esp
  air -. "ESP32 I²C bus" .-> esp
  esp -. "firmware LED output" .-> ring
```

For pinouts, addresses, power and module-specific checks, use the
[technical hardware reference](hardware.md). It distinguishes documented
connections from the exact assembly evidence that remains to be collected.
