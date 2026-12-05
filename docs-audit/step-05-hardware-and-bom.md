# PHOS Hardware Requirements, BOM and Modular Hardware — STEP 05

**Audit date:** 2026-12-03
**Repository:** `phosairobot/phos`, branch `refactor/review-documentation`
**Scope:** Hardware documentation and strictly limited hardware-prerequisite consistency corrections. This report is outside `docs/` and is not published by MkDocs.

## 1. Executive summary

The hardware documentation now identifies a single documented eyes-only baseline: Raspberry Pi 3, an active graphical desktop, the reference 5-inch 800×600 display, boot storage, and suitable power. Exact Pi revision, panel model/interface, minimum storage and base power-supply rating are not available as a reproducible tested parts list. Pi 4/5 model support is not established.

Optional camera, touch input, voice input, audio output, Pi I²C sensors, ESP32 controller sensors and LED output are separated from the base. The User Guide now has a hardware capability matrix, generic modular configurations and one high-level optional-hardware diagram. The BOM is consolidated in `docs/hardware-bom.md`; technical compatibility, wiring and validation status are in `docs/hardware.md`.

No hardware or software test was represented as physical validation. Project records support operational Raspberry Pi 3 display/eyes and Pi Camera face-tracking paths and a Pi 3 USB-microphone capture path, but exact component revisions are not recorded. Optional sensor/controller/LED paths have automated coverage; physical integration evidence remains incomplete. No confirmed unsafe electrical instruction was found in the reviewed hardware wiring guidance, but significant exact-module, power and connector details remain unverified.

The current checkout has no CCS811 provider, configuration field or test, although older current-state documentation and the installer summary mention CCS811. The installation hardware list was corrected to avoid claiming this part is currently supported. The installer and historical reports were not changed; PHOS-DOC-009 is reopened for reconciliation.

## 2. Hardware documentation baseline

The Step 01 inventory and Step 03 navigation were used to distinguish user and technical roles. Existing pages before this work overlapped on hardware selection, BOM tiers, minimum requirements and wiring; the user BOM also placed a camera in the “Core/minimal build” tier. The detailed technical hardware page had a stale microphone/speaker status table and contradictory MPU-6050 statements. Installation listed CCS811 despite the current configuration/source tree lacking it, and described the display as HDMI even though the recorded exact interface is unknown.

| File | Existing purpose/audience | Components and content reviewed | Duplication, contradiction or gap found | Role after STEP 05 |
|---|---|---|---|---|
| `docs/build-phos.md` | User build and first-run guide | Pi 3, desktop, display, optional camera/audio/sensors/controller | Repeated a full optional-component table already present in BOM; needed a concise link to the canonical matrix. | Build progression and first-run checklist; points to matrix/BOM. |
| `docs/hardware-overview.md` | User hardware summary | Baseline, components, controller summary | Did not distinguish required/optional status or validation; no user selection matrix. | User-facing capability matrix, modular configuration guidance and modular diagram. |
| `docs/hardware-bom.md` | User purchasing guide | Pi, storage, power, display, camera, voice, I²C sensors, ESP32, LED | Camera was embedded in base/core tier; no consistent validation column; networking and exact part claims needed qualification; a user-page “wiring map” duplicated technical detail. | Canonical required/optional/conditional BOM and hardware combinations. |
| `docs/installation.md` | User installation procedure and hardware prerequisites | OS/desktop, display, camera, audio, sensors, controller, LED | Display connection said HDMI without evidence; optional table incorrectly listed CCS811; no prominent pointer to one current matrix. | Preserved as install procedure; corrected display qualifier and unsupported CCS811 row; links to current matrix/BOM/reference. |
| `docs/hardware.md` | Technical wiring/electronics reference | Pi pins, I²C sensors, microphone/audio, ESP32/LED, validation notes | Inventory table said microphone was future and speaker planned despite implemented/validated voice paths; MPU text contradicted its later motion-behavior description; implementation and physical validation were conflated. | Technical reference now includes compatibility/validation matrix; wiring detail retained. |
| `docs/hardware-controller.md` | Technical external-controller and protocol reference | ESP32, `phos-hw` v1, ENS160/AHT21, WS2812B | Already clearly distinguishes Pi/controller roles and states field validation limits; exact external board/ring details remain unspecified. | Preserved as protocol, firmware and controller setup source. |
| `docs/vision.md` | Technical camera/provider reference | Picamera2, resolution, model/provider path, snapshot and tracking | Model-specific camera compatibility and newer selection/model validation are not established; not all Vision features share the same validation state. | Preserved as authoritative Vision detail; Home/BOM do not claim arbitrary camera support. |
| `docs/voice.md`, `docs/tts.md` | Technical voice input/output | PyAudio, finite capture, STT, synthesis and playback | Input/output are separate; hardware-specific mic/speaker models are absent. Physical capture and TTS records differ in detail. | Preserved as provider/audio architecture and setup detail. |
| `docs/environmental-awareness.md`, `docs/motion-awareness.md` | User sensor behavior | BME/BMP, ENS160/AHT21, MPU motion and visual responses | Good user summaries, but parts/electrical details and physical validation belong in technical hardware references. | Preserved; linked from hardware selection as needed. |
| `docs/architecture.md`, `docs/decisions.md`, `docs/current-state.md`, `docs/roadmap.md` | Technical decisions, implementation/status history | Providers, runtime configuration, Pi baseline and hardware validation | They contain historically different status snapshots; current-state also asserts active CCS811 code absent from current source. | Preserved under scope; conflicts are explicitly tracked below rather than rewritten wholesale. |

