---
hide:
  - toc
classes:
  - phos-home
---

# PHOS installation on Raspberry Pi

> **Current air-quality installation:** ENS160 and AHT21 are wired to the ESP32 I2C bus, not Raspberry Pi I2C. ENS160 uses `0x53` or `0x52`; AHT21 uses `0x38`. Verify supply, logic levels, common ground and serial JSONL telemetry. The controller publishes estimated eCO2, TVOC, AQI-UBA 1–5, ENS160 validity/compensation and AHT21 temperature/humidity. After reconnect, the Pi requires fresh usable telemetry; historic readings are not revived.

## Reproducible installation from this checkout

The documented full-install baseline is Raspberry Pi OS **with a graphical
desktop**, Python 3.11 or newer and an 800×600 display on a Raspberry Pi 3.
Tk needs an active graphical display (XWayland on a Wayland desktop). Raspberry
Pi OS Lite alone is insufficient for the eye renderer. The exact Raspberry Pi
OS release is not pinned in this repository. The installer checks a Debian-like
OS and `armv7l` or `aarch64`, but those broad checks do not establish support for
every accepted distribution, board or Python version. CI uses Python 3.11;
repository hardware reports do not establish a complete Python-version matrix.
Package metadata requires Python 3.11 or newer. The unified installer installs
all extras and therefore enforces Python 3.11+ before
creating or reusing its virtual environment. Its smoke check imports
`aioesphomeapi` and `zeroconf` because that complete installation includes
ESPHome. The recommended production launch is the user systemd service below;
terminal launch is for diagnostics.
These instructions use the desktop user's `~/phos` (`/home/pi/phos` for user `pi`).
The physical reference build also documents a microphone, but audio hardware is
optional for the eyes-only baseline.

For the eyes-only baseline, the required physical components are the Raspberry
Pi 3 and an attached 800×600 display; the operating system must provide an
active graphical desktop. A network connection is needed for installation and
updates, but not for local eyes after installation. These additional components
are optional and are needed only for the corresponding feature:

| Optional component | Feature that needs it |
|---|---|
| Pi Camera | Face tracking, expression observation, camera snapshots and other configured camera features. |
| Microphone | Voice capture, VAD and STT. |
| Speaker/audio output | Audible TTS playback. |
| BME280 or BMP280 | Local I²C temperature/pressure observations. |
| MPU-6050 / GY-521 | Acceleration and angular velocity interpreted as supported motion/tilt states. |
| ESP32 controller; ENS160/AHT21 sensors as fitted | Controller-backed air-quality, temperature and humidity observations. |
| WS2812B LED ring | Optional semantic light output through the ESP32 controller. |

