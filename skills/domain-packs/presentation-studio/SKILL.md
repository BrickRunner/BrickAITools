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
   - Choose an engine: `slidev` (interactive developer decks with Shiki/Mermaid), `reveal` (standalone `data-auto-animate` HTML5), or `marp` (Markdown-to-PDF/PPTX/HTML).
2. **Enforce Anti-Word-Soup rules**:
   - Target `<= 50` words per content slide (validator warns above `55` words and fails above `85` words).
   - Preserve `>= 40%` open whitespace per `1280x720` (`16:9`) slide canvas; move long prose into presenter `notes`.
3. **Enforce Mandatory Layout Alternation**:
   - Never place two consecutive slides with the same `layout`.
   - Alternate across `cover-hero`, `split-40-60`, `big-metric-callout`, `bento-grid`, `comparison-matrix`, `timeline-roadmap`, `full-bleed-visual`, and `closing-cta`.
4. **Build and Verify**:
   - Compile with `build_deck(manifest, out_dir)` and verify with `verify_deck(out_dir, max_iterations=3)`.
   - Fix any density, alternation, or `1280x720` overflow defects before exporting. See [references/engines.md](references/engines.md) for engine-specific export commands.

## Completion

A deck is complete only when `validate_deck_manifest()` and `verify_deck()` both return `"ok": true` with zero layout-alternation errors, zero word-budget failures, and zero `1280x720` overflow defects.
