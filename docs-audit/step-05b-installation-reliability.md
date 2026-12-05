# Installation and Development Workflow Documentation Verification — STEP 05B

**Audit date:** 2026-12-03  
**Repository:** `phosairobot/phos`, branch `refactor/review-documentation`  
**Scope:** Read-only implementation inspection and documentation corrections. No implementation behavior was changed.

## 1. Summary

The official end-user installation workflow is cloning the repository on the
Raspberry Pi and running `./scripts/install-phos.sh`. `run_pi.sh` is a separate,
site-specific development deployment utility. It transfers files to a fixed Pi
host; it does not install dependencies, validate configuration or restart the
service.

Inspection confirmed three outstanding implementation findings:

- **PHOS-DOC-002 — unresolved:** `run_pi.sh` skips canonical YAML seeding when
  the target has only a legacy `.yml` or `.json` file, while the systemd unit
  explicitly starts with `config/phos.yaml`.
- **PHOS-DOC-003 — unresolved:** package metadata permits Python 3.9+, while
  the installer does not enforce a Python version and its fixed smoke check
  imports packages that optional extras may omit on Python versions below
  3.11.
- **PHOS-DOC-009 — unresolved:** current source has no active CCS811 provider
  or configuration, while historical documentation and the installer's
  completion summary still mention CCS811.

These are documented findings, not fixes. No workaround was verified for the
remote legacy-only configuration case. The existing JSON migration tool is a
local, explicit operation requiring the JSON file and PHOS checkout together.
No Raspberry Pi installation or hardware validation was performed.

## 2. Scope reset and reverted Step 05B changes

The documentation-only owner instruction superseded the former Step 05B
implementation request. The following tracked implementation files had been
modified during that work and were restored to their pre-Step-05B contents:

- `run_pi.sh`
- `scripts/install-phos.sh`
- `tests/test_esphome_packaging.py`
- `tests/test_opencv_packaging.py`
- `tools/migrate_phos_json_to_yaml.py`

These newly created implementation/test files were removed because they were
introduced solely by Step 05B:

- `scripts/check-python-version.sh`
- `tests/test_install_reliability.py`
- `tools/check_installation.py`
- `tools/initialize_phos_config.py`

After restoration, the diff for the five tracked implementation files was
empty, and none of the four created files remained. No implementation changes
could not safely be reverted. The pre-existing Step 01–05 documentation,
README and MkDocs changes were preserved.

## 3. Actual workflows

### Official end-user installation

The documented workflow is:

```bash
git clone https://github.com/phosairobot/phos.git phos
cd ~/phos
./scripts/install-phos.sh
```

The script checks a Debian-like platform and `armv7l`/`aarch64`, checks that
`python3` exists, installs its APT packages, creates `.venv` only when it is
absent, installs `.[all]`, obtains and verifies the local ONNX model, runs a
fixed import smoke check and runs `pip check`. It does not initialize or merge
configuration and does not start the service. It calls
`RuntimeConfig.from_file()` during the smoke check, so a missing or invalid
canonical `config/phos.yaml` prevents successful completion. The checkout
normally supplies that file.

The smoke check imports `tkinter`, `RPi.bme280`, `boto3`, `bmp280`, `cv2`,
`flask`, `rpi_ws281x`, `smbus2`, `aioesphomeapi`, `zeroconf` and `Picamera2`
without conditionalizing those imports on enabled features or physical
hardware. This is a software-side limitation for a minimal installation; it
does not imply that the associated peripherals are required by the runtime.

### Development deployment

`run_pi.sh` uses SSH/rsync to transfer checkout files to its fixed development
host (`pi@192.168.1.127`). It transfers source, scripts, metadata, deployment
files, documentation and protocol-test files. It is not the end-user installer:
it does not install dependencies, validate the deployed configuration or
restart PHOS.

The helper seeds `config/phos.yaml` only if none of these destination files
exists:

- `/home/pi/phos/config/phos.yaml`
- `/home/pi/phos/config/phos.yml`
- `/home/pi/phos/config/phos.json`

The service unit's `ExecStart` explicitly selects
`%h/phos/config/phos.yaml`. The helper neither migrates nor chooses among the
legacy formats. Its fresh-template copy also requires the source checkout's
canonical template to exist.

## 4. Finding details

### PHOS-DOC-002 — legacy-only destination suppresses YAML seed

**Status: unresolved implementation issue.**

**Root cause:** `run_pi.sh` treats the existence of any of `phos.yaml`,
`phos.yml` or `phos.json` as sufficient reason to skip copying the canonical
`phos.yaml`. The systemd unit always launches using `phos.yaml`. The helper
does not migrate the legacy file, validate what it transferred, or restart the
service.

| Destination before helper runs | Helper behavior | Service configuration path | Outcome established by source |
|---|---|---|---|
| No YAML, YML or JSON file | Copies the checkout's `phos.yaml` | `config/phos.yaml` | Canonical seed is attempted; source template must exist. |
| `phos.yaml` exists | Does not seed | `config/phos.yaml` | Existing canonical file is retained without helper validation. |
| Only `phos.yml` exists | Does not seed or migrate | `config/phos.yaml` | Canonical path is not supplied by the existing legacy file. |
| Only `phos.json` exists | Does not seed or migrate | `config/phos.yaml` | Canonical path is not supplied by the existing legacy file. |

