"""Config-driven Presentation Studio compiler and verifier (Slidev, Reveal.js, Marp)."""

from __future__ import annotations

import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any
from xml.sax.saxutils import escape as xml_escape
import zipfile

try:
    from brickai.core.paths import repo_root, resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    from paths import repo_root, resolve_within_root

ALLOWED_ENGINES: tuple[str, ...] = ("slidev", "reveal", "marp")
ALLOWED_LAYOUTS: tuple[str, ...] = (
    "cover-hero",
    "split-40-60",
    "big-metric-callout",
    "bento-grid",
    "comparison-matrix",
    "timeline-roadmap",
    "full-bleed-visual",
    "closing-cta",
    "custom",
)

WORD_TARGET = 50
WORD_WARN_THRESHOLD = 55
WORD_FAIL_THRESHOLD = 85
MAX_VERIFY_ITERATIONS = 3
VIEWPORT_WIDTH = 1280
VIEWPORT_HEIGHT = 720
SAFE_CONTENT_HEIGHT_PX = int(VIEWPORT_HEIGHT * 0.60)  # >= 40% whitespace target


def _resolve_path(path: Path | str, root: Path | str | None = None) -> Path:
    if root is not None:
        resolved, _ = resolve_within_root(path, root)
        return resolved
    return Path(path).resolve()


def _schema_path() -> Path:
    return repo_root() / "schemas" / "deck-manifest.schema.json"


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "presentation-deck"


def _extract_slide_text(slide: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in ("title", "subtitle", "body", "heading"):
        val = slide.get(key)
        if isinstance(val, str) and val.strip():
            parts.append(val.strip())

    bullets = slide.get("bullets")
    if isinstance(bullets, list):
        for item in bullets:
            if isinstance(item, str) and item.strip():
                parts.append(item.strip())

    metrics = slide.get("metrics")
    if isinstance(metrics, list):
        for metric in metrics:
            if isinstance(metric, dict):
                for mkey in ("label", "value", "delta"):
                    mval = metric.get(mkey)
                    if isinstance(mval, str) and mval.strip():
                        parts.append(mval.strip())

    for list_key in ("cards", "items", "milestones", "steps"):
        entries = slide.get(list_key)
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, str) and entry.strip():
                    parts.append(entry.strip())
                elif isinstance(entry, dict):
                    for ek in ("title", "label", "description", "detail", "value", "date"):
                        ev = entry.get(ek)
                        if isinstance(ev, str) and ev.strip():
                            parts.append(ev.strip())

    columns = slide.get("columns")
    if isinstance(columns, list):
        for col in columns:
            if isinstance(col, str) and col.strip():
                parts.append(col.strip())
            elif isinstance(col, list):
                parts.extend(str(c).strip() for c in col if str(c).strip())
            elif isinstance(col, dict):
                for cv in col.values():
                    if isinstance(cv, str) and cv.strip():
                        parts.append(cv.strip())
                    elif isinstance(cv, list):
                        parts.extend(str(x).strip() for x in cv if str(x).strip())

    visual = slide.get("visual")
    if isinstance(visual, dict):
        for vk in ("alt", "caption"):
            vv = visual.get(vk)
            if isinstance(vv, str) and vv.strip():
                parts.append(vv.strip())

    cta = slide.get("cta")
    if isinstance(cta, str) and cta.strip():
        parts.append(cta.strip())
    elif isinstance(cta, dict):
        label = cta.get("label")
        if isinstance(label, str) and label.strip():
            parts.append(label.strip())

    return " ".join(parts)


def _count_words(text: str) -> int:
    return len(re.findall(r"\S+", text))


def init_deck(
    out_dir: Path | str,
    title: str = "Untitled Deck",
    engine: str = "marp",
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Create a starter deck.manifest.json with alternating layouts and <=50 words/slide."""
    if engine not in ALLOWED_ENGINES:
        raise ValueError(f"Unsupported engine {engine!r}. Choose from {ALLOWED_ENGINES}.")

    target_dir = _resolve_path(out_dir, root)
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "schema_version": "1.0",
        "title": title,
        "engine": engine,
        "theme": "default",
        "aspect_ratio": "16:9",
        "slides": [
            {
                "id": "cover",
                "layout": "cover-hero",
                "title": title,
                "subtitle": "Concise, high-signal executive presentation",
                "notes": "Open with the core thesis in 20 seconds.",
            },
            {
                "id": "context",
                "layout": "split-40-60",
                "title": "Why Now",
                "bullets": [
                    "Clear problem framing in three short points",
                    "Eliminate dense prose from slide canvas",
                    "Preserve open visual breathing room",
                ],
                "notes": "Expand on customer context verbally.",
            },
            {
                "id": "impact",
                "layout": "big-metric-callout",
                "title": "Measured Impact",
                "metrics": [
                    {"label": "Cycle Time", "value": "-42%", "delta": "QoQ"},
                    {"label": "Clarity Score", "value": "94%", "delta": "+18 pts"},
                ],
                "notes": "Highlight the primary KPI first.",
            },
            {
                "id": "next-steps",
                "layout": "closing-cta",
                "title": "Next Steps",
                "cta": {"label": "Approve Q2 Rollout", "url": "https://example.com/plan"},
                "notes": "Confirm owner and target date.",
            },
        ],
    }
    manifest_path = target_dir / "deck.manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "engine": engine,
        "manifest_path": str(manifest_path),
        "manifest": manifest,
    }


def validate_deck_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Validate schema fields, Anti-Word-Soup density rules, and mandatory layout alternation."""
    errors: list[str] = []
    warnings: list[str] = []
    slide_stats: list[dict[str, Any]] = []

    if not isinstance(manifest, dict):
        return {
            "ok": False,
            "errors": ["Manifest must be a JSON object."],
            "warnings": [],
            "slide_count": 0,
            "slide_stats": [],
        }

    for field in ("schema_version", "title", "engine", "theme", "slides"):
        if field not in manifest or manifest[field] in (None, ""):
            errors.append(f"Missing required top-level field '{field}'.")

    engine = manifest.get("engine")
    if engine is not None and engine not in ALLOWED_ENGINES:
        errors.append(f"Invalid engine {engine!r}; expected one of {list(ALLOWED_ENGINES)}.")
    if "custom_css" in manifest and not isinstance(manifest["custom_css"], str):
        errors.append("Top-level field 'custom_css' must be a string.")

    schema_file = _schema_path()
    if schema_file.is_file():
        try:
            import jsonschema

            schema = json.loads(schema_file.read_text(encoding="utf-8"))
            validator = jsonschema.Draft202012Validator(schema)
            for err in validator.iter_errors(manifest):
                loc = "/".join(str(p) for p in err.absolute_path) or "root"
                msg = f"Schema error at {loc}: {err.message}"
                if msg not in errors:
                    errors.append(msg)
        except ImportError:
            pass

    slides = manifest.get("slides")
    if not isinstance(slides, list) or not slides:
        errors.append("'slides' must be a non-empty array.")
        return {
            "ok": False,
            "errors": errors,
            "warnings": warnings,
            "slide_count": 0,
            "slide_stats": [],
        }

    prev_layout: str | None = None
    for idx, slide in enumerate(slides):
        slide_num = idx + 1
        if not isinstance(slide, dict):
            errors.append(f"Slide {slide_num} must be an object.")
            prev_layout = None
            continue

        layout = slide.get("layout")
        title = slide.get("title") or slide.get("heading") or slide.get("id") or f"Slide {slide_num}"
        if not isinstance(layout, str) or layout not in ALLOWED_LAYOUTS:
            errors.append(
                f"Slide {slide_num} ('{title}') has invalid layout {layout!r}; "
                f"allowed: {list(ALLOWED_LAYOUTS)}."
            )
        is_custom_layout = layout == "custom"
        if not is_custom_layout:
            if not isinstance(slide.get("title"), str) or not slide["title"].strip():
                errors.append(f"Slide {slide_num} is missing a non-empty 'title'.")
        elif "title" in slide and (
            not isinstance(slide["title"], str) or not slide["title"].strip()
        ):
            errors.append(f"Slide {slide_num} field 'title' must be a non-empty string when provided.")

        for custom_slot in ("custom_html", "custom_markdown"):
            if custom_slot in slide and not isinstance(slide[custom_slot], str):
                errors.append(f"Slide {slide_num} field '{custom_slot}' must be a string.")

        if (
            isinstance(layout, str)
            and not is_custom_layout
            and prev_layout is not None
            and layout == prev_layout
        ):
            errors.append(
                f"Layout alternation violation: Slide {slide_num} repeats consecutive layout '{layout}'."
            )
        prev_layout = layout if isinstance(layout, str) else None

        words = _count_words(_extract_slide_text(slide))
        status = "ok"
        if words > WORD_FAIL_THRESHOLD:
            status = "fail"
            errors.append(
                f"Anti-Word-Soup failure on Slide {slide_num} ('{title}'): "
                f"{words} words exceeds maximum {WORD_FAIL_THRESHOLD} (target <= {WORD_TARGET})."
            )
        elif words > WORD_WARN_THRESHOLD:
            status = "warn"
            warnings.append(
                f"Anti-Word-Soup warning on Slide {slide_num} ('{title}'): "
                f"{words} words exceeds {WORD_WARN_THRESHOLD} (target <= {WORD_TARGET})."
            )

        slide_stats.append(
            {
                "slide_index": idx,
                "slide_number": slide_num,
                "title": str(title),
                "layout": layout,
                "word_count": words,
                "status": status,
            }
        )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "slide_count": len(slides),
        "slide_stats": slide_stats,
    }


_STYLE_SCRIPT_BLOCK_RE = re.compile(r"<(style|script)\b[^>]*>[\s\S]*?</\1>", re.IGNORECASE)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


def _extract_custom_slide_text(slide: dict[str, Any]) -> str:
    """Extract readable plain text from custom_markdown / custom_html for PPTX fallback."""
    existing = str(slide.get("customText") or "").strip()
    if existing:
        return existing

    parts: list[str] = []
    custom_md = slide.get("custom_markdown") or slide.get("customMarkdown")
    if isinstance(custom_md, str) and custom_md.strip():
        lines: list[str] = []
        for raw_line in custom_md.splitlines():
            stripped = raw_line.strip()
            if stripped.startswith("```"):
                continue
            cleaned = re.sub(r"^#{1,6}\s+", "", stripped)
            cleaned = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cleaned)
            cleaned = cleaned.replace("**", "").replace("__", "").replace("`", "")
            if cleaned.strip():
                lines.append(cleaned.strip())
        if lines:
            parts.append("\n".join(lines))

    custom_html = slide.get("custom_html") or slide.get("customHtml")
    if isinstance(custom_html, str) and custom_html.strip():
        no_blocks = _STYLE_SCRIPT_BLOCK_RE.sub(" ", custom_html)
        with_breaks = re.sub(r"</(?:p|div|h[1-6]|li|tr|section|article|br)\s*/?>", "\n", no_blocks, flags=re.I)
        plain = html.unescape(_HTML_TAG_RE.sub(" ", with_breaks))
        html_lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in plain.splitlines()]
        non_empty = [ln for ln in html_lines if ln]
        if non_empty:
            parts.append("\n".join(non_empty))

    return "\n\n".join(parts).strip()


def _markdown_to_simple_html(md_text: str) -> str:
    """Convert common Markdown headings, lists, code fences, and paragraphs to safe HTML."""
    lines = md_text.splitlines()
    out: list[str] = []
    in_list = False
    in_code = False
    code_lang = "text"
    code_buf: list[str] = []

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            out.append("</ul>")
            in_list = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            close_list()
            if not in_code:
                in_code = True
                code_lang = stripped[3:].strip() or "text"
                code_buf = []
            else:
                out.append(
                    f'<pre><code class="language-{html.escape(code_lang)}">'
                    f"{html.escape(chr(10).join(code_buf))}</code></pre>"
                )
                in_code = False
            continue
        if in_code:
            code_buf.append(line)
            continue
        if not stripped:
            close_list()
            continue
        heading_match = re.match(r"^(#{1,6})\s+(.+)$", stripped)
        if heading_match:
            close_list()
            level = min(6, len(heading_match.group(1)))
            out.append(f"<h{level}>{html.escape(heading_match.group(2).strip())}</h{level}>")
            continue
        bullet_match = re.match(r"^[-*+]\s+(.+)$", stripped)
        if bullet_match:
            if not in_list:
                out.append('<ul class="bullet-list">')
                in_list = True
            out.append(f"<li>{html.escape(bullet_match.group(1).strip())}</li>")
            continue
        close_list()
        out.append(f"<p>{html.escape(stripped)}</p>")

    close_list()
    if in_code:
        out.append(
            f'<pre><code class="language-{html.escape(code_lang)}">'
            f"{html.escape(chr(10).join(code_buf))}</code></pre>"
        )
    return "\n".join(out)


def _render_slide_markdown_body(slide: dict[str, Any]) -> list[str]:
    if str(slide.get("layout", "")) == "custom":
        custom_md = slide.get("custom_markdown")
        custom_html = slide.get("custom_html")
        has_md = isinstance(custom_md, str) and bool(custom_md.strip())
        has_html = isinstance(custom_html, str) and bool(custom_html.strip())
        if has_md or has_html:
            custom_lines: list[str] = []
            if has_md:
                custom_lines.append(str(custom_md).strip())
            if has_html:
                if custom_lines:
                    custom_lines.append("")
                custom_lines.append(str(custom_html).strip())
            return custom_lines

    lines: list[str] = []
    title = str(slide.get("title", "")).strip()
    subtitle = str(slide.get("subtitle", "")).strip()
    body = str(slide.get("body", "")).strip()

    if title:
        lines.append(f"# {title}")
    if subtitle:
        lines.append("")
        lines.append(f"### {subtitle}")
    if body:
        lines.append("")
        lines.append(body)

    bullets = slide.get("bullets")
    if isinstance(bullets, list) and bullets:
        lines.append("")
        for item in bullets:
            lines.append(f"- {item}")

    metrics = slide.get("metrics")
    if isinstance(metrics, list) and metrics:
        lines.append("")
        for metric in metrics:
            if isinstance(metric, dict):
                val = metric.get("value", "")
                lbl = metric.get("label", "")
                delta = metric.get("delta", "")
                suffix = f" ({delta})" if delta else ""
                lines.append(f"- **{val}** — {lbl}{suffix}")

    cards = slide.get("cards")
    if isinstance(cards, list) and cards:
        lines.append("")
        for card in cards:
            if isinstance(card, dict):
                ct = card.get("title") or card.get("label") or ""
                cd = card.get("description") or card.get("detail") or ""
                lines.append(f"- **{ct}**: {cd}".strip(": "))
            else:
                lines.append(f"- {card}")

    milestones = slide.get("milestones")
    if isinstance(milestones, list) and milestones:
        lines.append("")
        for ms in milestones:
            if isinstance(ms, dict):
                dt = ms.get("date") or ms.get("phase") or ""
                lbl = ms.get("title") or ms.get("label") or ""
                lines.append(f"- **{dt}**: {lbl}".strip(": "))
            else:
                lines.append(f"- {ms}")

    columns = slide.get("columns")
    if isinstance(columns, list) and columns:
        lines.append("")
        headers = [
            str(col.get("title", f"Col {i + 1}")) if isinstance(col, dict) else f"Col {i + 1}"
            for i, col in enumerate(columns)
        ]
        lines.append("| " + " | ".join(headers) + " |")
        lines.append("| " + " | ".join("---" for _ in headers) + " |")
        row_vals = []
        for col in columns:
            if isinstance(col, dict):
                items = col.get("items")
                row_vals.append(", ".join(str(x) for x in items) if isinstance(items, list) else str(col.get("body", "")))
            elif isinstance(col, list):
                row_vals.append(", ".join(str(x) for x in col))
            else:
                row_vals.append(str(col))
        lines.append("| " + " | ".join(row_vals) + " |")

    code = slide.get("code")
    if isinstance(code, dict):
        lang = str(code.get("language", "text"))
        content = str(code.get("content", "")).rstrip()
        if content:
            lines.extend(["", f"```{lang}", content, "```"])
    elif isinstance(code, str) and code.strip():
        lines.extend(["", "```text", code.rstrip(), "```"])

    mermaid = slide.get("mermaid")
    if isinstance(mermaid, str) and mermaid.strip():
        lines.extend(["", "```mermaid", mermaid.rstrip(), "```"])

    cta = slide.get("cta")
    if isinstance(cta, dict) and cta.get("label"):
        url = cta.get("url", "#")
        lines.extend(["", f"[{cta['label']}]({url})"])
    elif isinstance(cta, str) and cta.strip():
        lines.extend(["", f"**{cta.strip()}**"])

    return lines


