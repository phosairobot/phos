# STEP 02 — PHOS Documentation Technical Consistency Corrections

**Date:** 2026-12-03
**Branch / baseline:** `refactor/review-documentation`, HEAD `676620741574edefab0e8b73088e8b04c8e285ff` before this documentation-only change.
**Baseline:** [STEP 01 audit](step-01-documentation-audit.md), preserved unchanged.

## 1. Executive summary

Revalidated all 18 STEP 01 findings against the current source, YAML schema, installer/transfer scripts, tags, tests and docs. Corrected confirmed documentation errors concerning the configuration schema and loader, Python/platform claims, optional camera setup, the manual configuration-transfer edge, Home Assistant/LLM/voice status, stale current-status and historical release-gate wording, and environment-specific host/path examples.

The audit's CCS811 finding was a false positive: CCS811 is implemented and included through the `environmental` extra, so the installer summary is consistent with the feature set. Two implementation problems remain outside this documentation-only scope: `run_pi.sh` can leave a YAML-only service without the configured `.yaml` file when an old `.json` or `.yml` exists, and the installer does not enforce the Python minimum implied by its unconditional ESPHome smoke-check imports. A site-specific deployment identifier also remains in `run_pi.sh`, which this task forbade changing.

**Disposition totals:** 18 findings reviewed; 3 resolved, 3 partially resolved, 6 deferred, 2 implementation fixes required, 3 require verification, and 1 is no longer applicable. One P0 implementation issue remains unresolved. No application, firmware, configuration, dependency, installation script, CI workflow or MkDocs navigation was changed. No tests or hardware checks were run.

## 2. Repository and version baseline

| Area | Verified state |
|---|---|
| Package | `pyproject.toml` derives its package version from `robot.__version__`, currently 1.9.0 (`src/robot/__init__.py`). |
| Git/release | The latest reachable tag is 1.9.1; this HEAD is untagged and the package source remains 1.9.0. Tag contents/release intent were not inferred. Tags 1.2.1, 1.5.0 and 1.6.0 are not represented by corresponding pages in the current release navigation. |
| REST | Route prefix `/api/v1`; OpenAPI contract is OpenAPI 3.1. These are separate versioning concepts from the PHOS package version. |
| MCP | Implementation/documentation use MCP protocol revision `2026-07-28` and Streamable HTTP. |
| Controller | `phos-hw` is a JSON Lines protocol at version 1. JSON wire payloads are not PHOS runtime configuration. |
| Configuration | `config/phos.yaml` is the canonical non-secret runtime source. `ConfigRepository` accepts `.yaml`/`.yml`, rejects JSON runtime config and validates a typed model. The canonical file has 23 top-level sections. Selected older shapes get explicit compatibility defaults; this is not a general partial-file merge. |
| CLI / environment | Explicit deprecated per-setting CLI flags can override selected YAML values. Runtime settings are not generally overlaid from process environment. Provider SDKs can resolve credentials/region through their external credential providers. |
| Python | Package metadata declares Python `>=3.9` for the base package. MCP and ESPHome optional dependencies are marked for Python `>=3.11`. CI and the documented full Pi install use 3.11. The installer checks that `python3` exists but does not check the version; it then imports ESPHome libraries unconditionally in its smoke check. No complete compatibility matrix for 3.9, 3.10, 3.12 or 3.13 was established. |
| Hardware / OS | Raspberry Pi 3 with graphical Raspberry Pi OS and 800×600 display is the documented full reference baseline. Exact OS release is not pinned. Installer checks Debian-like OS identifiers and `armv7l`/`aarch64`; this is not model-level proof for Pi 4/5 or every accepted distribution. |
| Files changed by this step | 19 existing documentation files and this report. The STEP 01 report is unchanged. No test/config/code/script/CI/MkDocs navigation file changed. |

