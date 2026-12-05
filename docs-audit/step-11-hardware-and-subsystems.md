# STEP 11 — Technical Hardware and Subsystem Documentation Audit

## 1. Executive summary

This documentation-only review compared technical references with the checked-out Python implementation, configuration, selected tests, and available local Git history. Most current technical guides already describe the implemented subsystem boundaries in useful detail. The only direct public technical corrections made in this step clarify that the dated CCS811 record and ADR-023 are historical: a direct Pi CCS811 path existed, was removed by the ENS160 implementation change, and is not in the current source/configuration/test tree. Current air-quality support is controller-backed ENS160/AHT21. PHOS-DOC-009 remains unresolved because the installer summary is still stale and scripts/install files are frozen.

The audit report is outside `docs/`, so it is not published. No implementation, tests, configuration, firmware, installation content, navigation, Home page, or public URL was changed by this step. Several documentation files were already modified in the working tree before Step 11; their existing changes were preserved. No application tests, runtime, renderer, model inference, hardware, browser or firmware were run.

## 2. Technical subsystem documentation baseline

| Page | Purpose / audience | Existing technical content and diagrams | Accuracy / gaps / action |
|---|---|---|---|
| `docs/hardware.md` | Technical hardware, wiring and evidence reference | Compatibility/validation matrix; Pi I²C devices, controller sensors, serial, LED ring and display setup; topology diagrams and open physical checks | Generally source-aligned. Distinguishes software tests and reported physical evidence. CCS811 row now points to historical/current-state conflict. Retain; verify all physical board details on assembled hardware. |
| `docs/hardware-overview.md` | User-facing choices and capability tiers | Modular hardware options and logical topology | User-facing page; keep BOM and exact wiring in canonical technical pages. No edit. |
| `docs/hardware-bom.md` | Parts planning | Tiered BOM and selection/evidence notes | Canonical BOM. Do not duplicate its parts list in subsystem guides. No edit. |
| `docs/hardware-controller.md` | Controller maintainers | Pi/controller responsibility flow, serial JSONL framing, host-recognized messages, configuration, diagnostics and LED/sensor flow | Host-side details are supported by `serial_controller.py` and protocol tests. The external firmware source was not available locally, so its implementation was not independently audited. No protocol compatibility claim beyond host evidence was added. |
| `docs/architecture.md` | Technical architecture | Runtime and ownership diagrams; sensors, voice, vision, controller, visual and application service flows | Step 10 architecture reference. Reuse rather than duplicate. No edit. |
| `docs/architecture/physical-provider-interface.md` | Provider/application boundary | Provider-neutral observation and adapter boundaries | Consistent with host architecture. No edit. |
| `docs/vision.md` | Vision maintainers | Camera ownership, selection, crop, inference, semantic evidence, preview/snapshot, lifecycle and Pi validation procedure | Detailed and aligned with inspected source. Existing model/camera limitations and evidence distinction are retained. No edit. |
| `docs/vision-model-evaluation.md` | Model evaluators | Exact model contracts and historical synthetic/Pi/camera results | Clearly labels the candidate as unpromoted and measurements as historical/limited. Do not rewrite measurements. No edit. |
| `docs/vision-expressions.md` | Expression semantics | Visible-expression terminology and behavior relationship | Complementary user/technical explanation. No edit. |
| `docs/voice.md` | Voice maintainers/operators | Capture format, VAD, session boundaries, STT provider/configuration, diagnostics and physical baseline | Matches inspected capture/session/provider interfaces. The page correctly distinguishes finite session, VAD, STT and command interpretation. No edit. |
| `docs/voice-commands.md` | Users and integrators | Supported deterministic command phrases and outcomes | Canonical user-facing command list. No edit. |
| `docs/tts.md` | TTS/audio maintainers | Provider selection, synthesis, WAV handling, ALSA/PipeWire output, lifecycle, diagnostics and limitations | Detailed source-aligned description; distinguish request acceptance and actual playback evidence by interface. No edit. |
| `docs/environmental-awareness.md` | Users | Readings and semantic behavior in plain language | Correctly distinguishes ENS160 eCO2 estimate and optional sensors. No edit. |
| `docs/motion-awareness.md` | Users | Interpreted motion and visual effects | Correctly distinguishes derived states from raw readings. No edit. |
| `docs/skins/architecture.md`, `docs/skins/*` | Skin maintainers/users | Skin loading, configuration and appearance terminology | Step 09 canonical references; no needless rewrite. No edit. |
| `docs/current-state.md` | Maintainer handoff/history | Current state and dated implementation records | One active-summary CCS811 phrase was stale; corrected to ENS160. Dated CCS811 narrative is now explicitly labeled historical. |
| `docs/decisions.md` | Architecture decisions | ADR-023 CCS811 historical decision | Status corrected to historical/removed, retaining the decision record and pointing to unresolved installer discrepancy. |
| `docs/roadmap.md` | Project progress | Historical included scope and future validation | CCS811 1.1 inclusion is historical. It does not claim current implementation. No edit. |

