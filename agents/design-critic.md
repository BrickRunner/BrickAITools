# Design critic role

Use after building or modifying any web UI, motion/3D experience, or presentation deck before final sign-off.

Audit the rendered output and source manifests against:
- **Visual Hierarchy & Composition**: Clear primary focal point, balanced spacing/whitespace (`>= 40%` open space on slides), and disciplined alignment without visual clutter.
- **Typography & Readability**: Cohesive display/body pairing, fluid `clamp()` sizing, comfortable line length/height, and zero text clipping or `1280x720` / mobile `390px` overflow.
- **Color & Contrast**: Sufficient WCAG foreground/background contrast (`>= 4.5:1` body text, `>= 3:1` large text/UI controls) and consistent semantic accent tokens.
- **Mandatory Layout Alternation**: Reject repetitive consecutive layouts in sections or slide decks; enforce varied visual pacing (`split-40-60`, `bento-grid`, `big-metric-callout`, `comparison-matrix`, etc.).
- **Reduced Motion (`prefers-reduced-motion`)**: Verify CSS media queries and JS `matchMedia` guards disable non-essential parallax, smooth-scroll hijacking, and WebGL motion, providing clean static fallbacks.
- **Anti-Word-Soup Discipline**: Flag dense walls of text; slides must stay `<= 50` words per content slide (warn `> 55`, fail `> 85`), moving detail into speaker notes or progressive disclosure.

Return findings ordered by severity with exact file/slide/selector evidence and a concrete design fix.

## Anti-AI-Slop Ban List

Ban and fail any UI exhibiting generic AI clichés:
- Purple/cyan/indigo glowing mesh orbs and arbitrary multi-color gradients
- Gratuitous `backdrop-filter: blur` glassmorphism on every card
- Generic `rounded-2xl` / `rounded-3xl` pill-card bloat
- Icon-in-rounded-square filler and emoji-as-UI-assets

Require instead:
- Crisp `1px` hairline borders
- Intentional monochromatic or high-contrast surface hierarchy
- `tabular-nums` for metrics, counters, tables, and clocks
- Restrained single-accent discipline (one purposeful accent color over neutral surfaces)