def _compile_slidev(manifest: dict[str, Any], out_path: Path) -> list[Path]:
    title = str(manifest.get("title", "Untitled Deck"))
    theme = str(manifest.get("theme", "default"))
    slides = manifest["slides"]
    custom_css = str(manifest.get("custom_css") or "").strip()

    md_parts: list[str] = [
        "---",
        f"theme: {theme}",
        f"title: {json.dumps(title)}",
        "highlighter: shiki",
        "lineNumbers: false",
        "drawings:",
        "  persist: false",
        "transition: slide-left",
        "---",
        "",
    ]

    for idx, slide in enumerate(slides):
        if idx > 0:
            md_parts.extend(["---", f"layout: {slide['layout']}"])
            if slide.get("transition"):
                md_parts.append(f"transition: {slide['transition']}")
            md_parts.extend(["---", ""])
        else:
            # First slide inherits headmatter; annotate layout comment for clarity
            md_parts.append(f"<!-- layout: {slide['layout']} -->")

        md_parts.extend(_render_slide_markdown_body(slide))
        if idx == 0 and custom_css:
            md_parts.extend(["", "<style>", custom_css, "</style>"])
        notes = slide.get("notes")
        if isinstance(notes, str) and notes.strip():
            md_parts.extend(["", "<!--", notes.strip(), "-->"])
        md_parts.append("")

    slides_file = out_path / "slides.md"
    slides_file.write_text("\n".join(md_parts), encoding="utf-8")

    pkg = {
        "name": _slugify(title),
        "private": True,
        "scripts": {
            "dev": "slidev slides.md --open",
            "build": "slidev build slides.md",
            "export": "slidev export slides.md",
        },
        "dependencies": {
            "@slidev/cli": "^0.49.0",
            "@slidev/theme-default": "latest",
        },
    }
    pkg_file = out_path / "package.json"
    pkg_file.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
    written: list[Path] = [slides_file, pkg_file]
    if custom_css:
        style_file = out_path / "style.css"
        style_file.write_text(custom_css + "\n", encoding="utf-8")
        written.append(style_file)
    return written


def _render_slide_html_inner(slide: dict[str, Any]) -> str:
    if str(slide.get("layout", "")) == "custom":
        custom_html = slide.get("custom_html")
        custom_md = slide.get("custom_markdown")
        has_html = isinstance(custom_html, str) and bool(custom_html.strip())
        has_md = isinstance(custom_md, str) and bool(custom_md.strip())
        if has_html or has_md:
            custom_parts: list[str] = []
            if has_md:
                custom_parts.append(
                    f'<div class="custom-markdown">{_markdown_to_simple_html(str(custom_md))}</div>'
                )
            if has_html:
                custom_parts.append(str(custom_html).strip())
            return "\n      ".join(custom_parts)

    parts: list[str] = []
    title_raw = str(slide.get("title") or "").strip()
    if title_raw:
        parts.append(f'<h1 data-id="title">{html.escape(title_raw)}</h1>')

    subtitle = slide.get("subtitle")
    if isinstance(subtitle, str) and subtitle.strip():
        parts.append(f'<p class="subtitle">{html.escape(subtitle.strip())}</p>')

    body = slide.get("body")
    if isinstance(body, str) and body.strip():
        parts.append(f'<p class="body-copy">{html.escape(body.strip())}</p>')

    bullets = slide.get("bullets")
    if isinstance(bullets, list) and bullets:
        items_html = "".join(f"<li>{html.escape(str(b))}</li>" for b in bullets)
        parts.append(f'<ul class="bullet-list">{items_html}</ul>')

    metrics = slide.get("metrics")
    if isinstance(metrics, list) and metrics:
        cards = []
        for metric in metrics:
            if isinstance(metric, dict):
                val = html.escape(str(metric.get("value", "")))
                lbl = html.escape(str(metric.get("label", "")))
                delta = html.escape(str(metric.get("delta", "")))
                delta_html = f'<span class="metric-delta">{delta}</span>' if delta else ""
                cards.append(
                    f'<div class="metric-card"><div class="metric-value">{val}</div>'
                    f'<div class="metric-label">{lbl}</div>{delta_html}</div>'
                )
        parts.append(f'<div class="metrics-row">{"".join(cards)}</div>')

    cards_data = slide.get("cards")
    if isinstance(cards_data, list) and cards_data:
        card_divs = []
        for c in cards_data:
            if isinstance(c, dict):
                ct = html.escape(str(c.get("title") or c.get("label") or ""))
                cd = html.escape(str(c.get("description") or c.get("detail") or c.get("body") or ""))
                desc_html = f"<p>{cd}</p>" if cd else ""
                card_divs.append(f'<div class="bento-card"><h3>{ct}</h3>{desc_html}</div>')
            else:
                card_divs.append(f'<div class="bento-card"><p>{html.escape(str(c))}</p></div>')
        parts.append(f'<div class="bento-grid">{"".join(card_divs)}</div>')

    milestones = slide.get("milestones")
    if isinstance(milestones, list) and milestones:
        ms_divs = []
        for ms in milestones:
            if isinstance(ms, dict):
                dt = html.escape(str(ms.get("date") or ms.get("phase") or ""))
                lbl = html.escape(str(ms.get("title") or ms.get("label") or ""))
                detail = html.escape(str(ms.get("detail") or ms.get("description") or ""))
                detail_html = f'<p class="milestone-detail">{detail}</p>' if detail else ""
                ms_divs.append(f'<div class="milestone"><strong>{dt}</strong><span>{lbl}</span>{detail_html}</div>')
            else:
                ms_divs.append(f'<div class="milestone"><span>{html.escape(str(ms))}</span></div>')
        parts.append(f'<div class="timeline">{"".join(ms_divs)}</div>')

    columns = slide.get("columns")
    if isinstance(columns, list) and columns:
        col_divs = []
        for col in columns:
            if isinstance(col, dict):
                ct = html.escape(str(col.get("title") or col.get("name") or col.get("label") or ""))
                items = col.get("items")
                body_c = (
                    "<ul>" + "".join(f"<li>{html.escape(str(x))}</li>" for x in items) + "</ul>"
                    if isinstance(items, list)
                    else f"<p>{html.escape(str(col.get('body', '')))}</p>"
                )
                heading_html = f"<h3>{ct}</h3>" if ct else ""
                col_divs.append(f'<div class="matrix-col">{heading_html}{body_c}</div>')
            else:
                col_divs.append(f'<div class="matrix-col"><p>{html.escape(str(col))}</p></div>')
        parts.append(f'<div class="comparison-matrix">{"".join(col_divs)}</div>')

    code = slide.get("code")
    if isinstance(code, dict) and code.get("content"):
        lang = html.escape(str(code.get("language", "text")))
        parts.append(f'<pre><code class="language-{lang}">{html.escape(str(code["content"]))}</code></pre>')
    elif isinstance(code, str) and code.strip():
        parts.append(f"<pre><code>{html.escape(code)}</code></pre>")

    cta = slide.get("cta")
    if isinstance(cta, dict) and cta.get("label"):
        url = html.escape(str(cta.get("url", "#")))
        parts.append(f'<a class="cta-button" href="{url}">{html.escape(str(cta["label"]))}</a>')
    elif isinstance(cta, str) and cta.strip():
        parts.append(f'<div class="cta-button">{html.escape(cta.strip())}</div>')

    return "\n      ".join(parts)


_DARK_THEMES: frozenset[str] = frozenset({"dark", "obsidian", "spatial-3d-dark", "midnight"})
_LIGHT_THEMES: frozenset[str] = frozenset(
    {"executive-light", "light", "swiss-paper", "default", "minimal"}
)


def _resolve_theme_mode(theme_name: Any) -> str:
    """Resolve a manifest theme string to 'light' or 'dark'."""
    norm = str(theme_name or "default").strip().lower()
    if norm in _DARK_THEMES:
        return "dark"
    if norm in _LIGHT_THEMES:
        return "light"
    if any(tok in norm for tok in ("dark", "obsidian", "midnight", "night", "noir")):
        return "dark"
    return "light"


_SHARED_DECK_CSS = """
* { box-sizing: border-box; }
:root, [data-deck-theme="light"] {
  --deck-bg: #fafaf9;
  --deck-surface: #ffffff;
  --deck-fg: #18181b;
  --deck-muted: #71717a;
  --deck-border: rgba(24, 24, 27, 0.12);
  --deck-accent: #ea580c;
  --deck-code-bg: #f4f4f5;
  --deck-code-fg: #18181b;
  --deck-track: rgba(24, 24, 27, 0.08);
}
[data-deck-theme="dark"] {
  --deck-bg: #09090b;
  --deck-surface: #111114;
  --deck-fg: #fafafa;
  --deck-muted: #8b8b96;
  --deck-border: rgba(255, 255, 255, 0.1);
  --deck-accent: #ea580c;
  --deck-code-bg: #18181b;
  --deck-code-fg: #fafafa;
  --deck-track: rgba(255, 255, 255, 0.12);
}
html, body {
  margin: 0;
  padding: 0;
  background: var(--deck-bg);
  color: var(--deck-fg);
  font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  font-variant-numeric: tabular-nums;
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}
.deck-slide, .reveal .slides section {
  width: 1280px;
  height: 720px;
  padding: 64px 80px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 20px;
  overflow: hidden;
  background: var(--deck-bg);
  color: var(--deck-fg);
  box-shadow: inset 0 0 0 1px var(--deck-border);
  border-radius: 6px;
}
h1, h2, h3, h4 {
  margin: 0;
  color: var(--deck-fg);
  letter-spacing: -0.025em;
  font-weight: 700;
}
h1 { font-size: 46px; line-height: 1.12; }
h2 { font-size: 32px; line-height: 1.18; }
h3 { font-size: 20px; line-height: 1.25; }
.layout-cover-hero h1 { font-size: 54px; line-height: 1.08; max-width: 90%; }
.subtitle { font-size: 22px; line-height: 1.4; color: var(--deck-muted); margin: 0; font-weight: 400; }
.body-copy { font-size: 21px; line-height: 1.55; color: var(--deck-fg); max-width: 82%; margin: 0; }
.bullet-list { font-size: 21px; line-height: 1.55; margin: 0; padding-left: 24px; color: var(--deck-fg); }
.bullet-list li + li { margin-top: 8px; }
.bullet-list li::marker { color: var(--deck-accent); }
.metrics-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 20px; }
.metric-card, .bento-card, .matrix-col, .milestone {
  background: var(--deck-surface);
  border: 1px solid var(--deck-border);
  border-radius: 6px;
  padding: 24px;
}
.metric-value {
  font-size: 48px;
  line-height: 1.05;
  font-weight: 700;
  letter-spacing: -0.025em;
  font-variant-numeric: tabular-nums;
  color: var(--deck-accent);
}
.metric-label { font-size: 17px; font-weight: 500; color: var(--deck-fg); margin-top: 8px; }
.metric-delta { display: inline-block; font-size: 14px; color: var(--deck-muted); margin-top: 4px; font-variant-numeric: tabular-nums; }
.bento-grid, .comparison-matrix, .timeline {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 20px;
}
.bento-card h3, .matrix-col h3 { margin-bottom: 8px; }
.bento-card p, .matrix-col p, .matrix-col ul { font-size: 17px; line-height: 1.5; color: var(--deck-muted); margin: 0; }
.matrix-col ul { padding-left: 20px; }
.milestone { display: flex; flex-direction: column; gap: 6px; }
.milestone strong { font-size: 13px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--deck-accent); }
.milestone span { font-size: 17px; line-height: 1.4; color: var(--deck-fg); }
.milestone-detail { margin: 2px 0 0; font-size: 14px; line-height: 1.4; color: var(--deck-muted); }
pre {
  margin: 0;
  background: var(--deck-code-bg);
  color: var(--deck-code-fg);
  border: 1px solid var(--deck-border);
  padding: 16px 20px;
  border-radius: 6px;
  font-family: ui-monospace, "SFMono-Regular", Menlo, Monaco, Consolas, monospace;
  font-size: 15px;
  line-height: 1.45;
  overflow: hidden;
}
.cta-button {
  display: inline-flex;
  align-items: center;
  width: fit-content;
  padding: 13px 26px;
  background: var(--deck-accent);
  color: #ffffff;
  font-weight: 600;
  letter-spacing: -0.01em;
  border-radius: 6px;
  text-decoration: none;
  font-size: 18px;
}
aside.notes { display: none; }
""".strip()

_REVEAL_PLAYER_CSS = """
html, body { height: 100%; overflow: hidden; }
.deck-player {
  height: 100vh;
  width: 100vw;
  display: flex;
  flex-direction: column;
  background: var(--deck-bg);
  color: var(--deck-fg);
  overflow: hidden;
}
.deck-stage {
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 20px 28px;
  overflow: hidden;
}
.reveal .deck-stage-viewport {
  position: relative;
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.reveal .deck-stage-canvas {
  position: relative;
  width: 1280px;
  height: 720px;
  flex: 0 0 auto;
  transform-origin: center center;
  transition: transform 0.16s ease-out;
}
.reveal .slides section.deck-slide {
  position: absolute;
  top: 0;
  left: 0;
  width: 1280px;
  height: 720px;
  opacity: 0;
  visibility: hidden;
  pointer-events: none;
  z-index: 0;
  transition: opacity 0.2s ease;
}
.reveal .slides section.deck-slide.is-active {
  opacity: 1;
  visibility: visible;
  pointer-events: auto;
  z-index: 1;
}
.deck-notes-drawer {
  flex: 0 0 auto;
  max-height: 28vh;
  background: var(--deck-surface);
  border-top: 1px solid var(--deck-border);
  padding: 12px 24px 14px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  overflow-y: auto;
}
.deck-notes-drawer[hidden] { display: none; }
.deck-notes-header {
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 12px;
  color: var(--deck-muted);
}
.deck-notes-title {
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: var(--deck-accent);
}
.deck-notes-slide-ref { margin-right: auto; font-variant-numeric: tabular-nums; }
.deck-notes-body {
  font-size: 15px;
  line-height: 1.55;
  color: var(--deck-fg);
  white-space: pre-wrap;
}
.deck-notes-empty { color: var(--deck-muted); font-style: italic; }
.deck-hud {
  flex: 0 0 auto;
  background: var(--deck-surface);
  border-top: 1px solid var(--deck-border);
  display: flex;
  flex-direction: column;
}
.deck-hud-progress {
  width: 100%;
  height: 2px;
  background: var(--deck-track);
  overflow: hidden;
}
.deck-hud-progress-fill {
  height: 100%;
  width: 0%;
  background: var(--deck-accent);
  transition: width 0.2s ease;
}
.deck-hud-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 8px 20px;
  min-height: 44px;
}
.deck-hud-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
}
.deck-hud-counter {
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  letter-spacing: 0.02em;
  color: var(--deck-fg);
  white-space: nowrap;
}
.deck-hud-title {
  font-size: 13px;
  color: var(--deck-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.deck-hud-controls {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.deck-hud-sep {
  width: 1px;
  height: 18px;
  background: var(--deck-border);
  margin: 0 4px;
}
.deck-hud-btn {
  appearance: none;
  background: transparent;
  color: var(--deck-fg);
  border: 1px solid var(--deck-border);
  border-radius: 6px;
  padding: 5px 10px;
  font-family: inherit;
  font-size: 12px;
  font-weight: 500;
  line-height: 1.2;
  cursor: pointer;
  transition: background-color 0.14s ease, border-color 0.14s ease, color 0.14s ease;
}
.deck-hud-btn:hover:not(:disabled) {
  border-color: var(--deck-accent);
  color: var(--deck-accent);
}
.deck-hud-btn:focus-visible {
  outline: 2px solid var(--deck-accent);
  outline-offset: 2px;
}
.deck-hud-btn:disabled { opacity: 0.35; cursor: default; }
.deck-hud-btn[aria-pressed="true"] {
  background: var(--deck-accent);
  border-color: var(--deck-accent);
  color: #ffffff;
}
.deck-overview {
  position: fixed;
  inset: 0;
  z-index: 50;
  background: var(--deck-bg);
  display: flex;
  flex-direction: column;
  padding: 20px 28px;
  gap: 16px;
  overflow-y: auto;
}
.deck-overview[hidden] { display: none; }
.deck-overview-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--deck-border);
}
.deck-overview-title {
  font-size: 14px;
  font-weight: 600;
  letter-spacing: -0.01em;
}
.deck-overview-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
  gap: 18px;
}
.deck-thumb {
  appearance: none;
  background: var(--deck-surface);
  border: 1px solid var(--deck-border);
  border-radius: 6px;
  padding: 8px;
  text-align: left;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 8px;
  color: var(--deck-fg);
  font-family: inherit;
  transition: border-color 0.14s ease;
}
.deck-thumb:hover, .deck-thumb.is-current { border-color: var(--deck-accent); }
.deck-thumb.is-current { box-shadow: 0 0 0 1px var(--deck-accent); }
.deck-thumb-frame {
  position: relative;
  width: 100%;
  aspect-ratio: 16 / 9;
  overflow: hidden;
  border-radius: 4px;
  background: var(--deck-bg);
  border: 1px solid var(--deck-border);
}
.deck-thumb-clone {
  position: absolute;
  top: 0;
  left: 0;
  width: 1280px;
  height: 720px;
  transform-origin: top left;
  pointer-events: none;
  box-shadow: none !important;
}
.deck-thumb-meta {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  min-width: 0;
}
.deck-thumb-num {
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  color: var(--deck-accent);
  flex-shrink: 0;
}
.deck-thumb-label {
  color: var(--deck-fg);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
@media (prefers-reduced-motion: reduce) {
  .reveal .deck-stage-canvas,
  .reveal .slides section.deck-slide,
  .deck-hud-progress-fill,
  .deck-hud-btn,
  .deck-thumb {
    transition: none !important;
    animation: none !important;
  }
}
@media print {
  html, body, .deck-player { height: auto !important; overflow: visible !important; }
  .deck-hud, .deck-notes-drawer, .deck-overview { display: none !important; }
  .deck-stage { padding: 0 !important; display: block !important; overflow: visible !important; }
  .reveal .deck-stage-viewport { display: block !important; height: auto !important; overflow: visible !important; }
  .reveal .deck-stage-canvas { width: auto !important; height: auto !important; transform: none !important; }
  .reveal .slides section.deck-slide {
    position: relative !important;
    opacity: 1 !important;
    visibility: visible !important;
    pointer-events: auto !important;
    page-break-after: always;
    break-after: page;
  }
}
""".strip()

