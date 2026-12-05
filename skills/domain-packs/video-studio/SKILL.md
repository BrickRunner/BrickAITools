---
name: video-studio
description: Build and verify config-driven programmatic videos from video.manifest.json across Hyperframes, Motion Canvas, and Manim with pacing, caption density, and syntax gates.
tier: domain-pack
pack: video-studio
triggers:
  - video
  - video.manifest.json
  - hyperframes
  - motion-canvas
  - manim
required_tools:
  - brickai_build_video
  - brickai_checkpoint
max_tokens: 900
---

# Video Studio

## When to use

Use this skill when authoring, compiling, or verifying programmatic videos driven by `video.manifest.json` across Hyperframes (HTML/CSS), Motion Canvas (TypeScript/2D), or Manim Community (Python).

## Procedure

1. **Initialize and validate `video.manifest.json`**:
   - Run `brickai video init` or `init_video()` to scaffold a starter manifest conforming to `schemas/video-manifest.schema.json`.
   - Choose `engine` (`hyperframes`, `motion-canvas`, or `manim`), `resolution` (`1920x1080`, `1080x1920`, or `1280x720`), `fps` (`24..60`), `theme` (`bg`, `fg`, `accent`, `font`), and optional `audio` (`voiceover`, `music`, `volume`).
2. **Enforce pacing, archetypes, and caption density**:
   - Keep every scene's `duration_sec` strictly within `0.5 <= duration_sec <= 60` and ensure all scene `id` values are unique.
   - Alternate across `title-card`, `kinetic-type`, `ui-showcase`, `diagram-flow`, `code-walkthrough`, `metric-reveal`, and `outro-cta`.
   - Enforce caption density `<= 25` words per scene (validator warns `> 20` words and fails `> 30` words).
3. **Compile and verify (`max_iterations <= 3`)**:
   - Run `brickai video build` / `build_video()` to emit engine artifacts (`index.html`/`styles.css`/`render.sh`, `src/scenes/main.tsx`/`src/project.ts`/`package.json`, or `scene.py`/`render.sh`).
   - Run `brickai video verify` / `verify_video(..., max_iterations=3)` to check pacing, caption density, `ffmpeg` availability, and generated HTML/Python (`ast.parse`) syntax.

## Completion

Video work is complete only when `validate_video_manifest()` and `verify_video(..., max_iterations=3)` return `"ok": true` with zero pacing, caption density, or syntax defects.
