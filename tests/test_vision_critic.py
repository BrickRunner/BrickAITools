"""Tests for the Vision Critic Loop and web_auditor integration."""

from __future__ import annotations

import base64
import io
import json
from pathlib import Path
import struct
import sys
import types
from typing import Any
from unittest.mock import patch
import urllib.error
import zlib

import pytest

from brickai.core.vision_critic import (
    critique_visual_artifacts,
    inspect_png_header,
    make_ollama_vision_critic,
    make_openai_vision_critic,
)
from brickai.studios.web_auditor import verify_web_ui
from brickai.studios.web_builder import build_site

ROOT = Path(__file__).resolve().parents[1]
CLEAN_MANIFEST_PATH = ROOT / "evaluation" / "fixtures" / "web-motion-demo" / "site.manifest.json"


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    chunk = chunk_type + data
    crc = zlib.crc32(chunk) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk + struct.pack(">I", crc)


def _write_minimal_png(path: Path, width: int, height: int) -> Path:
    """Create a valid minimal 8-bit grayscale PNG using stdlib struct and zlib."""
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    raw_scanlines = (b"\x00" + (b"\x80" * width)) * height
    idat = zlib.compress(raw_scanlines, level=1)
    payload = b"".join(
        [
            b"\x89PNG\r\n\x1a\n",
            _png_chunk(b"IHDR", ihdr),
            _png_chunk(b"IDAT", idat),
            _png_chunk(b"IEND", b""),
        ]
    )
    path.write_bytes(payload)
    return path


def _make_png_playwright_module(*, shot_width_override: int | None = None) -> types.ModuleType:
    """Build a minimal fake playwright.sync_api module emitting real PNGs."""
    fake_sync_api = types.ModuleType("playwright.sync_api")

    class FakePage:
        def __init__(self, width: int, height: int) -> None:
            self.width = width
            self.height = height

        def on(self, event: str, handler: Any) -> None:
            _ = (event, handler)

        def add_init_script(self, script: str) -> None:
            _ = script

        def goto(self, url: str, wait_until: str = "load") -> None:
            _ = (url, wait_until)

        def evaluate(self, script: str, arg: Any = None) -> Any:
            _ = script
            if isinstance(arg, list):
                return {
                    "maxScroll": 1000,
                    "samples": [
                        {
                            "fraction": frac,
                            "targetY": int(1000 * frac),
                            "scrollY": int(1000 * frac),
                            "scrollWidth": self.width,
                            "innerWidth": self.width,
                        }
                        for frac in arg
                    ],
                }
            return {
                "title": "Clean Test App",
                "hasMain": True,
                "scrollWidth": self.width,
                "innerWidth": self.width,
                "scrollHeight": 1800,
                "innerHeight": self.height,
                "brokenImages": [],
                "hasReducedMotionRule": True,
                "webglContextLost": 0,
            }

        def screenshot(self, path: str, full_page: bool = False) -> None:
            _ = full_page
            w = shot_width_override if shot_width_override is not None else self.width
            h = shot_width_override if shot_width_override is not None else self.height
            _write_minimal_png(Path(path), w, h)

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
            return FakeBrowser()

    class FakePlaywrightCM:
        def __enter__(self) -> Any:
            return types.SimpleNamespace(chromium=FakeChromium())

        def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            pass

    fake_sync_api.sync_playwright = lambda: FakePlaywrightCM()  # type: ignore[attr-defined]
    return fake_sync_api


def test_inspect_png_header_valid_and_invalid(tmp_path: Path) -> None:
    desktop_png = _write_minimal_png(tmp_path / "desktop.png", 1440, 900)
    mobile_png = _write_minimal_png(tmp_path / "mobile.png", 390, 844)

    desktop_meta = inspect_png_header(desktop_png)
    assert desktop_meta == {
        "width": 1440,
        "height": 900,
        "bytes": desktop_png.stat().st_size,
    }
    mobile_meta = inspect_png_header(mobile_png)
    assert mobile_meta == {
        "width": 390,
        "height": 844,
        "bytes": mobile_png.stat().st_size,
    }

    bad_sig = tmp_path / "bad.png"
    bad_sig.write_bytes(b"FAKEPNG" + b"\x00" * 32)
    assert inspect_png_header(bad_sig) is None

    empty_file = tmp_path / "empty.png"
    empty_file.write_bytes(b"")
    assert inspect_png_header(empty_file) is None

    short_header = tmp_path / "short.png"
    short_header.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR")
    assert inspect_png_header(short_header) is None

    zero_dim = tmp_path / "zero.png"
    zero_dim.write_bytes(
        b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 0, 900)
    )
    assert inspect_png_header(zero_dim) is None

    assert inspect_png_header(tmp_path / "nonexistent.png") is None