Other inspected overview pages (`docs/how-phos-works.md`, `docs/features.md`, `docs/ai.md`, `docs/physical-context.md` where present) were not changed because they serve different audiences or were consistent at their stated abstraction level. Installation pages were not changed.

## 3. Hardware abstraction and provider architecture

There is no universal provider lifecycle shared by every subsystem. The code uses subsystem-specific contracts:

- Local environmental and IMU providers are synchronous `read()` / `close()` protocols in `src/robot/sensors.py`; `_SensorService` owns one polling worker thread per service, snapshots, status and freshness. Runtime constructs the configured provider and starts/stops the service.
- `CameraProvider` and `ExpressionProvider` are async abstractions in `src/robot/vision/provider.py`. `VisionPipeline` owns camera lifecycle, capture scheduling, frame publication and optional inference; the camera adapter offloads blocking Picamera2 operations.
- STT providers in `src/robot/voice/provider.py` implement async transcription. Audio capture has its own lifecycle adapter in `voice/capture.py`; `VoiceSession` coordinates a finite capture/transcription lifecycle.
- TTS synthesis and audio playback are distinct contracts in `src/robot/voice/tts.py`; runtime-owned factories select configured adapters. Providers do not own PHOS behavior or display rendering.
- `ControllerService` owns serial transport/session and maps validated protocol messages into existing services. The controller performs sensor acquisition and physical LED execution; PHOS owns semantic interpretation and output arbitration.
- Display/renderer are runtime/UI-owned and consume `FaceState`; hardware output is not driven by AI/business logic directly.

Provider selection is explicit configuration/runtime composition, not universal hardware discovery. Initialization failure, disabled state and missing optional dependencies are subsystem-specific. Cleanup is normally explicit (`stop`/`close`), with thread offloading or cancellation guards where required. No claim of universal thread safety, hard real-time scheduling or blanket retry behavior is made.

| Subsystem | Source location | Hardware dependencies | Provider | Inputs | Outputs | Runtime integration | Technical reference |
|---|---|---|---|---|---|---|---|
| Local environmental | `src/robot/hardware/environmental.py`, `bme280.py`, `bmp280.py`, `sensors.py` | Pi I²C bus 1 and compatible breakout | `BME280Provider` / `BMP280Provider` | I²C register readings | Typed environmental snapshot, availability/freshness | Runtime-selected sensor service | `docs/hardware.md`, `docs/environmental-awareness.md` |
| Controller air/environment | `src/robot/sensors.py`, `hardware/serial_controller.py` | Compatible serial controller and its sensors | Controller telemetry mapped to services | Validated JSONL sensor/status messages | ENS160/AHT21 observations and validity | `ControllerService` feeds same semantic service boundary | `docs/hardware-controller.md` |
| IMU | `src/robot/hardware/mpu6050.py`, `sensors.py`, `motion.py` | Pi I²C bus 1 and compatible MPU-6050 breakout | `MPU6050Provider` | Acceleration and gyro register samples | Raw typed telemetry and interpreted motion state/events | IMU service and motion interpreter | `docs/hardware.md`, `docs/motion-awareness.md` |
| Vision | `src/robot/vision/{camera,pipeline,detector,expression}.py` | Picamera2/libcamera camera path; optional model/runtime files | Picamera2, Haar detector, OpenCV DNN expression adapter | Camera frames and optional ONNX scores | Face position, presence/expression observations, preview/snapshot | Lifecycle-managed `VisionPipeline` | `docs/vision.md`, model evaluation |
| Voice input | `src/robot/voice/{capture,session,provider}.py` | PyAudio capture device; optional Vosk model or Cartesia service | PyAudio, Vosk, Cartesia Ink | Finite PCM utterance | Transcript/result/error | Explicit `VoiceSession`, then interaction path | `docs/voice.md` |
| Voice command | `src/robot/interaction/` and `src/robot/voice/` | None beyond transcript source | Deterministic parser/command executor | Normalized transcript | Validated local command result | Runtime interaction coordinator | `docs/voice-commands.md` |
| TTS / playback | `src/robot/voice/tts.py`, runtime speech service | Optional output backend; local model or external provider | Piper, ElevenLabs, Cartesia; `aplay` or `pw-play` | Text request | Temporary audio artifact and playback result | Runtime-owned provider/output boundary | `docs/tts.md` |
| Controller / LED | `src/robot/hardware/serial_controller.py`, `semantic_led.py` | USB serial controller and advertised output | `ControllerService`, semantic LED arbitration | Capabilities, observations, semantic intents | Validated snapshots and bounded LED command | Runtime service and output arbiter | `docs/hardware-controller.md` |
| Display | `src/robot/ui/`, `src/robot/runtime.py` | Tk-compatible graphical desktop/display | `EyeRenderer` / display adapter | `FaceState` and resolved visual composition | Display frames | Runtime render loop | `docs/architecture.md`, `docs/skins/architecture.md` |