## 3. Verified minimum hardware configuration

The current configuration and runtime allow the local display/eyes path without
optional peripherals. The documented physical minimum is:

- One Raspberry Pi 3. The exact board revision is not recorded.
- One display; the documented reference is 5-inch, 800×600.
- Boot storage compatible with the selected Pi and OS.
- Suitable power for the selected Pi and attached display; exact supply rating/model is not recorded.
- Raspberry Pi OS with an active graphical desktop. Raspberry Pi OS Lite alone is documented as insufficient for the graphical renderer.

No camera, microphone, speaker, environmental sensor, IMU, ESP32, LED ring or
external AI agent is needed for base local eyes. The supplied configuration
disables Vision/camera, voice, TTS, environmental and IMU providers, external
controller and LED ring by default (`config/phos.yaml`). An active graphical
desktop is still required. Touch hardware is not required for eyes; local touch
gestures require recognized touch input.

Boot storage is required for the OS/runtime, but repository evidence does not
establish a minimum capacity. The existing 16 GB/Class 10 microSD suggestion is
retained only as planning guidance, not a software-enforced or hardware-tested
minimum. A network connection is needed for installation and updates; the local
eyes-only runtime does not require continuous Internet access after setup.

The repository root instructions and hardware documentation also describe a
physical reference build with a USB microphone. The microphone is used for
voice work and is not a requirement for the eyes-only base. This separates the
recorded reference configuration from minimum runtime requirements.

## 4. Required hardware

The BOM identifies Raspberry Pi, reference display, boot storage and suitable
power as required. Quantity is one for each base component; power/display
cabling and any separate display supply depend on the selected panel. Exact
ratings, parts and connector models are intentionally not invented.

An active graphical desktop is a software/environment requirement, not a
separate hardware component. The documented full-install baseline is Raspberry
Pi OS with desktop and Python 3.11+, while package metadata and installer
checks remain inconsistent (PHOS-DOC-003). The Pi transfer path also retains
the YAML seeding defect (PHOS-DOC-002). STEP 05 does not claim that a fresh
installation has physically validated the minimum build.

## 5. Optional hardware and dependencies