This checkout has no active CCS811 provider or configuration, although
historical records and the installer completion summary still mention CCS811.
Do not select a CCS811 based on those references. PHOS-DOC-009 remains
unresolved pending reconciliation of the implementation history and current
source. See the [hardware capability matrix](hardware-overview.md#hardware-capability-matrix),
[hardware BOM](hardware-bom.md) and [hardware reference](hardware.md) for
current components, wiring, power and feature-specific prerequisites. Python packages
for optional features may still be installed by the unified `.[all]` installer;
physical hardware remains optional.

This is a reproducible source/dependency procedure for the checked-out source,
not a frozen OS image. Record `cat /etc/os-release`, `uname -m`,
`python3 --version` and apt package versions with your setup notes. See
[current state](current-state.md) and the
[roadmap](roadmap.md) for implementation details and planned work.

## Recommended: unified installer

This is the official end-user installation procedure. `run_pi.sh`, described
below, is a separate development deployment helper.

On the Pi, as the desktop user:

```bash
cd ~
git clone https://github.com/phosairobot/phos.git phos
cd ~/phos
./scripts/install-phos.sh
```

Use an audited commit when one is available. The source checkout already
contains `config/phos.yaml`; do not create an incomplete configuration file.
The installer checks for a Debian-like platform and supported ARM architecture,
installs APT packages, creates `.venv` only when it does not already exist,
installs `.[all]`, downloads and verifies the local ONNX model, runs a fixed
import smoke check and runs `pip check`. It does not initialize or merge user
configuration and does not start the service. `RuntimeConfig.from_file()` in
the smoke check fails if the canonical config is missing or invalid, so the
script does not print its completion message in that case. These are
software-only checks; they do not require connected hardware. OpenCV DNN loads
ONNX directly: **onnxruntime, TensorFlow and PyTorch are not required**.

The smoke check imports `tkinter`, `RPi.bme280`, `boto3`, `bmp280`, `cv2`,
`flask`, `rpi_ws281x`, `smbus2`, `aioesphomeapi`, `zeroconf` and `Picamera2`
without checking whether their corresponding features are enabled. This can
block a minimum eyes-only setup when an optional module is unavailable.

The APT packages are `build-essential`, `ca-certificates`, `git`, `i2c-tools`,
`libcap-dev`, `opencv-data`, `python3-dev`, `python3-opencv`,
`python3-picamera2`, `python3-pyaudio`, `python3-smbus`, `python3-tk`, `python3-venv`,
`rpicam-apps`, and `wget`.
`.[all]` includes Web Admin/Remote API, Vision, voice (Vosk, Piper, Cartesia,
and ElevenLabs integrations), AWS, environmental sensing, IMU, LED-ring,
USB/serial controller Python support, and optional ESPHome Native API/mDNS
support (`aioesphomeapi` and `zeroconf`). ESPHome remains disabled unless it is
explicitly configured.

The optional controller transport uses `pyserial` (included by `.[all]`; install
`.[hardware-controller]` for that dependency alone). It is disabled by default;
configure a specific serial device path in `hardware_controller.serial.device`.
PHOS does not perform USB-device discovery or poll controller sensors.

For a constrained installation that needs only ESPHome support in addition to
the base package, install the existing optional extra into the PHOS environment:

```bash
.venv/bin/python -m pip install -e '.[esphome]'
```

This installs both the Native API client and the optional mDNS discovery library;
without the extra, ESPHome remains optional and reports dependency unavailability
rather than preventing PHOS from starting. The Web Admin currently supports
manual ESPHome onboarding; installing the discovery library does not expose
dynamic ESPHome discovery controls in the UI. See the
[ESPHome Native API guide](esphome-native-api.md).

### OpenCV provider invariant

On Raspberry Pi, PHOS intentionally uses the Raspberry Pi OS
`python3-opencv` package as its only `cv2` provider, inherited by `.venv`
through `--system-site-packages`. The Pi installation and `.[all]` must not
install `opencv-python`, `opencv-python-headless`, or an OpenCV contrib wheel:
those distributions overwrite the same `cv2` namespace and can leave Haar
cascades or binary modules mismatched. Workstation webcam support is a separate
optional `webcam` extra and must not be installed in the Pi system-site venv.
PHOS uses OpenCV for capture, Haar detection and DNN/ONNX processing, not
HighGUI windows; the face display is Tk.
The accepted PHOS runtime range is OpenCV `>=4.10,<5`; it is enforced by the
installer smoke check because the Debian package, rather than PyPI metadata,
owns that version selection. NumPy remains system/package-manager compatible;
PHOS does not pin or downgrade it. Python 3.13 satisfies the package's declared
base minimum, and the voice extra declares `audioop-lts` for that interpreter.
CI and the documented full Raspberry Pi installation baseline use Python 3.11;
Python 3.13 has not been established here as a complete hardware baseline.

If an earlier installation ran an affected `.[all]`, recreate the virtual
environment rather than uninstalling overlapping files in place:

```bash
cd ~/phos
deactivate 2>/dev/null || true
rm -rf .venv
./scripts/install-phos.sh
.venv/bin/python tools/check_opencv.py
```

The check prints the loaded `cv2` path/version and Haar-data path, and fails if
multiple known Python OpenCV distributions are visible or the face cascade
cannot load.

### Advanced/manual installation

For contributors or constrained deployments, install the same supported runtime
manually:

```bash
sudo apt update
sudo apt install -y build-essential ca-certificates git i2c-tools libcap-dev opencv-data python3-dev python3-opencv python3-picamera2 python3-pyaudio python3-smbus python3-tk python3-venv rpicam-apps wget
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/python -m pip install -e '.[all]'
```

Then validate the canonical configuration and installed dependencies:

```bash
.venv/bin/python -c "import robot; from robot.config import RuntimeConfig; RuntimeConfig.from_file(); print('PHOS configuration ready')"
.venv/bin/python -m pip check
```

## Development deployment helper

`run_pi.sh` is a site-specific development utility, not the official end-user
installer. It uses SSH and rsync to transfer source, scripts, metadata,
deployment files, documentation and protocol-test files to a fixed Pi host. It
does not install dependencies, validate the deployed configuration or restart
PHOS. It seeds the checkout's `config/phos.yaml` only when the destination has
none of `phos.yaml`, `phos.yml` or `phos.json`. Thus a destination containing
only `phos.yml` or `phos.json` skips YAML seeding, while `deploy/phos.service`
starts with `config/phos.yaml`. It neither migrates nor chooses among those
legacy formats. The fresh-template copy fails if the source template is
missing. No remote workaround for the legacy-only case has been verified; the
explicit JSON migration tool applies when the source JSON and PHOS checkout are
available together, and preserves the JSON source.

## Display check

The display demo needs the graphical desktop and display, but does not need a
camera. Run it before starting the service:

```bash
.venv/bin/python src/robot/ui/demo.py
```

In the eye demo use `1`–`5` for expressions, arrows for gaze and `q` to exit.

## Optional camera check

Skip this section for an eyes-only installation. If a camera is connected and
you plan to enable face tracking or another camera feature, test it from the Pi
desktop before enabling that feature:

```bash
rpicam-hello --timeout 5000
```

Close the camera test before PHOS acquires the camera. Resolve camera
connection/desktop permission problems only when configuring camera features;
they do not block an eyes-only startup. Camera packages and setup follow
[Raspberry Pi's supported camera documentation](https://www.raspberrypi.com/documentation/computers/camera_software.html).

## Configure PHOS and Web Admin

Edit `~/phos/config/phos.yaml`. The default display shows animated eyes;
face tracking, expression processing, camera preview, environmental sensors
and Web Admin are disabled. Keep the complete canonical file, including
inactive provider settings and
`vision.camera_preview`. The loader provides only specific compatibility
defaults for selected older files; it is not a general partial-file merge.
Paths inside the active configuration resolve relative to its directory. YAML uses
spaces for indentation; scalar values must retain their intended types. YAML is
the sole supported editable format. Migrate a legacy configuration explicitly
before startup; PHOS does not read JSON configuration files.

For trusted-LAN administration set `web.enabled` to `true` and `web.host` to the
Pi's LAN address or `0.0.0.0`; default port is 8080. No provider or password
secrets belong in configuration. Validate before any camera/display startup:

```bash
cd ~/phos
PYTHONPATH=src .venv/bin/python -c "from robot.config import ConfigRepository; ConfigRepository().load(); print('Configuration valid')"
```

Enable gaze with `vision.face_tracking_enabled: true`. Enable the local display
picture-in-picture with `vision.camera_preview.enabled: true` (it is **not a web
video stream**). Keep expressions off until choosing one provider below.

Voice and TTS are disabled by default. The installed `.[all]` extras provide
Local/Vosk STT, Local/Piper TTS, and optional Cartesia/ElevenLabs integrations;
models, provider selection, and audio settings remain configuration-driven.
Configure cloud credentials only through the write-only Web Admin Credentials
page or `SecretsService`, never in YAML. See [voice](voice.md) and [TTS](tts.md)
for the provider-specific setup and physical-validation limits.

## Local ONNX expression model

On an installed workstation, open **Runtime → Expression** in Web Admin and
choose **Download verified model**. PHOS downloads only the built-in OpenCV Zoo
MobileFaceNet FP32 artifact after that explicit action, verifies its pinned
artifact SHA-256, checks that the installed OpenCV DNN provider can load it, and
stores it under the persistent PHOS data directory:
`<PHOS data directory>/models/expression/`. The matching Apache-2.0 license and
model attribution are stored beside it. This location is independent of the
working directory and Python environment, and survives PHOS upgrades. The model
is optional and is not included in the standard package. Downloading it does not
enable camera capture or expression recognition.

The model download requires network access. If the machine is offline, the
download action reports that it could not reach the trusted source and can be
retried later. A custom model path is preserved. Configure a custom local model
through the existing `expression.local` settings and retain its matching labels
and preprocessing; no arbitrary URL or destination is accepted by the managed
download action. The verified model has SHA-256
`4f61307602fc089ce20488a31d4e4614e3c9753a7d6c41578c854858b183e1a9` and is
licensed under Apache-2.0 by OpenCV Zoo. Model accuracy limitations are recorded
in [model evaluation](vision-model-evaluation.md).

On Raspberry Pi, the existing installer continues to download and verify the
model at the existing repository-relative location. Existing configurations and
the manual source-install procedure remain unchanged. For a manual Pi/source
installation, prepare it with:

```bash
cd ~/phos
mkdir -p models/expression
wget -O models/expression/facial_expression_recognition_mobilefacenet_2022july.onnx \
  https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/facial_expression_recognition/facial_expression_recognition_mobilefacenet_2022july.onnx
echo '4f61307602fc089ce20488a31d4e4614e3c9753a7d6c41578c854858b183e1a9  models/expression/facial_expression_recognition_mobilefacenet_2022july.onnx' | sha256sum -c -
wget -O models/expression/opencv-zoo-LICENSE \
  https://raw.githubusercontent.com/opencv/opencv_zoo/main/LICENSE
```

Stop if the checksum differs. Set `expression.enabled: true` and
`expression.provider: "local"`; retain the supplied model path, labels and
preprocessing. No AWS dependency is needed. The candidate's recognition quality
is not established; read [model evaluation](vision-model-evaluation.md).
Keep neutral reactions disabled until calibrated. Revalidate the active
configuration source.

## Optional NanoDet object-awareness model

Object awareness is disabled by default and never downloads a model during
installation or startup. On workstation installs with the `webcam` extra,
open **Runtime → Vision → Object Recognition** in Web Admin and choose
**Download verified model**. PHOS accepts only the pinned OpenCV Zoo NanoDet
`NanoDet-m-plus-1.5x_416` FP32 ONNX artifact, verifies SHA-256
`4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186`, checks
that OpenCV DNN can load it, and stores the model and Apache-2.0 attribution in
`<PHOS data directory>/models/object_awareness/`. The download is explicit,
persists across package upgrades, and does not enable Object Awareness or the
camera. Enable Object Awareness separately in the same section. Its authorized
MCP operation remains on-demand and requires `read_perception`; it reuses the
existing VisionPipeline camera frame and does not record or upload images.

Existing custom model paths are preserved. Raspberry Pi and source deployments
can continue using their existing configured model locations; no model is
moved or replaced. The managed model is optional and is not included in the
Python distribution. A network connection is required to download it. See
[MCP](mcp.md#object-awareness) for the model license, on-demand behavior, and
error contract.

## Start PHOS

For a first foreground check from the desktop:

```bash
cd ~/phos
PYTHONPATH=src .venv/bin/python -m robot.main --config config/phos.yaml
```

Check that the startup version matches `robot.__version__` and that the logged configuration path is the file you
edited. A source version does not by itself establish a published release; check
the repository's release/tag history when that distinction matters. Escape leaves fullscreen; Ctrl+C stops
this process before installing/starting the production service below.

When web is enabled, open `http://<PI-LAN-IP>:8080/`, enter `phos`, set a different
12–256 character password, then log in again. There is no username. Password
changes revoke all sessions. Use the [administration manual](web-administration.md)
for domain editing, validation, recovery and trusted-LAN HTTP limitations.

## Managed startup and browser restart

The **recommended production launch** is `deploy/phos.service`, a user systemd
service running with the desktop user's camera/display/file permissions. No root
service, sudo endpoint or adapter-owned shell command is involved. From a terminal
**in that user's Pi graphical desktop**, after stopping any foreground PHOS:

```bash
cd ~/phos
mkdir -p ~/.config/systemd/user
cp deploy/phos.service ~/.config/systemd/user/phos.service
mkdir -p ~/.config/autostart
cp deploy/phos-session-env.desktop ~/.config/autostart/phos-session-env.desktop
systemctl --user daemon-reload
systemctl --user enable phos.service
journalctl --user -u phos.service -n 100 --no-pager
```

The unit uses `%h/phos`, `.venv/bin/python`, module execution, and the explicit
`%h/phos/config/phos.yaml` configuration path. Do not install it under
`/etc/systemd/system` or run it as root. The installed desktop autostart bridge
validates its own logind session (`Active=yes`, `Remote=no`, `Seat=seat0`, and
X11/Wayland) before importing that session's GUI variables and starting PHOS.
This binds the face to the physical local display, not an arbitrary user-manager
environment. The desktop file assumes the documented `/home/pi/phos` deployment;
for another desktop user, change its `Exec` path while retaining the same bridge.

Do not run the bridge from SSH. In particular, SSH X11 forwarding can supply
`DISPLAY=localhost:10.0` (or similar); it is rejected and cannot overwrite the
service target. After a local graphical login, confirm the bridge and service:

```bash
systemctl --user status phos.service
journalctl --user -u phos.service -n 100 --no-pager
```

Successful startup logs `PHOS DISPLAY: session_type=x11 display=:0
source=local-seat0` (the numeric display is discovered, not hardcoded). A missing
local graphical session leaves the service unstarted rather than opening Tk on an
SSH display. Direct execution of `src/robot/main.py` is unsupported because it
can shadow standard-library modules.

Operations:

```bash
systemctl --user restart phos.service
systemctl --user stop phos.service
systemctl --user start phos.service
journalctl --user -u phos.service -n 100 --no-pager
```

In Web Admin, **System actions → Reload configuration** applies logging level,
iris theme and every camera-preview setting. Supported Voice & Speech provider
and audio-output changes instead use live candidate activation and persistence;
other changed fields remain listed as restart-required. **Restart PHOS** requires confirmation, shuts down the runtime
and worker, exits with code 75 and lets systemd start the same entry point after
three seconds. Reconnect at the saved host/port and log in again. Disabling web
intentionally removes browser access. Manual launches cannot offer browser restart.
This never reboots the Pi.

Unexpected runtime or web-worker failure exits nonzero for systemd recovery.
The unit limits starts to three per 60 seconds and kills the entire service
control group on stop (20-second shutdown deadline). An explicit `systemctl stop`
does not restart it. Fix configuration/dependency/display errors before recovery:

```bash
systemctl --user reset-failed phos.service
systemctl --user start phos.service
```

The service marker `PHOS_SERVICE_MANAGED=1` plus systemd's `INVOCATION_ID` enables
browser restart; neither is a normal runtime setting. Do not set the marker in
manual launches. See [systemd service semantics](https://github.com/systemd/systemd/blob/main/man/systemd.service.xml).

## Optional AWS expression mode

Camera/OpenCV remain required. The unified installer already includes the
optional SDK; confirm its import with:

```bash
.venv/bin/python -c "import boto3; print('AWS SDK import OK')"
```

Configure credentials **outside the repository** using the
[standard Boto3 credential chain](https://docs.aws.amazon.com/boto3/latest/guide/credentials.html),
preferably the service user's `~/.aws/credentials` and `~/.aws/config` or a role.
Protect credential files with owner-only permissions. The default shared profile
needs no shell environment import. The AWS account must allow
`rekognition:DetectFaces` in the selected supported region; no S3 access is needed.

For a named profile already configured for this desktop user:

```bash
export AWS_PROFILE=phos
systemctl --user import-environment AWS_PROFILE
systemctl --user restart phos.service
```

For externally supplied environment credentials, import only the existing names
needed by your session before service start/restart:

```bash
systemctl --user import-environment AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_DEFAULT_REGION
# Only when using temporary credentials:
systemctl --user import-environment AWS_SESSION_TOKEN
```

Do not put secret values in JSON, unit files, shell history or issue logs. The
service does not automatically inherit interactive shell variables. Region
precedence is `expression.aws.region`, `AWS_REGION`, then SDK settings
(`AWS_DEFAULT_REGION` or profile). PHOS does not load a `.env` file.

Set `expression.enabled: true`, `expression.provider: "aws"` and the non-secret
`expression.aws` policy. No ONNX model is required. Restart PHOS. **Selected facial
crops leave the Pi and are sent to AWS**. Import checks and automated tests make
no AWS calls. Test live AWS requests only with an authorized account.

Requests are single-flight, cached, rate-limited and backed off on error; they do
not silently switch providers. Diagnostics show sanitized latency/request counts.
Switching provider or disabling expressions requires restart. See
[Vision policy](vision.md#cloud-request-and-evidence-policy).

## Troubleshooting

- Missing `cv2`/`picamera2`: use the apt packages and the venv created with
  `--system-site-packages`; verify imports with `.venv/bin/python`.
- Missing image: confirm `vision.camera_preview.enabled`, the startup config
  path, and updated Python source; reload/restart. Check `phos.log` or journal for
  `Camera preview reload failed` or `Could not render camera preview`.
- Tk startup failure: launch/import DISPLAY and XAUTHORITY from the actual desktop
  session; SSH alone does not supply display authorization.
- No faces: check lighting/framing and `rpicam-hello` with PHOS stopped. Use
  `logging.expression_diagnostics` temporarily; restart to apply it.
- Config save/reload rejection: correct the complete schema and active model/log
  paths. Save alone never changes the running configuration.
- No browser after restart: use the newly saved address/port, check the journal
  and service start limit. Restart invalidates sessions.

Deprecated per-setting CLI overrides are still functional for compatibility;
production uses only `--config`. Supported eye and Vision diagnostic commands
remain available; no obsolete provider-specific JSON files are required.

## Optional environmental sensor

This is an optional PHOS 1.3.0 capability. Leave it
disabled until wired according to [hardware notes](hardware.md#bme280). Confirm
the breakout accepts 3.3 V power/logic; the exact board revision is not assumed.
With PHOS stopped, on Raspberry Pi OS as the desktop/service user:

```bash
sudo apt update
sudo apt install -y i2c-tools
sudo raspi-config nonint do_i2c 0
sudo usermod -aG i2c "$USER"
sudo reboot
```

Reboot ensures the I2C interface and desktop/user-service group membership take
effect. Alternatively enable **Interface Options → I2C** in `sudo raspi-config`.
See [Raspberry Pi configuration documentation](https://www.raspberrypi.com/documentation/computers/configuration.html).
After logging back into the desktop, stop PHOS before probing its bus:

```bash
systemctl --user stop phos.service
ls -l /dev/i2c-1
id -nG
i2cdetect -y 1 0x76 0x77
cd ~/phos
.venv/bin/python -m pip install 'RPi.bme280>=0.2.4,<0.3' 'bmp280>=1.0.0,<2' 'smbus2>=0.4,<1'
.venv/bin/python -m pip check
.venv/bin/python -c "import bme280, bmp280, smbus2; print('Environmental driver imports OK')"
```

For a foreground-only installation, stop the foreground process instead of the
systemctl command. The scan should show `76` or `77`; `--` means no response,
while `UU` means a kernel driver owns that address. Do not force competing access.
A responding address alone does not identify the chip: PHOS checks its chip
ID against the selected type (BME280 0x60, BMP280 0x58). Keep the bus at its default speed. No sudo is needed for the PHOS process.
If access is denied, confirm `i2c` membership and the device permissions after reboot.

The optional package extra is `.[environmental]` for both sensors; `.[bme280]`
and `.[bmp280]` install only the selected driver. Source launch uses the pip
dependencies above. [RPi.bme280](https://pypi.org/project/RPi.bme280/)
is a small pure-Python compensation/sampling driver using `smbus2`, without a
CircuitPython/graphics/numerical stack. It is an older library; the adapter is
isolated and target-Pi verification is still required.

RPi.bme280 0.2.4 always accesses humidity registers and has no BMP280 sampling
API. It is retained for existing BME280 behavior. BMP280 uses the small pure-Python
[Pimoroni bmp280](https://github.com/pimoroni/bmp280-python) 1.x driver (with
`i2cdevice`), passed the adapter-owned `smbus2.SMBus(1)`. Its forced-mode update
supplies temperature and pressure from one conversion. No CircuitPython, numeric
framework or second bus owner is introduced. Only the selected driver is imported.

For an existing config, first merge the required `sensors` object from the new
canonical file as described in [migration](development.md#environmental-configuration-migration).
In Web Admin → Sensors (or directly in the complete configuration), select type **BME280** or **BMP280**, set enabled to true,
choose the detected address, and set polling/stale timing. The canonical defaults
are maintained in `config/phos.yaml`. Save, validate and restart:

```bash
cd ~/phos
PYTHONPATH=src .venv/bin/python -c "from robot.config import ConfigRepository; ConfigRepository().load(); print('Configuration valid')"
systemctl --user restart phos.service
journalctl --user -u phos.service -n 100 --no-pager
```

Manual launch: `PYTHONPATH=src .venv/bin/python -m robot.main --config config/phos.yaml`.
Open **Web Admin → Sensors** and refresh the page to see current °C, % relative
humidity (BME280 only) and hPa, UTC last-update time, age and health. BMP280
humidity is null and shown as **Not supported**. The active type remains visible
when a different saved type is awaiting restart. Save alone changes only
the file; Reload leaves **all five** environmental fields pending for Restart PHOS.

Missing libraries, wrong address, absent hardware, invalid readings or I/O errors
make the sensor unavailable without stopping eyes/Vision/web. Retrying starts at
the polling interval, doubles to a maximum of 60 seconds (or the configured poll
interval if longer), and resets after success. Error warnings are limited to one
per minute; measurements are DEBUG-only. Old measurements are hidden immediately
after failure or when their age reaches the stale timeout. Last-update/age remain
visible. A slow I2C call occupies one worker only; no queue or replacement threads
accumulate. Shutdown waits at most one second for that worker; a stuck native
call is cleaned up when it returns or by process exit.

Hardware checks: verify the actual address and chip, compare the supported measurements
with a reference, check advancing timestamps over several polls, then test a
wrong address and recovery after correcting it/restarting. Power off before
changing wiring. Confirm eyes, camera and web remain responsive with a missing
sensor; confirm disable plus restart removes sensor bus activity. Record actual
module, wiring, Pi OS, readings and service logs.

### Missing BMP280 driver

If the journal reports `ModuleNotFoundError: No module named 'bmp280'`, install
the driver into the same Python environment used to run PHOS. On the Raspberry
Pi, for the documented installation:

```bash
cd ~/phos
.venv/bin/python -m pip install 'bmp280>=1.0.0,<2' 'smbus2>=0.4,<1'
.venv/bin/python -c "import bmp280, smbus2; print('Driver OK')"
```

The sensor service retries automatically after installation. To restart the
managed service explicitly:

```bash
systemctl --user restart phos.service
journalctl --user -u phos.service -n 100 --no-pager
```

For a manual launch, stop and rerun PHOS with the same virtual environment.
Selecting BMP280 in Web Admin does not install its optional Python dependency.
If imports succeed but the runtime still reports a missing module, check that
the service uses this virtual environment and checkout.

The sensor type in the warning is the active runtime selection. For BMP280,
the deployed `sensors.environmental` block must have `"type": "bmp280"` and
`"enabled": true`. Check the configuration path shown in Web Admin → System /
Status; a development-machine file may differ from the Pi's file. Saved sensor
configuration changes require Restart PHOS even though driver failures retry
automatically.

## Optional GY-521 / MPU-6050 IMU

PHOS reads the GY-521's MPU-6050 accelerometer and gyroscope on I2C bus 1. Stop
PHOS before wiring or probing the bus. Connect **VCC to 3.3 V**, **GND to GND**,
**SDA to GPIO2/pin 3**, and **SCL to GPIO3/pin 5**. Ensure the specific breakout
uses 3.3 V I2C logic. Leave INT/XDA/XCL unconnected. AD0 low is `0x68`; AD0 high
is `0x69`.

```bash
systemctl --user stop phos.service
i2cdetect -y 1 0x68 0x69
cd ~/phos
.venv/bin/python -m pip install 'smbus2>=0.4,<1'
.venv/bin/python -m pip check
```

Expect `68` or `69`; `--` means no response and `UU` means another driver owns
the device. The optional package extra is `.[imu]`. Merge the complete
`sensors.imu` block from `config/phos.yaml` into an existing configuration, then
enable it in **Web Admin → Sensors → GY-521 / MPU-6050 motion** (or set
`"enabled": true` directly). All four fields require **Restart PHOS**:

```bash
cd ~/phos
PYTHONPATH=src .venv/bin/python -c "from robot.config import ConfigRepository; ConfigRepository().load(); print('Configuration valid')"
systemctl --user restart phos.service
journalctl --user -u phos.service -n 100 --no-pager
```

The status panel shows acceleration X/Y/Z in m/s² and angular velocity X/Y/Z in
°/s, with timestamp, age and health. PHOS configures ±2 g / ±250 °/s and converts
the raw readings using factory scale factors. It does not calibrate mounting
offsets at startup: keep the robot still only when comparing baseline values, and
expect one acceleration axis to include gravity. The interpreter estimates tilt from gravity; no full orientation fusion is implemented. If other Pi I2C devices share bus 1, retain their documented
10 kHz `i2c_arm_baudrate` setting.

The motion interpreter prioritizes IMPACT, SHAKE, confirmed TILT, MOVING,
then STILL. Tilt no longer requires the movement metric to be below threshold.
It low-pass filters acceleration with a fixed 0.2-second time constant using
sample elapsed time, then normalizes the gravity vector. The existing
`tilt_threshold_m_s2` remains the enter setting, now measured as normalized
lateral/forward gravity component times standard gravity, independent of total
acceleration magnitude. Default 4.0 corresponds to about 24°;
`tilt_exit_threshold_m_s2` defaults to 3.0 (about 18°). A confirmed direction
holds until below exit; otherwise the largest component wins (lateral wins exact
ties). `confirmation_seconds` defaults to 0.3 for entry, direction changes and
exit. Brief vibration cannot confirm a tilt. At the default 0.05-second IMU poll
interval (20 Hz), a normal 35° tilt settles in roughly half a second. Existing
five-second polling deployments must change that setting and restart to obtain
this responsiveness. Slower polling necessarily limits confirmation speed.

Mounting is explicit: `lateral_axis` and `forward_axis` each select a distinct
signed sensor axis (`x`, `-x`, `y`, `-y`, `z`, `-z`). Defaults retain the old
X/Y convention: positive mapped lateral acceleration means TILT_RIGHT, negative
means TILT_LEFT; positive mapped forward means TILT_FORWARD, negative means
TILT_BACK. At level, both mapped components should be near zero, with gravity
on the unused axis. Verify by physically tilting right and forward; reverse signs
or swap axes as needed. No startup calibration assumes that the robot is level.
Diagnostic roll/pitch are `asin(mapped normalized lateral/forward)` in degrees:
approximate signed inclinations, not full Euler attitude or yaw. Upside-down
orientation is not distinguished. Sustained linear acceleration cannot be fully
distinguished from gravity by this accelerometer-only method; freefall-like
filtered magnitudes below 0.25 g do not provide tilt evidence.

Movement still compares filtered acceleration magnitude with gravity (default
1.5 m/s²); shake requires opposite high gyro samples (180 °/s); impact uses raw
total acceleration (25 m/s²). Both override tilt. The event cooldown (2 seconds)
does not delay stable state publication. All motion settings apply through Web
Admin → Sensors → GY-521 / MPU-6050 motion → Save → Reload configuration,
without reopening I2C. Reload clears pending tilt evidence and filter history.
Enable DEBUG logging temporarily to see `IMU motion` diagnostics at most once
per second: filtered acceleration, pitch/roll, movement metric, normalized
enter/exit thresholds, tilt candidate, winning classification/reason, confirmed
state and confirmation duration. MOVING explains whether gravity is too small
or tilt is below threshold; a pending tilt leaves the previous state visible
until confirmation completes.

To test motion interpretation on the Pi: rest level, tilt each direction about 35° and
hold one second, gently vibrate while holding tilt, then return level. Confirm
STILL → the correct TILT → STILL in status and diagnostics; level vertical
movement should produce MOVING. Verify mounting signs before assessing eye
reactions. Save/reload thresholds and confirm the provider is not reopened.

With visual reactions enabled, sustained tilt visibly moves pupils in the tilt
direction and remains active while tilt is observed. Defaults use 86% of the safe
gaze range. Horizontal tilt uses `imu_tilt_eye_asymmetry_strength` 0.18:
TILT*LEFT opens the left eye and closes the right by the same amount; TILT_RIGHT
mirrors it. Left/right use shared openness 1.12 before that split; forward and
back keep equal eyes at 1.23 and 0.82 respectively.
MOVING recenters pupils, opens to 1.16 and uses 0.63 reaction strength. SHAKE is
a 1.18-open, 0.88-strength surprised alert for 1.35 seconds; IMPACT is the
stronger 1.25-open, 1.0-strength alert for 1.0 second. Both hold for 55% of the
duration and then decay smoothly. Configure the eight `behavior.imu*\*` values in
Web Admin → Display & Appearance → Eye behavior, save and use **Reload
configuration**. Impact strength must remain greater than shake strength. The
base iris theme returns after an alert because the alert is temporary semantic
tint, not an appearance change.

To test motion effects on the display, enable the IMU and DEBUG logging, then confirm
that MOVING recenters the pupils, each held tilt produces the documented gaze
direction and mirrored eye-size change, SHAKE produces a clear amber surprised response and IMPACT is
visibly wider/brighter/stronger. Let each alert expire and verify the configured
iris theme returns. Confirm sleeping, speaking and error remain visually
authoritative over IMU intent.

On the Pi, verify the detected address and WHO_AM_I, stable six-axis
values, wrong-address recovery, a restart, and coexistence with every connected
I2C sensor. Record the board revision and wiring.

## Optional WS2812B RGB LED ring

Connect the WS2812B addressable RGB LED ring to the **ESP32 controller**.
The Pi sends semantic LED commands over `phos-hw` v1 USB/serial JSONL.
ESP32 firmware drives the data line, pixel ordering, LED count, and timing.

Build and flash the official [phos-esp32 firmware](https://github.com/phosairobot/phos-esp32)
using its instructions for your board and attached sensors/LED ring. Then
configure the PHOS serial connection below.

### Enable the serial controller

Edit these fields in the complete canonical `config/phos.yaml`; retain the
other configuration sections:

```yaml
hardware_controller:
  enabled: true
  transport: serial
  serial:
    device: /dev/ttyACM0
    baud_rate: 115200
    dtr: false
    rts: false
  reconnect:
    delay_seconds: 2
  heartbeat:
    interval_seconds: 5
    timeout_seconds: 15
```

Use the actual serial device and firmware baud rate. Ensure the PHOS user has
serial-device access and that the cable carries USB data. The installer includes
pySerial through the hardware-controller extra.

Keep `led_ring.enabled: false`. That separate legacy configuration block does
not enable or configure the ESP32 semantic LED path. Do not install a local LED
helper or use its pin/count settings for this build.

Start PHOS using the documented foreground or managed-service launch. In
Web Admin's Hardware Controller view, confirm a connected session and a fresh
`capabilities` report advertising LED support. The adapter recognizes
`led_count`, `led.count`, or `"led"` in a `capabilities` list; for example,
the controller may report:

```json
{"protocol":"phos-hw","version":1,"type":"capabilities","payload":{"led":{"count":12}}}
```

The example count describes the ring fitted to the controller; configure its
actual pin, count, and channel ordering in firmware. PHOS suppresses LED commands
until both connection and advertised capability are available.

### Check semantic output

Use a permitted MCP `phos_signal_user` request or the semantic Remote API signal
action. PHOS arbitrates the request and sends a bounded `set_led_animation`
command; the ESP32 executes it. Check that temporary signals expire and the
persistent intent returns, then reconnect the controller and confirm intent
reapplication after capability discovery.

Power the ring from an appropriately sized supply, share ground between ESP32
and LED supply, and use data-level shifting where the ring requires it. Refer to
the [hardware wiring notes](hardware.md#ws2812b-rgb-led-ring) and the
[controller protocol](hardware-controller.md) for message and direction semantics.

## Controller-backed ENS160 and AHT21

ENS160 and AHT21 are connected to the ESP32 shared I2C bus, not Raspberry Pi
I2C. ENS160 uses `0x53` (or `0x52`) and AHT21 uses `0x38`. The controller
publishes measurements and status through phos-hw v1 JSON Lines, so PHOS needs
no Pi-side driver, I2C setup, optional package, or migration for either device.

Use [phos-esp32](https://github.com/phosairobot/phos-esp32) for ENS160 + AHT21
telemetry; follow its build/flashing instructions and select the matching I2C
wiring. Verify ESP32 wiring and the serial controller connection. The Sensors
page reports `sensors.ens160` with estimated eCO2 (ppm), TVOC (ppb), AQI-UBA
(1–5), validity and compensation status, and `sensors.aht21` with controller
temperature and relative humidity. eCO2 is an estimate, not direct NDIR CO2.
During ENS160 startup or warm-up, and after disconnects, PHOS withholds unusable
gas values while independently fresh AHT21 and BMP280/BME280 values remain
available. A reconnect requires fresh telemetry for its new controller session.

### ENS160/AHT21 verification

Confirm the ESP32 controller is connected and advertises sensor capability, then
inspect Sensors status for fresh `sensors.ens160` and `sensors.aht21` records.
ENS160 gas values are usable only when validity and freshness permit them; AHT21
freshness is independent. Diagnose missing readings through controller serial
telemetry, ESP32 wiring and power, rather than Raspberry Pi I2C tools.
