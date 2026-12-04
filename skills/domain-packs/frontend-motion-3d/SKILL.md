---
name: frontend-motion-3d
description: Build and audit config-driven animated and 3D web sites from site.manifest.json with curated design presets, reduced-motion guards, lazy WebGL, and layout gates.
---

# Frontend Motion & 3D Studio

## When to use

Use this skill when designing, compiling, or auditing motion-rich landing pages, interactive product showcases, or WebGL/3D web experiences driven by `site.manifest.json` and `manifests/design_presets/*.json`.

## Procedure

1. **Author and validate `site.manifest.json`**:
   - Define `schema_version`, `project_name`, `design_preset` (`editorial-swiss`, `spatial-3d-dark`, `neo-brutalist-craft`, or `minimal-luxury`), `smooth_scroll`, `motion_engine`, `hero_3d`, and `sections`.
   - Validate against `schemas/site-manifest.schema.json` before compiling.
2. **Apply curated tokens and GPU-friendly motion**:
   - Emit preset CSS custom properties (`--bg`, `--surface`, `--fg`, `--muted`, `--accent`, `--font-display`, `--font-body`, `--radius`, `--ease-motion`, and `clamp()` fluid type scales).
   - Animate only GPU-composited properties (`transform`, `opacity`); keep layouts responsive with `overflow-x: clip` and zero fixed widths exceeding mobile `390px`.
   - Enforce `@media (prefers-reduced-motion: reduce)` and `matchMedia` JS guards across Lenis, GSAP ScrollTrigger, Motion, and WebGL scenes.
3. **Mount 3D lazily with bounded DPR and fallback**:
   - Gate `<Canvas>` / WebGL initialization behind an `IntersectionObserver`, clamp device pixel ratio to `dpr={[1, 2]}`, dispose geometries/materials on unmount, handle `webglcontextlost`, and provide a static fallback (`reduced_motion_fallback`).
   - Load curated integration patterns from [references/recipes.md](references/recipes.md) when adapting Magic UI, React Bits, Motion Primitives, R3F/Drei, GSAP ScrollTrigger, or Lenis.
4. **Compile and audit (`max_iterations <= 3`)**:
   - Build self-contained artifacts (`index.html`, `styles.css`, `app.js`, `SiteApp.tsx`) with `build_site(manifest, out_dir)`.
   - Run `verify_web_ui(out_dir, max_iterations=3)` to verify `<main>`, `<title>`, `prefers-reduced-motion`, broken `<img>` absence, `scrollWidth <= innerWidth + 1` at `1440x900` and `390x844`, scroll progression (`0% -> 33% -> 66% -> 100%`), and zero console/page/WebGL errors.

## Completion

The web experience is complete only when `build_site()` succeeds against `schemas/site-manifest.schema.json` and `verify_web_ui(..., max_iterations=3)` returns `"ok": true` with zero unresolved defects.
