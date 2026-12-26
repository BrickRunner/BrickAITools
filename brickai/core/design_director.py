"""Design Mode v3.1 Art Direction Engine: project-aware archetype selection, A/B directions, 2026 3D/motion specs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from brickai.core.paths import repo_root, resolve_within_root
from brickai.studios.web_builder import ALLOWED_PRESETS, load_design_preset

ARCHETYPE_CATALOG: dict[str, dict[str, Any]] = {
    "precision-fintech": {
        "keywords": ("trading", "fintech", "finance", "bank", "crypto", "exchange", "analytics", "dashboard", "трейд", "финтех", "банк", "крипт", "аналитик"),
        "signature_hook": "Live interactive orderbook/telemetry widget directly in Hero with strict tabular-nums and 1px hairline structure.",
        "motion_stack": "css-scroll-driven + View Transitions API + instant micro-spring feedback (<=140ms)",
        "default_3d_level": "level-1-tsl-micro",
        "layout_rhythm": ["asymmetric-hero-live-widget", "metric-rail-tabular", "split-60-40-comparison", "bento-dense-controls", "cta-hairline"],
        "contrast_alternative": "editorial-swiss",
    },
    "spatial-3d-dark": {
        "keywords": ("3d", "spatial", "webgl", "webgpu", "ai", "agent", "studio", "immersive", "game", "vr", "3д", "нейро", "агент", "студи"),
        "signature_hook": "Studio-lit WebGPU/TSL or R3F focal object reacting to cursor/scroll over deep obsidian depth field (zero neon orb clichés).",
        "motion_stack": "Three.js WebGPU/TSL + Lenis + GSAP ScrollTrigger + prefers-reduced-motion static poster",
        "default_3d_level": "level-2-r3f-studio",
        "layout_rhythm": ["fullbleed-3d-hero", "editorial-manifesto", "interactive-3d-feature-split", "asymmetric-bento", "minimal-footer-cta"],
        "contrast_alternative": "kinetic-typography",
    },
    "scroll-cinematic-3d": {
        "keywords": ("cinematic", "diorama", "flythrough", "automotive", "car", "real estate", "launch", "film", "world", "пролет", "диорам", "авто", "запуск"),
        "signature_hook": "Continuous scroll-scrubbed camera flight through cohesive 3D scenes with minimal HUD overlays.",
        "motion_stack": "Scroll-scrubbed canvas engine + Lenis + View Transitions API",
        "default_3d_level": "level-3-scroll-cinematic",
        "layout_rhythm": ["scroll-world-canvas", "hud-chapter-overlay", "spec-sheet-grid", "fullbleed-final-frame"],
        "contrast_alternative": "minimal-luxury",
    },
    "tactile-industrial": {
        "keywords": ("hardware", "robotics", "cad", "device", "iot", "engineering", "drone", "industrial", "робот", "желез", "инженер", "девайс"),
        "signature_hook": "Interactive exploded-view / orbit 3D hardware viewer paired with coordinate indices and anodized surface tokens.",
        "motion_stack": "R3F Draco .glb studio rig + tactile stepped CSS transitions",
        "default_3d_level": "level-2-r3f-studio",
        "layout_rhythm": ["blueprint-hero-3d", "annotated-specs-matrix", "split-40-60-hardware", "interactive-tolerance-demo", "datasheet-footer"],
        "contrast_alternative": "editorial-swiss",
    },
    "minimal-luxury": {
        "keywords": ("luxury", "fashion", "architecture", "interior", "jewelry", "hotel", "boutique", "perfume", "люкс", "мода", "архитектур", "интерьер", "недвижим"),
        "signature_hook": "Full-bleed editorial photography with >=50% negative space, high-contrast serif display, and whisper-quiet scroll parallax.",
        "motion_stack": "CSS Scroll-Driven Animations + Lenis slow lerp + View Transitions API",
        "default_3d_level": "none",
        "layout_rhythm": ["editorial-fullbleed-hero", "single-column-statement", "asymmetric-gallery-65-35", "quiet-detail-strip", "minimal-inquiry"],
        "contrast_alternative": "warm-organic-craft",
    },
    "warm-organic-craft": {
        "keywords": ("health", "wellness", "food", "coffee", "education", "lifestyle", "meditation", "organic", "здоров", "еда", "кофе", "образован", "лайфстайл"),
        "signature_hook": "Unbleached paper surfaces, humanist serif headlines, real editorial photography, and soft natural spring transitions.",
        "motion_stack": "CSS Scroll-Driven Animations + View Transitions API + gentle spring micro-interactions",
        "default_3d_level": "none",
        "layout_rhythm": ["warm-split-hero", "story-editorial-column", "bento-photo-journal", "process-timeline", "calm-cta"],
        "contrast_alternative": "minimal-luxury",
    },
    "kinetic-typography": {
        "keywords": ("portfolio", "agency", "conference", "event", "festival", "manifesto", "creative", "портфолио", "агентств", "конференц", "ивент"),
        "signature_hook": "Oversized kinetic display typography (clamp 3rem-7.5rem) acting as the primary graphic architecture with scroll-driven line reveals.",
        "motion_stack": "CSS Scroll-Driven Animations + SplitType + View Transitions API",
        "default_3d_level": "level-1-tsl-micro",
        "layout_rhythm": ["oversized-type-hero", "horizontal-case-rail", "monochrome-index-list", "statement-callout", "bold-contact"],
        "contrast_alternative": "neo-brutalist-craft",
    },
    "neo-brutalist-craft": {
        "keywords": ("indie", "community", "hackathon", "open source", "creator", "merch", "zine", "инди", "комьюнити", "хакатон", "креатив"),
        "signature_hook": "High-contrast structural grid with raw borders, zero blur clichés, and snappy tactile offset hover states.",
        "motion_stack": "Snappy CSS transforms + View Transitions API",
        "default_3d_level": "none",
        "layout_rhythm": ["poster-grid-hero", "marquee-strip", "asymmetric-cards", "comparison-table", "stamped-cta"],
        "contrast_alternative": "kinetic-typography",
    },
    "interactive-bento-saas": {
        "keywords": ("saas", "app", "workspace", "crm", "platform", "workflow", "tool", "product", "сервис", "платформ", "приложен", "продукт"),
        "signature_hook": "Product-as-Hero: clickable live mini-workspace inside Hero and asymmetric bento modules instead of static mockups.",
        "motion_stack": "CSS Scroll-Driven Animations + View Transitions API + spring physics micro-interactions",
        "default_3d_level": "level-1-tsl-micro",
        "layout_rhythm": ["product-as-hero-split", "asymmetric-interactive-bento", "workflow-step-switcher", "proof-metrics-tabular", "clean-cta"],
        "contrast_alternative": "precision-fintech",
    },
    "editorial-swiss": {
        "keywords": ("research", "docs", "media", "consulting", "legal", "blog", "publication", "ресёрч", "документац", "медиа", "консалтинг"),
        "signature_hook": "Swiss 12-column typographic discipline, crisp 1px hairlines, optical spacing, and restrained single-accent hierarchy.",
        "motion_stack": "Native CSS Scroll-Driven Animations + View Transitions API",
        "default_3d_level": "none",
        "layout_rhythm": ["swiss-grid-hero", "two-column-thesis", "structured-index-table", "case-study-split", "editorial-footer"],
        "contrast_alternative": "minimal-luxury",
    },
}

_3D_STARTER_BLUEPRINTS: dict[str, str] = {
    "level-1-tsl-micro": (
        "### Level 1 — Native Motion + TSL Micro-3D (2026)\n"
        "- Use CSS Scroll-Driven Animations (`animation-timeline: view()`) + `@view-transition { navigation: auto; }` for compositor-thread motion.\n"
        "- For ambient shader hero: Three.js WebGPURenderer (auto-fallback to WebGL2) + TSL (`three/tsl`) node material, `dpr <= 2`, bundle < 200KB, static poster on `prefers-reduced-motion`.\n"
    ),
    "level-2-r3f-studio": (
        "### Level 2 — Real-Time 3D Studio Scene (WebGPU/R3F + Blender)\n"
        "- Lighting Rig: `<Environment resolution={256}>` with 2-3 softbox `<Lightformer>` planes + `<ContactShadows>` (avoid harsh point-light plastic look).\n"
        "- Assets: Draco/KTX2 compressed `.glb` (via Blender bridge), lazy-loaded behind `<Suspense>` + `<ErrorBoundary>` + WebGL-unavailable static fallback.\n"
        "- Camera: Lenis smooth scroll + GSAP ScrollTrigger camera waypoints; clamp `dpr={[1, 2]}` and dispose geometries/materials on unmount.\n"
    ),
    "level-3-scroll-cinematic": (
        "### Level 3 — Scroll-Scrubbed Cinematic World\n"
        "- Pre-rendered camera flight frames scrubbed on `<canvas>` bound to scroll progress (`0.0 -> 1.0`) with progressive keyframe preload.\n"
        "- Minimal HUD typography overlay; instant static hero frame on `prefers-reduced-motion`.\n"
    ),
}


def recommend_archetype(
    project_description: str,
    *,
    wants_3d: bool = False,
    preferred_preset: str | None = None,
) -> dict[str, Any]:
    """Analyze a project brief and return primary + contrasting A/B design archetypes."""
    if preferred_preset and preferred_preset in ALLOWED_PRESETS:
        primary = preferred_preset
        rationale = f"Explicitly requested archetype '{preferred_preset}'."
    else:
        text = project_description.lower()
        scores: list[tuple[int, str]] = []
        for preset_id, meta in ARCHETYPE_CATALOG.items():
            hits = sum(1 for kw in meta["keywords"] if kw in text)
            if wants_3d and preset_id in {"spatial-3d-dark", "scroll-cinematic-3d", "tactile-industrial"}:
                hits += 2
            scores.append((hits, preset_id))
        scores.sort(key=lambda item: (-item[0], item[1]))
        top_score, primary = scores[0]
        if top_score == 0:
            primary = "spatial-3d-dark" if wants_3d else "interactive-bento-saas"
            rationale = f"Defaulted to '{primary}' based on {'3D requirement' if wants_3d else 'modern product web baseline'}."
        else:
            rationale = f"Matched domain signals ({top_score} hits) for '{primary}'."

    meta = ARCHETYPE_CATALOG[primary]
    alt = meta["contrast_alternative"]
    level_3d = meta["default_3d_level"]
    if wants_3d and level_3d == "none":
        level_3d = "level-2-r3f-studio"

    return {
        "primary": primary,
        "alternative": alt,
        "rationale": rationale,
        "level_3d": level_3d,
        "signature_hook": meta["signature_hook"],
        "motion_stack": meta["motion_stack"],
        "layout_rhythm": list(meta["layout_rhythm"]),
        "alternative_signature_hook": ARCHETYPE_CATALOG[alt]["signature_hook"],
    }


def generate_design_brief(
    project_name: str,
    project_description: str,
    *,
    audience: str = "",
    wants_3d: bool = False,
    preferred_preset: str | None = None,
    out_path: str | None = None,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Produce a Design Mode v3.1 DESIGN_BRIEF.md with A/B directions, tokens, 3D plan, and Anti-Slop contract."""
    if not isinstance(project_name, str) or not project_name.strip():
        raise ValueError("project_name must be a non-empty string.")
    if not isinstance(project_description, str) or not project_description.strip():
        raise ValueError("project_description must be a non-empty string.")

    workspace_root = Path(root).resolve() if root is not None else repo_root()
    rec = recommend_archetype(
        project_description,
        wants_3d=wants_3d,
        preferred_preset=preferred_preset,
    )
    primary_preset = load_design_preset(rec["primary"], root=workspace_root)
    alt_preset = load_design_preset(rec["alternative"], root=workspace_root)

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", project_name.strip().lower()).strip("-") or "project"
    target_rel = Path(out_path) if out_path else Path(".brickai") / "design" / f"{slug}_DESIGN_BRIEF.md"
    target_path, _ = resolve_within_root(target_rel, workspace_root)
    target_path.parent.mkdir(parents=True, exist_ok=True)

    tokens = primary_preset["tokens"]
    rhythm_lines = "\n".join(f"{i}. `{sec}`" for i, sec in enumerate(rec["layout_rhythm"], 1))
    three_d_block = _3D_STARTER_BLUEPRINTS.get(
        rec["level_3d"],
        "### 2D Editorial / Product Craft (No WebGL Overhead)\n- Prioritize typography scale, native CSS Scroll-Driven Animations, View Transitions API, and crisp interactive micro-states.\n",
    )

    brief_md = (
        f"# DESIGN BRIEF (v3.1): {project_name.strip()}\n\n"
        f"**Project Context:** {project_description.strip()}\n"
        f"**Target Audience:** {audience.strip() or 'Product decision-makers & technical users'}\n\n"
        f"## 1. A/B Art Direction Options\n"
        f"- **Direction A (Recommended — `{rec['primary']}`):** {primary_preset['description']}\n"
        f"  - *Why:* {rec['rationale']}\n"
        f"  - *Signature Visual Hook:* {rec['signature_hook']}\n"
        f"- **Direction B (Contrast Alternative — `{rec['alternative']}`):** {alt_preset['description']}\n"
        f"  - *Signature Visual Hook:* {rec['alternative_signature_hook']}\n\n"
        f"## 2. Core Design Tokens (`{rec['primary']}`)\n"
        f"- **Surface / Ink:** `bg={tokens['--bg']}`, `surface={tokens['--surface']}`, `fg={tokens['--fg']}`, `accent={tokens['--accent']}`\n"
        f"- **Typography:** Display `{tokens['--font-display']}` + Body `{tokens['--font-body']}` (`tabular-nums` on all metrics/tables)\n"
        f"- **Radius & Borders:** `radius={tokens['--radius']}`, crisp `1px` hairlines (`--border={tokens.get('--border', '1px solid')}`)\n\n"
        f"## 3. Mandatory Layout Alternation Plan\n"
        f"{rhythm_lines}\n\n"
        f"## 4. 2026 Motion & 3D Architecture (`{rec['level_3d']}`)\n"
        f"- **Stack:** {rec['motion_stack']}\n"
        f"{three_d_block}\n"
        f"## 5. Copywriting & Anti-AI-Slop v2.0 Contract\n"
        f"- Ban generic AI copy (*Unlock the power*, *Revolutionize*, *Seamless*, *Next-gen*, fake *Sarah J. / Acme Corp* testimonials).\n"
        f"- Ban cookie-cutter centered pill-badge + 3 identical icon-in-square cards; use **Product-as-Hero** live controls or real editorial visuals.\n"
        f"- Run **Visual Subtraction Pass** before QA: remove 20-30% redundant borders, badges, and wrapper chrome.\n"
        f"- Pass `brickai_verify_web_ui --strict-design` (Desktop 1440x900, Mobile 390x844, scroll 0/33/66/100%, CLS <= 0.05, Vision Critic >= 0.85).\n"
    )

    target_path.write_text(brief_md, encoding="utf-8")
    return {
        "ok": True,
        "project_name": project_name.strip(),
        "brief_path": str(target_path),
        "recommendation": rec,
        "primary_tokens": tokens,
        "available_archetypes": list(ALLOWED_PRESETS),
    }