| Option | Hardware and feature enabled | Configuration/software/service dependency |
|---|---|---|
| Touch input | Touch-capable screen/input for local gestures | OS desktop must expose the input; touch setting enabled. Exact physical touch panel is unknown. |
| Vision | Raspberry Pi Camera supported by Picamera2 for configured face tracking, anonymous presence/attention, snapshots or other enabled Vision features | Install the Pi Camera/Picamera2 stack and enable the desired Vision feature. Not every USB/CSI camera is claimed compatible. Vision options have different maturity and evidence. |
| Voice input | Microphone for finite capture, STT and optional supported local commands | Voice and STT configured; local Vosk needs its separately installed model, while Cartesia STT uses an external service/credential. Command execution is separately opt-in. No continuous listening. |
| Voice output | Audio output device/speaker for TTS playback | TTS and playback configured independently of input. Local Piper needs package/model assets; Cartesia/ElevenLabs need external services/credentials. Not every provider is offline. |
| Local environmental sensing | BME280 or BMP280 on Pi I²C bus 1 | Appropriate provider/package, enabled I²C, selected sensor type and configured address. BME280 measures humidity; BMP280 does not. |
| Local motion sensing | MPU-6050/GY-521 on Pi I²C bus 1 | `sensors.imu` provider enabled, I²C and address configured, module mounted/oriented for the intended interpretation. |
| Controller environmental/air-quality sensing | ESP32 running supported reference firmware; ENS160 and AHT21 share the ESP32 bus | Enabled/configured USB serial controller and `phos-hw` v1 firmware. ENS160 eCO₂ is estimated equivalent CO₂, not direct NDIR CO₂. |
| Controller-backed LED output | ESP32 firmware plus WS2812B addressable RGB ring | Active serial session, firmware advertising LED capability; ring-specific conditional power and signal accessories. Pi does not directly drive the ring. |

Optional hardware paths are disabled in the default `config/phos.yaml` and do
not have to be disabled individually when physically absent. Their relevant
configuration must be enabled and valid when the hardware is used. Cloud
speech/expression providers and model-backed features may additionally require
external accounts, credentials or model assets.

## 6. Hardware dependencies

- Base display depends on Pi 3, boot storage, suitable power, OS and active graphical desktop.
- Vision depends on the Pi Camera/Picamera2 stack and relevant Vision configuration; it is not required for eyes or base local behavior.
- Voice input and voice output are independent hardware and configuration paths.
- Local BME280/BMP280 and MPU-6050 use Pi I²C bus 1. Multiple I²C devices can share the bus only when actual addresses and electrical characteristics are compatible.
- ENS160 and AHT21 are controller-backed in the documented reference firmware and attach to the ESP32 bus; neither is a direct Pi I²C provider in the active implementation.
- The ESP32 controller connects to the Pi by configured USB serial and runs firmware implementing `phos-hw` v1. The protocol is generic, but arbitrary firmware/boards are not thereby supported.
- The WS2812B ring connects to the ESP32 firmware output. It requires advertised LED capability; the power supply, data conditioning and grounding are ring/board dependent and must be checked from exact component specifications.
- External AI/MCP use is an optional software integration and cannot enable a physical feature without its hardware/provider.

The precise hardware and address requirements remain in
[`hardware.md`](../docs/hardware.md) and
[`hardware-controller.md`](../docs/hardware-controller.md).

## 7. Raspberry Pi compatibility evidence

| Model / platform | Classification | Evidence and limits |
|---|---|---|
| Raspberry Pi 3 | **Documented target; project records operational baseline** | `docs/decisions.md` ADR-003, `docs/hardware.md`, `docs/current-state.md`, install/build guides. Exact board revision and full repeatable test configuration are not recorded. |
| Raspberry Pi 4 | **Unknown / not model-verified** | No model-specific hardware evidence found. Installer `armv7l`/`aarch64` checks are architecture checks, not board compatibility. |
| Raspberry Pi 5 | **Unknown / not model-verified** | No model-specific hardware evidence found. Same architecture-check limitation applies. |
| Other Debian/ARM boards | **Not established as PHOS-compatible** | OS/architecture acceptance is not evidence that the desktop, camera, audio, display, drivers and timing work on a particular board. |
| Raspberry Pi OS release | **Not pinned to a release matrix** | Current installation docs require a graphical desktop and mention broad Debian/ARM checks; no complete OS release/hardware matrix is available. |
| Python environment | **Implementation policy unresolved** | Docs/CI use Python 3.11+ for the full installer; metadata says `>=3.9` and optional markers/installer checks disagree. PHOS-DOC-003 is explicitly left for STEP 05B. |

The Python/installer discrepancy is not a hardware compatibility finding, but it
affects preparation of the documented baseline. It is not resolved here.

## 8. Hardware implementation and validation matrix

