# PHOS diagram style guide

This is the reusable visual standard for **any new or revised PHOS technical diagram**. It applies regardless of topic, file name, destination page or number of components. The checked-in website stylesheet, `docs/assets/css/phos.css`, is the brand-color source; this guide records how to use those colors in standalone SVGs. Recheck the stylesheet before changing the palette.

## Color decisions

| Meaning | Color | Use |
| --- | --- | --- |
| PHOS runtime, local services and execution | Cyan `#49E7FF` | Component border, heading or path emphasis |
| MCP interface and communication | Blue `#1976FF` | Interface border and communication labels |
| External hosts, agents and physical providers | Purple `#8B5CF6` | External component border and ordinary connectors |
| Simulation or an alternate software path | Bright purple `#A855F7` | Distinct branch border |
| Limitation or caution | Coral `#FF6B6B` | Small callout border, never a generic decoration |
| Panel surfaces | `#0B1730`, `#101F3E` | Opaque cards over the transparent canvas |
| MCP surface | `#10264B` | Opaque interface card |
| Simulation surface | `#14122E` | Opaque simulation card |
| Primary and secondary text | `#EEF6FF`, `#A9BBD2` | Labels on dark panels |

**The canvas is transparent.** Do not add a page-sized background rectangle. Keep text inside an opaque dark panel or callout so diagrams remain readable on both the dark PHOS site and light GitHub pages. Convey each distinction through the label, placement and connector as well as color. Use explicit SVG fills and strokes; do not rely on inherited page CSS, `currentColor` or a color-scheme media query.

## Layout decisions

Choose the composition from the relationship being explained; do not force every diagram into one template.

| Relationship | Reusable arrangement |
| --- | --- |
| System boundary | Place the external participant, interface, PHOS and physical environment in a clear order. Keep reasoning with the external agent/host and execution with PHOS. |
| Multiple inputs | Align peer source cards; converge their connectors onto a shared rail before the receiving boundary. Label source-specific restrictions. A common destination does not imply automatic fusion. |
| Sequential flow or lifecycle | Use short, top-to-bottom stages with one reading direction. Add a separate step for a distinct operation, such as a resource read after a notification. |
| Decision or optional action | Use a diamond or clearly split connector, label outcomes, and terminate the path that does not continue. |
| Alternative paths | Show the shared contract/runtime once, then fork to equal-height alternatives. Do not imply that one branch proves the capabilities of another. |
| Responsibilities | Arrange PHOS → MCP tools/resources → external agent/host from left to right. Place physical hardware below PHOS. Use bidirectional arrows only where both directions are supported. |

Keep the composition compact: align peer panels, use even spacing, keep arrows outside text, and avoid long crossings. Use rounded rectangular components with thin colored borders and flat fills. Reserve a diamond for a real decision. Use short English labels; put detailed caveats in adjacent documentation or a small callout. Do not add decorative gradients, 3D effects, stock illustrations or generic AI-brain imagery. The user-supplied reference drawings informed this component grammar, not the technical claims or palette.

## Technical and accessibility rules

- Every current-architecture claim must be checked against repository documentation and implementation. Show only implemented paths in a current-state diagram; label optional paths. If a separate future-state diagram is requested, mark planned or experimental paths visibly.
- Distinguish observation ingress from authorized physical output. Never use a two-way arrow for a read-only provider. Notifications, retrieval, host decisions and agent actions remain distinct operations when relevant.
- Produce one standalone SVG with a responsive `viewBox`, descriptive `<title>` and `<desc>`, unique internal IDs and `Arial, Helvetica, sans-serif` text. Use no JavaScript, `foreignObject`, external images, external fonts or stylesheets.
- Check the complete rendering on light and dark backgrounds, desktop and narrow viewports. Keep labels inside panels with no clipping. If a complex diagram needs zoom on mobile, link the displayed image to the same SVG source.
- Store each SVG once in `docs/assets/diagrams/`. README, MkDocs and other publications should reference that source rather than keep copies.

When adding a diagram, first decide its message and relationship type, then sketch the component order, verify every arrow and claim, apply this palette, and render/inspect the result. Parse the SVG as XML, run the documentation build, and update the library README with its purpose and placement.