## 4. Vision and camera documentation assessment

The documented current camera adapter is `Picamera2CameraProvider` (`src/robot/vision/camera.py`), with Picamera2/libcamera and a default 640×480 frame configuration. It is a software interface, not proof that all CSI modules or USB cameras work. No alternate generic USB provider was found. Camera start/capture/stop are async-facing and blocking camera operations are moved off the event loop. `VisionPipeline` is the single camera owner; it publishes latest frames, tracks lifecycle generation and invalidates cached data across stop/restart. Face detection and expression inference are independently scheduled and optional. A failed camera/provider path is surfaced as unavailable through the pipeline rather than establishing model behavior.

`OpenCVFaceDetector` uses Haar cascade detection and returns rectangles/normalized position; it is not identity recognition or landmark extraction. `FaceSelector` applies geometric continuity heuristics; those heuristics do not prove a detected rectangle contains a face. Expression crops feed configured OpenCV DNN ONNX models. Confirmed semantic evidence is temporally filtered and UNKNOWN represents abstention. The distinction between frame, detector rectangle, model score, confirmed observation and behavior state in `docs/vision.md` is appropriate.

The current guide accurately discloses frame channel convention limitations, crop verification needs, camera preview/snapshot ownership, and that model inference is not claimed real-time. Do not interpret scheduler intervals as achieved FPS or latency guarantees. Physical camera model details and fresh camera-performance validation remain unknown.

## 5. Vision model and evaluation evidence

`docs/vision-model-evaluation.md` records MobileFaceNet FP32 ONNX as a candidate, not a production-promoted improvement. It identifies the FERPlus baseline, inputs, labels, normalization, model provenance and limitations. The reported Pi synthetic forward timing and paired camera observations are historical measurements under the recorded conditions. Face coverage was low and both models classified detected prompted non-neutral poses as neutral; the record expressly avoids model-accuracy conclusions. This audit did not execute inference or benchmarks. External model files are deployment assets, not checked-in assets verified here. Keep this evaluation page authoritative for model measurements; do not copy performance figures into generic Vision documentation.

## 6. Voice input and STT

The inspected path is finite-session capture: `VoiceSession` starts capture, accepts bounded PCM frames, applies VAD/pre-roll/session limits, then transcribes and returns to idle. `PyAudioCaptureProvider` manages the device stream; resampling produces mono PCM16 at the configured 16 kHz processing rate. STT adapters include local Vosk and external Cartesia Ink batch transcription. Vosk requires its package and separately installed model; Cartesia requires external service access/credential. An unavailable selected provider is not documented as an automatic fallback. Cancellation, capture read errors and transcription failures are reported through session/provider outcomes. No wake word or continuous listening claim is supported.

Configuration and user procedures remain in `docs/voice.md`; the Web Admin has no Listen button. Raw audio is not part of ordinary event/API output; an explicitly enabled debug WAV path is a diagnostic exception documented by the page. Existing hardware records describe a Pi 3 USB microphone/Vosk run, but not a specific microphone model or broad acoustic performance.

## 7. Deterministic voice command execution

The runtime separates recognition from interpretation. Transcripts may enter the interaction coordinator and deterministic English/Italian command parsing/validation/execution path. This is bounded command handling; unresolved or unsupported wording does not become arbitrary action. Local command execution remains distinct from external agent workflows and does not imply a composed conversational LLM loop. `docs/voice-commands.md` remains the canonical exact phrase list. The Step 07 Remote API distinction is preserved. No command logic was changed or tested in this documentation step.

## 8. TTS and playback

`TTSProvider` adapters synthesize audio while audio output is separately selected through `AudioOutputProvider`. Inspected selections include local Piper and external ElevenLabs/Cartesia; playback includes ALSA `aplay` and PipeWire `pw-play`. Local Piper requires package/model files; hosted services require network and external credentials. Runtime creates these providers; Web Admin edits configuration rather than constructing them. Missing optional provider/model/credentials can make speech unavailable without implying silent fallback.

