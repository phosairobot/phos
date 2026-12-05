# STEP 13 — PHOS Developer Documentation and Contribution Workflows

## 1. Executive summary

This documentation-only review compared existing developer pages with repository metadata, runtime entry points, test configuration, scripts, CI, and contribution/security policy. `docs/development.md` contained detailed configuration and subsystem material but lacked a concise onboarding path, source map, workstation/Pi distinction, and explicit tooling limitations. These developer orientation sections were added without replacing its existing configuration reference. `docs/developer-quickstart.md` remains the STEP 08 first-MCP-client guide; it is not local PHOS setup despite its filename.

Declared compatibility and tested compatibility are distinct: package metadata says Python `>=3.9`; CI runs Ubuntu/Python 3.11; MCP and ESPHome optional dependencies are marked for Python 3.11+. No application tests, runtime, installation, deployment, hardware, or CI were executed. Existing audit findings and prior reports were preserved.

## 2. Developer documentation baseline

| Page/file | Purpose and audience | Existing guidance / accuracy | Action |
| --- | --- | --- | --- |
| `docs/development.md` | Developer configuration, validation, subsystem notes | Detailed canonical configuration, migrations, tests and CI; useful but lacks onboarding/source orientation | Added concise setup, repository map, workstation/Pi distinction, commands, logging, contribution links, caveats; kept unique technical material |
| `docs/developer-quickstart.md` | First MCP client / external integration | Covers endpoint, credentials, permissions, first interaction and limits | Preserved intact; not local developer setup |
| `docs/contributing.md` | Public contributor overview | Points to issue tracker, architecture/decisions and extension areas | Accurate; retained |
| Root `CONTRIBUTING.md` | Detailed contributor procedure | Focused PRs, sanitized issue data, tests/hardware evidence, licensing | Accurate; retained |
| Root `SECURITY.md` | Vulnerability reporting and deployment security | Private GitHub vulnerability reporting and privacy guidance | Canonical route exists; retained |
| `docs/documentation.md` | Technical-documentation index | Links canonical engineering pages | Retained |
| `docs/architecture.md`, `docs/decisions.md` | Architecture and accepted boundaries | Source-aware, detailed references | Inspected; not modified |
| `docs/current-state.md`, `docs/roadmap.md` | Handoff and milestone status | Implementation and verification state | Inspected; not modified |
| `docs/build-phos.md` | Hardware build reference | Maker/hardware audience | Inspected; not modified |
| `docs/installation.md`, `docs/installation-overview.md` | End-user install | Frozen by owner | Not modified |
| `docs/remote-api.md`, `docs/mcp*.md`, `docs/web-administration.md` | External interface contracts | Separate API/MCP/Admin boundaries | Inspected; not modified |
| `docs/vision.md`, `docs/voice.md`, `docs/tts.md`, `docs/hardware-controller.md`, `docs/esphome-native-api.md`, `docs/mqtt.md`, `docs/skins/*` | Subsystem implementation/integration | Existing focused references | Inspected for boundaries; not modified |

No private workstation path, personal username, host, IP, or credential was added. Prior audit reports were preserved.

## 3. Actual development tooling inventory

| Tool | Purpose | Repository evidence | Required or optional | Documented command | Limitations |
| --- | --- | --- | --- | --- | --- |
| Python / venv | Run package/tests | `pyproject.toml`, `.venv` usage in docs | Required for Python development | `python3 -m venv .venv` | No `.python-version`, lockfile, or complete OS matrix |
| pip editable install | Install package/extras | `pyproject.toml`, `docs/development.md`, CI | Extras depend on subsystem | `.venv/bin/python -m pip install -e '.[web]' pytest` | Not all-extras setup |
| pytest | Application tests | `pyproject.toml`, `tests/`, CI | Project test runner | `.venv/bin/python -m pytest -q` | Not executed in this task |
| compileall | CI syntax check | `scripts/ci_validate.sh` | CI validation | `python -m compileall -q src` | Not behavior validation |
| MkDocs + Material | Build documentation | `requirements-docs.txt`, CI/Pages workflow | Docs validation | `.venv/bin/mkdocs build --strict` | Executed for this task |
| Make | OpenAPI generation | `Makefile` | Optional maintainer utility | `make openapi` | Only declared target; not a test runner |
| `scripts/ci_validate.sh` | CI checks and artifacts | Workflow and script | CI/maintainer use | Runs pytest, compileall, strict docs build | Not run; creates artifacts |
| `scripts/ci_report.py` | Summarize CI artifacts | Workflow and script | CI only | Workflow invocation | Requires CI artifacts |
| `run_pi.sh` | Fixed-target development transfer | Script inspected with destination redacted | Maintainer-specific | Not documented as portable command | No dependency install, config validation, or PHOS restart |
| GitHub Actions | Software checks / Pages deployment | `.github/workflows/*.yml` | Hosted CI/deploy | Workflow triggers | No workflow run triggered |
| Ruff, Black, mypy, pre-commit, Docker, tox/nox, coverage | Common Python tooling | No checked-in config/workflow evidence | Not established | None | Do not claim required or installed |

