"""Headless Playwright and deterministic static fallback Web UI auditor."""

from __future__ import annotations

from html.parser import HTMLParser
import ipaddress
import os
from pathlib import Path
import re
import time
from typing import Any, Callable
from urllib.parse import urlsplit
from urllib.request import url2pathname

try:
    from brickai.core.paths import repo_root, resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    from paths import repo_root, resolve_within_root

MAX_AUDIT_ITERATIONS = 3
MOBILE_VIEWPORT_WIDTH = 390
DESKTOP_VIEWPORT_WIDTH = 1440
DEFAULT_VIEWPORTS: tuple[tuple[str, int, int], ...] = (
    ("desktop", 1440, 900),
    ("mobile", 390, 844),
)
SCROLL_PROGRESSION_STEPS: tuple[float, ...] = (0.0, 0.33, 0.66, 1.0)

_CSS_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_MEDIA_HEADER_RE = re.compile(r"@media\b[^{]*\{", re.IGNORECASE)
_CSS_WIDTH_RE = re.compile(
    r"(?:^|[;{]\s*)(width|min-width)\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*(px|vw)\b",
    re.IGNORECASE,
)
_CSS_MAX_WIDTH_100_RE = re.compile(
    r"(?:^|[;{]\s*)max-width\s*:\s*100%\b", re.IGNORECASE
)
_HTML_COMMENT_RE = re.compile(r"<!--[\s\S]*?-->")
_STYLE_TAG_BLOCK_RE = re.compile(
    r"(<style\b[^>]*>)([\s\S]*?)(</style>)", re.IGNORECASE
)
_AI_SLOP_REMEDIATION = (
    "Replace glowing orbs/glassmorphism with 1px hairline borders, "
    "restrained single-accent palette, and tabular-nums (see agents/design-critic.md)."
)
_SLOP_PURPLE_HEX_RE = re.compile(
    r"(?<![0-9a-fA-F])#(?:7c5cff|6366f1|8b5cf6|a855f7)(?:[0-9a-fA-F]{2})?(?![0-9a-fA-F])",
    re.IGNORECASE,
)
_SLOP_CYAN_HEX_RE = re.compile(
    r"(?<![0-9a-fA-F])#(?:22d3ee|06b6d4)(?:[0-9a-fA-F]{2})?(?![0-9a-fA-F])",
    re.IGNORECASE,
)
_SLOP_BLUR_FN_RE = re.compile(
    r"\bblur\s*\(|(?<![a-z0-9-])blur-(?:xl|2xl|3xl|\[[^\]]+\])",
    re.IGNORECASE,
)
_SLOP_ORB_CSS_RE = re.compile(
    r"(?<![a-zA-Z0-9_-])\.[a-zA-Z0-9_-]*\borb\b[a-zA-Z0-9_-]*",
    re.IGNORECASE,
)
_SLOP_ORB_HTML_CLASS_RE = re.compile(
    r"""\bclass(?:Name)?\s*=\s*(?:"[^"]*\borb\b[^"]*"|'[^']*\borb\b[^']*')""",
    re.IGNORECASE,
)
_BACKDROP_BLUR_CSS_RE = re.compile(
    r"(?<![a-z0-9-])backdrop-filter\s*:\s*[^;{}\"'`<>]*\bblur\s*\(",
    re.IGNORECASE,
)
_BACKDROP_BLUR_CLASS_RE = re.compile(
    r"(?<![a-z0-9-])backdrop-blur(?:-(?:xs|sm|md|lg|xl|2xl|3xl|\[[^\]]+\]))?(?![a-z0-9-])",
    re.IGNORECASE,
)
_CLASS_ATTR_RE = re.compile(
    r"""\bclass(?:Name)?\s*=\s*(?:"([^"]*)"|'([^']*)')""",
    re.IGNORECASE,
)
_BORDER_RADIUS_DECL_RE = re.compile(
    r"(?<![a-z0-9-])border-radius\s*:\s*([^;{}\"'`<>]+)",
    re.IGNORECASE,
)
_CSS_CUSTOM_RADIUS_RE = re.compile(
    r"(?:^|[;{\s])(--radius(?:-[a-z0-9_-]+)?)\s*:\s*([^;{}]+)",
    re.IGNORECASE,
)
_PX_VAL_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*px\b", re.IGNORECASE)
_TAILWIND_PILL_RADIUS_RE = re.compile(
    r"(?<![a-z0-9-])rounded-(?:2xl|3xl)(?![a-z0-9-])",
    re.IGNORECASE,
)
_SLOP_COPY_RE = re.compile(
    r"\b(?:unlock the power|revolutionize your|seamless experience|elevate your workflow|"
    r"next-generation ai|cutting-edge solution|supercharge your|john doe|sarah j\.|acme corp)\b",
    re.IGNORECASE,
)
_SLOP_EMOJI_UI_RE = re.compile(r"[🚀✨🔥💡⚡🎯🌟]")
_HAS_3D_CANVAS_RE = re.compile(r"<canvas\b|\bTHREE\.|@react-three/fiber|WebGPURenderer", re.IGNORECASE)
_REDUCED_MOTION_RE = re.compile(r"prefers-reduced-motion", re.IGNORECASE)
_WEBFONT_LOADER_RE = re.compile(
    r"fonts\.googleapis\.com|api\.fontshare\.com|@font-face|next/font|\.woff2?\b|use\.typekit\.net",
    re.IGNORECASE,
)
_CTX_2D_RE = re.compile(r"getContext\s*\(\s*['\"]2d['\"]\s*\)", re.IGNORECASE)
_REAL_3D_CTX_RE = re.compile(
    r"getContext\s*\(\s*['\"](?:webgl|webgl2|webgpu)['\"]\s*\)|\bTHREE\.|@react-three/fiber|WebGPURenderer",
    re.IGNORECASE,
)
_REAL_VISUAL_ASSET_RE = re.compile(r"<img\b[^>]*\bsrc\s*=|<video\b|<model-viewer\b", re.IGNORECASE)
_BLOCKED_METADATA_HOSTS = frozenset({"metadata", "metadata.google.internal", "169.254.169.254"})


