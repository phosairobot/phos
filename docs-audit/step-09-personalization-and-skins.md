# STEP 09 — PHOS Personalization, Skins and Agent Appearance Documentation

## 1. Executive summary

Step 09 makes the skin overview more useful to PHOS users, clarifies how to apply a skin through the actual Web Admin, and documents the actual distinction between global skin selection and Follow Active Agent appearance. It also records that disconnecting an agent or revoking its credential does not immediately erase its existing appearance activity lease. The built-in skin page now distinguishes code-defined built-ins from the supplied YAML catalog skin and labels its images as static illustrations rather than hardware evidence.

Read-only inspection found the existing architecture, package structure and configuration references substantially match the checked-out implementation; their detailed technical content was preserved. No source, configuration, skin-definition, test, installer, firmware, dependency or CI file was changed. No renderer, browser, or physical hardware was run.

## 2. Personalization documentation baseline

The Step 01–08 audit reports were reviewed and preserved. Personalization pages already existed at these paths:

| Path | Purpose and audience | Baseline / Step 09 treatment |
|---|---|---|
| `docs/skins/index.md` | User-facing orientation | Terms and first-use workflow were added; technical reference links remain. |
| `docs/skins/built-in.md` | User-facing skin gallery | Availability/source table and image-evidence qualification were improved. |
| `docs/skins/installing.md` | User/admin activation and runtime selection | Clarified the card Apply action, live Preview, REST/config paths, and activity-lease behavior. |
| `docs/skins/troubleshooting.md` | User-facing problem diagnosis | Added Follow Active Agent lease and global-skin reapplication cases. |
| `docs/skins/architecture.md` | Developer reference | Read and source-checked; its discovery, validation, reconciliation, rendering and fallback description remains aligned. |
| `docs/skins/structure.md` | Skin authors/developers | Read and compared with loader/importer; package and catalog layout remain aligned. |
| `docs/skins/configuration.md` | Developer/advanced author reference | Read against validators and config model; supported keys and constraints remain aligned. |
| `docs/appearance/creating-skins.md` | Skin authoring tutorial | Read against package import/validation; commands were not executed and no skin was created. |
| `docs/visual-system.md`, `docs/vision-expressions.md` | Expression/runtime context | Existing expression and behavior distinctions were retained and linked. |
| `docs/web-administration.md` | Operational Web Admin reference | Existing controls and Save/Reload/Restart distinctions were checked; not changed in Step 09. |

The User Guide skin list and technical schema are intentionally separate. Existing duplication remains where an overview links to a fuller procedure; unique technical material was not removed.

## 3. Actual supported personalization capabilities

