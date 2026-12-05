"""Tests for Phase 3 Config-Driven Motion & 3D Web Studio."""

from __future__ import annotations

import json
import re
import sys
import types
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from brickai.core.policy_guard import PolicyViolation
from brickai.studios.web_auditor import detect_ai_slop, verify_web_ui
from brickai.studios.web_builder import (
    ALLOWED_PRESETS,
    REQUIRED_PRESET_TOKENS,
    build_site,
    build_web,
    extract_design_tokens,
    list_design_presets,
    load_design_preset,
    validate_site_manifest,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = ROOT / "evaluation" / "fixtures" / "web-motion-demo"
CLEAN_MANIFEST_PATH = FIXTURE_DIR / "site.manifest.json"
BROKEN_HTML_PATH = FIXTURE_DIR / "broken.html"
SCHEMA_PATH = ROOT / "schemas" / "site-manifest.schema.json"
SKILL_PATH = ROOT / "skills" / "domain-packs" / "frontend-motion-3d" / "SKILL.md"
RECIPES_PATH = ROOT / "skills" / "domain-packs" / "frontend-motion-3d" / "references" / "recipes.md"


def test_design_presets_loaded_and_complete() -> None:
    presets = list_design_presets()
    assert sorted(ALLOWED_PRESETS) == presets

    for preset_id in ALLOWED_PRESETS:
        preset = load_design_preset(preset_id)
        assert preset["id"] == preset_id
        tokens = preset["tokens"]
        for key in REQUIRED_PRESET_TOKENS:
            assert key in tokens and str(tokens[key]).strip()
        assert any("clamp(" in str(v) for v in tokens.values())

    with pytest.raises(ValueError, match="Unknown design preset"):
        load_design_preset("nonexistent-preset")


def test_schema_and_domain_pack_skill_compliance() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)

    clean_manifest = json.loads(CLEAN_MANIFEST_PATH.read_text(encoding="utf-8"))
    val = validate_site_manifest(clean_manifest)
    assert val["ok"] is True
    assert val["errors"] == []

    bad_manifest = dict(clean_manifest)
    bad_manifest["design_preset"] = "unknown-style"
    del bad_manifest["hero_3d"]
    bad_val = validate_site_manifest(bad_manifest)
    assert bad_val["ok"] is False
    assert len(bad_val["errors"]) >= 2

    skill_text = SKILL_PATH.read_text(encoding="utf-8")
    assert skill_text.startswith("---\n")
    assert re.search(r"(?m)^name: frontend-motion-3d$", skill_text)
    assert re.search(r"(?m)^description: .+", skill_text)
    for heading in ("## When to use", "## Procedure", "## Completion"):
        assert heading in skill_text
    assert len(skill_text.split()) * 1.35 <= 900

    recipes_text = RECIPES_PATH.read_text(encoding="utf-8")
    for expected_lib in (
        "Magic UI",
        "React Bits",
        "Motion Primitives",
        "React Three Fiber",
        "GSAP ScrollTrigger",
        "Lenis",
    ):
        assert expected_lib in recipes_text


def test_build_site_compiles_complete_bundle(tmp_path: Path) -> None:
    out_dir = tmp_path / "site-dist"
    res = build_site(CLEAN_MANIFEST_PATH, out_dir)
    assert res["ok"] is True
    assert res["design_preset"] == "spatial-3d-dark"
    assert res["errors"] == []
    assert len(res["files"]) == 4

    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    styles_css = (out_dir / "styles.css").read_text(encoding="utf-8")
    app_js = (out_dir / "app.js").read_text(encoding="utf-8")
    site_tsx = (out_dir / "SiteApp.tsx").read_text(encoding="utf-8")

    assert "<main " in index_html
    assert "<title>Aether Telemetry" in index_html
    assert 'data-dpr="[1, 2]"' in index_html
    assert "Inter" in index_html
    assert "Geist" in index_html
    assert "LucideIcons" in index_html
    assert 'class="lucide ' in index_html
    assert "data-kinetic-text" in index_html

    assert "prefers-reduced-motion" in styles_css
    assert "overflow-x: clip;" in styles_css
    assert "clamp(" in styles_css
    assert "--ease-motion:" in styles_css
    assert '"Inter"' in styles_css
    assert '"Geist"' in styles_css
    assert "[data-kinetic-text]" in styles_css

    assert "IntersectionObserver" in app_js
    assert "prefers-reduced-motion" in app_js
    assert "webglcontextlost" in app_js
    assert "initKineticText" in app_js
    assert "data-kinetic-text" in app_js

    assert "dpr={[1, 2]}" in site_tsx
    assert "IntersectionObserver" in site_tsx
    assert "prefers-reduced-motion" in site_tsx
    assert "Lenis" in site_tsx
    assert "ScrollTrigger" in site_tsx
    assert "LucideIcon" in site_tsx
    assert "LUCIDE_ICON_PRIMITIVES" in site_tsx
    assert "data-kinetic-text" in site_tsx
    assert "theatreTimelineConfig" in site_tsx
    assert "useTheatreTimeline" in site_tsx
    assert "@theatre/core" in site_tsx


