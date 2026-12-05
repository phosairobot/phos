# STEP 06 — PHOS Quick Start and End-User Installation Documentation

**Audit date:** 2026-12-03  
**Repository:** `phosairobot/phos`, branch `refactor/review-documentation`  
**Scope:** Documentation-only. Runtime source, scripts, configuration, tests and dependencies were inspected read-only and not changed.

> **Owner decision:** The proposed Step 06 installation documentation changes
> were deferred after this report was written. The Quick Start, installation,
> build overview, Home link and navigation edits were selectively rolled back
> to their post-Step-05B state. This report is retained as a record of the
> deferred proposal, not as the current published installation guidance.

## 1. Summary

`docs/installation-overview.md` is now the canonical Quick Start at its
existing public URL. It gives a linear route from minimum hardware and
Raspberry Pi OS preparation to the official installer and the first local PHOS
display run. The default complete configuration already starts with eyes only;
no configuration edits, camera, extra sensors, ESP32 or external AI agent are
needed for that first run.

`docs/installation.md` remains the detailed installation and setup reference.
It now documents Raspberry Pi OS preparation, the installer’s actual
permissions and behavior, expected completion, the existing Python limitation,
and actionable failure diagnostics. `docs/build-phos.md` points users to the
Quick Start for installation and retains build choices and optional
experiments. The Home page and one existing navigation label now point to the
Quick Start.

This work does not resolve PHOS-DOC-002, PHOS-DOC-003 or PHOS-DOC-009. No
installer, service, physical hardware, browser or Web Admin session was run.

## 2. Source inspection and established baseline

The audit reviewed the prior Step 01–05B reports; the existing overview,
installation, build, hardware, migration, development, README and Home pages;
the relevant navigation; `scripts/install-phos.sh`; `config/phos.yaml`,
`pyproject.toml` and `deploy/phos.service`. The script was inspected but not
executed. Prior audit reports were left unchanged.

The official end-user procedure is to obtain the repository and run
`./scripts/install-phos.sh` from the checkout. The development helper
`run_pi.sh` is a separate fixed-host file-transfer workflow. It does not
install dependencies, validate configuration or restart PHOS and is not part
of the Quick Start.

The current installer source establishes that it:

- requires `apt-get`, a Debian-family OS identifier, processor name `armv7l`
  or `aarch64`, and a `python3` executable;
- uses `sudo` for APT package installation when invoked as a non-root user;
- installs system packages, creates `.venv` only when missing, installs
  `.[all]`, downloads and checksum-verifies the configured ONNX model, and
  runs imports, OpenCV checks, `RuntimeConfig.from_file()` and `pip check`;
- relies on the checkout’s `config/phos.yaml`, does not create or merge user
  configuration, and does not start PHOS or install/enable its systemd unit;
- prints `PHOS installation complete.` and the foreground launch command only
  after its checks succeed.

The documented foreground command is:

```bash
cd ~/phos
PYTHONPATH=src .venv/bin/python -m robot.main --config config/phos.yaml
```

It must be run from the local graphical desktop for eyes to appear on the
attached display. `deploy/phos.service` is a separate managed-startup option
explained in the detailed guide.

## 3. Python and operating system limits

Package metadata declares Python `>=3.9`. CI and the documented full-install
baseline use Python 3.11. The installer only tests for the existence of
`python3`; it does not enforce a version or validate an existing virtual
environment. Its fixed smoke check imports `aioesphomeapi` and `zeroconf`
unconditionally, while their optional dependencies are marked for Python
3.11+. The complete Raspberry Pi OS/Python compatibility matrix is not
established. Python 3.11 is identified as the documented baseline, not as a
physical verification result. Users are advised to capture Python version,
processor architecture, OS release and the full error, and to seek maintainer
guidance rather than applying a guessed interpreter workaround.

The installer checks processor architecture and Debian-family platform; this
is not a compatibility guarantee for every distribution or Pi model. The
repository does not pin a Raspberry Pi OS release. The Quick Start links to
official Raspberry Pi Imager and getting-started instructions, asks for the
desktop OS variant, and makes Wi-Fi/SSH optional when Ethernet and local
desktop access are used.

## 4. Documentation changes

- **`docs/installation-overview.md`:** repurposed as Quick Start, preserving
  its path. Added minimum and optional hardware, setup accessories, Imager
  steps, user/network preparation, repository clone and installer command,
  Python caveat, default configuration, foreground first run, expected display
  result, optional Web Admin entry and next links.
- **`docs/installation.md`:** added OS preparation and clarified the official
  installer’s executable status, invocation, sudo use, network needs,
  installation effects, non-effects, success message and troubleshooting
  diagnostics. Existing full configuration, optional feature, Web Admin and
  service guidance remains the detailed reference.
- **`docs/build-phos.md`:** removed its duplicate installation sequence and
  points to the Quick Start while retaining hardware selection and optional
  experiments.
- **`docs/index.md`:** the Home page’s existing Get Started button now points
  to the Quick Start.
- **`mkdocs.yml`:** renamed the existing Installation overview navigation label
  to Quick Start without moving pages or restructuring navigation.
- **This report:** records the source evidence, decisions, open issues and
  validation.

No unique installation procedure was removed: the former overview contained a
short path summary, while the detailed commands and feature guidance remain in
`docs/installation.md`. The previous Step 01–05B audit reports were not
modified. No existing public page URL was changed and no competing Quick Start
was added.

## 5. Outstanding findings and documentation conflicts

- **PHOS-DOC-002 — unresolved:** `run_pi.sh` can skip canonical YAML seeding
  when the target contains only `.yml` or `.json`, while the service selects
  `config/phos.yaml`. No verified remote workaround is available. The Quick
  Start does not recommend this development helper.
- **PHOS-DOC-003 — unresolved:** package Python metadata, installer checks,
  optional dependency markers and smoke imports remain inconsistent. The
  documentation states the evidence and does not change the supported range.
- **PHOS-DOC-009 — unresolved / source-history conflict:** a read-only search
  of current `src/`, `config/`, `tests/` and package metadata found no active
  CCS811 provider/configuration or dependency, while the installer summary
  still names CCS811. The Step 02 audit report previously concluded CCS811 was
  implemented; Step 05B subsequently recorded the opposite source finding.
  These records conflict. The issue remains open for maintainer reconciliation;
  this step does not edit the implementation or historical audit reports.

The installer may fail on platform or smoke-check dependencies even when no
optional hardware is attached. This limitation is explained without implying
that the corresponding physical devices are mandatory. The default config has
Web Admin disabled; it is presented only as an optional next step. The
installer does not create a service, start the application, or configure
optional devices.

## 6. Verification and limitations

The documentation build and whitespace check were run after the final edits:

```text
.venv/bin/mkdocs build --strict — passed (exit code 0)
git diff --check — passed (exit code 0; no whitespace errors)
```

MkDocs printed its Material for MkDocs upstream warning about planned MkDocs
2.0 compatibility changes; the strict documentation build itself completed.

No application tests are appropriate for this documentation-only change. The
installer was not executed, no system packages were installed, and no Pi,
display, OS image, browser or hardware was available for acceptance. MkDocs
validates the documentation build and local references; it does not verify
browser appearance or external link availability.

PHOS-DOC-002, PHOS-DOC-003 and PHOS-DOC-009 remain remediation items. This
report authorizes no implementation work and does not mark any of them
resolved.