| Capability | Supported interface | Required configuration | Implementation evidence | Validation status | Limitations |
|---|---|---|---|---|---|
| Browse code-defined built-ins | Appearance → Skins | Runtime and skin service available | `built_in_skins()` in `src/robot/ui/skins.py`; Web Admin skin projection | Source inspection; existing skin tests cover built-in baseline/export | Three code-defined IDs; not editable/deletable as built-ins |
| Browse catalog skins | Appearance → Skins | `appearance.config_file` points to a present valid catalog under active config directory | `SkinRepository._catalog()`; `config/skins.yaml` | Source inspection; existing catalog tests | Catalog presence depends on deployment/package contents; shipped config references Aurora catalog |
| Browse/import managed custom skins | Appearance → Skins | Valid `.phos-skin`/`.zip` package | `SkinRepository.import_package()`, application service and Web route | Source inspection; `tests/ui/test_skins.py` contains package validation/round-trip tests | Import creates a new local ID; no package editor/card editor |
| Preview skin | Web Admin **Preview** | Running appearance application/display services | `PhosApplicationService.preview_skin()` and lifecycle temporary appearance | Source inspection; existing lifecycle tests exercise preview application | Temporary, no auto-expiry; no skin LED palette or Physical Personality; static SVG preview is separate |
| Apply global skin | Web Admin card **Apply** | Skin available; valid canonical config | `apply_skin()` saves `appearance.global_skin_id` and executes lifecycle reload | Source inspection; existing lifecycle tests cover apply/reconciliation | Follow Active Agent may select another effective skin |
| Change global display appearance | Appearance pages and canonical configuration/API | Existing display fields and any image assets | Application configure methods, `RuntimeConfig`, Web Admin routes | Source inspection; related application/Web tests exist | Direct settings do not edit the skin package; selected skin can be reapplied during reconciliation |
| Assign skin per agent | Settings → Agents | Known skin ID, agent identity | `AgentManagementService.update_agent()`, `AgentIdentity.skin`, `agents.html` | Source inspection; agent credential/management tests cover assignment read models | Assignment only becomes effective in Follow Active Agent mode and while selected |
| Select active agent skin | Appearance → Skins mode and Settings → Agents policy | `follow_agent`, participation, assigned available skin, accepted activity | `AgentAppearanceActivityTracker`, `automatic_appearance_config()` | Source inspection; `tests/test_agent_credentials.py` includes priority/lease arbitration tests | One shared physical display; disconnect/revocation does not immediately clear an existing lease |
| Select skin using REST config update | Authenticated `PATCH /api/v1/config` | Valid canonical `appearance` fields and a known skin ID | `api.py`, `PhosApplicationService.update_config()` | Source inspection; no REST call executed | Partial runtime config update, not catalog/package CRUD |
| Select skin through MCP | Not supported as a direct skin operation | N/A | MCP tools contain no skin list/import/apply method | Source inspection | Accepted activity can indirectly influence administrator-configured Follow Active Agent selection |

Existing automated tests were inspected but not run, as required by the documentation-only request. No physical validation is inferred from them.

## 4. Skin, expression, animation and behavior terminology

`docs/skins/index.md` now explains these terms in plain language:

- **Skin:** saved appearance choices PHOS supports.
- **Expression:** semantic face intent such as curious or happy; distinct from a skin and from `RobotState`.
- **Animation:** transitions/motion produced by the existing renderer and state-effect systems; a package cannot add executable animation code.
- **Behavior:** local PHOS decision logic that reacts to state/observations and supplies visual intent.
- **Agent appearance:** a configured skin assignment plus participation and selection policy; not automatically active just because an agent connects.
- **Renderer:** software that turns resolved visual state/configuration into a displayed frame; it does not choose behavior.

The definitions were compared with `BehaviorEngine`, `FaceState`, `EyeRenderer`, state-effect resolvers and `SkinDefinition`/`SkinRepository`.

## 5. Built-in skin inventory

The three code-defined skins are in `src/robot/ui/skins.py`; Aurora is in `config/skins.yaml` and is a catalog definition, not a fourth code-defined built-in.

| Skin identifier | Source file | Implemented characteristics | Activation method | Authentic runtime preview available | Validation evidence |
|---|---|---|---|---|---|
| `phos-default` | `src/robot/ui/skins.py` (`built_in_skins`) | Cyan `#28CEEB`, `classic_oval`; Eye Safe enabled/balanced; State Effects disabled; no backgrounds; no skin LED palette; effective personality fallback `analytical` | Web Admin **Apply**; authenticated config patch can set `appearance.mode: global` and `appearance.global_skin_id: phos-default` | Yes: `docs/assets/images/skins/phos-default.svg`, static 800×600 neutral/idle illustration; not a live capture | Source inspection; `tests/ui/test_skins.py` covers canonical default and export/import behavior; no physical validation |
| `minimal` | `src/robot/ui/skins.py` (`built_in_skins`) | White `#DAECF6`, `classic_oval`; Eye Safe enabled/subtle; State Effects disabled; no backgrounds or LED palette; effective personality fallback `analytical` | Same card Apply/config patch path | Yes: `docs/assets/images/skins/minimal.svg`, static illustration; not a live capture | Source inspection and existing built-in package tests; no physical validation |
| `ambient` | `src/robot/ui/skins.py` (`built_in_skins`) | Violet `#A670F5`, `classic_oval`; State Effects enabled with aqua palette; optional partial semantic LED palette; no backgrounds; effective personality fallback `analytical` | Same card Apply/config patch path | Yes: `docs/assets/images/skins/ambient.svg`, static illustration; not a live capture | Source inspection and existing LED palette/skin tests; no LED hardware validation |
| `aurora` | `config/skins.yaml` | Inherits `phos-default`, sets iris `#B38CFF`, Physical Personality `calm`; other appearance fields inherited | Web Admin Apply when catalog is present; may be assigned to an agent and selected under Follow Active Agent | Yes: `docs/assets/images/skins/aurora.svg`, static illustration; not a live capture | Source inspection of catalog and resolver; existing catalog inheritance tests use Aurora-like entries; no physical validation |