def test_build_site_all_presets_and_validation_guards(tmp_path: Path) -> None:
    base = json.loads(CLEAN_MANIFEST_PATH.read_text(encoding="utf-8"))
    for preset_id in ALLOWED_PRESETS:
        manifest = dict(base, design_preset=preset_id)
        out = tmp_path / preset_id
        res = build_site(manifest, out)
        assert res["ok"] is True
        css = (out / "styles.css").read_text(encoding="utf-8")
        preset_tokens = load_design_preset(preset_id)["tokens"]
        assert preset_tokens["--bg"] in css
        assert preset_tokens["--accent"] in css

    invalid = {"schema_version": "1.0", "project_name": ""}
    bad_res = build_site(invalid, tmp_path / "invalid")
    assert bad_res["ok"] is False
    assert bad_res["code"] == "INVALID_MANIFEST"
    assert bad_res["files"] == []

    with pytest.raises(ValueError):
        build_site(base, "../escape", root=tmp_path)

    # CLI wrapper smoke test
    cli_out = tmp_path / "cli-dist"
    (tmp_path / "site.manifest.json").write_text(json.dumps(base), encoding="utf-8")
    cli_res = build_web(spec="site.manifest.json", out_dir="cli-dist", root=tmp_path)
    assert cli_res["ok"] is True
    assert (cli_out / "SiteApp.tsx").is_file()


def _make_fake_playwright_module(
    *,
    broken_mode: bool = False,
    launch_counter: dict[str, int] | None = None,
) -> types.ModuleType:
    """Build a lightweight fake playwright.sync_api module for unit testing."""
    fake_sync_api = types.ModuleType("playwright.sync_api")

    class FakePage:
        def __init__(self, width: int, height: int) -> None:
            self.width = width
            self.height = height
            self.handlers: dict[str, list[Any]] = {"console": [], "pageerror": []}

        def on(self, event: str, handler: Any) -> None:
            self.handlers.setdefault(event, []).append(handler)

        def add_init_script(self, script: str) -> None:
            _ = script

        def goto(self, url: str, wait_until: str = "load") -> None:
            _ = (url, wait_until)
            if broken_mode:
                for fn in self.handlers["console"]:
                    fn(types.SimpleNamespace(type="error", text="Mocked console error"))
                for fn in self.handlers["pageerror"]:
                    fn(RuntimeError("Mocked uncaught page error"))

        def evaluate(self, script: str, arg: Any = None) -> Any:
            if isinstance(arg, list):
                # Scroll progression call (0% -> 33% -> 66% -> 100%)
                assert arg == [0.0, 0.33, 0.66, 1.0]
                return {
                    "maxScroll": 1200,
                    "samples": [
                        {
                            "fraction": frac,
                            "targetY": int(1200 * frac),
                            "scrollY": int(1200 * frac),
                            "scrollWidth": self.width + (400 if broken_mode else 0),
                            "innerWidth": self.width,
                        }
                        for frac in arg
                    ],
                }
            if broken_mode:
                return {
                    "title": "",
                    "hasMain": False,
                    "scrollWidth": self.width + 500,
                    "innerWidth": self.width,
                    "scrollHeight": 2000,
                    "innerHeight": self.height,
                    "brokenImages": ["assets/missing.png"],
                    "hasReducedMotionRule": False,
                    "webglContextLost": 1,
                }
            return {
                "title": "Aether Telemetry",
                "hasMain": True,
                "scrollWidth": self.width,
                "innerWidth": self.width,
                "scrollHeight": 2100,
                "innerHeight": self.height,
                "brokenImages": [],
                "hasReducedMotionRule": True,
                "webglContextLost": 0,
            }

        def screenshot(self, path: str, full_page: bool = False) -> None:
            _ = full_page
            Path(path).write_bytes(b"FAKEPNG")

    class FakeContext:
        def __init__(self, width: int, height: int) -> None:
            self.width = width
            self.height = height

        def new_page(self) -> FakePage:
            return FakePage(self.width, self.height)

        def close(self) -> None:
            pass

    class FakeBrowser:
        def new_context(self, viewport: dict[str, int]) -> FakeContext:
            return FakeContext(viewport["width"], viewport["height"])

        def close(self) -> None:
            pass

    class FakeChromium:
        def launch(self, headless: bool = True) -> FakeBrowser:
            _ = headless
            if launch_counter is not None:
                launch_counter["count"] += 1
            return FakeBrowser()

    class FakePlaywrightCM:
        def __enter__(self) -> Any:
            return types.SimpleNamespace(chromium=FakeChromium())

        def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            pass

    fake_sync_api.sync_playwright = lambda: FakePlaywrightCM()  # type: ignore[attr-defined]
    return fake_sync_api


