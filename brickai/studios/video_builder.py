"""Config-driven Video Studio compiler and verifier (Hyperframes, Motion Canvas, Manim)."""

from __future__ import annotations

import ast
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import textwrap
from typing import Any
import wave

try:
    from brickai.core.paths import repo_root, resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    from paths import repo_root, resolve_within_root

ALLOWED_ENGINES: tuple[str, ...] = ("hyperframes", "motion-canvas", "manim")
ALLOWED_RESOLUTIONS: tuple[str, ...] = ("1920x1080", "1080x1920", "1280x720")
ALLOWED_ARCHETYPES: tuple[str, ...] = (
    "title-card",
    "kinetic-type",
    "ui-showcase",
    "diagram-flow",
    "code-walkthrough",
    "metric-reveal",
    "outro-cta",
    "custom",
)

FPS_MIN = 24
FPS_MAX = 60
DURATION_MIN_SEC = 0.5
DURATION_MAX_SEC = 60.0
CAPTION_TARGET_WORDS = 25
CAPTION_WARN_WORDS = 20
CAPTION_FAIL_WORDS = 30
MAX_VERIFY_ITERATIONS = 3
REQUIRED_THEME_KEYS: tuple[str, ...] = ("bg", "fg", "accent", "font")

_HTML_VOID_ELEMENTS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


def _resolve_path(path: Path | str, root: Path | str | None = None) -> Path:
    if root is not None:
        resolved, _ = resolve_within_root(path, root)
        return resolved
    return Path(path).resolve()


def _schema_path() -> Path:
    return repo_root() / "schemas" / "video-manifest.schema.json"


def _slugify(value: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return slug or "video-studio-project"


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _count_words(text: str) -> int:
    return len(re.findall(r"\S+", text))


def _parse_resolution(resolution: str) -> tuple[int, int]:
    width_str, _, height_str = resolution.partition("x")
    return int(width_str), int(height_str)


def _append_unique(items: list[str], message: str) -> None:
    if message not in items:
        items.append(message)


def _add_defect(
    defects: list[dict[str, Any]],
    errors: list[str],
    warnings: list[str],
    *,
    code: str,
    severity: str,
    message: str,
    remediation: str,
    scene_id: str | None = None,
) -> None:
    entry: dict[str, Any] = {
        "code": code,
        "severity": severity,
        "message": message,
        "remediation": remediation,
    }
    if scene_id is not None:
        entry["scene_id"] = scene_id
    if entry not in defects:
        defects.append(entry)
    if severity == "error":
        _append_unique(errors, message)
    elif severity == "warning":
        _append_unique(warnings, message)


def init_video(
    out_dir: Path | str,
    title: str = "Untitled Video",
    engine: str = "hyperframes",
    root: Path | str | None = None,
    resolution: str = "1920x1080",
    fps: int = 30,
) -> dict[str, Any]:
    """Create a starter video.manifest.json safely inside ``root``."""
    if engine not in ALLOWED_ENGINES:
        raise ValueError(f"Unsupported engine {engine!r}. Choose from {ALLOWED_ENGINES}.")
    if resolution not in ALLOWED_RESOLUTIONS:
        raise ValueError(f"Unsupported resolution {resolution!r}. Choose from {ALLOWED_RESOLUTIONS}.")
    if isinstance(fps, bool) or not isinstance(fps, int) or not (FPS_MIN <= fps <= FPS_MAX):
        raise ValueError(f"fps must be an integer between {FPS_MIN} and {FPS_MAX}.")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("title must be a non-empty string.")

    target_dir = _resolve_path(out_dir, root)
    target_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "schema_version": "2.1",
        "title": title.strip(),
        "engine": engine,
        "resolution": resolution,
        "fps": fps,
        "theme": {
            "bg": "#090d16",
            "fg": "#f8fafc",
            "accent": "#38bdf8",
            "font": "Inter",
        },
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
                "headline": title.strip(),
                "caption": "Config-driven video compiled from one validated manifest.",
                "visual": {"badge": "Video Studio v2.1", "layout": "center"},
                "transition": "fade",
            },
            {
                "id": "architecture",
                "archetype": "diagram-flow",
                "duration_sec": 5.0,
                "headline": "One Manifest, Three Engines",
                "caption": "Compile cleanly to Hyperframes, Motion Canvas, or Manim.",
                "visual": {"nodes": ["video.manifest.json", "Validate", "Render"]},
                "transition": "slide-left",
            },
            {
                "id": "metrics",
                "archetype": "metric-reveal",
                "duration_sec": 4.0,
                "headline": "Bounded Pacing & Captions",
                "caption": "Keep captions crisp and scene pacing bounded.",
                "visual": {"label": "Caption Target", "value": "<= 25 words"},
                "transition": "zoom",
            },
            {
                "id": "outro",
                "archetype": "outro-cta",
                "duration_sec": 3.0,
                "headline": "Verify Before Render",
                "caption": "Run brickai video verify to catch defects early.",
                "visual": {"cta": "brickai video verify"},
                "transition": "fade",
            },
        ],
    }
    manifest_path = target_dir / "video.manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "engine": engine,
        "manifest_path": str(manifest_path),
        "manifest": manifest,
    }


def _validate_theme(theme: Any, errors: list[str]) -> None:
    if not isinstance(theme, dict):
        _append_unique(errors, "Field 'theme' must be an object with bg, fg, accent, font.")
        return
    for key in REQUIRED_THEME_KEYS:
        val = theme.get(key)
        if not isinstance(val, str) or not val.strip():
            _append_unique(errors, f"Field 'theme.{key}' must be a non-empty string.")


def _validate_audio(audio: Any, errors: list[str]) -> None:
    if audio is None:
        return
    if not isinstance(audio, dict):
        _append_unique(errors, "Optional field 'audio' must be an object.")
        return
    for track_key in ("voiceover", "music"):
        val = audio.get(track_key)
        if val is not None and not isinstance(val, str):
            _append_unique(errors, f"Field 'audio.{track_key}' must be a string or null.")
    volume = audio.get("volume")
    if volume is not None:
        if not _is_number(volume) or not (0.0 <= float(volume) <= 1.0):
            _append_unique(errors, "Field 'audio.volume' must be a number between 0.0 and 1.0.")


def validate_video_manifest(manifest: dict[str, Any]) -> dict[str, Any]:
    """Validate schema, scene duration bounds (0.5..60s), caption density, and unique IDs."""
    errors: list[str] = []
    warnings: list[str] = []
    scene_stats: list[dict[str, Any]] = []

    if not isinstance(manifest, dict):
        return {
            "ok": False,
            "errors": ["Video manifest must be a JSON object."],
            "warnings": [],
            "scene_count": 0,
            "total_duration_sec": 0.0,
            "scene_stats": [],
        }

    schema_file = _schema_path()
    if schema_file.is_file():
        try:
            import jsonschema

            schema = json.loads(schema_file.read_text(encoding="utf-8"))
            validator = jsonschema.Draft202012Validator(schema)
            for err in validator.iter_errors(manifest):
                loc = "/".join(str(p) for p in err.absolute_path) or "root"
                _append_unique(errors, f"Schema error at {loc}: {err.message}")
        except ImportError:
            pass

    for field in ("schema_version", "title", "engine", "resolution", "fps", "theme", "scenes"):
        if field not in manifest or manifest[field] in (None, ""):
            _append_unique(errors, f"Missing required top-level field '{field}'.")

    schema_ver = manifest.get("schema_version")
    if schema_ver is not None:
        if isinstance(schema_ver, bool) or not isinstance(schema_ver, (str, int)):
            _append_unique(errors, "Field 'schema_version' must be a string or integer.")
        elif isinstance(schema_ver, str) and not schema_ver.strip():
            _append_unique(errors, "Field 'schema_version' must not be empty.")

    title = manifest.get("title")
    if title is not None and (not isinstance(title, str) or not title.strip()):
        _append_unique(errors, "Field 'title' must be a non-empty string.")

    engine = manifest.get("engine")
    if engine is not None and engine not in ALLOWED_ENGINES:
        _append_unique(
            errors,
            f"Invalid engine {engine!r}; expected one of {list(ALLOWED_ENGINES)}.",
        )

    resolution = manifest.get("resolution")
    if resolution is not None and resolution not in ALLOWED_RESOLUTIONS:
        _append_unique(
            errors,
            f"Invalid resolution {resolution!r}; expected one of {list(ALLOWED_RESOLUTIONS)}.",
        )

    fps = manifest.get("fps")
    if fps is not None:
        if isinstance(fps, bool) or not isinstance(fps, int) or not (FPS_MIN <= fps <= FPS_MAX):
            _append_unique(
                errors,
                f"Invalid fps {fps!r}; expected an integer between {FPS_MIN} and {FPS_MAX}.",
            )

    if "theme" in manifest and manifest["theme"] not in (None, ""):
        _validate_theme(manifest["theme"], errors)
    if "audio" in manifest:
        _validate_audio(manifest["audio"], errors)
    if "custom_css" in manifest and not isinstance(manifest["custom_css"], str):
        _append_unique(errors, "Field 'custom_css' must be a string.")

    scenes = manifest.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        _append_unique(errors, "'scenes' must be a non-empty array.")
        return {
            "ok": False,
            "errors": errors,
            "warnings": warnings,
            "scene_count": 0,
            "total_duration_sec": 0.0,
            "scene_stats": [],
        }

    seen_ids: set[str] = set()
    total_duration = 0.0

    for idx, scene in enumerate(scenes):
        scene_num = idx + 1
        if not isinstance(scene, dict):
            _append_unique(errors, f"Scene {scene_num} must be an object.")
            continue

        raw_id = scene.get("id")
        scene_label = raw_id.strip() if isinstance(raw_id, str) and raw_id.strip() else f"scene-{scene_num}"
        if not isinstance(raw_id, str) or not raw_id.strip():
            _append_unique(errors, f"Scene {scene_num} is missing a non-empty string 'id'.")
        elif raw_id in seen_ids:
            _append_unique(errors, f"Duplicate scene id {raw_id!r}.")
        else:
            seen_ids.add(raw_id)

        archetype = scene.get("archetype")
        if not isinstance(archetype, str) or archetype not in ALLOWED_ARCHETYPES:
            _append_unique(
                errors,
                f"Scene '{scene_label}' has invalid archetype {archetype!r}; allowed: {list(ALLOWED_ARCHETYPES)}.",
            )

        is_custom = archetype == "custom"
        headline = scene.get("headline")
        if not is_custom:
            if not isinstance(headline, str) or not headline.strip():
                _append_unique(errors, f"Scene '{scene_label}' is missing a non-empty 'headline'.")
        elif "headline" in scene and (not isinstance(headline, str) or not headline.strip()):
            _append_unique(
                errors,
                f"Scene '{scene_label}' field 'headline' must be a non-empty string when provided.",
            )

        for custom_slot in ("custom_html", "custom_tsx", "custom_python"):
            if custom_slot in scene and not isinstance(scene[custom_slot], str):
                _append_unique(
                    errors,
                    f"Scene '{scene_label}' field '{custom_slot}' must be a string.",
                )

        duration_raw = scene.get("duration_sec")
        duration_val: float | None = None
        if not _is_number(duration_raw):
            _append_unique(
                errors,
                f"Invalid duration_sec on scene '{scene_label}': {duration_raw!r} (must be between {DURATION_MIN_SEC} and {DURATION_MAX_SEC} seconds).",
            )
        else:
            duration_val = float(duration_raw)
            if duration_val < DURATION_MIN_SEC or duration_val > DURATION_MAX_SEC:
                _append_unique(
                    errors,
                    f"Invalid duration_sec on scene '{scene_label}': {duration_val}s "
                    f"(must be between {DURATION_MIN_SEC} and {DURATION_MAX_SEC} seconds).",
                )
            else:
                total_duration += duration_val

        caption_raw = scene.get("caption")
        caption_words = 0
        status = "ok"
        if caption_raw is not None:
            if not isinstance(caption_raw, str):
                _append_unique(errors, f"Scene '{scene_label}' field 'caption' must be a string.")
                status = "fail"
            else:
                caption_words = _count_words(caption_raw)
                if caption_words > CAPTION_FAIL_WORDS:
                    status = "fail"
                    _append_unique(
                        errors,
                        f"Caption density failure on scene '{scene_label}': {caption_words} words "
                        f"exceeds maximum {CAPTION_FAIL_WORDS} (target <= {CAPTION_TARGET_WORDS}).",
                    )
                elif caption_words > CAPTION_WARN_WORDS:
                    status = "warn"
                    _append_unique(
                        warnings,
                        f"Caption density warning on scene '{scene_label}': {caption_words} words "
                        f"exceeds {CAPTION_WARN_WORDS} (target <= {CAPTION_TARGET_WORDS}).",
                    )

        scene_stats.append(
            {
                "scene_index": idx,
                "id": scene_label,
                "archetype": archetype,
                "duration_sec": duration_val,
                "caption_words": caption_words,
                "status": status,
            }
        )

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "scene_count": len(scenes),
        "total_duration_sec": round(total_duration, 3),
        "scene_stats": scene_stats,
    }


