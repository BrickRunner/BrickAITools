"""Config-driven Motion & 3D Web Studio compiler."""

from __future__ import annotations

from collections import Counter
import html
from html.parser import HTMLParser
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
import urllib.request

try:
    from brickai.core.paths import repo_root, resolve_within_root
    from brickai.core.policy_guard import validate_url
except ModuleNotFoundError:  # direct script execution fallback
    from paths import repo_root, resolve_within_root
    from policy_guard import validate_url

ALLOWED_PRESETS: tuple[str, ...] = (
    "editorial-swiss",
    "spatial-3d-dark",
    "neo-brutalist-craft",
    "minimal-luxury",
    "precision-fintech",
    "tactile-industrial",
    "warm-organic-craft",
    "kinetic-typography",
    "scroll-cinematic-3d",
    "interactive-bento-saas",
)
ALLOWED_MOTION_ENGINES: tuple[str, ...] = (
    "gsap",
    "gsap-scrolltrigger",
    "motion",
    "framer-motion",
    "css",
    "css-scroll-driven",
    "none",
)
ALLOWED_3D_ENGINES: tuple[str, ...] = ("r3f", "three", "webgpu", "tsl", "webgl", "scroll-canvas", "css", "none")
SECTION_ID_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")

REQUIRED_PRESET_TOKENS: tuple[str, ...] = (
    "--bg",
    "--surface",
    "--fg",
    "--muted",
    "--accent",
    "--font-display",
    "--font-body",
    "--radius",
    "--ease-motion",
)


def _toolkit_file(rel_parts: tuple[str, ...], root: Path | str | None = None) -> Path:
    if root is not None:
        candidate = Path(root).resolve().joinpath(*rel_parts)
        if candidate.is_file():
            return candidate
    return repo_root().joinpath(*rel_parts)


def _presets_dir(root: Path | str | None = None) -> Path:
    if root is not None:
        candidate = Path(root).resolve() / "manifests" / "design_presets"
        if candidate.is_dir():
            return candidate
    return repo_root() / "manifests" / "design_presets"


def _schema_path(root: Path | str | None = None) -> Path:
    return _toolkit_file(("schemas", "site-manifest.schema.json"), root=root)


def _resolve_output_or_input(path: Path | str, root: Path | str | None = None) -> Path:
    if root is not None:
        resolved, _ = resolve_within_root(path, root)
        return resolved
    return Path(path).resolve()


def list_design_presets(root: Path | str | None = None) -> list[str]:
    """Return sorted available design preset IDs under manifests/design_presets/."""
    presets_dir = _presets_dir(root)
    if not presets_dir.is_dir():
        return []
    return sorted(p.stem for p in presets_dir.glob("*.json") if p.is_file())


def load_design_preset(preset_id: str, root: Path | str | None = None) -> dict[str, Any]:
    """Load and validate a curated design preset JSON by ID."""
    if preset_id not in ALLOWED_PRESETS:
        raise ValueError(
            f"Unknown design preset {preset_id!r}; expected one of {list(ALLOWED_PRESETS)}."
        )
    preset_file = _presets_dir(root) / f"{preset_id}.json"
    if not preset_file.is_file():
        raise FileNotFoundError(f"Design preset file not found: {preset_file}")
    data = json.loads(preset_file.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("tokens"), dict):
        raise ValueError(f"Design preset {preset_id!r} must define a 'tokens' object.")
    tokens = data["tokens"]
    missing = [key for key in REQUIRED_PRESET_TOKENS if not isinstance(tokens.get(key), str) or not tokens[key].strip()]
    if missing:
        raise ValueError(f"Design preset {preset_id!r} is missing required tokens: {missing}")
    if not any("clamp(" in str(val) for val in tokens.values()):
        raise ValueError(f"Design preset {preset_id!r} must define at least one clamp() fluid type scale token.")
    return data


def _structural_validate_manifest(manifest: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    required = (
        "schema_version",
        "project_name",
        "design_preset",
        "smooth_scroll",
        "motion_engine",
        "hero_3d",
        "sections",
    )
    for field in required:
        if field not in manifest:
            errors.append(f"Missing required field '{field}'.")

    schema_version = manifest.get("schema_version")
    if schema_version not in ("1.0", "2.0"):
        errors.append(f"schema_version must be '1.0' or '2.0', got {schema_version!r}.")

    project_name = manifest.get("project_name")
    if not isinstance(project_name, str) or not project_name.strip():
        errors.append("project_name must be a non-empty string.")

    preset = manifest.get("design_preset")
    if preset not in ALLOWED_PRESETS:
        errors.append(f"design_preset must be one of {list(ALLOWED_PRESETS)}, got {preset!r}.")

    smooth_scroll = manifest.get("smooth_scroll")
    if isinstance(smooth_scroll, bool):
        pass
    elif isinstance(smooth_scroll, dict):
        if not isinstance(smooth_scroll.get("enabled"), bool):
            errors.append("smooth_scroll.enabled must be a boolean.")
    else:
        errors.append("smooth_scroll must be a boolean or object with 'enabled'.")

    motion_engine = manifest.get("motion_engine")
    if motion_engine not in ALLOWED_MOTION_ENGINES:
        errors.append(
            f"motion_engine must be one of {list(ALLOWED_MOTION_ENGINES)}, got {motion_engine!r}."
        )

    hero_3d = manifest.get("hero_3d")
    if not isinstance(hero_3d, dict):
        errors.append("hero_3d must be an object.")
    else:
        for key in ("enabled", "engine", "scene", "reduced_motion_fallback"):
            if key not in hero_3d:
                errors.append(f"hero_3d is missing required field '{key}'.")
        if "enabled" in hero_3d and not isinstance(hero_3d["enabled"], bool):
            errors.append("hero_3d.enabled must be a boolean.")
        if "engine" in hero_3d and hero_3d["engine"] not in ALLOWED_3D_ENGINES:
            errors.append(
                f"hero_3d.engine must be one of {list(ALLOWED_3D_ENGINES)}, got {hero_3d['engine']!r}."
            )
        if "scene" in hero_3d and (not isinstance(hero_3d["scene"], str) or not hero_3d["scene"].strip()):
            errors.append("hero_3d.scene must be a non-empty string.")
        fallback = hero_3d.get("reduced_motion_fallback")
        if not isinstance(fallback, (str, bool)) or (isinstance(fallback, str) and not fallback.strip()):
            errors.append("hero_3d.reduced_motion_fallback must be a non-empty string or boolean.")

    for custom_key in ("custom_css", "custom_js"):
        if custom_key in manifest and not isinstance(manifest[custom_key], str):
            errors.append(f"{custom_key} must be a string.")

    sections = manifest.get("sections")
    if not isinstance(sections, list) or not sections:
        errors.append("sections must be a non-empty array.")
    else:
        seen_ids: set[str] = set()
        for idx, section in enumerate(sections):
            if not isinstance(section, dict):
                errors.append(f"sections[{idx}] must be an object.")
                continue
            sid = section.get("id")
            if not isinstance(sid, str) or not SECTION_ID_RE.fullmatch(sid):
                errors.append(f"sections[{idx}].id must be a kebab-case identifier, got {sid!r}.")
            elif sid in seen_ids:
                errors.append(f"Duplicate section id {sid!r}.")
            else:
                seen_ids.add(sid)
            archetype = section.get("archetype")
            if not isinstance(archetype, str) or not archetype.strip():
                errors.append(f"sections[{idx}].archetype must be a non-empty string.")
            is_custom = isinstance(archetype, str) and archetype.strip().lower() == "custom-code"
            headline = section.get("headline")
            if not is_custom:
                if not isinstance(headline, str) or not headline.strip():
                    errors.append(f"sections[{idx}].headline must be a non-empty string.")
            elif "headline" in section and (not isinstance(headline, str) or not headline.strip()):
                errors.append(f"sections[{idx}].headline must be a non-empty string when provided.")
            for slot_key in ("custom_html", "custom_tsx"):
                if slot_key in section and not isinstance(section[slot_key], str):
                    errors.append(f"sections[{idx}].{slot_key} must be a string.")

    return errors


def validate_site_manifest(
    manifest: dict[str, Any],
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Validate site.manifest.json against schemas/site-manifest.schema.json + structural checks."""
    if not isinstance(manifest, dict):
        return {"ok": False, "errors": ["Site manifest must be a JSON object."]}

    errors: list[str] = []
    schema_file = _schema_path(root)
    if schema_file.is_file():
        try:
            import jsonschema

            schema = json.loads(schema_file.read_text(encoding="utf-8"))
            validator = jsonschema.Draft202012Validator(
                schema, format_checker=jsonschema.FormatChecker()
            )
            for err in validator.iter_errors(manifest):
                loc = "/".join(str(p) for p in err.absolute_path) or "root"
                errors.append(f"Schema error at {loc}: {err.message}")
        except ImportError:
            pass

    for msg in _structural_validate_manifest(manifest):
        if msg not in errors:
            errors.append(msg)

    return {"ok": len(errors) == 0, "errors": errors}


def _load_manifest_input(
    manifest_path_or_dict: str | Path | dict[str, Any],
    root: Path | str | None = None,
) -> tuple[dict[str, Any], Path | None]:
    if isinstance(manifest_path_or_dict, dict):
        return dict(manifest_path_or_dict), None
    if isinstance(manifest_path_or_dict, (str, Path)):
        resolved = _resolve_output_or_input(manifest_path_or_dict, root)
        if resolved.is_dir():
            resolved = resolved / "site.manifest.json"
        if not resolved.is_file():
            raise FileNotFoundError(f"Site manifest file not found: {resolved}")
        data = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Site manifest must decode to a JSON object: {resolved}")
        return data, resolved
    raise ValueError("manifest_path_or_dict must be a dict, file path, or directory.")


def _smooth_scroll_enabled(manifest: dict[str, Any]) -> bool:
    raw = manifest.get("smooth_scroll", True)
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, dict):
        return bool(raw.get("enabled", True))
    return True


def _render_css(preset: dict[str, Any], smooth_scroll: bool, custom_css: str = "") -> str:
    tokens = preset["tokens"]
    token_lines = "\n".join(f"  {key}: {value};" for key, value in tokens.items())
    scroll_behavior = "smooth" if smooth_scroll else "auto"
    custom_block = f"\n/* Custom CSS */\n{custom_css.strip()}\n" if custom_css.strip() else ""
    return f"""/* Generated by brickai.studios.web_builder — preset: {preset['id']} */
:root {{
{token_lines}
  --font-sans: "Inter", "Geist", ui-sans-serif, system-ui, -apple-system, sans-serif;
  --font-geist: "Geist", "Inter", ui-sans-serif, system-ui, sans-serif;
  --font-mono-stack: "Geist Mono", var(--font-mono, ui-monospace, SFMono-Regular, monospace);
  --scroll-progress: 0;
  --container-max: 1200px;
  --section-pad-y: clamp(3.25rem, 6vw, 6.25rem);
}}

*,
*::before,
*::after {{
  box-sizing: border-box;
}}

html {{
  scroll-behavior: {scroll_behavior};
  overflow-x: clip;
}}

body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-family: var(--font-body, var(--font-sans));
  font-size: var(--text-body, clamp(1rem, 0.35vw + 0.92rem, 1.125rem));
  line-height: 1.6;
  overflow-x: clip;
  -webkit-font-smoothing: antialiased;
  text-rendering: optimizeLegibility;
}}