Source evidence reviewed includes `src/robot/config.py`, `src/robot/main.py`, `config/phos.yaml`, `pyproject.toml`, `scripts/install-phos.sh`, `run_pi.sh`, `deploy/phos.service`, `tools/migrate_phos_json_to_yaml.py`, `src/robot/ai/`, interaction/voice/MCP source, release tags, CI workflow and relevant tests. No firmware checkout or target hardware was available.

## 3. Findings reviewed from STEP 01

Statuses are applied to the original PHOS-DOC identifiers; no second issue numbering scheme is introduced. “Changed files” identifies the documentation changed in this step, if any. Evidence paths name the source of truth used for the disposition.

| Finding ID | Original priority | Classification | Action taken | Evidence | Changed files | Status | Next step |
|---|---:|---|---|---|---|---|---|
| PHOS-DOC-001 | P0 | DOCUMENTATION CORRECTION | Replaced the obsolete eight-section/no-voice claim with the actual 23-section schema, typed validation, selected compatibility defaults, YAML-only loading, CLI override and secret boundaries. Marked the field table as selected rather than exhaustive. | `config/phos.yaml`; `_SCHEMA`, `load_document`, `_keys`, `RuntimeConfig.from_dict` in `src/robot/config.py`; config tests. | `docs/development.md`, `docs/installation.md` | RESOLVED | Keep references linked to the canonical YAML/model; consider a generated schema check in a separately scoped task. |
| PHOS-DOC-002 | P0 | IMPLEMENTATION ISSUE | Corrected the transfer instructions and migration page to state the exact condition and failure edge; did not alter `run_pi.sh` or claim a Pi workaround. Existing files are not overwritten by the seed condition. A JSON-only or YAML-extension-only destination suppresses seeding, while systemd selects `phos.yaml`; on an empty destination a missing local source YAML makes `rsync` fail. | `run_pi.sh:13–16`; `deploy/phos.service`; YAML-only `ConfigRepository`; explicit migration tool. | `docs/installation.md`, `docs/configuration-migration.md` | IMPLEMENTATION FIX REQUIRED | Separately fix the transfer/migration behavior, add deterministic tests for empty, `.yaml`, `.yml`, and legacy `.json` destinations, and verify on a target deployment. No safe remote workaround was verified here. |
| PHOS-DOC-003 | P1 | IMPLEMENTATION ISSUE | Distinguished package metadata minimum from the documented full-install/CI baseline; removed an unsupported claim that Python 3.13 is a verified full runtime. | `pyproject.toml` (`requires-python >=3.9`; MCP/ESPHome markers `>=3.11`); CI Python 3.11; installer `python3` existence check and unconditional imports of `aioesphomeapi`/`zeroconf`. | `README.md`, `docs/development.md`, `docs/installation-overview.md`, `docs/installation.md`, `docs/mqtt.md` | IMPLEMENTATION FIX REQUIRED | Decide the supported minimum and align metadata, extras, installer checks/smoke tests and CI. The current docs now state the evidence and limits accurately. |
| PHOS-DOC-004 | P1 | REQUIRES FURTHER VERIFICATION | Kept package and protocol versions distinct; did not alter version numbers or infer tag intent. The 1.9.1 tag and 1.9.0 source mismatch remains. | `git describe`/tag list; `src/robot/__init__.py`; `pyproject.toml`; `docs/releases.md`; OpenAPI metadata; MCP docs; controller protocol. | No direct version change. Historical release wording was clarified in `docs/releases.md`, `docs/release-1.1.0.md`, `docs/release-1.2.0.md`, `docs/release-1.8.0.md`, `docs/roadmap.md`, and `docs/current-state.md`. | REQUIRES VERIFICATION | Maintainers should determine whether 1.9.1 is an intentional tag, stale tag or release-process error, and decide publication records for missing tag pages. |
| PHOS-DOC-005 | P1 | DOCUMENTATION CORRECTION | Made the camera validation conditional, separated display demo from camera test, and stated that camera errors do not block eyes-only startup. Clarified required versus optional physical components. | `config/phos.yaml` disables camera tracking/preview by default; `src/robot/ui/demo.py` draws eyes without camera; `docs/build-phos.md`, hardware and vision setup. | `docs/installation.md`, `docs/installation-overview.md`, `docs/build-phos.md` | RESOLVED | None for the wording; physical camera behavior remains feature-specific and unverified by this task. |
| PHOS-DOC-006 | P1 | MISSING DOCUMENTATION | Rechecked existing user/admin guidance. A configuration copy example exists in `docs/web-administration.md`, but a complete backup/restore covering all required state and a tested update/rollback procedure is still absent. The installation hardware matrix was clarified but does not close this finding. | `docs/web-administration.md` backup excerpt; installation, migration and `run_pi.sh` behavior. | `docs/installation.md` (required/optional hardware clarification only) | DEFERRED | Define what must be backed up, including secret-store handling, and validate a complete upgrade/rollback workflow before documenting it. |
| PHOS-DOC-007 | P1 | DOCUMENTATION CORRECTION | Removed the private host/account and developer-checkout path from public examples. Replaced private MCP example addresses with reserved documentation address `192.0.2.10` and explicitly instructed readers to substitute their reachable host. No credential leak is asserted. | Prior literals in `docs/vision-model-evaluation.md` and `docs/mcp.md`; a site-specific deployment literal remains in `run_pi.sh`, which is outside this step's permitted changes. | `docs/vision-model-evaluation.md`, `docs/mcp.md` | PARTIALLY RESOLVED | Separately remove or parameterize the site-specific deployment literal in `run_pi.sh`; assess repository/public-history exposure according to project policy. |
| PHOS-DOC-008 | P1 | DOCUMENTATION CORRECTION | Marked LLM conversation as scaffolding/proposed, removed the current Home Assistant tools claim, and clarified later deterministic voice-command/MCP implementation versus still-deferred features. | `src/robot/ai/` versus runtime composition; `src/robot/interaction/`, MCP server; `docs/features.md`, roadmap and tests. No native HA integration was found. | `docs/ai.md`, `docs/architecture.md`, `docs/current-state.md`, `docs/development.md`, `docs/roadmap.md` | RESOLVED | Keep future integration claims explicitly labeled until implemented and tested. |
| PHOS-DOC-009 | P1 | DOCUMENTATION CORRECTION | Rechecked rather than changing the installer text. CCS811 is implemented and available through the environmental dependency (`smbus2`) included in `.[all]`; the installer summary's CCS811 mention is not a false capability claim. | `pyproject.toml` environmental extra; CCS811 provider/service/configuration and tests; `scripts/install-phos.sh` installs `.[all]`. | None | NO LONGER APPLICABLE | No correction needed. |
| PHOS-DOC-010 | P2 | REQUIRES FURTHER VERIFICATION | Confirmed the tracked `config/phos-pi.json` remains ambiguous; it is not the supported active runtime format. Did not rename/archive it or assume its intended use. | `git ls-files`; `ConfigRepository._format_for_path`; `docs/configuration-migration.md`; repository references. | None | REQUIRES VERIFICATION | Determine whether the file is a historical artifact, fixture or abandoned profile before changing its location/status. |
| PHOS-DOC-011 | P2 | STRUCTURAL IMPROVEMENT | Left navigation untouched as required. | `mkdocs.yml` still has Home, User & Maker Guide, Developer & Architecture, Roadmap and Releases at top level; MQTT pages remain listed in both sections. | None | DEFERRED | Design and implement exactly two sections in a separately approved navigation step; do not move/delete pages without review. |
| PHOS-DOC-012 | P2 | VISUAL IMPROVEMENT | No Mermaid renderer or diagram was added/changed. | 39 Mermaid fences across 17 pages; `mkdocs.yml` configures a fence but not a rendering runtime; no browser check performed. | None | DEFERRED | Decide renderer/deployment policy and browser-check the generated site before claiming visual rendering. |
| PHOS-DOC-013 | P2 | STRUCTURAL IMPROVEMENT | Kept pages and navigation intact; corrected only factual cross-page contradictions. | STEP 01 overlap groups; repeated product, install, hardware, MCP, voice and status material. | No content merges. | DEFERRED | Apply the canonical-page map during a future structure step, keeping short summaries and links. |
| PHOS-DOC-014 | P2 | VISUAL IMPROVEMENT | Did not create screenshots, photographs or diagrams. | No current Web Admin screenshot or complete verified physical wiring photo sequence identified. | None | DEFERRED | Capture genuine current UI/hardware visuals only during browser/hardware validation and label the tested revision. |
| PHOS-DOC-015 | P2 | REQUIRES FURTHER VERIFICATION | Clarified that the 1.1.0, 1.2.0 and 1.8.0 candidate checklists are historical snapshots, not proof that gates were completed. Release-page omissions and tag history remain unresolved. | `git tag --list` contains 1.2.1, 1.5.0 and 1.6.0; corresponding entries are absent from current release navigation. | `docs/releases.md`, `docs/release-1.1.0.md`, `docs/release-1.2.0.md`, `docs/release-1.8.0.md`, `docs/roadmap.md` | PARTIALLY RESOLVED | Confirm which tags were published and add or explain records only from verified release evidence. |
| PHOS-DOC-016 | P3 | DOCUMENTATION CORRECTION | Replaced the roadmap's stale “remote API/MCP/STT/voice commands all deferred” presentation with current implemented/deferred distinctions; marked dated 1.0/1.4 checklists as historical snapshots. | REST/MCP/interaction implementation and tests; `docs/features.md`, `docs/voice-commands.md`; multiple status pages remain overlapping. | `docs/roadmap.md`, `docs/current-state.md`, `docs/releases.md`, historical release records | PARTIALLY RESOLVED | Structural duplication across current-state, features, roadmap, contributing and releases remains for a later ownership pass. |
| PHOS-DOC-017 | P3 | EDITORIAL IMPROVEMENT | Deferred broad readability/glossary and procedural rewrite; only direct factual edits were made. | STEP 01 user-page terminology and expected-result observations. | None | DEFERRED | Address through the later audience/structure and editorial pass; do not mix it with factual fixes. |
| PHOS-DOC-018 | P3 | REQUIRES FURTHER VERIFICATION | No external-link checker or browser was run. Strict MkDocs build was run. | MkDocs local build does not validate remote URL availability or browser appearance. | None | REQUIRES VERIFICATION | Run a separately approved external-link and visual check; distinguish remote failures from build errors. |