def _render_visual_html(visual: Any, archetype: str) -> str:
    if visual is None or visual == "":
        return ""
    if isinstance(visual, str):
        escaped = html.escape(visual)
        if archetype == "code-walkthrough":
            return f'<pre class="scene-code"><code>{escaped}</code></pre>'
        return f'<div class="scene-visual-note">{escaped}</div>'
    if isinstance(visual, list):
        items = "".join(f'<span class="flow-node">{html.escape(str(item))}</span>' for item in visual)
        return f'<div class="flow-nodes">{items}</div>'
    if isinstance(visual, dict):
        if "code" in visual or archetype == "code-walkthrough":
            lang = html.escape(str(visual.get("language", "text")))
            code_txt = html.escape(str(visual.get("code") or visual.get("content") or ""))
            if code_txt:
                return f'<pre class="scene-code"><code class="language-{lang}">{code_txt}</code></pre>'
        if "nodes" in visual and isinstance(visual["nodes"], list):
            nodes = "".join(
                f'<span class="flow-node">{html.escape(str(node))}</span>'
                for node in visual["nodes"]
            )
            return f'<div class="flow-nodes">{nodes}</div>'
        if "value" in visual:
            val = html.escape(str(visual["value"]))
            lbl = html.escape(str(visual.get("label", "")))
            return (
                '<div class="metric-callout">'
                f'<span class="metric-value">{val}</span>'
                f'<span class="metric-label">{lbl}</span>'
                "</div>"
            )
        if "cta" in visual:
            return f'<div class="cta-pill">{html.escape(str(visual["cta"]))}</div>'
        pairs = "".join(
            f'<div class="visual-kv"><strong>{html.escape(str(k))}:</strong> '
            f'<span>{html.escape(str(v))}</span></div>'
            for k, v in visual.items()
        )
        return f'<div class="scene-visual-card">{pairs}</div>'
    return f'<div class="scene-visual-note">{html.escape(str(visual))}</div>'


def _render_hyperframes_css(manifest: dict[str, Any], width: int, height: int) -> str:
    theme = manifest["theme"]
    bg = str(theme["bg"])
    fg = str(theme["fg"])
    accent = str(theme["accent"])
    font = str(theme["font"])
    orientation = "portrait" if height > width else "landscape"
    aspect = f"{width} / {height}"
    custom_css = str(manifest.get("custom_css") or "").strip()
    custom_block = f"\n/* Custom CSS */\n{custom_css}\n" if custom_css else ""
    return f"""/* Hyperframes Video Composition ({width}x{height} {orientation}) */
:root {{
  --bg: {bg};
  --fg: {fg};
  --accent: {accent};
  --font: {json.dumps(font)}, system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  --stage-width: {width}px;
  --stage-height: {height}px;
  --aspect-ratio: {aspect};
}}

* {{
  box-sizing: border-box;
}}

html, body {{
  margin: 0;
  padding: 0;
  min-height: 100vh;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font);
  display: grid;
  place-items: center;
}}

main#stage {{
  position: relative;
  width: min(96vw, var(--stage-width));
  aspect-ratio: var(--aspect-ratio);
  max-height: 94vh;
  overflow: hidden;
  border-radius: 16px;
  border: 1px solid rgba(255, 255, 255, 0.14);
  background: radial-gradient(circle at top right, rgba(56, 189, 248, 0.16), transparent 55%), var(--bg);
}}

.scene {{
  position: absolute;
  inset: 0;
  padding: 6% 8%;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 20px;
  opacity: 0;
  transform: translateY(12px);
  transition: opacity 0.45s ease, transform 0.45s ease;
}}

.scene.is-active {{
  opacity: 1;
  transform: translateY(0);
  animation: hf-enter 0.6s ease both;
}}

.scene-badge {{
  display: inline-block;
  width: fit-content;
  padding: 6px 12px;
  border-radius: 999px;
  font-size: 0.82rem;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--bg);
  background: var(--accent);
  font-weight: 700;
}}

.scene h1, .scene h2 {{
  margin: 0;
  font-size: clamp(1.9rem, 4.2vw, 3.6rem);
  line-height: 1.1;
}}

.scene-caption {{
  margin: 0;
  max-width: 82%;
  font-size: clamp(1rem, 1.8vw, 1.45rem);
  line-height: 1.45;
  padding: 12px 18px;
  border-left: 4px solid var(--accent);
  background: rgba(15, 23, 42, 0.65);
  border-radius: 8px;
}}

.flow-nodes {{
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
}}

.flow-node, .cta-pill {{
  padding: 10px 18px;
  border-radius: 10px;
  border: 1px solid var(--accent);
  background: rgba(56, 189, 248, 0.12);
  font-weight: 600;
}}

.metric-callout {{
  display: flex;
  align-items: baseline;
  gap: 16px;
}}

.metric-value {{
  font-size: clamp(2.4rem, 5vw, 4.2rem);
  font-weight: 800;
  color: var(--accent);
}}

.scene-code {{
  margin: 0;
  padding: 16px 20px;
  border-radius: 10px;
  background: rgba(2, 6, 23, 0.85);
  border: 1px solid rgba(148, 163, 184, 0.25);
  overflow-x: auto;
  font-size: 0.95rem;
}}

@keyframes hf-enter {{
  from {{
    opacity: 0;
    transform: translateY(14px);
  }}
  to {{
    opacity: 1;
    transform: translateY(0);
  }}
}}

@media (prefers-reduced-motion: reduce) {{
  .scene, .scene.is-active {{
    animation: none;
    transition: none;
    transform: none;
  }}
}}
{custom_block}"""


def _render_ffmpeg_mux_block(manifest: dict[str, Any]) -> list[str]:
    audio = manifest.get("audio") or {}
    voiceover = audio.get("voiceover") or ""
    music = audio.get("music") or ""
    volume = audio.get("volume", 0.35)
    lines = [
        f'VOICEOVER={json.dumps(str(voiceover))}',
        f'MUSIC={json.dumps(str(music))}',
        f'MUSIC_VOLUME="{volume}"',
        'if command -v ffmpeg >/dev/null 2>&1; then',
        '  if [ -n "$VOICEOVER" ] && [ -f "$VOICEOVER" ] && [ -n "$MUSIC" ] && [ -f "$MUSIC" ]; then',
        '    ffmpeg -y -i "$RAW_VIDEO" -i "$VOICEOVER" -i "$MUSIC" \\',
        '      -filter_complex "[2:a]volume=${MUSIC_VOLUME}[bg];[1:a][bg]amix=inputs=2:duration=shortest[a]" \\',
        '      -map 0:v -map "[a]" -c:v copy -c:a aac -shortest "$FINAL_VIDEO"',
        '  elif [ -n "$VOICEOVER" ] && [ -f "$VOICEOVER" ]; then',
        '    ffmpeg -y -i "$RAW_VIDEO" -i "$VOICEOVER" -c:v copy -c:a aac -shortest "$FINAL_VIDEO"',
        '  elif [ -n "$MUSIC" ] && [ -f "$MUSIC" ]; then',
        '    ffmpeg -y -i "$RAW_VIDEO" -i "$MUSIC" -filter:a "volume=${MUSIC_VOLUME}" -c:v copy -c:a aac -shortest "$FINAL_VIDEO"',
        '  else',
        '    cp "$RAW_VIDEO" "$FINAL_VIDEO"',
        '  fi',
        'else',
        '  echo "ffmpeg not found on PATH; skipping audio mux." >&2',
        'fi',
    ]
    return lines


def _compile_hyperframes(manifest: dict[str, Any], out_path: Path) -> list[Path]:
    title = str(manifest["title"])
    resolution = str(manifest["resolution"])
    width, height = _parse_resolution(resolution)
    fps = int(manifest["fps"])
    scenes = manifest["scenes"]

    scene_blocks: list[str] = []
    timeline_entries: list[dict[str, Any]] = []
    elapsed = 0.0
    for idx, scene in enumerate(scenes):
        sid = str(scene["id"])
        archetype = str(scene["archetype"])
        dur = float(scene["duration_sec"])
        headline = str(scene.get("headline") or "").strip()
        caption = str(scene.get("caption") or "").strip()
        transition = str(scene.get("transition") or "fade")
        heading_tag = "h1" if idx == 0 else "h2"
        active_cls = " is-active" if idx == 0 else ""

        custom_html = scene.get("custom_html")
        parts = [
            f'    <section class="scene archetype-{html.escape(archetype)}{active_cls}" '
            f'id="scene-{html.escape(sid)}" data-scene-id="{html.escape(sid)}" '
            f'data-archetype="{html.escape(archetype)}" data-duration="{dur}" '
            f'data-transition="{html.escape(transition)}" style="--scene-duration: {dur}s;">',
        ]
        if archetype == "custom" and isinstance(custom_html, str) and custom_html.strip():
            parts.append(f"      {custom_html.strip()}")
        else:
            visual_html = _render_visual_html(scene.get("visual"), archetype)
            caption_html = f'<p class="scene-caption">{html.escape(caption)}</p>' if caption else ""
            parts.append(f'      <span class="scene-badge">{html.escape(archetype)}</span>')
            if headline:
                parts.append(f"      <{heading_tag}>{html.escape(headline)}</{heading_tag}>")
            if visual_html:
                parts.append(f"      {visual_html}")
            if caption_html:
                parts.append(f"      {caption_html}")
        parts.append("    </section>")
        scene_blocks.append("\n".join(parts))
        timeline_entries.append(
            {
                "id": sid,
                "start": round(elapsed, 3),
                "duration": dur,
                "end": round(elapsed + dur, 3),
            }
        )
        elapsed += dur

    timeline_json = json.dumps(timeline_entries).replace("</", "<\\/")
    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)}</title>
  <link rel="stylesheet" href="styles.css" />
</head>
<body>
  <main id="stage" data-engine="hyperframes" data-resolution="{html.escape(resolution)}" data-fps="{fps}">
{chr(10).join(scene_blocks)}
  </main>
  <script>
    (function () {{
      const timeline = {timeline_json};
      const sections = Array.from(document.querySelectorAll(".scene"));
      const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      window.__HYPERFRAMES_TIMELINE__ = timeline;
      function activateAt(timeSec) {{
        const active = timeline.find((item) => timeSec >= item.start && timeSec < item.end) || timeline[timeline.length - 1];
        if (!active) return;
        for (const sec of sections) {{
          sec.classList.toggle("is-active", sec.dataset.sceneId === active.id);
        }}
      }}
      window.seekHyperframes = activateAt;
      if (!reduceMotion && timeline.length > 1) {{
        let idx = 0;
        function advance() {{
          const cur = timeline[idx % timeline.length];
          activateAt(cur.start);
          idx += 1;
          window.setTimeout(advance, Math.max(500, Math.round(cur.duration * 1000)));
        }}
        window.setTimeout(advance, Math.max(500, Math.round(timeline[0].duration * 1000)));
      }}
    }})();
  </script>