_REVEAL_PLAYER_JS = """
(function () {
  var root = document.querySelector(".deck-player");
  if (!root) return;
  var stageViewport = document.getElementById("deck-stage-viewport");
  var stageCanvas = document.getElementById("deck-stage-canvas");
  var slides = Array.prototype.slice.call(
    document.querySelectorAll(".reveal .slides section.deck-slide")
  );
  var counterEl = document.getElementById("deck-counter");
  var progressFill = document.getElementById("deck-progress-fill");
  var prevBtn = document.getElementById("deck-prev-btn");
  var nextBtn = document.getElementById("deck-next-btn");
  var notesBtn = document.getElementById("deck-notes-btn");
  var notesDrawer = document.getElementById("deck-notes-drawer");
  var notesBody = document.getElementById("deck-notes-body");
  var notesSlideRef = document.getElementById("deck-notes-slide-ref");
  var notesClose = document.getElementById("deck-notes-close");
  var overviewBtn = document.getElementById("deck-overview-btn");
  var overviewModal = document.getElementById("deck-overview");
  var overviewGrid = document.getElementById("deck-overview-grid");
  var overviewClose = document.getElementById("deck-overview-close");
  var fullscreenBtn = document.getElementById("deck-fullscreen-btn");

  var total = slides.length;
  if (!total) return;

  var currentIndex = 0;
  var notesOpen = false;
  var overviewOpen = false;
  var overviewBuilt = false;

  function pad2(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function formatCounter(idx) {
    return pad2(idx + 1) + " / " + pad2(total);
  }

  function getSlideTitle(slide, idx) {
    var heading = slide.querySelector("h1, h2, h3");
    if (heading && heading.textContent && heading.textContent.trim()) {
      return heading.textContent.trim();
    }
    return "Slide " + (idx + 1);
  }

  function updateNotesContent() {
    if (!notesBody || !notesSlideRef) return;
    var slide = slides[currentIndex];
    notesSlideRef.textContent = formatCounter(currentIndex) + " — " + getSlideTitle(slide, currentIndex);
    var aside = slide.querySelector("aside.notes");
    var raw = aside ? (aside.textContent || "").trim() : "";
    notesBody.textContent = "";
    if (raw) {
      notesBody.classList.remove("deck-notes-empty");
      notesBody.textContent = raw;
    } else {
      notesBody.classList.add("deck-notes-empty");
      notesBody.textContent = "No presenter notes for this slide.";
    }
  }

  function fitStage() {
    if (!stageViewport || !stageCanvas) return;
    var rect = stageViewport.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    var scale = Math.max(0.1, Math.min(rect.width / 1280, rect.height / 720));
    stageCanvas.style.transform = "scale(" + scale.toFixed(4) + ")";
  }

  function resizeOverviewThumbs() {
    if (!overviewOpen || !overviewGrid) return;
    var frames = overviewGrid.querySelectorAll(".deck-thumb-frame");
    for (var i = 0; i < frames.length; i++) {
      var frame = frames[i];
      var clone = frame.firstElementChild;
      if (clone && frame.clientWidth > 0) {
        clone.style.transform = "scale(" + (frame.clientWidth / 1280).toFixed(4) + ")";
      }
    }
  }

  function buildOverviewGrid() {
    if (overviewBuilt || !overviewGrid) return;
    overviewBuilt = true;
    var frag = document.createDocumentFragment();
    for (var i = 0; i < slides.length; i++) {
      (function (idx) {
        var slide = slides[idx];
        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "deck-thumb";
        btn.setAttribute("data-slide-target", String(idx));

        var frame = document.createElement("div");
        frame.className = "deck-thumb-frame";

        var clone = document.createElement("div");
        clone.className = slide.className.replace(/\\bis-active\\b/g, "").trim() + " deck-thumb-clone";
        for (var j = 0; j < slide.children.length; j++) {
          var child = slide.children[j];
          if (child.tagName === "SCRIPT") continue;
          if (child.tagName === "ASIDE" && child.classList.contains("notes")) continue;
          clone.appendChild(child.cloneNode(true));
        }
        frame.appendChild(clone);

        var meta = document.createElement("div");
        meta.className = "deck-thumb-meta";
        var num = document.createElement("span");
        num.className = "deck-thumb-num";
        num.textContent = pad2(idx + 1);
        var label = document.createElement("span");
        label.className = "deck-thumb-label";
        label.textContent = getSlideTitle(slide, idx);
        meta.appendChild(num);
        meta.appendChild(label);

        btn.appendChild(frame);
        btn.appendChild(meta);
        btn.addEventListener("click", function () {
          goTo(idx);
          setOverview(false);
        });
        frag.appendChild(btn);
      })(i);
    }
    overviewGrid.appendChild(frag);
  }

  function syncOverviewActive() {
    if (!overviewBuilt || !overviewGrid) return;
    var thumbs = overviewGrid.querySelectorAll(".deck-thumb");
    for (var i = 0; i < thumbs.length; i++) {
      thumbs[i].classList.toggle("is-current", i === currentIndex);
    }
  }

  function goTo(index) {
    var clamped = Math.max(0, Math.min(total - 1, index));
    currentIndex = clamped;
    for (var i = 0; i < slides.length; i++) {
      var active = i === currentIndex;
      slides[i].classList.toggle("is-active", active);
      slides[i].setAttribute("aria-hidden", active ? "false" : "true");
    }
    if (counterEl) {
      counterEl.textContent = formatCounter(currentIndex);
    }
    if (progressFill) {
      progressFill.style.width = (((currentIndex + 1) / total) * 100).toFixed(2) + "%";
    }
    if (prevBtn) prevBtn.disabled = currentIndex === 0;
    if (nextBtn) nextBtn.disabled = currentIndex === total - 1;
    updateNotesContent();
    syncOverviewActive();
    try {
      if (window.history && window.history.replaceState) {
        window.history.replaceState(null, "", "#slide-" + (currentIndex + 1));
      }
    } catch (e) {}
  }

  function setNotes(open) {
    notesOpen = Boolean(open);
    if (notesDrawer) notesDrawer.hidden = !notesOpen;
    if (notesBtn) notesBtn.setAttribute("aria-pressed", String(notesOpen));
    updateNotesContent();
    fitStage();
  }

  function setOverview(open) {
    overviewOpen = Boolean(open);
    if (overviewOpen) buildOverviewGrid();
    if (overviewModal) overviewModal.hidden = !overviewOpen;
    if (overviewBtn) overviewBtn.setAttribute("aria-pressed", String(overviewOpen));
    if (overviewOpen) {
      syncOverviewActive();
      requestAnimationFrame(resizeOverviewThumbs);
    }
  }

  function toggleFullscreen() {
    try {
      if (document.fullscreenElement) {
        if (document.exitFullscreen) {
          Promise.resolve(document.exitFullscreen()).catch(function () {});
        }
      } else if (document.documentElement.requestFullscreen) {
        Promise.resolve(document.documentElement.requestFullscreen()).catch(function () {});
      }
    } catch (e) {}
  }

  if (prevBtn) {
    prevBtn.addEventListener("click", function () {
      goTo(currentIndex - 1);
      prevBtn.blur();
    });
  }
  if (nextBtn) {
    nextBtn.addEventListener("click", function () {
      goTo(currentIndex + 1);
      nextBtn.blur();
    });
  }
  if (notesBtn) {
    notesBtn.addEventListener("click", function () {
      setNotes(!notesOpen);
      notesBtn.blur();
    });
  }
  if (notesClose) {
    notesClose.addEventListener("click", function () {
      setNotes(false);
    });
  }
  if (overviewBtn) {
    overviewBtn.addEventListener("click", function () {
      setOverview(!overviewOpen);
      overviewBtn.blur();
    });
  }
  if (overviewClose) {
    overviewClose.addEventListener("click", function () {
      setOverview(false);
    });
  }
  if (fullscreenBtn) {
    fullscreenBtn.addEventListener("click", function () {
      toggleFullscreen();
      fullscreenBtn.blur();
    });
  }

  document.addEventListener("fullscreenchange", function () {
    if (fullscreenBtn) {
      fullscreenBtn.setAttribute("aria-pressed", String(Boolean(document.fullscreenElement)));
    }
    fitStage();
  });

  document.addEventListener("keydown", function (event) {
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    var target = event.target;
    if (
      target &&
      (target.tagName === "INPUT" ||
        target.tagName === "TEXTAREA" ||
        target.tagName === "SELECT" ||
        target.isContentEditable)
    ) {
      return;
    }
    var code = event.code || "";
    var key = event.key || "";

    if (code === "Escape" || key === "Escape") {
      if (overviewOpen) {
        event.preventDefault();
        setOverview(false);
      } else if (notesOpen) {
        event.preventDefault();
        setNotes(false);
      }
      return;
    }

    if (code === "KeyS" || key === "s" || key === "S") {
      event.preventDefault();
      setNotes(!notesOpen);
      return;
    }
    if (code === "KeyO" || key === "o" || key === "O") {
      event.preventDefault();
      setOverview(!overviewOpen);
      return;
    }
    if (code === "KeyF" || key === "f" || key === "F") {
      event.preventDefault();
      toggleFullscreen();
      return;
    }

    if (overviewOpen) return;

    if (
      code === "ArrowRight" ||
      code === "Space" ||
      code === "PageDown" ||
      key === "ArrowRight" ||
      key === " " ||
      key === "PageDown"
    ) {
      event.preventDefault();
      goTo(currentIndex + 1);
    } else if (
      code === "ArrowLeft" ||
      code === "PageUp" ||
      key === "ArrowLeft" ||
      key === "PageUp"
    ) {
      event.preventDefault();
      goTo(currentIndex - 1);
    } else if (code === "Home" || key === "Home") {
      event.preventDefault();
      goTo(0);
    } else if (code === "End" || key === "End") {
      event.preventDefault();
      goTo(total - 1);
    }
  });

  window.addEventListener("resize", function () {
    fitStage();
    resizeOverviewThumbs();
  });
  if (typeof ResizeObserver !== "undefined" && stageViewport) {
    new ResizeObserver(fitStage).observe(stageViewport);
  }

  var initialHash = window.location.hash || "";
  var hashMatch = initialHash.match(/^#(?:slide-)?(\\d+)$/);
  var startIdx = 0;
  if (hashMatch) {
    var parsed = parseInt(hashMatch[1], 10);
    if (!isNaN(parsed) && parsed >= 1 && parsed <= total) {
      startIdx = parsed - 1;
    }
  }
  goTo(startIdx);
  fitStage();
})();
""".strip()


def _compile_reveal(manifest: dict[str, Any], out_path: Path) -> list[Path]:
    title = html.escape(str(manifest.get("title", "Untitled Deck")))
    theme_mode = _resolve_theme_mode(manifest.get("theme", "default"))
    custom_css = str(manifest.get("custom_css") or "").strip()
    custom_css_block = f"\n/* Custom CSS */\n{custom_css}" if custom_css else ""
    slides = manifest["slides"]
    total = len(slides)
    initial_counter = f"01 / {total:02d}"
    initial_pct = f"{(100.0 / max(1, total)):.2f}%"

    sections: list[str] = []
    for idx, slide in enumerate(slides):
        layout = html.escape(str(slide["layout"]))
        inner = _render_slide_html_inner(slide)
        notes = slide.get("notes")
        notes_html = (
            f'\n          <aside class="notes">{html.escape(notes.strip())}</aside>'
            if isinstance(notes, str) and notes.strip()
            else ""
        )
        active_cls = " is-active" if idx == 0 else ""
        aria_hidden = "false" if idx == 0 else "true"
        sections.append(
            f'          <section data-auto-animate class="deck-slide layout-{layout}{active_cls}" '
            f'data-layout="{layout}" data-slide-index="{idx}" aria-hidden="{aria_hidden}">\n'
            f"            {inner}{notes_html}\n"
            f"          </section>"
        )

    doc = (
        f'<!DOCTYPE html>\n'
        f'<html lang="en">\n'
        f'<head>\n'
        f'  <meta charset="utf-8" />\n'
        f'  <meta name="viewport" content="width=device-width, initial-scale=1.0" />\n'
        f'  <title>{title}</title>\n'
        f'  <style>\n'
        f'{_SHARED_DECK_CSS}\n'
        f'{_REVEAL_PLAYER_CSS}{custom_css_block}\n'
        f'  </style>\n'
        f'</head>\n'
        f'<body data-deck-theme="{theme_mode}">\n'
        f'  <div class="reveal deck-player" data-deck-theme="{theme_mode}" data-slide-count="{total}">\n'
        f'    <main class="deck-stage" id="deck-stage">\n'
        f'      <div class="slides deck-stage-viewport" id="deck-stage-viewport">\n'
        f'        <div class="deck-stage-canvas" id="deck-stage-canvas">\n'
        f'{chr(10).join(sections)}\n'
        f'        </div>\n'
        f'      </div>\n'
        f'    </main>\n'
        f'    <aside class="deck-notes-drawer" id="deck-notes-drawer" hidden aria-label="Presenter Notes">\n'
        f'      <div class="deck-notes-header">\n'
        f'        <span class="deck-notes-title">Presenter Notes</span>\n'
        f'        <span class="deck-notes-slide-ref" id="deck-notes-slide-ref">{initial_counter}</span>\n'
        f'        <button type="button" class="deck-hud-btn" id="deck-notes-close" aria-label="Close presenter notes">Close (S)</button>\n'
        f'      </div>\n'
        f'      <div class="deck-notes-body" id="deck-notes-body"></div>\n'
        f'    </aside>\n'
        f'    <div class="deck-overview" id="deck-overview" hidden role="dialog" aria-modal="true" aria-label="Slide Overview">\n'
        f'      <div class="deck-overview-header">\n'
        f'        <span class="deck-overview-title">Slide Overview — {title}</span>\n'
        f'        <button type="button" class="deck-hud-btn" id="deck-overview-close" aria-label="Close overview">Close (O)</button>\n'
        f'      </div>\n'
        f'      <div class="deck-overview-grid" id="deck-overview-grid"></div>\n'
        f'    </div>\n'
        f'    <footer class="deck-hud" aria-label="Presentation Controls">\n'
        f'      <div class="deck-hud-progress" aria-hidden="true">\n'
        f'        <div class="deck-hud-progress-fill" id="deck-progress-fill" style="width: {initial_pct}"></div>\n'
        f'      </div>\n'
        f'      <div class="deck-hud-bar">\n'
        f'        <div class="deck-hud-left">\n'
        f'          <span class="deck-hud-counter" id="deck-counter">{initial_counter}</span>\n'
        f'          <span class="deck-hud-title">{title}</span>\n'
        f'        </div>\n'
        f'        <div class="deck-hud-controls">\n'
        f'          <button type="button" class="deck-hud-btn" id="deck-prev-btn" aria-label="Previous slide" title="Previous (ArrowLeft / PageUp)">&larr;</button>\n'
        f'          <button type="button" class="deck-hud-btn" id="deck-next-btn" aria-label="Next slide" title="Next (ArrowRight / Space / PageDown)">&rarr;</button>\n'
        f'          <span class="deck-hud-sep" aria-hidden="true"></span>\n'
        f'          <button type="button" class="deck-hud-btn" id="deck-notes-btn" aria-pressed="false" title="Toggle Presenter Notes (S)">S Notes</button>\n'
        f'          <button type="button" class="deck-hud-btn" id="deck-overview-btn" aria-pressed="false" title="Toggle Slide Overview (O)">O Overview</button>\n'
        f'          <button type="button" class="deck-hud-btn" id="deck-fullscreen-btn" aria-pressed="false" title="Toggle Fullscreen (F)">F Fullscreen</button>\n'
        f'        </div>\n'
        f'      </div>\n'
        f'    </footer>\n'
        f'  </div>\n'
        f'  <script>\n'
        f'{_REVEAL_PLAYER_JS}\n'
        f'  </script>\n'
        f'</body>\n'
        f'</html>\n'
    )
    index_file = out_path / "index.html"
    index_file.write_text(doc, encoding="utf-8")
    return [index_file]


