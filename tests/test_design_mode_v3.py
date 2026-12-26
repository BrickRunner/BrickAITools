"""Tests for Design Mode v3.1 (10 archetypes, Design Director A/B, Anti-AI-Slop v2.0, MCP)."""

from __future__ import annotations

import json
from pathlib import Path

from brickai.core.design_director import generate_design_brief, recommend_archetype
from brickai.mcp_server import handle_request
from brickai.studios.web_auditor import audit_design_craft, detect_ai_slop
from brickai.studios.web_builder import ALLOWED_PRESETS, list_design_presets, load_design_preset

ROOT = Path(__file__).resolve().parents[1]


def test_ten_curated_design_archetypes_load_and_validate() -> None:
    presets = list_design_presets(root=ROOT)
    assert len(ALLOWED_PRESETS) == 10
    assert sorted(ALLOWED_PRESETS) == presets
    for preset_id in ALLOWED_PRESETS:
        data = load_design_preset(preset_id, root=ROOT)
        assert data["id"] == preset_id
        assert data["tokens"]["--font-display"]
        assert data["tokens"]["--accent"]


def test_design_director_matches_domain_and_generates_ab_brief(tmp_path: Path) -> None:
    fintech = recommend_archetype("Crypto trading terminal and analytics dashboard")
    assert fintech["primary"] == "precision-fintech"
    assert fintech["alternative"] != fintech["primary"]

    cinema = recommend_archetype("Interactive 3D diorama flythrough launch for electric car", wants_3d=True)
    assert cinema["primary"] == "scroll-cinematic-3d"
    assert cinema["level_3d"] == "level-3-scroll-cinematic"

    res = generate_design_brief(
        "Apex Robotics",
        "Autonomous industrial drone and CAD hardware platform",
        wants_3d=True,
        root=tmp_path,
    )
    assert res["ok"] is True
    assert res["recommendation"]["primary"] == "tactile-industrial"
    brief_text = Path(res["brief_path"]).read_text(encoding="utf-8")
    assert "Direction A (Recommended" in brief_text
    assert "Direction B (Contrast Alternative" in brief_text
    assert "Visual Subtraction Pass" in brief_text


def test_anti_ai_slop_v2_detects_copy_emoji_and_missing_3d_fallback() -> None:
    sloppy_html = """
    <html><body>
      <h1>Unlock the power of next-generation AI</h1>
      <p>Revolutionize your workflow with a seamless experience 🚀 ✨ 🔥 💡</p>
      <canvas id="scene"></canvas>
    </body></html>
    """
    defects = detect_ai_slop(sloppy_html, "", strict_design=True)
    codes = {d["code"] for d in defects}
    assert "AI_SLOP_COPYWRITING" in codes
    assert "AI_SLOP_EMOJI_UI" in codes
    assert "WEBGL_NO_REDUCED_MOTION_FALLBACK" in codes
    assert all(d["severity"] == "error" for d in defects)

    clean_3d_html = """
    <html><head><style>@media (prefers-reduced-motion: reduce) { canvas { display: none; } }</style></head>
    <body><h1>Precision Telemetry</h1><canvas id="scene"></canvas></body></html>
    """
    clean_defects = detect_ai_slop(clean_3d_html, "", strict_design=True)
    assert clean_defects == []


def test_mcp_brickai_design_brief_end_to_end(tmp_path: Path) -> None:
    resp = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "brickai_design_brief",
                "arguments": {
                    "project_name": "Lumina Studio",
                    "project_description": "3D spatial AI studio portfolio",
                    "wants_3d": True,
                    "root": str(tmp_path),
                },
            },
        },
        root=tmp_path,
    )
    assert resp is not None and "result" in resp
    payload = json.loads(resp["result"]["content"][0]["text"])
    assert payload["ok"] is True
    assert payload["recommendation"]["primary"] == "spatial-3d-dark"
    assert Path(payload["brief_path"]).is_file()


def test_audit_design_craft_catches_unloaded_webfonts_and_fake_2d_canvas() -> None:
    fake_3d = "<html><body><h1>Title</h1><canvas id='c'></canvas><script>c.getContext('2d')</script></body></html>"
    defects = audit_design_craft(fake_3d, "", strict_design=True)
    codes = {d["code"] for d in defects}
    assert "WEBFONT_MISSING" in codes
    assert "FAKE_3D_2D_CANVAS" in codes
    assert "MISSING_HERO_VISUAL_CRAFT" in codes

    real_craft = """
    <html><head><link href="https://fonts.googleapis.com/css2?family=Instrument+Serif" rel="stylesheet"></head>
    <body><img src="hero-3d.jpg" alt="Studio 3D render"></body></html>
    """
    assert audit_design_craft(real_craft, "", strict_design=True) == []