`config/phos.yaml` points to `skins.yaml`. `SkinRepository` rejects a missing, invalid or conflicting configured catalog rather than silently ignoring it. The documentation continues to note that a packaged installation must include the catalog if configured.

## 6. User-facing skin selection and activation procedures

The Web Admin skin card has **Preview**, **Apply**, and **Export** actions; there is no separate “select” control. **Apply** persists the skin's appearance and global ID, then requests lifecycle reload/reconciliation. It does not restart the PHOS process. If Follow Active Agent mode has an eligible selected agent, its assigned skin can be the effective appearance instead.

Other supported mechanisms are now explicit:

- Authenticated `PATCH /api/v1/config` accepts a partial canonical config document, validates and persists it, then applies reloadable fields. A built-in can be selected with `{"appearance":{"mode":"global","global_skin_id":"ambient"}}`.
- The advanced configuration editor can change `appearance.mode` and `appearance.global_skin_id`; saving there is followed by the existing **Restart PHOS** action.
- MCP has no skin-selection tool/resource. It may affect active-agent selection indirectly through accepted activity only when an administrator configured Follow Active Agent and assigned a skin.

Preview does not save, has no automatic timeout, and applies visual appearance blocks only—not the skin's LED palette or Physical Personality. The guide distinguishes this from Apply and from process restart.

## 7. Supported global appearance settings

`docs/skins/installing.md` now points users to actual controls and apply behavior:

| Web Admin page | User-customizable values | Runtime effect |
|---|---|---|
| Appearance → Eyes | Iris preset/custom color, base visual source, environmental eye overlays | Saved and applied live through the Eyes path |
| Appearance → Backgrounds | Enablement and assignments for idle/listening/thinking/speaking/sleeping/error backgrounds | Saved and applied through the in-process configuration reload |
| Appearance → Eye Safe Layer | Enablement; subtle/balanced/expressive mode | Saved and applied through reload |
| Appearance → State Effects | Enablement; subtle/balanced/expressive preset; supported palette; reduced motion | Saved and applied through reload |
| Appearance → Skins package | Skin snapshots can additionally hold supported eye shape, appearance blocks, optional LED palette and Physical Personality | Card UI applies/imports; it does not edit manifest fields |

The eye shape is configurable through skin definitions/configuration, not an independent control on the current Eyes form. Exact accepted values remain in `docs/skins/configuration.md`; not every renderer property is user-configurable.

## 8. Agent-specific appearance capabilities

`Settings → Agents` supports an enabled/disabled skin assignment with a known skin ID, an appearance participation checkbox, priority (0–100), and activity timeout (5–3600 seconds; defaults 50 and 30 seconds). The global mode must be **Follow Active Agent** for these assignments to choose the effective appearance. The skin supplies visual options; policy fields do not independently set colors. No arbitrary per-agent color editor or per-agent renderer exists.

Credentials and profiles do not change this appearance schema. Step 08's agent configuration guide remains canonical for identity/credential administration.

## 9. Global versus agent-specific appearance behavior