def test_critique_visual_artifacts_deterministic_png_checks(tmp_path: Path) -> None:
    desktop_png = _write_minimal_png(tmp_path / "desktop.png", 1440, 900)
    mobile_png = _write_minimal_png(tmp_path / "mobile.png", 390, 844)

    clean_res = critique_visual_artifacts(
        [desktop_png, mobile_png],
        studio="web",
        expected_viewports=[(1440, 900), (390, 844)],
        root=tmp_path,
    )
    assert clean_res["ok"] is True
    assert clean_res["mode"] == "deterministic_rubric"
    assert clean_res["iterations"] == 1
    assert clean_res["defects"] == []
    assert len(clean_res["artifacts"]) == 2
    assert clean_res["artifacts"][0]["width"] == 1440
    assert clean_res["artifacts"][0]["height"] == 900
    assert clean_res["packet"]["studio"] == "web"
    assert clean_res["packet"]["target_model_role"] == "vision_critic"
    assert clean_res["packet"]["deterministic_ok"] is True
    assert clean_res["packet"]["rubric"]["criteria"]

    # Tiny PNG (32x32)
    tiny_png = _write_minimal_png(tmp_path / "tiny.png", 32, 32)
    tiny_res = critique_visual_artifacts([tiny_png], studio="web", root=tmp_path)
    assert tiny_res["ok"] is False
    assert {d["code"] for d in tiny_res["defects"]} == {"TINY_PNG_ARTIFACT"}

    # Mismatched PNG viewport (800x600 vs expected 1440x900)
    mismatch_png = _write_minimal_png(tmp_path / "mismatch.png", 800, 600)
    mismatch_res = critique_visual_artifacts(
        [mismatch_png],
        studio="web",
        expected_viewports=[(1440, 900)],
        root=tmp_path,
    )
    assert mismatch_res["ok"] is False
    assert {d["code"] for d in mismatch_res["defects"]} == {"VIEWPORT_MISMATCH"}

    # Invalid PNG header
    corrupt_png = tmp_path / "corrupt.png"
    corrupt_png.write_bytes(b"not-a-valid-png")
    corrupt_res = critique_visual_artifacts([corrupt_png], root=tmp_path)
    assert corrupt_res["ok"] is False
    assert {d["code"] for d in corrupt_res["defects"]} == {"INVALID_PNG_ARTIFACT"}

    # Missing PNG file inside root
    missing_res = critique_visual_artifacts([tmp_path / "missing.png"], root=tmp_path)
    assert missing_res["ok"] is False
    assert {d["code"] for d in missing_res["defects"]} == {"MISSING_ARTIFACT"}


def test_critique_visual_artifacts_html_ai_slop_and_studio_rubrics(tmp_path: Path) -> None:
    slop_dir = tmp_path / "slop"
    slop_dir.mkdir()
    slop_html = slop_dir / "index.html"
    slop_html.write_text(
        """<!DOCTYPE html>
<html lang="en">
<head><title>Slop</title><link rel="stylesheet" href="./styles.css" /></head>
<body><main><div class="orb rounded-2xl">Hi</div></main></body>
</html>""",
        encoding="utf-8",
    )
    (slop_dir / "styles.css").write_text(
        ".orb { background: radial-gradient(#7c5cff, #22d3ee); filter: blur(80px); }",
        encoding="utf-8",
    )

    slop_res = critique_visual_artifacts([slop_html], studio="web", root=tmp_path)
    assert slop_res["ok"] is False
    assert slop_res["mode"] == "deterministic_rubric"
    assert slop_res["defects"]
    assert all(d["code"] == "AI_SLOP_DETECTED" for d in slop_res["defects"])
    assert all(d["severity"] == "error" for d in slop_res["defects"])

    clean_html = tmp_path / "clean.html"
    clean_html.write_text(
        "<!DOCTYPE html><html><head><title>Clean</title></head>"
        "<body><main style='border: 1px solid #d6d3c9;'>Clean</main></body></html>",
        encoding="utf-8",
    )
    deck_png = _write_minimal_png(tmp_path / "slide.png", 1280, 720)
    video_png = _write_minimal_png(tmp_path / "frame.png", 1920, 1080)

    deck_res = critique_visual_artifacts(
        [deck_png],
        studio="deck",
        expected_viewports=[(1280, 720)],
        root=tmp_path,
    )
    assert deck_res["ok"] is True
    assert deck_res["packet"]["rubric"]["studio"] == "deck"
    assert deck_res["packet"]["rubric"]["default_viewports"] == [[1280, 720]]

    video_res = critique_visual_artifacts(
        [video_png, clean_html],
        studio="video",
        expected_viewports=[(1920, 1080)],
        root=tmp_path,
    )
    assert video_res["ok"] is True
    assert video_res["packet"]["rubric"]["studio"] == "video"
    assert video_res["packet"]["rubric"]["role"] == "video_director"

    with pytest.raises(ValueError, match="Unsupported studio"):
        critique_visual_artifacts([clean_html], studio="audio", root=tmp_path)


