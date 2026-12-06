"""End-to-end turnkey project launcher (`launch_project`)."""

from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
from typing import Any

try:
    from brickai.core import policy_guard
    from brickai.core.ingest import DEFAULT_MAX_CHARS, ingest_source
    from brickai.core.paths import resolve_within_root
    from brickai.core.starter import STARTER_TEMPLATES, create_project
    from brickai.studios.deck_builder import (
        build_deck,
        export_deck,
        validate_deck_manifest,
        verify_deck,
    )
    from brickai.studios.video_builder import (
        build_video,
        validate_video_manifest,
        verify_video,
    )
    from brickai.studios.web_auditor import detect_ai_slop
    from brickai.studios.web_builder import build_site, validate_site_manifest
except ModuleNotFoundError:  # direct script execution fallback
    import policy_guard  # type: ignore[import-not-found, no-redef]
    from ingest import DEFAULT_MAX_CHARS, ingest_source  # type: ignore[import-not-found, no-redef]
    from paths import resolve_within_root  # type: ignore[import-not-found, no-redef]
    from starter import STARTER_TEMPLATES, create_project  # type: ignore[import-not-found, no-redef]
    from brickai.studios.deck_builder import (  # type: ignore[no-redef]
        build_deck,
        export_deck,
        validate_deck_manifest,
        verify_deck,
    )
    from brickai.studios.video_builder import (  # type: ignore[no-redef]
        build_video,
        validate_video_manifest,
        verify_video,
    )
    from brickai.studios.web_auditor import detect_ai_slop  # type: ignore[no-redef]
    from brickai.studios.web_builder import build_site, validate_site_manifest  # type: ignore[no-redef]

APP_STARTER_TEMPLATE = (
    "fullstack-nextjs" if "fullstack-nextjs" in STARTER_TEMPLATES else "saas-fullstack"
)

_SCHEME_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_HEADING_RE = re.compile(r"^#{1,6}\s+(.+?)\s*$")
_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.+?)\s*$")
_TAGLINE_PREFIX_RE = re.compile(
    r"^(?:tagline|subtitle|summary|overview)\s*:\s*(.+)$",
    re.IGNORECASE,
)
_INLINE_SPLIT_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9 ._-]{1,44}?)\s*(?:—|--|:)\s+(.+)$")
_GENERIC_TITLES = frozenset(
    {
        "brief",
        "readme",
        "prompt",
        "spec",
        "notes",
        "input",
        "inline-text",
        "index",
        "document",
        "project",
        "untitled",
    }
)
_GENERIC_DIRS = frozenset({"out", "output", "launch", "dist", "build", "tmp", "temp", "project"})
_GENERIC_HEADINGS = frozenset(
    {
        "features",
        "key features",
        "core features",
        "capabilities",
        "overview",
        "summary",
        "introduction",
        "requirements",
        "goals",
        "architecture",
        "tech stack",
    }
)


def _slugify(value: str, fallback: str = "brickai-project") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or fallback