def _validate_audit_url(raw_url: str) -> str:
    parsed = urlsplit(raw_url)
    scheme = parsed.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported audit URL scheme {parsed.scheme!r}; use http://, https://, or file://.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Embedded credentials in audit URLs are forbidden.")
    host = (parsed.hostname or "").rstrip(".").lower()
    if not host:
        raise ValueError(f"Audit URL is missing a hostname: {raw_url!r}")
    if host in _BLOCKED_METADATA_HOSTS:
        raise ValueError(f"Blocked metadata host in audit URL: {host!r}")
    try:
        ip_obj = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return raw_url
    if ip_obj.is_link_local or ip_obj.is_multicast:
        raise ValueError(f"Blocked link-local or multicast IP in audit URL: {host!r}")
    return raw_url


def _resolve_target(
    target: str | Path | None,
    url: str | None,
    path: str | Path | None,
    root: Path | str | None,
) -> tuple[str, Path | None]:
    raw = target if target is not None else (url if url is not None else path)
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise ValueError("An audit target (path, directory, or URL) is required.")

    raw_str = str(raw).strip()
    lower = raw_str.lower()
    if lower.startswith(("http://", "https://")):
        return _validate_audit_url(raw_str), None

    if lower.startswith("file://"):
        parsed = urlsplit(raw_str)
        fs_path = Path(url2pathname(parsed.path))
    else:
        fs_path = Path(raw)

    if root is not None:
        resolved, _ = resolve_within_root(fs_path, root)
    else:
        resolved = fs_path.resolve()

    if resolved.is_dir():
        index_html = resolved / "index.html"
        if not index_html.is_file():
            raise FileNotFoundError(f"No index.html found in directory: {resolved}")
        resolved = index_html
    elif not resolved.is_file():
        raise FileNotFoundError(f"Audit target file not found: {resolved}")

    return resolved.as_uri(), resolved


def _resolve_screenshot_dir(
    out_dir: str | Path | None,
    root: Path | str | None,
    run_id: str | None,
) -> Path:
    if out_dir is not None:
        if root is not None:
            resolved, _ = resolve_within_root(out_dir, root)
            return resolved
        return Path(out_dir).resolve()

    base_root = Path(root).resolve() if root is not None else repo_root()
    rid = run_id or time.strftime("%Y%m%dT%H%M%SZ")
    rel = Path("evaluation") / "runs" / "web_audit" / rid
    resolved, _ = resolve_within_root(rel, base_root)
    return resolved


def _parse_viewports(viewports: list[str] | None) -> tuple[tuple[str, int, int], ...]:
    if not viewports:
        return DEFAULT_VIEWPORTS
    selected: list[tuple[str, int, int]] = []
    for item in viewports:
        norm = str(item).strip().lower()
        if norm == "desktop":
            selected.append(("desktop", 1440, 900))
        elif norm == "mobile":
            selected.append(("mobile", 390, 844))
        elif "x" in norm:
            parts = norm.split("x", 1)
            try:
                w, h = int(parts[0]), int(parts[1])
            except ValueError as exc:
                raise ValueError(f"Invalid viewport specification {item!r}") from exc
            if w < 100 or h < 100:
                raise ValueError(f"Viewport dimensions must be >= 100px: {item!r}")
            selected.append((f"vp_{w}x{h}", w, h))
        else:
            raise ValueError(f"Unsupported viewport {item!r}; use 'desktop', 'mobile', or '<W>x<H>'.")
    return tuple(selected)


class _AuditHTMLParser(HTMLParser):
    """Collect semantic landmarks, title, inline styles, linked assets, and scripts."""

    def __init__(self) -> None:
        super().__init__()
        self.has_main = False
        self.title_parts: list[str] = []
        self.in_title = False
        self.in_style = False
        self.in_script = False
        self.inline_styles: list[str] = []
        self.style_blocks: list[str] = []
        self.script_blocks: list[str] = []
        self.stylesheet_hrefs: list[str] = []
        self.script_srcs: list[str] = []
        self.img_srcs: list[str] = []
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t == "main":
            self.has_main = True
        elif t == "title":
            self.in_title = True
        elif t == "style":
            self.in_style = True
            self._buf = []
        elif t == "script":
            src = attr_map.get("src", "").strip()
            if src:
                self.script_srcs.append(src)
            else:
                self.in_script = True
                self._buf = []
        elif t == "link":
            rel = attr_map.get("rel", "").lower()
            href = attr_map.get("href", "").strip()
            if "stylesheet" in rel and href:
                self.stylesheet_hrefs.append(href)
        elif t == "img":
            self.img_srcs.append(attr_map.get("src", "").strip())

        inline_style = attr_map.get("style", "").strip()
        if inline_style:
            self.inline_styles.append(inline_style)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        elif t == "style" and self.in_style:
            self.in_style = False
            self.style_blocks.append("".join(self._buf))
            self._buf = []
        elif t == "script" and self.in_script:
            self.in_script = False
            self.script_blocks.append("".join(self._buf))
            self._buf = []

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        elif self.in_style or self.in_script:
            self._buf.append(data)