The matrix in `docs/hardware.md` distinguishes project-recorded physical paths
from automated coverage and unknown model-level compatibility. Key states are:

| Hardware path | Implementation state | Validation classification |
|---|---|---|
| Pi 3, graphical display and eyes | Required path, 800×600 configured target | **HARDWARE VERIFIED** at project-baseline level; exact board/panel/test record absent. |
| Pi Camera / face tracking | Optional Picamera2 Vision path | Project records it operational; exact camera model absent. Specific current Vision settings/models remain separately not verified. |
| USB microphone / finite voice capture | Optional PyAudio/STT path | **HARDWARE VERIFIED** on Pi 3 for capture, resampling, VAD and local Vosk. Exact mic model absent. |
| TTS/audio output | Optional synthesis/playback path | Current-state records physical provider/TTS validations; exact speaker/output hardware absent. |
| BME280, BMP280, MPU-6050 | Optional local I²C adapters | **AUTOMATED TEST VERIFIED**; actual module wiring/addresses, sensor performance and field behavior **NOT VERIFIED**. |
| ESP32, ENS160/AHT21, WS2812B | Optional controller path | Protocol/service software **AUTOMATED TEST VERIFIED**; roadmap controller/firmware and optional sensor/LED field tests remain pending. |
| Touch hardware | Optional OS input | Software/tests exist; specific screen/touch controller hardware **NOT VERIFIED**. |
| CCS811, servos/motors | No active support in current source | **NOT IMPLEMENTED in current checkout**; stale/historical documentation is tracked below. |

Relevant tests exercise mocked/fake I²C adapters, serial protocol validation,
runtime lifecycle, camera pipelines, audio providers and semantic behavior. They
are software evidence only; they do not prove physical wiring, model
compatibility, electrical safety of a specific breakout or sustained operation.

## 9. Hardware BOM changes

`docs/hardware-bom.md` is now the sole detailed purchasing selection table. It
contains:

- required base components with quantities, selection limits and evidence;
- optional camera, touch, mic, audio output, local sensors, ESP32/controller,
  ENS160/AHT21 and WS2812B rows;
- conditional display/camera cables, controller cable, LED power/signal
  accessories and assembly parts;
- modular combinations for base, Vision, voice input/output, local sensors,
  controller sensors and controller-backed LED output;
- explicit hardware validation status and references for each class.

No prices, retail links, supplier, exact Pi revision, display model, mic model,
speaker model, storage minimum, supply rating, ring current, ESP32 pin or
unverified electrical specification were introduced. The 16 GB/Class 10 storage
suggestion is explicitly labeled non-enforced planning guidance.

## 10. User-facing hardware capability matrix

`docs/hardware-overview.md` now carries a matrix that answers whether each
component is needed for base PHOS, what it enables, and what additional
configuration or services it needs. It covers the base Pi/display/storage/power,
touch, Vision camera, voice input, speech output, BME/BMP, MPU-6050, ESP32,
ENS160/AHT21 and LED ring. The matrix says that external AI is optional and
cannot substitute for missing hardware.

It does not repeat the BOM quantities or detailed wiring. Instead it points to
the BOM and technical subsystem references.

## 11. Modular hardware configurations

The User Guide uses generic, composable descriptions rather than product-tier
names:

- minimum local display/eyes configuration;
- add a supported Pi Camera for configured Vision;
- add a microphone for configured voice input;
- add output hardware and TTS configuration independently for voice output;
- add BME280/BMP280 and/or MPU-6050 local Pi I²C sensors subject to bus/address compatibility;
- add ESP32/reference firmware for controller-backed ENS160/AHT21 and/or WS2812B LED output.

No mandatory extension order is imposed. Sensor combinations depend on the
actual shared-bus addresses and wiring; LED combinations depend on controller
capability and ring-specific electrical requirements.

## 12. Hardware diagram changes

A single high-level modular hardware diagram was added to
`docs/hardware-overview.md`. It distinguishes a **Required base
configuration** subgraph (power, Pi 3 with storage, graphical display) from
**Optional hardware** (camera, microphone, audio output, direct Pi I²C sensors,
ESP32, controller sensors and LED ring). Labels identify the desktop path,
Pi I²C bus, ESP32 I²C bus, USB serial `phos-hw` v1, configured Vision/voice,
firmware LED output and conditional separate ring power.

