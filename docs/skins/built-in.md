---
hide:
  - toc
classes:
  - phos-home
---

# Built-in Skins

PHOS defines three built-in skins in `robot.ui.skins.built_in_skins()`. They
require no skin directory or background images and cannot be deleted or edited
as built-ins. Export one to create an independent custom package.

The repository also supplies **Aurora** through `config/skins.yaml`. It is a
catalog skin, not a fourth code-defined built-in; it appears when that catalog
is configured and available.

## Compare the supplied appearances

| Skin / ID | Appearance | Availability | Details |
| --- | --- | --- | --- |
| **PHOS Default** / `phos-default` | Cyan iris; classic oval eyes; no backgrounds or state effects | Code-defined built-in | [PHOS Default](#phos-default) |
| **Minimal** / `minimal` | White iris; subtle Eye Safe mode; no backgrounds or state effects | Code-defined built-in | [Minimal](#minimal) |
| **Ambient** / `ambient` | Violet iris; aqua State Effects; optional semantic LED palette | Code-defined built-in | [Ambient](#ambient) |
| **Aurora** / `aurora` | Violet iris inherited over PHOS Default; calm Physical Personality | Supplied YAML catalog entry; available when the catalog is configured and present | [Aurora](#aurora-the-supplied-catalog-example) |

For exact defaults, presets, shapes and palette values, see the
[configuration reference](configuration.md).

All four have backgrounds disabled and all six background assignments `null`.
With no usable background image, the Eye Safe Layer has no image to analyse and
does not add a halo. Minimal reduces visual complexity; it does not enable the
State Effects reduced-motion option or disable normal blinking.

## PHOS Default

“The standard PHOS appearance.” Cyan irises and the classic oval profile retain
the baseline appearance. There is no skin LED palette, so semantic LED colours
fall back to the runtime defaults.

![PHOS Default, neutral idle frame](../assets/images/skins/phos-default.svg)

## Minimal

“Reduced visual complexity.” White irises and the subtle Eye Safe Layer setting
provide an alternative baseline without backgrounds or State Effects. There is
no skin LED palette.

![Minimal, neutral idle frame](../assets/images/skins/minimal.svg)

## Ambient

“A calm PHOS effect palette.” Violet irises and enabled aqua State Effects add
the built-in state treatments. The description refers to its visual palette;
Ambient does not select the `calm` Physical Personality preset.

![Ambient, neutral idle frame](../assets/images/skins/ambient.svg)

Ambient also supplies these optional semantic LED colours:

| Intent | Colour |
| --- | --- |
| `idle` | `#38BDF8` |
| `listening` | `#22D3EE` |
| `thinking` | `#818CF8` |
| `speaking` | `#60A5FA` |
| `sleeping` | `#1E3A8A` |
| `ambient` | `#F59E0B` |

`success` and `attention` are omitted and use runtime fallback colours. Warning
and error are not themeable. An active, LED-capable controller is required for
physical LED output; selecting Ambient alone does not enable hardware.

## Aurora: the supplied catalog example

Aurora inherits `phos-default`, replaces only its iris colour, and selects
`calm` idle timing. The complete shipped entry is shown in
[Skin Structure](structure.md#the-shipped-catalog).

![Aurora catalog skin, neutral idle frame](../assets/images/skins/aurora.svg)

The checked-in images are static 800×600 SVG illustrations of neutral/idle
appearances. They are not screenshots of a running robot, recordings of
animation, or physical validation evidence. PHOS has a static `render_preview`
path, but these files were not regenerated or compared with live hardware for
this documentation review. The static preview also has documented shape and
catalog limitations; use the running display to assess transitions and idle
behavior.

## Customise a supplied skin

Use **Appearance → Skins → Export**, edit the exported package, and import it as
a new custom skin. Package fields and accepted values are listed in the
[configuration reference](configuration.md). For Aurora, edit or inherit its
catalog entry instead; the Web Admin does not provide an editor for catalog
YAML. Follow [Creating a Custom Skin](../appearance/creating-skins.md) for a
complete working example.