def test_critique_visual_artifacts_bounded_critic_fn_loop(tmp_path: Path) -> None:
    desktop_png = _write_minimal_png(tmp_path / "desktop.png", 1440, 900)

    # Approves on iteration 3 after 2 rejected iterations
    seen_packets: list[dict[str, Any]] = []

    def iterative_critic(packet: dict[str, Any]) -> dict[str, Any]:
        seen_packets.append(packet)
        it = packet["iteration"]
        if it < 3:
            return {
                "approved": False,
                "score": 0.55 + 0.1 * it,
                "defects": [
                    {
                        "code": "LOW_CONTRAST",
                        "severity": "error",
                        "message": f"Contrast defect on pass {it}.",
                    }
                ],
                "manifest_patches": [{"path": "theme.fg", "value": "#111214"}],
            }
        return {
            "approved": True,
            "score": 0.94,
            "defects": [],
            "manifest_patches": [],
        }

    approved_res = critique_visual_artifacts(
        [desktop_png],
        studio="web",
        expected_viewports=[(1440, 900)],
        critic_fn=iterative_critic,
        max_iterations=3,
        root=tmp_path,
    )
    assert approved_res["ok"] is True
    assert approved_res["mode"] == "multimodal_critic"
    assert approved_res["iterations"] == 3
    assert approved_res["score"] == 0.94
    assert approved_res["defects"] == []
    assert approved_res["manifest_patches"] == []
    assert len(seen_packets) == 3
    assert seen_packets[0]["prior_defects"] == []
    assert seen_packets[1]["prior_defects"][0]["code"] == "LOW_CONTRAST"

    # Never approves -> stops strictly at max_iterations=3
    call_count = {"n": 0}

    def always_reject(packet: dict[str, Any]) -> dict[str, Any]:
        _ = packet
        call_count["n"] += 1
        return {
            "approved": False,
            "score": 0.4,
            "defects": [{"code": "CLIPPED_TEXT", "severity": "error", "message": "Text clipped."}],
            "manifest_patches": [{"path": "sections[0].title", "action": "shorten"}],
        }

    capped_res = critique_visual_artifacts(
        [desktop_png],
        studio="web",
        critic_fn=always_reject,
        max_iterations=3,
        root=tmp_path,
    )
    assert call_count["n"] == 3
    assert capped_res["ok"] is False
    assert capped_res["mode"] == "multimodal_critic"
    assert capped_res["iterations"] == 3
    assert capped_res["score"] == 0.4
    assert capped_res["defects"][0]["code"] == "CLIPPED_TEXT"
    assert capped_res["manifest_patches"] == [{"path": "sections[0].title", "action": "shorten"}]

    # Early approval on iteration 1
    early_calls = {"n": 0}

    def early_approve(packet: dict[str, Any]) -> dict[str, Any]:
        _ = packet
        early_calls["n"] += 1
        return {"approved": True, "score": 0.98, "defects": [], "manifest_patches": []}

    early_res = critique_visual_artifacts(
        [desktop_png],
        critic_fn=early_approve,
        max_iterations=3,
        root=tmp_path,
    )
    assert early_calls["n"] == 1
    assert early_res["iterations"] == 1
    assert early_res["ok"] is True

    # Enforce 1 <= max_iterations <= 3
    for invalid_max in (0, -1, 4, True):
        with pytest.raises(ValueError, match="max_iterations"):
            critique_visual_artifacts([desktop_png], max_iterations=invalid_max, root=tmp_path)