## 4. Supported development prerequisites

`pyproject.toml` declares `requires-python = ">=3.9"`; CI uses Ubuntu/Python 3.11; MCP and ESPHome optional groups have Python 3.11 markers. These do not establish one tested support matrix. PHOS-DOC-003 remains unresolved. The project enables hardware-free tests using fakes for many areas, but that does not establish full workstation compatibility or physical behavior. Camera, display, GPIO, I2C, audio, serial and performance checks require the relevant target hardware/platform. External SDK paths need their selected extras and often credentials/network. Vision paths may need configured model assets. There is no `[dev]` extra or lockfile; contributors select subsystem extras.

## 5. Development environment documentation

The guide now states the already-documented venv/web-extra/pytest path and a focused test command. It also distinguishes a source-checkout runtime command from a hardware-free smoke test. These are instructions only; no installation command or runtime was executed. No commands were added for editing production configuration or credentials.

## 6. Repository orientation

The new guide maps checked-out paths: runtime composition (`src/robot/main.py`, `runtime.py`), Core (`core/`), config/lifecycle (`config.py`, `lifecycle.py`), application/physical semantics (`services/`, `physical.py`), adapters (`hardware/`), Vision/Voice/Interaction, and Web/MCP/UI. Tests are located under `tests/` and focused `core`, `ui`, `vision`, and `ai` subdirectories. `docs/architecture.md` remains canonical for relationships and `docs/decisions.md` for accepted boundaries.

## 7. Workstation versus Raspberry Pi development

Fakes and service tests support hardware-independent development for many code paths. That does not validate camera, display, GPIO, I2C, audio, serial wiring, timing, or physical performance. Pi acceptance remains separate. No universal macOS or Windows support is claimed.

## 8. Development deployment and `run_pi.sh`

Source inspection shows `run_pi.sh` is a fixed-target development transfer helper. Destination values are omitted from this public report. It transfers selected project content; it does not install dependencies, validate config, or restart PHOS. It is not the official `./scripts/install-phos.sh` end-user installer. PHOS-DOC-002 remains open; the script was not executed or changed.

## 9. Development execution instructions

The existing source invocation is `PYTHONPATH=src python3 -m robot.main --config config/phos.yaml`. It starts the configured runtime and can initialize configured providers; it is not a hardware-free smoke test. No generic deploy command is promoted.

## 10. Testing documentation assessment

`pyproject.toml` sets `testpaths = ["tests"]` and `pythonpath = ["src"]`. The documented suite command is `python -m pytest -q`; focused paths can be appended. CI invokes `python -m pytest -q --tb=short -rs --junitxml=artifacts/junit.xml`, then compileall and strict MkDocs via `scripts/ci_validate.sh`. These commands were inspected, not run as application tests. Subsystem-specific commands in docs were not executed.

## 11. Subsystem development considerations

Tests should target the changed boundary: provider behavior with fakes, application-service semantics, adapter contracts, and separate physical acceptance when hardware is involved. No test framework or simulator was introduced. Existing subsystem pages remain canonical for details.

## 12. Debugging and logging documentation

`robot.main` configures standard output logging from `logging.level`, with an optional configured file handler from `logging.file`. Existing targeted diagnostics remain configuration/subsystem-specific. The guide recommends sanitized logs and warns against publishing credentials, tokens, raw camera/audio data, or secret-bearing config. No diagnostic tool was added.

## 13. Code style and contribution conventions

No checked-in formatter, linter, type checker, pre-commit hook, or mandatory branch-name convention was found. Do not prescribe Ruff/Black/mypy. Existing conventions are architecture boundaries, focused changes, deterministic tests, sanitized issue data, and separate hardware evidence. Root `CONTRIBUTING.md` asks PRs to explain user-visible effect, tests run and remaining hardware validation.

## 14. Actual extension mechanisms

