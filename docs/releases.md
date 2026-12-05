---
hide:
  - toc
classes:
  - phos-home
---

# Releases

## PHOS 1.10.0 (release candidate)

**Physical Connectivity & Secure Agent Access.** `robot.__version__` reports
**1.10.0**. This unpublished release candidate adds optional MQTT and encrypted
ESPHome Native API observations through the provider-neutral physical context,
Web Administration mapping/authorization controls, and fail-closed MCP bearer
authentication. It does not rewrite the historical 1.9.1 tag or earlier release
records.

[Read the 1.10.0 release record](release-1.10.0.md){ .md-button .md-button--primary }

## PHOS 1.9.0 (historical)

**Physical Context & Object Awareness.** At the 1.9.0 release candidate,
`robot.__version__` reported **1.9.0**. This historical record does not describe
the current development version or alter the existing 1.9.0/1.9.1 tags. The
source added bounded RAM-only temporal physical history, a
documented agent composition pattern for physical context, and optional
on-demand NanoDet object awareness through MCP. Object awareness remains
disabled by default and requires an operator-supplied local model; no images,
identities, boxes, or object history are retained.

[Read the 1.9.0 release record](release-1.9.0.md){ .md-button .md-button--primary }

## PHOS 1.8.0

**MCP & Runtime Administration Stabilization.** The authoritative source
version is **1.8.0**. It includes permission-checked semantic MCP tools and
Resources over Streamable HTTP, stdio bridge Resource forwarding, the
on-demand `phos://vision/snapshot` JPEG Resource, and immediate Web Admin
Camera Preview/log-level updates through the runtime lifecycle boundary.
Automated coverage is in place.

[Read the 1.8.0 release record](release-1.8.0.md){ .md-button .md-button--primary }

## PHOS 1.7.0

**External Hardware Controller & Semantic LED Control.** The authoritative
source version is **1.7.0**. It adds the generic `phos-hw` v1 serial controller
boundary, controller-backed semantic sensors, capability-aware LED output, and
the semantic LED API/control path. The Raspberry implementation is covered by
hardware-free protocol, controller, lifecycle, Web Admin, and semantic-LED
tests. Use the official [phos-esp32 companion firmware](https://github.com/phosairobot/phos-esp32).

[Read the 1.7.0 release record](release-1.7.0.md){ .md-button .md-button--primary }

## PHOS 1.4.0 — Voice & Interaction Foundation

The authoritative source version is **1.4.0**. It adds the startup and touch
interaction foundation plus explicit local microphone capture, VAD, pre-roll,
and provider-neutral Vosk STT baseline validated on Raspberry Pi 3.

[Read the 1.4.0 release record](release-1.4.0.md){ .md-button .md-button--primary }

## PHOS 1.3.0 — Presence, Attention & Expression Awareness

The authoritative source version is **1.3.0**. It adds semantic Presence and
Attention, transient LED arrival/departure reactions, observed facial-expression
telemetry, and cautious expression reactions with realtime Web Admin visibility.
Automated regression has passed.

[Read the 1.3.0 release record](release-1.3.0.md){ .md-button .md-button--primary }

## PHOS 1.2.0 — Remote API historical release

The authoritative source version is **1.2.0**. It adds the authenticated,
provider-neutral Remote API, capability discovery, temporary overlay control,
local OpenAPI/Swagger documentation, and SSE event compatibility transport.
The associated record preserves its release-candidate checklist from before
the tag existed; the checklist is not evidence that every gate was later
completed.

[Read the 1.2.0 release record](release-1.2.0.md){ .md-button .md-button--primary }

## PHOS 1.1.0 — historical source release

The authoritative source version is **1.1.0**. It extends the 1.0 baseline with
implemented optional environmental sensing, air-quality interpretation, motion
awareness, WS2812B behavior, overlays and visual-source arbitration. The release
record retains its original pre-tag readiness checklist; the repository now
contains a 1.1.0 tag, but this page does not assert that every historical gate
was subsequently completed.

[Read the 1.1.0 release record](release-1.1.0.md){ .md-button }

## PHOS 1.0.0

The frozen 1.0 scope established the animated-eye runtime, camera tracking,
optional local/AWS expression observations, canonical configuration and trusted-
LAN Web Admin baseline.

[Read the 1.0.0 release record](release-1.0.0.md){ .md-button }

For what is next—and what is expressly deferred—see the [roadmap](roadmap.md).