img,
svg,
canvas,
video {{
  max-width: 100%;
  display: block;
}}

.lucide {{
  display: inline-block;
  flex-shrink: 0;
  vertical-align: middle;
}}

a {{
  color: inherit;
}}

a:focus-visible,
button:focus-visible,
[tabindex]:focus-visible {{
  outline: 2px solid var(--accent);
  outline-offset: 3px;
}}

.skip-link {{
  position: absolute;
  left: -9999px;
  top: 0.75rem;
  z-index: 100;
  background: var(--accent);
  color: var(--accent-fg, #ffffff);
  padding: 0.55rem 0.95rem;
  border-radius: var(--radius);
  font-weight: 600;
  text-decoration: none;
}}

.skip-link:focus {{
  left: 1rem;
}}

.scroll-progress {{
  position: fixed;
  top: 0;
  left: 0;
  width: 100%;
  height: 3px;
  background: var(--accent);
  transform-origin: left center;
  transform: scaleX(var(--scroll-progress, 0));
  will-change: transform;
  z-index: 60;
  pointer-events: none;
}}

.container {{
  width: min(100% - 2rem, var(--container-max));
  margin-inline: auto;
}}

.site-header {{
  position: sticky;
  top: 0;
  z-index: 40;
  backdrop-filter: blur(12px);
  background: color-mix(in srgb, var(--bg) 88%, transparent);
  border-bottom: 1px solid var(--border, rgba(128, 128, 128, 0.25));
}}

.site-header__inner {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
  min-height: 4rem;
  flex-wrap: wrap;
  padding-block: 0.5rem;
}}

.site-brand {{
  font-family: var(--font-display);
  font-weight: 700;
  letter-spacing: -0.02em;
  text-decoration: none;
  font-size: 1.05rem;
}}

.site-nav {{
  display: flex;
  align-items: center;
  gap: 1rem;
  flex-wrap: wrap;
}}

.site-nav a {{
  font-size: var(--text-sm, 0.875rem);
  color: var(--muted);
  text-decoration: none;
  transition: color var(--duration-fast, 180ms) var(--ease-motion);
}}

.site-nav a:hover {{
  color: var(--fg);
}}

.section {{
  padding-block: var(--section-pad-y);
  border-bottom: 1px solid var(--border, rgba(128, 128, 128, 0.18));
}}

.section:last-of-type {{
  border-bottom: 0;
}}

.eyebrow {{
  display: inline-flex;
  align-items: center;
  gap: 0.4rem;
  font-family: var(--font-mono, monospace);
  font-size: var(--text-sm, 0.875rem);
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--accent);
  margin: 0 0 0.75rem;
}}

.hero-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
  gap: clamp(1.5rem, 4vw, 3.5rem);
  align-items: center;
}}

.hero-title {{
  font-family: var(--font-display, var(--font-geist));
  font-size: var(--text-display, clamp(2.4rem, 5vw, 4.75rem));
  line-height: 1.04;
  letter-spacing: -0.03em;
  margin: 0 0 1rem;
}}

.section-title {{
  font-family: var(--font-display, var(--font-geist));
  font-size: var(--text-h2, clamp(1.6rem, 2.8vw, 2.6rem));
  line-height: 1.12;
  letter-spacing: -0.02em;
  margin: 0 0 0.85rem;
}}

.lead {{
  color: var(--muted);
  max-width: 62ch;
  margin: 0 0 1.5rem;
}}

.cta-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 0.45rem;
  padding: 0.8rem 1.35rem;
  border-radius: var(--radius);
  background: var(--accent);
  color: var(--accent-fg, #ffffff);
  font-weight: 600;
  text-decoration: none;
  border: 1px solid transparent;
  transition: transform var(--duration-fast, 180ms) var(--ease-motion), opacity var(--duration-fast, 180ms) var(--ease-motion);
  will-change: transform;
}}

.cta-btn:hover {{
  transform: translateY(-2px);
}}

.hero-stage {{
  position: relative;
  width: 100%;
  min-height: clamp(240px, 34vw, 420px);
  border-radius: var(--radius);
  background: var(--surface);
  border: 1px solid var(--border, rgba(128, 128, 128, 0.25));
  overflow: hidden;
  display: grid;
  place-items: center;
}}

.hero-canvas {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
}}

.hero-fallback {{
  position: relative;
  z-index: 1;
  width: 100%;
  height: 100%;
  min-height: inherit;
  padding: 1.5rem;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 0.75rem;
  color: var(--muted);
  font-family: var(--font-mono, monospace);
  font-size: var(--text-sm, 0.875rem);
  text-align: center;
  transition: opacity var(--duration-base, 400ms) var(--ease-motion);
}}

.hero-stage[data-canvas-active="true"] .hero-fallback {{
  opacity: 0;
  pointer-events: none;
}}

.cards-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
  gap: 1.25rem;
  margin-top: 1.75rem;
}}

.card {{
  background: var(--surface);
  border: 1px solid var(--border, rgba(128, 128, 128, 0.25));
  border-radius: var(--radius);
  padding: 1.35rem;
}}

.card h3 {{
  font-family: var(--font-display);
  font-size: var(--text-h3, 1.25rem);
  margin: 0 0 0.5rem;
}}

.card p {{
  margin: 0;
  color: var(--muted);
}}

.metric-value {{
  font-family: var(--font-display, var(--font-geist));
  font-variant-numeric: tabular-nums;
  font-size: var(--text-h1, clamp(2rem, 3.8vw, 3.25rem));
  font-weight: 700;
  letter-spacing: -0.03em;
  color: var(--accent);
  line-height: 1.05;
  margin-bottom: 0.35rem;
}}

.site-footer {{
  padding-block: 2.5rem;
  border-top: 1px solid var(--border, rgba(128, 128, 128, 0.25));
  color: var(--muted);
  font-size: var(--text-sm, 0.875rem);
}}

.site-footer__inner {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 1rem;
}}

/* GPU-composited scroll reveal */
[data-reveal] {{
  opacity: 0;
  transform: translate3d(0, 18px, 0);
  transition:
    opacity var(--duration-base, 420ms) var(--ease-motion),
    transform var(--duration-base, 420ms) var(--ease-motion);
  will-change: opacity, transform;
}}

[data-reveal].is-visible {{
  opacity: 1;
  transform: translate3d(0, 0, 0);
}}

/* Kinetic text reveal (SplitType-inspired word stagger) */
[data-kinetic-text] .kinetic-word-wrap {{
  display: inline-block;
  overflow: hidden;
  vertical-align: bottom;
}}

[data-kinetic-text] .kinetic-word {{
  display: inline-block;
  opacity: 0;
  transform: translate3d(0, 100%, 0);
  transition:
    opacity var(--duration-base, 420ms) var(--ease-motion),
    transform var(--duration-base, 420ms) var(--ease-motion);
  transition-delay: calc(var(--kinetic-index, 0) * 38ms);
  will-change: opacity, transform;
}}

[data-kinetic-text].is-kinetic-ready .kinetic-word {{
  opacity: 1;
  transform: translate3d(0, 0, 0);
}}