## 4. Confirmed documentation corrections

### Configuration and migration

- `docs/development.md` now names all 23 current top-level YAML sections and points to `config/phos.yaml` plus `RuntimeConfig` as the sources of fields/defaults/validation. The field table is explicitly partial.
- The loader's actual behavior is described: YAML only; one selected file; explicit compatibility defaults for selected older shapes; strict validation for other required/unknown fields; config-relative paths; explicit deprecated CLI overrides; no generic environment overlay. SDK credential/region resolution is distinguished from application configuration.
- The supported JSON migration tool validates a legacy JSON document already matching the supported `RuntimeConfig` shape. It does not convert arbitrary old flat fields; the older field map in the development guide is labeled for manual conversion.
- Web Admin's reuse of the canonical configuration/validation boundary and separate secret store is stated. Secret values do not belong in YAML.
- `docs/installation.md` and `docs/configuration-migration.md` now explain the `run_pi.sh` condition: YAML seeding only happens when no YAML, YML or legacy JSON file exists at the destination. A legacy `.json` or `.yml` can therefore suppress the `.yaml` file expected by systemd. Existing files are not overwritten by that seeding step. If no recognized destination config exists but local `config/phos.yaml` is absent, the copy fails. No unverified workaround is offered.

### Python, platform and hardware