def _strip_js_comments_and_strings(source: str) -> str:
    """Replace JS comments and string literal bodies with spaces for safe static scanning."""
    out: list[str] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and source[i] != "\n":
                i += 1
            out.append(" ")
            continue
        if ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (source[i] == "*" and source[i + 1] == "/"):
                i += 1
            i += 2
            out.append(" ")
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            out.append(quote)
            i += 1
            while i < n:
                c = source[i]
                if c == "\\" and i + 1 < n:
                    i += 2
                    continue
                if c == quote:
                    i += 1
                    break
                i += 1
            out.append(quote)
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _scan_js_defects(source: str, origin: str) -> list[dict[str, Any]]:
    """Detect console.error() calls and unguarded throw statements in JS source."""
    defects: list[dict[str, Any]] = []
    cleaned = _strip_js_comments_and_strings(source)

    if re.search(r"\bconsole\s*\.\s*error\s*\(", cleaned):
        defects.append(
            {
                "code": "CONSOLE_ERROR_CALL",
                "severity": "error",
                "viewport": "all",
                "message": f"Unguarded console.error() call found in {origin}.",
                "remediation": "Remove console.error() calls or handle fallback states gracefully without runtime errors.",
            }
        )

    # Track `try { ... }` brace depth so throws caught inside try blocks aren't flagged.
    tokens = re.finditer(r"\btry\b|\bthrow\b|\{|\}", cleaned)
    brace_depth = 0
    try_depths: list[int] = []
    expect_try_brace = False
    for tok in tokens:
        word = tok.group(0)
        if word == "try":
            expect_try_brace = True
        elif word == "{":
            brace_depth += 1
            if expect_try_brace:
                try_depths.append(brace_depth)
                expect_try_brace = False
        elif word == "}":
            if try_depths and try_depths[-1] == brace_depth:
                try_depths.pop()
            brace_depth = max(0, brace_depth - 1)
        elif word == "throw":
            if not try_depths:
                defects.append(
                    {
                        "code": "UNCAUGHT_JS_THROW",
                        "severity": "error",
                        "viewport": "all",
                        "message": f"Uncaught throw statement outside try/catch found in {origin}.",
                        "remediation": "Guard throw statements or replace fatal throws with graceful UI fallback states.",
                    }
                )
                break
    return defects


def _find_css_overflow_rules(css_text: str, *, is_inline: bool) -> list[str]:
    """Identify fixed width / min-width declarations that exceed mobile 390px viewport."""
    stripped = _CSS_COMMENT_RE.sub(" ", css_text)
    if not is_inline:
        stripped = _MEDIA_HEADER_RE.sub("{", stripped)

    blocks = [stripped] if is_inline else re.findall(r"[^{}]+", stripped)
    findings: list[str] = []
    for block in blocks:
        has_max_100 = bool(_CSS_MAX_WIDTH_100_RE.search(block))
        for match in _CSS_WIDTH_RE.finditer(block):
            prop = match.group(1).lower()
            value = float(match.group(2))
            unit = match.group(3).lower()
            if unit == "vw" and value > 100:
                findings.append(f"{prop}: {match.group(2)}{unit}")
            elif unit == "px" and value > MOBILE_VIEWPORT_WIDTH:
                if prop == "width" and has_max_100:
                    continue
                findings.append(f"{prop}: {match.group(2)}{unit}")
    return findings


def _strip_comments_for_slop_scan(html_text: str, css_text: str) -> tuple[str, str]:
    """Strip HTML and CSS comments cleanly while keeping style blocks in HTML intact."""
    cleaned_html = _HTML_COMMENT_RE.sub(" ", html_text or "")
    cleaned_html = _STYLE_TAG_BLOCK_RE.sub(
        lambda m: f"{m.group(1)}{_CSS_COMMENT_RE.sub(' ', m.group(2))}{m.group(3)}",
        cleaned_html,
    )
    cleaned_css = _CSS_COMMENT_RE.sub(" ", css_text or "")
    return cleaned_html, cleaned_css


def _has_pill_radius_px(raw_value: str, radius_vars: dict[str, str]) -> bool:
    """Return True if a border-radius declaration specifies a 18px..32px value."""
    resolved = re.sub(
        r"var\(\s*(--radius(?:-[a-z0-9_-]+)?)\s*(?:,[^)]*)?\)",
        lambda m: radius_vars.get(m.group(1).lower(), m.group(0)),
        raw_value,
        flags=re.IGNORECASE,
    )
    for match in _PX_VAL_RE.finditer(resolved):
        px_val = float(match.group(1))
        if 18.0 <= px_val <= 32.0:
            return True
    return False