</body>
</html>
"""

    css_doc = _render_hyperframes_css(manifest, width, height)

    total_sec = round(elapsed, 3)
    render_lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        'SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"',
        'cd "$SCRIPT_DIR"',
        f'WIDTH={width}',
        f'HEIGHT={height}',
        f'FPS={fps}',
        f'DURATION={total_sec}',
        'RAW_VIDEO="video_raw.mp4"',
        'FINAL_VIDEO="output.mp4"',
        "",
        "if command -v hyperframes >/dev/null 2>&1; then",
        '  hyperframes render index.html --width "$WIDTH" --height "$HEIGHT" --fps "$FPS" --duration "$DURATION" --out "$RAW_VIDEO"',
        "elif command -v npx >/dev/null 2>&1; then",
        '  npx --no-install hyperframes render index.html --width "$WIDTH" --height "$HEIGHT" --fps "$FPS" --duration "$DURATION" --out "$RAW_VIDEO"',
        "else",
        '  echo "hyperframes CLI not found; install hyperframes and ffmpeg to render MP4." >&2',
        "  exit 1",
        "fi",
        "",
        *_render_ffmpeg_mux_block(manifest),
        "",
    ]

    index_file = out_path / "index.html"
    css_file = out_path / "styles.css"
    render_file = out_path / "render.sh"
    index_file.write_text(html_doc, encoding="utf-8")
    css_file.write_text(css_doc, encoding="utf-8")
    render_file.write_text("\n".join(render_lines), encoding="utf-8")
    render_file.chmod(0o755)
    return [index_file, css_file, render_file]


def _compile_motion_canvas(manifest: dict[str, Any], out_path: Path) -> list[Path]:
    title = str(manifest["title"])
    resolution = str(manifest["resolution"])
    width, height = _parse_resolution(resolution)
    fps = int(manifest["fps"])
    theme = manifest["theme"]
    scenes = manifest["scenes"]
    total_duration = round(sum(float(s["duration_sec"]) for s in scenes), 3)
    custom_css = str(manifest.get("custom_css") or "").strip()

    scenes_dir = out_path / "src" / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)

    scene_payload = [
        {
            "id": str(s["id"]),
            "archetype": str(s["archetype"]),
            "duration_sec": float(s["duration_sec"]),
            "headline": str(s.get("headline") or ""),
            "caption": str(s.get("caption") or ""),
            "visual": s.get("visual"),
            "transition": str(s.get("transition") or "fade"),
            "custom_tsx": str(s.get("custom_tsx") or ""),
        }
        for s in scenes
    ]

    custom_jsx_entries: list[str] = []
    custom_imperative_blocks: list[str] = []
    for s in scenes:
        if str(s.get("archetype")) != "custom":
            continue
        raw_tsx = str(s.get("custom_tsx") or "").strip()
        if not raw_tsx:
            continue
        sid = str(s["id"])
        if raw_tsx.lstrip().startswith("<"):
            custom_jsx_entries.append(
                f"  {json.dumps(sid)}: () => (\n    <>\n      {raw_tsx}\n    </>\n  ),"
            )
        else:
            indented_tsx = "\n".join(
                f"      {line}" if line.strip() else ""
                for line in textwrap.dedent(raw_tsx).splitlines()
            )
            custom_imperative_blocks.append(
                f"    if (scene.archetype === 'custom' && scene.id === {json.dumps(sid)}) {{\n"
                f"{indented_tsx}\n"
                f"      continue;\n"
                f"    }}"
            )

    custom_jsx_block = (
        "export const CUSTOM_SCENE_JSX: Record<string, () => unknown> = {\n"
        + "\n".join(custom_jsx_entries)
        + "\n};"
        if custom_jsx_entries
        else "export const CUSTOM_SCENE_JSX: Record<string, () => unknown> = {};"
    )
    custom_imperative_str = (
        "\n" + "\n".join(custom_imperative_blocks) + "\n"
        if custom_imperative_blocks
        else ""
    )
    custom_css_line = (
        f"export const CUSTOM_CSS = {json.dumps(custom_css)};\n" if custom_css else ""
    )

    main_tsx = f"""import {{Layout, Rect, Txt, makeScene2D}} from '@motion-canvas/2d';
import {{all, createRef, waitFor}} from '@motion-canvas/core';

export interface VideoSceneSpec {{
  id: string;
  archetype: string;
  duration_sec: number;
  headline: string;
  caption: string;
  visual: unknown;
  transition: string;
  custom_tsx?: string;
}}

export const VIDEO_TITLE = {json.dumps(title)};
export const RESOLUTION = {{width: {width}, height: {height}}};
export const FPS = {fps};
export const THEME = {json.dumps({k: str(theme[k]) for k in REQUIRED_THEME_KEYS}, indent=2)};
{custom_css_line}export const SCENES: VideoSceneSpec[] = {json.dumps(scene_payload, indent=2)};
{custom_jsx_block}

export default makeScene2D(function* (view) {{
  view.fill(THEME.bg);
  for (const scene of SCENES) {{
{custom_imperative_str}    const cardRef = createRef<Rect>();
    const headlineRef = createRef<Txt>();
    const captionRef = createRef<Txt>();

    const customJsx = scene.archetype === 'custom' ? CUSTOM_SCENE_JSX[scene.id] : undefined;
    const visualSummary =
      typeof scene.visual === 'string'
        ? scene.visual
        : scene.visual
          ? JSON.stringify(scene.visual)
          : '';

    view.add(
      <Rect
        ref={{cardRef}}
        width={{RESOLUTION.width * 0.86}}
        height={{RESOLUTION.height * 0.78}}
        radius={{24}}
        fill={{THEME.bg}}
        stroke={{THEME.accent}}
        lineWidth={{2}}
        padding={{48}}
        direction="column"
        justifyContent="center"
        gap={{24}}
        opacity={{0}}
        layout
      >
        {{customJsx ? (
          customJsx()
        ) : (
          <>
            <Txt
              text={{scene.archetype.toUpperCase()}}
              fill={{THEME.accent}}
              fontFamily={{THEME.font}}
              fontSize={{22}}
              fontWeight={{700}}
            />
            {{scene.headline ? (
              <Txt
                ref={{headlineRef}}
                text={{scene.headline}}
                fill={{THEME.fg}}
                fontFamily={{THEME.font}}
                fontSize={{56}}
                fontWeight={{700}}
                textWrap
              />
            ) : null}}
            {{visualSummary ? (
              <Layout padding={{[12, 0]}}>
                <Txt
                  text={{visualSummary}}
                  fill={{THEME.accent}}
                  fontFamily={{THEME.font}}
                  fontSize={{28}}
                  textWrap
                />
              </Layout>
            ) : null}}
            {{scene.caption ? (
              <Txt
                ref={{captionRef}}
                text={{scene.caption}}
                fill={{THEME.fg}}
                fontFamily={{THEME.font}}
                fontSize={{30}}
                opacity={{0.9}}
                textWrap
              />
            ) : null}}
          </>
        )}}
      </Rect>,
    );

    const fadeIn = Math.min(0.4, scene.duration_sec * 0.2);
    const fadeOut = Math.min(0.3, scene.duration_sec * 0.15);
    const hold = Math.max(0.1, scene.duration_sec - fadeIn - fadeOut);

    yield* cardRef().opacity(1, fadeIn);
    yield* waitFor(hold);
    yield* all(cardRef().opacity(0, fadeOut));
    cardRef().remove();
  }}
}});
"""

    audio_meta = manifest.get("audio") or {}
    audio_comment = ""
    if audio_meta.get("voiceover") or audio_meta.get("music"):
        audio_comment = f"// Audio config: {json.dumps(audio_meta)}\n"

    project_ts = f"""import {{makeProject}} from '@motion-canvas/core';
import main from './scenes/main?scene';