- Documentation distinguishes package metadata (`>=3.9` base), the Python 3.11 full installation/CI baseline, optional MCP/ESPHome dependency markers, and the absence of a full compatibility matrix. Python 3.13 is no longer claimed as a verified full installation/hardware baseline.
- Raspberry Pi 3 with graphical Raspberry Pi OS and 800×600 display is described as the documented reference. The OS release is explicitly unpinned; installer checks are not presented as proof of every accepted distribution/board. Pi 4/5 are not presented as validated replacements.
- The installation procedure now separates required eyes-only hardware from optional camera, microphone, speaker, environmental, motion, ESP32 and LED-ring hardware. Camera smoke testing is conditional; the display demo is camera-free.
- General README installation no longer forces `git switch dev`; the clone follows the repository's configured default branch, while the install guide advises audited revisions.

### Runtime feature and protocol status

- AI documentation now identifies LLM provider/agent contracts as scaffolding and marks conversational composition as undelivered. Its source paths now match the checkout.
- Home Assistant documentation no longer says actions are currently exposed as robot tools. Current pages say no native integration/tool set is implemented and support is deferred.
- Voice-command and MCP subscription status is corrected in roadmap/architecture/current-state: deterministic command routing is implemented and opt-in; MCP events/resource subscriptions are implemented; LLM conversation, wake word, continuous listening and Home Assistant remain deferred. Notifications remain reread cues and do not initiate external reasoning.
- Roadmap's status table now distinguishes implemented REST/MCP/STT/TTS from deferred conversational LLM/HA and incomplete hardware validation.
- Old 1.0/1.1/1.2/1.8 release-candidate checklists are identified as historical snapshots where they conflicted with tags/current implementation. The recorded checklists are not asserted as completed.