In **Global Appearance** mode, PHOS resolves the saved global skin ID or keeps the canonical saved display values when there is no usable global skin. In **Follow Active Agent**, accepted registered-agent semantic activity renews an in-memory lease; the highest-priority eligible active agent supplies its assigned skin, otherwise PHOS falls back to global appearance. Stable tie handling and full configuration fields remain in the technical reference.

Agent skin choice changes the effective appearance; it does not set an expression, directly change permissions, or persistently overwrite global display settings. Expressions and robot state continue through the shared `FaceState`/behavior/rendering path. The current appearance source can be reapplied at lifecycle reconciliation, so direct global display adjustments are not edits to an assigned/saved skin package.

## 10. Multiple-agent visual output behavior

Multiple agents may be configured, but the PHOS display is shared. Follow Active Agent chooses one effective skin according to the implemented eligibility, priority and lease logic; it does not create one display per agent or coordinate their reasoning. Expression/state requests also affect shared PHOS output and remain subject to existing local behavior and state arbitration. The docs do not promise a simple “last request wins” rule or exclusive display ownership.

Disconnecting a client does not itself clear activity. An existing appearance lease expires after its configured inactivity interval. Credential revocation blocks future authentication but does not force the existing lease to end immediately; another eligible winner can take over sooner.

## 11. Technical skin architecture corrections

`docs/skins/architecture.md` was read against: `SkinRepository`, `PhosApplicationService` skin operations, `AgentManagementService.automatic_appearance_config()`, `AgentAppearanceActivityTracker`, `LifecycleService.reconcile_effective_appearance()`, `EyeRenderLoop`, `EyeRenderer`, background/Eye Safe/State Effect resolvers and `SemanticLedService`.

The page's current description is source-aligned: declarative skins are discovered from built-ins/configured catalog/managed custom metadata; lifecycle selection/reconciliation produces effective settings; `FaceState` and the renderer retain expression/visual behavior; skin packages do not execute plugins. Existing fallback, preview/apply and output-composition detail was retained. No architecture rewrite or new technical diagram was needed.

## 12. Skin structure documentation corrections

`docs/skins/structure.md` was checked against package import/export and catalog loader behavior. It correctly distinguishes portable package schema from catalog schema and managed `skins.json`; identifies root `skin.yaml`, optional direct `assets/` entries and PNG/JPEG constraints; and describes generated custom IDs, path validation, archive limits, inheritance and safe handling. No correction was needed. No runtime skin file was created or changed.

## 13. Skin configuration reference corrections

`docs/skins/configuration.md` was compared with `validate_appearance_snapshot()`, `validate_led_palette()`, `validate_physical_personality()`, `SkinRepository._catalog()` and `RuntimeConfig` appearance validation. The documented identifiers, key names, types, accepted values, optionality, defaults, palette restrictions and catalog/runtime separation align with the inspected validators. It correctly warns about the separate preview limitations and the `appearance_snapshot()` shape behavior. No schema fields or defaults were added or modified.

## 14. Custom skin development documentation

`docs/appearance/creating-skins.md` remains the canonical authoring tutorial. It starts from the actual Minimal built-in, uses supported package schema, validates a manifest and archive through existing functions, describes Web Admin import/preview/apply, and separates package authoring from end-user activation. Commands were read for source alignment but not executed; no skin was created, imported or activated during this task. The existing caveats about image decoding dependencies, static preview shape limitations and required live-display validation remain.

## 15. Practical personalization examples

The user overview now contains a first-use workflow: inspect Available Skins, Preview when desired, Apply from the card, and choose Global Appearance mode if the global selection should remain active. `docs/skins/installing.md` remains the canonical detailed procedure for default restoration, API/config selection, catalog use, agent assignments and policies. Existing tutorial covers authoring a custom package; no new unsupported example values or interface controls were introduced.

## 16. Existing visual assets and their status

Four checked-in SVG files remain linked from `docs/skins/built-in.md`:

