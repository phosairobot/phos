---
hide:
  - toc
classes:
  - phos-home
---

# PHOS 1.10.0 release candidate

PHOS 1.10.0 is an unpublished release candidate. Its authoritative application
version is `robot.__version__ == "1.10.0"`. This record describes source changes
since the historical 1.9.1 tag; it does not create or move a Git tag.

## Physical connectivity foundation

- Added a provider-neutral physical-observation lifecycle alongside existing
  native hardware integration.
- Added optional MQTT external observations, including discovery review,
  explicit source registration, semantic mappings, authorization, lifecycle
  diagnostics, availability, and freshness handling.
- Added optional encrypted ESPHome Native API devices with manually configured
  device inventory, numeric and supported binary mappings, explicit
  authorization/revocation, reconnect handling, and optional descriptive zone
  metadata.
- Authorized external observations appear in MCP physical context with source
  identity, provenance, availability, freshness, and mapping metadata. Native
  measurement history remains native-only.

## Administration and security

- Web Administration adds MQTT connectivity management, ESPHome device and
  inventory management, semantic mapping and authorization controls, provider
  diagnostics, and write-only credential management.
- MCP bearer authentication fails closed when no bearer credentials are
  configured. Explicit No Authentication and Mixed modes retain their selected
  anonymous profile with an administrator confirmation path.
- Credential issuance, rotation, and revocation use the encrypted secret store;
  credential values are never returned after their one-time issuance view.
- External-observation authorization, revocation, provider isolation, and
  lifecycle transitions are enforced before the MCP projection.

## Installation and compatibility

- `robot.__version__`, dynamic setuptools metadata, and OpenAPI metadata are
  consistent at 1.10.0.
- At the 1.10.0 release, base package metadata supported Python 3.10 or newer;
  MCP, ESPHome, and the complete Raspberry Pi installer required Python 3.11
  or newer. Current package metadata requires Python 3.11+; see the
  [current installation guide](installation-overview.md).
- The established source-based Raspberry Pi installer remains the supported
  complete installation path. It uses Raspberry Pi OS system OpenCV rather than
  installing a competing PyPI OpenCV distribution.

## Acceptance record

- Focused security, version, packaging, and documentation acceptance passed.
  The wheel and source distribution were built; a wheel rebuilt from the source
  distribution, a clean Python 3.11 installation, and the relevant optional
  MQTT, ESPHome, MCP, and Web dependencies were verified.
- The maintainer reports that the performed essential real-device acceptance
  procedure completed successfully. This is maintainer-reported hardware
  evidence, not independent verification by the coding agent.
- Final automated regression ran locally with 1,841 passing tests and one
  expected OpenCV-dependent skip. Ten listener-dependent MCP, MQTT, and Web
  tests could not bind localhost in the restricted validation sandbox and
  therefore require a localhost-capable CI or maintainer environment. Strict
  documentation validation passed locally.

## Limits

MQTT and ESPHome are observation integrations, not a general-purpose IoT
management platform. PHOS does not provide ESPHome device control, source
fusion, distributed historical intelligence, or a spatial-context engine.
Zone metadata is descriptive configuration only. Hardware cases not explicitly
recorded remain unverified; see the roadmap and hardware documentation.