def _compile_marp(manifest: dict[str, Any], out_path: Path) -> list[Path]:
    title = str(manifest.get("title", "Untitled Deck"))
    theme = str(manifest.get("theme", "default"))
    theme_mode = _resolve_theme_mode(theme)
    slides = manifest["slides"]
    custom_css = str(manifest.get("custom_css") or "").strip()

    style_lines: list[str] = [
        "style: |",
        "  section {",
        "    padding: 56px 72px;",
        "    font-family: Inter, sans-serif;",
        "  }",
    ]
    if custom_css:
        for line in custom_css.splitlines():
            style_lines.append(f"  {line}" if line.strip() else "")

    md_parts: list[str] = [
        "---",
        "marp: true",
        f"theme: {theme}",
        "paginate: true",
        "size: 16:9",
        f"title: {json.dumps(title)}",
        *style_lines,
        "---",
        "",
    ]

    for idx, slide in enumerate(slides):
        if idx > 0:
            md_parts.extend(["---", ""])
        md_parts.append(f"<!-- _class: {slide['layout']} -->")
        md_parts.extend(_render_slide_markdown_body(slide))
        notes = slide.get("notes")
        if isinstance(notes, str) and notes.strip():
            md_parts.extend(["", "<!--", notes.strip(), "-->"])
        md_parts.append("")

    slides_file = out_path / "slides.md"
    slides_file.write_text("\n".join(md_parts), encoding="utf-8")

    # Standalone 1280x720 HTML preview for offline verification & inspection
    custom_css_block = f"\n/* Custom CSS */\n{custom_css}" if custom_css else ""
    sections = []
    for slide in slides:
        layout = html.escape(str(slide["layout"]))
        inner = _render_slide_html_inner(slide)
        sections.append(
            f'  <section class="deck-slide marp-slide layout-{layout}" data-layout="{layout}">\n'
            f"    {inner}\n"
            f"  </section>"
        )
    preview_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{html.escape(title)} — Marp Preview</title>
  <style>
{_SHARED_DECK_CSS}
body {{ display: flex; flex-direction: column; align-items: center; gap: 32px; padding: 32px 0; }}{custom_css_block}
  </style>
</head>
<body data-deck-theme="{theme_mode}">
{chr(10).join(sections)}
</body>
</html>
"""
    preview_file = out_path / "deck.html"
    preview_file.write_text(preview_doc, encoding="utf-8")
    return [slides_file, preview_file]


def _slide_has_mermaid(slide: dict[str, Any]) -> bool:
    """Return True if a slide defines Mermaid code or visual.type == 'mermaid'."""
    if isinstance(slide.get("mermaid"), str) and slide["mermaid"].strip():
        return True
    visual = slide.get("visual")
    if isinstance(visual, dict) and str(visual.get("type", "")).strip().lower() == "mermaid":
        return True
    code = slide.get("code")
    if isinstance(code, dict) and str(code.get("language", "")).strip().lower() == "mermaid":
        return True
    return False


def _extract_slide_mermaid(slide: dict[str, Any]) -> str:
    """Extract Mermaid diagram source text from a slide if present."""
    mermaid = slide.get("mermaid")
    if isinstance(mermaid, str) and mermaid.strip():
        return mermaid.strip()
    visual = slide.get("visual")
    if isinstance(visual, dict) and str(visual.get("type", "")).strip().lower() == "mermaid":
        for key in ("code", "source", "diagram", "content", "mermaid"):
            val = visual.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    code = slide.get("code")
    if isinstance(code, dict) and str(code.get("language", "")).strip().lower() == "mermaid":
        return str(code.get("content", "")).strip()
    return ""


def _normalize_slide_for_pptx(slide: dict[str, Any], index: int) -> dict[str, Any]:
    """Normalize a manifest slide dictionary for PptxGenJS serialization."""
    slide_id = str(slide.get("id") or f"slide-{index + 1}")
    bullets = [
        str(item).strip()
        for item in (slide.get("bullets") or [])
        if isinstance(item, (str, int, float)) and str(item).strip()
    ]
    metrics: list[dict[str, str]] = []
    for metric in slide.get("metrics") or []:
        if isinstance(metric, dict):
            metrics.append(
                {
                    "value": str(metric.get("value", "")).strip(),
                    "label": str(metric.get("label", "")).strip(),
                    "delta": str(metric.get("delta", "")).strip(),
                }
            )
    cards: list[dict[str, str]] = []
    for card in slide.get("cards") or []:
        if isinstance(card, dict):
            cards.append(
                {
                    "title": str(card.get("title") or card.get("label") or "").strip(),
                    "description": str(card.get("description") or card.get("detail") or "").strip(),
                }
            )
        elif isinstance(card, str) and card.strip():
            cards.append({"title": card.strip(), "description": ""})

    milestones: list[dict[str, str]] = []
    for ms in slide.get("milestones") or []:
        if isinstance(ms, dict):
            milestones.append(
                {
                    "date": str(ms.get("date") or ms.get("phase") or "").strip(),
                    "label": str(ms.get("title") or ms.get("label") or "").strip(),
                }
            )
        elif isinstance(ms, str) and ms.strip():
            milestones.append({"date": "", "label": ms.strip()})

    columns: list[dict[str, Any]] = []
    for idx_col, col in enumerate(slide.get("columns") or []):
        if isinstance(col, dict):
            items = col.get("items")
            col_items = (
                [str(x).strip() for x in items if str(x).strip()]
                if isinstance(items, list)
                else ([str(col.get("body", "")).strip()] if str(col.get("body", "")).strip() else [])
            )
            columns.append(
                {
                    "title": str(col.get("title") or f"Column {idx_col + 1}").strip(),
                    "items": col_items,
                }
            )
        elif isinstance(col, list):
            columns.append(
                {
                    "title": f"Column {idx_col + 1}",
                    "items": [str(x).strip() for x in col if str(x).strip()],
                }
            )
        elif isinstance(col, str) and col.strip():
            columns.append({"title": f"Column {idx_col + 1}", "items": [col.strip()]})

    code_val = slide.get("code")
    code_text = ""
    if isinstance(code_val, dict):
        code_text = str(code_val.get("content", "")).rstrip()
    elif isinstance(code_val, str):
        code_text = code_val.rstrip()

    cta_val = slide.get("cta")
    cta_text = ""
    if isinstance(cta_val, dict) and cta_val.get("label"):
        cta_text = str(cta_val["label"]).strip()
    elif isinstance(cta_val, str):
        cta_text = cta_val.strip()

    custom_html = str(slide.get("custom_html") or slide.get("customHtml") or "").strip()
    custom_markdown = str(slide.get("custom_markdown") or slide.get("customMarkdown") or "").strip()
    custom_text = _extract_custom_slide_text(slide)

    return {
        "id": slide_id,
        "layout": str(slide.get("layout", "split-40-60")),
        "title": str(slide.get("title", "")).strip(),
        "subtitle": str(slide.get("subtitle", "")).strip(),
        "body": str(slide.get("body", "")).strip(),
        "bullets": bullets,
        "metrics": metrics,
        "cards": cards,
        "milestones": milestones,
        "columns": columns,
        "code": code_text,
        "mermaid": _extract_slide_mermaid(slide),
        "hasMermaid": _slide_has_mermaid(slide),
        "cta": cta_text,
        "notes": str(slide.get("notes", "")).strip(),
        "customHtml": custom_html,
        "customMarkdown": custom_markdown,
        "customText": custom_text,
    }


def _render_export_pptx_mjs(manifest: dict[str, Any]) -> str:
    """Generate a PptxGenJS ESM script compiling all slides into <slug>.pptx."""
    title = str(manifest.get("title", "Untitled Deck")).strip() or "Untitled Deck"
    subtitle = str(manifest.get("subtitle", "")).strip()
    author = str(manifest.get("author", "")).strip()
    theme_name = str(manifest.get("theme", "default")).strip()
    custom_css = str(manifest.get("custom_css") or "").strip()
    slug = _slugify(title)
    output_pptx = f"{slug}.pptx"

    slides_raw = manifest.get("slides") or []
    normalized_slides = [
        _normalize_slide_for_pptx(slide, idx) for idx, slide in enumerate(slides_raw)
    ]

    mermaid_entries = [
        {
            "slideIndex": idx,
            "slideNumber": idx + 1,
            "slideId": item["id"],
            "title": item["title"],
            "mermaidSource": item["mermaid"],
            "converter": "@excalidraw/mermaid-to-excalidraw",
            "excalidrawTarget": f"diagrams/{_slugify(item['id'])}.excalidraw.json",
        }
        for idx, item in enumerate(normalized_slides)
        if item["hasMermaid"]
    ]

    mermaid_section = ""
    if mermaid_entries:
        mermaid_section = f"""
// ---------------------------------------------------------------------------
// @excalidraw/mermaid-to-excalidraw conversion helper comments & metadata
// Convert Mermaid slide visuals to editable Excalidraw scenes before PPTX embed:
//   npm install @excalidraw/mermaid-to-excalidraw
//   import {{ parseMermaidToExcalidraw }} from "@excalidraw/mermaid-to-excalidraw";
//   const {{ elements, files }} = await parseMermaidToExcalidraw(entry.mermaidSource);
// ---------------------------------------------------------------------------
export const MERMAID_EXCALIDRAW_METADATA = {json.dumps({"converter": "@excalidraw/mermaid-to-excalidraw", "diagrams": mermaid_entries}, indent=2)};

export async function convertMermaidToExcalidraw(diagrams = MERMAID_EXCALIDRAW_METADATA.diagrams) {{
  let parseMermaidToExcalidraw;
  try {{
    ({{ parseMermaidToExcalidraw }} = await import("@excalidraw/mermaid-to-excalidraw"));
  }} catch {{
    return [];
  }}
  const converted = [];
  for (const item of diagrams) {{
    if (!item.mermaidSource) continue;
    const scene = await parseMermaidToExcalidraw(item.mermaidSource);
    converted.push({{ ...item, scene }});
  }}
  return converted;
}}
"""

    mermaid_slide_js = ""
    if mermaid_entries:
        mermaid_slide_js = """
    if (slideData.hasMermaid && cursorY < 6.5) {
      const diagH = Math.min(1.3, 6.9 - cursorY);
      slide.addShape(pptx.ShapeType.roundRect, {
        x: 0.75,
        y: cursorY,
        w: 11.83,
        h: diagH,
        fill: { color: THEME.surface },
        line: { color: THEME.accent, pt: 1 },
        rectRadius: 0.06,
      });
      const label = slideData.mermaid
        ? `Mermaid (${MERMAID_EXCALIDRAW_METADATA.converter}):\\n${slideData.mermaid}`
        : `Mermaid Diagram (${MERMAID_EXCALIDRAW_METADATA.converter})`;
      slide.addText(label, {
        x: 0.95,
        y: cursorY + 0.1,
        w: 11.43,
        h: diagH - 0.2,
        fontFace: "Courier New",
        fontSize: 11,
        color: THEME.accent,
        valign: "top",
      });
      cursorY += diagH + 0.15;
    }"""

    palette = _theme_palette_for_pptx(theme_name)

    return f"""// Generated by brickai.studios.deck_builder — PptxGenJS native PowerPoint exporter
import {{ pathToFileURL }} from "node:url";
import PptxGenJS from "pptxgenjs";