The diagram is explicitly not a wiring/power-distribution schematic; technical
references remain the source for exact connections. It uses labels and grouping,
not color alone. The older `docs/hardware-bom.md` wiring map was removed from
the user purchasing page because it mixed basic selection with protocol and
connection detail. Its conceptual connections are covered by the new overview;
the detailed BME/MPU wiring instructions and controller wiring/setup remain in
`docs/hardware.md` and `docs/hardware-controller.md`.

No image or real-hardware photograph was fabricated. Mermaid source builds, but
visual rendering/readability on mobile was not browser-checked.

## 13. Wiring and electrical safety findings

The reviewed detailed guide contains useful evidence-qualified information:

- Raspberry Pi I²C examples use physical header pins 1/3/5/6 and 3.3 V-compatible
  breakouts with warnings to inspect board schematics and avoid 5 V pull-ups.
- BME280 bare-chip limits are separately distinguished from breakout regulation
  and pin ordering; addresses depend on actual CSB/SDO configuration.
- MPU-6050 address selection, bus, fixed adapter scales, lack of startup bias
  calibration and breakout-specific checks are documented.
- ENS160/AHT21 are stated to use the controller bus; no Pi-side I²C path is
  claimed.
- The WS2812B ring is controller-driven; the guide says not to power it from a
  GPIO and says supply/level shifting must follow the actual ring requirements.

No confirmed contradictory/unsafe instruction was identified in the sections
reviewed. Exact connector orientation, breakout revisions, supply requirements,
LED ring count, ESP32 output pin and conditional level shifter remain unknown.
Because exact parts are not recorded, this audit does not certify a particular
assembly safe. Those details remain for the detailed wiring revision (STEP 11)
and comprehensive diagram review (STEP 14). No electrical values were guessed.

## 14. Canonical hardware information sources

- **User part selection, capability matrix and modular options:** `docs/hardware-overview.md`.
- **Canonical BOM and purchasing dependencies:** `docs/hardware-bom.md`.
- **Detailed Pi I²C, wiring, electrical considerations and compatibility evidence:** `docs/hardware.md`.
- **External-controller protocol and firmware setup:** `docs/hardware-controller.md`.
- **Camera/Picamera2 behavior:** `docs/vision.md`.
- **Microphone/STT and TTS/audio playback:** `docs/voice.md`, `docs/tts.md`.
- **User sensor behavior:** `docs/environmental-awareness.md`, `docs/motion-awareness.md`.
- **Runtime defaults/schema:** `config/phos.yaml`, `src/robot/config.py`.

## 15. Duplicate content reduced or retained

- The user hardware summary is the single location for feature selection and
  required/optional classification.
- The BOM is the one detailed component/purchasing table; `build-phos.md` now
  summarizes the baseline and links to the matrix/BOM instead of repeating an
  optional-hardware table.
- `installation.md` retains step-specific setup prerequisites but links back to
  the matrix/BOM and no longer claims CCS811 current support.
- `hardware.md` retains unique pinouts, address behavior, provider boundaries,
  failure/status detail and safety checks; those details were not moved or
  deleted.
- `hardware-controller.md`, `vision.md`, `voice.md`, `tts.md` and sensor guides
  retain their implementation-specific information.
- The old BOM wiring map was removed in favor of one user-facing overview
  diagram. Detailed wiring references remain available.
- Cross-document duplication remains elsewhere; PHOS-DOC-013 is not closed.

## 16. User Guide versus Technical Documentation

The existing Step 03 navigation was preserved. User-facing pages now focus on
what to obtain, whether a component is optional, what it enables, and where to
continue. Technical `hardware.md` and `hardware-controller.md` retain electrical
connections, buses, addresses, protocol/firmware and implementation/validation
limits. The page paths and public URLs did not change.

## 17. Source, configuration and test evidence

The implementation review covered:

- `config/phos.yaml`: eyes/display baseline; touch enabled; camera/Vision,
  voice, TTS, sensors, hardware controller and LED ring disabled by default.
- `src/robot/runtime.py`: optional providers/camera/voice/controller are
  constructed or started according to validated configuration; local eye
  rendering does not require a sensor/controller or agent.