def _strip_markdown(text: str) -> str:
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", text)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
    cleaned = re.sub(r"`([^`]+)`", r"\1", cleaned)
    cleaned = re.sub(r"[*_~]{1,3}", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def _trim_words(text: str, max_words: int) -> str:
    words = re.findall(r"\S+", text.strip())
    if len(words) <= max_words:
        return " ".join(words)
    return " ".join(words[:max_words]).rstrip(",;:") + "..."


def _truncate_chars(text: str, max_chars: int) -> str:
    clean = re.sub(r"\s+", " ", text).strip()
    if len(clean) <= max_chars:
        return clean
    clipped = clean[: max_chars - 3].rsplit(" ", 1)[0].rstrip(",;:")
    return (clipped or clean[: max_chars - 3]) + "..."


def _resolve_out_dir(out_dir: str | Path, root: Path | str | None) -> tuple[Path, Path]:
    if not isinstance(out_dir, (str, Path)) or not str(out_dir).strip():
        raise ValueError("out_dir must be a non-empty path.")

    if root is not None:
        workspace_root = Path(root).resolve()
        raw = Path(out_dir)
        candidate = raw if raw.is_absolute() else workspace_root / raw
        if candidate.is_symlink():
            raise ValueError(f"Refusing to write to symlinked directory: {candidate}")
        out_path, workspace_root = resolve_within_root(out_dir, workspace_root)
    else:
        raw = Path(out_dir)
        if raw.is_symlink():
            raise ValueError(f"Refusing to write to symlinked directory: {raw}")
        out_path = raw.resolve() if raw.is_absolute() else (Path.cwd().resolve() / raw).resolve()
        workspace_root = out_path

    if out_path.exists() and not out_path.is_dir():
        raise ValueError(f"out_dir exists and is not a directory: {out_path}")
    return out_path, workspace_root


def _assert_safe_dir_tree(target_dir: Path, stop_at: Path) -> None:
    current = target_dir
    while True:
        if current.is_symlink():
            raise ValueError(f"Refusing to write through symlinked path: {current}")
        if current == stop_at or current == current.parent:
            break
        current = current.parent
    if target_dir.exists() and not target_dir.is_dir():
        raise ValueError(f"Expected directory path, found file: {target_dir}")


def _assert_safe_file_target(file_path: Path, stop_at: Path) -> None:
    _assert_safe_dir_tree(file_path.parent, stop_at)
    if file_path.is_symlink() or (file_path.exists() and not file_path.is_file()):
        raise ValueError(f"Refusing to overwrite non-regular file: {file_path}")


def _extract_first_heading(markdown: str) -> str:
    for line in markdown.splitlines():
        match = _HEADING_RE.match(line.strip())
        if match:
            return _strip_markdown(match.group(1))
    return ""


def _ingest_brief(source: str | Path, root: Path | str | None) -> dict[str, Any]:
    if not isinstance(source, (str, Path)):
        raise ValueError("source must be a non-empty string, file path, or URL.")

    raw_source = str(source).strip()
    if not raw_source:
        raise ValueError("source must be non-empty.")

    if isinstance(source, str) and (
        raw_source.lower().startswith(("http://", "https://")) or _SCHEME_RE.match(raw_source)
    ):
        return ingest_source(raw_source, root=root)

    if isinstance(source, Path):
        if root is not None:
            return ingest_source(source, root=Path(root).resolve())
        resolved_path = source.expanduser().resolve()
        return ingest_source(resolved_path, root=resolved_path.parent)

    # Single-line compact string might be a local file path inside root (or cwd).
    if "\n" not in raw_source and "\r" not in raw_source and len(raw_source) <= 512:
        raw_path = Path(raw_source)
        if root is not None:
            workspace_root = Path(root).resolve()
            if raw_path.is_absolute() or ".." in raw_path.parts:
                resolved_candidate, _ = resolve_within_root(raw_source, workspace_root)
            else:
                resolved_candidate = (workspace_root / raw_path).resolve()
            if resolved_candidate.is_relative_to(workspace_root) and resolved_candidate.is_file():
                return ingest_source(resolved_candidate, root=workspace_root)
        else:
            candidate = raw_path.expanduser()
            resolved_candidate = (
                candidate.resolve()
                if candidate.is_absolute()
                else (Path.cwd().resolve() / candidate).resolve()
            )
            if resolved_candidate.is_file():
                return ingest_source(resolved_candidate, root=resolved_candidate.parent)

    # Plain-text brief fallback: redact secrets and bound size cleanly without failing.
    clean_md = policy_guard.redact_secrets(raw_source).strip()
    truncated = len(clean_md) > DEFAULT_MAX_CHARS
    if truncated:
        clean_md = clean_md[:DEFAULT_MAX_CHARS]
    clean_title = policy_guard.redact_secrets(_extract_first_heading(clean_md))
    return {
        "ok": True,
        "source": "inline-text",
        "backend": "inline-text",
        "title": clean_title,
        "markdown": clean_md,
        "chars": len(clean_md),
        "truncated": truncated,
        "out_path": None,
    }


def _split_feature_text(raw_item: str) -> dict[str, str]:
    cleaned = _strip_markdown(raw_item)
    for sep in (" — ", " -- ", ": ", " - "):
        if sep in cleaned:
            head, tail = cleaned.split(sep, 1)
            head_clean = head.strip(" .:")
            tail_clean = tail.strip()
            if 2 <= len(head_clean) <= 56 and tail_clean:
                return {
                    "title": _trim_words(head_clean, 6),
                    "description": _truncate_chars(tail_clean, 140),
                }
    title = _trim_words(cleaned, 4).rstrip(".")
    return {
        "title": title or "Core Capability",
        "description": _truncate_chars(cleaned, 140),
    }


def _parse_brief(
    ingested: dict[str, Any],
    *,
    explicit_name: str | None,
    out_dir_name: str,
) -> dict[str, Any]:
    markdown = str(ingested.get("markdown") or "").strip()
    ingested_title = _strip_markdown(str(ingested.get("title") or ""))
    lines = markdown.splitlines()

    headings: list[tuple[int, str]] = []
    bullets: list[str] = []
    prose_lines: list[str] = []
    explicit_tagline = ""
    inline_name = ""
    inline_tagline = ""
    in_fence = False

    for raw_line in lines:
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence or not stripped:
            continue

        h_match = _HEADING_RE.match(stripped)
        if h_match:
            level = len(stripped.split(" ", 1)[0])
            headings.append((level, _strip_markdown(h_match.group(1))))
            continue

        b_match = _BULLET_RE.match(stripped)
        if b_match:
            bullets.append(b_match.group(1).strip())
            continue

        if stripped.startswith(">"):
            quote_text = _strip_markdown(stripped.lstrip(">").strip())
            if quote_text and not explicit_tagline:
                explicit_tagline = quote_text
            continue

        t_match = _TAGLINE_PREFIX_RE.match(_strip_markdown(stripped))
        if t_match and not explicit_tagline:
            explicit_tagline = t_match.group(1).strip()
            continue

        clean_line = _strip_markdown(stripped)
        if not prose_lines and not inline_name:
            split_match = _INLINE_SPLIT_RE.match(clean_line)
            if split_match and len(split_match.group(1).split()) <= 5:
                inline_name = split_match.group(1).strip()
                inline_tagline = split_match.group(2).strip()
                continue
        prose_lines.append(clean_line)

    if explicit_name is not None:
        if not isinstance(explicit_name, str) or not explicit_name.strip():
            raise ValueError("name must be a non-empty string when provided.")
        project_name = explicit_name.strip()
    elif headings and headings[0][1] and headings[0][1].lower() not in _GENERIC_TITLES:
        project_name = _truncate_chars(headings[0][1], 60)
    elif ingested_title and ingested_title.lower() not in _GENERIC_TITLES:
        project_name = _truncate_chars(ingested_title, 60)
    elif inline_name and inline_name.lower() not in _GENERIC_TITLES:
        project_name = inline_name
    elif out_dir_name and out_dir_name.lower() not in _GENERIC_DIRS:
        project_name = re.sub(r"[-_]+", " ", out_dir_name).strip().title()
    else:
        first_prose = prose_lines[0] if prose_lines else "BrickAI Launch Project"
        words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'-]*", first_prose)
        project_name = " ".join(words[:3]) if words else "BrickAI Launch Project"

    slug = _slugify(project_name)

    tagline_source = explicit_tagline or inline_tagline
    if not tagline_source and prose_lines:
        first_para = " ".join(prose_lines)
        first_sentence = re.split(r"(?<=[.!?])\s+", first_para, maxsplit=1)[0]
        tagline_source = first_sentence or first_para
    if not tagline_source:
        tagline_source = f"{project_name} turnkey fullstack platform and creative launch kit."
    tagline = _truncate_chars(tagline_source, 130)

    features: list[dict[str, str]] = []
    seen_titles: set[str] = set()

    def _add_feature(item: dict[str, str]) -> None:
        key = item["title"].strip().lower()
        if not key or key in seen_titles:
            return
        seen_titles.add(key)
        features.append(item)

    for bullet in bullets:
        if len(features) >= 5:
            break
        _add_feature(_split_feature_text(bullet))

    if len(features) < 3:
        for _, heading in headings[1:]:
            if len(features) >= 5:
                break
            if heading.lower() in _GENERIC_HEADINGS or heading.lower() == project_name.lower():
                continue
            _add_feature(
                {
                    "title": _trim_words(heading, 5),
                    "description": f"{heading} tailored for {project_name}.",
                }
            )

    if len(features) < 3 and prose_lines:
        sentences = re.split(r"(?<=[.!?])\s+", " ".join(prose_lines))
        for sentence in sentences:
            if len(features) >= 5:
                break
            clean_s = sentence.strip()
            if len(clean_s.split()) < 4 or clean_s == tagline_source:
                continue
            _add_feature(_split_feature_text(clean_s))

    fallback_pillars = [
        {
            "title": "Tenant-Safe Backend",
            "description": f"Typed workspace API and automated smoke tests ready for {project_name}.",
        },
        {
            "title": "Editorial Web Surface",
            "description": "High-contrast Swiss design tokens passing strict anti-AI-slop gates.",
        },
        {
            "title": "Interactive Launch Deck",
            "description": "16:9 HTML player and OpenXML-safe presentation manifest.",
        },
        {
            "title": "Storyboard & Subtitles",
            "description": "Config-driven promo video timeline, SRT captions, and preview storyboard.",
        },
    ]
    for pillar in fallback_pillars:
        if len(features) >= 3:
            break
        _add_feature(pillar)

    features = features[:5]
    summary_text = _truncate_chars(
        f"{tagline} Core capabilities: " + "; ".join(item["title"] for item in features) + ".",
        320,
    )
    return {
        "project_name": project_name,
        "slug": slug,
        "tagline": tagline,
        "features": features,
        "summary_text": summary_text,
        "source": ingested.get("source", "inline-text"),
        "backend": ingested.get("backend", "inline-text"),
        "chars": int(ingested.get("chars", len(markdown))),
        "truncated": bool(ingested.get("truncated", False)),
    }


def _select_design_preset(brief_text: str) -> str:
    lower = brief_text.lower()
    if any(token in lower for token in ("obsidian", "spatial-3d-dark", "dark mode", "dark theme")):
        return "spatial-3d-dark"
    return "editorial-swiss"


def _build_site_manifest(brief: dict[str, Any], preset_id: str) -> dict[str, Any]:
    project_name = brief["project_name"]
    tagline = brief["tagline"]
    features = brief["features"]

    return {
        "schema_version": "1.0",
        "project_name": project_name,
        "tagline": tagline,
        "description": f"{project_name} — {tagline}",
        "lang": "en",
        "design_preset": preset_id,
        "smooth_scroll": {
            "enabled": True,
            "engine": "lenis",
            "lerp": 0.1,
        },
        "motion_engine": "gsap",
        "hero_3d": {
            "enabled": True,
            "engine": "r3f",
            "scene": "architectural-grid",
            "reduced_motion_fallback": "static-wireframe-poster",
            "dpr": [1, 2],
            "lazy": True,
        },
        "navigation": [
            {"label": "Overview", "href": "#hero"},
            {"label": "Capabilities", "href": "#capabilities"},
            {"label": "Readiness", "href": "#readiness"},
            {"label": "Launch", "href": "#launch"},
        ],
        "sections": [
            {
                "id": "hero",
                "archetype": "hero",
                "eyebrow": "Turnkey Launch System",
                "headline": project_name,
                "subheadline": tagline,
                "cta": {"label": "Explore Capabilities", "href": "#capabilities"},
            },
            {
                "id": "capabilities",
                "archetype": "bento",
                "eyebrow": "Core Capabilities",
                "headline": f"Engineered for {project_name}",
                "items": [
                    {
                        "title": item["title"],
                        "description": item["description"],
                    }
                    for item in features
                ],
            },
            {
                "id": "readiness",
                "archetype": "metrics",
                "eyebrow": "Verified Surface",
                "headline": "Built to strict quality gates",
                "metrics": [
                    {
                        "label": "Capabilities Mapped",
                        "value": str(len(features)),
                        "detail": "Extracted directly from the product brief.",
                    },
                    {
                        "label": "Design System",
                        "value": preset_id,
                        "detail": "1px hairline grid with zero AI-slop defects.",
                    },
                    {
                        "label": "Deliverable Surfaces",
                        "value": "4",
                        "detail": "App starter, landing page, pitch deck, and video storyboard.",
                    },
                ],
            },
            {
                "id": "launch",
                "archetype": "cta",
                "eyebrow": "Next Step",
                "headline": f"Preview and ship {project_name} locally.",
                "subheadline": "Run brickai preview web to inspect responsive desktop and mobile viewports.",
                "cta": {"label": "Back to Top", "href": "#hero"},
            },
        ],
        "footer": {
            "note": f"{project_name} · Compiled by BrickAITools Web Studio",
            "links": [
                {"label": "Overview", "href": "#hero"},
                {"label": "Capabilities", "href": "#capabilities"},
            ],
        },
    }


def _build_deck_manifest(brief: dict[str, Any]) -> dict[str, Any]:
    project_name = brief["project_name"]
    tagline = brief["tagline"]
    features = brief["features"]

    bullets = [
        _trim_words(f"{item['title']}: {item['description']}", 10)
        for item in features[:4]
    ]
    cards = [
        {
            "title": _trim_words(item["title"], 4),
            "description": _trim_words(item["description"], 9),
        }
        for item in features[:3]
    ]

    return {
        "schema_version": "1.0",
        "title": project_name,
        "subtitle": _trim_words(tagline, 16),
        "author": f"{project_name} Team",
        "engine": "reveal",
        "theme": "default",
        "aspect_ratio": "16:9",
        "slides": [
            {
                "id": "cover",
                "layout": "cover-hero",
                "title": _trim_words(project_name, 8),
                "subtitle": _trim_words(tagline, 16),
                "notes": "Open with the core value proposition in 20 seconds.",
            },
            {
                "id": "capabilities",
                "layout": "split-40-60",
                "title": "Core Capabilities",
                "bullets": bullets,
                "notes": "Walk through the primary capabilities derived from the brief.",
            },
            {
                "id": "architecture",
                "layout": "bento-grid",
                "title": "Key Pillars",
                "cards": cards,
                "notes": "Explain how each pillar reduces manual workflow friction.",
            },
            {
                "id": "metrics",
                "layout": "big-metric-callout",
                "title": "Launch Package",
                "metrics": [
                    {"label": "Core Features", "value": str(len(features)), "delta": "brief-derived"},
                    {"label": "Studio Outputs", "value": "4", "delta": "App · Web · Deck · Video"},
                ],
                "notes": "Confirm deliverables ready for engineering and stakeholder review.",
            },
            {
                "id": "closing",
                "layout": "closing-cta",
                "title": _trim_words(f"Ship {project_name}", 6),
                "cta": {"label": "brickai preview web", "url": "#cover"},
                "notes": "Align on owner, rollout timeline, and verification checklist.",
            },
        ],
    }


def _build_video_manifest(brief: dict[str, Any], preset_id: str) -> dict[str, Any]:
    project_name = brief["project_name"]
    tagline = brief["tagline"]
    features = brief["features"]
    slug = brief["slug"]

    if preset_id == "spatial-3d-dark":
        theme = {
            "bg": "#07090f",
            "fg": "#f1f5f9",
            "accent": "#38bdf8",
            "font": "Inter",
        }
    else:
        theme = {
            "bg": "#09090b",
            "fg": "#f5f5f4",
            "accent": "#c8321b",
            "font": "Inter",
        }

    return {
        "schema_version": "2.1",
        "title": project_name,
        "subtitle": _trim_words(tagline, 12),
        "engine": "hyperframes",
        "resolution": "1920x1080",
        "fps": 30,
        "theme": theme,
        "audio": {
            "voiceover": None,
            "music": None,
            "volume": 0.35,
        },
        "scenes": [
            {
                "id": "intro",
                "archetype": "title-card",
                "duration_sec": 3.0,
                "headline": _trim_words(project_name, 7),
                "caption": _trim_words(tagline, 18),
                "visual": {
                    "badge": "Turnkey Launch",
                    "subtitle": f"{slug} · BrickAITools Studio",
                },
                "transition": "fade",
            },
            {
                "id": "workflow",
                "archetype": "diagram-flow",
                "duration_sec": 4.5,
                "headline": "Core Capabilities",
                "caption": _trim_words(
                    "Capabilities: " + ", ".join(item["title"] for item in features[:4]) + ".",
                    18,
                ),
                "visual": {
                    "nodes": [item["title"] for item in features[:4]],
                },
                "transition": "slide-left",
            },
            {
                "id": "metrics",
                "archetype": "metric-reveal",
                "duration_sec": 3.5,
                "headline": "Complete Launch Kit",
                "caption": "App starter, Swiss landing page, interactive deck, and storyboard compiled.",
                "visual": {
                    "label": "Deliverables",
                    "value": "4 Ready",
                },
                "transition": "zoom",
            },
            {
                "id": "outro",
                "archetype": "outro-cta",
                "duration_sec": 3.0,
                "headline": _trim_words(f"Launch {project_name}", 6),
                "caption": "Preview locally with BrickAITools Studio before deployment.",
                "visual": {
                    "cta": f"brickai preview {slug}/web",
                },
                "transition": "fade",
            },
        ],
    }


def _render_launch_report(
    *,
    brief: dict[str, Any],
    out_path: Path,
    dry_run: bool,
    deliverables: dict[str, dict[str, Any]],
) -> str:
    mode_label = "dry-run (planned only; no files written)" if dry_run else "executed"
    feature_lines = [
        f"- **{item['title']}**: {item['description']}" for item in brief["features"]
    ]
    rows = [
        (
            "App Starter",
            "app",
            deliverables["app"]["template"],
            deliverables["app"]["dir"],
            len(deliverables["app"]["files"]),
            deliverables["app"]["status"],
        ),
        (
            "Landing Page",
            "web",
            deliverables["web"]["design_preset"],
            deliverables["web"]["dir"],
            len(deliverables["web"]["files"]),
            deliverables["web"]["status"],
        ),
        (
            "Pitch Deck",
            "deck",
            deliverables["deck"]["engine"],
            deliverables["deck"]["dir"],
            len(deliverables["deck"]["files"]),
            deliverables["deck"]["status"],
        ),
        (
            "Promo Video",
            "video",
            f"{deliverables['video']['engine']} ({deliverables['video']['render_mode']})",
            deliverables["video"]["dir"],
            len(deliverables["video"]["files"]),
            deliverables["video"]["status"],
        ),
    ]
    table_lines = [
        "| Deliverable | Folder | Engine / Template | Files | Status |",
        "| :--- | :--- | :--- | :---: | :---: |",
    ]
    for label, folder, kind, d_path, count, status in rows:
        table_lines.append(
            f"| {label} | `{folder}/` (`{d_path}`) | `{kind}` | {count} | `{status}` |"
        )

    lines = [
        f"# Launch Report — {brief['project_name']}",
        "",
        f"- **Slug:** `{brief['slug']}`",
        f"- **Status:** `{mode_label}`",
        f"- **Output Directory:** `{out_path}`",
        f"- **Source:** `{brief['source']}` (`{brief['backend']}`)",
        f"- **Tagline:** {brief['tagline']}",
        "",
        "## Extracted Feature Pillars",
        "",
        *feature_lines,
        "",
        "## Deliverables",
        "",
        *table_lines,
        "",
        "## Next Commands",
        "",
        "```sh",
        f"cd {out_path / 'app'} && python3 -m pytest -q",
        f"brickai preview {out_path / 'web'}",
        f"brickai preview {out_path / 'deck'}",
        f"brickai preview {out_path / 'video'}",
        "```",
        "",
    ]
    return "\n".join(lines)


def launch_project(
    source: str | Path,
    out_dir: str | Path,
    *,
    name: str | None = None,
    dry_run: bool = False,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Launch a turnkey app, landing page, pitch deck, and promo video from one brief."""
    out_path, workspace_root = _resolve_out_dir(out_dir, root)
    ingested = _ingest_brief(source, root)
    brief = _parse_brief(
        ingested,
        explicit_name=name,
        out_dir_name=out_path.name,
    )

    project_name = brief["project_name"]
    slug = brief["slug"]
    preset_id = _select_design_preset(str(ingested.get("markdown") or ""))

    app_dir = out_path / "app"
    web_dir = out_path / "web"
    deck_dir = out_path / "deck"
    video_dir = out_path / "video"
    report_path = out_path / "LAUNCH_REPORT.md"

    for d_path in (app_dir, web_dir, deck_dir, video_dir):
        _assert_safe_dir_tree(d_path, workspace_root)
    _assert_safe_file_target(report_path, workspace_root)

    # Step 3: App starter scaffold
    app_res = create_project(
        APP_STARTER_TEMPLATE,
        app_dir,
        name=project_name,
        dry_run=dry_run,
        root=workspace_root,
    )
    app_deliverable: dict[str, Any] = {
        "ok": bool(app_res.get("ok")),
        "status": "planned" if dry_run else "built",
        "template": app_res.get("template", APP_STARTER_TEMPLATE),
        "profile": app_res.get("profile"),
        "dir": str(app_dir),
        "files": list(app_res.get("planned_files" if dry_run else "written_files", [])),
        "planned_files": list(app_res.get("planned_files", [])),
        "written_files": list(app_res.get("written_files", [])),
    }

    # Step 4: Web Studio Landing Page
    site_manifest = _build_site_manifest(brief, preset_id)
    site_validation = validate_site_manifest(site_manifest, root=workspace_root)
    if not site_validation["ok"]:
        raise ValueError(
            "Generated site manifest failed validation: " + "; ".join(site_validation["errors"])
        )
    site_manifest_path = web_dir / "site.manifest.json"
    _assert_safe_file_target(site_manifest_path, workspace_root)
    if not dry_run:
        web_dir.mkdir(parents=True, exist_ok=True)
        site_manifest_path.write_text(
            json.dumps(site_manifest, indent=2) + "\n",
            encoding="utf-8",
        )
    web_res = build_site(site_manifest, web_dir, root=workspace_root, dry_run=dry_run)
    if not web_res.get("ok"):
        raise ValueError(
            "Web Studio build failed: " + "; ".join(str(e) for e in web_res.get("errors", []))
        )
    if dry_run:
        rendered_web = web_res.get("rendered") or {}
        slop_defects = detect_ai_slop(
            str(rendered_web.get("index.html", "")),
            str(rendered_web.get("styles.css", "")),
            strict_design=True,
        )
    else:
        slop_defects = detect_ai_slop(
            (web_dir / "index.html").read_text(encoding="utf-8"),
            (web_dir / "styles.css").read_text(encoding="utf-8"),
            strict_design=True,
        )
    web_files = [str(site_manifest_path), *list(web_res.get("files", []))]
    web_deliverable: dict[str, Any] = {
        "ok": bool(web_res.get("ok")) and len(slop_defects) == 0,
        "status": "planned" if dry_run else "built",
        "design_preset": preset_id,
        "dir": str(web_dir),
        "manifest_path": str(site_manifest_path),
        "files": web_files,
        "planned_files": web_files,
        "written_files": [] if dry_run else web_files,
        "ai_slop_defects": len(slop_defects),
    }

    # Step 5: Deck Studio Pitch/Project Deck
    deck_manifest = _build_deck_manifest(brief)
    deck_validation = validate_deck_manifest(deck_manifest)
    if not deck_validation["ok"]:
        raise ValueError(
            "Generated deck manifest failed validation: " + "; ".join(deck_validation["errors"])
        )
    deck_manifest_path = deck_dir / "deck.manifest.json"
    _assert_safe_file_target(deck_manifest_path, workspace_root)
    pptx_planned = deck_dir / f"{slug}.pptx"
    if dry_run:
        deck_planned = [
            str(deck_manifest_path),
            str(deck_dir / "index.html"),
            str(deck_dir / "export_pptx.mjs"),
            str(pptx_planned),
        ]
        deck_deliverable: dict[str, Any] = {
            "ok": True,
            "status": "planned",
            "engine": deck_manifest["engine"],
            "dir": str(deck_dir),
            "manifest_path": str(deck_manifest_path),
            "files": deck_planned,
            "planned_files": deck_planned,
            "written_files": [],
            "slides": len(deck_manifest["slides"]),
            "pptx_path": str(pptx_planned),
            "pptx_backend": "planned",
        }
    else:
        deck_dir.mkdir(parents=True, exist_ok=True)
        deck_manifest_path.write_text(
            json.dumps(deck_manifest, indent=2) + "\n",
            encoding="utf-8",
        )
        deck_res = build_deck(deck_manifest_path, out_dir=deck_dir, root=workspace_root)
        if not deck_res.get("ok"):
            raise ValueError(
                "Deck Studio build failed: " + "; ".join(str(e) for e in deck_res.get("errors", []))
            )
        deck_verify = verify_deck(deck_dir, root=workspace_root)
        pptx_export = export_deck(deck_dir, fmt="pptx", root=workspace_root)
        deck_files = [str(deck_manifest_path), *list(deck_res.get("files", []))]
        pptx_output = pptx_export.get("output_path")
        if pptx_export.get("ok") and isinstance(pptx_output, str) and pptx_output not in deck_files:
            deck_files.append(pptx_output)
        deck_deliverable = {
            "ok": bool(deck_res.get("ok")) and bool(deck_verify.get("ok")),
            "status": "built",
            "engine": deck_res.get("engine", deck_manifest["engine"]),
            "dir": str(deck_dir),
            "manifest_path": str(deck_manifest_path),
            "files": deck_files,
            "planned_files": deck_files,
            "written_files": deck_files,
            "slides": len(deck_manifest["slides"]),
            "verified": bool(deck_verify.get("ok")),
            "pptx_path": pptx_output,
            "pptx_backend": pptx_export.get("backend"),
        }

    # Step 6: Video Studio Promo Manifest & Storyboard
    video_manifest = _build_video_manifest(brief, preset_id)
    video_validation = validate_video_manifest(video_manifest)
    if not video_validation["ok"]:
        raise ValueError(
            "Generated video manifest failed validation: " + "; ".join(video_validation["errors"])
        )
    video_manifest_path = video_dir / "video.manifest.json"
    _assert_safe_file_target(video_manifest_path, workspace_root)
    ffmpeg_available = shutil.which("ffmpeg") is not None
    hyperframes_available = shutil.which("hyperframes") is not None
    if dry_run:
        video_planned = [
            str(video_manifest_path),
            str(video_dir / "index.html"),
            str(video_dir / "styles.css"),
            str(video_dir / "render.sh"),
            str(video_dir / "subtitles.srt"),
            str(video_dir / "storyboard.html"),
        ]
        video_deliverable: dict[str, Any] = {
            "ok": True,
            "status": "planned",
            "engine": video_manifest["engine"],
            "render_mode": "dry_run",
            "ffmpeg_available": ffmpeg_available,
            "dir": str(video_dir),
            "manifest_path": str(video_manifest_path),
            "files": video_planned,
            "planned_files": video_planned,
            "written_files": [],
            "total_duration_sec": video_validation["total_duration_sec"],
            "storyboard_path": str(video_dir / "storyboard.html"),
            "subtitles_path": str(video_dir / "subtitles.srt"),
        }
    else:
        video_dir.mkdir(parents=True, exist_ok=True)
        video_manifest_path.write_text(
            json.dumps(video_manifest, indent=2) + "\n",
            encoding="utf-8",
        )
        video_res = build_video(video_manifest_path, out_dir=video_dir, root=workspace_root)
        if not video_res.get("ok"):
            raise ValueError(
                "Video Studio build failed: " + "; ".join(str(e) for e in video_res.get("errors", []))
            )
        video_verify = verify_video(video_dir, root=workspace_root)
        video_files = [str(video_manifest_path), *list(video_res.get("files", []))]
        render_mode = (
            "hyperframes"
            if hyperframes_available
            else ("ffmpeg-direct" if ffmpeg_available else "html-preview")
        )
        video_deliverable = {
            "ok": bool(video_res.get("ok")) and bool(video_verify.get("ok")),
            "status": "built",
            "engine": video_res.get("engine", video_manifest["engine"]),
            "render_mode": render_mode,
            "preview_mode": "html-preview",
            "ffmpeg_available": ffmpeg_available,
            "dir": str(video_dir),
            "manifest_path": str(video_manifest_path),
            "files": video_files,
            "planned_files": video_files,
            "written_files": video_files,
            "total_duration_sec": video_res.get("total_duration_sec"),
            "verified": bool(video_verify.get("ok")),
            "storyboard_path": str(video_dir / "storyboard.html"),
            "subtitles_path": str(video_dir / "subtitles.srt"),
        }

    deliverables: dict[str, dict[str, Any]] = {
        "app": app_deliverable,
        "web": web_deliverable,
        "deck": deck_deliverable,
        "video": video_deliverable,
    }

    report_md = _render_launch_report(
        brief=brief,
        out_path=out_path,
        dry_run=bool(dry_run),
        deliverables=deliverables,
    )
    if not dry_run:
        out_path.mkdir(parents=True, exist_ok=True)
        report_path.write_text(report_md, encoding="utf-8")

    return {
        "ok": all(bool(item.get("ok")) for item in deliverables.values()),
        "status": "dry_run" if dry_run else "launched",
        "dry_run": bool(dry_run),
        "project_name": project_name,
        "slug": slug,
        "out_dir": str(out_path),
        "brief_summary": {
            "project_name": project_name,
            "slug": slug,
            "tagline": brief["tagline"],
            "features": brief["features"],
            "summary": brief["summary_text"],
            "source": brief["source"],
            "backend": brief["backend"],
            "chars": brief["chars"],
            "truncated": brief["truncated"],
        },
        "deliverables": deliverables,
        "report_path": str(report_path),
        "report_markdown": report_md if dry_run else None,
    }