{audio_comment}export default makeProject({{
  name: {json.dumps(title)},
  scenes: [main],
}});
"""

    pkg = {
        "name": _slugify(title),
        "private": True,
        "version": "0.1.0",
        "type": "module",
        "scripts": {
            "dev": "vite",
            "build": "vite build",
            "render": "vite build",
        },
        "dependencies": {
            "@motion-canvas/2d": "^3.16.0",
            "@motion-canvas/core": "^3.16.0",
        },
        "devDependencies": {
            "@motion-canvas/vite-plugin": "^3.16.0",
            "typescript": "^5.4.0",
            "vite": "^5.2.0",
        },
        "videoStudio": {
            "engine": "motion-canvas",
            "resolution": resolution,
            "fps": fps,
            "totalDurationSec": total_duration,
        },
    }

    main_file = scenes_dir / "main.tsx"
    project_file = out_path / "src" / "project.ts"
    pkg_file = out_path / "package.json"
    main_file.write_text(main_tsx, encoding="utf-8")
    project_file.write_text(project_ts, encoding="utf-8")
    pkg_file.write_text(json.dumps(pkg, indent=2) + "\n", encoding="utf-8")
    return [main_file, project_file, pkg_file]


def _compile_manim(manifest: dict[str, Any], out_path: Path) -> list[Path]:
    title = str(manifest["title"])
    resolution = str(manifest["resolution"])
    width, height = _parse_resolution(resolution)
    fps = int(manifest["fps"])
    theme = manifest["theme"]
    scenes = manifest["scenes"]
    custom_css = str(manifest.get("custom_css") or "").strip()

    scene_records = [
        {
            "id": str(s["id"]),
            "archetype": str(s["archetype"]),
            "duration_sec": float(s["duration_sec"]),
            "headline": str(s.get("headline") or ""),
            "caption": str(s.get("caption") or ""),
            "visual": s.get("visual"),
            "transition": str(s.get("transition") or "fade"),
        }
        for s in scenes
    ]

    custom_py_blocks: list[str] = []
    for s in scenes:
        if str(s.get("archetype")) != "custom":
            continue
        raw_py = str(s.get("custom_python") or "")
        if not raw_py.strip():
            continue
        dedented = textwrap.dedent(raw_py).strip("\n")
        indented = "\n".join(
            f"                {line}" if line.strip() else ""
            for line in dedented.splitlines()
        )
        custom_py_blocks.append(
            f'            if scene["id"] == {repr(str(s["id"]))}:\n'
            f"{indented}\n"
            f"                continue\n"
        )
    custom_py_dispatch = "\n".join(custom_py_blocks)
    custom_css_const = f"CUSTOM_CSS = {repr(custom_css)}\n" if custom_css else ""

    scene_py = f'''"""ManimCommunity scene generated from video.manifest.json."""

from __future__ import annotations

import json
from typing import Any

from manim import *

VIDEO_TITLE = {repr(title)}
TARGET_WIDTH = {width}
TARGET_HEIGHT = {height}
TARGET_FPS = {fps}
THEME: dict[str, str] = {repr({k: str(theme[k]) for k in REQUIRED_THEME_KEYS})}
{custom_css_const}SCENES: list[dict[str, Any]] = {repr(scene_records)}

config.pixel_width = TARGET_WIDTH
config.pixel_height = TARGET_HEIGHT
config.frame_rate = TARGET_FPS
config.background_color = THEME["bg"]


class VideoStudioScene(Scene):
    """Config-driven ManimCommunity Scene subclass."""

    def construct(self) -> None:
        accent_color = THEME["accent"]
        fg_color = THEME["fg"]
        font_name = THEME["font"]

        for scene in SCENES:
{custom_py_dispatch}            badge = Text(
                str(scene["archetype"]).upper(),
                font=font_name,
                font_size=22,
                color=accent_color,
            )
            elements = [badge]
            headline_text = str(scene.get("headline") or "").strip()
            if headline_text:
                headline = Text(
                    headline_text,
                    font=font_name,
                    font_size=42,
                    color=fg_color,
                )
                elements.append(headline)

            visual = scene.get("visual")
            if visual is not None and visual != "":
                visual_text = visual if isinstance(visual, str) else json.dumps(visual)
                visual_mob = Text(
                    visual_text[:120],
                    font=font_name,
                    font_size=24,
                    color=accent_color,
                )
                elements.append(visual_mob)

            caption = str(scene.get("caption") or "").strip()
            if caption:
                caption_mob = Text(
                    caption,
                    font=font_name,
                    font_size=26,
                    color=fg_color,
                )
                elements.append(caption_mob)

            group = VGroup(*elements).arrange(DOWN, buff=0.45)
            max_width = config.frame_width * 0.85
            if group.width > max_width:
                group.scale_to_fit_width(max_width)

            duration = float(scene["duration_sec"])
            fade_in = min(0.5, duration * 0.25)
            fade_out = min(0.4, duration * 0.2)
            hold = max(0.1, duration - fade_in - fade_out)

            self.play(FadeIn(group), run_time=fade_in)
            self.wait(hold)
            self.play(FadeOut(group), run_time=fade_out)
'''

    render_lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        "",
        'SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"',
        'cd "$SCRIPT_DIR"',
        f'RESOLUTION="{width},{height}"',
        f'FPS={fps}',
        'RAW_VIDEO="media/videos/scene/1080p60/VideoStudioScene.mp4"',
        'FINAL_VIDEO="output.mp4"',
        "",
        "if command -v manim >/dev/null 2>&1; then",
        '  manim render -r "$RESOLUTION" --fps "$FPS" -o "$RAW_VIDEO" scene.py VideoStudioScene',
        "else",
        '  echo "manim CLI not found; install ManimCommunity and ffmpeg to render MP4." >&2',
        "  exit 1",
        "fi",
        "",
        *_render_ffmpeg_mux_block(manifest),
        "",
    ]

    scene_file = out_path / "scene.py"
    render_file = out_path / "render.sh"
    scene_file.write_text(scene_py, encoding="utf-8")
    render_file.write_text("\n".join(render_lines), encoding="utf-8")
    render_file.chmod(0o755)
    return [scene_file, render_file]


def _format_srt_timestamp(total_ms: int) -> str:
    """Format a non-negative millisecond offset as HH:MM:SS,mmm."""
    clamped = max(0, int(total_ms))
    hours, rem = divmod(clamped, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def _render_subtitles_srt(manifest: dict[str, Any]) -> str:
    """Generate sequential SubRip (.srt) cues from scene durations and captions/headlines."""
    blocks: list[str] = []
    elapsed_ms = 0
    for idx, scene in enumerate(manifest["scenes"], start=1):
        dur_ms = max(1, int(round(float(scene["duration_sec"]) * 1000)))
        start_tc = _format_srt_timestamp(elapsed_ms)
        end_tc = _format_srt_timestamp(elapsed_ms + dur_ms)
        elapsed_ms += dur_ms

        raw_caption = str(scene.get("caption") or "").strip()
        raw_headline = str(scene.get("headline") or "").strip()
        raw_id = str(scene.get("id") or "scene").strip()
        cue_text = re.sub(r"\s+", " ", raw_caption or raw_headline or raw_id).strip()
        blocks.append(f"{idx}\n{start_tc} --> {end_tc}\n{cue_text}")
    return "\n\n".join(blocks) + "\n"


def _render_storyboard_html(manifest: dict[str, Any]) -> str:
    """Generate a responsive visual contact sheet inspecting all scenes and theme tokens."""
    title = str(manifest["title"])
    engine = str(manifest["engine"])
    resolution = str(manifest["resolution"])
    fps = int(manifest["fps"])
    theme = manifest["theme"]
    bg = str(theme["bg"])
    fg = str(theme["fg"])
    accent = str(theme["accent"])
    font = str(theme["font"])
    scenes = manifest["scenes"]
    total_sec = round(sum(float(s["duration_sec"]) for s in scenes), 3)

    cards_html: list[str] = []
    elapsed_ms = 0
    for idx, scene in enumerate(scenes, start=1):
        sid = html.escape(str(scene["id"]))
        archetype = str(scene["archetype"])
        dur = float(scene["duration_sec"])
        dur_ms = max(1, int(round(dur * 1000)))
        start_tc = _format_srt_timestamp(elapsed_ms)
        end_tc = _format_srt_timestamp(elapsed_ms + dur_ms)
        elapsed_ms += dur_ms

        headline_raw = str(scene.get("headline") or "").strip() or str(scene["id"])
        headline = html.escape(headline_raw)
        caption = str(scene.get("caption") or "").strip()
        transition = html.escape(str(scene.get("transition") or "fade"))
        visual_html = _render_visual_html(scene.get("visual"), archetype)
        if not visual_html and archetype == "custom":
            slot_names = [
                slot
                for slot in ("custom_html", "custom_tsx", "custom_python")
                if isinstance(scene.get(slot), str) and scene[slot].strip()
            ]
            if slot_names:
                visual_html = f'<div class="scene-visual-note">Custom slot: {html.escape(", ".join(slot_names))}</div>'
        caption_html = (
            f'<p class="sb-caption">{html.escape(caption)}</p>'
            if caption
            else '<p class="sb-caption sb-caption--empty">No spoken caption (uses headline cue)</p>'
        )

        cards_html.append(
            f"""      <article class="sb-card" data-scene-number="{idx}" data-scene-id="{sid}" data-archetype="{html.escape(archetype)}">
        <div class="sb-card-header">
          <span class="sb-scene-num">Scene {idx:02d}</span>
          <span class="sb-badge">{html.escape(archetype)}</span>
          <span class="sb-duration">{dur:g}s</span>
        </div>
        <div class="sb-frame">
          <div class="sb-frame-accent" aria-hidden="true"></div>
          <div class="sb-frame-meta">
            <span>#{sid}</span>
            <span>{transition}</span>
          </div>
          <h2 class="sb-headline">{headline}</h2>
          {visual_html}
        </div>
        <div class="sb-card-footer">
          {caption_html}
          <div class="sb-timecode">{start_tc} &rarr; {end_tc}</div>
        </div>
      </article>"""
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} — Storyboard Contact Sheet</title>
  <style>
    :root {{
      --bg: {html.escape(bg)};
      --fg: {html.escape(fg)};
      --accent: {html.escape(accent)};
      --font: {json.dumps(font)}, "Inter", system-ui, -apple-system, sans-serif;
    }}
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0;
      padding: 0;
      background: #060911;
      color: #f8fafc;
      font-family: var(--font);
      line-height: 1.5;
      overflow-x: clip;
    }}
    .sb-shell {{
      width: min(100% - 2rem, 1320px);
      margin: 0 auto;
      padding: 2rem 0 3.5rem;
    }}
    .sb-header {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: flex-end;
      gap: 1.25rem;
      padding-bottom: 1.5rem;
      margin-bottom: 1.75rem;
      border-bottom: 1px solid rgba(148, 163, 184, 0.22);
    }}
    .sb-eyebrow {{
      margin: 0 0 0.35rem;
      font-size: 0.78rem;
      letter-spacing: 0.1em;
      text-transform: uppercase;
      color: var(--accent);
      font-weight: 700;
    }}
    .sb-title {{
      margin: 0;
      font-size: clamp(1.5rem, 3vw, 2.35rem);
      line-height: 1.15;
    }}
    .sb-specs {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.6rem;
      margin-top: 0.75rem;
    }}
    .sb-pill {{
      padding: 0.28rem 0.7rem;
      border-radius: 999px;
      font-size: 0.82rem;
      background: rgba(148, 163, 184, 0.14);
      border: 1px solid rgba(148, 163, 184, 0.24);
      color: #e2e8f0;
    }}
    .sb-theme-preview {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.65rem;
      padding: 0.85rem 1rem;
      border-radius: 12px;
      background: rgba(15, 23, 42, 0.75);
      border: 1px solid rgba(148, 163, 184, 0.22);
    }}
    .sb-swatch {{
      display: inline-flex;
      align-items: center;
      gap: 0.45rem;
      font-size: 0.8rem;
      color: #cbd5e1;
    }}
    .sb-chip {{
      width: 18px;
      height: 18px;
      border-radius: 5px;
      border: 1px solid rgba(255, 255, 255, 0.35);
      display: inline-block;
      flex-shrink: 0;
    }}
    .sb-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 1fr));
      gap: 1.25rem;
    }}
    .sb-card {{
      display: flex;
      flex-direction: column;
      background: #0f172a;
      border: 1px solid rgba(148, 163, 184, 0.24);
      border-radius: 14px;
      overflow: hidden;
    }}
    .sb-card-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      padding: 0.75rem 1rem;
      border-bottom: 1px solid rgba(148, 163, 184, 0.18);
      font-size: 0.82rem;
    }}
    .sb-scene-num {{
      font-weight: 700;
      color: #f8fafc;
    }}
    .sb-badge {{
      padding: 0.18rem 0.55rem;
      border-radius: 999px;
      background: var(--accent);
      color: var(--bg);
      font-weight: 700;
      font-size: 0.74rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }}
    .sb-duration {{
      font-variant-numeric: tabular-nums;
      color: #94a3b8;
      font-weight: 600;
    }}
    .sb-frame {{
      position: relative;
      background: radial-gradient(circle at top right, color-mix(in srgb, var(--accent) 18%, transparent), transparent 60%), var(--bg);
      color: var(--fg);
      padding: 1.15rem 1rem;
      min-height: 170px;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 0.65rem;
    }}
    .sb-frame-accent {{
      position: absolute;
      top: 0;
      left: 0;
      right: 0;
      height: 3px;
      background: var(--accent);
    }}
    .sb-frame-meta {{
      display: flex;
      justify-content: space-between;
      font-size: 0.74rem;
      color: var(--accent);
      opacity: 0.9;
    }}
    .sb-headline {{
      margin: 0;
      font-size: 1.12rem;
      line-height: 1.25;
      color: var(--fg);
    }}
    .flow-nodes {{ display: flex; flex-wrap: wrap; gap: 0.35rem; }}
    .flow-node, .cta-pill {{
      padding: 0.2rem 0.5rem;
      border-radius: 6px;
      border: 1px solid var(--accent);
      font-size: 0.75rem;
    }}
    .metric-callout {{ display: flex; align-items: baseline; gap: 0.5rem; }}
    .metric-value {{ font-size: 1.35rem; font-weight: 800; color: var(--accent); }}
    .scene-code {{
      margin: 0;
      padding: 0.5rem 0.65rem;
      border-radius: 6px;
      background: rgba(2, 6, 23, 0.75);
      font-size: 0.74rem;
      overflow-x: auto;
    }}
    .sb-card-footer {{
      padding: 0.85rem 1rem;
      display: flex;
      flex-direction: column;
      gap: 0.45rem;
      border-top: 1px solid rgba(148, 163, 184, 0.16);
      margin-top: auto;
    }}
    .sb-caption {{
      margin: 0;
      font-size: 0.88rem;
      color: #cbd5e1;
    }}
    .sb-caption--empty {{
      color: #64748b;
      font-style: italic;
    }}
    .sb-timecode {{
      font-family: ui-monospace, SFMono-Regular, monospace;
      font-size: 0.75rem;
      color: #94a3b8;
    }}
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{ transition: none !important; animation: none !important; }}
    }}
  </style>
</head>
<body>
  <main id="storyboard" class="sb-shell" data-engine="{html.escape(engine)}" data-resolution="{html.escape(resolution)}" data-fps="{fps}">
    <header class="sb-header">
      <div>
        <p class="sb-eyebrow">Storyboard Contact Sheet</p>
        <h1 class="sb-title">{html.escape(title)}</h1>
        <div class="sb-specs">
          <span class="sb-pill">Engine: {html.escape(engine)}</span>
          <span class="sb-pill">Resolution: {html.escape(resolution)}</span>
          <span class="sb-pill">FPS: {fps}</span>
          <span class="sb-pill">Scenes: {len(scenes)}</span>
          <span class="sb-pill">Total: {total_sec}s</span>
        </div>
      </div>
      <aside class="sb-theme-preview" aria-label="Color and font theme preview">
        <span class="sb-swatch"><span class="sb-chip" style="background:{html.escape(bg)}"></span>bg {html.escape(bg)}</span>
        <span class="sb-swatch"><span class="sb-chip" style="background:{html.escape(fg)}"></span>fg {html.escape(fg)}</span>
        <span class="sb-swatch"><span class="sb-chip" style="background:{html.escape(accent)}"></span>accent {html.escape(accent)}</span>
        <span class="sb-swatch">font: {html.escape(font)}</span>
      </aside>
    </header>
    <section class="sb-grid" aria-label="Storyboard scenes">
{chr(10).join(cards_html)}
    </section>
  </main>
</body>
</html>
"""