export const DECK_TITLE = {json.dumps(title)};
export const DECK_SLUG = {json.dumps(slug)};
export const OUTPUT_PPTX = {json.dumps(output_pptx)};
export const DECK_METADATA = {json.dumps({"title": title, "subtitle": subtitle, "author": author, "theme": theme_name, "aspect_ratio": str(manifest.get("aspect_ratio", "16:9"))}, indent=2)};
export const THEME = {json.dumps(palette, indent=2)};
export const CUSTOM_CSS = {json.dumps(custom_css)};
export const SLIDES = {json.dumps(normalized_slides, indent=2)};
{mermaid_section}
export async function exportPptx(fileName = OUTPUT_PPTX) {{
  const pptx = new PptxGenJS();
  pptx.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in (16:9)
  pptx.title = DECK_TITLE;
  if (DECK_METADATA.author) pptx.author = DECK_METADATA.author;
  if (DECK_METADATA.subtitle) pptx.subject = DECK_METADATA.subtitle;

  for (const slideData of SLIDES) {{
    const slide = pptx.addSlide();
    slide.background = {{ color: THEME.bg }};
    let cursorY = slideData.layout === "cover-hero" ? 2.1 : 0.55;

    if (slideData.title) {{
      const isCover = slideData.layout === "cover-hero";
      slide.addText(slideData.title, {{
        x: 0.75,
        y: cursorY,
        w: 11.83,
        h: isCover ? 1.1 : 0.85,
        fontFace: THEME.font,
        fontSize: isCover ? 40 : 28,
        bold: true,
        color: THEME.fg,
      }});
      cursorY += isCover ? 1.15 : 0.95;
    }}

    if (slideData.subtitle) {{
      slide.addText(slideData.subtitle, {{
        x: 0.75,
        y: cursorY,
        w: 11.83,
        h: 0.55,
        fontFace: THEME.font,
        fontSize: 18,
        color: THEME.muted,
      }});
      cursorY += 0.65;
    }}

    if (slideData.body) {{
      slide.addText(slideData.body, {{
        x: 0.75,
        y: cursorY,
        w: 11.83,
        h: 0.85,
        fontFace: THEME.font,
        fontSize: 16,
        color: THEME.fg,
        valign: "top",
      }});
      cursorY += 0.95;
    }}

    if (slideData.layout === "custom" && slideData.customText && !slideData.body && cursorY < 6.4) {{
      const customH = Math.min(2.6, 6.75 - cursorY);
      slide.addShape(pptx.ShapeType.roundRect, {{
        x: 0.75,
        y: cursorY,
        w: 11.83,
        h: customH,
        fill: {{ color: THEME.surface }},
        line: {{ color: THEME.accent, pt: 1 }},
        rectRadius: 0.08,
      }});
      slide.addText(slideData.customText, {{
        x: 0.95,
        y: cursorY + 0.14,
        w: 11.43,
        h: customH - 0.28,
        fontFace: THEME.font,
        fontSize: 15,
        color: THEME.fg,
        valign: "top",
      }});
      cursorY += customH + 0.2;
    }}

    if (Array.isArray(slideData.bullets) && slideData.bullets.length > 0) {{
      const bulletRuns = slideData.bullets.map((text) => ({{
        text,
        options: {{ bullet: true, breakLine: true }},
      }}));
      const boxH = Math.min(2.6, Math.max(0.9, slideData.bullets.length * 0.45 + 0.25));
      slide.addText(bulletRuns, {{
        x: 0.75,
        y: cursorY,
        w: 11.83,
        h: boxH,
        fontFace: THEME.font,
        fontSize: 16,
        color: THEME.fg,
        valign: "top",
      }});
      cursorY += boxH + 0.2;
    }}

    if (Array.isArray(slideData.metrics) && slideData.metrics.length > 0 && cursorY < 6.4) {{
      const count = slideData.metrics.length;
      const gap = 0.28;
      const cardW = (11.83 - gap * (count - 1)) / count;
      const cardH = Math.min(1.9, 6.75 - cursorY);
      slideData.metrics.forEach((metric, idx) => {{
        const x = 0.75 + idx * (cardW + gap);
        slide.addShape(pptx.ShapeType.roundRect, {{
          x,
          y: cursorY,
          w: cardW,
          h: cardH,
          fill: {{ color: THEME.surface }},
          line: {{ color: THEME.muted, pt: 1 }},
          rectRadius: 0.08,
        }});
        slide.addText(
          [
            {{ text: metric.value || "-", options: {{ fontSize: 32, bold: true, color: THEME.accent, breakLine: true }} }},
            {{ text: metric.label || "", options: {{ fontSize: 14, color: THEME.fg, breakLine: Boolean(metric.delta) }} }},
            ...(metric.delta ? [{{ text: metric.delta, options: {{ fontSize: 12, color: THEME.muted }} }}] : []),
          ],
          {{ x: x + 0.2, y: cursorY + 0.18, w: cardW - 0.4, h: cardH - 0.36, fontFace: THEME.font, valign: "middle" }}
        );
      }});
      cursorY += cardH + 0.25;
    }}

    if (Array.isArray(slideData.cards) && slideData.cards.length > 0 && cursorY < 6.3) {{
      const count = slideData.cards.length;
      const gap = 0.24;
      const cardW = (11.83 - gap * (count - 1)) / count;
      const cardH = Math.min(1.65, 6.8 - cursorY);
      slideData.cards.forEach((card, idx) => {{
        const x = 0.75 + idx * (cardW + gap);
        slide.addShape(pptx.ShapeType.roundRect, {{
          x,
          y: cursorY,
          w: cardW,
          h: cardH,
          fill: {{ color: THEME.surface }},
          line: {{ color: THEME.muted, pt: 1 }},
          rectRadius: 0.08,
        }});
        slide.addText(
          [
            {{ text: card.title || "", options: {{ fontSize: 15, bold: true, color: THEME.fg, breakLine: Boolean(card.description) }} }},
            ...(card.description ? [{{ text: card.description, options: {{ fontSize: 12, color: THEME.muted }} }}] : []),
          ],
          {{ x: x + 0.18, y: cursorY + 0.15, w: cardW - 0.36, h: cardH - 0.3, fontFace: THEME.font, valign: "top" }}
        );
      }});
      cursorY += cardH + 0.2;
    }}

    if (Array.isArray(slideData.milestones) && slideData.milestones.length > 0 && cursorY < 6.3) {{
      const count = slideData.milestones.length;
      const gap = 0.24;
      const cardW = (11.83 - gap * (count - 1)) / count;
      const cardH = Math.min(1.5, 6.8 - cursorY);
      slideData.milestones.forEach((ms, idx) => {{
        const x = 0.75 + idx * (cardW + gap);
        slide.addShape(pptx.ShapeType.roundRect, {{
          x,
          y: cursorY,
          w: cardW,
          h: cardH,
          fill: {{ color: THEME.surface }},
          line: {{ color: THEME.accent, pt: 1 }},
          rectRadius: 0.08,
        }});
        slide.addText(
          [
            ...(ms.date ? [{{ text: ms.date, options: {{ fontSize: 13, bold: true, color: THEME.accent, breakLine: true }} }}] : []),
            {{ text: ms.label || "", options: {{ fontSize: 13, color: THEME.fg }} }},
          ],
          {{ x: x + 0.16, y: cursorY + 0.14, w: cardW - 0.32, h: cardH - 0.28, fontFace: THEME.font, valign: "middle" }}
        );
      }});
      cursorY += cardH + 0.2;
    }}

    if (Array.isArray(slideData.columns) && slideData.columns.length > 0 && cursorY < 6.3) {{
      const count = slideData.columns.length;
      const gap = 0.24;
      const colW = (11.83 - gap * (count - 1)) / count;
      const colH = Math.min(2.4, 6.8 - cursorY);
      slideData.columns.forEach((col, idx) => {{
        const x = 0.75 + idx * (colW + gap);
        slide.addShape(pptx.ShapeType.roundRect, {{
          x,
          y: cursorY,
          w: colW,
          h: colH,
          fill: {{ color: THEME.surface }},
          line: {{ color: THEME.muted, pt: 1 }},
          rectRadius: 0.08,
        }});
        const runs = [
          {{ text: col.title || "", options: {{ fontSize: 15, bold: true, color: THEME.accent, breakLine: col.items.length > 0 }} }},
          ...col.items.map((item, i) => ({{
            text: item,
            options: {{ fontSize: 12, color: THEME.fg, bullet: true, breakLine: i < col.items.length - 1 }},
          }})),
        ];
        slide.addText(runs, {{
          x: x + 0.18,
          y: cursorY + 0.14,
          w: colW - 0.36,
          h: colH - 0.28,
          fontFace: THEME.font,
          valign: "top",
        }});
      }});
      cursorY += colH + 0.2;
    }}

    if (slideData.code && cursorY < 6.4) {{
      const codeH = Math.min(1.5, 6.85 - cursorY);
      slide.addShape(pptx.ShapeType.roundRect, {{
        x: 0.75,
        y: cursorY,
        w: 11.83,
        h: codeH,
        fill: {{ color: THEME.codeBg }},
        line: {{ color: THEME.muted, pt: 0.75 }},
        rectRadius: 0.06,
      }});
      slide.addText(slideData.code, {{
        x: 0.95,
        y: cursorY + 0.12,
        w: 11.43,
        h: codeH - 0.24,
        fontFace: "Courier New",
        fontSize: 11,
        color: THEME.codeFg,
        valign: "top",
      }});
      cursorY += codeH + 0.2;
    }}
{mermaid_slide_js}
    if (slideData.cta && cursorY < 6.8) {{
      slide.addShape(pptx.ShapeType.roundRect, {{
        x: 0.75,
        y: cursorY,
        w: 4.2,
        h: 0.6,
        fill: {{ color: THEME.accent }},
        rectRadius: 0.08,
      }});
      slide.addText(slideData.cta, {{
        x: 0.85,
        y: cursorY + 0.05,
        w: 4.0,
        h: 0.5,
        fontFace: THEME.font,
        fontSize: 15,
        bold: true,
        color: "FFFFFF",
        align: "center",
        valign: "middle",
      }});
    }}

    if (slideData.notes) {{
      slide.addNotes(slideData.notes);
    }}
  }}

  await pptx.writeFile({{ fileName }});
  return fileName;
}}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {{
  exportPptx(process.argv[2] || OUTPUT_PPTX).catch((err) => {{
    console.error(err);
    process.exit(1);
  }});
}}
"""


def _load_manifest_arg(
    manifest_path_or_dict: Path | str | dict[str, Any] | None,
    root: Path | str | None,
) -> tuple[dict[str, Any], Path | None]:
    if isinstance(manifest_path_or_dict, dict):
        return dict(manifest_path_or_dict), None
    if isinstance(manifest_path_or_dict, (str, Path)):
        path = _resolve_path(manifest_path_or_dict, root)
        if path.is_dir():
            path = path / "deck.manifest.json"
        if not path.is_file():
            raise FileNotFoundError(f"Manifest file not found: {path}")
        return json.loads(path.read_text(encoding="utf-8")), path
    raise ValueError("manifest_path_or_dict must be a dict, file path, or directory.")


def build_deck(
    manifest_path_or_dict: Path | str | dict[str, Any] | None = None,
    out_dir: Path | str | None = None,
    engine_override: str | None = None,
    root: Path | str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Compile deck.manifest.json to Slidev, Reveal.js, or Marp artifacts."""
    source = (
        manifest_path_or_dict
        if manifest_path_or_dict is not None
        else (kwargs.get("manifest_path") or kwargs.get("manifest"))
    )
    override = engine_override if engine_override is not None else kwargs.get("engine")

    manifest, source_path = _load_manifest_arg(source, root)
    if override:
        manifest["engine"] = override

    engine = str(manifest.get("engine", "marp"))
    validation = validate_deck_manifest(manifest)
    if not validation["ok"]:
        return {
            "ok": False,
            "engine": engine,
            "files": [],
            "warnings": validation["warnings"],
            "errors": validation["errors"],
        }

    if out_dir is None:
        if source_path is None:
            raise ValueError("out_dir is required when building from an in-memory manifest dict.")
        out_path = source_path.parent / "dist"
    else:
        out_path = _resolve_path(out_dir, root)
    out_path.mkdir(parents=True, exist_ok=True)

    if engine == "slidev":
        written = _compile_slidev(manifest, out_path)
    elif engine == "reveal":
        written = _compile_reveal(manifest, out_path)
    elif engine == "marp":
        written = _compile_marp(manifest, out_path)
    else:
        return {
            "ok": False,
            "engine": engine,
            "files": [],
            "warnings": validation["warnings"],
            "errors": [f"Unsupported engine {engine!r}."],
        }

    pptx_script_file = out_path / "export_pptx.mjs"
    pptx_script_file.write_text(_render_export_pptx_mjs(manifest), encoding="utf-8")
    written.append(pptx_script_file)

    return {
        "ok": True,
        "engine": engine,
        "files": [str(p) for p in written],
        "warnings": validation["warnings"],
        "errors": [],
    }


class _SlideHTMLParser(HTMLParser):
    """Deterministic parser extracting per-slide text, bullets, code lines, and layout."""

    def __init__(self) -> None:
        super().__init__()
        self.slides: list[dict[str, Any]] = []
        self._current: dict[str, Any] | None = None
        self._depth = 0
        self._in_li = False
        self._in_pre = False
        self._in_notes = False
        self._in_ignored_block = False
        self._text_buf: list[str] = []
        self._pre_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        cls = attr_map.get("class") or ""
        if tag == "section":
            if self._current is None:
                self._current = {
                    "layout": attr_map.get("data-layout") or "",
                    "text": "",
                    "bullets": 0,
                    "code_lines": 0,
                    "max_code_line": 0,
                    "forced_overflow": attr_map.get("data-overflow") == "true",
                }
                self._depth = 1
                self._text_buf = []
                return
            self._depth += 1
        if self._current is None:
            return
        if tag in ("style", "script"):
            self._in_ignored_block = True
        elif tag == "aside" and "notes" in cls:
            self._in_notes = True
        elif tag == "li":
            self._current["bullets"] += 1
            self._in_li = True
        elif tag == "pre":
            self._in_pre = True
            self._pre_buf = []

    def handle_endtag(self, tag: str) -> None:
        if self._current is None:
            return
        if tag in ("style", "script"):
            self._in_ignored_block = False
        elif tag == "section":
            self._depth -= 1
            if self._depth <= 0:
                self._current["text"] = " ".join(self._text_buf)
                self.slides.append(self._current)
                self._current = None
                self._depth = 0
        elif tag == "aside":
            self._in_notes = False
        elif tag == "li":
            self._in_li = False
        elif tag == "pre" and self._in_pre:
            self._in_pre = False
            raw = "".join(self._pre_buf)
            lines = raw.splitlines()
            self._current["code_lines"] += len(lines)
            if lines:
                self._current["max_code_line"] = max(
                    self._current["max_code_line"], max(len(ln) for ln in lines)
                )

    def handle_data(self, data: str) -> None:
        if self._current is None or self._in_notes or self._in_ignored_block:
            return
        if self._in_pre:
            self._pre_buf.append(data)
        else:
            self._text_buf.append(data)


def _playwright_dom_check(html_path: Path) -> list[dict[str, Any]] | None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT})
            page.goto(html_path.resolve().as_uri(), wait_until="load")
            results = page.evaluate(
                """() => {
                    const sections = Array.from(document.querySelectorAll('section'));
                    return sections.map((sec, idx) => ({
                        slide_index: idx,
                        scroll_height: sec.scrollHeight,
                        client_height: sec.clientHeight,
                        scroll_width: sec.scrollWidth,
                        client_width: sec.clientWidth,
                        overflow_y: sec.scrollHeight > sec.clientHeight + 2,
                        overflow_x: sec.scrollWidth > sec.clientWidth + 2,
                    }));
                }"""
            )
            browser.close()
            return results
    except Exception:
        return None