def detect_ai_slop(
    html_text: str,
    css_text: str = "",
    strict_design: bool = False,
) -> list[dict[str, Any]]:
    """Detect generic AI-slop aesthetics (glowing purple/cyan orbs, blur overuse, pill-card bloat)."""
    cleaned_html, cleaned_css = _strip_comments_for_slop_scan(html_text, css_text)
    combined = f"{cleaned_html}\n{cleaned_css}"
    severity = "error" if strict_design else "warning"
    defects: list[dict[str, Any]] = []

    purple_hits = _SLOP_PURPLE_HEX_RE.findall(combined)
    cyan_hits = _SLOP_CYAN_HEX_RE.findall(combined)
    blur_hits = _SLOP_BLUR_FN_RE.findall(combined)
    orb_hits = _SLOP_ORB_CSS_RE.findall(combined) or _SLOP_ORB_HTML_CLASS_RE.findall(cleaned_html)
    if (purple_hits and cyan_hits and (blur_hits or orb_hits)) or (
        purple_hits and orb_hits and blur_hits
    ):
        sample_colors = list(dict.fromkeys(c.lower() for c in (purple_hits + cyan_hits)))[:4]
        defects.append(
            {
                "code": "AI_SLOP_DETECTED",
                "severity": severity,
                "viewport": "all",
                "message": (
                    "Glowing purple/indigo/cyan gradient orb cliché detected "
                    f"({', '.join(sample_colors)})."
                ),
                "remediation": _AI_SLOP_REMEDIATION,
            }
        )

    class_blobs = [
        dquote or squote for dquote, squote in _CLASS_ATTR_RE.findall(cleaned_html)
    ]
    apply_blobs = re.findall(r"@apply\s+([^;{}]+)", combined, flags=re.IGNORECASE)
    tailwind_text = "\n".join(class_blobs + apply_blobs)

    backdrop_blur_count = len(_BACKDROP_BLUR_CSS_RE.findall(combined)) + len(
        _BACKDROP_BLUR_CLASS_RE.findall(tailwind_text)
    )
    if backdrop_blur_count >= 2:
        defects.append(
            {
                "code": "AI_SLOP_DETECTED",
                "severity": severity,
                "viewport": "all",
                "message": (
                    f"Gratuitous backdrop-filter: blur glassmorphism overuse detected "
                    f"({backdrop_blur_count} occurrences >= 2)."
                ),
                "remediation": _AI_SLOP_REMEDIATION,
            }
        )

    radius_vars = {
        name.lower(): val.strip()
        for name, val in _CSS_CUSTOM_RADIUS_RE.findall(combined)
    }
    css_pill_radii = sum(
        1
        for decl_val in _BORDER_RADIUS_DECL_RE.findall(combined)
        if _has_pill_radius_px(decl_val, radius_vars)
    )
    tw_pill_radii = len(_TAILWIND_PILL_RADIUS_RE.findall(combined))
    total_pill_radii = css_pill_radii + tw_pill_radii
    if total_pill_radii >= 3:
        defects.append(
            {
                "code": "AI_SLOP_DETECTED",
                "severity": severity,
                "viewport": "all",
                "message": (
                    f"Excessive pill-card radius bloat detected "
                    f"({total_pill_radii} occurrences of 18px-32px / rounded-2xl / rounded-3xl >= 3)."
                ),
                "remediation": _AI_SLOP_REMEDIATION,
            }
        )

    copy_hits = list(dict.fromkeys(m.lower() for m in _SLOP_COPY_RE.findall(cleaned_html)))
    if len(copy_hits) >= 2:
        defects.append(
            {
                "code": "AI_SLOP_COPYWRITING",
                "severity": severity,
                "viewport": "all",
                "message": f"Generic AI marketing copy clichés detected ({', '.join(copy_hits[:4])}).",
                "remediation": "Replace generic buzzwords and fake testimonials with concrete, product-specific copy.",
            }
        )

    emoji_hits = _SLOP_EMOJI_UI_RE.findall(cleaned_html)
    if len(emoji_hits) >= 4:
        defects.append(
            {
                "code": "AI_SLOP_EMOJI_UI",
                "severity": severity,
                "viewport": "all",
                "message": f"Decorative emoji-as-UI-icon bloat detected ({len(emoji_hits)} occurrences >= 4).",
                "remediation": "Replace decorative emojis with restrained typographic indices or crisp monochrome SVG icons.",
            }
        )

    if _HAS_3D_CANVAS_RE.search(cleaned_html) and not _REDUCED_MOTION_RE.search(combined):
        defects.append(
            {
                "code": "WEBGL_NO_REDUCED_MOTION_FALLBACK",
                "severity": severity,
                "viewport": "all",
                "message": "3D/Canvas scene detected without a 'prefers-reduced-motion' guard or static fallback.",
                "remediation": "Gate 3D/canvas animation behind prefers-reduced-motion and provide a clean static fallback.",
            }
        )

    return defects


def audit_design_craft(
    html_text: str,
    css_text: str = "",
    *,
    strict_design: bool = False,
) -> list[dict[str, Any]]:
    """Audit positive design craft: real webfonts, genuine 3D/studio assets (no 2D wireframe fakes)."""
    cleaned_html, cleaned_css = _strip_comments_for_slop_scan(html_text, css_text)
    combined = f"{cleaned_html}\n{cleaned_css}"
    severity = "error" if strict_design else "warning"
    defects: list[dict[str, Any]] = []

    if not _WEBFONT_LOADER_RE.search(combined):
        defects.append(
            {
                "code": "WEBFONT_MISSING",
                "severity": severity,
                "viewport": "all",
                "message": "No real webfont loader (@font-face / Google Fonts / Fontshare / woff2) detected; browser falls back to generic system fonts.",
                "remediation": "Load real display, body, and mono webfonts via @font-face, Google Fonts, or Fontshare with tight display tracking.",
            }
        )

    has_2d_canvas = bool(_HAS_3D_CANVAS_RE.search(cleaned_html) and _CTX_2D_RE.search(cleaned_html))
    has_real_3d = bool(_REAL_3D_CTX_RE.search(combined))
    has_real_media = bool(_REAL_VISUAL_ASSET_RE.search(cleaned_html))

    if has_2d_canvas and not has_real_3d and not has_real_media:
        defects.append(
            {
                "code": "FAKE_3D_2D_CANVAS",
                "severity": severity,
                "viewport": "all",
                "message": "2D Canvas (getContext('2d')) used as a fake 3D placeholder without real WebGL/WebGPU or studio imagery.",
                "remediation": "Use real Three.js/WebGL/WebGPU with 3-point studio lighting and PBR materials, or a real generated studio 3D render.",
            }
        )

    if not has_real_3d and not has_real_media:
        defects.append(
            {
                "code": "MISSING_HERO_VISUAL_CRAFT",
                "severity": severity,
                "viewport": "all",
                "message": "No real visual hero asset (<img>, <video>, or real WebGL/Three.js scene) detected.",
                "remediation": "Generate or embed a real studio 3D render / editorial image / WebGL scene before layout.",
            }
        )

    return defects


