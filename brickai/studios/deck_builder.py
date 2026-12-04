"""Config-driven Presentation Studio compiler and verifier (Slidev, Reveal.js, Marp)."""

from __future__ import annotations

import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any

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
        title = slide.get("title") or slide.get("heading") or f"Slide {slide_num}"
        if not isinstance(layout, str) or layout not in ALLOWED_LAYOUTS:
            errors.append(
                f"Slide {slide_num} ('{title}') has invalid layout {layout!r}; "
                f"allowed: {list(ALLOWED_LAYOUTS)}."
            )
        if not isinstance(slide.get("title"), str) or not slide["title"].strip():
            errors.append(f"Slide {slide_num} is missing a non-empty 'title'.")

        if isinstance(layout, str) and prev_layout is not None and layout == prev_layout:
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


def _render_slide_markdown_body(slide: dict[str, Any]) -> list[str]:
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
    return [slides_file, pkg_file]


def _render_slide_html_inner(slide: dict[str, Any]) -> str:
    parts: list[str] = []
    title = html.escape(str(slide.get("title", "")))
    parts.append(f'<h1 data-id="title">{title}</h1>')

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
                cd = html.escape(str(c.get("description") or c.get("detail") or ""))
                card_divs.append(f'<div class="bento-card"><h3>{ct}</h3><p>{cd}</p></div>')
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
                ms_divs.append(f'<div class="milestone"><strong>{dt}</strong><span>{lbl}</span></div>')
            else:
                ms_divs.append(f'<div class="milestone"><span>{html.escape(str(ms))}</span></div>')
        parts.append(f'<div class="timeline">{"".join(ms_divs)}</div>')

    columns = slide.get("columns")
    if isinstance(columns, list) and columns:
        col_divs = []
        for col in columns:
            if isinstance(col, dict):
                ct = html.escape(str(col.get("title", "")))
                items = col.get("items")
                body_c = (
                    "<ul>" + "".join(f"<li>{html.escape(str(x))}</li>" for x in items) + "</ul>"
                    if isinstance(items, list)
                    else f"<p>{html.escape(str(col.get('body', '')))}</p>"
                )
                col_divs.append(f'<div class="matrix-col"><h3>{ct}</h3>{body_c}</div>')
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


_SHARED_DECK_CSS = """
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  background: #0f172a;
  color: #f8fafc;
  font-family: Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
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
  background: linear-gradient(135deg, #0f172a 0%, #1e293b 100%);
  border-radius: 8px;
}
h1 { font-size: 46px; line-height: 1.15; margin: 0; color: #f8fafc; }
.subtitle { font-size: 24px; color: #94a3b8; margin: 0; }
.body-copy { font-size: 22px; line-height: 1.5; color: #e2e8f0; max-width: 82%; margin: 0; }
.bullet-list { font-size: 22px; line-height: 1.55; margin: 0; padding-left: 28px; color: #e2e8f0; }
.metrics-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 24px; }
.metric-card, .bento-card, .matrix-col, .milestone {
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(148, 163, 184, 0.25);
  border-radius: 12px;
  padding: 24px;
}
.metric-value { font-size: 52px; font-weight: 700; color: #38bdf8; }
.metric-label { font-size: 18px; color: #cbd5e1; margin-top: 6px; }
.bento-grid, .comparison-matrix, .timeline {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 20px;
}
pre {
  background: #020617;
  padding: 18px 22px;
  border-radius: 10px;
  font-size: 16px;
  line-height: 1.45;
  overflow: hidden;
}
.cta-button {
  display: inline-block;
  width: fit-content;
  padding: 14px 28px;
  background: #38bdf8;
  color: #0f172a;
  font-weight: 700;
  border-radius: 8px;
  text-decoration: none;
  font-size: 20px;
}
aside.notes { display: none; }
""".strip()


def _compile_reveal(manifest: dict[str, Any], out_path: Path) -> list[Path]:
    title = html.escape(str(manifest.get("title", "Untitled Deck")))
    sections: list[str] = []
    for slide in manifest["slides"]:
        layout = html.escape(str(slide["layout"]))
        inner = _render_slide_html_inner(slide)
        notes = slide.get("notes")
        notes_html = (
            f'\n      <aside class="notes">{html.escape(notes.strip())}</aside>'
            if isinstance(notes, str) and notes.strip()
            else ""
        )
        sections.append(
            f'    <section data-auto-animate class="deck-slide layout-{layout}" data-layout="{layout}">\n'
            f"      {inner}{notes_html}\n"
            f"    </section>"
        )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{title}</title>
  <style>
{_SHARED_DECK_CSS}
.reveal .slides {{ display: flex; flex-direction: column; align-items: center; gap: 32px; padding: 32px 0; }}
  </style>
</head>
<body>
  <div class="reveal">
    <div class="slides">
{chr(10).join(sections)}
    </div>
  </div>
</body>
</html>
"""
    index_file = out_path / "index.html"
    index_file.write_text(doc, encoding="utf-8")
    return [index_file]


def _compile_marp(manifest: dict[str, Any], out_path: Path) -> list[Path]:
    title = str(manifest.get("title", "Untitled Deck"))
    theme = str(manifest.get("theme", "default"))
    slides = manifest["slides"]

    md_parts: list[str] = [
        "---",
        "marp: true",
        f"theme: {theme}",
        "paginate: true",
        "size: 16:9",
        f"title: {json.dumps(title)}",
        "style: |",
        "  section {",
        "    padding: 56px 72px;",
        "    font-family: Inter, sans-serif;",
        "  }",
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
body {{ display: flex; flex-direction: column; align-items: center; gap: 32px; padding: 32px 0; }}
  </style>
</head>
<body>
{chr(10).join(sections)}
</body>
</html>
"""
    preview_file = out_path / "deck.html"
    preview_file.write_text(preview_doc, encoding="utf-8")
    return [slides_file, preview_file]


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
        if tag == "aside" and "notes" in cls:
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
        if tag == "section":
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
        if self._current is None or self._in_notes:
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
