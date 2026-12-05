# STEP 07 — PHOS User Guide and Standalone Operation

**Audit date:** 2026-12-03  
**Repository:** `phosairobot/phos`, branch `refactor/review-documentation`  
**Scope:** Documentation-only. Runtime source, templates, configuration and tests were inspected read-only. No application, installation or hardware procedure was executed.

## 1. Executive summary

The User Guide now introduces PHOS as a local expressive robot that can run
without an external AI agent. The existing user pages explain the basic local
display, optional camera/sensor/voice capabilities, Web Admin status and
controls, configuration activation, supported voice commands, speech output,
and the meaning of unavailable data. Practical instructions distinguish an
explicit user expression from local behavior and optional agent requests.

The source inspection also found one documentation contradiction in the Remote
API voice section: it said transcripts could not resolve or execute commands,
while the active runtime subscribes completed transcripts to the deterministic
interaction coordinator and executes recognized commands when explicitly
enabled. The API text was aligned with the current source. No implementation
defect was changed.

No authentic Web Admin screenshots are present in the affected pages or asset
directory. Existing Vision and motion Mermaid diagrams remain; they explain
technical data paths, not a user workflow. Browser rendering was not verified.

## 2. User Guide baseline and evidence inspected

Relevant user pages reviewed: `discover.md`, `features.md`,
`web-admin-overview.md`, `web-administration.md`, `vision-expressions.md`,
`environmental-awareness.md`, `motion-awareness.md`, `voice.md`,
`voice-commands.md`, and the local example in `use-cases.md`. Relevant technical
references and sources reviewed read-only include `remote-api.md`, `api.md`,
`vision.md`, `hardware-overview.md`, `hardware.md`, `config/phos.yaml`,
`src/robot/web/templates/base.html`, `src/robot/web/templates/configuration.html`,
`src/robot/web/domains.py`, `src/robot/voice/session.py`,
`src/robot/interaction/coordinator.py`, `src/robot/runtime.py`, and
`src/robot/core/behavior_engine.py`. Prior audit reports under `docs-audit/`
were read as tracking evidence.

The default YAML enables the display and configured eye animation. Face
tracking, environmental sensors, the hardware controller, voice, TTS,
interaction resolution and command execution are disabled by default. Local
operation is therefore real, but optional capability availability depends on
settings, hardware, dependencies/model files and—in cloud-provider paths—network
access. It would be inaccurate to describe all standalone functions as offline
or enabled by default.

## 3. Standalone operation

`docs/discover.md` now starts with the standalone path. It explains the local
eyes/idle behavior, that a user interaction or external agent is not required,
and which options require a camera, sensors, voice hardware, model files or a
cloud provider. It states that no Internet is needed for the base local display
after startup, while cloud-backed functions need their service/network. It does
not characterize PHOS as a conversational autonomous agent.

`docs/features.md` now leads with local operation and presents local runtime
capabilities before optional agent-facing capabilities. `docs/use-cases.md`
clarifies that the Voice API, rather than a Web Admin Listen button, starts a
finite voice session. Local visual behavior, optional features and external
agent responsibility are distinguished.

## 4. Web Admin documentation

`docs/web-admin-overview.md` was rewritten as an end-user task overview. It
describes same-network access and existing first-login reference, the current
Basic/Advanced/Settings page groups, reading status, requesting an expression,
editing settings, warnings/stale values, and Save versus Reload versus Restart.
It no longer leads with an internal architecture diagram or SSE transport
details.

`docs/web-administration.md` now reflects the actual sidebar groups and adds a
day-to-day procedure: open the configured trusted-LAN interface, authenticate,
inspect Dashboard/PHOS Status/Sensors, use Controls, and check saved/active
configuration before applying reloadable or restart-required changes. Existing
deployment and installation procedure sections were not edited in this step.
The login flow, no-username behavior and trusted-network HTTP limitation are
retained.

Source evidence: `base.html` defines Basic (Dashboard, PHOS Status, Controls,
Connectivity), Advanced (Sensors, API, Diagnostics, System Actions), and
Settings groups. `configuration.html` supplies separate Robot State,
Expression, Visual Source and Overlay controls. It states on-page which fields
take effect immediately or require restart; Diagnostics reports saved/active
differences. Voice settings have configured/active status. The Web Admin has
no Listen or Speak control. Voice sessions and direct speech are initiated via
authenticated API endpoints, documented as such.

