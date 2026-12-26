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

## Anti-AI-Slop v2.0 Ban List & 2026 Craft Standards

Ban and fail any UI exhibiting generic AI clichés:
- Purple/cyan/indigo glowing mesh orbs and arbitrary multi-color gradients
- Gratuitous `backdrop-filter: blur` glassmorphism on every card
- Generic `rounded-2xl` / `rounded-3xl` pill-card bloat and cookie-cutter centered pill-badge + 3 identical icon-in-square cards
- Icon-in-rounded-square filler and decorative emoji-as-UI-assets (`🚀✨🔥💡`)
- Generic AI copywriting (*Unlock the power*, *Revolutionize*, *Seamless*, *Next-gen*, fake *Sarah J. / Acme Corp* testimonials)

Require instead (Design Mode v3.1 — Vision Critic threshold `>= 0.85`):
- **Real Assets First (No Fake 2D Wireframes or Empty Boxes):** Before layout, generate a real studio 3D render / editorial image (via `image-generator` or Blender `.glb`) OR implement real Three.js/WebGL/WebGPU with 3-point studio lighting and `MeshPhysicalMaterial` — never fake 3D with `canvas.getContext('2d')` line placeholders
- **Real Loaded Webfonts:** Always load real display, body, and mono webfonts (`@font-face` / Google Fonts / Fontshare); never ship unstyled system Helvetica/Courier fallbacks
- **Mandatory Screenshot-Driven Polish Loop:** Render real desktop (`1440x900`) and mobile (`390x844`) PNGs in headless Chrome, inspect the rendered PNGs visually, list 3–5 art-direction defects, fix them, and re-render before sign-off
- **Visual Subtraction Pass:** remove 20–30% unnecessary borders, nested boxes, redundant badges, and decorative chrome before sign-off
- Crisp `1px` hairline borders, intentional monochromatic or high-contrast surface hierarchy, and restrained single-accent discipline
- `tabular-nums` for metrics, counters, tables, and clocks; `CLS <= 0.05` and zero `console.error`/`pageerror`
- **Native-First 2026 Motion & 3D:** CSS Scroll-Driven Animations + View Transitions API for baseline motion; WebGPU/TSL or studio-lit R3F (HDRI/Lightformers, Draco `.glb`, `dpr <= 2`, `dispose()`, static fallback) for 3D scenes; **Product-as-Hero** live interactive controls instead of dead mockups