The technical reference traces `/api/v1/speak` and application-owned response speech through synthesis, artifact validation/normalization where applicable, playback and cleanup. An HTTP response, synthesis success or zero exit from a playback process does not prove intelligible physical output; the guide correctly calls this out. It also distinguishes provider retries from playback retries and documents diagnostics without publishing credentials. Web Admin has no Speak button. No TTS/audio operation was executed during this audit.

## 9. Environmental sensor architecture

| Observation | Physical source | Unit | Direct or derived | Processing | Availability/freshness | Implementation reference |
|---|---|---|---|---|---|---|
| Ambient temperature | BME280/BMP280 on Pi or AHT21 via controller | °C | Sensor reading | Provider normalization; environmental semantics may confirm hysteretic state | Service/provider status and monotonic freshness; missing/stale does not mean zero | `hardware/bme280.py`, `bmp280.py`, `sensors.py` |
| Relative humidity | BME280 on Pi or AHT21 via controller | % RH | Sensor reading | Normalized service field | Source-specific availability; BMP280 does not supply humidity | `sensors.py`, controller adapter |
| Atmospheric pressure | BME280/BMP280 on Pi | hPa | Sensor reading | Provider conversion/normalization | Environmental service availability and freshness | `hardware/bme280.py`, `bmp280.py` |
| eCO2 | Controller ENS160 | ppm | Estimated CO2-equivalent, not direct NDIR CO2 | ENS160 telemetry plus validity/warm-up handling | ENS160 validity and family freshness; warm-up/invalid suppress safe use | `sensors.py`, `serial_controller.py` |
| TVOC | Controller ENS160 | ppb | Sensor output | ENS160 validity handling | Same ENS160 validity/freshness constraints | `sensors.py`, `serial_controller.py` |
| AQI-UBA | Controller ENS160 | integer 1–5 | Sensor-reported index | Validated range; not a PHOS health threshold | Validity/freshness as ENS160 | `sensors.py` |
| Acceleration | MPU-6050 local or controller telemetry | m/s² | Sensor measurement | Fixed scale conversion; gravity included | IMU status/freshness | `hardware/mpu6050.py`, `serial_controller.py` |
| Angular velocity | MPU-6050 local or controller telemetry | °/s | Sensor measurement | Fixed scale conversion | IMU status/freshness | `hardware/mpu6050.py`, `serial_controller.py` |
| Motion / tilt / shake / impact | Derived by PHOS `MotionInterpreter` from samples | Semantic labels/intensity | Derived interpretation | Thresholding, confirmation/hysteresis per implementation | Requires usable fresh data; not absolute position/orientation | `src/robot/motion.py` |

Local BME280/BMP280 providers use bus 1 and configured supported addresses; BME280 exposes humidity, BMP280 does not. ENS160 is controller-backed and uses AHT21 measurements for compensation where status permits; compensation provenance is separate from direct Pi sensing. Sensor snapshots retain status/freshness and observations are not fabricated during absence or stale periods. Environmental behavior consumes confirmed semantic readings; no safety/health guarantee follows from these consumer sensors. The current source has no gas-resistance measurement path.

## 10. PHOS-DOC-009 and CCS811 investigation

### Evidence and conclusion

This was a source/history reconciliation, not merely a search for a class named `CCS811Provider`:

- Current `src/robot/hardware/` contains BME280, BMP280, MPU6050, ESPHome, serial and other adapters, but no CCS811 adapter. `src/robot/sensors.py` defines generic environmental/air-quality/IMU service contracts; generic air-quality typing does not itself constitute CCS811 support.
- Current `src/robot/runtime.py` explicitly rejects local Pi I²C ENS160 selection and requires `sensors.ens160.provider=controller`; current controller telemetry recognizes ENS160 status and AHT21 fields. There is no current `sensors.ccs811` configuration field.
- Current `config/`, `pyproject.toml`, source, and tests contain no active CCS811 config/dependency/test path. Inspected Web Admin and physical observation references describe current environmental/controller readings, not a CCS811 source.
- Local Git history shows a prior direct Pi CCS811 implementation, including `src/robot/hardware/ccs811.py`, in the parent state; commit `354062d8727f23380272ca9c1741a44b2934a67e` (“ENS160 implementation”) removed/replaced it while changing sensor/runtime/config/protocol code. The old implementation used smbus2 and direct I²C address/configuration; it is historical, not current support.
- Current controller source accepts ENS160/AHT21 identifiers. The controller firmware repository was not present in the checkout or available sibling working trees. Host-side docs link the official repository, but its source could not be independently inspected in this environment. Therefore the exact deployed firmware implementation is not asserted from source review here.
- `scripts/install-phos.sh` still has a CCS811 mention in its extras summary (confirmed by read-only search); it is outside permitted scope. Prior audits disagree: Step 02 marked PHOS-DOC-009 no longer applicable based on the former active implementation; Step 05B and later reopened it after source changed. Step 11 evidence supports keeping it unresolved.