def _load_manifest_arg(
    manifest_path_or_dict: Path | str | dict[str, Any] | None,
    root: Path | str | None,
) -> tuple[dict[str, Any], Path | None]:
    if isinstance(manifest_path_or_dict, dict):
        return json.loads(json.dumps(manifest_path_or_dict)), None
    if isinstance(manifest_path_or_dict, (str, Path)):
        path = _resolve_path(manifest_path_or_dict, root)
        if path.is_dir():
            path = path / "video.manifest.json"
        if not path.is_file():
            raise FileNotFoundError(f"Video manifest file not found: {path}")
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Video manifest must decode to a JSON object: {path}")
        return data, path
    raise ValueError("manifest_path_or_dict must be a dict, file path, or directory.")


def build_video(
    manifest_path_or_dict: Path | str | dict[str, Any] | None = None,
    out_dir: Path | str | None = None,
    engine_override: str | None = None,
    root: Path | str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Compile video.manifest.json into Hyperframes, Motion Canvas, or Manim artifacts."""
    source = (
        manifest_path_or_dict
        if manifest_path_or_dict is not None
        else (kwargs.get("manifest_path") or kwargs.get("manifest"))
    )
    if source is None and root is not None:
        default_manifest = Path(root).resolve() / "video.manifest.json"
        if default_manifest.is_file():
            source = default_manifest

    override = engine_override if engine_override is not None else kwargs.get("engine")
    manifest, source_path = _load_manifest_arg(source, root)
    if override:
        manifest["engine"] = override

    engine = str(manifest.get("engine", "hyperframes"))
    validation = validate_video_manifest(manifest)
    if not validation["ok"]:
        return {
            "ok": False,
            "code": "INVALID_MANIFEST",
            "engine": engine,
            "files": [],
            "total_duration_sec": validation["total_duration_sec"],
            "warnings": validation["warnings"],
            "errors": validation["errors"],
        }

    if out_dir is None:
        out_path = source_path.parent / "dist" if source_path is not None else _resolve_path("dist", root)
    else:
        out_path = _resolve_path(out_dir, root)
    out_path.mkdir(parents=True, exist_ok=True)

    if engine == "hyperframes":
        written = _compile_hyperframes(manifest, out_path)
    elif engine == "motion-canvas":
        written = _compile_motion_canvas(manifest, out_path)
    elif engine == "manim":
        written = _compile_manim(manifest, out_path)
    else:
        return {
            "ok": False,
            "code": "UNSUPPORTED_ENGINE",
            "engine": engine,
            "files": [],
            "total_duration_sec": validation["total_duration_sec"],
            "warnings": validation["warnings"],
            "errors": [f"Unsupported engine {engine!r}."],
        }

    srt_file = out_path / "subtitles.srt"
    srt_file.write_text(_render_subtitles_srt(manifest), encoding="utf-8")
    storyboard_file = out_path / "storyboard.html"
    storyboard_file.write_text(_render_storyboard_html(manifest), encoding="utf-8")
    written.extend([srt_file, storyboard_file])

    return {
        "ok": True,
        "engine": engine,
        "files": [str(p) for p in written],
        "total_duration_sec": validation["total_duration_sec"],
        "warnings": validation["warnings"],
        "errors": [],
    }


class _HTMLSyntaxChecker(HTMLParser):
    """Validate HTML tag pairing, title, main landmark, and scene presence."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.tag_errors: list[str] = []
        self.has_title = False
        self.title_text: list[str] = []
        self._in_title = False
        self.has_main = False
        self.scene_count = 0
        self.stylesheets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "title":
            self.has_title = True
            self._in_title = True
        elif t == "main":
            self.has_main = True
        elif t == "section":
            cls = attr_map.get("class", "")
            if "scene" in cls or attr_map.get("data-scene-id"):
                self.scene_count += 1
        elif t == "link" and "stylesheet" in attr_map.get("rel", "").lower():
            href = attr_map.get("href", "").strip()
            if href:
                self.stylesheets.append(href)

        if t not in _HTML_VOID_ELEMENTS:
            self.stack.append(t)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        if t == "link" and "stylesheet" in attr_map.get("rel", "").lower():
            href = attr_map.get("href", "").strip()
            if href:
                self.stylesheets.append(href)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        if t in _HTML_VOID_ELEMENTS:
            return
        if not self.stack:
            self.tag_errors.append(f"Unexpected closing </{t}> tag.")
            return
        if self.stack[-1] == t:
            self.stack.pop()
            return
        if t in self.stack:
            unclosed = []
            while self.stack and self.stack[-1] != t:
                unclosed.append(self.stack.pop())
            self.stack.pop()
            self.tag_errors.append(
                f"Unclosed HTML tag(s) before </{t}>: {', '.join(unclosed)}."
            )
        else:
            self.tag_errors.append(f"Mismatched closing </{t}> tag.")

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_text.append(data)


def _check_html_file(
    html_path: Path,
    defects: list[dict[str, Any]],
    errors: list[str],
    warnings: list[str],
) -> None:
    content = html_path.read_text(encoding="utf-8", errors="replace")
    if not content.strip():
        _add_defect(
            defects,
            errors,
            warnings,
            code="HTML_SYNTAX",
            severity="error",
            message=f"{html_path.name} is empty.",
            remediation="Rebuild Hyperframes HTML output with brickai video build.",
        )
        return

    checker = _HTMLSyntaxChecker()
    checker.feed(content)
    checker.close()

    for err_msg in checker.tag_errors:
        _add_defect(
            defects,
            errors,
            warnings,
            code="HTML_SYNTAX",
            severity="error",
            message=f"HTML syntax error in {html_path.name}: {err_msg}",
            remediation="Fix mismatched or unclosed HTML tags in generated index.html.",
        )

    if checker.stack:
        _add_defect(
            defects,
            errors,
            warnings,
            code="HTML_SYNTAX",
            severity="error",
            message=f"Unclosed HTML tag(s) at EOF in {html_path.name}: {', '.join(checker.stack)}.",
            remediation="Close all open HTML tags in generated index.html.",
        )

    if not checker.has_title or not "".join(checker.title_text).strip():
        _add_defect(
            defects,
            errors,
            warnings,
            code="HTML_STRUCTURE",
            severity="error",
            message=f"{html_path.name} is missing a non-empty <title> element.",
            remediation="Include a <title> matching the manifest title.",
        )

    if not checker.has_main:
        _add_defect(
            defects,
            errors,
            warnings,
            code="HTML_STRUCTURE",
            severity="error",
            message=f"{html_path.name} is missing a <main> stage landmark.",
            remediation="Wrap Hyperframes scenes inside <main id=\"stage\">.",
        )

    for href in checker.stylesheets:
        if "://" in href or href.startswith("//"):
            continue
        css_path = (html_path.parent / href).resolve()
        if not css_path.is_relative_to(html_path.parent.resolve()) or not css_path.is_file():
            _add_defect(
                defects,
                errors,
                warnings,
                code="MISSING_STYLESHEET",
                severity="error",
                message=f"Referenced stylesheet {href!r} is missing next to {html_path.name}.",
                remediation="Ensure styles.css is generated alongside index.html.",
            )
        else:
            css_text = css_path.read_text(encoding="utf-8", errors="replace")
            if css_text.count("{") != css_text.count("}"):
                _add_defect(
                    defects,
                    errors,
                    warnings,
                    code="CSS_SYNTAX",
                    severity="error",
                    message=f"Unbalanced braces in {css_path.name}.",
                    remediation="Fix CSS syntax in styles.css.",
                )


def _check_python_file(
    py_path: Path,
    defects: list[dict[str, Any]],
    errors: list[str],
    warnings: list[str],
) -> None:
    source = py_path.read_text(encoding="utf-8", errors="replace")
    try:
        tree = ast.parse(source, filename=str(py_path))
    except SyntaxError as exc:
        _add_defect(
            defects,
            errors,
            warnings,
            code="PYTHON_SYNTAX",
            severity="error",
            message=f"SyntaxError in {py_path.name} at line {exc.lineno}: {exc.msg}",
            remediation="Fix Python syntax errors in scene.py so ast.parse succeeds.",
        )
        return

    imports_manim = any(
        (isinstance(node, ast.Import) and any(alias.name == "manim" for alias in node.names))
        or (isinstance(node, ast.ImportFrom) and node.module == "manim")
        for node in ast.walk(tree)
    )
    if imports_manim:
        has_scene_class = any(
            isinstance(node, ast.ClassDef)
            and any(
                (isinstance(base, ast.Name) and base.id.endswith("Scene"))
                or (isinstance(base, ast.Attribute) and base.attr.endswith("Scene"))
                for base in node.bases
            )
            for node in tree.body
        )
        if not has_scene_class:
            _add_defect(
                defects,
                errors,
                warnings,
                code="MANIM_SCENE_MISSING",
                severity="error",
                message=f"{py_path.name} imports manim but defines no Scene subclass.",
                remediation="Define a ManimCommunity Scene subclass with construct(self).",
            )


def _check_motion_canvas_dir(
    target_dir: Path,
    defects: list[dict[str, Any]],
    errors: list[str],
    warnings: list[str],
) -> None:
    pkg_path = target_dir / "package.json"
    if pkg_path.is_file():
        try:
            json.loads(pkg_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            _add_defect(
                defects,
                errors,
                warnings,
                code="PACKAGE_JSON_SYNTAX",
                severity="error",
                message=f"Invalid package.json: {exc}",
                remediation="Fix JSON syntax in package.json.",
            )

    tsx_path = target_dir / "src" / "scenes" / "main.tsx"
    if tsx_path.is_file():
        tsx_text = tsx_path.read_text(encoding="utf-8", errors="replace")
        if not tsx_text.strip() or "makeScene2D" not in tsx_text:
            _add_defect(
                defects,
                errors,
                warnings,
                code="MOTION_CANVAS_SYNTAX",
                severity="error",
                message=f"{tsx_path.name} is missing makeScene2D definition.",
                remediation="Rebuild Motion Canvas scene via brickai video build.",
            )


def verify_video(
    target_dir_or_manifest: Path | str | dict[str, Any] | None = None,
    max_iterations: int = MAX_VERIFY_ITERATIONS,
    root: Path | str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Verify manifest pacing, caption density, ffmpeg availability, and HTML/Python syntax."""
    if (
        isinstance(max_iterations, bool)
        or not isinstance(max_iterations, int)
        or max_iterations < 1
        or max_iterations > MAX_VERIFY_ITERATIONS
    ):
        raise ValueError(
            f"max_iterations must be an integer between 1 and {MAX_VERIFY_ITERATIONS}."
        )

    target = (
        target_dir_or_manifest
        if target_dir_or_manifest is not None
        else (kwargs.get("manifest") or kwargs.get("manifest_path") or kwargs.get("out_dir") or ".")
    )

    defects: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    manifest: dict[str, Any] | None = None
    artifact_dir: Path | None = None
    html_files: list[Path] = []
    py_files: list[Path] = []

    if isinstance(target, dict):
        manifest = target
        if kwargs.get("out_dir") is not None:
            artifact_dir = _resolve_path(kwargs["out_dir"], root)
    else:
        resolved = _resolve_path(target, root)
        if resolved.is_dir():
            artifact_dir = resolved
            manifest_file = resolved / "video.manifest.json"
            if manifest_file.is_file():
                try:
                    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                except json.JSONDecodeError as exc:
                    _add_defect(
                        defects,
                        errors,
                        warnings,
                        code="MANIFEST_JSON_ERROR",
                        severity="error",
                        message=f"Invalid JSON in {manifest_file.name}: {exc}",
                        remediation="Fix JSON syntax in video.manifest.json.",
                    )
        elif resolved.is_file():
            if resolved.suffix.lower() == ".json":
                try:
                    manifest = json.loads(resolved.read_text(encoding="utf-8"))
                except json.JSONDecodeError as exc:
                    _add_defect(
                        defects,
                        errors,
                        warnings,
                        code="MANIFEST_JSON_ERROR",
                        severity="error",
                        message=f"Invalid JSON in {resolved.name}: {exc}",
                        remediation="Fix JSON syntax in manifest file.",
                    )
                if kwargs.get("out_dir") is not None:
                    artifact_dir = _resolve_path(kwargs["out_dir"], root)
                elif resolved.name == "video.manifest.json":
                    artifact_dir = resolved.parent
            elif resolved.suffix.lower() in {".html", ".htm"}:
                html_files.append(resolved)
                sibling_manifest = resolved.parent / "video.manifest.json"
                if sibling_manifest.is_file():
                    manifest = json.loads(sibling_manifest.read_text(encoding="utf-8"))
            elif resolved.suffix.lower() == ".py":
                py_files.append(resolved)
                sibling_manifest = resolved.parent / "video.manifest.json"
                if sibling_manifest.is_file():
                    manifest = json.loads(sibling_manifest.read_text(encoding="utf-8"))
            else:
                artifact_dir = resolved.parent
        else:
            raise FileNotFoundError(f"Verification target not found: {resolved}")

    if artifact_dir is not None and artifact_dir.is_dir():
        if (artifact_dir / "index.html").is_file():
            html_files.append(artifact_dir / "index.html")
        if (artifact_dir / "scene.py").is_file():
            py_files.append(artifact_dir / "scene.py")
        if (artifact_dir / "src" / "scenes" / "main.tsx").is_file() or (artifact_dir / "package.json").is_file():
            _check_motion_canvas_dir(artifact_dir, defects, errors, warnings)

    if manifest is not None:
        val = validate_video_manifest(manifest)
        for err in val["errors"]:
            code = "MANIFEST_VALIDATION"
            remediation = "Fix video.manifest.json schema, pacing (0.5..60s), unique IDs, or captions (<=25 words)."
            if "duration_sec" in err:
                code = "PACING_DURATION"
                remediation = "Adjust scene duration_sec to stay within 0.5..60 seconds."
            elif "Caption density" in err:
                code = "CAPTION_DENSITY"
                remediation = "Trim scene caption to <= 25 words (fail threshold > 30)."
            elif "Duplicate scene id" in err:
                code = "DUPLICATE_SCENE_ID"
                remediation = "Ensure every scene in scenes[] has a unique id."
            _add_defect(
                defects,
                errors,
                warnings,
                code=code,
                severity="error",
                message=err,
                remediation=remediation,
            )
        for warn in val["warnings"]:
            _add_defect(
                defects,
                errors,
                warnings,
                code="CAPTION_DENSITY_WARNING",
                severity="warning",
                message=warn,
                remediation="Trim caption toward <= 20 words for crisp readability.",
            )

    for html_path in html_files:
        _check_html_file(html_path, defects, errors, warnings)
    for py_path in py_files:
        _check_python_file(py_path, defects, errors, warnings)

    has_any_target = (
        manifest is not None
        or bool(html_files)
        or bool(py_files)
        or (
            artifact_dir is not None
            and (
                (artifact_dir / "src" / "scenes" / "main.tsx").is_file()
                or (artifact_dir / "package.json").is_file()
            )
        )
    )
    if not has_any_target and not errors:
        _add_defect(
            defects,
            errors,
            warnings,
            code="MISSING_VIDEO_ARTIFACTS",
            severity="error",
            message="No video.manifest.json or generated video artifacts found at target.",
            remediation="Run brickai video init and brickai video build before verifying.",
        )

    ffmpeg_available = shutil.which("ffmpeg") is not None
    remediation_list = list(
        dict.fromkeys(d["remediation"] for d in defects if isinstance(d.get("remediation"), str) and d["remediation"])
    )

    return {
        "ok": len(errors) == 0,
        "ffmpeg_available": ffmpeg_available,
        "max_iterations": max_iterations,
        "iterations_run": 1,
        "defects": defects,
        "remediation": remediation_list,
        "errors": errors,
        "warnings": warnings,
    }


_VIDEO_ENGINE_REQUIRED_BINARIES: dict[str, tuple[str, ...]] = {
    "hyperframes": ("ffmpeg",),
    "manim": ("manim", "ffmpeg"),
    "motion-canvas": ("npx",),
}


def _detect_built_video_engine(target_dir: Path) -> str | None:
    """Infer compiled video engine from build artifacts inside ``target_dir``."""
    if (target_dir / "scene.py").is_file():
        return "manim"

    pkg_file = target_dir / "package.json"
    if pkg_file.is_file():
        pkg_text = pkg_file.read_text(encoding="utf-8", errors="ignore")
        if (
            (target_dir / "src" / "project.ts").is_file()
            or (target_dir / "src" / "scenes" / "main.tsx").is_file()
            or "motion-canvas" in pkg_text
        ):
            return "motion-canvas"
        if "hyperframes" in pkg_text:
            return "hyperframes"
        return "motion-canvas"

    render_sh = target_dir / "render.sh"
    if render_sh.is_file():
        sh_text = render_sh.read_text(encoding="utf-8", errors="ignore")
        if "manim" in sh_text:
            return "manim"
        return "hyperframes"

    index_html = target_dir / "index.html"
    if index_html.is_file():
        html_text = index_html.read_text(encoding="utf-8", errors="ignore")
        if 'data-engine="hyperframes"' in html_text or "hyperframes" in html_text:
            return "hyperframes"

    return None


def _video_render_plan(engine: str, work_dir: Path) -> tuple[list[str], Path]:
    """Return ``(planned_command, expected_output_path)`` for a built video dir."""
    render_sh = work_dir / "render.sh"
    if engine == "hyperframes":
        cmd = (
            ["bash", str(render_sh)]
            if render_sh.is_file()
            else [
                "npx",
                "--no-install",
                "hyperframes",
                "render",
                str(work_dir / "index.html"),
                "--out",
                str(work_dir / "output.mp4"),
            ]
        )
        return cmd, work_dir / "output.mp4"
    if engine == "manim":
        cmd = (
            ["bash", str(render_sh)]
            if render_sh.is_file()
            else [
                "manim",
                "render",
                str(work_dir / "scene.py"),
                "VideoStudioScene",
                "-o",
                str(work_dir / "output.mp4"),
            ]
        )
        return cmd, work_dir / "output.mp4"
    if engine == "motion-canvas":
        return ["npx", "vite", "build"], work_dir / "dist"
    raise ValueError(f"Unsupported video engine {engine!r}.")


def _video_missing_binary_remediation(
    engine: str,
    missing: list[str],
    planned_command: list[str],
) -> str:
    cmd_str = " ".join(planned_command)
    if engine == "hyperframes":
        return (
            "Install ffmpeg on PATH (e.g. `brew install ffmpeg` or `apt install ffmpeg`) "
            f"and Hyperframes CLI if needed, then run `{cmd_str}`."
        )
    if engine == "manim":
        return (
            f"Install missing binary/binaries ({', '.join(missing)}) — "
            "`pip install manim` and install `ffmpeg` on PATH — "
            f"then run `{cmd_str}`."
        )
    return (
        "Install Node.js/npm (which provides `npx`) and run `npm install` in the project directory, "
        f"then run `{cmd_str}`."
    )


_HEX6_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_HEX3_RE = re.compile(r"^#([0-9a-fA-F])([0-9a-fA-F])([0-9a-fA-F])$")
_HEX0X_RE = re.compile(r"^0x([0-9a-fA-F]{6})$", re.IGNORECASE)
_RGB_RE = re.compile(r"^rgb\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})\s*\)$", re.IGNORECASE)
_COLOR_NAME_RE = re.compile(r"^[A-Za-z]+$")


def _normalize_ffmpeg_color(value: Any, fallback: str = "#090d16") -> str:
    """Sanitize a CSS color value into a safe FFmpeg color literal."""
    if not isinstance(value, str):
        return fallback
    raw = value.strip()
    if _HEX6_RE.match(raw):
        return raw.lower()
    m3 = _HEX3_RE.match(raw)
    if m3:
        return "#" + "".join(ch * 2 for ch in m3.groups()).lower()
    m0x = _HEX0X_RE.match(raw)
    if m0x:
        return f"#{m0x.group(1).lower()}"
    mrgb = _RGB_RE.match(raw)
    if mrgb:
        r, g, b = (min(255, int(part)) for part in mrgb.groups())
        return f"#{r:02x}{g:02x}{b:02x}"
    if _COLOR_NAME_RE.match(raw):
        return raw.lower()
    return fallback


def _resolve_local_audio_asset(
    candidates: list[str],
    search_dirs: list[Path],
    root: str | Path | None,
) -> Path | None:
    """Locate an existing local audio file without escaping workspace root."""
    root_resolved = Path(root).resolve() if root is not None else None
    for base_dir in search_dirs:
        base_resolved = base_dir.resolve()
        for rel in candidates:
            if not rel or not isinstance(rel, str):
                continue
            raw_path = Path(rel)
            candidate = (raw_path if raw_path.is_absolute() else base_resolved / raw_path).resolve()
            if root_resolved is not None:
                if not candidate.is_relative_to(root_resolved):
                    continue
            elif not candidate.is_relative_to(base_resolved):
                continue
            if candidate.is_file():
                return candidate
    return None


def _try_load_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
        return loaded if isinstance(loaded, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _extract_hyperframes_render_spec(
    work_dir: Path,
    manifest: dict[str, Any] | None,
    source_dir: Path | None,
    root: str | Path | None,
) -> dict[str, Any]:
    """Extract resolution, fps, theme colors, scene durations, and local audio for FFmpeg."""
    if manifest is None:
        local_manifest = work_dir / "video.manifest.json"
        if local_manifest.is_file():
            manifest = _try_load_json_dict(local_manifest)

    resolution = "1920x1080"
    fps = 30
    bg = "#090d16"
    accent = "#38bdf8"
    scene_durations: list[float] = []
    voiceover_candidates: list[str] = []

    if isinstance(manifest, dict):
        raw_res = str(manifest.get("resolution") or "")
        if raw_res in ALLOWED_RESOLUTIONS or re.match(r"^\d+x\d+$", raw_res):
            resolution = raw_res
        raw_fps = manifest.get("fps")
        if isinstance(raw_fps, int) and not isinstance(raw_fps, bool) and raw_fps > 0:
            fps = raw_fps
        theme = manifest.get("theme")
        if isinstance(theme, dict):
            bg = _normalize_ffmpeg_color(theme.get("bg"), "#090d16")
            accent = _normalize_ffmpeg_color(theme.get("accent"), "#38bdf8")
        for scene in manifest.get("scenes") or []:
            if isinstance(scene, dict) and _is_number(scene.get("duration_sec")):
                scene_durations.append(max(DURATION_MIN_SEC, float(scene["duration_sec"])))
        audio_cfg = manifest.get("audio")
        if isinstance(audio_cfg, dict) and isinstance(audio_cfg.get("voiceover"), str):
            vo_val = audio_cfg["voiceover"].strip()
            if vo_val:
                voiceover_candidates.append(vo_val)
    else:
        index_html = work_dir / "index.html"
        if index_html.is_file():
            html_text = index_html.read_text(encoding="utf-8", errors="replace")
            res_match = re.search(r'data-resolution="(\d+x\d+)"', html_text)
            if res_match:
                resolution = res_match.group(1)
            fps_match = re.search(r'data-fps="(\d+)"', html_text)
            if fps_match:
                fps = max(1, int(fps_match.group(1)))
            tl_match = re.search(r"const\s+timeline\s*=\s*(\[.*?\]);", html_text)
            if tl_match:
                try:
                    tl_items = json.loads(tl_match.group(1).replace("<\\/", "</"))
                    if isinstance(tl_items, list):
                        for item in tl_items:
                            if isinstance(item, dict) and _is_number(item.get("duration")):
                                scene_durations.append(max(DURATION_MIN_SEC, float(item["duration"])))
                except json.JSONDecodeError:
                    pass

        styles_css = work_dir / "styles.css"
        if styles_css.is_file():
            css_text = styles_css.read_text(encoding="utf-8", errors="replace")
            bg_match = re.search(r"--bg:\s*([^;]+);", css_text)
            if bg_match:
                bg = _normalize_ffmpeg_color(bg_match.group(1), "#090d16")
            acc_match = re.search(r"--accent:\s*([^;]+);", css_text)
            if acc_match:
                accent = _normalize_ffmpeg_color(acc_match.group(1), "#38bdf8")

        render_sh = work_dir / "render.sh"
        if render_sh.is_file():
            sh_text = render_sh.read_text(encoding="utf-8", errors="replace")
            if not scene_durations:
                dur_match = re.search(r"^DURATION=([0-9.]+)\s*$", sh_text, re.MULTILINE)
                if dur_match:
                    scene_durations.append(max(DURATION_MIN_SEC, float(dur_match.group(1))))
            vo_match = re.search(r"^VOICEOVER=(.+)$", sh_text, re.MULTILINE)
            if vo_match:
                try:
                    vo_parsed = json.loads(vo_match.group(1).strip())
                    if isinstance(vo_parsed, str) and vo_parsed.strip():
                        voiceover_candidates.append(vo_parsed.strip())
                except json.JSONDecodeError:
                    pass

    if not scene_durations:
        scene_durations = [3.0]

    for default_vo in ("audio/voiceover.wav", "audio/_combined_voiceover.wav"):
        if default_vo not in voiceover_candidates:
            voiceover_candidates.append(default_vo)

    search_dirs = [work_dir]
    if source_dir is not None and source_dir.resolve() != work_dir.resolve():
        search_dirs.append(source_dir)
    voiceover_path = _resolve_local_audio_asset(voiceover_candidates, search_dirs, root)

    width, height = _parse_resolution(resolution)
    total_duration_sec = round(sum(scene_durations), 3)
    return {
        "width": width,
        "height": height,
        "fps": fps,
        "bg": bg,
        "accent": accent,
        "scene_durations": scene_durations,
        "total_duration_sec": total_duration_sec,
        "voiceover_path": voiceover_path,
    }


def _build_ffmpeg_direct_command(
    ffmpeg_bin: str,
    spec: dict[str, Any],
    out_mp4: Path,
) -> list[str]:
    width: int = spec["width"]
    height: int = spec["height"]
    fps: int = spec["fps"]
    bg: str = spec["bg"]
    accent: str = spec["accent"]
    scene_durations: list[float] = spec["scene_durations"]
    total_duration_sec: float = spec["total_duration_sec"]
    voiceover_path: Path | None = spec["voiceover_path"]

    cmd: list[str] = [ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error"]
    filters: list[str] = []
    v_labels: list[str] = []
    bar_h = max(4, height // 90)
    bar_y = height - bar_h
    num_scenes = len(scene_durations)

    for idx, dur in enumerate(scene_durations):
        cmd.extend(["-f", "lavfi", "-i", f"color=c={bg}:s={width}x{height}:d={dur}:r={fps}"])
        bar_w = max(1, int(round(width * ((idx + 1) / num_scenes))))
        filters.append(f"[{idx}:v]drawbox=x=0:y={bar_y}:w={bar_w}:h={bar_h}:color={accent}:t=fill[v{idx}]")
        v_labels.append(f"[v{idx}]")

    joined_v = "".join(v_labels)
    filters.append(f"{joined_v}concat=n={num_scenes}:v=1:a=0,format=yuv420p[v]")

    if voiceover_path is not None:
        audio_idx = num_scenes
        cmd.extend(["-i", str(voiceover_path)])
        filters.append(f"[{audio_idx}:a]apad[a]")

    cmd.extend(["-filter_complex", ";".join(filters), "-map", "[v]"])
    if voiceover_path is not None:
        cmd.extend(["-map", "[a]"])
    cmd.extend(["-c:v", "libx264", "-preset", "ultrafast", "-tune", "stillimage"])
    if voiceover_path is not None:
        cmd.extend(["-c:a", "aac"])
    cmd.extend(["-t", str(total_duration_sec), "-movflags", "+faststart", str(out_mp4)])
    return cmd


def _render_hyperframes_ffmpeg_direct(
    ffmpeg_bin: str,
    work_dir: Path,
    manifest: dict[str, Any] | None,
    source_dir: Path | None,
    root: str | Path | None,
) -> dict[str, Any]:
    """Render a playable slideshow MP4 directly via FFmpeg when Hyperframes CLI is absent."""
    spec = _extract_hyperframes_render_spec(work_dir, manifest, source_dir, root)
    out_mp4 = work_dir / "output.mp4"
    cmd = _build_ffmpeg_direct_command(ffmpeg_bin, spec, out_mp4)
    proc = subprocess.run(
        cmd,
        cwd=str(work_dir),
        check=False,
        capture_output=True,
        text=True,
    )
    rc = proc.returncode
    result: dict[str, Any] = {
        "ok": rc == 0,
        "engine": "hyperframes",
        "backend": "ffmpeg-direct",
        "work_dir": str(work_dir),
        "output_path": str(out_mp4) if rc == 0 else None,
        "planned_command": cmd,
        "total_duration_sec": spec["total_duration_sec"],
        "audio_muxed": spec["voiceover_path"] is not None,
        "returncode": rc,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
    if rc != 0:
        result["code"] = "RENDER_FAILED"
        result["remediation"] = (
            f"FFmpeg direct render exited with code {rc}. Review stderr and run `{' '.join(cmd)}` manually."
        )
    return result


def render_video(
    target_dir_or_manifest: str | Path,
    out_dir: str | Path | None = None,
    root: str | Path | None = None,
    *,
    engine: str | None = None,
) -> dict[str, Any]:
    """Build (if given a manifest) and render a Video Studio project via its engine CLI."""
    resolved = _resolve_path(target_dir_or_manifest, root)
    if not resolved.exists():
        raise FileNotFoundError(f"Video render target not found: {resolved}")

    work_dir: Path
    detected_engine: str | None = None
    loaded_manifest: dict[str, Any] | None = None
    source_dir: Path | None = None

    if resolved.is_file() and resolved.suffix.lower() == ".json":
        source_dir = resolved.parent
        build_dir = _resolve_path(out_dir, root) if out_dir is not None else (resolved.parent / "dist")
        build_res = build_video(resolved, out_dir=build_dir, engine_override=engine, root=root)
        if not build_res.get("ok"):
            return build_res
        work_dir = build_dir
        detected_engine = str(build_res["engine"])
        loaded_manifest = _try_load_json_dict(resolved)
    elif resolved.is_dir():
        detected_engine = _detect_built_video_engine(resolved)
        if detected_engine is not None:
            work_dir = resolved
        elif (resolved / "video.manifest.json").is_file():
            source_dir = resolved
            manifest_file = resolved / "video.manifest.json"
            build_dir = _resolve_path(out_dir, root) if out_dir is not None else (resolved / "dist")
            build_res = build_video(manifest_file, out_dir=build_dir, engine_override=engine, root=root)
            if not build_res.get("ok"):
                return build_res
            work_dir = build_dir
            detected_engine = str(build_res["engine"])
            loaded_manifest = _try_load_json_dict(manifest_file)
        else:
            return {
                "ok": False,
                "code": "MISSING_ARTIFACTS",
                "message": f"No built video artifacts (render.sh, scene.py, package.json) or video.manifest.json found in {resolved}.",
                "remediation": "Run `brickai video build` first or pass a valid video.manifest.json file.",
            }
    elif resolved.is_file() and resolved.name in {"render.sh", "scene.py", "package.json"}:
        work_dir = resolved.parent
        detected_engine = _detect_built_video_engine(work_dir)
    else:
        return {
            "ok": False,
            "code": "UNSUPPORTED_TARGET",
            "message": f"Unsupported video render target: {resolved}",
            "remediation": "Pass a video.manifest.json file or a built video directory.",
        }

    if detected_engine not in _VIDEO_ENGINE_REQUIRED_BINARIES:
        return {
            "ok": False,
            "code": "UNSUPPORTED_ENGINE",
            "engine": detected_engine,
            "message": f"Could not determine a supported video engine in {work_dir}.",
            "remediation": "Ensure the directory was compiled with `brickai video build`.",
        }

    if detected_engine == "hyperframes":
        hyperframes_bin = shutil.which("hyperframes")
        ffmpeg_bin = shutil.which("ffmpeg")
        if hyperframes_bin is None and ffmpeg_bin is not None:
            return _render_hyperframes_ffmpeg_direct(
                ffmpeg_bin, work_dir, loaded_manifest, source_dir, root
            )

    planned_command, expected_output = _video_render_plan(detected_engine, work_dir)
    required_bins = _VIDEO_ENGINE_REQUIRED_BINARIES[detected_engine]
    missing = [binary for binary in required_bins if shutil.which(binary) is None]
    if missing:
        return {
            "ok": False,
            "code": "MISSING_BINARY",
            "engine": detected_engine,
            "missing_binary": missing[0],
            "missing_binaries": missing,
            "remediation": _video_missing_binary_remediation(detected_engine, missing, planned_command),
            "planned_command": planned_command,
            "work_dir": str(work_dir),
        }

    proc = subprocess.run(
        planned_command,
        cwd=str(work_dir),
        check=False,
        capture_output=True,
        text=True,
    )
    rc = proc.returncode
    result: dict[str, Any] = {
        "ok": rc == 0,
        "engine": detected_engine,
        "work_dir": str(work_dir),
        "output_path": str(expected_output) if rc == 0 else None,
        "planned_command": planned_command,
        "returncode": rc,
        "stdout": proc.stdout,
        "stderr": proc.stderr,
    }
    if rc != 0:
        result["code"] = "RENDER_FAILED"
        result["remediation"] = (
            f"Render command exited with code {rc}. Review stderr and run `{' '.join(planned_command)}` manually."
        )
    return result


ALLOWED_TTS_PROVIDERS: tuple[str, ...] = ("auto", "kokoro", "piper", "say", "espeak-ng")
_TTS_BACKEND_CANDIDATES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("kokoro", ("kokoro", "kokoro-tts")),
    ("piper", ("piper", "piper-tts")),
    ("say", ("say",)),
    ("espeak-ng", ("espeak-ng", "espeak")),
)
_TTS_MISSING_REMEDIATION = (
    "Install piper-tts, kokoro, or espeak-ng (or use macOS say) to synthesize local voiceover."
)
_MOCK_WAV_SAMPLE_RATE = 8000


def _scene_speech_text(scene: dict[str, Any]) -> str:
    narration = str(scene.get("narration") or "").strip()
    caption = str(scene.get("caption") or "").strip()
    headline = str(scene.get("headline") or "").strip()
    return re.sub(r"\s+", " ", narration or caption or headline).strip()


def _safe_audio_stem(scene_id: str, index: int) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", scene_id).strip("._")
    return stem or f"scene-{index + 1}"


def _detect_tts_backend(provider: str) -> tuple[str | None, str | None, list[str]]:
    """Detect an installed local TTS binary for ``provider``."""
    if provider == "auto":
        for name, candidates in _TTS_BACKEND_CANDIDATES:
            for binary in candidates:
                resolved = shutil.which(binary)
                if resolved:
                    return name, resolved, []
        return None, None, [name for name, _ in _TTS_BACKEND_CANDIDATES]

    for name, candidates in _TTS_BACKEND_CANDIDATES:
        if name == provider:
            for binary in candidates:
                resolved = shutil.which(binary)
                if resolved:
                    return name, resolved, []
            return None, None, [provider]

    return None, None, [provider]


def _build_tts_command(
    backend: str,
    binary_path: str,
    text: str,
    wav_path: Path,
    voice: str | None,
) -> tuple[list[str], str | None]:
    """Construct subprocess command and optional stdin payload for a local TTS backend."""
    if backend == "say":
        cmd = [
            binary_path,
            "-o",
            str(wav_path),
            "--file-format=WAVE",
            "--data-format=LEI16@22050",
        ]
        if voice:
            cmd.extend(["-v", voice])
        cmd.extend(["--", text])
        return cmd, None

    if backend == "espeak-ng":
        cmd = [binary_path, "-w", str(wav_path)]
        if voice:
            cmd.extend(["-v", voice])
        cmd.extend(["--", text])
        return cmd, None

    if backend == "piper":
        cmd = [binary_path, "--output_file", str(wav_path)]
        model_path = voice or os.environ.get("PIPER_MODEL")
        if model_path:
            cmd.extend(["--model", model_path])
        return cmd, text

    if backend == "kokoro":
        cmd = [binary_path, "--text", text, "--output", str(wav_path)]
        if voice:
            cmd.extend(["--voice", voice])
        return cmd, None

    raise ValueError(f"Unsupported TTS backend {backend!r}.")


def _write_silent_wav(path: Path, duration_sec: float, sample_rate: int = _MOCK_WAV_SAMPLE_RATE) -> None:
    """Write a minimal valid 16-bit mono PCM WAV file matching ``duration_sec``."""
    clamped = max(0.05, float(duration_sec))
    num_frames = max(1, int(round(clamped * sample_rate)))
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * num_frames)


def _read_wav_duration(path: Path) -> float:
    """Inspect real duration in seconds from a WAV file using stdlib ``wave``."""
    with wave.open(str(path), "rb") as wf:
        framerate = wf.getframerate()
        nframes = wf.getnframes()
        if framerate <= 0:
            raise ValueError(f"Invalid WAV framerate {framerate} in {path}")
        return nframes / float(framerate)


def _write_combined_voiceover_wav(
    segments: list[tuple[Path, float]],
    dest_wav: Path,
) -> bool:
    """Concatenate per-scene WAV files (with trailing scene padding) into one track."""
    if not segments:
        return False

    params: tuple[int, int, int] | None = None
    chunks: list[bytes] = []
    for wav_path, target_duration_sec in segments:
        with wave.open(str(wav_path), "rb") as wf:
            seg_params = (wf.getnchannels(), wf.getsampwidth(), wf.getframerate())
            if seg_params[0] <= 0 or seg_params[1] <= 0 or seg_params[2] <= 0:
                return False
            if params is None:
                params = seg_params
            elif seg_params != params:
                return False
            nframes = wf.getnframes()
            frames = wf.readframes(nframes)

        nchannels, sampwidth, framerate = params
        target_frames = max(nframes, int(round(float(target_duration_sec) * framerate)))
        pad_frames = max(0, target_frames - nframes)
        chunks.append(frames)
        if pad_frames > 0:
            chunks.append(b"\x00" * (pad_frames * nchannels * sampwidth))

    assert params is not None
    dest_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(dest_wav), "wb") as out_wf:
        out_wf.setnchannels(params[0])
        out_wf.setsampwidth(params[1])
        out_wf.setframerate(params[2])
        for chunk in chunks:
            out_wf.writeframes(chunk)
    return True


def synthesize_voiceover(
    manifest_path_or_dict: str | Path | dict[str, Any] | None,
    out_dir: str | Path | None = None,
    *,
    auto_sync: bool = True,
    provider: str = "auto",
    voice: str | None = None,
    mock_durations: dict[str, float] | None = None,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Synthesize per-scene local TTS voiceover WAVs and optionally auto-sync scene timings."""
    if provider not in ALLOWED_TTS_PROVIDERS:
        raise ValueError(
            f"Unsupported TTS provider {provider!r}. Choose from {ALLOWED_TTS_PROVIDERS}."
        )

    source: str | Path | dict[str, Any] | None = manifest_path_or_dict
    if source is None and root is not None:
        default_manifest = Path(root).resolve() / "video.manifest.json"
        if default_manifest.is_file():
            source = default_manifest

    manifest, source_path = _load_manifest_arg(source, root)
    if out_dir is None:
        out_path = (
            _resolve_path(source_path.parent / "dist", root)
            if source_path is not None
            else _resolve_path("dist", root)
        )
    else:
        out_path = _resolve_path(out_dir, root)

    validation = validate_video_manifest(manifest)
    if not validation["ok"]:
        return {
            "ok": False,
            "code": "INVALID_MANIFEST",
            "engine": str(manifest.get("engine", "hyperframes")),
            "files": [],
            "total_duration_sec": validation["total_duration_sec"],
            "warnings": validation["warnings"],
            "errors": validation["errors"],
            "scenes": [],
        }

    scenes = manifest["scenes"]
    planned_scenes = [
        {
            "id": str(scene["id"]),
            "text": _scene_speech_text(scene),
            "duration_sec": float(scene["duration_sec"]),
            "status": "pending",
        }
        for scene in scenes
    ]

    selected_provider: str
    binary_path: str | None = None
    if mock_durations is not None:
        if not isinstance(mock_durations, dict):
            raise ValueError("mock_durations must be a mapping of scene_id to duration in seconds.")
        for sid, raw_dur in mock_durations.items():
            if not _is_number(raw_dur) or float(raw_dur) <= 0:
                raise ValueError(f"mock_durations[{sid!r}] must be a positive number; got {raw_dur!r}.")
        selected_provider = "mock" if provider == "auto" else provider
    else:
        detected, binary_path, missing_backends = _detect_tts_backend(provider)
        if detected is None or binary_path is None:
            return {
                "ok": False,
                "code": "MISSING_BINARY",
                "provider": provider,
                "missing_binary": missing_backends[0],
                "missing_binaries": missing_backends,
                "remediation": _TTS_MISSING_REMEDIATION,
                "scenes": [
                    {**entry, "status": "missing_backend"} for entry in planned_scenes
                ],
            }
        selected_provider = detected

    audio_dir = out_path / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    audio_dir_resolved = audio_dir.resolve()

    used_stems: set[str] = set()
    scene_audio_files: list[str] = []
    wav_segments: list[tuple[Path, float]] = []
    synced_scenes: list[dict[str, Any]] = []

    for idx, scene in enumerate(scenes):
        scene_id = str(scene["id"])
        speech_text = _scene_speech_text(scene)
        prev_duration = float(scene["duration_sec"])

        base_stem = _safe_audio_stem(scene_id, idx)
        stem = base_stem
        suffix_num = 2
        while stem in used_stems:
            stem = f"{base_stem}_{suffix_num}"
            suffix_num += 1
        used_stems.add(stem)

        wav_path = (audio_dir / f"{stem}.wav").resolve()
        if not wav_path.is_relative_to(audio_dir_resolved):
            raise ValueError(f"Scene audio path escapes audio directory: {wav_path}")

        if mock_durations is not None:
            mock_dur = float(mock_durations[scene_id]) if scene_id in mock_durations else prev_duration
            _write_silent_wav(wav_path, mock_dur)
        else:
            assert binary_path is not None
            cmd, stdin_text = _build_tts_command(
                selected_provider,
                binary_path,
                speech_text,
                wav_path,
                voice,
            )
            proc = subprocess.run(
                cmd,
                input=stdin_text,
                cwd=str(out_path),
                check=False,
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                return {
                    "ok": False,
                    "code": "TTS_FAILED",
                    "provider": selected_provider,
                    "scene_id": scene_id,
                    "returncode": proc.returncode,
                    "stderr": proc.stderr,
                    "remediation": (
                        f"TTS backend '{selected_provider}' failed on scene '{scene_id}' "
                        f"(exit code {proc.returncode})."
                    ),
                    "scenes": synced_scenes,
                }
            if not wav_path.is_file():
                return {
                    "ok": False,
                    "code": "TTS_FAILED",
                    "provider": selected_provider,
                    "scene_id": scene_id,
                    "remediation": (
                        f"TTS backend '{selected_provider}' exited 0 without creating {wav_path.name}."
                    ),
                    "scenes": synced_scenes,
                }

        audio_dur = _read_wav_duration(wav_path)
        new_duration = max(1.5, round(audio_dur + 0.4, 2)) if auto_sync else prev_duration
        if auto_sync:
            scene["duration_sec"] = new_duration

        scene_audio_files.append(str(wav_path))
        wav_segments.append((wav_path, new_duration))
        synced_scenes.append(
            {
                "id": scene_id,
                "text": speech_text,
                "audio_path": str(wav_path),
                "audio_duration_sec": round(audio_dur, 3),
                "previous_duration_sec": prev_duration,
                "duration_sec": new_duration,
                "synced": bool(auto_sync),
            }
        )

    combined_name = "_combined_voiceover.wav" if "voiceover" in used_stems else "voiceover.wav"
    combined_wav = (audio_dir / combined_name).resolve()
    combined_created = _write_combined_voiceover_wav(wav_segments, combined_wav)
    if combined_created:
        raw_audio = manifest.get("audio")
        audio_cfg = dict(raw_audio) if isinstance(raw_audio, dict) else {"music": None, "volume": 0.35}
        audio_cfg["voiceover"] = f"audio/{combined_name}"
        manifest["audio"] = audio_cfg

    build_res = build_video(manifest, out_dir=out_path, root=root)
    if not build_res.get("ok"):
        return {
            **build_res,
            "provider": selected_provider,
            "synced_scenes": synced_scenes,
        }

    manifest_out = out_path / "video.manifest.json"
    manifest_out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    all_files = list(
        dict.fromkeys(
            [
                *scene_audio_files,
                *([str(combined_wav)] if combined_created else []),
                str(manifest_out),
                *build_res["files"],
            ]
        )
    )

    return {
        "ok": True,
        "provider": selected_provider,
        "engine": build_res["engine"],
        "auto_sync": bool(auto_sync),
        "out_dir": str(out_path),
        "manifest_path": str(manifest_out),
        "voiceover_path": str(combined_wav) if combined_created else None,
        "total_duration_sec": build_res["total_duration_sec"],
        "synced_scenes": synced_scenes,
        "files": all_files,
        "warnings": build_res.get("warnings", []),
        "errors": [],
    }