- `src/robot/vision/camera.py`: the active Raspberry Pi camera adapter is
  Picamera2-based; `src/robot/vision/provider.py` holds the provider boundary.
- `src/robot/voice/capture.py`, `src/robot/voice/provider.py`,
  `src/robot/voice/tts.py`: finite capture/STT, independent TTS and playback
  providers.
- `src/robot/hardware/bme280.py`, `bmp280.py`, `mpu6050.py`,
  `environmental.py`, `serial_controller.py`, `controller_protocol.py`,
  `native_provider.py`, and `ws2812b.py`: current Pi sensor and controller paths.
- `src/robot/services/agent_permissions.py` and `src/robot/mcp/server.py`:
  optional compatible agent-facing use is mediated by semantic permissions;
  it does not give a client raw hardware access.
- `pyproject.toml`: `environmental`, `imu`, `vision`, `voice`,
  `hardware-controller` and other optional extras. Installer uses `.[all]` and
  does not establish optional hardware compatibility.
- Relevant automated coverage includes `tests/test_runtime.py`,
  `tests/test_physical_providers.py`, `tests/test_imu.py`,
  `tests/test_controller_protocol.py`, `tests/test_voice.py`, `tests/test_tts.py`,
  and `tests/vision/`. These are software tests, not hardware acceptance tests.

`src/robot/hardware/` contains no CCS811 provider in this checkout; the active
configuration schema has no `sensors.ccs811` field and no current CCS811 tests
were found. `scripts/install-phos.sh` still prints CCS811 in its extras summary,
and `docs/current-state.md` plus older records describe an implementation. This
is a documented evidence conflict, not a capability claimed by the revised
hardware pages.

## 18. Updated original finding dispositions

Only hardware-related findings are changed here. Prior reports remain intact
as historical records.

| Finding | Disposition after STEP 05 | STEP 05 effect |
|---|---|---|
| PHOS-DOC-002 | IMPLEMENTATION FIX REQUIRED (P0) | Unchanged; YAML seeding/transfer implementation and tests not touched. |
| PHOS-DOC-003 | IMPLEMENTATION FIX REQUIRED (P1) | Unchanged; Python support/installer mismatch not touched. |
| PHOS-DOC-005 | RESOLVED | Unchanged; camera-free baseline path remains. |
| PHOS-DOC-006 | DEFERRED | Unchanged; update/backup/restore/rollback guide remains missing. |
| PHOS-DOC-009 | **REOPENED — source/installer discrepancy requires verification** | Step 02 marked this no longer applicable based on an implementation not present in the current checkout. Active source/config/tests lack CCS811, but installer output and current-state documentation still mention it. The script was not changed. |
| PHOS-DOC-011 | RESOLVED for navigation structure only | Unchanged from STEP 03. |
| PHOS-DOC-013 | PARTIALLY ADDRESSED for hardware-page overlap only | The build, selection, BOM and technical wiring roles are clearer; cross-document duplication remains. |
| PHOS-DOC-014 | PARTIALLY ADDRESSED for a high-level hardware diagram | A Mermaid modular overview was added; genuine assembly photos/wiring visuals and browser rendering remain open. |
| PHOS-DOC-017 | PARTIALLY ADDRESSED for hardware selection prose | Hardware choices are clearer; site-wide editorial work remains open. |
| PHOS-DOC-018 | REQUIRES VERIFICATION | No external-link checker or browser review was run. |

All other dispositions remain unchanged from STEP 02/03: PHOS-DOC-001 and
PHOS-DOC-008 resolved; PHOS-DOC-004 and PHOS-DOC-010 require verification;
PHOS-DOC-007 and PHOS-DOC-015 remain partially resolved; PHOS-DOC-012 remains
deferred; PHOS-DOC-016 remains partially resolved. PHOS-DOC-009's reopening
does not rewrite the prior report; it records newer current-checkout evidence.

## 19. Modified files

- `docs/hardware-overview.md` — added the capability matrix, modular options,
  and optional-hardware diagram.
- `docs/hardware-bom.md` — consolidated the BOM and conditional dependencies;
  separated required, optional and conditional parts; recorded validation limits.