### Privacy examples

- Removed the named private Pi/account and developer filesystem path from documentation. MCP endpoint examples now use the reserved documentation address and a bridge path placeholder with replacement instructions.
- `run_pi.sh` still contains a site-specific deployment destination. It was not changed because this step explicitly prohibits modifying scripts. This report does not reproduce the literal and does not assert a password/token leak.

## 5. Implementation issues requiring separate fixes

### PHOS-DOC-002 — transfer/migration edge (P0)

The seed condition in `run_pi.sh` checks for the absence of `.yaml`, `.yml`, and `.json`; if any exists, it skips copying local `config/phos.yaml`. The systemd unit passes `config/phos.yaml` explicitly. Therefore a JSON-only or YML-only destination can still lack the file used by the service. When the destination has no recognized config but the local source YAML is missing, `rsync` fails under `set -e`. The script's seed operation does not overwrite existing user files. This is source-level control-flow evidence; it was not reproduced on a Pi. No safe remote migration procedure was verified. Correct script behavior and add tests in a separate implementation task.

### PHOS-DOC-003 — Python install constraint (P1)

Package metadata allows Python 3.9+, while MCP/ESPHome dependencies are excluded below Python 3.11 by markers. The unified installer does not reject older Python and its smoke-check imports `aioesphomeapi` and `zeroconf` unconditionally after installing `.[all]`. This creates an install/smoke-check mismatch below 3.11. Align the installer/metadata/extras/CI after maintainers choose the supported package range; documentation alone cannot remove the mismatch.

### PHOS-DOC-007 — deployment identifier

Documentation examples have been neutralized, but `run_pi.sh` still embeds an environment-specific deployment destination. This script change is outside scope. A separate privacy/security hygiene review should replace it with explicit local configuration or a placeholder without publishing the literal in the remediation report.

## 6. Deferred structural, missing, visual and editorial work