| Extension area | Source location | Existing interface | Existing example | Existing tests | Stability or limitations |
| --- | --- | --- | --- | --- | --- |
| Physical providers | `src/robot/physical.py`, `hardware/` | `PhysicalProvider` | Native serial, MQTT, ESPHome | `tests/test_physical_providers.py`, provider tests | Runtime composed; physical checks separate |
| Sensors | `src/robot/sensors.py`, `hardware/` | Typed sensor-provider protocols | Environmental, air-quality, IMU | `tests/test_sensors.py`, `tests/test_imu.py`, runtime tests | Optional platform dependencies |
| Vision | `src/robot/vision/provider.py` | `CameraProvider`, `ExpressionProvider` | Picamera2/OpenCV, AWS | `tests/vision/` | Camera/model constraints |
| LLM | `src/robot/ai/provider.py` | `LLMProvider` | Local, OpenAI, Anthropic | `tests/ai/` | Interface exists; production conversational runtime is not composed |
| Voice/STT/TTS | `src/robot/voice/provider.py`, `tts.py` | `STTProvider`, `TTSProvider`, output interface | Vosk/Cartesia, Piper/ElevenLabs/Cartesia | `tests/test_voice.py`, `tests/test_tts.py` | Optional SDK, credential, audio requirements |
| Application adapters | `services/application.py`, `web/`, `mcp/` | Shared application service plus adapter contracts | Web Admin, REST, MCP | application/Web/API/MCP tests | Authentication and CSRF semantics differ |
| Skins | `src/robot/skins/`, `src/robot/ui/` | Manifest/catalogue/lifecycle | Built-in and custom skins | `tests/ui/test_skins.py` | Follow skin authoring guide; not automatically a stable third-party API |

## 15. External integration developer boundaries

PHOS-side MCP development lives in `src/robot/mcp/` and shared agent/application services. External client/bridge development is a separate repository and boundary; that bridge source was not available in this checkout. REST, Web Admin and MCP have different authentication, parsing, permission, and CSRF paths. No named external client is claimed validated.

## 16. Contribution procedures

Root `CONTRIBUTING.md` documents issue reports, focused PRs, evidence, tests, hardware checks, and licensing. CI targets PRs to `dev`/`main`, but the checked-in files do not establish branch protection, review-count requirements, or branch naming rules. Those hosting settings were not asserted. `docs/contributing.md` remains a shorter public summary.

## 17. Security reporting guidance

Root `SECURITY.md` directs vulnerability reports to GitHub Private Vulnerability Reporting rather than public issues and requests sanitized version, reproduction, impact, and deployment context. The REST CSRF/session finding from Step 12 remains for separate engineering/security review; no exploitability test or fix was performed here.

## 18. Documentation development workflow

`requirements-docs.txt` declares MkDocs and Material. The local strict command is `.venv/bin/mkdocs build --strict`; CI installs docs requirements and runs `mkdocs build --strict`. The Pages workflow builds on qualifying `main` pushes or manual dispatch and publishes to `site`. This task did not publish. No browser visual inspection was available or performed.

## 19. Release and CI documentation assessment

CI runs for PRs targeting `dev`/`main`, pushes to `dev`, and published releases. Release validation checks the already-published tag's ancestry in `main`, then runs software validation: it is post-publication, not a pre-publication gate. CI uses Ubuntu/Python 3.11 and emits JUnit/environment artifacts. Pages deployment is separate. `robot.__version__` is authoritative; no standalone release script or automated version-bump procedure was found. No CI or release workflow was run.

## 20. Privacy and portability assessment

No private destination, hostname, IP, username, absolute checkout path, or credential was added. The fixed-target script was inspected without reproducing target values. Its limitations are documented without presenting it as portable deployment.

## 21. Diagram inventory and corrections

`docs/architecture.md` already includes system-context and logical-architecture Mermaid diagrams; subsystem pages include their own diagrams. No workflow diagram was needed for the source-map additions. No diagrams changed. Browser rendering was not inspected; Step 14 is the visual review.

## 22. Canonical developer documentation references

- Local development/configuration: `docs/development.md`.
- First MCP client: `docs/developer-quickstart.md`.
- Architecture/decisions: `docs/architecture.md`, `docs/decisions.md`.
- Subsystem implementation: focused subsystem pages.
- Interface contracts: `docs/mcp.md`, `docs/remote-api.md`, `docs/web-administration.md`.
- Contribution summary/procedure: `docs/contributing.md`, root `CONTRIBUTING.md`.
- Security reporting: root `SECURITY.md`.
- CI: `.github/workflows/ci.yml`, `scripts/ci_validate.sh`, and development guide.

## 23. Duplicate content reduced or retained

Onboarding additions in the development page link to canonical architecture, subsystem, contribution, security and docs references instead of duplicating their details. The first-client procedure remains on its existing page. Unique configuration and migration notes remain. Project-wide duplication is STEP 15.

## 24. Important repository evidence