def _is_external_asset(ref: str) -> bool:
    lower = ref.lower()
    return lower.startswith(("http://", "https://", "data:", "blob:", "//"))


def _resolve_local_asset(ref: str, base_dir: Path, site_root: Path) -> Path | None:
    clean = ref.split("?", 1)[0].split("#", 1)[0].strip()
    if not clean:
        return None
    if clean.startswith("/"):
        candidate = (site_root / clean.lstrip("/")).resolve()
    else:
        candidate = (base_dir / clean).resolve()
    if not candidate.is_relative_to(site_root.resolve()):
        return None
    return candidate


def _collect_local_external_css(html_path: Path, stylesheet_hrefs: list[str]) -> list[str]:
    base_dir = html_path.parent
    external_css: list[str] = []
    for href in stylesheet_hrefs:
        if _is_external_asset(href):
            continue
        css_file = _resolve_local_asset(href, base_dir, base_dir)
        if css_file is not None and css_file.is_file():
            external_css.append(css_file.read_text(encoding="utf-8"))
    return external_css


def _audit_local_ai_slop(html_path: Path, *, strict_design: bool) -> list[dict[str, Any]]:
    raw_html = html_path.read_text(encoding="utf-8")
    parser = _AuditHTMLParser()
    parser.feed(raw_html)
    external_css = _collect_local_external_css(html_path, parser.stylesheet_hrefs)
    combined_css = "\n".join(external_css)
    defects = detect_ai_slop(
        raw_html,
        combined_css,
        strict_design=strict_design,
    )
    if strict_design and len(raw_html) > 1500:
        defects.extend(audit_design_craft(raw_html, combined_css, strict_design=True))
    return defects


def _run_static_audit(
    html_path: Path | None,
    target_label: str,
    *,
    strict_design: bool = False,
) -> list[dict[str, Any]]:
    """Run deterministic HTML/CSS/JS DOM & layout checks without a headless browser."""
    if html_path is None:
        return [
            {
                "code": "BROWSER_UNAVAILABLE",
                "severity": "error",
                "viewport": "all",
                "message": (
                    f"Playwright Chromium browser is unavailable to fetch live URL {target_label!r}, "
                    "and no local HTML directory was provided for static fallback."
                ),
                "remediation": (
                    "Install playwright and run `playwright install chromium`, "
                    "or pass a local built directory/HTML file to verify_web_ui()."
                ),
            }
        ]

    base_dir = html_path.parent
    raw_html = html_path.read_text(encoding="utf-8")
    parser = _AuditHTMLParser()
    parser.feed(raw_html)

    defects: list[dict[str, Any]] = []

    if not parser.has_main:
        defects.append(
            {
                "code": "MISSING_MAIN_LANDMARK",
                "severity": "error",
                "viewport": "all",
                "message": "Document is missing a semantic <main> landmark.",
                "remediation": "Wrap primary page content in a <main> landmark.",
            }
        )

    title_text = "".join(parser.title_parts).strip()
    if not title_text:
        defects.append(
            {
                "code": "MISSING_TITLE",
                "severity": "error",
                "viewport": "all",
                "message": "Document <title> is missing or empty.",
                "remediation": "Add a non-empty descriptive <title> inside <head>.",
            }
        )

    for src in parser.img_srcs:
        if not src:
            defects.append(
                {
                    "code": "BROKEN_IMAGE",
                    "severity": "error",
                    "viewport": "all",
                    "message": "Found <img> element with empty src attribute.",
                    "remediation": "Provide a valid image src or replace decorative visuals with inline SVG.",
                }
            )
            continue
        if _is_external_asset(src):
            continue
        resolved_img = _resolve_local_asset(src, base_dir, base_dir)
        if resolved_img is None or not resolved_img.is_file():
            defects.append(
                {
                    "code": "BROKEN_IMAGE",
                    "severity": "error",
                    "viewport": "all",
                    "message": f"Broken local <img> path: {src!r} does not exist on disk.",
                    "remediation": "Fix the broken <img> src path or add the missing image asset.",
                }
            )

    external_css_sources: list[str] = []
    overflow_hits: list[str] = []
    for inline in parser.inline_styles:
        overflow_hits.extend(_find_css_overflow_rules(inline, is_inline=True))

    for href in parser.stylesheet_hrefs:
        if _is_external_asset(href):
            continue
        css_file = _resolve_local_asset(href, base_dir, base_dir)
        if css_file is None or not css_file.is_file():
            defects.append(
                {
                    "code": "BROKEN_ASSET",
                    "severity": "error",
                    "viewport": "all",
                    "message": f"Missing local stylesheet {href!r}.",
                    "remediation": "Ensure every linked local stylesheet exists in the build output.",
                }
            )
            continue
        external_css_sources.append(css_file.read_text(encoding="utf-8"))

    css_sources: list[str] = list(parser.style_blocks) + external_css_sources
    for css_text in css_sources:
        overflow_hits.extend(_find_css_overflow_rules(css_text, is_inline=False))

    if overflow_hits:
        unique_hits = list(dict.fromkeys(overflow_hits))
        defects.append(
            {
                "code": "HORIZONTAL_OVERFLOW",
                "severity": "error",
                "viewport": "mobile",
                "message": (
                    "Horizontal overflow CSS detected (exceeds 390px mobile viewport): "
                    + ", ".join(unique_hits)
                ),
                "remediation": (
                    "Replace fixed widths >390px with fluid containers (min(100%, ...), max-width: 100%) "
                    "and set overflow-x: clip on html/body."
                ),
            }
        )

    js_sources: list[tuple[str, str]] = [
        (f"inline <script> #{idx + 1}", block) for idx, block in enumerate(parser.script_blocks)
    ]
    for src in parser.script_srcs:
        if _is_external_asset(src):
            continue
        js_file = _resolve_local_asset(src, base_dir, base_dir)
        if js_file is None or not js_file.is_file():
            defects.append(
                {
                    "code": "BROKEN_ASSET",
                    "severity": "error",
                    "viewport": "all",
                    "message": f"Missing local script {src!r}.",
                    "remediation": "Ensure every linked local script file exists in the build output.",
                }
            )
            continue
        js_sources.append((src, js_file.read_text(encoding="utf-8")))

    for origin, code in js_sources:
        defects.extend(_scan_js_defects(code, origin))

    combined_motion_sources = "\n".join(css_sources + [code for _, code in js_sources])
    if "prefers-reduced-motion" not in combined_motion_sources:
        defects.append(
            {
                "code": "MISSING_REDUCED_MOTION",
                "severity": "error",
                "viewport": "all",
                "message": "No prefers-reduced-motion media query or JS guard detected.",
                "remediation": (
                    "Add @media (prefers-reduced-motion: reduce) CSS rules and "
                    "window.matchMedia('(prefers-reduced-motion: reduce)') JS guards."
                ),
            }
        )

    defects.extend(
        detect_ai_slop(
            raw_html,
            "\n".join(external_css_sources),
            strict_design=strict_design,
        )
    )

    return defects


