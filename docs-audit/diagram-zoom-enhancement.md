# PHOS Documentation Diagram and Image Zoom

## Implementation summary

Added a small local viewer for documentation images and SVG visuals. Eligible visuals receive an unobtrusive expand control. The expanded native dialog provides zoom in/out, reset, fullscreen, and close controls. Zoom starts at 100%, ranges from 50% to 400%, and keeps the source aspect ratio. The viewer supports pointer panning, touch pinch-to-zoom, keyboard zoom/pan, Escape to close, and focus restoration to the invoking control. Controls have accessible names, native titles and visible keyboard focus. Dialog and controls use Material color variables and adapt to the selected light/dark scheme.

The viewer skips images with empty alternative text and logo/icon-style filenames. It includes the four descriptive skin SVG illustrations. Future photographs and screenshots with meaningful alt text are eligible. No such photos/screenshots are currently present in `docs/assets/images`.

The script watches documentation content mutations and Material's `document$` navigation signal, so a rendered Mermaid SVG inserted after page load can receive its own expand control. Each visual retains its own zoom state for the lifetime of that page. Diagram IDs are rewritten in the viewer clone to preserve SVG references without colliding with the inline diagram.

## Existing infrastructure and Mermaid limitation

The repository uses MkDocs Material **9.7.7** and pymdown-extensions **12.1**. The `mermaid` superfence emits `<pre class="mermaid"><code>…</code></pre>`. There is no Mermaid JavaScript renderer in the current configuration or generated assets, so the existing Mermaid blocks are currently source text, not rendered diagrams. The zoom script is ready to attach after a renderer inserts SVG, but it does not render these source blocks itself.

Adding Mermaid.js is necessary to make the existing Mermaid diagrams render and therefore zoom. The request explicitly requires owner approval before adding an additional dependency. No Mermaid dependency was added. **Approval is required** to register a pinned Mermaid.js browser asset (preferably self-hosted) and initialize diagrams. Until then, the current Mermaid diagrams do not receive zoom controls.

## Files changed for this enhancement

- `mkdocs.yml` — registered the local zoom CSS and JavaScript. Existing navigation edits were preserved.
- `docs/assets/css/visual-zoom.css` — toolbar, viewer, responsive, theme-aware and focus styles.
- `docs/assets/javascripts/visual-zoom.js` — image/rendered-SVG discovery, dialog controls, independent zoom, panning, pinch, keyboard operation, focus management and dynamic navigation handling.
- `docs-audit/diagram-zoom-enhancement.md` — this implementation and validation record, outside the published docs tree.

## Validation

- `.venv/bin/mkdocs build --strict` — **PASS, exit 0**. It generated `build-site` and emitted only the upstream Material for MkDocs notice about planned MkDocs 2.0 compatibility changes. It does not parse or render Mermaid fences.
- `node --check docs/assets/javascripts/visual-zoom.js` — **PASS**.
- `git diff --check` — **PASS**. The new CSS, JavaScript and report were separately scanned for trailing whitespace; none was found.
- The generated HTML contains the registered CSS and JavaScript paths. It still contains Mermaid source as `<pre class="mermaid"><code>…</code></pre>`.
- Browser interaction checks were not available. Zoom, panning, pinch, fullscreen, theme behavior, keyboard focus and Material page navigation have not been verified in a real browser. No Mermaid parser or browser automation package was available; none was installed.

No application source, tests, installation docs, runtime assets, navigation structure, public URLs, theme infrastructure or CI files were changed. No new package was installed. No commit or publication was made.