@media (prefers-reduced-motion: reduce) {{
  html {{
    scroll-behavior: auto;
  }}

  *,
  *::before,
  *::after {{
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }}

  [data-reveal],
  [data-reveal].is-visible {{
    opacity: 1 !important;
    transform: none !important;
  }}

  [data-kinetic-text],
  [data-kinetic-text] .kinetic-word {{
    opacity: 1 !important;
    transform: none !important;
    transition-delay: 0ms !important;
  }}

  .hero-canvas {{
    display: none !important;
  }}

  .hero-fallback {{
    opacity: 1 !important;
    display: flex !important;
  }}
}}
{custom_block}"""


_LUCIDE_ICON_PRIMITIVES: dict[str, list[tuple[str, dict[str, str]]]] = {
    "arrow-up-right": [
        ("path", {"d": "M7 7h10v10"}),
        ("path", {"d": "M7 17 17 7"}),
    ],
    "sparkles": [
        (
            "path",
            {
                "d": "m12 3-1.9 5.8a2 2 0 0 1-1.3 1.3L3 12l5.8 1.9a2 2 0 0 1 1.3 1.3L12 21l1.9-5.8a2 2 0 0 1 1.3-1.3L21 12l-5.8-1.9a2 2 0 0 1-1.3-1.3Z"
            },
        ),
        ("path", {"d": "M5 3v4"}),
        ("path", {"d": "M19 17v4"}),
        ("path", {"d": "M3 5h4"}),
        ("path", {"d": "M17 19h4"}),
    ],
    "layers": [
        ("path", {"d": "m12 2 9 4.5-9 4.5-9-4.5Z"}),
        ("path", {"d": "m3 12 9 4.5 9-4.5"}),
        ("path", {"d": "m3 17.5 9 4.5 9-4.5"}),
    ],
    "activity": [
        ("path", {"d": "M22 12h-2.5l-2.5 7-4-14-3 7H2"}),
    ],
}


def _render_lucide_svg(name: str, size: int = 16) -> str:
    """Render an inline Lucide 24x24 stroke SVG element."""
    icon_name = name if name in _LUCIDE_ICON_PRIMITIVES else "sparkles"
    children = []
    for tag, attrs in _LUCIDE_ICON_PRIMITIVES[icon_name]:
        attr_str = " ".join(f'{k}="{html.escape(v)}"' for k, v in attrs.items())
        children.append(f"<{tag} {attr_str} />")
    return (
        f'<svg class="lucide lucide-{html.escape(icon_name)}" data-lucide="{html.escape(icon_name)}" '
        f'width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        f'stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        f'{"".join(children)}</svg>'
    )


def _render_section_html(section: dict[str, Any], hero_3d: dict[str, Any], preset: dict[str, Any], index: int) -> str:
    sid = html.escape(str(section["id"]))
    archetype = str(section["archetype"]).strip().lower()
    headline = html.escape(str(section.get("headline") or "").strip())
    eyebrow = html.escape(str(section.get("eyebrow", "")).strip())
    subheadline = html.escape(str(section.get("subheadline", "")).strip())
    body = html.escape(str(section.get("body", "")).strip())
    cta = section.get("cta")

    eyebrow_icon = "activity" if archetype == "metrics" else ("layers" if archetype == "bento" else "sparkles")
    eyebrow_html = (
        f'<p class="eyebrow">{_render_lucide_svg(eyebrow_icon, size=14)}<span>{eyebrow}</span></p>'
        if eyebrow
        else ""
    )
    sub_html = f'<p class="lead">{subheadline}</p>' if subheadline else ""
    body_html = f'<p class="lead">{body}</p>' if body else ""
    cta_html = ""
    if isinstance(cta, dict) and cta.get("label") and cta.get("href"):
        cta_label = html.escape(str(cta["label"]))
        cta_href = html.escape(str(cta["href"]))
        cta_html = (
            f'<p><a class="cta-btn" href="{cta_href}">'
            f'<span>{cta_label}</span>{_render_lucide_svg("arrow-up-right", size=16)}'
            f"</a></p>"
        )

    if archetype == "custom-code":
        custom_html = section.get("custom_html")
        if isinstance(custom_html, str) and custom_html.strip():
            return f"""    <section id="{sid}" class="section section--custom-code" data-archetype="custom-code" data-reveal>
      <div class="container">
        {custom_html.strip()}
      </div>
    </section>"""
        heading_html = f'<h2 class="section-title" data-kinetic-text>{headline}</h2>' if headline else ""
        return f"""    <section id="{sid}" class="section section--custom-code" data-archetype="custom-code" data-reveal>
      <div class="container">
        {eyebrow_html}
        {heading_html}
        {sub_html}
        {body_html}
        {cta_html}
      </div>
    </section>"""

    if index == 0 or archetype == "hero":
        hero_enabled = "true" if hero_3d.get("enabled") else "false"
        scene_name = html.escape(str(hero_3d.get("scene", "orbital-lattice")))
        engine_name = html.escape(str(hero_3d.get("engine", "r3f")))
        fallback_name = html.escape(str(hero_3d.get("reduced_motion_fallback", "static-wireframe")))
        accent_hex = html.escape(str(preset.get("scene_3d", {}).get("accent_hex", "#38bdf8")))
        wire_hex = html.escape(str(preset.get("scene_3d", {}).get("wireframe_hex", "#94a3b8")))

        stage_html = ""
        if hero_3d.get("enabled"):
            stage_html = f"""
      <div
        class="hero-stage"
        data-hero-3d="{hero_enabled}"
        data-engine="{engine_name}"
        data-scene="{scene_name}"
        data-dpr="[1, 2]"
        data-reduced-motion-fallback="{fallback_name}"
      >
        <canvas class="hero-canvas" aria-hidden="true"></canvas>
        <div class="hero-fallback" role="img" aria-label="{scene_name} reduced-motion preview">
          <svg width="160" height="160" viewBox="0 0 160 160" fill="none" aria-hidden="true">
            <circle cx="80" cy="80" r="56" stroke="{wire_hex}" stroke-width="1.5" stroke-dasharray="4 4" />
            <ellipse cx="80" cy="80" rx="64" ry="26" stroke="{accent_hex}" stroke-width="1.75" transform="rotate(-22 80 80)" />
            <ellipse cx="80" cy="80" rx="64" ry="26" stroke="{wire_hex}" stroke-width="1.25" transform="rotate(28 80 80)" />
            <circle cx="80" cy="80" r="14" fill="{accent_hex}" fill-opacity="0.22" stroke="{accent_hex}" stroke-width="2" />
          </svg>
          <span>{scene_name} ({fallback_name})</span>
        </div>
      </div>"""

        return f"""    <section id="{sid}" class="section section--hero" data-archetype="{html.escape(archetype)}" data-reveal>
      <div class="container hero-grid">
        <div>
          {eyebrow_html}
          <h1 class="hero-title" data-kinetic-text>{headline}</h1>
          {sub_html}
          {body_html}
          {cta_html}
        </div>{stage_html}
      </div>
    </section>"""

    cards_html = ""
    items = section.get("items")
    metrics = section.get("metrics")
    if isinstance(metrics, list) and metrics:
        card_parts: list[str] = []
        for metric in metrics:
            if not isinstance(metric, dict):
                continue
            val = html.escape(str(metric.get("value", "")))
            label = html.escape(str(metric.get("label", "")))
            detail = html.escape(str(metric.get("detail", "")))
            detail_p = f"<p>{detail}</p>" if detail else ""
            card_parts.append(
                f'        <article class="card"><div class="metric-value">{val}</div><h3>{label}</h3>{detail_p}</article>'
            )
        if card_parts:
            cards_html = '<div class="cards-grid">\n' + "\n".join(card_parts) + "\n      </div>"
    elif isinstance(items, list) and items:
        card_parts = []
        for item in items:
            if not isinstance(item, dict):
                continue
            it_title = html.escape(str(item.get("title") or item.get("label") or "Feature"))
            it_desc = html.escape(str(item.get("description") or item.get("detail") or ""))
            card_parts.append(
                f'        <article class="card"><h3>{it_title}</h3><p>{it_desc}</p></article>'
            )
        if card_parts:
            cards_html = '<div class="cards-grid">\n' + "\n".join(card_parts) + "\n      </div>"

    return f"""    <section id="{sid}" class="section section--{html.escape(archetype)}" data-archetype="{html.escape(archetype)}" data-reveal>
      <div class="container">
        {eyebrow_html}
        <h2 class="section-title" data-kinetic-text>{headline}</h2>
        {sub_html}
        {body_html}
        {cards_html}
        {cta_html}
      </div>
    </section>"""


def _render_html(manifest: dict[str, Any], preset: dict[str, Any]) -> str:
    project_name = html.escape(str(manifest["project_name"]))
    tagline = str(manifest.get("tagline", "")).strip()
    title_text = f"{project_name} — {html.escape(tagline)}" if tagline else project_name
    lang = html.escape(str(manifest.get("lang", "en")))
    description = html.escape(
        str(manifest.get("description") or tagline or f"{manifest['project_name']} interactive showcase")
    )
    hero_3d = manifest["hero_3d"]
    sections = manifest["sections"]

    nav_links: list[str] = []
    nav_cfg = manifest.get("navigation")
    if isinstance(nav_cfg, list) and nav_cfg:
        for entry in nav_cfg:
            if isinstance(entry, dict) and entry.get("label") and entry.get("href"):
                nav_links.append(
                    f'<a href="{html.escape(str(entry["href"]))}">{html.escape(str(entry["label"]))}</a>'
                )
    else:
        for sec in sections:
            sec_id = html.escape(str(sec["id"]))
            sec_label = html.escape(str(sec.get("nav_label") or sec["id"].replace("-", " ").title()))
            nav_links.append(f'<a href="#{sec_id}">{sec_label}</a>')

    rendered_sections = "\n".join(
        _render_section_html(sec, hero_3d, preset, idx) for idx, sec in enumerate(sections)
    )

    footer_cfg = manifest.get("footer") if isinstance(manifest.get("footer"), dict) else {}
    footer_note = html.escape(
        str(footer_cfg.get("note") or f"{manifest['project_name']} • Preset: {preset['name']}")
    )
    lucide_paths_json = json.dumps(_LUCIDE_ICON_PRIMITIVES).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="{lang}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="description" content="{description}" />
  <meta name="font-stack" content='Inter, Geist, "Geist Mono", system-ui, sans-serif' />
  <title>{title_text}</title>
  <style>
    :root {{
      --font-sans: "Inter", "Geist", ui-sans-serif, system-ui, -apple-system, sans-serif;
      --font-geist: "Geist", "Inter", ui-sans-serif, system-ui, sans-serif;
    }}
  </style>
  <link rel="stylesheet" href="./styles.css" />
</head>
<body data-preset="{html.escape(preset['id'])}" data-motion-engine="{html.escape(str(manifest['motion_engine']))}">
  <div class="scroll-progress" aria-hidden="true"></div>
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <header class="site-header">
    <div class="container site-header__inner">
      <a class="site-brand" href="#main-content">{project_name}</a>
      <nav class="site-nav" aria-label="Primary navigation">
        {"".join(nav_links)}
      </nav>
    </div>
  </header>
  <main id="main-content" tabindex="-1">
{rendered_sections}
  </main>
  <footer class="site-footer">
    <div class="container site-footer__inner">
      <span>{footer_note}</span>
      <span>Built with BrickAITools Web Studio</span>
    </div>
  </footer>
  <script>
    /* Inline Lucide SVG icon helper (24x24 stroke primitives) */
    window.LucideIcons = {{
      paths: {lucide_paths_json},
      renderSvg(name, size = 16) {{
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("class", "lucide lucide-" + name);
        svg.setAttribute("width", String(size));
        svg.setAttribute("height", String(size));
        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("fill", "none");
        svg.setAttribute("stroke", "currentColor");
        svg.setAttribute("stroke-width", "1.75");
        svg.setAttribute("stroke-linecap", "round");
        svg.setAttribute("stroke-linejoin", "round");
        svg.setAttribute("aria-hidden", "true");
        const nodes = this.paths[name] || this.paths["sparkles"];
        nodes.forEach(([tag, attrs]) => {{
          const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
          Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, String(v)));
          svg.appendChild(el);
        }});
        return svg;
      }},
      hydrate(root = document) {{
        root.querySelectorAll("[data-lucide-icon]").forEach((host) => {{
          if (host.firstElementChild) return;
          const name = host.getAttribute("data-lucide-icon") || "sparkles";
          const size = Number(host.getAttribute("data-lucide-size") || 16);
          host.appendChild(this.renderSvg(name, size));
        }});
      }}
    }};
    window.LucideIcons.hydrate();
  </script>
  <script src="./app.js" defer></script>
</body>
</html>
"""