def _extract_console_type(msg: Any) -> str:
    msg_type = getattr(msg, "type", None)
    if callable(msg_type):
        return str(msg_type())
    return str(msg_type or "")


def _extract_console_text(msg: Any) -> str:
    txt = getattr(msg, "text", None)
    if callable(txt):
        return str(txt())
    return str(txt or msg)


def _audit_single_browser_viewport(
    browser: Any,
    target_url: str,
    vp_name: str,
    width: int,
    height: int,
    screenshot_dir: Path,
    iteration: int,
    *,
    strict_design: bool = False,
    collect_dom_for_slop: bool = False,
) -> tuple[dict[str, Any], list[dict[str, Any]], str]:
    defects: list[dict[str, Any]] = []
    console_errors: list[str] = []
    page_errors: list[str] = []

    context = browser.new_context(viewport={"width": width, "height": height})
    try:
        page = context.new_page()
        page.on(
            "console",
            lambda msg: console_errors.append(_extract_console_text(msg))
            if _extract_console_type(msg).lower() == "error"
            else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        if hasattr(page, "add_init_script"):
            page.add_init_script(
                """() => {
                    window.__brickaiWebglContextLost = 0;
                    window.addEventListener("webglcontextlost", () => {
                        window.__brickaiWebglContextLost += 1;
                    }, true);
                }"""
            )

        page.goto(target_url, wait_until="load")

        metrics = page.evaluate(
            """() => {
                let hasReducedMotionRule = false;
                const externalCssParts = [];
                try {
                    for (const sheet of Array.from(document.styleSheets || [])) {
                        let rules;
                        try {
                            rules = sheet.cssRules || [];
                        } catch (e) {
                            continue;
                        }
                        const isExternal = Boolean(sheet.href);
                        for (const rule of Array.from(rules)) {
                            if (rule && rule.media && String(rule.media.mediaText || "").includes("prefers-reduced-motion")) {
                                hasReducedMotionRule = true;
                            }
                            if (isExternal && rule && rule.cssText) {
                                externalCssParts.push(rule.cssText);
                            }
                        }
                    }
                } catch (e) {}

                const brokenImages = Array.from(document.querySelectorAll("img"))
                    .filter((img) => !img.complete || img.naturalWidth === 0)
                    .map((img) => img.getAttribute("src") || "");

                return {
                    title: (document.title || "").trim(),
                    hasMain: Boolean(document.querySelector("main")),
                    scrollWidth: document.documentElement.scrollWidth,
                    innerWidth: window.innerWidth,
                    scrollHeight: document.documentElement.scrollHeight,
                    innerHeight: window.innerHeight,
                    brokenImages,
                    hasReducedMotionRule,
                    webglContextLost: Number(window.__brickaiWebglContextLost || 0),
                    documentHtml: document.documentElement ? document.documentElement.outerHTML : "",
                    documentCss: externalCssParts.join("\\n"),
                };
            }"""
        )

        scroll_progression = page.evaluate(
            """(fractions) => {
                const doc = document.documentElement;
                const maxScroll = Math.max(0, doc.scrollHeight - window.innerHeight);
                const samples = [];
                for (const frac of fractions) {
                    const targetY = Math.round(maxScroll * frac);
                    window.scrollTo(0, targetY);
                    samples.push({
                        fraction: frac,
                        targetY,
                        scrollY: window.scrollY,
                        scrollWidth: doc.scrollWidth,
                        innerWidth: window.innerWidth,
                    });
                }
                window.scrollTo(0, 0);
                return { maxScroll, samples };
            }""",
            list(SCROLL_PROGRESSION_STEPS),
        )

        screenshot_dir.mkdir(parents=True, exist_ok=True)
        suffix = f"_iter{iteration}" if iteration > 1 else ""
        shot_path = screenshot_dir / f"{vp_name}_{width}x{height}{suffix}.png"
        page.screenshot(path=str(shot_path), full_page=False)
    finally:
        if hasattr(context, "close"):
            context.close()

    if not metrics.get("hasMain"):
        defects.append(
            {
                "code": "MISSING_MAIN_LANDMARK",
                "severity": "error",
                "viewport": vp_name,
                "message": f"[{vp_name}] Document is missing a <main> landmark.",
                "remediation": "Wrap primary page content inside a <main> landmark.",
            }
        )

    if not str(metrics.get("title") or "").strip():
        defects.append(
            {
                "code": "MISSING_TITLE",
                "severity": "error",
                "viewport": vp_name,
                "message": f"[{vp_name}] Document <title> is empty.",
                "remediation": "Add a non-empty descriptive <title> in <head>.",
            }
        )

    scroll_width = int(metrics.get("scrollWidth", 0))
    inner_width = int(metrics.get("innerWidth", width))
    if scroll_width > inner_width + 1:
        defects.append(
            {
                "code": "HORIZONTAL_OVERFLOW",
                "severity": "error",
                "viewport": vp_name,
                "message": (
                    f"[{vp_name}] Horizontal overflow at {width}x{height}: "
                    f"scrollWidth={scroll_width} > innerWidth+1 ({inner_width + 1})."
                ),
                "remediation": "Eliminate elements wider than viewport and apply overflow-x: clip.",
            }
        )

    for img_src in metrics.get("brokenImages") or []:
        defects.append(
            {
                "code": "BROKEN_IMAGE",
                "severity": "error",
                "viewport": vp_name,
                "message": f"[{vp_name}] Broken <img> element failed to load: {img_src!r}.",
                "remediation": "Fix the <img> src path or replace missing image assets.",
            }
        )

    for err in console_errors:
        defects.append(
            {
                "code": "CONSOLE_ERROR",
                "severity": "error",
                "viewport": vp_name,
                "message": f"[{vp_name}] console.error: {err}",
                "remediation": "Resolve browser console errors before shipping.",
            }
        )

    for err in page_errors:
        defects.append(
            {
                "code": "PAGE_ERROR",
                "severity": "error",
                "viewport": vp_name,
                "message": f"[{vp_name}] Uncaught pageerror: {err}",
                "remediation": "Handle runtime exceptions cleanly with safe fallbacks.",
            }
        )

    if int(metrics.get("webglContextLost", 0)) > 0:
        defects.append(
            {
                "code": "WEBGL_CONTEXT_LOST",
                "severity": "error",
                "viewport": vp_name,
                "message": f"[{vp_name}] WebGL context lost during render.",
                "remediation": "Bound DPR to [1, 2], mount 3D lazily, and bind a webglcontextlost fallback.",
            }
        )

    if not metrics.get("hasReducedMotionRule"):
        defects.append(
            {
                "code": "MISSING_REDUCED_MOTION",
                "severity": "error",
                "viewport": vp_name,
                "message": f"[{vp_name}] No @media (prefers-reduced-motion: reduce) CSS rule found.",
                "remediation": "Add @media (prefers-reduced-motion: reduce) CSS fallback and matchMedia JS guard.",
            }
        )

    samples = scroll_progression.get("samples") if isinstance(scroll_progression, dict) else None
    max_scroll = int(scroll_progression.get("maxScroll", 0)) if isinstance(scroll_progression, dict) else 0
    if isinstance(samples, list) and max_scroll > 10:
        ys = [float(s.get("scrollY", 0)) for s in samples]
        if ys[-1] <= ys[0]:
            defects.append(
                {
                    "code": "SCROLL_PROGRESSION_STUCK",
                    "severity": "error",
                    "viewport": vp_name,
                    "message": f"[{vp_name}] Scroll progression failed across 0% -> 33% -> 66% -> 100%.",
                    "remediation": "Ensure smooth-scroll wrappers do not lock native window scrolling.",
                }
            )
        for sample in samples:
            sw = int(sample.get("scrollWidth", scroll_width))
            iw = int(sample.get("innerWidth", inner_width))
            if sw > iw + 1:
                defects.append(
                    {
                        "code": "HORIZONTAL_OVERFLOW",
                        "severity": "error",
                        "viewport": vp_name,
                        "message": (
                            f"[{vp_name}] Horizontal overflow during scroll at {int(float(sample.get('fraction', 0)) * 100)}%: "
                            f"scrollWidth={sw} > innerWidth+1 ({iw + 1})."
                        ),
                        "remediation": "Ensure scroll-animated transforms do not overflow the viewport horizontally.",
                    }
                )
                break

    if collect_dom_for_slop:
        doc_html = str(metrics.get("documentHtml") or "")
        doc_css = str(metrics.get("documentCss") or "")
        if doc_html or doc_css:
            defects.extend(
                detect_ai_slop(doc_html, doc_css, strict_design=strict_design)
            )

    vp_report = {
        "name": vp_name,
        "width": width,
        "height": height,
        "scroll_width": scroll_width,
        "inner_width": inner_width,
        "has_main": bool(metrics.get("hasMain")),
        "has_title": bool(str(metrics.get("title") or "").strip()),
        "scroll_samples": samples or [],
        "screenshot": str(shot_path),
    }
    return vp_report, defects, str(shot_path)


def _try_playwright_audit(
    target_url: str,
    viewports: tuple[tuple[str, int, int], ...],
    screenshot_dir: Path,
    iteration: int,
    *,
    strict_design: bool = False,
    collect_dom_for_slop: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str]] | None:
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return None

    launched = False
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
            except Exception:
                browser = p.chromium.launch(headless=True, channel="chrome")
            launched = True
            vp_reports: list[dict[str, Any]] = []
            all_defects: list[dict[str, Any]] = []
            screenshots: list[str] = []
            try:
                for vp_idx, (vp_name, width, height) in enumerate(viewports):
                    rep, vp_defects, shot_path = _audit_single_browser_viewport(
                        browser,
                        target_url,
                        vp_name,
                        width,
                        height,
                        screenshot_dir,
                        iteration,
                        strict_design=strict_design,
                        collect_dom_for_slop=collect_dom_for_slop and vp_idx == 0,
                    )
                    vp_reports.append(rep)
                    all_defects.extend(vp_defects)
                    screenshots.append(shot_path)
            finally:
                if hasattr(browser, "close"):
                    browser.close()
    except Exception:
        if not launched:
            return None
        raise

    return vp_reports, all_defects, screenshots


