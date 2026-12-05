# Mermaid Rendering and Zoom Integration

## Summary

Mermaid source blocks now render through a locally vendored Mermaid browser bundle, and rendered diagrams are discoverable by the existing PHOS visual zoom viewer. The integration uses no CDN, external runtime asset, new build plugin, or project dependency. Mermaid rendering uses strict security mode and leaves the original source visible if rendering fails.

This work was authorized by the project owner after the earlier zoom audit documented that a Mermaid renderer was needed. It supersedes that report's approval-pending status; the earlier audit report itself remains unchanged.

## Version, provenance, and license

- Mermaid: **12.4.1**, the stable official release selected for this integration on 2026-12-04. See [official Mermaid releases](https://github.com/mermaid-js/mermaid/releases) and [official npm package](https://www.npmjs.com/package/mermaid?activeTab=versions).
- Distribution: the official `mermaid@12.4.1` npm package tarball was acquired once and its npm SHA-512 integrity was verified as `8uCLCSeow+N6CrNzAB54lbNFipC1DOPXZeOTeSlfvJaNUohg0A9eebmJNxs4Ik/OyEDqmF2thvyCzkwkmNnTtg==`.
- Vendored browser bundle SHA-256: `9b5293fd4b93ee841010d1089147c585d2a29a7f9605070d2a0d8d3c32f90820`.
- Mermaid is distributed under MIT. Its license and package third-party notices are retained next to the bundle.
- The package was not added to project dependencies or the MkDocs build requirements. Node/npm was used only to acquire the pinned asset; documentation builds use the checked-in browser bundle.

## Integration behavior

`mkdocs.yml` loads the Mermaid bundle before `mermaid-render.js`, followed by `visual-zoom.js`. The renderer finds the source `<pre class="mermaid">` blocks emitted by the existing Markdown configuration, renders each block once, and inserts the SVG beside its source. It supports MkDocs Material client-side page changes and light/dark scheme changes. Rendering is serialized to avoid concurrent Mermaid render calls sharing internal state.

Rendering is initialized with `securityLevel: "strict"`, `startOnLoad: false`, and Mermaid's base theme. Theme variables adapt neutral text, surface, line and label colors to the active Material scheme. Diagram-authored semantic classes and their role colors are preserved.

If parsing or rendering fails, the source remains visible and a concise accessible error status is shown. No credentials, source content or error is sent to a service. The browser bundle and integration assets are loaded as same-origin local files; no CDN URL is configured. Runtime network activity was not observed in a browser and is therefore not claimed as browser-verified.

The existing zoom script watches for inserted Mermaid output. Each diagram receives its own existing viewer trigger and independent zoom state. The diagram viewer continues to support its existing dialog, keyboard, pointer/touch, focus, and fullscreen interactions. Those interactions were not browser-verified in this environment.

## Existing diagram compatibility

There are **39 Mermaid blocks across 16 Markdown pages** in the inspected documentation tree. All 39 passed Mermaid 12.4.1 parser validation; no source diagram edits or syntax corrections were required for this integration.

Parser validation used the exact vendored bundle in a Node VM with a minimal in-memory DOMPurify hook stub because a browser DOM was unavailable. The harness called Mermaid's parser, not its renderer. It validates Mermaid syntax compatibility only; it does not validate sanitized SVG output or visual appearance.

The STEP 14 palette remains the authored semantic palette:

| Role | Fill | Border |
| --- | --- | --- |
| PHOS runtime, application services, and adapters | `#0F4C5C` | `#49E7FF` |
| External AI agents and models | `#5B21B6` | `#C4B5FD` |
| MCP hosts and clients | `#312E81` | `#818CF8` |
| Physical hardware and peripherals | `#334155` | `#94A3B8` |
| External non-agent services | `#78350F` | `#FBBF24` |
| User-facing interfaces | `#1E40AF` | `#60A5FA` |

No diagram source, global palette, theme infrastructure, or visual asset was changed in this integration.

## Files changed for this integration

- `mkdocs.yml` — registers Mermaid rendering CSS and scripts. Existing unrelated navigation edits were preserved.
- `docs/assets/vendor/mermaid-12.4.1.min.js` — official minified browser bundle.
- `docs/assets/vendor/mermaid-12.4.1.LICENSE` — Mermaid MIT license.
- `docs/assets/vendor/mermaid-12.4.1-THIRD_PARTY_NOTICES.txt` — package third-party notices.
- `docs/assets/css/mermaid-render.css` — responsive SVG and source-fallback styling.
- `docs/assets/javascripts/mermaid-render.js` — strict, same-origin Mermaid initialization and rendering.
- `docs-audit/mermaid-rendering-and-zoom-integration.md` — this audit record, outside the published documentation tree.

The previously created zoom files, `docs/assets/css/visual-zoom.css` and `docs/assets/javascripts/visual-zoom.js`, are registered alongside the renderer and were not changed during the Mermaid integration.

## Validation

- `.venv/bin/mkdocs build --strict` — **PASS**, exit 0. MkDocs emitted the existing upstream Material for MkDocs notice about planned MkDocs 2.0 compatibility changes.
- `node --check docs/assets/javascripts/mermaid-render.js` — **PASS**.
- `node --check docs/assets/javascripts/visual-zoom.js` — **PASS**.
- `node --check docs/assets/vendor/mermaid-12.4.1.min.js` — **PASS**.
- Mermaid parser compatibility — **PASS**, 39/39 blocks parsed; see the limitation above.
- `git diff --check` — **PASS**, exit 0; the new untracked Markdown and text assets were also checked for trailing whitespace.
- Browser verification — **not available**. No supported local browser or browser automation package was present. Rendering, zoom interactions, light/dark appearance, and responsive presentation have not been claimed as visually verified.

## Limitations

The strict site build confirms MkDocs asset registration and page generation; it does not execute browser JavaScript. A real browser check is still needed for SVG rendering/sanitization, theme changes, Material client-side navigation, zoom controls, keyboard/focus behavior, and mobile presentation. The documentation host must serve the checked-in local JavaScript assets with its normal site assets for the integration to run.