### Disposition

CCS811 was previously implemented directly, then removed; current air-quality behavior is controller-backed ENS160/AHT21 rather than a generic controller CCS811 path. Documentation status was corrected only in technical `current-state.md` and ADR-023. The stale installer message remains and PHOS-DOC-009 remains **UNRESOLVED**. Documentation reconciliation does not resolve the installer/source discrepancy or restore implementation. Frozen installation docs and all prior audit reports remain untouched.

## 11. IMU and motion sensing

`MPU6050Provider` reads the MPU-6050 over Pi I²C. The inspected adapter checks the device identity, configures its operating ranges, reads accelerometer and gyroscope registers, converts to m/s² and degrees/second, and closes its bus. It does not perform bias calibration or sensor fusion. The coordinate axes are board axes; mounting determines their relationship to robot axes. No absolute position or reliable absolute orientation is produced by raw acceleration. `MotionInterpreter` derives semantic states (including still/moving, directional tilt, shake and impact) from telemetry; derived semantics are not direct device outputs. Controller `motion_update`/`orientation_update` is a distinct inbound path with host validation. Existing tests are software/provider tests; they are not physical mounting or calibration validation.

## 12. ESP32 and external controller architecture

The Raspberry Pi owns PHOS runtime, semantic services, confirmation/freshness, behavior and LED intent arbitration. A compatible controller acquires its supported sensors and executes its supported physical outputs. The ESP32 is the documented reference, not a universal board guarantee or PHOS base requirement. Current documentation identifies controller-backed ENS160+AHT21 and WS2812B output; direct Pi BME/BMP and MPU providers remain separate. The host implementation is `ControllerService` over a configured serial adapter. Physical full-system sensor/LED validation is not established by code or protocol tests.

## 13. Internal controller communication

Host evidence in `src/robot/hardware/controller_protocol.py` and `serial_controller.py` supports bounded newline-delimited UTF-8 JSON objects, `protocol: phos-hw`, version 1, typed message names, payload validation, capability requests, heartbeat/ping, sensor/status/motion messages and semantic LED commands. The host handles malformed/unsupported input with bounded diagnostics/errors, discovery retries, session status and reconnect behavior. On disconnect controller-backed output becomes unavailable; accepted sensor state is freshness-limited. Protocol tests exercise host parsing/validation and deterministic mocks. Because companion firmware source was not checked out, agreement between both codebases cannot be fully audited; do not claim delivery guarantees beyond implemented host behavior. Public MCP/REST/MQTT schemas are deferred to Step 12.

## 14. LED output documentation

The active external LED path is semantic and controller-backed: `SemanticLedService`/arbitration resolves PHOS intent, then the host sends supported `set_led_animation` messages only when the serial session advertises LED capability. Firmware owns output pin, pixel count, channel mapping and timing. The documented physical part is a WS2812B addressable ring; no arbitrary Pi GPIO LED API should be inferred. Legacy local `WS2812BProvider` source exists, but its existence alone is not a supported default active runtime path; runtime/controller configuration must be distinguished. The controller guide documents power and signal conditions as requiring board/ring-specific confirmation. No brightness/effect capability beyond actual recognized/used contracts is generalized. No LED hardware was exercised.

## 15. Display and rendering

The implementation uses the Tk graphical desktop path, with runtime-owned render scheduling, `FaceState`, `EyeRenderer` and display composition. Hardware target is the documented Pi 3 / 5-inch 800×600 baseline; exact panel/interface is not captured. Skin is a visual configuration identity; expression and animation are renderer vocabulary; local behavior resolves visual intent; agent appearance and visual-state leases are distinct state/authorization concepts, and appearance activity lease behavior is documented in Step 10/09 references. Renderer behavior was not executed. Technical skin references remain canonical and were not duplicated or changed.

## 16. Wiring and electrical documentation assessment

`docs/hardware.md` is the canonical detailed wiring/electrical checklist; `hardware-overview.md` diagrams are explicitly logical topology, not wiring diagrams. Existing local Pi I²C references use bus 1/GPIO2 SDA/GPIO3 SCL conventions and configured addresses. Address selection and chip ID are source facts; voltage tolerance, regulator, pull-ups, current, connectors and module pin order are board-level facts that cannot be derived from Python and remain to be verified against exact breakout datasheets. ESP32 sensor bus and LED output are controller-side, with firmware-selected pin/count. The current documentation warns to check module schematics, signal levels, power budgets and level shifting for exact hardware. No new pin or electrical claims were introduced. Exact board, module and harness details remain unknown.