| Asset | Skin | Status |
|---|---|---|
| `docs/assets/images/skins/phos-default.svg` | `phos-default` | Static 800×600 neutral/idle illustration |
| `docs/assets/images/skins/minimal.svg` | `minimal` | Static 800×600 neutral/idle illustration |
| `docs/assets/images/skins/ambient.svg` | `ambient` | Static 800×600 neutral/idle illustration |
| `docs/assets/images/skins/aurora.svg` | `aurora` | Static 800×600 neutral/idle illustration |

They are source-tree SVG assets, not live-display screenshots, animation recordings or physical validation. This step did not execute `render_preview`, regenerate them, compare pixels, or inspect them in a browser. The public page now makes that evidence limit explicit.

## 17. Missing authentic previews and screenshots

No authentic physical-display capture or Web Admin screenshot was available or created. For the future visual-asset scope (Step 14), capture verified neutral frames for each exact skin ID—`phos-default`, `minimal`, `ambient`, and `aurora`—to `docs/assets/images/skins/<skin-id>-live.png` and show them on `docs/skins/built-in.md`, with display/hardware context and alt text. Also capture **Appearance → Skins** Preview/Apply and **Settings → Agents** skin assignment views for the relevant procedure pages. Redact network identities and never capture credentials. Do not mix the existing static SVG illustrations with authentic hardware evidence.

## 18. Diagram changes

No new diagram was needed. The User Guide now uses a small terminology table and a task procedure to explain presentation choices versus expressions and behavior. `docs/skins/architecture.md` retains its existing source-checked discovery-to-render path diagram. No Mermaid source was modified and no browser rendering is claimed.

## 19. User Guide versus Technical Documentation separation

The existing page roles remain: `index.md`, `built-in.md`, `installing.md` and `troubleshooting.md` explain user choices; `architecture.md`, `structure.md`, `configuration.md` and `creating-skins.md` provide schema/authoring detail. No page moved, was renamed or deleted; navigation and public URLs were not changed. The user guide links to technical tables instead of reproducing complete schema definitions.

## 20. Duplicate content reduced or retained

The overview supplies concise terms and a first-use workflow; activation details, REST/config alternatives, package limitations and agent policy remain in `installing.md`; all field constraints stay in `configuration.md`. The overview and procedure both mention Preview/Apply for orientation, while the technical reference remains the single canonical source for accepted fields. No unique technical detail was deleted. Broader duplication remains for the later project-wide review (PHOS-DOC-013 / Step 15).

## 21. Personalization troubleshooting

`docs/skins/troubleshooting.md` now includes verified cases for an active agent skin persisting after disconnect/credential revocation and for global display settings being replaced by a saved skin during reconciliation. Existing troubleshooting continues to cover missing catalog, invalid package, unsupported fields, static-preview mismatch, missing backgrounds, Apply failure and protected LED intents. No implementation workaround or unsupported error text was added.

## 22. Important implementation evidence

Read-only sources inspected:

- `src/robot/ui/skins.py`: built-ins, validators, package/catalog loading and persistence (`built_in_skins`, `SkinRepository`, validation helpers).
- `config/skins.yaml`, `config/phos.yaml`, and appearance fields in `src/robot/config.py`.
- `src/robot/services/application.py`: `skins`, `preview_skin`, `apply_skin`, `import_skin`, `export_skin`, `update_config` and appearance configuration.
- `src/robot/services/agent_management.py`, `src/robot/services/agent_appearance_activity.py`, `src/robot/services/agent_identity.py` and `src/robot/core/agent_visual_state.py`.
- `src/robot/lifecycle.py`, `src/robot/runtime.py`, `src/robot/ui/runtime.py`, `src/robot/ui/eyes.py`, `src/robot/ui/appearance_preview.py` and `src/robot/web/app.py`.
- Web templates `skins.html`, `agents.html`, and the corresponding configuration pages; REST adapter `src/robot/web/api.py`.
- Existing evidence inspected (not executed): `tests/ui/test_skins.py`, `tests/ui/test_appearance_preview.py`, `tests/test_agent_credentials.py`, `tests/test_agent_visual_state.py`, `tests/test_agent_visual_rendering.py`, `tests/test_agent_visual_application.py`, `tests/test_lifecycle.py`, and relevant `tests/test_web.py` skin assertions.