def _deduplicate_defects(defects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[dict[str, Any]] = []
    for item in defects:
        key = (
            str(item.get("code", "")),
            str(item.get("viewport", "")),
            str(item.get("message", "")),
        )
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return unique


def _run_vision_critic(
    *,
    screenshots: list[str],
    local_html_path: Path | None,
    parsed_viewports: tuple[tuple[str, int, int], ...],
    effective_max: int,
    root: Path | str | None,
    critic_fn: Callable[[dict[str, Any]], dict[str, Any]] | None,
) -> dict[str, Any]:
    try:
        from brickai.core.vision_critic import critique_visual_artifacts
    except ModuleNotFoundError:  # direct script execution fallback
        from vision_critic import critique_visual_artifacts  # type: ignore[no-redef]

    artifact_paths: list[str | Path]
    if screenshots:
        artifact_paths = list(screenshots)
    elif local_html_path is not None:
        artifact_paths = [local_html_path]
    else:
        artifact_paths = []

    if root is not None:
        critic_root: Path | str | None = root
    elif screenshots:
        critic_root = Path(
            os.path.commonpath([str(Path(s).resolve().parent) for s in screenshots])
        )
    elif local_html_path is not None:
        critic_root = local_html_path.parent
    else:
        critic_root = None

    return critique_visual_artifacts(
        artifact_paths,
        studio="web",
        expected_viewports=[(w, h) for _, w, h in parsed_viewports],
        critic_fn=critic_fn,
        max_iterations=effective_max,
        root=critic_root,
    )


def verify_web_ui(
    target: str | Path | None = None,
    out_dir: str | Path | None = None,
    max_iterations: int = MAX_AUDIT_ITERATIONS,
    root: Path | str | None = None,
    *,
    url: str | None = None,
    path: str | Path | None = None,
    viewports: list[str] | None = None,
    run_id: str | None = None,
    fix_callback: Callable[[list[dict[str, Any]], int], bool] | None = None,
    strict_design: bool = False,
    vision_critic: bool = False,
    critic_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Audit a web UI via Playwright Chromium (desktop + mobile) or static fallback (max_iterations <= 3)."""
    if isinstance(max_iterations, bool) or not isinstance(max_iterations, int) or max_iterations < 1:
        raise ValueError("max_iterations must be a positive integer.")

    effective_max = min(max_iterations, MAX_AUDIT_ITERATIONS)
    target_url, local_html_path = _resolve_target(target, url, path, root)
    parsed_viewports = _parse_viewports(viewports)
    screenshot_dir = _resolve_screenshot_dir(out_dir, root, run_id)

    mode = "static_fallback"
    iterations_run = 0
    defects: list[dict[str, Any]] = []
    vp_reports: list[dict[str, Any]] = []
    screenshots: list[str] = []

    for iteration in range(1, effective_max + 1):
        iterations_run = iteration
        pw_result = _try_playwright_audit(
            target_url,
            parsed_viewports,
            screenshot_dir,
            iteration,
            strict_design=strict_design,
            collect_dom_for_slop=local_html_path is None,
        )
        if pw_result is not None:
            mode = "playwright"
            vp_reports, raw_defects, screenshots = pw_result
            if local_html_path is not None:
                raw_defects = list(raw_defects) + _audit_local_ai_slop(
                    local_html_path,
                    strict_design=strict_design,
                )
        else:
            mode = "static_fallback"
            raw_defects = _run_static_audit(
                local_html_path,
                target_url,
                strict_design=strict_design,
            )
            vp_reports = [
                {"name": name, "width": w, "height": h}
                for name, w, h in parsed_viewports
            ]

        defects = _deduplicate_defects(raw_defects)
        errors = [d for d in defects if d.get("severity", "error") == "error"]
        if not errors:
            break
        if fix_callback is None or iteration >= effective_max:
            break
        if not fix_callback(defects, iteration):
            break

    remediation = list(
        dict.fromkeys(str(d["remediation"]) for d in defects if d.get("remediation"))
    )
    has_errors = any(d.get("severity", "error") == "error" for d in defects)

    result: dict[str, Any] = {
        "ok": not has_errors,
        "mode": mode,
        "target": str(local_html_path) if local_html_path is not None else target_url,
        "iterations": iterations_run,
        "max_iterations": effective_max,
        "viewports": vp_reports,
        "screenshots": screenshots,
        "defects": defects,
        "remediation": remediation,
    }
    if vision_critic:
        critique = _run_vision_critic(
            screenshots=screenshots,
            local_html_path=local_html_path,
            parsed_viewports=parsed_viewports,
            effective_max=effective_max,
            root=root,
            critic_fn=critic_fn,
        )
        result["vision_critique"] = critique
        if not critique.get("ok", False):
            result["ok"] = False
    return result