def test_verify_web_ui_static_fallback_broken_and_clean(tmp_path: Path) -> None:
    out_dir = tmp_path / "clean-dist"
    build_site(CLEAN_MANIFEST_PATH, out_dir)

    with patch("brickai.studios.web_auditor._try_playwright_audit", return_value=None):
        broken_res = verify_web_ui(BROKEN_HTML_PATH)
        assert broken_res["ok"] is False
        assert broken_res["mode"] == "static_fallback"
        assert broken_res["max_iterations"] == 3
        assert broken_res["iterations"] == 1
        defect_codes = {d["code"] for d in broken_res["defects"]}
        assert {
            "MISSING_MAIN_LANDMARK",
            "MISSING_TITLE",
            "HORIZONTAL_OVERFLOW",
            "BROKEN_IMAGE",
            "MISSING_REDUCED_MOTION",
            "CONSOLE_ERROR_CALL",
            "UNCAUGHT_JS_THROW",
        } <= defect_codes
        assert broken_res["remediation"]

        clean_res = verify_web_ui(out_dir, root=tmp_path)
        assert clean_res["ok"] is True
        assert clean_res["mode"] == "static_fallback"
        assert clean_res["defects"] == []
        assert clean_res["iterations"] == 1
        assert clean_res["max_iterations"] == 3


def test_verify_web_ui_unmocked_environment_fallback(tmp_path: Path) -> None:
    out_dir = tmp_path / "clean-dist"
    build_site(CLEAN_MANIFEST_PATH, out_dir)
    shots_dir = tmp_path / "env-shots"

    broken_res = verify_web_ui(BROKEN_HTML_PATH, out_dir=shots_dir)
    assert broken_res["ok"] is False
    assert broken_res["mode"] in ("static_fallback", "playwright")
    assert broken_res["max_iterations"] == 3
    assert broken_res["defects"]

    clean_res = verify_web_ui(out_dir, out_dir=shots_dir, root=tmp_path)
    assert clean_res["ok"] is True
    assert clean_res["mode"] in ("static_fallback", "playwright")
    assert clean_res["defects"] == []