- Exactly-two-section MkDocs navigation, page moves, merging, and canonical ownership are not implemented. `mkdocs.yml` remains unchanged.
- A complete backup/restore and tested update/rollback guide is still missing. Existing admin copy instructions cover a configuration file only and should not be mistaken for a full system recovery plan.
- Mermaid rendering was not added; the diagrams were not visually rendered or reviewed in a browser.
- No screenshots, photographs, pinout art or new diagrams were made. Existing visual assets were not browser-checked.
- External links were not checked. Broad terminology/readability changes were deferred.
- The orphan/ambiguous `config/phos-pi.json` was not moved or deleted. Its intended use requires owner confirmation.
- Release tag records for 1.2.1, 1.5.0, 1.6.0 and the 1.9.1/source mismatch require maintainer/release-policy confirmation; no release version was changed.

## 7. Files modified

Existing documentation files changed:

- `README.md`
- `docs/ai.md`
- `docs/architecture.md`
- `docs/build-phos.md`
- `docs/configuration-migration.md`
- `docs/current-state.md`
- `docs/development.md`
- `docs/hardware-bom.md`
- `docs/installation-overview.md`
- `docs/installation.md`
- `docs/mcp.md`
- `docs/mqtt.md`
- `docs/release-1.1.0.md`
- `docs/release-1.2.0.md`
- `docs/release-1.8.0.md`
- `docs/releases.md`
- `docs/roadmap.md`
- `docs/vision-model-evaluation.md`
- `docs/web-administration.md`

New audit deliverable: `docs-audit/step-02-technical-consistency.md`.

Preserved without modification: `docs-audit/step-01-documentation-audit.md` and all unrelated working-tree content. No `mkdocs.yml`, application source, firmware, config, script, dependency, test or CI file changed.

## 8. Validation results

| Check | Result |
|---|---|
| `.venv/bin/mkdocs build --strict` | **PASS** after the final documentation edits; build completed successfully. Material for MkDocs printed its upstream MkDocs 2 compatibility notice; it was not a build error. |
| `git diff --check` | **PASS** for tracked changes. The new untracked report was separately checked for trailing whitespace as part of final working-tree review. |
| Link/config/command review | Relevant internal links, changed configuration prose and installation commands were manually reviewed. Strict MkDocs confirms local navigation/build processing, not remote links. |
| Python compilation/tests | Not run; no Python source changed and application tests were not required for this documentation-only step. |
| Browser/Mermaid/remote links | Not run. No browser rendering or external URL availability is claimed. |
| Raspberry Pi / firmware / hardware | Not run. No live hardware, model, connection, or physical validation is claimed. |

## 9. Remaining risks and limitations

- **Unresolved P0:** PHOS-DOC-002 remains an implementation fix. The user-facing docs warn against that transfer path for JSON-only/YML-only destinations but do not repair its behavior.
- **Python policy:** docs state current metadata and tested baseline, but actual package/install support below/above 3.11 remains unverified and installer logic is inconsistent.
- **Release policy:** tag 1.9.1 versus package 1.9.0 and omitted tag release pages remain unexplained. No release content was invented.
- **Privacy:** documentation examples were sanitized, but the site-specific transfer-script destination remains out of scope.
- **Recovery:** complete backup/restore, update and rollback guidance remains absent.
- **Visual and network checks:** Mermaid/browser output, screenshots, hardware wiring visuals and remote URLs were not validated.
- **Hardware/platform:** documented models/OS/Python constraints reflect repository evidence, not a new test matrix. Hardware and external firmware/bridge repositories were not exercised.

## 10. Recommended scope for STEP 03

1. Fix and test the YAML transfer/migration edge and the Python installer minimum/smoke-check mismatch in a separately authorized implementation task.
2. Resolve with maintainers the 1.9.1 tag/package version mismatch, missing tag records, and purpose of `config/phos-pi.json`; avoid fabricating release notes.
3. Replace the site-specific transfer destination with a safe configurable mechanism in a separate script change.
4. Once these facts are settled, implement the approved exactly-two-section User Guide / Technical Documentation navigation without removing pages.
5. In a separate user-documentation increment, design and verify complete backup/restore/update/rollback procedures, then capture real browser/hardware visuals and run external-link checks.

STEP 03 has **not** been started.
