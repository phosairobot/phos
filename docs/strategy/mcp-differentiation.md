---
hide:
  - toc
classes:
  - phos-home
---

# MCP differentiation: physical evidence and expressive interaction

Status: product and architecture strategy; proposed capabilities are not release
claims. The [architecture audit](../architecture/physical-intelligence-vision.md)
owns implementation evidence and milestone gates.

> Give your agent physical context and a way to communicate beyond chat. PHOS connects supported sensors to AI agents and turns authorized requests into expressive eyes, speech, and visual signals.

## Product focus

PHOS connects an agent's digital task to bounded physical observations and gives
authorized communication an embodied form. Its value grows when an agent can
tell what was observed, where it applies, how old it is, what evidence is missing,
and which expressive action is currently permitted. A large protocol catalog
alone cannot supply those distinctions.

Current PHOS already supports semantic physical context, qualified perception,
RAM-only history, evidence readiness, MCP resources/change cues, and permission-
checked expressive operations. Their implementations are in
`src/robot/services/physical_context.py`, `physical_assessment.py`,
`temporal_history.py`, `agent_permissions.py`, `src/robot/mcp/server.py` and the
existing Core/UI/Voice paths. Spatial multi-source interpretation remains a
proposal. MQTT and ESPHome Native API are implemented as bounded,
observation-only integrations; this does not imply source fusion, spatial
interpretation, or generic device control.

## Differentiation commitments

| Value | Existing foundation | Proposed extension and evidence of usefulness |
| --- | --- | --- |
| Semantic physical context | Domain observations instead of driver details | Source/space-aware evidence answers a real agent question without exposing raw device control |
| Evidence over plausible stories | Freshness, bounded history, `pci-01a` readiness and gaps | Every distributed answer cites permitted sources/time/quality and admits unknowns or conflict |
| Physical perception | Face tracking, presence/attention, expression observations, on-demand objects | Combine only explicitly scoped observations; no identity, emotion, metric location or causal claims without evidence |
| Spatial/temporal awareness | Robot-local context and receipt-time history | Configured spaces, independent source histories and qualified temporal overlap; no invented room localization |
| Multi-source semantics | Existing domain interpreters and assessment | One approved deterministic rule at a time, with lineage and disagreement behavior |
| Provider-independent MCP | Shared application/identity/permission boundaries | Optional connectivity changes neither the client's device vocabulary nor existing expressive contracts |
| Authorized expression | Eyes, TTS/playback, semantic signals, expiring thinking lease | Preserve arbitration, permissions, privacy and bounded requests under provider failure |
| Local-first operation | Native runtime and optional subsystems | No required broker, Home Assistant, cloud identity, cloud perception or LLM in the evidence engine |

These are intended product properties, not claims that every existing optional
STT/TTS/expression provider works offline. Existing cloud-backed provider choices
remain optional; physical-context interpretation must not acquire that dependency.

## Agent tasks that justify the design

- **“What physical context is available for this conversation?”** Read existing
  context, disclose unavailable/stale sections, and use perception only within
  its visibility limits. Future distributed sources add explicit space labels,
  not unexplained measurements from another room.
- **“Did the temperature change during my task?”** Use current context, assessment
  and bounded history together. Cite the actual window and source; report gaps
  rather than assuming continuity. Source-aware history prevents mixing two
  sensors into a false trend.
- **“Are these observations consistent?”** A future scoped rule can preserve two
  conflicting readings or qualified corroboration. It cannot identify a cause
  solely from temporal coincidence.
- **“Let the user know the task finished.”** The agent requests an existing
  permitted expression, speech or canonical signal. PHOS owns capability checks
  and expressive arbitration. A sensor message cannot authorize that request.

These tasks do not require a scene scheduler, switch catalog, thermostat control,
arbitrary service execution, or an automation rule marketplace. If another system
owns home automation, it remains an optional integration/tool layer; PHOS's
physical evidence and expression remain independently useful.

## Competitive scope and rejected directions

This strategy defines PHOS's boundary without making unverified claims about
other products. Do not build a Home Assistant clone, generic dashboard or a thin
raw-entity MCP wrapper. Reuse Web Admin for configuration/diagnostics, not as the
product's reasoning core. Do not introduce a parallel sensor manager, database,
event bus, or agent framework to make the platform appear broader.

Start with native USB serial, optional MQTT and optional ESPHome Native API only.
Read-only sensor connectivity proves evidence quality before any future actuator
discussion. Keep the existing eyes/speech/signals central; new external actuator
control and other protocol implementations are outside this initiative.

## Sequence, acceptance and product risks

Follow PI-1 through PI-7 in the audit: native provenance, source-aware history,
one bounded MQTT slice, one ESPHome slice, explicit spatial/fusion projection,
only then any necessary opt-in MCP extension and measured Pi 3 verification.
No roadmap row authorizes the next implementation automatically.

Measure success through correctness and continuity, not device counts: unchanged
native/MCP regressions; explicit unknowns under missing evidence; separate
same-metric sources; no cross-space privacy leakage; repeatable deterministic
assessment; bounded CPU/RAM/latency; no native expression loss during network
outages. Record hardware measurements rather than invent performance targets.

The main risks are unsupported semantic claims, source aliasing, misplaced room
bindings, privacy expansion through occupancy data, dependency cost on Pi 3,
and drift between proposal and release messaging. Mitigate them through explicit
provenance, configuration revisions, rule-specific tests, separately approved
visibility policy, measured limits and the audit's current/proposed distinction.

The next implementation should be PI-1: internal provenance for one existing
native temperature path, with current outputs preserved. It provides a reviewable
foundation without prematurely expanding transports or agent contracts.
