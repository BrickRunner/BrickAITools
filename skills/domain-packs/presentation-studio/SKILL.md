---
name: presentation-studio
description: Build and verify config-driven Slidev, Reveal.js, and Marp presentations from deck.manifest.json with Anti-Word-Soup and layout alternation gates.
---

# Presentation Studio

## When to use

Use this skill when creating, compiling, or verifying slide decks from `deck.manifest.json` across Slidev, Reveal.js, or Marp.

## Procedure

1. **Initialize or load `deck.manifest.json`**:
   - Run `brickai deck init` or `init_deck()` to scaffold a starter manifest conforming to `schemas/deck-manifest.schema.json`.
   - Choose an engine: `slidev` (interactive developer decks with Shiki/Mermaid), `reveal` (standalone interactive `16:9` HTML5 player with notes drawer, overview grid, and keyboard navigation), or `marp` (Markdown-to-PDF/PPTX/HTML).
2. **Apply Swiss/Editorial Visual Hierarchy (No AI-Slop Styling)**:
   - **Forbidden**: `#0f172a -> #1e293b` dark-blue gradients, `#38bdf8` cyan-box accents, neon glows, or dense text walls.
   - **Defaults**: use `executive-light` (`#fafaf9` canvas, `#ffffff` surfaces, `#18181b` ink, `#ea580c` accent) as the default theme for classroom and business decks; reserve `dark`/`obsidian` only when explicitly requested.
   - Enforce `1px` hairline borders, `6px` radii, tight negative heading tracking (`-0.025em`), and `tabular-nums` for KPIs and tables.
3. **Enforce Anti-Word-Soup & Presenter Notes**:
   - Target `<= 50` words per content slide (validator warns `> 55`, fails `> 85`).
   - Preserve `>= 40%` open whitespace per `1280x720` (`16:9`) canvas and populate concise presenter `notes` on every slide (offloading explanations and timing cues into `notes`).
4. **Enforce Mandatory Layout Alternation**:
   - Never place two consecutive slides with the same `layout`.
   - Alternate across `cover-hero`, `split-40-60`, `big-metric-callout`, `bento-grid`, `comparison-matrix`, `timeline-roadmap`, `full-bleed-visual`, `closing-cta`, and `custom` SVG/diagram slides.
5. **Build and Verify**:
   - Compile with `build_deck(manifest, out_dir)` and verify with `verify_deck(out_dir, max_iterations=3)`.
   - Fix any density, alternation, or `1280x720` overflow defects before exporting. See [references/engines.md](references/engines.md) for engine-specific export commands.

## Completion

A deck is complete only when `validate_deck_manifest()` and `verify_deck()` both return `"ok": true` with zero layout-alternation errors, zero word-budget failures, zero `1280x720` overflow defects, and presenter `notes` populated on every slide.