## 23. Updated finding dispositions

| Finding | Step 09 disposition |
|---|---|
| PHOS-DOC-002 | Unresolved implementation issue; unchanged |
| PHOS-DOC-003 | Unresolved Python support policy; unchanged |
| PHOS-DOC-009 | Unresolved current-source/historical-installer conflict; unchanged |
| PHOS-DOC-012 | Mermaid/browser rendering remains unverified; unchanged |
| PHOS-DOC-013 | Partially addressed for the skin/personalization page roles and links; project-wide duplication remains open |
| PHOS-DOC-014 | Existing SVGs are documented as illustrative; authentic hardware/UI visuals remain missing |
| PHOS-DOC-017 | Partially addressed for personalization terminology and task-led user steps; broad editorial work remains open |
| PHOS-DOC-018 | Strict build checks local source; browser and external-link validation remain open |

Other finding dispositions remain as last recorded in Step 08/earlier reports. The owner-required findings PHOS-DOC-002, PHOS-DOC-003 and PHOS-DOC-009 remain unresolved. Provisional `STEP08-IMPL-01` concerning notification subscription permission filters is preserved unchanged and outside this skin task.

## 24. New implementation limitations

No new code defect was established. The following source-confirmed limitations are documented or reaffirmed without fixes:

- Agent appearance activity is an expiring lease. Disconnect and credential revocation do not immediately remove the lease; timeout or another selected eligible agent changes the appearance.
- Static SVG preview does not apply the requested eye shape and does not load the optional catalog in its preview-only service path; live display remains necessary to assess those features.
- `appearance_snapshot()` records `classic_oval` instead of reading a current non-classic shape. Existing troubleshooting advises authors not to rely on that internal “create from current appearance” path to capture shape.
- Internal `SkinRepository.rename()` and `update_led_palette()` rebuild a custom definition without retaining its Physical Personality; those helpers are not exposed in the current skin-card UI.

These are not Step 09 implementation changes and do not alter the accepted runtime contract.

## 25. Complete list of modified and created files

Modified:

- `docs/skins/index.md`
- `docs/skins/built-in.md`
- `docs/skins/installing.md`
- `docs/skins/troubleshooting.md`

Created:

- `docs-audit/step-09-personalization-and-skins.md`

No prior Step 01–08 audit report was edited. Other dirty documentation files, the pre-existing Home/navigation diffs, and the frozen installation pages were preserved. No source, config, skin-definition, test, script, firmware, dependency, or CI files were changed.

## 26. Validation results

- `.venv/bin/mkdocs build --strict` — passed; documentation built successfully
  (MkDocs printed its upstream Material/MkDocs 2.0 informational warning).
- `git diff --check` — passed with no whitespace errors.
- The new untracked report was separately scanned for trailing whitespace.

No application tests, Python compilation, renderer, installer, browser,
external client, or physical hardware validation was run, as required by scope.

## 27. Known limitations

- No renderer execution or live hardware comparison was allowed/performed.
- Browser layout, image appearance, Web Admin interaction and Mermaid output remain unverified.
- Existing SVGs are illustrative static assets, not proof of actual display output.
- Tests were inspected as evidence but were not executed.
- Authentication, lifecycle/apply behavior and source findings are source-based; no live Web Admin or REST interaction was performed.
- PHOS-DOC-002/003/009 and the prior provisional Step 08 finding remain open.

## 28. Recommended scope for STEP 10

Proceed only after owner review. Step 10 may audit and align the comprehensive software architecture documentation with actual runtime composition, service boundaries, lifecycle, configuration and current implementation status. Keep that work documentation-only unless separately authorized; preserve page paths, the two-section navigation, frozen installation docs and open findings. Do not start Step 11 or later automatically.
