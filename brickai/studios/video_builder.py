"""Config-driven Video Studio compiler and verifier (Hyperframes, Motion Canvas, Manim)."""

from __future__ import annotations

import ast
import html
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import shutil
from typing import Any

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

        headline = scene.get("headline")
        if not isinstance(headline, str) or not headline.strip():
            _append_unique(errors, f"Scene '{scene_label}' is missing a non-empty 'headline'.")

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
"""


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
        headline = str(scene["headline"])
        caption = str(scene.get("caption") or "").strip()
        transition = str(scene.get("transition") or "fade")
        heading_tag = "h1" if idx == 0 else "h2"
        active_cls = " is-active" if idx == 0 else ""

        visual_html = _render_visual_html(scene.get("visual"), archetype)
        caption_html = f'<p class="scene-caption">{html.escape(caption)}</p>' if caption else ""
        parts = [
            f'    <section class="scene archetype-{html.escape(archetype)}{active_cls}" '
            f'id="scene-{html.escape(sid)}" data-scene-id="{html.escape(sid)}" '
            f'data-archetype="{html.escape(archetype)}" data-duration="{dur}" '
            f'data-transition="{html.escape(transition)}" style="--scene-duration: {dur}s;">',
            f'      <span class="scene-badge">{html.escape(archetype)}</span>',
            f"      <{heading_tag}>{html.escape(headline)}</{heading_tag}>",
        ]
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

    scenes_dir = out_path / "src" / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)

    scene_payload = [
        {
            "id": str(s["id"]),
            "archetype": str(s["archetype"]),
            "duration_sec": float(s["duration_sec"]),
            "headline": str(s["headline"]),
            "caption": str(s.get("caption") or ""),
            "visual": s.get("visual"),
            "transition": str(s.get("transition") or "fade"),
        }
        for s in scenes
    ]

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
}}

export const VIDEO_TITLE = {json.dumps(title)};
export const RESOLUTION = {{width: {width}, height: {height}}};
export const FPS = {fps};
export const THEME = {json.dumps({k: str(theme[k]) for k in REQUIRED_THEME_KEYS}, indent=2)};
export const SCENES: VideoSceneSpec[] = {json.dumps(scene_payload, indent=2)};

export default makeScene2D(function* (view) {{
  view.fill(THEME.bg);
  for (const scene of SCENES) {{
    const cardRef = createRef<Rect>();
    const headlineRef = createRef<Txt>();
    const captionRef = createRef<Txt>();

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
        <Txt
          text={{scene.archetype.toUpperCase()}}
          fill={{THEME.accent}}
          fontFamily={{THEME.font}}
          fontSize={{22}}
          fontWeight={{700}}
        />
        <Txt
          ref={{headlineRef}}
          text={{scene.headline}}
          fill={{THEME.fg}}
          fontFamily={{THEME.font}}
          fontSize={{56}}
          fontWeight={{700}}
          textWrap
        />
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

    scene_records = [
        {
            "id": str(s["id"]),
            "archetype": str(s["archetype"]),
            "duration_sec": float(s["duration_sec"]),
            "headline": str(s["headline"]),
            "caption": str(s.get("caption") or ""),
            "visual": s.get("visual"),
            "transition": str(s.get("transition") or "fade"),
        }
        for s in scenes
    ]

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
SCENES: list[dict[str, Any]] = {repr(scene_records)}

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
            badge = Text(
                str(scene["archetype"]).upper(),
                font=font_name,
                font_size=22,
                color=accent_color,
            )
            headline = Text(
                str(scene["headline"]),
                font=font_name,
                font_size=42,
                color=fg_color,
            )
            elements = [badge, headline]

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