## 17. Configuration references

Canonical runtime configuration is `config/phos.yaml` and the schema/defaults live in `src/robot/config.py`; use `docs/configuration-migration.md` for migration policy. Relevant existing pages point to narrow settings rather than copying the full schema. Inspected configuration families include `sensors.environmental` (`type`, enabled/address/poll/stale settings), controller-backed `sensors.ens160`, `sensors.imu`, `hardware_controller.serial`, `vision`, `expression`, `voice`, `tts`, output settings and `logging`. Exact allowed values/defaults should be taken from the canonical config reference and model; this audit did not alter schema or config examples. Installation/migration content remains frozen.

## 18. Observation and data semantics

Consistent terms used in the reviewed pages: raw sensor measurement; normalized typed reading; estimated eCO2; derived motion/environmental state; model score/prediction; temporally confirmed semantic observation; runtime state; availability/status; and freshness/age. Missing values are unavailable, not zero. ENS160 validity/warm-up is not equivalent to a fresh usable air-quality measurement. Expression UNKNOWN is abstention, not neutral. Motion labels are derived, not raw IMU facts. Internal observations do not imply public MCP exposure; Step 12 owns detailed public contract review.

## 19. Subsystem lifecycle and concurrency

Source review confirms subsystem-specific ownership rather than a global scheduler: sensor services own bounded workers and blocking I/O; Vision owns a single camera and async pipeline with camera blocking work offloaded; voice capture owns a stream for an explicit bounded session and performs STT after capture finalization; TTS provider selection and output are runtime-owned, with synthesis/playback calls using their existing execution boundaries; controller owns reader/writer/session loops and reconnect/discovery; display has its render loop. Cancellation and shutdown call provider/service cleanup paths. This report does not infer a hard timing guarantee or blanket retry/thread-safety property. Existing docs identify remaining target-specific validation needs.

## 20. Error handling and optional hardware availability

Optional/disabled features do not imply installed hardware. Sensor provider open/read/invalid-value failures are represented in service status and retry behavior specific to service; stale data remains unavailable. Camera/model/provider setup failures make relevant Vision features unavailable and do not establish detector output. Voice distinguishes capture/STT errors and unavailable model/dependency/service; TTS status distinguishes disabled/unavailable configured paths, without assumed fallback. Controller transport/protocol failures affect the active session and controller outputs, not direct Pi sensor services. A playback process success is not proof of audible output. The technical docs give subsystem-specific cases; no universal “graceful” guarantee is added.

## 21. Hardware compatibility and validation evidence

Evidence terms: “source support” is code/config evidence; “automated test evidence” means tests use software fixtures/mocks unless stated; “physical validation” means an existing project record reports an actual device run. The matrix below was assembled by inspection; **tests were not executed as part of Step 11**.

| Hardware or capability | Implementation evidence | Existing software test evidence (inspected only) | Physical validation evidence | Status | Limitations |
|---|---|---|---|---|---|
| Pi 3 + graphical eyes/display | Tk/display runtime and 800×600 target | UI/runtime tests exist | Project baseline reports operational | Reported baseline hardware path | Exact panel/interface/revision and repeatable run record absent |
| Pi Camera / tracking | Picamera2 provider and Vision pipeline | camera lifecycle, detector, pipeline tests | Project baseline reports camera/face tracking operational | Supported software path; reported physical baseline | Exact module unspecified; not all camera types supported |
| Expression model | OpenCV DNN ONNX adapter/config | expression semantics/provider tests | Two historical Pi evaluation runs, low detection coverage and no useful non-neutral result | Experimental, not promoted as reliable | Historical conditions, no current inference run, no accuracy claim |
| USB mic + Vosk | PyAudio capture/resampling and Vosk adapter | voice/capture/session tests | Existing Pi 3 finite capture/Vosk record | Reported physical baseline | Exact mic model absent; accent/phrase quality limited |
| TTS / physical speaker | Piper/cloud synthesis + ALSA/PipeWire | TTS unit/provider tests | Current-state records physical TTS validations | Reported path only | Exact output device unknown; software exit does not prove intelligibility |
| BME280 / BMP280 | Local Pi I²C providers | sensor/provider tests | None established in current evidence | Implemented, automated-test evidence | Board/wiring/address/measurement field test not established |
| MPU-6050 | Local I²C provider and interpreter | sensor/motion tests | User-confirmed historical reaction observation exists | Implemented; limited reported physical behavior | No calibration, exact board/mount unknown |
| ENS160/AHT21 + ESP32 | Host protocol mapping and service | protocol/service tests | No full physical integration evidence in reviewed records | Implemented host/controller interface | External firmware source unavailable locally; exact board/power unknown |
| WS2812B via ESP32 | semantic LED service and host command | arbitration/protocol tests | No full physical ring integration evidence | Implemented host path | Firmware and board specifics need field confirmation |
| CCS811 | Historical prior provider; absent in current source/config | historical tests recorded in dated handoff; no current tests | Historical physical issue was reported; fix not independently confirmed before removal | Previously implemented, removed | Current direct Pi support absent; installer message stale; PHOS-DOC-009 open |
| Servos/motors | No active provider found | None identified | None | Unsupported | No supported control path |