## 5. Expressions and local behavior

`docs/vision-expressions.md` now explains face tracking, anonymous presence and
attention, observed visible expressions, user-requested expressions through
Controls, and optional authorized external-agent requests. It distinguishes
PHOS's expression from the camera classifier's observation and explicitly
rejects identity and internal-emotion claims. It documents camera/provider/model
requirements, disabled default tracking, unavailable status, temporary visual
effects and return to the selected persistent source. The existing technical
Vision and skin references remain linked.

## 6. Voice and speech

`docs/voice.md` now separates microphone input/STT, deterministic local command
resolution, TTS/playback, and optional external-agent speech. It documents the
absence of a Web Admin Listen/Speak button; authenticated clients use
`POST /api/v1/voice/listen` or `POST /api/v1/speak`. It explains finite
sessions, provider/model/hardware requirements, silence/unavailable cases,
default-off behavior and known transcription limits. Existing provider and
diagnostic details remain in a technical-reference portion of the page.

`docs/voice-commands.md` adds prerequisites, a verified minimal
`interaction` configuration example, restart guidance, and the API-based
finite-session procedure before the existing exact English and Italian command
catalog. It describes expected silent action results, optional spoken sensor
responses and unresolved/no-action behavior.

`docs/remote-api.md` was corrected at the voice endpoint description. Source
evidence: `voice/session.py` emits the completed transcript event;
`interaction/coordinator.py` subscribes to it, resolves the deterministic
intent, and calls its executor only when `execution_enabled` is true;
`runtime.py` constructs and attaches that executor. The default configuration
keeps command execution disabled. This corrects documentation only.

## 7. Vision capabilities

The Vision user page identifies the supported Raspberry Pi Camera/Picamera2
path and configuration dependencies, plus tracking, gaze, anonymous presence,
attention, optional visible-expression classification and camera preview. It
states that absent/disabled camera means camera information is unavailable,
not that no person is present. It describes local ONNX versus optional AWS
network/credential requirements and restart needs. Classifier results are not
identity or reliable internal-emotion readings. Existing crop, model and
evaluation implementation details remain in technical references.

## 8. Sensors and physical awareness

`docs/environmental-awareness.md` now gives a user-facing table distinguishing
BME280 temperature/pressure/humidity, BMP280 temperature/pressure, ENS160
TVOC/AQI-UBA/estimated eCO2 and controller AHT21 temperature/humidity. It
identifies optional hardware, sensor setup and status checks, states that
environmental behavior is disabled by default, and explains warm-up, stale and
unavailable readings. eCO2 is explicitly an estimate, not direct NDIR CO2.

`docs/motion-awareness.md` explains the optional GY-521/MPU-6050 requirement,
interpreted movement states, the Sensors status view, configuration and
orientation/timing limits. It does not imply a motion reading when the sensor
is absent or unavailable. Neither page reintroduces CCS811 support.

## 9. Optional hardware behavior

Across the edited pages, the base eye display is separated from camera,
environmental, motion, voice, controller and LED options. An unavailable or
stale optional source is described as unavailable rather than a fabricated
value. Local ONNX/Vosk/Piper paths still depend on software/model assets; cloud
providers depend on network/service credentials. This avoids promising that
every optional failure is gracefully recovered beyond source-confirmed status
and behavior.

## 10. User-facing configuration

The Web Admin manual points users to the focused pages and explains checking
pending changes. Voice/STT/TTS provider settings are exposed on Voice & Speech.
The interaction switches (`interaction.enabled`,
`interaction.execution_enabled`, `interaction.response_tts_enabled`) are not
present in the structured settings page, so the voice command guide provides a
small verified example for the advanced configuration editor. It does not
duplicate the configuration schema or change YAML files.

Other procedures use the Controls, Runtime, Sensors and Appearance surfaces
confirmed in `base.html` and `configuration.html`. No Web Admin fields or
actions were invented.

## 11. Practical user workflows

The revised pages cover these implemented workflows:

1. Observe the local display without an agent; optional behavior requires its
   configured input.
2. Log into Web Admin, inspect status/sensors, and interpret availability.
3. Request an expression with Controls and distinguish it from Observed
   Expression.
4. Configure a microphone/STT and interaction execution, start a finite session
   through the authenticated API, and speak an exact catalog phrase.
5. Submit text through the authenticated Speak API when TTS/output is configured.
6. Configure environmental or motion hardware, inspect status, and interpret
   stale/unavailable readings safely.