**Affected files:** `run_pi.sh`, `deploy/phos.service`, configuration loading
and migration interfaces in the application. This audit changed none of those
implementation files.

**Impact/workflow:** A development transfer to a Pi with only a legacy
`.yml`/`.json` configuration can leave the service's configured canonical path
absent. Invalid existing canonical YAML is also left untouched by the helper.

**Verified workaround:** `tools/migrate_phos_json_to_yaml.py` supports explicit
JSON migration when the JSON source and PHOS checkout are available together;
it validates through `RuntimeConfig`, preserves the JSON original, requires
the YAML destination to be absent and writes atomically. No remote-only
`.yml`/JSON workaround through `run_pi.sh` was verified.

**Recommended future engineering fix:** Make the deployment helper's handling
of legacy configuration explicit and safe: distinguish canonical YAML from
legacy files, preserve originals, validate the canonical result before any
service action, and report a clear actionable failure when migration input is
not available. Do not silently overwrite user configuration.

### PHOS-DOC-003 — Python support and smoke-check mismatch

**Status: unresolved implementation issue.**

`pyproject.toml` declares `requires-python = ">=3.9"`. The `mcp` and `esphome`
extras have Python 3.11 markers. CI uses Python 3.11. The installer checks only
for a `python3` executable and does not check the interpreter version or
compatibility of an existing `.venv`. Its smoke check imports `aioesphomeapi`
and `zeroconf` unconditionally, although those can be omitted from dependency
resolution below their markers. This can make the official full-install
workflow fail at its fixed smoke step for a Python version accepted by package
metadata. The repository does not establish a complete Pi/Python compatibility
matrix, so this audit does not claim that every Python 3.9/3.10 install fails
or works.

**Affected files:** `pyproject.toml`, `scripts/install-phos.sh`, CI workflow
configuration and runtime imports. No metadata, installer or CI files were
changed.

**Impact/workflow:** The published package minimum and the full end-user
installer's effective requirements are not consistently enforced or
communicated. A pre-existing virtual environment is reused without a version
check.

**Verified workaround:** Use Python 3.11, matching CI and the documented full
Raspberry Pi baseline. This is a documented baseline, not a complete
hardware-verified compatibility matrix.

**Recommended future engineering fix:** Choose and enforce a single supported
Python range across metadata, extras, installer preflight, smoke checks, CI and
documentation. Make feature-optional imports conditional or constrain the
installer to a tested interpreter range.

### PHOS-DOC-009 — CCS811 support history conflicts with current source

**Status: unresolved; historical support status remains ambiguous.**

Read-only inspection found no active CCS811 provider, configuration field or
current tests in this checkout. `pyproject.toml` has no CCS811-specific extra.
However, the installer completion summary and historical records including
ADR-023, current-state and release documentation still mention CCS811. The
available evidence does not establish whether those statements describe a
removed capability or stale claims.

**Affected files:** Installer summary and historical/current-state/release
documentation, alongside the current source/configuration tree. This audit
does not alter implementation history or decide whether support should be
restored.

**Impact/workflow:** Users may infer that CCS811 hardware is supported when the
current checkout exposes no active provider/configuration path.

**Verified workaround:** None for CCS811 in the current source. Use hardware
explicitly supported by the current configuration/provider path instead.

**Recommended future engineering fix:** Establish the historical implementation
and removal status, then reconcile the completion summary and status documents
with the agreed support contract. Do not claim the issue resolved based only on
this documentation clarification.

## 5. Configuration initialization and migration

The checkout includes `config/phos.yaml`; the official installer does not
create or merge it. Runtime startup uses the canonical YAML path. The current
loader supports explicit YAML input, while legacy JSON requires the explicit
migration tool. That tool validates the converted `RuntimeConfig`, preserves
the source JSON, refuses to overwrite an existing YAML destination and writes
through the repository's atomic persistence boundary. The development helper's
file-existence guard is separate from this migration capability and does not
invoke it.

No verified general merge path was found for an existing partial YAML file.
Do not treat the helper's seed check as configuration validation or migration.

## 6. Documentation changes and remaining limitations

This revised Step 05B clarifies the installation guide, configuration
migration guidance and hardware reference, and records the investigation here.
The documentation says what the checked-out implementation does; it does not
change behavior. Earlier Step 01–05 documentation improvements remain in the
working tree.

Physical installation validation remains outstanding: no Pi, display, OS image,
package installation, camera, or other hardware check was performed for this
audit. These are software/source findings only.

## 7. Validation and stop point

The requested documentation-only verification is:

```text
.venv/bin/mkdocs build --strict
git diff --check
```

No project tests are run for this documentation-only step. No implementation
tests or application checks are represented as passing. This report does not
authorize or begin STEP 06.