def test_cli_and_mcp_web_studio_integration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from brickai.cli import main as cli_main
    from brickai.mcp_server import handle_request

    (tmp_path / "site.manifest.json").write_text(
        CLEAN_MANIFEST_PATH.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (tmp_path / "broken.html").write_text(
        BROKEN_HTML_PATH.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    rc_build = cli_main(
        ["web-build", "--spec", "site.manifest.json", "--out-dir", "dist", "--root", str(tmp_path), "--json"]
    )
    assert rc_build == 0
    build_payload = json.loads(capsys.readouterr().out)
    assert build_payload["ok"] is True
    assert (tmp_path / "dist" / "index.html").is_file()

    rc_verify_ok = cli_main(
        ["web-verify", "--path", "dist", "--out-dir", "audit-ok", "--root", str(tmp_path), "--json"]
    )
    assert rc_verify_ok == 0
    verify_ok_payload = json.loads(capsys.readouterr().out)
    assert verify_ok_payload["ok"] is True

    rc_verify_bad = cli_main(
        ["web-verify", "--path", "broken.html", "--out-dir", "audit-bad", "--root", str(tmp_path), "--json"]
    )
    assert rc_verify_bad == 1
    verify_bad_payload = json.loads(capsys.readouterr().out)
    assert verify_bad_payload["ok"] is False
    assert verify_bad_payload["defects"]

    mcp_resp = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 99,
            "method": "tools/call",
            "params": {
                "name": "brickai_verify_web_ui",
                "arguments": {"path": "dist", "out_dir": "mcp-audit"},
            },
        },
        root=tmp_path,
    )
    assert mcp_resp is not None
    assert mcp_resp["result"]["isError"] is False
    mcp_payload = json.loads(mcp_resp["result"]["content"][0]["text"])
    assert mcp_payload["ok"] is True


def test_verify_web_ui_mocked_playwright_and_iteration_cap(tmp_path: Path) -> None:
    out_dir = tmp_path / "clean-dist"
    build_site(CLEAN_MANIFEST_PATH, out_dir)
    shots_dir = tmp_path / "audit-shots"

    # 1. Clean Playwright path (1440x900 desktop + 390x844 mobile + screenshots)
    fake_clean_pw = _make_fake_playwright_module(broken_mode=False)
    fake_pkg = types.ModuleType("playwright")
    with patch.dict(
        sys.modules,
        {"playwright": fake_pkg, "playwright.sync_api": fake_clean_pw},
    ):
        pw_res = verify_web_ui(out_dir, out_dir=shots_dir, max_iterations=3, root=tmp_path)
        assert pw_res["ok"] is True
        assert pw_res["mode"] == "playwright"
        assert pw_res["iterations"] == 1
        assert pw_res["max_iterations"] == 3
        assert len(pw_res["screenshots"]) == 2
        assert (shots_dir / "desktop_1440x900.png").is_file()
        assert (shots_dir / "mobile_390x844.png").is_file()
        assert len(pw_res["viewports"][0]["scroll_samples"]) == 4

    # 2. Failing Playwright path + max_iterations=3 cap enforcement
    counter = {"count": 0}
    fake_broken_pw = _make_fake_playwright_module(broken_mode=True, launch_counter=counter)
    with patch.dict(
        sys.modules,
        {"playwright": fake_pkg, "playwright.sync_api": fake_broken_pw},
    ):
        capped_res = verify_web_ui(
            "http://127.0.0.1:3000",
            out_dir=tmp_path / "broken-shots",
            max_iterations=8,
            fix_callback=lambda defects, it: True,
        )
        assert capped_res["ok"] is False
        assert capped_res["mode"] == "playwright"
        assert capped_res["max_iterations"] == 3
        assert capped_res["iterations"] == 3
        assert counter["count"] == 3
        codes = {d["code"] for d in capped_res["defects"]}
        assert {
            "MISSING_MAIN_LANDMARK",
            "MISSING_TITLE",
            "HORIZONTAL_OVERFLOW",
            "BROKEN_IMAGE",
            "CONSOLE_ERROR",
            "PAGE_ERROR",
            "WEBGL_CONTEXT_LOST",
            "MISSING_REDUCED_MOTION",
        } <= codes

    with pytest.raises(ValueError, match="max_iterations"):
        verify_web_ui(out_dir, max_iterations=0, root=tmp_path)


def test_anti_ai_slop_detector_and_strict_design_mode(tmp_path: Path) -> None:
    expected_remediation = (
        "Replace glowing orbs/glassmorphism with 1px hairline borders, "
        "restrained single-accent palette, and tabular-nums (see agents/design-critic.md)."
    )

    slop_html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Slop Showcase</title>
  <link rel="stylesheet" href="./styles.css" />