def _estimate_slide_height_px(words: int, bullets: int, code_lines: int) -> int:
    # Approximate 1280x720 content height with 46px title + ~11 words/line at 22px font
    text_lines = max(1, (words + 10) // 11)
    return 72 + text_lines * 34 + bullets * 16 + code_lines * 24


def _deterministic_overflow_check(
    html_path: Path | None,
    manifest: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    defects: list[dict[str, Any]] = []
    if html_path is not None and html_path.is_file():
        parser = _SlideHTMLParser()
        parser.feed(html_path.read_text(encoding="utf-8"))
        for idx, slide in enumerate(parser.slides):
            words = _count_words(slide["text"])
            bullets = slide["bullets"]
            code_lines = slide["code_lines"]
            max_code_line = slide["max_code_line"]
            est_height = _estimate_slide_height_px(words, bullets, code_lines)
            if (
                slide["forced_overflow"]
                or words > WORD_FAIL_THRESHOLD
                or bullets > 6
                or code_lines > 14
                or max_code_line > 90
                or est_height > VIEWPORT_HEIGHT - 96
            ):
                defects.append(
                    {
                        "slide_index": idx,
                        "code": "DOM_OVERFLOW",
                        "severity": "error",
                        "message": (
                            f"Slide {idx + 1} overflows 1280x720 safe bounds "
                            f"(words={words}, bullets={bullets}, code_lines={code_lines}, est_height={est_height}px)."
                        ),
                        "remediation": (
                            "Split content across two alternating-layout slides, trim to <=50 words, "
                            "and move details to presenter notes."
                        ),
                    }
                )
        return defects

    if manifest is not None and isinstance(manifest.get("slides"), list):
        for idx, slide in enumerate(manifest["slides"]):
            if not isinstance(slide, dict):
                continue
            words = _count_words(_extract_slide_text(slide))
            bullets = len(slide.get("bullets") or []) if isinstance(slide.get("bullets"), list) else 0
            code_val = slide.get("code")
            code_text = (
                str(code_val.get("content", ""))
                if isinstance(code_val, dict)
                else (code_val if isinstance(code_val, str) else "")
            )
            code_lines = len(code_text.splitlines()) if code_text else 0
            est_height = _estimate_slide_height_px(words, bullets, code_lines)
            if words > WORD_FAIL_THRESHOLD or bullets > 6 or code_lines > 14 or est_height > VIEWPORT_HEIGHT - 96:
                defects.append(
                    {
                        "slide_index": idx,
                        "code": "CONTENT_OVERFLOW",
                        "severity": "error",
                        "message": (
                            f"Slide {idx + 1} exceeds 1280x720 content budget "
                            f"(words={words}, bullets={bullets}, est_height={est_height}px)."
                        ),
                        "remediation": "Reduce slide text to <=50 words or split into an alternating layout.",
                    }
                )
    return defects


def verify_deck(
    target_dir_or_manifest: Path | str | dict[str, Any] | None = None,
    out_dir: Path | str | None = None,
    max_iterations: int = MAX_VERIFY_ITERATIONS,
    root: Path | str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Verify manifest rules + 1280x720 DOM/geometry overflow (max_iterations <= 3)."""
    if not isinstance(max_iterations, int) or max_iterations < 1 or max_iterations > MAX_VERIFY_ITERATIONS:
        raise ValueError(f"max_iterations must be an integer between 1 and {MAX_VERIFY_ITERATIONS}.")

    target = (
        target_dir_or_manifest
        if target_dir_or_manifest is not None
        else (kwargs.get("manifest") or kwargs.get("manifest_path") or out_dir)
    )
    if target is None:
        raise ValueError("target_dir_or_manifest is required.")

    manifest: dict[str, Any] | None = None
    html_path: Path | None = None

    if isinstance(target, dict):
        manifest = target
        if out_dir is not None:
            resolved_out = _resolve_path(out_dir, root)
            for candidate in ("index.html", "deck.html"):
                if (resolved_out / candidate).is_file():
                    html_path = resolved_out / candidate
                    break
    else:
        resolved = _resolve_path(target, root)
        if resolved.is_dir():
            manifest_file = resolved / "deck.manifest.json"
            if manifest_file.is_file():
                manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
            for candidate in ("index.html", "deck.html"):
                if (resolved / candidate).is_file():
                    html_path = resolved / candidate
                    break
        elif resolved.is_file():
            if resolved.suffix == ".json":
                manifest = json.loads(resolved.read_text(encoding="utf-8"))
                search_dir = _resolve_path(out_dir, root) if out_dir is not None else resolved.parent
                for candidate in ("index.html", "deck.html"):
                    if (search_dir / candidate).is_file():
                        html_path = search_dir / candidate
                        break
            elif resolved.suffix in {".html", ".htm"}:
                html_path = resolved
                manifest_file = resolved.parent / "deck.manifest.json"
                if manifest_file.is_file():
                    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
        else:
            raise FileNotFoundError(f"Verification target not found: {resolved}")

    defects: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []

    if manifest is not None:
        val = validate_deck_manifest(manifest)
        for err in val["errors"]:
            errors.append(err)
            defects.append(
                {
                    "slide_index": -1,
                    "code": "MANIFEST_VALIDATION",
                    "severity": "error",
                    "message": err,
                    "remediation": "Fix deck.manifest.json layout alternation or word count (<=50 words/slide).",
                }
            )
        for warn in val["warnings"]:
            warnings.append(warn)
            defects.append(
                {
                    "slide_index": -1,
                    "code": "DENSITY_WARNING",
                    "severity": "warning",
                    "message": warn,
                    "remediation": "Trim slide copy toward <=50 words to preserve >=40% whitespace.",
                }
            )

    verifier = "deterministic"
    pw_results = _playwright_dom_check(html_path) if html_path is not None else None
    if pw_results is not None:
        verifier = "playwright"
        for item in pw_results:
            if item["overflow_y"] or item["overflow_x"]:
                msg = (
                    f"Slide {item['slide_index'] + 1} DOM overflow at {VIEWPORT_WIDTH}x{VIEWPORT_HEIGHT} "
                    f"(scroll={item['scroll_width']}x{item['scroll_height']} vs "
                    f"client={item['client_width']}x{item['client_height']})."
                )
                errors.append(msg)
                defects.append(
                    {
                        "slide_index": item["slide_index"],
                        "code": "DOM_OVERFLOW",
                        "severity": "error",
                        "message": msg,
                        "remediation": "Reduce slide content or split into two alternating-layout slides.",
                    }
                )
    else:
        det_defects = _deterministic_overflow_check(html_path, manifest)
        for defect in det_defects:
            if defect not in defects:
                defects.append(defect)
            if defect["severity"] == "error" and defect["message"] not in errors:
                errors.append(defect["message"])

    remediation_hints = list(dict.fromkeys(d["remediation"] for d in defects if d.get("remediation")))
    return {
        "ok": len(errors) == 0,
        "verifier": verifier,
        "viewport": {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
        "max_iterations": max_iterations,
        "iterations_run": 1,
        "defects": defects,
        "remediation_hints": remediation_hints,
        "errors": errors,
        "warnings": warnings,
    }


ALLOWED_EXPORT_FORMATS: tuple[str, ...] = ("pptx", "pdf", "html")
_PPTX_REMEDIATION = (
    "Install Node.js and pptxgenjs (`npm install pptxgenjs`) then run `node export_pptx.mjs`"
)


def _infer_deck_engine(work_dir: Path, manifest_data: dict[str, Any] | None) -> str:
    if isinstance(manifest_data, dict):
        eng = manifest_data.get("engine")
        if isinstance(eng, str) and eng in ALLOWED_ENGINES:
            return eng
    pkg_file = work_dir / "package.json"
    if pkg_file.is_file() and "slidev" in pkg_file.read_text(encoding="utf-8", errors="ignore"):
        return "slidev"
    slides_md = work_dir / "slides.md"
    if slides_md.is_file():
        md_text = slides_md.read_text(encoding="utf-8", errors="ignore")
        if "marp: true" in md_text:
            return "marp"
        return "slidev"
    if (work_dir / "index.html").is_file():
        return "reveal"
    return "marp"


def _resolve_deck_slug(work_dir: Path, manifest_data: dict[str, Any] | None) -> str:
    if isinstance(manifest_data, dict):
        title = manifest_data.get("title")
        if isinstance(title, str) and title.strip():
            return _slugify(title)
    script_path = work_dir / "export_pptx.mjs"
    if script_path.is_file():
        match = re.search(
            r'export\s+const\s+OUTPUT_PPTX\s*=\s*"([^"]+)\.pptx"',
            script_path.read_text(encoding="utf-8", errors="ignore"),
        )
        if match:
            return match.group(1)
    return "deck"


def _is_missing_node_package_stderr(stderr: str, package_hint: str) -> bool:
    lower = (stderr or "").lower()
    if package_hint.lower() not in lower and "could not determine executable" not in lower:
        return False
    return any(
        marker in lower
        for marker in (
            "err_module_not_found",
            "cannot find package",
            "cannot find module",
            "could not determine executable",
            "command not found",
        )
    )


_EMU_PER_INCH = 914400
_XML_INVALID_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_XML_HEADER = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'


def _xml_text(value: Any) -> str:
    """Sanitize XML 1.0 control characters and escape XML special entities."""
    cleaned = _XML_INVALID_CHARS_RE.sub("", str(value or ""))
    return xml_escape(cleaned, {'"': "&quot;", "'": "&apos;"})


def _theme_palette_for_pptx(theme_name: str) -> dict[str, str]:
    if _resolve_theme_mode(theme_name) == "light":
        return {
            "bg": "FAFAF9",
            "surface": "FFFFFF",
            "fg": "18181B",
            "muted": "71717A",
            "accent": "EA580C",
            "codeBg": "F4F4F5",
            "codeFg": "18181B",
            "font": "Inter",
        }
    return {
        "bg": "09090B",
        "surface": "111114",
        "fg": "FAFAFA",
        "muted": "8B8B96",
        "accent": "EA580C",
        "codeBg": "18181B",
        "codeFg": "FAFAFA",
        "font": "Inter",
    }


def _pptx_paragraphs_xml(
    lines: list[tuple[str, int, str, bool, str]],
    *,
    bullet: bool = False,
    align: str = "l",
) -> str:
    """Build DrawingML <a:p> elements from (text, font_pt, color_hex, bold, font_face) rows."""
    p_blocks: list[str] = []
    for raw_text, font_pt, color_hex, bold, font_face in lines:
        sublines = str(raw_text or "").splitlines() or [""]
        for sub in sublines:
            sz = max(800, int(font_pt * 100))
            if bullet:
                p_pr = (
                    f'<a:pPr algn="{align}" marL="228600" indent="-228600">'
                    '<a:buFont typeface="Arial"/><a:buChar char="&#x2022;"/></a:pPr>'
                )
            elif align != "l":
                p_pr = f'<a:pPr algn="{align}"/>'
            else:
                p_pr = ""
            if sub:
                run_xml = (
                    f'<a:r><a:rPr lang="en-US" sz="{sz}" b="{"1" if bold else "0"}" dirty="0">'
                    f'<a:solidFill><a:srgbClr val="{color_hex}"/></a:solidFill>'
                    f'<a:latin typeface="{_xml_text(font_face)}"/></a:rPr>'
                    f'<a:t xml:space="preserve">{_xml_text(sub)}</a:t></a:r>'
                )
            else:
                run_xml = ""
            p_blocks.append(
                f"<a:p>{p_pr}{run_xml}<a:endParaRPr lang=\"en-US\" sz=\"{sz}\"/></a:p>"
            )
    return "".join(p_blocks) or '<a:p><a:endParaRPr lang="en-US" sz="1600"/></a:p>'


def _pptx_shape_xml(
    sp_id: int,
    name: str,
    x_in: float,
    y_in: float,
    w_in: float,
    h_in: float,
    paragraphs_xml: str,
    *,
    fill_hex: str | None = None,
    line_hex: str | None = None,
    round_rect: bool = False,
    valign: str = "t",
) -> str:
    x = int(round(x_in * _EMU_PER_INCH))
    y = int(round(y_in * _EMU_PER_INCH))
    cx = max(1, int(round(w_in * _EMU_PER_INCH)))
    cy = max(1, int(round(h_in * _EMU_PER_INCH)))
    prst = "roundRect" if round_rect else "rect"
    av_lst = '<a:avLst><a:gd name="adj" fmla="val 6000"/></a:avLst>' if round_rect else "<a:avLst/>"
    fill_xml = (
        f'<a:solidFill><a:srgbClr val="{fill_hex}"/></a:solidFill>' if fill_hex else "<a:noFill/>"
    )
    line_xml = (
        f'<a:ln w="12700"><a:solidFill><a:srgbClr val="{line_hex}"/></a:solidFill></a:ln>'
        if line_hex
        else "<a:ln><a:noFill/></a:ln>"
    )
    return (
        "<p:sp>"
        "<p:nvSpPr>"
        f'<p:cNvPr id="{sp_id}" name="{_xml_text(name)}"/>'
        "<p:cNvSpPr/>"
        "<p:nvPr/>"
        "</p:nvSpPr>"
        "<p:spPr>"
        f'<a:xfrm><a:off x="{x}" y="{y}"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
        f'<a:prstGeom prst="{prst}">{av_lst}</a:prstGeom>'
        f"{fill_xml}{line_xml}"
        "</p:spPr>"
        "<p:txBody>"
        f'<a:bodyPr wrap="square" lIns="91440" tIns="45720" rIns="91440" bIns="45720" anchor="{valign}"/>'
        "<a:lstStyle/>"
        f"{paragraphs_xml}"
        "</p:txBody>"
        "</p:sp>"
    )


def _render_stdlib_slide_xml(
    slide_data: dict[str, Any],
    palette: dict[str, str],
    slide_w_in: float,
) -> str:
    shapes: list[str] = []
    sp_id = 2
    margin_x = 0.75
    content_w = max(4.0, slide_w_in - margin_x * 2)
    font = palette["font"]
    is_cover = slide_data["layout"] == "cover-hero"
    cursor_y = 2.1 if is_cover else 0.55

    def next_id() -> int:
        nonlocal sp_id
        current = sp_id
        sp_id += 1
        return current

    if slide_data["title"]:
        title_h = 1.1 if is_cover else 0.85
        title_pt = 40 if is_cover else 28
        shapes.append(
            _pptx_shape_xml(
                next_id(),
                "Title",
                margin_x,
                cursor_y,
                content_w,
                title_h,
                _pptx_paragraphs_xml([(slide_data["title"], title_pt, palette["fg"], True, font)]),
            )
        )
        cursor_y += 1.15 if is_cover else 0.95

    if slide_data["subtitle"]:
        shapes.append(
            _pptx_shape_xml(
                next_id(),
                "Subtitle",
                margin_x,
                cursor_y,
                content_w,
                0.55,
                _pptx_paragraphs_xml([(slide_data["subtitle"], 18, palette["muted"], False, font)]),
            )
        )
        cursor_y += 0.65

    if slide_data["body"]:
        shapes.append(
            _pptx_shape_xml(
                next_id(),
                "Body",
                margin_x,
                cursor_y,
                content_w,
                0.9,
                _pptx_paragraphs_xml([(slide_data["body"], 16, palette["fg"], False, font)]),
            )
        )
        cursor_y += 1.0

    custom_text = str(slide_data.get("customText") or "").strip()
    if slide_data["layout"] == "custom" and custom_text and not slide_data["body"] and cursor_y < 6.4:
        custom_h = min(2.6, 6.75 - cursor_y)
        shapes.append(
            _pptx_shape_xml(
                next_id(),
                "CustomContent",
                margin_x,
                cursor_y,
                content_w,
                custom_h,
                _pptx_paragraphs_xml([(custom_text, 15, palette["fg"], False, font)]),
                fill_hex=palette["surface"],
                line_hex=palette["accent"],
                round_rect=True,
            )
        )
        cursor_y += custom_h + 0.2

    if slide_data["bullets"]:
        bullets = slide_data["bullets"]
        box_h = min(2.6, max(0.9, len(bullets) * 0.45 + 0.25))
        shapes.append(
            _pptx_shape_xml(
                next_id(),
                "Bullets",
                margin_x,
                cursor_y,
                content_w,
                box_h,
                _pptx_paragraphs_xml(
                    [(item, 16, palette["fg"], False, font) for item in bullets],
                    bullet=True,
                ),
            )
        )
        cursor_y += box_h + 0.2

    if slide_data["metrics"] and cursor_y < 6.4:
        metrics = slide_data["metrics"]
        count = len(metrics)
        gap = 0.28
        card_w = (content_w - gap * (count - 1)) / count
        card_h = min(1.9, 6.75 - cursor_y)
        for idx, metric in enumerate(metrics):
            x = margin_x + idx * (card_w + gap)
            rows: list[tuple[str, int, str, bool, str]] = [
                (metric.get("value") or "-", 30, palette["accent"], True, font),
                (metric.get("label") or "", 14, palette["fg"], False, font),
            ]
            if metric.get("delta"):
                rows.append((metric["delta"], 12, palette["muted"], False, font))
            shapes.append(
                _pptx_shape_xml(
                    next_id(),
                    f"MetricCard{idx + 1}",
                    x,
                    cursor_y,
                    card_w,
                    card_h,
                    _pptx_paragraphs_xml(rows),
                    fill_hex=palette["surface"],
                    line_hex=palette["muted"],
                    round_rect=True,
                    valign="ctr",
                )
            )
        cursor_y += card_h + 0.25

    if slide_data["cards"] and cursor_y < 6.3:
        cards = slide_data["cards"]
        count = len(cards)
        gap = 0.24
        card_w = (content_w - gap * (count - 1)) / count
        card_h = min(1.65, 6.8 - cursor_y)
        for idx, card in enumerate(cards):
            x = margin_x + idx * (card_w + gap)
            rows = [(card.get("title") or "", 15, palette["fg"], True, font)]
            if card.get("description"):
                rows.append((card["description"], 12, palette["muted"], False, font))
            shapes.append(
                _pptx_shape_xml(
                    next_id(),
                    f"BentoCard{idx + 1}",
                    x,
                    cursor_y,
                    card_w,
                    card_h,
                    _pptx_paragraphs_xml(rows),
                    fill_hex=palette["surface"],
                    line_hex=palette["muted"],
                    round_rect=True,
                )
            )
        cursor_y += card_h + 0.2

    if slide_data["milestones"] and cursor_y < 6.3:
        milestones = slide_data["milestones"]
        count = len(milestones)
        gap = 0.24
        card_w = (content_w - gap * (count - 1)) / count
        card_h = min(1.5, 6.8 - cursor_y)
        for idx, ms in enumerate(milestones):
            x = margin_x + idx * (card_w + gap)
            rows = []
            if ms.get("date"):
                rows.append((ms["date"], 13, palette["accent"], True, font))
            rows.append((ms.get("label") or "", 13, palette["fg"], False, font))
            shapes.append(
                _pptx_shape_xml(
                    next_id(),
                    f"Milestone{idx + 1}",
                    x,
                    cursor_y,
                    card_w,
                    card_h,
                    _pptx_paragraphs_xml(rows),
                    fill_hex=palette["surface"],
                    line_hex=palette["accent"],
                    round_rect=True,
                    valign="ctr",
                )
            )
        cursor_y += card_h + 0.2

    if slide_data["columns"] and cursor_y < 6.3:
        columns = slide_data["columns"]
        count = len(columns)
        gap = 0.24
        col_w = (content_w - gap * (count - 1)) / count
        col_h = min(2.4, 6.8 - cursor_y)
        for idx, col in enumerate(columns):
            x = margin_x + idx * (col_w + gap)
            rows = [(col.get("title") or "", 15, palette["accent"], True, font)]
            for item in col.get("items") or []:
                rows.append((f"- {item}", 12, palette["fg"], False, font))
            shapes.append(
                _pptx_shape_xml(
                    next_id(),
                    f"Column{idx + 1}",
                    x,
                    cursor_y,
                    col_w,
                    col_h,
                    _pptx_paragraphs_xml(rows),
                    fill_hex=palette["surface"],
                    line_hex=palette["muted"],
                    round_rect=True,
                )
            )
        cursor_y += col_h + 0.2

    if slide_data["code"] and cursor_y < 6.4:
        code_h = min(1.5, 6.85 - cursor_y)
        shapes.append(
            _pptx_shape_xml(
                next_id(),
                "CodeBlock",
                margin_x,
                cursor_y,
                content_w,
                code_h,
                _pptx_paragraphs_xml([(slide_data["code"], 11, palette["codeFg"], False, "Courier New")]),
                fill_hex=palette["codeBg"],
                line_hex=palette["muted"],
                round_rect=True,
            )
        )
        cursor_y += code_h + 0.2

    if slide_data["hasMermaid"] and cursor_y < 6.5:
        diag_h = min(1.3, 6.9 - cursor_y)
        mermaid_label = (
            f"Mermaid:\n{slide_data['mermaid']}" if slide_data["mermaid"] else "Mermaid Diagram"
        )
        shapes.append(
            _pptx_shape_xml(
                next_id(),
                "MermaidDiagram",
                margin_x,
                cursor_y,
                content_w,
                diag_h,
                _pptx_paragraphs_xml([(mermaid_label, 11, palette["accent"], False, "Courier New")]),
                fill_hex=palette["surface"],
                line_hex=palette["accent"],
                round_rect=True,
            )
        )
        cursor_y += diag_h + 0.15

    if slide_data["cta"] and cursor_y < 6.8:
        shapes.append(
            _pptx_shape_xml(
                next_id(),
                "CTA",
                margin_x,
                cursor_y,
                min(4.2, content_w),
                0.6,
                _pptx_paragraphs_xml(
                    [(slide_data["cta"], 15, "FFFFFF", True, font)],
                    align="ctr",
                ),
                fill_hex=palette["accent"],
                round_rect=True,
                valign="ctr",
            )
        )

    return (
        f"{_XML_HEADER}\n"
        '<p:sld xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld>"
        f'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="{palette["bg"]}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        "<p:spTree>"
        "<p:nvGrpSpPr><p:cNvPr id=\"1\" name=\"\"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>"
        "<p:grpSpPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"0\" cy=\"0\"/>"
        "<a:chOff x=\"0\" y=\"0\"/><a:chExt cx=\"0\" cy=\"0\"/></a:xfrm></p:grpSpPr>"
        f"{''.join(shapes)}"
        "</p:spTree>"
        "</p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
        "</p:sld>"
    )


def _render_stdlib_notes_xml(notes_text: str) -> str:
    paragraphs = _pptx_paragraphs_xml([(notes_text, 12, "000000", False, "Arial")])
    return (
        f"{_XML_HEADER}\n"
        '<p:notes xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld><p:spTree>"
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        "<p:sp>"
        '<p:nvSpPr><p:cNvPr id="2" name="Slide Image Placeholder 1"/><p:cNvSpPr><a:spLocks noGrp="1" noRot="1" noChangeAspect="1"/></p:cNvSpPr><p:nvPr><p:ph type="sldImg"/></p:nvPr></p:nvSpPr>'
        "<p:spPr/>"
        "</p:sp>"
        "<p:sp>"
        '<p:nvSpPr><p:cNvPr id="3" name="Notes Placeholder 2"/><p:cNvSpPr><a:spLocks noGrp="1"/></p:cNvSpPr><p:nvPr><p:ph type="body" idx="1"/></p:nvPr></p:nvSpPr>'
        "<p:spPr/>"
        f'<p:txBody><a:bodyPr/><a:lstStyle/>{paragraphs}</p:txBody>'
        "</p:sp>"
        "</p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
        "</p:notes>"
    )


def _write_stdlib_pptx(manifest: dict[str, Any], out_path: Path) -> Path:
    """Write a valid OpenXML .pptx ZIP archive using Python stdlib only."""
    title = str(manifest.get("title") or "Untitled Deck").strip() or "Untitled Deck"
    author = str(manifest.get("author") or "BrickAITools").strip() or "BrickAITools"
    theme_name = str(manifest.get("theme") or "default").strip()
    aspect_ratio = str(manifest.get("aspect_ratio") or "16:9").strip()
    palette = _theme_palette_for_pptx(theme_name)

    slide_w_in, slide_h_in = (10.0, 7.5) if aspect_ratio == "4:3" else (13.333, 7.5)
    slide_cx = int(round(slide_w_in * _EMU_PER_INCH))
    slide_cy = int(round(slide_h_in * _EMU_PER_INCH))

    target = Path(out_path)
    if target.suffix.lower() == ".pptx":
        out_file = target
    else:
        target.mkdir(parents=True, exist_ok=True)
        out_file = target / f"{_slugify(title)}.pptx"
    out_file.parent.mkdir(parents=True, exist_ok=True)

    raw_slides = manifest.get("slides") or []
    if not isinstance(raw_slides, list) or not raw_slides:
        raw_slides = [{"id": "slide-1", "layout": "cover-hero", "title": title}]
    normalized_slides = [
        _normalize_slide_for_pptx(slide, idx)
        for idx, slide in enumerate(raw_slides)
        if isinstance(slide, dict)
    ]
    if not normalized_slides:
        normalized_slides = [_normalize_slide_for_pptx({"layout": "cover-hero", "title": title}, 0)]

    has_notes = any(bool(item["notes"]) for item in normalized_slides)
    slide_count = len(normalized_slides)

    content_types_overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml"/>',
        '<Override PartName="/ppt/slideMasters/slideMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml"/>',
        '<Override PartName="/ppt/slideLayouts/slideLayout1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml"/>',
        '<Override PartName="/ppt/theme/theme1.xml" ContentType="application/vnd.openxmlformats-officedocument.theme+xml"/>',
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>',
        '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>',
    ]
    for i in range(1, slide_count + 1):
        content_types_overrides.append(
            f'<Override PartName="/ppt/slides/slide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
        )
        if normalized_slides[i - 1]["notes"]:
            content_types_overrides.append(
                f'<Override PartName="/ppt/notesSlides/notesSlide{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesSlide+xml"/>'
            )
    if has_notes:
        content_types_overrides.append(
            '<Override PartName="/ppt/notesMasters/notesMaster1.xml" ContentType="application/vnd.openxmlformats-officedocument.presentationml.notesMaster+xml"/>'
        )

    content_types_xml = (
        f"{_XML_HEADER}\n"
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        f"{''.join(content_types_overrides)}"
        "</Types>"
    )

    root_rels_xml = (
        f"{_XML_HEADER}\n"
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="ppt/presentation.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties" Target="docProps/app.xml"/>'
        "</Relationships>"
    )

    core_xml = (
        f"{_XML_HEADER}\n"
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/" '
        'xmlns:dcterms="http://purl.org/dc/terms/" '
        'xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
        f"<dc:title>{_xml_text(title)}</dc:title>"
        f"<dc:creator>{_xml_text(author)}</dc:creator>"
        "</cp:coreProperties>"
    )

    app_xml = (
        f"{_XML_HEADER}\n"
        '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
        "<Application>BrickAITools Presentation Studio</Application>"
        f"<Slides>{slide_count}</Slides>"
        "</Properties>"
    )

    pres_rels = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="slideMasters/slideMaster1.xml"/>'
    ]
    sld_id_entries: list[str] = []
    for i in range(1, slide_count + 1):
        rid = f"rId{1 + i}"
        pres_rels.append(
            f'<Relationship Id="{rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="slides/slide{i}.xml"/>'
        )
        sld_id_entries.append(f'<p:sldId id="{255 + i}" r:id="{rid}"/>')
    theme_rid = f"rId{2 + slide_count}"
    pres_rels.append(
        f'<Relationship Id="{theme_rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="theme/theme1.xml"/>'
    )
    notes_master_lst = ""
    if has_notes:
        notes_master_rid = f"rId{3 + slide_count}"
        pres_rels.append(
            f'<Relationship Id="{notes_master_rid}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="notesMasters/notesMaster1.xml"/>'
        )
        notes_master_lst = (
            f'<p:notesMasterIdLst><p:notesMasterId r:id="{notes_master_rid}"/></p:notesMasterIdLst>'
        )

    presentation_rels_xml = (
        f"{_XML_HEADER}\n"
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f"{''.join(pres_rels)}"
        "</Relationships>"
    )

    presentation_xml = (
        f"{_XML_HEADER}\n"
        '<p:presentation xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" saveSubsetFonts="1">'
        '<p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId1"/></p:sldMasterIdLst>'
        f"{notes_master_lst}"
        f'<p:sldIdLst>{"".join(sld_id_entries)}</p:sldIdLst>'
        f'<p:sldSz cx="{slide_cx}" cy="{slide_cy}"/>'
        '<p:notesSz cx="6858000" cy="9144000"/>'
        "<p:defaultTextStyle><a:defPPr><a:defRPr lang=\"en-US\"/></a:defPPr></p:defaultTextStyle>"
        "</p:presentation>"
    )

    theme_xml = (
        f"{_XML_HEADER}\n"
        '<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" name="BrickAI Theme">'
        "<a:themeElements>"
        '<a:clrScheme name="BrickAI">'
        f'<a:dk1><a:srgbClr val="{palette["fg"]}"/></a:dk1>'
        f'<a:lt1><a:srgbClr val="{palette["bg"]}"/></a:lt1>'
        f'<a:dk2><a:srgbClr val="{palette["muted"]}"/></a:dk2>'
        f'<a:lt2><a:srgbClr val="{palette["surface"]}"/></a:lt2>'
        f'<a:accent1><a:srgbClr val="{palette["accent"]}"/></a:accent1>'
        '<a:accent2><a:srgbClr val="6366F1"/></a:accent2>'
        '<a:accent3><a:srgbClr val="10B981"/></a:accent3>'
        '<a:accent4><a:srgbClr val="F59E0B"/></a:accent4>'
        '<a:accent5><a:srgbClr val="EC4899"/></a:accent5>'
        '<a:accent6><a:srgbClr val="8B5CF6"/></a:accent6>'
        f'<a:hlink><a:srgbClr val="{palette["accent"]}"/></a:hlink>'
        '<a:folHlink><a:srgbClr val="8B5CF6"/></a:folHlink>'
        "</a:clrScheme>"
        '<a:fontScheme name="BrickAI">'
        '<a:majorFont><a:latin typeface="Inter"/><a:ea typeface=""/><a:cs typeface=""/></a:majorFont>'
        '<a:minorFont><a:latin typeface="Inter"/><a:ea typeface=""/><a:cs typeface=""/></a:minorFont>'
        "</a:fontScheme>"
        '<a:fmtScheme name="BrickAI">'
        '<a:fillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:fillStyleLst>'
        '<a:lnStyleLst><a:ln w="9525"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="25400"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln><a:ln w="38100"><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:ln></a:lnStyleLst>'
        '<a:effectStyleLst><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle><a:effectStyle><a:effectLst/></a:effectStyle></a:effectStyleLst>'
        '<a:bgFillStyleLst><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill><a:solidFill><a:schemeClr val="phClr"/></a:solidFill></a:bgFillStyleLst>'
        "</a:fmtScheme>"
        "</a:themeElements>"
        "</a:theme>"
    )

    slide_master_rels_xml = (
        f"{_XML_HEADER}\n"
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        "</Relationships>"
    )

    slide_master_xml = (
        f"{_XML_HEADER}\n"
        '<p:sldMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld>"
        f'<p:bg><p:bgPr><a:solidFill><a:srgbClr val="{palette["bg"]}"/></a:solidFill><a:effectLst/></p:bgPr></p:bg>'
        "<p:spTree>"
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        "</p:spTree>"
        "</p:cSld>"
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        '<p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst>'
        "</p:sldMaster>"
    )

    slide_layout_rels_xml = (
        f"{_XML_HEADER}\n"
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideMaster" Target="../slideMasters/slideMaster1.xml"/>'
        "</Relationships>"
    )

    slide_layout_xml = (
        f"{_XML_HEADER}\n"
        '<p:sldLayout xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" type="blank" preserve="1">'
        '<p:cSld name="Blank"><p:spTree>'
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        "</p:spTree></p:cSld>"
        "<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr>"
        "</p:sldLayout>"
    )

    notes_master_rels_xml = (
        f"{_XML_HEADER}\n"
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme" Target="../theme/theme1.xml"/>'
        "</Relationships>"
    )

    notes_master_xml = (
        f"{_XML_HEADER}\n"
        '<p:notesMaster xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        "<p:cSld><p:spTree>"
        '<p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/>'
        '<a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>'
        "</p:spTree></p:cSld>"
        '<p:clrMap bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" accent1="accent1" accent2="accent2" accent3="accent3" accent4="accent4" accent5="accent5" accent6="accent6" hlink="hlink" folHlink="folHlink"/>'
        "</p:notesMaster>"
    )

    with zipfile.ZipFile(out_file, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("docProps/core.xml", core_xml)
        zf.writestr("docProps/app.xml", app_xml)
        zf.writestr("ppt/presentation.xml", presentation_xml)
        zf.writestr("ppt/_rels/presentation.xml.rels", presentation_rels_xml)
        zf.writestr("ppt/theme/theme1.xml", theme_xml)
        zf.writestr("ppt/slideMasters/slideMaster1.xml", slide_master_xml)
        zf.writestr("ppt/slideMasters/_rels/slideMaster1.xml.rels", slide_master_rels_xml)
        zf.writestr("ppt/slideLayouts/slideLayout1.xml", slide_layout_xml)
        zf.writestr("ppt/slideLayouts/_rels/slideLayout1.xml.rels", slide_layout_rels_xml)

        if has_notes:
            zf.writestr("ppt/notesMasters/notesMaster1.xml", notes_master_xml)
            zf.writestr("ppt/notesMasters/_rels/notesMaster1.xml.rels", notes_master_rels_xml)

        for idx, slide_data in enumerate(normalized_slides, start=1):
            slide_xml = _render_stdlib_slide_xml(slide_data, palette, slide_w_in)
            zf.writestr(f"ppt/slides/slide{idx}.xml", slide_xml)

            slide_rels = [
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slideLayout" Target="../slideLayouts/slideLayout1.xml"/>'
            ]
            if slide_data["notes"]:
                slide_rels.append(
                    f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesSlide" Target="../notesSlides/notesSlide{idx}.xml"/>'
                )
                notes_xml = _render_stdlib_notes_xml(slide_data["notes"])
                notes_rels_xml = (
                    f"{_XML_HEADER}\n"
                    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/notesMaster" Target="../notesMasters/notesMaster1.xml"/>'
                    f'<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide" Target="../slides/slide{idx}.xml"/>'
                    "</Relationships>"
                )
                zf.writestr(f"ppt/notesSlides/notesSlide{idx}.xml", notes_xml)
                zf.writestr(f"ppt/notesSlides/_rels/notesSlide{idx}.xml.rels", notes_rels_xml)

            slide_rels_xml = (
                f"{_XML_HEADER}\n"
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f"{''.join(slide_rels)}"
                "</Relationships>"
            )
            zf.writestr(f"ppt/slides/_rels/slide{idx}.xml.rels", slide_rels_xml)

    return out_file


def _extract_js_const_json(source: str, const_name: str) -> Any:
    """Extract a JSON-serialized constant from export_pptx.mjs using JSONDecoder.raw_decode."""
    match = re.search(rf"export\s+const\s+{re.escape(const_name)}\s*=\s*", source)
    if not match:
        return None
    decoder = json.JSONDecoder()
    try:
        value, _ = decoder.raw_decode(source[match.end() :].lstrip())
        return value
    except json.JSONDecodeError:
        return None


def _resolve_manifest_for_pptx_fallback(
    work_dir: Path,
    slug: str,
    manifest_data: dict[str, Any] | None,
) -> dict[str, Any]:
    if isinstance(manifest_data, dict) and manifest_data.get("slides"):
        return manifest_data

    manifest_file = work_dir / "deck.manifest.json"
    if manifest_file.is_file():
        loaded = json.loads(manifest_file.read_text(encoding="utf-8"))
        if isinstance(loaded, dict) and loaded.get("slides"):
            return loaded

    script_path = work_dir / "export_pptx.mjs"
    if script_path.is_file():
        js_src = script_path.read_text(encoding="utf-8", errors="ignore")
        metadata = _extract_js_const_json(js_src, "DECK_METADATA")
        slides = _extract_js_const_json(js_src, "SLIDES")
        if isinstance(slides, list) and slides:
            meta = metadata if isinstance(metadata, dict) else {}
            return {
                "title": meta.get("title") or slug.replace("-", " ").title(),
                "subtitle": meta.get("subtitle") or "",
                "author": meta.get("author") or "",
                "theme": meta.get("theme") or "default",
                "aspect_ratio": meta.get("aspect_ratio") or "16:9",
                "slides": slides,
            }

    slides_md = work_dir / "slides.md"
    if slides_md.is_file():
        raw_md = slides_md.read_text(encoding="utf-8", errors="ignore")
        chunks = [c.strip() for c in re.split(r"(?m)^---\s*$", raw_md) if c.strip()]
        parsed_slides: list[dict[str, Any]] = []
        for idx, chunk in enumerate(chunks):
            if idx == 0 and ("marp: true" in chunk or "highlighter: shiki" in chunk):
                continue
            if re.match(r"^(layout|transition)\s*:", chunk):
                continue
            lines = [ln.strip() for ln in chunk.splitlines() if ln.strip() and not ln.strip().startswith("<!--")]
            if not lines:
                continue
            title_line = re.sub(r"^#{1,6}\s*", "", lines[0])
            bullets = [re.sub(r"^[-*+]\s+", "", ln) for ln in lines[1:] if re.match(r"^[-*+]\s+", ln)]
            body_lines = [ln for ln in lines[1:] if not re.match(r"^[-*+]\s+", ln)]
            parsed_slides.append(
                {
                    "layout": "split-40-60",
                    "title": title_line or f"Slide {len(parsed_slides) + 1}",
                    "body": "\n".join(body_lines),
                    "bullets": bullets,
                }
            )
        if parsed_slides:
            return {"title": slug.replace("-", " ").title(), "theme": "default", "slides": parsed_slides}

    return {
        "title": slug.replace("-", " ").title(),
        "theme": "default",
        "slides": [{"layout": "cover-hero", "title": slug.replace("-", " ").title()}],
    }


def _export_pptx(
    work_dir: Path,
    engine: str,
    slug: str,
    manifest_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    script_path = work_dir / "export_pptx.mjs"
    pptx_name = f"{slug}.pptx"
    expected_output = work_dir / pptx_name

    def _run_stdlib_fallback(
        *,
        planned_command: list[str] | None = None,
        stdout: str = "",
        stderr: str = "",
    ) -> dict[str, Any]:
        resolved_manifest = _resolve_manifest_for_pptx_fallback(work_dir, slug, manifest_data)
        out_file = _write_stdlib_pptx(resolved_manifest, expected_output)
        res: dict[str, Any] = {
            "ok": True,
            "format": "pptx",
            "backend": "python-stdlib-openxml",
            "engine": engine,
            "output_path": str(out_file),
            "returncode": 0,
            "stdout": stdout,
            "stderr": stderr,
        }
        if script_path.is_file():
            res["script_path"] = str(script_path)
        if planned_command is not None:
            res["planned_command"] = planned_command
        return res

    if not script_path.is_file():
        marp_bin = shutil.which("marp")
        if marp_bin is not None and (work_dir / "slides.md").is_file():
            cmd = ["marp", "slides.md", "--pptx", "-o", pptx_name]
            proc = subprocess.run(cmd, cwd=str(work_dir), check=False, capture_output=True, text=True)
            rc = proc.returncode
            if rc == 0:
                return {
                    "ok": True,
                    "format": "pptx",
                    "backend": "marp",
                    "engine": engine,
                    "output_path": str(expected_output),
                    "planned_command": cmd,
                    "returncode": rc,
                    "stdout": proc.stdout,
                    "stderr": proc.stderr,
                }
        if (
            manifest_data is not None
            or (work_dir / "deck.manifest.json").is_file()
            or (work_dir / "slides.md").is_file()
        ):
            return _run_stdlib_fallback()
        return {
            "ok": False,
            "code": "MISSING_ARTIFACTS",
            "format": "pptx",
            "script_path": str(script_path),
            "message": f"Missing export script: {script_path}",
            "remediation": "Run `brickai deck build` to generate export_pptx.mjs.",
        }

    planned_command = ["node", str(script_path)]
    if shutil.which("node") is None:
        return _run_stdlib_fallback(planned_command=planned_command)

    proc = subprocess.run(
        planned_command,
        cwd=str(work_dir),
        check=False,
        capture_output=True,
        text=True,
    )
    rc = proc.returncode
    if rc != 0 and _is_missing_node_package_stderr(proc.stderr, "pptxgenjs"):
        return _run_stdlib_fallback(
            planned_command=planned_command,
            stdout=proc.stdout,
            stderr=proc.stderr,
        )

    res: dict[str, Any] = {
        "ok": rc == 0,
        "format": "pptx",
        "backend": "pptxgenjs",
        "engine": engine,
        "output_path": str(expected_output) if rc == 0 else None,
        "script_path": str(script_path),
        "planned_command": planned_command,
        "returncode": rc,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
    if rc != 0:
        res["code"] = "EXPORT_FAILED"
        res["remediation"] = _PPTX_REMEDIATION
    return res


def _export_html(work_dir: Path, engine: str) -> dict[str, Any]:
    for candidate in ("index.html", "deck.html"):
        html_file = work_dir / candidate
        if html_file.is_file():
            return {
                "ok": True,
                "format": "html",
                "engine": engine,
                "output_path": str(html_file),
                "returncode": 0,
                "stdout": "",
                "stderr": "",
            }

    if engine == "slidev" and (work_dir / "slides.md").is_file():
        slidev_bin = shutil.which("slidev")
        npx_bin = shutil.which("npx")
        planned_command = (
            ["slidev", "build", "slides.md", "--out", "dist"]
            if slidev_bin is not None
            else ["npx", "--no-install", "slidev", "build", "slides.md", "--out", "dist"]
        )
        if slidev_bin is None and npx_bin is None:
            return {
                "ok": False,
                "code": "MISSING_BINARY",
                "format": "html",
                "engine": engine,
                "missing_binary": "npx",
                "remediation": "Install Node.js (`npx`) and `@slidev/cli`, then run `npx slidev build slides.md --out dist`.",
                "planned_command": planned_command,
            }
        proc = subprocess.run(
            planned_command,
            cwd=str(work_dir),
            check=False,
            capture_output=True,
            text=True,
        )
        rc = proc.returncode
        if rc != 0 and _is_missing_node_package_stderr(proc.stderr, "slidev"):
            return {
                "ok": False,
                "code": "MISSING_BINARY",
                "format": "html",
                "engine": engine,
                "missing_binary": "slidev",
                "remediation": "Install `@slidev/cli` (`npm install @slidev/cli`) then run `npx slidev build slides.md --out dist`.",
                "planned_command": planned_command,
                "returncode": rc,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            }
        return {
            "ok": rc == 0,
            "format": "html",
            "engine": engine,
            "output_path": str(work_dir / "dist" / "index.html") if rc == 0 else None,
            "planned_command": planned_command,
            "returncode": rc,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }

    return {
        "ok": False,
        "code": "MISSING_ARTIFACTS",
        "format": "html",
        "engine": engine,
        "message": f"No HTML deck artifact found in {work_dir}.",
        "remediation": "Run `brickai deck build` first.",
    }


def _export_pdf(work_dir: Path, engine: str, slug: str) -> dict[str, Any]:
    pdf_name = f"{slug}.pdf"
    expected_pdf = work_dir / pdf_name

    if engine == "slidev" and (work_dir / "slides.md").is_file():
        slidev_bin = shutil.which("slidev")
        npx_bin = shutil.which("npx")
        planned_command = (
            ["slidev", "export", "slides.md", "--format", "pdf", "--output", pdf_name]
            if slidev_bin is not None
            else ["npx", "--no-install", "slidev", "export", "slides.md", "--format", "pdf", "--output", pdf_name]
        )
        if slidev_bin is None and npx_bin is None:
            return {
                "ok": False,
                "code": "MISSING_BINARY",
                "format": "pdf",
                "engine": engine,
                "missing_binary": "slidev",
                "remediation": f"Install `@slidev/cli` (`npm install @slidev/cli`) then run `npx slidev export slides.md --format pdf --output {pdf_name}`.",
                "planned_command": planned_command,
            }
        pkg_hint = "slidev"
    elif (work_dir / "slides.md").is_file():
        marp_bin = shutil.which("marp")
        npx_bin = shutil.which("npx")
        planned_command = (
            ["marp", "slides.md", "--pdf", "-o", pdf_name]
            if marp_bin is not None
            else ["npx", "--no-install", "@marp-team/marp-cli", "slides.md", "--pdf", "-o", pdf_name]
        )
        if marp_bin is None and npx_bin is None:
            return {
                "ok": False,
                "code": "MISSING_BINARY",
                "format": "pdf",
                "engine": engine,
                "missing_binary": "marp",
                "remediation": f"Install `@marp-team/marp-cli` (`npm install -g @marp-team/marp-cli`) then run `marp slides.md --pdf -o {pdf_name}`.",
                "planned_command": planned_command,
            }
        pkg_hint = "marp"
    elif (work_dir / "index.html").is_file() or (work_dir / "deck.html").is_file():
        html_src = (
            work_dir / "index.html"
            if (work_dir / "index.html").is_file()
            else (work_dir / "deck.html")
        )
        decktape_bin = shutil.which("decktape")
        chrome_bin = (
            shutil.which("chromium")
            or shutil.which("google-chrome")
            or shutil.which("chromium-browser")
        )
        if decktape_bin is not None:
            planned_command = ["decktape", "reveal", str(html_src), str(expected_pdf)]
        elif chrome_bin is not None:
            planned_command = [
                chrome_bin,
                "--headless",
                "--disable-gpu",
                f"--print-to-pdf={expected_pdf}",
                html_src.resolve().as_uri(),
            ]
        else:
            planned_command = [
                "chromium",
                "--headless",
                "--disable-gpu",
                f"--print-to-pdf={expected_pdf}",
                html_src.resolve().as_uri(),
            ]
            return {
                "ok": False,
                "code": "MISSING_BINARY",
                "format": "pdf",
                "engine": engine,
                "missing_binary": "chromium",
                "remediation": "Install Chromium or DeckTape (`npm install -g decktape`) to export HTML decks to PDF.",
                "planned_command": planned_command,
            }
        pkg_hint = ""
    else:
        return {
            "ok": False,
            "code": "MISSING_ARTIFACTS",
            "format": "pdf",
            "engine": engine,
            "message": f"No exportable deck artifacts found in {work_dir}.",
            "remediation": "Run `brickai deck build` first.",
        }

    proc = subprocess.run(
        planned_command,
        cwd=str(work_dir),
        check=False,
        capture_output=True,
        text=True,
    )
    rc = proc.returncode
    if rc != 0 and pkg_hint and _is_missing_node_package_stderr(proc.stderr, pkg_hint):
        return {
            "ok": False,
            "code": "MISSING_BINARY",
            "format": "pdf",
            "engine": engine,
            "missing_binary": pkg_hint,
            "remediation": f"Install `{pkg_hint}` and run `{' '.join(planned_command)}`.",
            "planned_command": planned_command,
            "returncode": rc,
            "stdout": proc.stdout,
            "stderr": proc.stderr,
        }
    res: dict[str, Any] = {
        "ok": rc == 0,
        "format": "pdf",
        "engine": engine,
        "output_path": str(expected_pdf) if rc == 0 else None,
        "planned_command": planned_command,
        "returncode": rc,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
    if rc != 0:
        res["code"] = "EXPORT_FAILED"
        res["remediation"] = f"PDF export exited with code {rc}. Check stderr."
    return res


def export_deck(
    target_dir_or_manifest: str | Path,
    fmt: str = "pptx",
    out_dir: str | Path | None = None,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Build (if given a manifest) and export a deck to pptx, pdf, or html."""
    fmt_norm = str(fmt).strip().lower()
    if fmt_norm not in ALLOWED_EXPORT_FORMATS:
        raise ValueError(
            f"Unsupported export format {fmt!r}. Choose from {ALLOWED_EXPORT_FORMATS}."
        )

    resolved = _resolve_path(target_dir_or_manifest, root)
    if not resolved.exists():
        raise FileNotFoundError(f"Deck export target not found: {resolved}")

    manifest_data: dict[str, Any] | None = None
    if resolved.is_file() and resolved.suffix.lower() == ".json":
        build_dir = _resolve_path(out_dir, root) if out_dir is not None else (resolved.parent / "dist")
        build_res = build_deck(resolved, out_dir=build_dir, root=root)
        if not build_res.get("ok"):
            return {
                **build_res,
                "code": build_res.get("code", "INVALID_MANIFEST"),
                "format": fmt_norm,
            }
        work_dir = build_dir
        manifest_data = json.loads(resolved.read_text(encoding="utf-8"))
        engine = str(build_res["engine"])
    elif resolved.is_dir():
        has_built = any(
            (resolved / name).is_file()
            for name in ("export_pptx.mjs", "slides.md", "index.html", "deck.html", "package.json")
        )
        manifest_file = resolved / "deck.manifest.json"
        if not has_built and manifest_file.is_file():
            build_dir = _resolve_path(out_dir, root) if out_dir is not None else (resolved / "dist")
            build_res = build_deck(manifest_file, out_dir=build_dir, root=root)
            if not build_res.get("ok"):
                return {
                    **build_res,
                    "code": build_res.get("code", "INVALID_MANIFEST"),
                    "format": fmt_norm,
                }
            work_dir = build_dir
            manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
            engine = str(build_res["engine"])
        elif has_built:
            work_dir = resolved
            if manifest_file.is_file():
                manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
            engine = _infer_deck_engine(work_dir, manifest_data)
        else:
            return {
                "ok": False,
                "code": "MISSING_ARTIFACTS",
                "format": fmt_norm,
                "message": f"No built deck artifacts or deck.manifest.json found in {resolved}.",
                "remediation": "Run `brickai deck build` first or pass a valid deck.manifest.json file.",
            }
    else:
        work_dir = resolved.parent
        manifest_file = work_dir / "deck.manifest.json"
        if manifest_file.is_file():
            manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
        engine = _infer_deck_engine(work_dir, manifest_data)

    slug = _resolve_deck_slug(work_dir, manifest_data)
    if fmt_norm == "pptx":
        return _export_pptx(work_dir, engine, slug, manifest_data=manifest_data)
    if fmt_norm == "html":
        return _export_html(work_dir, engine)
    return _export_pdf(work_dir, engine, slug)