def _render_js(manifest: dict[str, Any], preset: dict[str, Any], smooth_scroll: bool) -> str:
    scene_colors = preset.get("scene_3d", {})
    accent_hex = json.dumps(str(scene_colors.get("accent_hex", "#38bdf8")))
    wire_hex = json.dumps(str(scene_colors.get("wireframe_hex", "#94a3b8")))
    smooth_flag = "true" if smooth_scroll else "false"
    motion_engine = json.dumps(str(manifest["motion_engine"]))
    hero_enabled = "true" if manifest["hero_3d"].get("enabled") else "false"
    custom_js = str(manifest.get("custom_js") or "").strip()
    custom_js_block = f"\n/* Custom JS */\n{custom_js}\n" if custom_js else ""

    return f"""/* Generated by brickai.studios.web_builder */
(() => {{
  "use strict";

  const SITE_RUNTIME = {{
    motionEngine: {motion_engine},
    smoothScroll: {smooth_flag},
    hero3dEnabled: {hero_enabled},
    accentHex: {accent_hex},
    wireHex: {wire_hex},
    maxDpr: 2,
  }};

  const motionQuery =
    typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-reduced-motion: reduce)")
      : null;

  function prefersReducedMotion() {{
    return Boolean(motionQuery && motionQuery.matches);
  }}

  function bindSmoothAnchors() {{
    document.querySelectorAll('a[href^="#"]').forEach((anchor) => {{
      anchor.addEventListener("click", (event) => {{
        const href = anchor.getAttribute("href");
        if (!href || href.length < 2) return;
        const target = document.getElementById(href.slice(1));
        if (!target) return;
        event.preventDefault();
        const useSmooth = SITE_RUNTIME.smoothScroll && !prefersReducedMotion();
        target.scrollIntoView({{
          behavior: useSmooth ? "smooth" : "auto",
          block: "start",
        }});
      }});
    }});
  }}

  function initSectionReveals() {{
    const nodes = Array.from(document.querySelectorAll("[data-reveal]"));
    if (!nodes.length) return;

    if (prefersReducedMotion() || typeof IntersectionObserver === "undefined") {{
      nodes.forEach((node) => node.classList.add("is-visible"));
      return;
    }}

    const observer = new IntersectionObserver(
      (entries) => {{
        entries.forEach((entry) => {{
          if (entry.isIntersecting) {{
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }}
        }});
      }},
      {{ threshold: 0.12, rootMargin: "0px 0px -32px 0px" }}
    );

    nodes.forEach((node) => observer.observe(node));
  }}

  function bindScrollProgress() {{
    let scheduled = false;

    const update = () => {{
      scheduled = false;
      const doc = document.documentElement;
      const maxScroll = Math.max(0, doc.scrollHeight - window.innerHeight);
      const progress = maxScroll > 0 ? Math.min(1, Math.max(0, window.scrollY / maxScroll)) : 0;
      doc.style.setProperty("--scroll-progress", progress.toFixed(4));
    }};

    const onScroll = () => {{
      if (!scheduled) {{
        scheduled = true;
        window.requestAnimationFrame(update);
      }}
    }};

    window.addEventListener("scroll", onScroll, {{ passive: true }});
    window.addEventListener("resize", onScroll, {{ passive: true }});
    update();
  }}

  function mountLazyHero3D() {{
    if (!SITE_RUNTIME.hero3dEnabled || prefersReducedMotion()) return;
    const stage = document.querySelector('[data-hero-3d="true"]');
    if (!stage) return;
    const canvas = stage.querySelector("canvas.hero-canvas");
    if (!canvas) return;

    let rafId = 0;
    let mounted = false;

    const teardown = () => {{
      if (rafId) {{
        window.cancelAnimationFrame(rafId);
        rafId = 0;
      }}
      stage.removeAttribute("data-canvas-active");
    }};

    const startCanvas = () => {{
      if (mounted || prefersReducedMotion()) return;
      mounted = true;

      canvas.addEventListener("webglcontextlost", (event) => {{
        event.preventDefault();
        teardown();
      }});

      const ctx = canvas.getContext("2d");
      if (!ctx) return;

      const resize = () => {{
        const dpr = Math.min(Math.max(window.devicePixelRatio || 1, 1), SITE_RUNTIME.maxDpr);
        const rect = stage.getBoundingClientRect();
        const width = Math.max(240, Math.round(rect.width));
        const height = Math.max(200, Math.round(rect.height));
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }};

      resize();
      stage.setAttribute("data-canvas-active", "true");

      let angle = 0;
      const drawFrame = () => {{
        if (prefersReducedMotion()) {{
          teardown();
          return;
        }}
        const rect = stage.getBoundingClientRect();
        const w = Math.max(240, rect.width);
        const h = Math.max(200, rect.height);
        const cx = w / 2;
        const cy = h / 2;
        const radius = Math.min(w, h) * 0.28;

        ctx.clearRect(0, 0, w, h);
        ctx.save();
        ctx.translate(cx, cy);
        ctx.strokeStyle = SITE_RUNTIME.wireHex;
        ctx.lineWidth = 1.25;
        ctx.beginPath();
        ctx.arc(0, 0, radius, 0, Math.PI * 2);
        ctx.stroke();

        ctx.rotate(angle);
        ctx.strokeStyle = SITE_RUNTIME.accentHex;
        ctx.lineWidth = 1.75;
        ctx.beginPath();
        ctx.ellipse(0, 0, radius * 1.15, radius * 0.44, 0, 0, Math.PI * 2);
        ctx.stroke();

        ctx.rotate(Math.PI / 2.4);
        ctx.strokeStyle = SITE_RUNTIME.wireHex;
        ctx.beginPath();
        ctx.ellipse(0, 0, radius * 1.05, radius * 0.36, 0, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();

        angle += 0.008;
        rafId = window.requestAnimationFrame(drawFrame);
      }};

      rafId = window.requestAnimationFrame(drawFrame);
      window.addEventListener("resize", resize, {{ passive: true }});
    }};

    if (typeof IntersectionObserver === "undefined") {{
      startCanvas();
      return;
    }}

    const io = new IntersectionObserver(
      (entries) => {{
        if (entries.some((entry) => entry.isIntersecting)) {{
          startCanvas();
          io.disconnect();
        }}
      }},
      {{ rootMargin: "120px" }}
    );
    io.observe(stage);

    if (motionQuery && typeof motionQuery.addEventListener === "function") {{
      motionQuery.addEventListener("change", () => {{
        if (prefersReducedMotion()) teardown();
      }});
    }}
  }}

  function initKineticText() {{
    const headings = Array.from(document.querySelectorAll("[data-kinetic-text]"));
    if (!headings.length) return;

    headings.forEach((heading) => {{
      const raw = (heading.textContent || "").trim();
      if (!raw) return;
      heading.setAttribute("aria-label", raw);

      if (prefersReducedMotion()) {{
        heading.classList.add("is-kinetic-ready");
        return;
      }}

      const words = raw.split(/\\s+/);
      const frag = document.createDocumentFragment();
      words.forEach((word, idx) => {{
        if (idx > 0) frag.appendChild(document.createTextNode(" "));
        const wrap = document.createElement("span");
        wrap.className = "kinetic-word-wrap";
        wrap.setAttribute("aria-hidden", "true");

        const span = document.createElement("span");
        span.className = "kinetic-word";
        span.style.setProperty("--kinetic-index", String(idx));
        span.textContent = word;

        wrap.appendChild(span);
        frag.appendChild(wrap);
      }});

      heading.textContent = "";
      heading.appendChild(frag);
    }});

    if (prefersReducedMotion() || typeof IntersectionObserver === "undefined") {{
      headings.forEach((h) => h.classList.add("is-kinetic-ready"));
      return;
    }}

    const observer = new IntersectionObserver(
      (entries) => {{
        entries.forEach((entry) => {{
          if (entry.isIntersecting) {{
            window.requestAnimationFrame(() => {{
              entry.target.classList.add("is-kinetic-ready");
            }});
            observer.unobserve(entry.target);
          }}
        }});
      }},
      {{ threshold: 0.15 }}
    );

    headings.forEach((h) => observer.observe(h));
  }}

  document.addEventListener("DOMContentLoaded", () => {{
    bindSmoothAnchors();
    initSectionReveals();
    initKineticText();
    bindScrollProgress();
    mountLazyHero3D();
  }});
}})();
{custom_js_block}"""