- `pyproject.toml`: `phos-robot`, dynamic version, Python minimum, optional extras, pytest config and package data.
- `.github/workflows/ci.yml`: triggers, Ubuntu/Python 3.11 and CI dependencies.
- `scripts/ci_validate.sh`: pytest, compileall and MkDocs commands.
- `.github/workflows/deploy-pages.yml`, `requirements-docs.txt`: documentation build/deployment.
- `Makefile`: `openapi` only.
- `src/robot/main.py`, `config.py`: runtime startup and logging/config.
- `src/robot/physical.py`, `vision/provider.py`, `ai/provider.py`, `voice/provider.py`, `voice/tts.py`: selected extension interfaces.
- Root `CONTRIBUTING.md`, `SECURITY.md`; `run_pi.sh` transfer behavior.

## 25. Updated original finding dispositions

- **PHOS-DOC-002:** unresolved; transfer/seeding implementation was not repaired or tested; installation scope remains frozen.
- **PHOS-DOC-003:** unresolved; guide distinguishes metadata, CI, and extra markers but does not choose support policy.
- **PHOS-DOC-009:** unresolved per owner; no installer or CCS811 summary changed.
- **STEP08-IMPL-01:** source-confirmed and unresolved; MCP subscription notification permission requires separate review.
- **STEP12-SEC-01:** source-confirmed REST cookie/session CSRF question remains pending engineering/security review; not live-tested here.
- Other Step 12 finding identifiers remain as previously recorded. No earlier audit report was edited.

## 26. New implementation or tooling limitations

1. **Environment reproducibility:** no lockfile or `[dev]` extra; optional dependencies are split across extras. Contributors select subsystem groups. A separate maintainer decision may establish a reproducibility policy; no tooling was added.
2. **Python support:** metadata `>=3.9`, CI 3.11, selected extras 3.11. The supported minimum remains unresolved as PHOS-DOC-003.
3. **Fixed-target transfer:** `run_pi.sh` is not portable or a full deployment lifecycle; PHOS-DOC-002 remains open.
4. **No style automation:** no formatter/linter/type-check/pre-commit setup was found; no replacement was prescribed.
5. **Open adapter security questions:** the subscription permission and REST CSRF findings remain in prior reports for authorized review.

## 27. Complete list of modified and created files

- Modified `docs/development.md`: onboarding, repository map, workstation/Pi distinction, commands, logging, contributions and tooling limitations.
- Created `docs-audit/step-13-developer-documentation.md`.
- No other file was intentionally changed by Step 13. Extensive working-tree changes predated this task and were preserved. `docs/installation.md`, `docs/installation-overview.md`, `docs/index.md`, `mkdocs.yml`, implementation/tooling files and previous reports were not edited by this step.

## 28. Validation results

| Validation activity | Existing command/mechanism | Environment | Hardware | Evidence | Limitation |
| --- | --- | --- | --- | --- | --- |
| Focused test | `.venv/bin/python -m pytest -q <tests>` | Project/extras | Usually no for fakes | Source inspection only | Not run |
| Full tests | CI pytest invocation in Section 10 | CI extras | No physical acceptance | Workflow inspection | Not run |
| Compile | `python -m compileall -q src` | Python | No | Script inspection | Not run |
| Strict docs build | `.venv/bin/mkdocs build --strict` | Docs dependencies | No | **Executed; see final validation record** | No browser view |
| Whitespace diff | `git diff --check` | Git | No | **Executed; see final validation record** | Does not prove semantic accuracy |
| Raspberry Pi acceptance | Subsystem procedures | Pi OS and devices | Yes | Not performed | Separate verification |

Source inspection, pre-existing automated-test evidence cited in the docs, and newly executed documentation checks are separate. No application test result is claimed.

## 29. Known limitations

- No browser rendering inspection was available or performed.
- No external MCP client/bridge, optional remote service, or hardware path was validated.
- Strict MkDocs build does not prove browser visual quality.
- Application tests and CI were not run by design.
- Installation docs remain frozen and unchanged.

## 30. Recommended scope for STEP 14

Conduct the separately authorized visual documentation review: desktop/mobile hierarchy, Mermaid rendering, image alt text, contrast, figure sizing, and cross-page consistency. Keep it visual and do not infer authorization to change frozen installation pages, implementation, navigation, or open engineering findings.

## Final validation record

- `.venv/bin/mkdocs build --strict`: **passed**, built `build-site` in 3.46 seconds; MkDocs emitted its upstream Material/MkDocs 2.0 informational warning, no build errors.
- `git diff --check`: **passed**, exit code 0.
- Application tests: not run, as required.
- Browser validation: unavailable/not performed.