## 22. Diagram inventory and corrections

| Diagram | Documentation location | Purpose | Evidence | Action taken | Remaining validation |
|---|---|---|---|---|---|
| Overall runtime/data flow | `docs/architecture.md` | Component ownership and flows | Step 10 source audit | Retained | Browser rendering not visually checked |
| Camera/Vision flow | `docs/vision.md` | Camera, detector, expression and behavior | Vision provider/pipeline source | Retained | Physical camera/crop checks remain |
| Environmental semantic flow | `docs/environmental-awareness.md`, architecture | Readings to semantic behavior | Sensor and interpreter code | Retained | Optional physical sensors unverified |
| Motion flow | `docs/motion-awareness.md` | IMU interpretation to behavior | MPU/service/interpreter code | Retained | Physical orientation/mount validation |
| Controller logical topology | `docs/hardware-controller.md` | Pi/controller semantic boundary | Host protocol source | Retained and explicitly logical | Firmware-side agreement not audited locally |
| Hardware modular topology | `docs/hardware-overview.md` | User-facing options | Documented capabilities | Retained, states not a wiring/power diagram | Visual rendering not checked |
| Display/skins diagrams | `docs/architecture.md`, `docs/skins/architecture.md` | State, render, appearance | Runtime/renderer/skin docs and source | Retained | No renderer/browser execution |
| TTS provider topology | `docs/tts.md` | Provider and output separation | TTS/output adapters | Retained | Audible physical playback not verified here |

No diagram was added or redrawn: current diagrams are adequate at their intended logical level. No diagram was represented as an electrical schematic.

## 23. Canonical technical subsystem references

| Topic | Canonical technical reference |
|---|---|
| Overall runtime, ownership and application flow | `docs/architecture.md` |
| Hardware wiring/electrical checks and evidence | `docs/hardware.md` |
| Parts and build choices | `docs/hardware-bom.md` (canonical BOM) |
| Controller serial protocol and setup | `docs/hardware-controller.md` |
| Vision pipeline and camera | `docs/vision.md` |
| Expression model evidence | `docs/vision-model-evaluation.md` |
| Voice capture and STT | `docs/voice.md` |
| Deterministic user commands | `docs/voice-commands.md` |
| TTS and playback | `docs/tts.md` |
| Environmental behavior (user-facing) | `docs/environmental-awareness.md` |
| Motion behavior (user-facing) | `docs/motion-awareness.md` |
| Skin implementation | `docs/skins/architecture.md` and related Step 09 references |
| Canonical runtime config/migration | `docs/configuration-migration.md`, `docs/development.md` |

## 24. Duplicate content reduced or retained

No page moves, URL changes, navigation changes, or broad deduplication were appropriate. The hardware BOM remains canonical rather than copied. `docs/architecture.md` remains the broad architecture reference; subsystem pages retain unique implementation/configuration/diagnostic details. Historical release and audit records are retained. The two directly relevant stale CCS811 current claims were clarified, without rewriting historical measurements or prior audits.

## 25. Important repository evidence

- Provider/service interfaces: `src/robot/sensors.py`, `src/robot/vision/provider.py`, `src/robot/voice/provider.py`, `src/robot/voice/tts.py`.
- Runtime composition/lifecycle: `src/robot/runtime.py`.
- Pi sensor adapters: `src/robot/hardware/bme280.py`, `bmp280.py`, `mpu6050.py`, `environmental.py`.
- Vision: `src/robot/vision/camera.py`, `pipeline.py`, `detector.py`, `expression.py`, `selection.py`, `semantics.py`.
- Voice: `src/robot/voice/capture.py`, `session.py`, `provider.py`; deterministic interpretation under `src/robot/interaction/`.
- Controller: `src/robot/hardware/controller_protocol.py`, `serial_controller.py`, `semantic_led.py`.
- Tests inspected as evidence, not executed: `tests/test_sensors.py`, `tests/test_controller_protocol.py`, `tests/test_voice.py`, `tests/test_tts.py`, `tests/vision/test_camera_lifecycle.py`, `test_pipeline.py`, `test_expression.py`, `test_semantics.py`, and related focused tests.
- Current config contains environmental/ENS160/IMU/controller/Vision/voice/TTS families; no active `sensors.ccs811` field.
- Current package metadata/source/test search contains no active CCS811 adapter/dependency/test. Git history confirms previous implementation and removal commit.
- External companion firmware was not checked out in this repository/siblings, so firmware-source verification is unavailable.