</head>
<body>
  <div class="orb orb-left rounded-2xl"></div>
  <main>
    <div class="card rounded-2xl">Card 1</div>
    <div class="card rounded-3xl">Card 2</div>
  </main>
</body>
</html>
"""
    slop_css = """
.orb-left {
  background: radial-gradient(circle, #7c5cff 0%, #22d3ee 100%);
  filter: blur(96px);
}
.header-glass {
  backdrop-filter: blur(14px);
}
.card {
  backdrop-filter: blur(18px);
  border-radius: 24px;
}
.panel {
  border-radius: 20px;
}
.badge-box {
  border-radius: 28px;
}
@media (prefers-reduced-motion: reduce) {
  * { transition: none; }
}
"""
    warn_defects = detect_ai_slop(slop_html, slop_css)
    assert len(warn_defects) == 3
    assert all(d["code"] == "AI_SLOP_DETECTED" for d in warn_defects)
    assert all(d["severity"] == "warning" for d in warn_defects)
    assert all(d["remediation"] == expected_remediation for d in warn_defects)

    err_defects = detect_ai_slop(slop_html, slop_css, strict_design=True)
    assert len(err_defects) == 3
    assert all(d["severity"] == "error" for d in err_defects)

    clean_html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>Clean Swiss Grid</title>
  <link rel="stylesheet" href="./styles.css" />
</head>
<body>
  <header class="hdr">Brand</header>
  <main>
    <section class="panel">
      <div class="kpi">99.94%</div>
    </section>
  </main>
</body>
</html>
"""
    clean_css = """
:root {
  --bg: #f7f6f2;
  --surface: #ffffff;
  --fg: #111214;
  --accent: #c8321b;
  --border: #d6d3c9;
  --radius: 4px;
}
.hdr {
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}
.panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius);
}
.kpi {
  font-variant-numeric: tabular-nums;
  color: var(--accent);
}
@media (prefers-reduced-motion: reduce) {
  * { transition: none; }
}
"""
    assert detect_ai_slop(clean_html, clean_css, strict_design=True) == []

    # Isolated pattern checks: Tailwind rounded-2xl/3xl bloat and 2x backdrop-filter alone
    pill_only = '<div class="rounded-2xl">a</div><div class="rounded-3xl">b</div><div class="rounded-2xl">c</div>'
    assert [d["code"] for d in detect_ai_slop(pill_only)] == ["AI_SLOP_DETECTED"]
    blur_only = ".a { backdrop-filter: blur(8px); } .b { backdrop-filter: blur(12px); }"
    assert [d["code"] for d in detect_ai_slop("", blur_only)] == ["AI_SLOP_DETECTED"]
    # Single header backdrop-filter + 24px below threshold passes cleanly
    assert detect_ai_slop('<div class="rounded-2xl"></div>', ".hdr { backdrop-filter: blur(12px); }") == []

    slop_dir = tmp_path / "slop-site"
    slop_dir.mkdir()
    (slop_dir / "index.html").write_text(slop_html, encoding="utf-8")
    (slop_dir / "styles.css").write_text(slop_css, encoding="utf-8")

    clean_dir = tmp_path / "clean-hairline"
    clean_dir.mkdir()
    (clean_dir / "index.html").write_text(clean_html, encoding="utf-8")
    (clean_dir / "styles.css").write_text(clean_css, encoding="utf-8")

    with patch("brickai.studios.web_auditor._try_playwright_audit", return_value=None):
        non_strict_res = verify_web_ui(slop_dir, root=tmp_path, strict_design=False)
        assert non_strict_res["ok"] is True
        assert any(
            d["code"] == "AI_SLOP_DETECTED" and d["severity"] == "warning"
            for d in non_strict_res["defects"]
        )

        strict_fail_res = verify_web_ui(slop_dir, root=tmp_path, strict_design=True)
        assert strict_fail_res["ok"] is False
        assert any(
            d["code"] == "AI_SLOP_DETECTED" and d["severity"] == "error"
            for d in strict_fail_res["defects"]
        )

        strict_clean_res = verify_web_ui(clean_dir, root=tmp_path, strict_design=True)
        assert strict_clean_res["ok"] is True
        assert strict_clean_res["defects"] == []


def test_extract_design_tokens_local_and_ssrf_guard(tmp_path: Path) -> None:
    # 1. Local HTML + linked CSS with explicit custom properties + output JSON write
    fixture_vars = tmp_path / "brand-vars"
    fixture_vars.mkdir()
    (fixture_vars / "index.html").write_text(
        '<!DOCTYPE html><html><head><link rel="stylesheet" href="./theme.css" /></head><body><main>Hi</main></body></html>',
        encoding="utf-8",
    )
    (fixture_vars / "theme.css").write_text(
        """
:root {
  --bg: #10141c;
  --surface: #18202c;
  --fg: #f1f5f9;
  --muted: #94a3b8;
  --accent: #f97316;
  --font-display: "Space Grotesk", sans-serif;
  --font-body: "Inter", sans-serif;
  --font-mono: "JetBrains Mono", monospace;
  --radius: 4px;
}
""",
        encoding="utf-8",
    )

    out_dir = tmp_path / "extracted"
    extracted = extract_design_tokens(
        fixture_vars,
        name="custom-extracted",
        out_dir=out_dir,
        root=tmp_path,
    )
    assert extracted["ok"] is True
    assert extracted["name"] == "custom-extracted"
    assert extracted["source"] == str(fixture_vars.resolve())
    tokens = extracted["tokens"]
    assert tokens["--bg"] == "#10141c"
    assert tokens["--surface"] == "#18202c"
    assert tokens["--fg"] == "#f1f5f9"
    assert tokens["--muted"] == "#94a3b8"
    assert tokens["--accent"] == "#f97316"
    assert tokens["--font-display"] == '"Space Grotesk", sans-serif'
    assert tokens["--font-body"] == '"Inter", sans-serif'
    assert tokens["--font-mono"] == '"JetBrains Mono", monospace'
    assert tokens["--radius"] == "4px"
    for req_key in REQUIRED_PRESET_TOKENS:
        assert req_key in tokens and str(tokens[req_key]).strip()
    assert any("clamp(" in str(val) for val in tokens.values())

    written_json = out_dir / "custom-extracted.json"
    assert written_json.is_file()
    saved = json.loads(written_json.read_text(encoding="utf-8"))
    assert saved["ok"] is True
    assert saved["tokens"]["--accent"] == "#f97316"

    # 2. Local HTML + CSS fallback heuristic extraction (no CSS custom properties)
    fixture_raw = tmp_path / "brand-raw"
    fixture_raw.mkdir()
    (fixture_raw / "index.html").write_text(
        '<!DOCTYPE html><html><head><link rel="stylesheet" href="app.css" /></head><body><main><h1>Title</h1></main></body></html>',
        encoding="utf-8",
    )
    (fixture_raw / "app.css").write_text(
        """
body {
  background-color: #faf9f6;
  color: #16161a;
  font-family: "DM Sans", sans-serif;
}
h1 {
  font-family: "Instrument Serif", serif;
}
.card {
  background: #ffffff;
  border-radius: 6px;
}
.cta {
  background: #0f766e;
  color: #ffffff;
  border-radius: 6px;
}
.muted {
  color: #6b7280;
}
""",
        encoding="utf-8",
    )
    fallback_res = extract_design_tokens(fixture_raw, name="raw-fallback", root=tmp_path)
    assert fallback_res["ok"] is True
    fb_tokens = fallback_res["tokens"]
    assert fb_tokens["--bg"] == "#faf9f6"
    assert fb_tokens["--surface"] == "#ffffff"
    assert fb_tokens["--fg"] == "#16161a"
    assert fb_tokens["--muted"] == "#6b7280"
    assert fb_tokens["--accent"] == "#0f766e"
    assert fb_tokens["--font-display"] == '"Instrument Serif", serif'
    assert fb_tokens["--font-body"] == '"DM Sans", sans-serif'
    assert fb_tokens["--radius"] == "6px"

    # 3. SSRF protection on loopback/private URLs + path escape guard
    with pytest.raises(PolicyViolation) as exc_info:
        extract_design_tokens("http://127.0.0.1:8080")
    assert exc_info.value.code == "BLOCKED_IP_ADDRESS"

    with pytest.raises(ValueError):
        extract_design_tokens("../escape", root=tmp_path)

    with pytest.raises(ValueError):
        extract_design_tokens(fixture_vars, out_dir="../escape-out", root=tmp_path)

    # Single HTML file extraction without passing root
    single_file_res = extract_design_tokens(fixture_vars / "index.html", name="single-file")
    assert single_file_res["ok"] is True
    assert single_file_res["tokens"]["--accent"] == "#f97316"

    # 4. Validated public HTTPS fetch with mocked urllib.request.urlopen
    class _FakeResp:
        def __init__(self, payload: bytes, url: str) -> None:
            self._payload = payload
            self._url = url
            self.headers = {"Content-Type": "text/html; charset=utf-8"}

        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            pass

        def geturl(self) -> str:
            return self._url

        def read(self) -> bytes:
            return self._payload

    remote_html = (
        b"<html><head><style>:root { --bg: #09090b; --accent: #ea580c; --radius: 2px; }</style></head>"
        b'<body style="color: #fafafa;"></body></html>'
    )
    with patch(
        "brickai.studios.web_builder.urllib.request.urlopen",
        return_value=_FakeResp(remote_html, "https://example.com/"),
    ) as mock_urlopen:
        remote_res = extract_design_tokens("https://example.com/", name="remote-demo")
    mock_urlopen.assert_called_once()
    assert remote_res["ok"] is True
    assert remote_res["source"] == "https://example.com/"
    assert remote_res["tokens"]["--bg"] == "#09090b"
    assert remote_res["tokens"]["--accent"] == "#ea580c"
    assert remote_res["tokens"]["--radius"] == "2px"


def test_web_studio_escape_hatches_custom_code_and_slots(tmp_path: Path) -> None:
    base = json.loads(CLEAN_MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest = dict(base)
    manifest["custom_css"] = ".custom-banner { border: 1px solid var(--accent); padding: 1.5rem; }"
    manifest["custom_js"] = 'window.__CUSTOM_BOOT__ = "ready";'
    manifest["sections"] = [
        *base["sections"],
        {
            "id": "custom-widget",
            "archetype": "custom-code",
            "headline": "Custom Widget",
            "custom_html": '<div class="custom-banner" data-slot="html">Bespoke HTML Slot</div>',
            "custom_tsx": '<div className="custom-banner" data-slot="tsx">Bespoke TSX Slot</div>',
        },
        {
            "id": "custom-html-only",
            "archetype": "custom-code",
            "custom_html": '<div class="custom-only">No Headline Needed</div>',
        },
    ]

    val = validate_site_manifest(manifest)
    assert val["ok"] is True, val["errors"]

    bad_custom = dict(manifest, custom_css=123)
    bad_val = validate_site_manifest(bad_custom)
    assert bad_val["ok"] is False

    out_dir = tmp_path / "custom-site"
    res = build_site(manifest, out_dir, root=tmp_path)
    assert res["ok"] is True

    index_html = (out_dir / "index.html").read_text(encoding="utf-8")
    styles_css = (out_dir / "styles.css").read_text(encoding="utf-8")
    app_js = (out_dir / "app.js").read_text(encoding="utf-8")
    site_tsx = (out_dir / "SiteApp.tsx").read_text(encoding="utf-8")

    assert styles_css.rstrip().endswith(
        ".custom-banner { border: 1px solid var(--accent); padding: 1.5rem; }"
    )
    assert 'window.__CUSTOM_BOOT__ = "ready";' in app_js
    assert '<div class="custom-banner" data-slot="html">Bespoke HTML Slot</div>' in index_html
    assert '<div class="custom-only">No Headline Needed</div>' in index_html
    assert 'data-archetype="custom-code"' in index_html
    assert '<div className="custom-banner" data-slot="tsx">Bespoke TSX Slot</div>' in site_tsx
    assert "CUSTOM_SECTION_RENDERERS" in site_tsx
    assert "dangerouslySetInnerHTML" in site_tsx

    with patch("brickai.studios.web_auditor._try_playwright_audit", return_value=None):
        audit_res = verify_web_ui(out_dir, root=tmp_path)
        assert audit_res["ok"] is True, audit_res["defects"]