Each procedure identifies prerequisites and expected behavior or points to the
exact command list/API documentation. No external-agent connection tutorial
was added.

## 12. Duplicate content reduced

`discover.md` no longer repeats a second standalone capability paragraph after
its initial standalone section. `features.md` groups MCP/client capabilities
after local capabilities. Web Admin's overview now summarizes tasks and links
to the canonical manual rather than repeating transport and sensor implementation
details. The exact voice phrase catalog remains authoritative in
`voice-commands.md`; `voice.md` links to it.

## 13. Missing screenshots and diagrams

No authentic Web Admin screenshots were found in the edited pages or
`docs/assets/images/`; the available image assets are the PHOS logo and skin
art. No screenshot was created or claimed. The existing Mermaid diagrams in
Vision and motion remain technical data-path illustrations. The user guide has
no visual walkthrough for Web Admin, standalone use, or voice setup; capture
authentic screenshots for Web Admin status/Controls and a simple standalone
workflow diagram in the later visual-documentation scope (Step 14). MkDocs was
built but visual rendering was not inspected in a browser.

## 14. Confirmed limitations and findings

- Voice input and output are optional, disabled by default, and have no direct
  Listen/Speak controls in the Web Admin. A logged-in API client is required to
  start sessions or request spoken text.
- Interaction command enablement is not exposed on the structured Voice &
  Speech settings page; users must use the advanced configuration editor.
- The supplied voice setup supports deterministic English/Italian phrases, not
  continuous listening or general conversation.
- Camera and sensor availability depends on exact supported hardware and
  configured software/model assets; documentation does not claim model-level
  compatibility beyond existing hardware evidence.
- Physical/browser validation was not performed for this documentation step.

No new implementation defect was identified. The Remote API's inaccurate
transcript statement was a documentation inconsistency and was corrected with
current source evidence.

## 15. Original finding dispositions

- **PHOS-DOC-002:** remains unresolved. Step 05B reports the `run_pi.sh`
  canonical YAML seeding edge; no implementation or installation content was
  changed.
- **PHOS-DOC-003:** remains unresolved. Python metadata, installer checks and
  optional-dependency constraints still need an owner decision and engineering
  alignment.
- **PHOS-DOC-009:** remains unresolved per owner instruction and Step 05B. The
  current source/hardware guide has no active CCS811 provider; Step 02 had
  earlier reported the contrary. This historical audit disagreement remains
  open for reconciliation; no CCS811 claim was introduced.

All other original findings retain the dispositions in the previous audit
reports. No finding was closed because of this user-guide work.

## 16. Files changed in STEP 07

Existing documentation edited:

- `docs/discover.md`
- `docs/environmental-awareness.md`
- `docs/features.md`
- `docs/motion-awareness.md`
- `docs/remote-api.md` (voice command behavior clarification)
- `docs/use-cases.md` (local operation section)
- `docs/vision-expressions.md`
- `docs/voice-commands.md`
- `docs/voice.md`
- `docs/web-admin-overview.md`
- `docs/web-administration.md`

Created audit report:

- `docs-audit/step-07-user-guide.md`

`docs/web-administration.md` already had an unrelated working-tree change before
Step 07; that prior change was preserved. The broader pre-existing Step 01–06
documentation diffs were preserved. No other files were edited for Step 07.

## 17. Validation

Commands required by Step 07 and final results:

- `.venv/bin/mkdocs build --strict` — **passed**, exit code 0; documentation
  built successfully with no broken-link warnings. MkDocs emitted its upstream
  Material-for-MkDocs 2.0 informational warning.
- `git diff --check` — **passed**, exit code 0.

No application tests, installer, hardware command or browser check was run, as
required by scope.

## 18. Frozen documentation and implementation boundary

Installation documentation (`docs/installation-overview.md` and
`docs/installation.md`) was not edited during Step 07. The existing working-tree
changes from earlier steps remain as they were. `docs/index.md`, `mkdocs.yml`,
navigation, public URLs and Quick Start content were not edited. No source,
script, firmware, configuration, schema, test, dependency, package or CI file was
modified. No commits or deployments were performed.

## 19. Recommended Step 08 scope

Review PHOS and AI Agent integration as its own milestone: verify the current
MCP client/host setup instructions against authentication and permission
behavior, separate local capabilities from agent-provided reasoning, and add
only source-verified first-connection procedures. Do not start Step 08
automatically.