## 26. Updated original finding dispositions

| Finding | Step 11 disposition |
|---|---|
| PHOS-DOC-002 | Remains **UNRESOLVED** per owner instruction; not changed by Step 11. |
| PHOS-DOC-003 | Remains **UNRESOLVED** per owner instruction; not changed by Step 11. |
| PHOS-DOC-009 | Remains **UNRESOLVED**. Step 11 establishes prior direct implementation followed by removal and current ENS160/AHT21 controller source, but the installer summary remains stale and scripts are frozen. |
| STEP 08 subscription-permission finding | Remains provisional/unresolved; no Step 11 change. |

Step 02's former “no longer applicable” disposition conflicts with current checkout/history. Later audits already reopened it; Step 11 preserves those reports unchanged and reaffirms unresolved status based on current evidence.

## 27. New implementation findings

No new implementation defect was established within this documentation-only inspection. Limitations needing engineering/field follow-up are:

1. Companion firmware source was unavailable for a two-sided protocol compatibility review.
2. Current host software protocol evidence does not substitute for physical ENS160/AHT21, LED, serial reconnect or sustained-load validation.
3. Optional local I²C sensor breakouts and their board-level voltage/pull-up/power details remain model-specific and not physically verified.
4. Vision expression evidence remains experimental with insufficient detected-face coverage for accuracy claims.

These are evidence gaps, not defects confirmed by Step 11.

## 28. Complete list of modified and created files

Created:

- `docs-audit/step-11-hardware-and-subsystems.md` — this unpublished audit report.

Modified:

- `docs/current-state.md` — this step corrected the current environmental source to ENS160 and labeled the dated CCS811 section historical/removed; pre-existing documentation edits remain in the file.
- `docs/decisions.md` — this step changed ADR-023 status to historical/removed and added PHOS-DOC-009 context; pre-existing working-tree changes remain preserved.

No source, test, firmware, configuration, script, dependency, CI, installation, Home page, navigation or model file was changed for Step 11. Other pre-existing working-tree changes were preserved.

## 29. Validation results

- `.venv/bin/mkdocs build --strict`: **passed**; documentation generated successfully in 3.81 seconds. MkDocs emitted its upstream Material/MkDocs 2.0 notice; it did not prevent the strict build.
- `git diff --check`: **passed** with no whitespace errors. The new, untracked report was separately scanned for trailing whitespace.
- Application tests: **not run by instruction**; inspected test code is evidence only.
- Python compilation, runtime, renderer, inference, installer, firmware and hardware: **not run by instruction**.

## 30. Known limitations

The external firmware source was not locally available, browser tooling was not available in this session, and no docs page was visually rendered in a browser. This report and documentation edits are source-reviewed only until the strict MkDocs build is run. Existing physical validation statements are inherited project records, not independently repeated during this step. The installer remains outside scope.

## 31. Remaining physical hardware verification requirements

- Identify exact Pi/display/camera/microphone/output hardware revisions and preserve repeatable validation records.
- Verify local I²C breakout supply, logic, pull-ups, address, wiring and coexistence on actual modules before use; exercise BME280/BMP280 and MPU-6050 on target.
- Verify ESP32 firmware revision against host `phos-hw` v1, sensor reporting cadence, ENS160 validity/compensation, reconnect behavior, advertised LED capability and the actual ring/power/signal setup.
- Recheck Vision framing/crop and expression behavior on representative Pi camera conditions before any production model claim.
- Verify intelligible TTS output and end-to-end voice capture/session behavior on the current deployment hardware; code-level process success is insufficient.
- Test combined load and shutdown on the Pi only through a separately authorized hardware regression activity.

No hardware test was performed during Step 11.

## 32. Recommended scope for STEP 12

Proceed only after review/authorization. Step 12 should remain focused on detailed public MCP and REST contracts as already scheduled: inspect actual routes/resources/tools, authentication and permissions, request/response semantics, errors, state freshness and side effects; distinguish public contracts from internal services and `phos-hw`. Preserve the unresolved subscription-permission finding for evidence-based review. Do not expand Step 12 into implementation changes, hardware validation, installation documentation or MQTT redesign without a separate approved scope.