- `docs/build-phos.md` — removed duplicated component table and linked to the
  canonical matrix/BOM while preserving the build/first-run steps.
- `docs/hardware.md` — added compatibility/validation matrix; corrected stale
  voice and IMU claims; retained detailed wiring and qualified validation.
- `docs/installation.md` — removed unsupported CCS811 and unverified HDMI
  requirement wording; corrected motion semantics and linked the matrix.
- `docs-audit/step-05-hardware-and-bom.md` — this report outside published docs.

No other page was changed. All earlier audit reports and Step 02 corrections
were preserved. `mkdocs.yml` navigation was not touched. No application,
firmware, configuration, install script, dependency, test or CI file changed.
No page was moved, renamed or deleted; no commit was created.

## 20. Validation results

| Check | Result |
|---|---|
| `.venv/bin/mkdocs build --strict` | **PASS** — documentation built in 2.50 seconds. MkDocs emitted its upstream Material/MkDocs 2.0 informational warning; strict mode reported no documentation warnings or errors. |
| `git diff --check` | **PASS** — no whitespace errors. |
| Internal changed-page links/anchors | **PASS** — strict build completed without broken-link or anchor warnings. |
| Existing navigation and public URLs | Source paths and `mkdocs.yml` navigation preserved. |
| Browser desktop/mobile/table review | Not run; no browser automation tool is available in this session. |
| Physical hardware validation | Not run. No physical validation is claimed by this documentation change. |
| Application tests / Python compilation | Not run; no Python source changed. |

## 21. Known limitations

- No exact Raspberry Pi 3 revision, display make/model/interface, boot-storage
  minimum, base supply rating, camera module, microphone model, speaker/output
  device, ESP32 board/firmware revision, sensor breakout revision or LED model
  is recorded as a reproducible build manifest.
- Hardware status records do not provide a complete dated test log or one
  end-to-end optional-hardware configuration. Pi 4/5 remain unknown, not
  verified replacements.
- Optional sensor, controller, LED and touch hardware paths remain distinct
  from automated test coverage; wiring/address/accuracy/sustained-operation
  validation remains incomplete.
- The exact electrical requirements for individual breakouts, display,
  speaker, ESP32 and LED ring cannot be inferred without their models. No values
  were invented, and the guide directs users to component specifications.
- The Step 02 CCS811 conclusion no longer matches the current source checkout;
  the installer and implementation-status records require separate
  reconciliation. No installation script or historical report was altered.
- The full installer software policy and YAML transfer defects remain open.
- Browser responsiveness, table readability, Mermaid rendering, images and
  mobile overflow are not verified by a strict build.

## 22. Outstanding hardware verification requirements

1. Record the exact Pi 3 board revision, OS release/architecture, display model,
   connection, touch capability, power supply and boot storage used by the
   physical reference build.
2. Record camera module/ribbon and the specific face-tracking verification
   setup; separately validate other Vision model/configuration claims.
3. Record USB microphone and audio output hardware used for the physical voice
   and TTS validation paths.
4. Verify actual BME280/BMP280/MPU-6050 breakout models, wiring, addresses,
   electrical characteristics, readings, recovery, coexistence and sustained
   operation on Pi 3.
5. Perform controller/official-firmware field testing for ENS160/AHT21 and
   WS2812B, recording firmware/board/module/ring/power/signal details and
   failure/reconnect behavior.
6. Resolve whether CCS811 is intentionally removed, restore its implementation,
   or update stale current-state/installer/decision material in an authorized
   separate scope. Do not select or advertise it based solely on historical
   docs or installer text.
7. Test complete assembled combinations (display plus chosen optional paths)
   under sustained Pi operation; software tests do not supply this evidence.

## 23. Recommended scope for STEP 05B

Execute the separately scheduled **STEP 05B — Installation Reliability Fixes**
after hardware documentation review and before a new Quick Start is finalized.
It must address PHOS-DOC-002's YAML seeding/transfer edge and PHOS-DOC-003's
Python support/install-check mismatch with deterministic tests and target-device
verification. Reconcile the reopened PHOS-DOC-009/CCS811 installer-summary
discrepancy only if that implementation-status question is explicitly included
in its scope. STEP 05B has not been started here.