def _render_tsx(manifest: dict[str, Any], preset: dict[str, Any], smooth_scroll: bool) -> str:
    project_name = json.dumps(str(manifest["project_name"]))
    preset_id = json.dumps(str(preset["id"]))
    tokens_json = json.dumps(preset["tokens"], indent=2)
    sections_json = json.dumps(manifest["sections"], indent=2)
    hero_3d = manifest["hero_3d"]
    scene_accent = json.dumps(str(preset.get("scene_3d", {}).get("accent_hex", "#38bdf8")))
    fallback_label = json.dumps(str(hero_3d.get("reduced_motion_fallback", "static-poster")))
    hero_enabled_ts = "true" if hero_3d.get("enabled") else "false"
    smooth_ts = "true" if smooth_scroll else "false"
    motion_engine = json.dumps(str(manifest["motion_engine"]))
    lucide_primitives_json = json.dumps(_LUCIDE_ICON_PRIMITIVES, indent=2)

    custom_renderer_entries: list[str] = []
    for sec in manifest["sections"]:
        if str(sec.get("archetype", "")).strip().lower() == "custom-code":
            tsx_snippet = sec.get("custom_tsx")
            if isinstance(tsx_snippet, str) and tsx_snippet.strip():
                custom_renderer_entries.append(
                    f"  {json.dumps(str(sec['id']))}: () => (\n    <>\n      {tsx_snippet.strip()}\n    </>\n  ),"
                )
    if custom_renderer_entries:
        custom_renderers_block = (
            "const CUSTOM_SECTION_RENDERERS: Record<string, () => React.ReactNode> = {\n"
            + "\n".join(custom_renderer_entries)
            + "\n};"
        )
    else:
        custom_renderers_block = (
            "const CUSTOM_SECTION_RENDERERS: Record<string, () => React.ReactNode> = {};"
        )

    return f"""// Generated by brickai.studios.web_builder — React/R3F/Lenis/GSAP/Theatre.js source component
import React, {{ Suspense, useEffect, useMemo, useRef, useState }} from "react";
import {{ Canvas }} from "@react-three/fiber";
import * as THREE from "three";
import gsap from "gsap";
import {{ ScrollTrigger }} from "gsap/ScrollTrigger";
import Lenis from "lenis";

gsap.registerPlugin(ScrollTrigger);

export const PRESET_ID = {preset_id};
export const MOTION_ENGINE = {motion_engine};
export const FONT_STACK = {{
  sans: '"Inter", "Geist", ui-sans-serif, system-ui, -apple-system, sans-serif',
  display: '"Geist", "Inter", ui-sans-serif, system-ui, sans-serif',
  mono: '"Geist Mono", ui-monospace, SFMono-Regular, monospace',
}} as const;
export const DESIGN_TOKENS: Record<string, string> = {tokens_json};
export const SITE_SECTIONS = {sections_json} as const;
{custom_renderers_block}

export type LucideIconName = "arrow-up-right" | "sparkles" | "layers" | "activity";

const LUCIDE_ICON_PRIMITIVES: Record<LucideIconName, Array<[string, Record<string, string>]>> = {lucide_primitives_json};

export interface LucideIconProps {{
  name: LucideIconName;
  size?: number;
  strokeWidth?: number;
  className?: string;
}}

/** Inline Lucide SVG icon helper (24x24 grid, tree-shakeable, zero external icon runtime). */
export function LucideIcon({{
  name,
  size = 16,
  strokeWidth = 1.75,
  className = "",
}}: LucideIconProps) {{
  const primitives = LUCIDE_ICON_PRIMITIVES[name] ?? LUCIDE_ICON_PRIMITIVES.sparkles;
  return (
    <svg
      className={{`lucide lucide-${{name}} ${{className}}`.trim()}}
      data-lucide={{name}}
      width={{size}}
      height={{size}}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={{strokeWidth}}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      {{primitives.map(([Tag, attrs], idx) => React.createElement(Tag, {{ key: idx, ...attrs }}))}}
    </svg>
  );
}}

export interface TheatreHeroState {{
  y: number;
  opacity: number;
  scale: number;
  orbitProgress: number;
}}

/** Theatre.js timeline config (@theatre/core); keep @theatre/studio excluded from production. */
export const theatreTimelineConfig = {{
  engine: "Theatre.js",
  corePackage: "@theatre/core",
  studioDevOnly: true,
  projectName: {project_name},
  sheetName: "HeroEntrance",
  objectName: "HeroStage",
  sequenceRange: [0, 1.2] as const,
  restingPosition: 1.2,
  initialValues: {{
    y: 24,
    opacity: 0,
    scale: 0.96,
    orbitProgress: 0,
  }} as TheatreHeroState,
  restingValues: {{
    y: 0,
    opacity: 1,
    scale: 1,
    orbitProgress: 1,
  }} as TheatreHeroState,
}} as const;

export function useTheatreTimeline(enabled: boolean = true): TheatreHeroState {{
  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const [values, setValues] = useState<TheatreHeroState>(() =>
    !enabled || reduced ? theatreTimelineConfig.restingValues : theatreTimelineConfig.initialValues
  );

  useEffect(() => {{
    if (!enabled || reduced) {{
      setValues(theatreTimelineConfig.restingValues);
      return;
    }}
    let active = true;
    let unsubscribe = () => {{}};

    (async () => {{
      try {{
        const theatreCore = await import("@theatre/core");
        if (!active) return;
        const sheet = theatreCore
          .getProject(theatreTimelineConfig.projectName)
          .sheet(theatreTimelineConfig.sheetName);
        const obj = sheet.object(
          theatreTimelineConfig.objectName,
          theatreTimelineConfig.initialValues
        );
        unsubscribe = obj.onValuesChange((nextValues: TheatreHeroState) => {{
          if (active) setValues(nextValues);
        }});
        sheet.sequence.play({{ range: [...theatreTimelineConfig.sequenceRange] }});
      }} catch {{
        if (active) setValues(theatreTimelineConfig.restingValues);
      }}
    }})();

    return () => {{
      active = false;
      unsubscribe();
    }};
  }}, [enabled, reduced]);

  return values;
}}

function HeroLatticeMesh() {{
  const geometry = useMemo(() => new THREE.IcosahedronGeometry(1.15, 1), []);
  const material = useMemo(
    () => new THREE.MeshStandardMaterial({{ color: {scene_accent}, wireframe: true, roughness: 0.35 }}),
    []
  );

  useEffect(() => {{
    return () => {{
      geometry.dispose();
      material.dispose();
    }};
  }}, [geometry, material]);

  return <mesh geometry={{geometry}} material={{material}} />;
}}

function LazyHero3DStage() {{
  const containerRef = useRef<HTMLDivElement | null>(null);
  const [visible, setVisible] = useState(false);
  const [contextLost, setContextLost] = useState(false);
  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  useEffect(() => {{
    const el = containerRef.current;
    if (!el || reduced || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {{
        if (entries.some((entry) => entry.isIntersecting)) {{
          setVisible(true);
          observer.disconnect();
        }}
      }},
      {{ rootMargin: "120px" }}
    );
    observer.observe(el);
    return () => observer.disconnect();
  }}, [reduced]);

  if (!{hero_enabled_ts} || reduced || contextLost) {{
    return (
      <div className="hero-fallback" role="img" aria-label={{{fallback_label}}}>
        <span>{{{fallback_label}}}</span>
      </div>
    );
  }}

  return (
    <div ref={{containerRef}} className="hero-stage" data-dpr="[1, 2]">
      {{visible ? (
        <Suspense fallback={{<div className="hero-fallback">Loading 3D scene...</div>}}>
          <Canvas
            dpr={{[1, 2]}}
            camera={{{{ position: [0, 0, 3.6], fov: 45 }}}}
            onCreated={{({{ gl }}) => {{
              gl.domElement.addEventListener("webglcontextlost", (e) => {{
                e.preventDefault();
                setContextLost(true);
              }});
            }}}}
          >
            <ambientLight intensity={{0.65}} />
            <directionalLight position={{[3, 4, 5]}} intensity={{1.2}} />
            <HeroLatticeMesh />
          </Canvas>
        </Suspense>
      ) : (
        <div className="hero-fallback">{{{fallback_label}}}</div>
      )}}
    </div>
  );
}}

export function SiteApp() {{
  const rootRef = useRef<HTMLDivElement | null>(null);
  const heroTheatreState = useTheatreTimeline({hero_enabled_ts});

  useEffect(() => {{
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let cleanupLenis = () => {{}};

    if ({smooth_ts} && !reduced) {{
      const lenis = new Lenis({{ lerp: 0.1, smoothWheel: true }});
      const onTick = (time: number) => lenis.raf(time * 1000);
      lenis.on("scroll", ScrollTrigger.update);
      gsap.ticker.add(onTick);
      gsap.ticker.lagSmoothing(0);
      cleanupLenis = () => {{
        gsap.ticker.remove(onTick);
        lenis.destroy();
      }};
    }}

    const mm = gsap.matchMedia();
    if (rootRef.current) {{
      mm.add("(prefers-reduced-motion: no-preference)", () => {{
        const ctx = gsap.context(() => {{
          gsap.from("[data-reveal]", {{
            opacity: 0,
            y: 20,
            duration: 0.55,
            stagger: 0.08,
            ease: "power2.out",
            scrollTrigger: {{ trigger: rootRef.current, start: "top 80%", once: true }},
          }});
          gsap.from("[data-kinetic-text]", {{
            opacity: 0,
            y: 16,
            duration: 0.5,
            stagger: 0.06,
            ease: "power3.out",
          }});
        }}, rootRef);
        return () => ctx.revert();
      }});
    }}

    return () => {{
      mm.revert();
      cleanupLenis();
    }};
  }}, []);

  return (
    <div ref={{rootRef}} style={{DESIGN_TOKENS as React.CSSProperties}}>
      <main id="main-content" tabIndex={{-1}}>
        {{SITE_SECTIONS.map((section, idx) => {{
          const typed = section as {{
            id: string;
            archetype: string;
            headline?: string;
            eyebrow?: string;
            subheadline?: string;
            custom_html?: string;
            custom_tsx?: string;
            cta?: {{ label: string; href: string }};
          }};
          const isCustomCode = typed.archetype.toLowerCase() === "custom-code";
          const customRenderer = isCustomCode ? CUSTOM_SECTION_RENDERERS[typed.id] : undefined;
          const heroStyle: React.CSSProperties | undefined =
            idx === 0 && !isCustomCode
              ? {{
                  opacity: heroTheatreState.opacity,
                  transform: `translate3d(0, ${{heroTheatreState.y}}px, 0) scale(${{heroTheatreState.scale}})`,
                }}
              : undefined;
          return (
            <section
              key={{typed.id}}
              id={{typed.id}}
              data-archetype={{typed.archetype}}
              data-theatre-sheet={{idx === 0 && !isCustomCode ? theatreTimelineConfig.sheetName : undefined}}
              style={{heroStyle}}
              data-reveal
            >
              {{isCustomCode ? (
                customRenderer ? (
                  customRenderer()
                ) : typed.custom_html ? (
                  <div dangerouslySetInnerHTML={{{{ __html: typed.custom_html }}}} />
                ) : (
                  <>
                    {{typed.eyebrow ? (
                      <p className="eyebrow">
                        <LucideIcon name="sparkles" size={{14}} />
                        <span>{{typed.eyebrow}}</span>
                      </p>
                    ) : null}}
                    {{typed.headline ? (
                      <h2 data-kinetic-text aria-label={{typed.headline}}>
                        {{typed.headline}}
                      </h2>
                    ) : null}}
                    {{typed.subheadline ? <p>{{typed.subheadline}}</p> : null}}
                  </>
                )
              ) : (
                <>
                  {{typed.eyebrow ? (
                    <p className="eyebrow">
                      <LucideIcon name="sparkles" size={{14}} />
                      <span>{{typed.eyebrow}}</span>
                    </p>
                  ) : null}}
                  {{idx === 0 ? (
                    <h1 data-kinetic-text aria-label={{typed.headline ?? ""}}>
                      {{typed.headline ?? ""}}
                    </h1>
                  ) : (
                    <h2 data-kinetic-text aria-label={{typed.headline ?? ""}}>
                      {{typed.headline ?? ""}}
                    </h2>
                  )}}
                  {{typed.subheadline ? <p>{{typed.subheadline}}</p> : null}}
                  {{typed.cta?.label && typed.cta?.href ? (
                    <a className="cta-btn" href={{typed.cta.href}}>
                      <span>{{typed.cta.label}}</span>
                      <LucideIcon name="arrow-up-right" size={{16}} />
                    </a>
                  ) : null}}
                  {{idx === 0 ? <LazyHero3DStage /> : null}}
                </>
              )}}
            </section>
          );
        }})}}
      </main>
    </div>
  );
}}

export default SiteApp;
export const PROJECT_TITLE = {project_name};
"""