def test_critique_visual_artifacts_path_escape_rejection(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside_escape_test.png"
    _write_minimal_png(outside, 1440, 900)
    try:
        with pytest.raises(ValueError, match="outside workspace root"):
            critique_visual_artifacts(["../outside_escape_test.png"], root=tmp_path)

        with pytest.raises(ValueError, match="outside workspace root"):
            critique_visual_artifacts([outside], root=tmp_path)

        symlink_path = tmp_path / "symlink_escape.png"
        symlink_path.symlink_to(outside)
        with pytest.raises(ValueError, match="outside workspace root"):
            critique_visual_artifacts([symlink_path], root=tmp_path)
    finally:
        outside.unlink(missing_ok=True)


def test_verify_web_ui_vision_critic_integration(tmp_path: Path) -> None:
    clean_dir = tmp_path / "clean-dist"
    build_site(CLEAN_MANIFEST_PATH, clean_dir)

    # 1. Static fallback clean site with vision_critic=True (and default vision_critic=False)
    with patch("brickai.studios.web_auditor._try_playwright_audit", return_value=None):
        default_res = verify_web_ui(clean_dir, root=tmp_path)
        assert "vision_critique" not in default_res

        clean_res = verify_web_ui(clean_dir, root=tmp_path, vision_critic=True)
        assert clean_res["ok"] is True
        assert "vision_critique" in clean_res
        assert clean_res["vision_critique"]["mode"] == "deterministic_rubric"
        assert clean_res["vision_critique"]["ok"] is True
        assert clean_res["vision_critique"]["artifacts"][0]["kind"] == "html"

        # Without explicit root argument
        no_root_res = verify_web_ui(clean_dir, vision_critic=True)
        assert no_root_res["ok"] is True
        assert no_root_res["vision_critique"]["ok"] is True

        # AI-slop HTML triggers vision_critique failure even when strict_design=False
        slop_dir = tmp_path / "slop-dist"
        slop_dir.mkdir()
        (slop_dir / "index.html").write_text(
            """<!DOCTYPE html>
<html lang="en">
<head><title>Slop</title></head>
<body>
  <main>
    <div class="orb rounded-2xl" style="background: #7c5cff; color: #22d3ee; filter: blur(40px);">x</div>
  </main>
  <style>@media (prefers-reduced-motion: reduce) { * { transition: none; } }</style>
</body>
</html>""",
            encoding="utf-8",
        )
        slop_res = verify_web_ui(
            slop_dir, root=tmp_path, strict_design=False, vision_critic=True
        )
        assert slop_res["vision_critique"]["ok"] is False
        assert any(
            d["code"] == "AI_SLOP_DETECTED"
            for d in slop_res["vision_critique"]["defects"]
        )
        assert slop_res["ok"] is False

    # 2. Mocked Playwright with valid 1440x900 and 390x844 screenshots
    fake_pkg = types.ModuleType("playwright")
    fake_clean_pw = _make_png_playwright_module()
    shots_dir = tmp_path / "shots-ok"
    with patch.dict(
        sys.modules,
        {"playwright": fake_pkg, "playwright.sync_api": fake_clean_pw},
    ):
        pw_res = verify_web_ui(
            clean_dir, out_dir=shots_dir, root=tmp_path, vision_critic=True
        )
        assert pw_res["ok"] is True
        assert pw_res["mode"] == "playwright"
        vc = pw_res["vision_critique"]
        assert vc["ok"] is True
        assert vc["mode"] == "deterministic_rubric"
        assert [(a["width"], a["height"]) for a in vc["artifacts"]] == [
            (1440, 900),
            (390, 844),
        ]

        # Also works when root is omitted
        pw_no_root = verify_web_ui(
            clean_dir, out_dir=tmp_path / "shots-no-root", vision_critic=True
        )
        assert pw_no_root["ok"] is True
        assert pw_no_root["vision_critique"]["ok"] is True

        # Multimodal critic_fn attached through verify_web_ui
        pw_critic_res = verify_web_ui(
            clean_dir,
            out_dir=tmp_path / "shots-critic",
            root=tmp_path,
            vision_critic=True,
            critic_fn=lambda pkt: {
                "approved": pkt["iteration"] >= 2,
                "score": 0.91 if pkt["iteration"] >= 2 else 0.62,
                "defects": [] if pkt["iteration"] >= 2 else [{"code": "SPACING", "severity": "error", "message": "Tight padding"}],
                "manifest_patches": [] if pkt["iteration"] >= 2 else [{"section": 0, "padding": "24px"}],
            },
        )
        assert pw_critic_res["ok"] is True
        assert pw_critic_res["vision_critique"]["mode"] == "multimodal_critic"
        assert pw_critic_res["vision_critique"]["iterations"] == 2
        assert pw_critic_res["vision_critique"]["score"] == 0.91

    # 3. Mocked Playwright emitting tiny 32x32 screenshots fails vision_critic
    fake_tiny_pw = _make_png_playwright_module(shot_width_override=32)
    with patch.dict(
        sys.modules,
        {"playwright": fake_pkg, "playwright.sync_api": fake_tiny_pw},
    ):
        tiny_pw_res = verify_web_ui(
            clean_dir,
            out_dir=tmp_path / "shots-tiny",
            root=tmp_path,
            vision_critic=True,
        )
        assert tiny_pw_res["vision_critique"]["ok"] is False
        assert any(
            d["code"] == "TINY_PNG_ARTIFACT"
            for d in tiny_pw_res["vision_critique"]["defects"]
        )
        assert tiny_pw_res["ok"] is False


class _MockHTTPResponse(io.BytesIO):
    def __init__(self, body_obj: Any, status: int = 200) -> None:
        raw = body_obj if isinstance(body_obj, bytes) else json.dumps(body_obj).encode("utf-8")
        super().__init__(raw)
        self.status = status

    def __enter__(self) -> "_MockHTTPResponse":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def test_make_ollama_vision_critic_loop_and_error_handling(tmp_path: Path) -> None:
    png_path = _write_minimal_png(tmp_path / "web-desktop.png", 1440, 900)
    expected_b64 = base64.b64encode(png_path.read_bytes()).decode("ascii")

    seen_requests: list[tuple[str, dict[str, Any], int | float]] = []

    def fake_urlopen(req: Any, timeout: int = 30) -> _MockHTTPResponse:
        body = json.loads(req.data.decode("utf-8"))
        seen_requests.append((req.full_url, body, timeout))
        if len(seen_requests) == 1:
            verdict_text = (
                "```json\n"
                + json.dumps(
                    {
                        "approved": False,
                        "score": 0.58,
                        "defects": [
                            {
                                "code": "LOW_CONTRAST",
                                "severity": "error",
                                "message": "Muted body contrast.",
                                "remediation": "Darken body text.",
                            }
                        ],
                        "manifest_patches": [{"path": "theme.fg", "value": "#111214"}],
                    }
                )
                + "\n```"
            )
        else:
            verdict_text = json.dumps(
                {
                    "approved": True,
                    "score": 0.93,
                    "defects": [],
                    "manifest_patches": [],
                }
            )
        return _MockHTTPResponse({"message": {"role": "assistant", "content": verdict_text}})

    ollama_critic = make_ollama_vision_critic(
        model="llama3.2-vision",
        base_url="http://127.0.0.1:11434/",
        timeout=15,
    )
    with patch("brickai.core.vision_critic.urllib.request.urlopen", side_effect=fake_urlopen):
        res = critique_visual_artifacts(
            [png_path],
            studio="web",
            expected_viewports=[(1440, 900)],
            critic_fn=ollama_critic,
            max_iterations=3,
            root=tmp_path,
        )

    assert res["ok"] is True
    assert res["mode"] == "multimodal_critic"
    assert res["iterations"] == 2
    assert res["score"] == 0.93
    assert len(seen_requests) == 2

    req_url, req_body, req_timeout = seen_requests[0]
    assert req_url == "http://127.0.0.1:11434/api/chat"
    assert req_timeout == 15
    assert req_body["model"] == "llama3.2-vision"
    assert req_body["stream"] is False
    assert req_body["messages"][-1]["images"] == [expected_b64]
    assert "visual_hierarchy_and_layout" in req_body["messages"][-1]["content"]

    # Network error and malformed JSON handled gracefully without raising
    with patch(
        "brickai.core.vision_critic.urllib.request.urlopen",
        side_effect=urllib.error.URLError("connection refused"),
    ):
        net_res = critique_visual_artifacts(
            [png_path],
            studio="web",
            critic_fn=ollama_critic,
            max_iterations=1,
            root=tmp_path,
        )
    assert net_res["ok"] is False
    assert net_res["defects"][0]["code"] == "VISION_CRITIC_NETWORK_ERROR"

    with patch(
        "brickai.core.vision_critic.urllib.request.urlopen",
        return_value=_MockHTTPResponse({"message": {"content": "not-json"}}),
    ):
        bad_json_res = critique_visual_artifacts(
            [png_path],
            studio="web",
            critic_fn=ollama_critic,
            max_iterations=1,
            root=tmp_path,
        )
    assert bad_json_res["ok"] is False
    assert bad_json_res["defects"][0]["code"] == "VISION_CRITIC_PARSE_ERROR"


def test_make_openai_vision_critic_loop_and_error_handling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slide_png = _write_minimal_png(tmp_path / "slide.png", 1280, 720)
    expected_b64 = base64.b64encode(slide_png.read_bytes()).decode("ascii")

    seen_calls: list[tuple[str, str | None, dict[str, Any]]] = []

    def fake_urlopen(req: Any, timeout: int = 30) -> _MockHTTPResponse:
        _ = timeout
        body = json.loads(req.data.decode("utf-8"))
        seen_calls.append((req.full_url, req.get_header("Authorization"), body))
        return _MockHTTPResponse(
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": json.dumps(
                                {
                                    "approved": True,
                                    "score": 0.91,
                                    "defects": [],
                                    "manifest_patches": [],
                                }
                            ),
                        }
                    }
                ]
            }
        )

    monkeypatch.setenv("OPENAI_API_KEY", "env-secret-token")
    openai_critic = make_openai_vision_critic(
        model="gpt-4o-mini",
        base_url="https://api.openai.com/v1/",
        timeout=20,
    )
    with patch("brickai.core.vision_critic.urllib.request.urlopen", side_effect=fake_urlopen):
        res = critique_visual_artifacts(
            [slide_png],
            studio="deck",
            expected_viewports=[(1280, 720)],
            critic_fn=openai_critic,
            max_iterations=2,
            root=tmp_path,
        )

    assert res["ok"] is True
    assert res["iterations"] == 1
    assert res["score"] == 0.91
    assert len(seen_calls) == 1
    req_url, auth_header, req_body = seen_calls[0]
    assert req_url == "https://api.openai.com/v1/chat/completions"
    assert auth_header == "Bearer env-secret-token"
    assert req_body["model"] == "gpt-4o-mini"
    user_content = req_body["messages"][-1]["content"]
    assert user_content[0]["type"] == "text"
    assert "slide_whitespace_and_anti_word_soup" in user_content[0]["text"]
    assert user_content[1] == {
        "type": "image_url",
        "image_url": {"url": f"data:image/png;base64,{expected_b64}"},
    }

    # Explicit HTTP error & invalid outer JSON handled gracefully
    http_err = urllib.error.HTTPError(
        "https://api.openai.com/v1/chat/completions",
        503,
        "Service Unavailable",
        {},  # type: ignore[arg-type]
        io.BytesIO(b""),
    )
    with patch("brickai.core.vision_critic.urllib.request.urlopen", side_effect=http_err):
        http_res = critique_visual_artifacts(
            [slide_png],
            studio="deck",
            critic_fn=openai_critic,
            max_iterations=1,
            root=tmp_path,
        )
    assert http_res["ok"] is False
    assert http_res["defects"][0]["code"] == "VISION_CRITIC_HTTP_ERROR"

    with patch(
        "brickai.core.vision_critic.urllib.request.urlopen",
        return_value=_MockHTTPResponse(b"{broken-outer-json"),
    ):
        outer_err_res = critique_visual_artifacts(
            [slide_png],
            studio="deck",
            critic_fn=openai_critic,
            max_iterations=1,
            root=tmp_path,
        )
    assert outer_err_res["ok"] is False
    assert outer_err_res["defects"][0]["code"] == "VISION_CRITIC_JSON_ERROR"

    with pytest.raises(ValueError, match="base_url"):
        make_ollama_vision_critic(base_url="ftp://invalid")
    with pytest.raises(ValueError, match="timeout"):
        make_openai_vision_critic(timeout=0)