def build_site(
    manifest_path_or_dict: str | Path | dict[str, Any],
    out_dir: str | Path,
    root: Path | str | None = None,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate site.manifest.json, apply a curated design preset, and compile the web bundle."""
    manifest, source_path = _load_manifest_input(manifest_path_or_dict, root=root)
    validation = validate_site_manifest(manifest, root=root)
    if not validation["ok"]:
        return {
            "ok": False,
            "code": "INVALID_MANIFEST",
            "errors": validation["errors"],
            "files": [],
        }

    preset_id = str(manifest["design_preset"])
    preset = load_design_preset(preset_id, root=root)
    smooth_scroll = _smooth_scroll_enabled(manifest)

    target_dir = _resolve_output_or_input(out_dir, root=root)
    files_content = {
        "index.html": _render_html(manifest, preset),
        "styles.css": _render_css(
            preset, smooth_scroll, custom_css=str(manifest.get("custom_css") or "")
        ),
        "app.js": _render_js(manifest, preset, smooth_scroll),
        "SiteApp.tsx": _render_tsx(manifest, preset, smooth_scroll),
    }

    written_paths: list[str] = []
    if not dry_run:
        target_dir.mkdir(parents=True, exist_ok=True)
    for name, content in files_content.items():
        dest = _resolve_output_or_input(target_dir / name, root=root)
        if not dry_run:
            dest.write_text(content, encoding="utf-8")
        written_paths.append(str(dest))

    return {
        "ok": True,
        "project_name": manifest["project_name"],
        "design_preset": preset_id,
        "motion_engine": manifest["motion_engine"],
        "smooth_scroll": smooth_scroll,
        "hero_3d_enabled": bool(manifest["hero_3d"].get("enabled")),
        "source_manifest": str(source_path) if source_path else None,
        "out_dir": str(target_dir),
        "files": written_paths,
        "dry_run": dry_run,
        "rendered": files_content if dry_run else None,
        "errors": [],
    }


def build_web(
    spec: str | Path | dict[str, Any] | None = None,
    out_dir: str | Path = ".",
    dry_run: bool = False,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """CLI entrypoint wrapper delegating `brickai web-build` to `build_site`."""
    manifest_target: str | Path | dict[str, Any] = spec if spec is not None else "site.manifest.json"
    return build_site(manifest_target, out_dir=out_dir, root=root, dry_run=dry_run)


_TOKEN_CSS_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_TOKEN_MEDIA_WRAP_RE = re.compile(r"@media\b[^{]*\{", re.IGNORECASE)
_TOKEN_CUSTOM_PROP_RE = re.compile(r"(?:^|[;{\s])(--[A-Za-z0-9_-]+)\s*:\s*([^;{}]+)")
_TOKEN_VAR_REF_RE = re.compile(r"var\(\s*(--[A-Za-z0-9_-]+)\s*(?:,\s*([^)]+?))?\s*\)")
_TOKEN_HEX_RE = re.compile(r"(?<![0-9a-fA-F])#([0-9a-fA-F]{3,8})\b")
_TOKEN_RGB_RE = re.compile(
    r"rgba?\(\s*([0-9]{1,3})\s*[,\s]\s*([0-9]{1,3})\s*[,\s]\s*([0-9]{1,3})"
    r"(?:\s*[,/]\s*([0-9.]+%?))?\s*\)",
    re.IGNORECASE,
)
_TOKEN_FONT_FAMILY_RE = re.compile(r"(?<![a-z0-9-])font-family\s*:\s*([^;{}]+)", re.IGNORECASE)
_TOKEN_RADIUS_RE = re.compile(r"(?<![a-z0-9-])border-radius\s*:\s*([^;{}]+)", re.IGNORECASE)
_TOKEN_RULE_BLOCK_RE = re.compile(r"([^{}]+)\{([^{}]+)\}")

_DEFAULT_FLUID_SCALE: dict[str, str] = {
    "--text-display": "clamp(2.5rem, 5.2vw, 5rem)",
    "--text-h1": "clamp(2.125rem, 4.2vw, 3.85rem)",
    "--text-h2": "clamp(1.625rem, 2.8vw, 2.6rem)",
    "--text-h3": "clamp(1.1875rem, 1.5vw, 1.5rem)",
    "--text-body": "clamp(1rem, 0.35vw + 0.92rem, 1.125rem)",
    "--text-sm": "clamp(0.8125rem, 0.2vw + 0.78rem, 0.9rem)",
}

_SEMANTIC_TOKEN_PREFIXES: tuple[str, ...] = (
    "--bg",
    "--surface",
    "--fg",
    "--muted",
    "--accent",
    "--border",
    "--font-",
    "--radius",
    "--ease",
    "--duration-",
    "--text-",
)

_CANONICAL_VAR_ALIASES: dict[str, tuple[str, ...]] = {
    "--bg": ("--bg", "--background", "--bg-color", "--color-bg", "--page-bg"),
    "--surface": (
        "--surface",
        "--surface-alt",
        "--card-bg",
        "--surface-color",
        "--panel-bg",
        "--bg-surface",
    ),
    "--fg": ("--fg", "--foreground", "--text", "--text-color", "--ink", "--color-fg", "--color-text"),
    "--muted": ("--muted", "--text-muted", "--muted-foreground", "--secondary-text"),
    "--accent": ("--accent", "--primary", "--brand", "--accent-color", "--color-primary", "--color-accent"),
    "--font-display": ("--font-display", "--font-heading", "--font-headings", "--display-font"),
    "--font-body": ("--font-body", "--font-sans", "--sans", "--body-font", "--font-primary"),
    "--font-mono": ("--font-mono", "--mono", "--font-mono-stack", "--font-code"),
    "--radius": ("--radius", "--border-radius", "--radius-md", "--card-radius"),
    "--ease-motion": ("--ease-motion", "--ease", "--easing", "--transition-timing"),
}


class _TokenHTMLParser(HTMLParser):
    """Collect inline styles, <style> blocks, and linked stylesheet hrefs."""

    def __init__(self) -> None:
        super().__init__()
        self.in_style = False
        self.style_blocks: list[str] = []
        self.inline_styles: list[str] = []
        self.stylesheet_hrefs: list[str] = []
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t == "style":
            self.in_style = True
            self._buf = []
        elif t == "link":
            rel = attr_map.get("rel", "").lower()
            href = attr_map.get("href", "").strip()
            if "stylesheet" in rel and href:
                self.stylesheet_hrefs.append(href)
        inline = attr_map.get("style", "").strip()
        if inline:
            self.inline_styles.append(inline)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "style" and self.in_style:
            self.in_style = False
            self.style_blocks.append("".join(self._buf))
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self.in_style:
            self._buf.append(data)


def _normalize_hex(raw_hex: str) -> str | None:
    digits = raw_hex.strip().lstrip("#").lower()
    if len(digits) == 3:
        return "#" + "".join(ch * 2 for ch in digits)
    if len(digits) == 4:
        if digits[3] == "0":
            return None
        return "#" + "".join(ch * 2 for ch in digits[:3])
    if len(digits) == 6:
        return "#" + digits
    if len(digits) == 8:
        if digits[6:8] == "00":
            return None
        return "#" + digits[:6]
    return None


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    norm = _normalize_hex(hex_color) or "#000000"
    return int(norm[1:3], 16), int(norm[3:5], 16), int(norm[5:7], 16)


def _relative_luminance(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    channels = []
    for c in (r, g, b):
        s = c / 255.0
        channels.append(s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def _color_saturation(hex_color: str) -> float:
    r, g, b = _hex_to_rgb(hex_color)
    mx = max(r, g, b)
    mn = min(r, g, b)
    return 0.0 if mx == 0 else (mx - mn) / mx


def _contrast_ratio(hex_a: str, hex_b: str) -> float:
    la = _relative_luminance(hex_a)
    lb = _relative_luminance(hex_b)
    bright, dark = (la, lb) if la >= lb else (lb, la)
    return (bright + 0.05) / (dark + 0.05)


def _extract_colors_from_text(text: str) -> list[str]:
    colors: list[str] = []
    for m in _TOKEN_HEX_RE.finditer(text):
        norm = _normalize_hex(m.group(1))
        if norm is not None:
            colors.append(norm)
    for m in _TOKEN_RGB_RE.finditer(text):
        alpha_raw = m.group(4)
        if alpha_raw is not None:
            alpha = float(alpha_raw[:-1]) / 100.0 if alpha_raw.endswith("%") else float(alpha_raw)
            if alpha <= 0.2:
                continue
        r, g, b = (min(255, int(m.group(i))) for i in (1, 2, 3))
        colors.append(f"#{r:02x}{g:02x}{b:02x}")
    return colors


def _resolve_var_expr(value: str, raw_vars: dict[str, str], depth: int = 0) -> str:
    if depth >= 4 or "var(" not in value:
        return value.strip()

    def _sub(match: re.Match[str]) -> str:
        ref = match.group(1).lower()
        fallback = (match.group(2) or "").strip()
        target = raw_vars.get(ref)
        if target:
            return _resolve_var_expr(target, raw_vars, depth + 1)
        return fallback if fallback else match.group(0)

    return _TOKEN_VAR_REF_RE.sub(_sub, value).strip()


def _collect_css_vars(css_text: str) -> dict[str, str]:
    raw_vars: dict[str, str] = {}
    for match in _TOKEN_CUSTOM_PROP_RE.finditer(css_text):
        prop = match.group(1).strip().lower()
        val = re.sub(r"\s+", " ", match.group(2).strip())
        if not val or prop.startswith("--tw-"):
            continue
        if prop not in raw_vars or ("var(" in raw_vars[prop] and "var(" not in val):
            raw_vars[prop] = val
    return {
        prop: _resolve_var_expr(val, raw_vars)
        for prop, val in raw_vars.items()
    }


def _extract_decl_value(block: str, prop_names: tuple[str, ...]) -> str | None:
    for prop in prop_names:
        pattern = re.compile(rf"(?:^|;)\s*{re.escape(prop)}\s*:\s*([^;]+)", re.IGNORECASE)
        m = pattern.search(block)
        if m:
            return re.sub(r"\s+", " ", m.group(1).strip())
    return None


def _analyze_css_surfaces(css_chunks: list[str], inline_styles: list[str]) -> dict[str, Any]:
    cleaned_chunks = [_TOKEN_CSS_COMMENT_RE.sub(" ", chunk) for chunk in css_chunks]
    cleaned_inline = [_TOKEN_CSS_COMMENT_RE.sub(" ", st) for st in inline_styles]
    all_css = "\n".join(cleaned_chunks + cleaned_inline)
    raw_vars = _collect_css_vars(all_css)

    contextual: dict[str, str] = {}
    unwrapped = _TOKEN_MEDIA_WRAP_RE.sub("", "\n".join(cleaned_chunks))
    for sel_raw, body in _TOKEN_RULE_BLOCK_RE.findall(unwrapped):
        sel = sel_raw.strip().lower()
        if not sel or sel.startswith("@"):
            continue
        if re.search(r"(?:^|,)\s*(?:html|body)\b", sel):
            if "bg" not in contextual:
                bg_decl = _extract_decl_value(body, ("background-color", "background"))
                if bg_decl and "gradient(" not in bg_decl.lower():
                    cols = _extract_colors_from_text(bg_decl)
                    if cols:
                        contextual["bg"] = cols[0]
            if "fg" not in contextual:
                fg_decl = _extract_decl_value(body, ("color",))
                if fg_decl:
                    cols = _extract_colors_from_text(fg_decl)
                    if cols:
                        contextual["fg"] = cols[0]
            if "font_body" not in contextual:
                ff = _extract_decl_value(body, ("font-family",))
                if ff and ff.lower() not in ("inherit", "initial", "unset") and "var(" not in ff:
                    contextual["font_body"] = ff

        if "surface" not in contextual and re.search(
            r"(?:\.card\b|\.surface\b|\.panel\b|\barticle\b)", sel
        ):
            surf_decl = _extract_decl_value(body, ("background-color", "background"))
            if surf_decl and "gradient(" not in surf_decl.lower():
                cols = _extract_colors_from_text(surf_decl)
                if cols:
                    contextual["surface"] = cols[0]

        if "font_display" not in contextual and re.search(
            r"(?:^|,|\s)(?:h1|h2|h3|\.hero-title\b|\.display\b|\.title\b)", sel
        ):
            ff = _extract_decl_value(body, ("font-family",))
            if ff and ff.lower() not in ("inherit", "initial", "unset") and "var(" not in ff:
                contextual["font_display"] = ff

        if "accent" not in contextual and re.search(
            r"(?:^|,|\s)(?:a|button|\.btn\b|\.cta\b|\.cta-btn\b|\.accent\b|\.primary\b)", sel
        ):
            for prop in ("background-color", "background", "color", "border-color"):
                decl = _extract_decl_value(body, (prop,))
                if decl:
                    cols = [c for c in _extract_colors_from_text(decl) if _color_saturation(c) >= 0.2]
                    if cols:
                        contextual["accent"] = cols[0]
                        break

        if "muted" not in contextual and re.search(
            r"(?:\.muted\b|\.lead\b|\.subtitle\b|\bsmall\b|\bfooter\b)", sel
        ):
            m_decl = _extract_decl_value(body, ("color",))
            if m_decl:
                cols = _extract_colors_from_text(m_decl)
                if cols:
                    contextual["muted"] = cols[0]

    color_counts: Counter[str] = Counter(_extract_colors_from_text(all_css))
    font_counts: Counter[str] = Counter()
    for match in _TOKEN_FONT_FAMILY_RE.finditer(all_css):
        ff = re.sub(r"\s+", " ", match.group(1).strip())
        if ff and ff.lower() not in ("inherit", "initial", "unset") and "var(" not in ff:
            font_counts[ff] += 1

    radius_counts: Counter[str] = Counter()
    for match in _TOKEN_RADIUS_RE.finditer(all_css):
        rad = re.sub(r"\s+", " ", match.group(1).strip())
        if rad and rad.lower() not in ("inherit", "initial", "unset") and "var(" not in rad:
            radius_counts[rad] += 1

    return {
        "raw_vars": raw_vars,
        "contextual": contextual,
        "color_counts": color_counts,
        "font_counts": font_counts,
        "radius_counts": radius_counts,
    }


def _synthesize_design_tokens(analysis: dict[str, Any]) -> tuple[dict[str, str], str]:
    raw_vars: dict[str, str] = analysis["raw_vars"]
    contextual: dict[str, str] = analysis["contextual"]
    color_counts: Counter[str] = analysis["color_counts"]
    font_counts: Counter[str] = analysis["font_counts"]
    radius_counts: Counter[str] = analysis["radius_counts"]

    tokens: dict[str, str] = {}
    for canonical, aliases in _CANONICAL_VAR_ALIASES.items():
        for alias in aliases:
            val = raw_vars.get(alias)
            if val and not val.startswith("var("):
                tokens[canonical] = val
                break

    for var_name, var_val in raw_vars.items():
        if var_name.startswith(_SEMANTIC_TOKEN_PREFIXES) and var_name not in tokens:
            if not var_val.startswith("var("):
                tokens[var_name] = var_val

    ranked_colors = [color for color, _ in color_counts.most_common()]
    neutral_colors = [c for c in ranked_colors if _color_saturation(c) < 0.25]
    chromatic_colors = [c for c in ranked_colors if _color_saturation(c) >= 0.25]

    if "--bg" not in tokens:
        if "bg" in contextual:
            tokens["--bg"] = contextual["bg"]
        elif neutral_colors:
            tokens["--bg"] = neutral_colors[0]
        elif ranked_colors:
            tokens["--bg"] = ranked_colors[0]
        else:
            tokens["--bg"] = "#f7f6f2"

    bg_norm = _normalize_hex(tokens["--bg"])
    is_dark = _relative_luminance(bg_norm) < 0.45 if bg_norm else False
    bg_ref = bg_norm or ("#0b0d12" if is_dark else "#f7f6f2")

    if "--fg" not in tokens:
        if "fg" in contextual:
            tokens["--fg"] = contextual["fg"]
        else:
            candidates = [c for c in neutral_colors if c != bg_ref] or [c for c in ranked_colors if c != bg_ref]
            if candidates:
                tokens["--fg"] = max(candidates, key=lambda c: _contrast_ratio(bg_ref, c))
            else:
                tokens["--fg"] = "#f1f5f9" if is_dark else "#111214"

    fg_ref = _normalize_hex(tokens["--fg"]) or ("#f1f5f9" if is_dark else "#111214")

    if "--surface" not in tokens:
        if "surface" in contextual:
            tokens["--surface"] = contextual["surface"]
        else:
            surf_pool = [c for c in neutral_colors if c not in (bg_ref, fg_ref)]
            if surf_pool:
                bg_lum = _relative_luminance(bg_ref)
                tokens["--surface"] = min(surf_pool, key=lambda c: abs(_relative_luminance(c) - bg_lum))
            else:
                tokens["--surface"] = "#141821" if is_dark else "#ffffff"

    surf_ref = _normalize_hex(tokens["--surface"]) or tokens["--surface"]

    if "--muted" not in tokens:
        if "muted" in contextual:
            tokens["--muted"] = contextual["muted"]
        else:
            muted_pool = [c for c in neutral_colors if c not in (bg_ref, fg_ref, surf_ref)]
            if muted_pool:
                tokens["--muted"] = muted_pool[0]
            else:
                tokens["--muted"] = "#94a3b8" if is_dark else "#52555c"

    if "--accent" not in tokens:
        if "accent" in contextual:
            tokens["--accent"] = contextual["accent"]
        else:
            accent_pool = [
                c for c in chromatic_colors if c not in (bg_ref, fg_ref, surf_ref, tokens["--muted"])
            ]
            if accent_pool:
                tokens["--accent"] = accent_pool[0]
            else:
                tokens["--accent"] = "#38bdf8" if is_dark else "#c8321b"

    ranked_fonts = [font for font, _ in font_counts.most_common()]
    mono_keywords = ("mono", "courier", "consolas", "menlo", "jetbrains", "fira code")
    non_mono_fonts = [f for f in ranked_fonts if not any(kw in f.lower() for kw in mono_keywords)]
    mono_fonts = [f for f in ranked_fonts if any(kw in f.lower() for kw in mono_keywords)]

    if "--font-body" not in tokens:
        if "font_body" in contextual:
            tokens["--font-body"] = contextual["font_body"]
        elif non_mono_fonts:
            tokens["--font-body"] = non_mono_fonts[0]
        else:
            tokens["--font-body"] = '"Inter", "Helvetica Neue", system-ui, sans-serif'

    if "--font-display" not in tokens:
        if "font_display" in contextual:
            tokens["--font-display"] = contextual["font_display"]
        elif len(non_mono_fonts) > 1 and non_mono_fonts[1] != tokens["--font-body"]:
            tokens["--font-display"] = non_mono_fonts[1]
        elif non_mono_fonts:
            tokens["--font-display"] = non_mono_fonts[0]
        else:
            tokens["--font-display"] = tokens["--font-body"]

    if "--font-mono" not in tokens and mono_fonts:
        tokens["--font-mono"] = mono_fonts[0]

    if "--radius" not in tokens:
        if radius_counts:
            tokens["--radius"] = radius_counts.most_common(1)[0][0]
        else:
            tokens["--radius"] = "6px"

    if "--ease-motion" not in tokens:
        tokens["--ease-motion"] = "cubic-bezier(0.22, 1, 0.36, 1)"

    if not any("clamp(" in str(val) for val in tokens.values()):
        for key, val in _DEFAULT_FLUID_SCALE.items():
            tokens.setdefault(key, val)

    theme = "dark" if is_dark else "light"
    return tokens, theme


def _resolve_bounded_path(
    target: Path | str,
    root: Path | str | None,
) -> tuple[Path, Path]:
    raw_path = Path(target)
    if root is not None:
        return resolve_within_root(raw_path, root)
    if raw_path.is_absolute():
        resolved = raw_path.resolve()
        return resolved, (resolved if resolved.is_dir() else resolved.parent)
    cwd = Path.cwd().resolve()
    repo = repo_root().resolve()
    base = cwd if cwd != repo else repo
    return resolve_within_root(raw_path, base)


def _load_source_stylesheets(
    source: str | Path,
    root: Path | str | None = None,
) -> tuple[list[str], list[str], str]:
    if not isinstance(source, (str, Path)):
        raise ValueError("source must be a URL, file path, or directory.")
    raw_source = str(source).strip()
    if not raw_source:
        raise ValueError("source must be non-empty.")

    lower = raw_source.lower()
    if isinstance(source, str) and lower.startswith(("http://", "https://")):
        validated_url = validate_url(raw_source, mode="gated-network")
        req = urllib.request.Request(
            validated_url,
            headers={"User-Agent": "BrickAITools-WebStudio/2.0"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            final_url = resp.geturl() if hasattr(resp, "geturl") else None
            if isinstance(final_url, str) and "://" in final_url:
                validate_url(final_url, mode="gated-network")
            raw_bytes = resp.read()
            headers = getattr(resp, "headers", None)
            content_type = (
                str(headers.get("Content-Type") or "").lower()
                if headers is not None and hasattr(headers, "get")
                else ""
            )
        decoded = raw_bytes[:2_000_000].decode("utf-8", errors="replace")
        if "text/css" in content_type or urlsplit(validated_url).path.lower().endswith(".css"):
            return [decoded], [], validated_url
        parser = _TokenHTMLParser()
        parser.feed(decoded)
        return list(parser.style_blocks), list(parser.inline_styles), validated_url

    if isinstance(source, str) and re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw_source):
        validate_url(raw_source, mode="gated-network")

    resolved, workspace_root = _resolve_bounded_path(Path(raw_source), root)
    if not resolved.exists():
        raise FileNotFoundError(f"Design token source not found: {resolved}")

    if resolved.is_file() and resolved.suffix.lower() == ".css":
        return [resolved.read_text(encoding="utf-8")], [], str(resolved)

    site_root = resolved if resolved.is_dir() else resolved.parent
    css_chunks: list[str] = []
    inline_styles: list[str] = []

    if resolved.is_dir():
        index_html = resolved / "index.html"
        html_files = (
            [index_html]
            if index_html.is_file()
            else sorted(p for p in resolved.glob("*.html") if p.is_file())
        )
        if not html_files:
            css_files = sorted(p for p in resolved.glob("*.css") if p.is_file())
            if not css_files:
                raise FileNotFoundError(f"No .html or .css files found in directory: {resolved}")
            return [p.read_text(encoding="utf-8") for p in css_files], [], str(resolved)
    else:
        html_files = [resolved]

    seen_css: set[Path] = set()
    for html_file in html_files:
        parser = _TokenHTMLParser()
        parser.feed(html_file.read_text(encoding="utf-8"))
        css_chunks.extend(parser.style_blocks)
        inline_styles.extend(parser.inline_styles)
        for href in parser.stylesheet_hrefs:
            href_lower = href.lower()
            if href_lower.startswith(("http://", "https://", "data:", "blob:", "//")):
                continue
            clean_href = href.split("?", 1)[0].split("#", 1)[0].strip()
            if not clean_href:
                continue
            candidate = (
                (site_root / clean_href.lstrip("/"))
                if clean_href.startswith("/")
                else (html_file.parent / clean_href)
            )
            css_path, _ = resolve_within_root(candidate, workspace_root)
            if css_path.is_file() and css_path not in seen_css:
                seen_css.add(css_path)
                css_chunks.append(css_path.read_text(encoding="utf-8"))

    if resolved.is_dir() and not seen_css:
        for css_file in sorted(p for p in resolved.glob("*.css") if p.is_file()):
            resolved_css, _ = resolve_within_root(css_file, workspace_root)
            if resolved_css not in seen_css:
                seen_css.add(resolved_css)
                css_chunks.append(resolved_css.read_text(encoding="utf-8"))

    return css_chunks, inline_styles, str(resolved)


def extract_design_tokens(
    source: str | Path,
    name: str = "custom-extracted",
    out_dir: str | Path | None = None,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Extract a design preset token map from a URL (SSRF-guarded) or local HTML/CSS directory."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Preset name must be a non-empty string.")
    clean_name = name.strip()
    if "/" in clean_name or "\\" in clean_name or "\x00" in clean_name or clean_name in (".", ".."):
        raise ValueError(f"Invalid preset name {name!r}; path separators are not allowed.")

    css_chunks, inline_styles, source_label = _load_source_stylesheets(source, root=root)
    analysis = _analyze_css_surfaces(css_chunks, inline_styles)
    tokens, theme = _synthesize_design_tokens(analysis)

    preset_id = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-") or "custom-extracted"
    result: dict[str, Any] = {
        "ok": True,
        "id": preset_id,
        "name": clean_name,
        "theme": theme,
        "source": source_label,
        "tokens": tokens,
        "scene_3d": {
            "bg_hex": tokens["--surface"],
            "accent_hex": tokens["--accent"],
            "wireframe_hex": tokens["--muted"],
        },
    }

    if out_dir is not None:
        target_dir, _ = _resolve_bounded_path(out_dir, root)
        out_file, _ = resolve_within_root(f"{clean_name}.json", target_dir)
        if root is not None:
            out_file, _ = resolve_within_root(out_file, root)
        target_dir.mkdir(parents=True, exist_ok=True)
        out_file.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        result["out_path"] = str(out_file)

    return result
