"""Tests for brickai.studios.deck_builder and Presentation Studio assets."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
from unittest.mock import patch

import pytest

from brickai.cli import main as cli_main
from brickai.studios.deck_builder import (
    build_deck,
    export_deck,
    init_deck,
    validate_deck_manifest,
    verify_deck,
)

ROOT = Path(__file__).resolve().parents[1]
CLEAN_FIXTURE = ROOT / "evaluation" / "fixtures" / "deck-studio-demo" / "deck.manifest.json"
BROKEN_FIXTURE = ROOT / "evaluation" / "fixtures" / "deck-studio-demo" / "broken.manifest.json"
SCHEMA_PATH = ROOT / "schemas" / "deck-manifest.schema.json"
SKILL_PATH = ROOT / "skills" / "domain-packs" / "presentation-studio" / "SKILL.md"
ENGINES_REF_PATH = ROOT / "skills" / "domain-packs" / "presentation-studio" / "references" / "engines.md"


def test_schema_and_skill_assets() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)

    skill_text = SKILL_PATH.read_text(encoding="utf-8")
    assert skill_text.startswith("---\n")
    assert "name: presentation-studio" in skill_text
    assert "description:" in skill_text
    for heading in ("## When to use", "## Procedure", "## Completion"):
        assert heading in skill_text
    # Rough upper-bound token check (words * 1.35 <= 900)
    assert len(skill_text.split()) * 1.35 <= 900
    assert ENGINES_REF_PATH.is_file()


def test_init_deck_creates_valid_manifest(tmp_path: Path) -> None:
    res = init_deck(tmp_path / "starter", title="Q3 Launch", engine="reveal", root=tmp_path)
    assert res["ok"] is True
    assert res["engine"] == "reveal"
    manifest_path = Path(res["manifest_path"])
    assert manifest_path.is_file()

    validation = validate_deck_manifest(res["manifest"])
    assert validation["ok"] is True
    assert validation["errors"] == []
    assert all(stat["word_count"] <= 50 for stat in validation["slide_stats"])


def test_clean_and_broken_fixtures() -> None:
    clean_manifest = json.loads(CLEAN_FIXTURE.read_text(encoding="utf-8"))
    clean_res = validate_deck_manifest(clean_manifest)
    assert clean_res["ok"] is True
    assert clean_res["errors"] == []
    assert clean_res["warnings"] == []
    assert all(stat["word_count"] <= 50 for stat in clean_res["slide_stats"])

    broken_manifest = json.loads(BROKEN_FIXTURE.read_text(encoding="utf-8"))
    broken_res = validate_deck_manifest(broken_manifest)
    assert broken_res["ok"] is False
    joined = "\n".join(broken_res["errors"])
    assert "Layout alternation violation" in joined
    assert "Anti-Word-Soup failure" in joined


def test_word_soup_warning_threshold() -> None:
    words_60 = " ".join(["signal"] * 60)
    manifest = {
        "schema_version": "1.0",
        "title": "Warning Test",
        "engine": "marp",
        "theme": "default",
        "slides": [
            {"layout": "cover-hero", "title": "Intro"},
            {"layout": "split-40-60", "title": "Dense Slide", "body": words_60},
        ],
    }
    res = validate_deck_manifest(manifest)
    assert res["ok"] is True
    assert len(res["warnings"]) == 1
    assert "Anti-Word-Soup warning" in res["warnings"][0]


def test_build_deck_all_three_engines(tmp_path: Path) -> None:
    # 1. Marp
    marp_out = tmp_path / "out-marp"
    marp_res = build_deck(CLEAN_FIXTURE, marp_out, engine_override="marp")
    assert marp_res["ok"] is True
    assert marp_res["engine"] == "marp"
    assert (marp_out / "slides.md").is_file()
    assert (marp_out / "deck.html").is_file()
    assert (marp_out / "export_pptx.mjs").is_file()
    assert str(marp_out / "export_pptx.mjs") in marp_res["files"]
    marp_md = (marp_out / "slides.md").read_text(encoding="utf-8")
    assert "marp: true" in marp_md

    # 2. Slidev
    slidev_out = tmp_path / "out-slidev"
    slidev_res = build_deck(CLEAN_FIXTURE, slidev_out, engine_override="slidev")
    assert slidev_res["ok"] is True
    assert slidev_res["engine"] == "slidev"
    assert (slidev_out / "slides.md").is_file()
    assert (slidev_out / "package.json").is_file()
    assert (slidev_out / "export_pptx.mjs").is_file()
    assert str(slidev_out / "export_pptx.mjs") in slidev_res["files"]
    slidev_md = (slidev_out / "slides.md").read_text(encoding="utf-8")
    assert "highlighter: shiki" in slidev_md
    assert "```mermaid" in slidev_md

    # 3. Reveal.js
    reveal_out = tmp_path / "out-reveal"
    reveal_res = build_deck(CLEAN_FIXTURE, reveal_out, engine_override="reveal")
    assert reveal_res["ok"] is True
    assert reveal_res["engine"] == "reveal"
    assert (reveal_out / "index.html").is_file()
    assert (reveal_out / "export_pptx.mjs").is_file()
    assert str(reveal_out / "export_pptx.mjs") in reveal_res["files"]
    reveal_html = (reveal_out / "index.html").read_text(encoding="utf-8")
    assert "data-auto-animate" in reveal_html
    assert '<aside class="notes">' in reveal_html

    # Verify export_pptx.mjs contents across fixture slides + mermaid-to-excalidraw metadata
    pptx_mjs = (reveal_out / "export_pptx.mjs").read_text(encoding="utf-8")
    assert 'from "pptxgenjs"' in pptx_mjs
    assert "brickaitools-v2-0-studio-architecture.pptx" in pptx_mjs
    assert "LAYOUT_WIDE" in pptx_mjs
    assert "Config-driven Presentation Studio" in pptx_mjs
    assert "Write one validated deck.manifest.json" in pptx_mjs
    assert "Verification Outcomes" in pptx_mjs
    assert "Introduce the unified manifest workflow." in pptx_mjs
    assert "slide.addNotes(" in pptx_mjs
    assert "@excalidraw/mermaid-to-excalidraw" in pptx_mjs
    assert "MERMAID_EXCALIDRAW_METADATA" in pptx_mjs

    if shutil.which("node"):
        check = subprocess.run(
            ["node", "--check", str(reveal_out / "export_pptx.mjs")],
            capture_output=True,
            text=True,
            check=False,
        )
        assert check.returncode == 0, check.stderr


def test_export_pptx_mermaid_visual_vs_no_mermaid(tmp_path: Path) -> None:
    mermaid_visual_deck = {
        "schema_version": "1.0",
        "title": "Diagram Pipeline",
        "engine": "reveal",
        "theme": "default",
        "slides": [
            {"layout": "cover-hero", "title": "Overview", "subtitle": "System architecture"},
            {
                "layout": "full-bleed-visual",
                "title": "Data Flow",
                "visual": {"type": "mermaid", "code": "flowchart TD\n  Ingest --> Store"},
                "notes": "Explain storage pipeline.",
            },
        ],
    }
    vis_out = tmp_path / "vis-mermaid"
    vis_res = build_deck(mermaid_visual_deck, vis_out)
    assert vis_res["ok"] is True
    vis_mjs = (vis_out / "export_pptx.mjs").read_text(encoding="utf-8")
    assert "diagram-pipeline.pptx" in vis_mjs
    assert "@excalidraw/mermaid-to-excalidraw" in vis_mjs
    assert "Ingest --> Store" in vis_mjs

    plain_deck = {
        "schema_version": "1.0",
        "title": "Executive Summary",
        "engine": "marp",
        "theme": "light",
        "slides": [
            {"layout": "cover-hero", "title": "Summary", "subtitle": "Q4 Review"},
            {"layout": "split-40-60", "title": "Key Points", "bullets": ["Fast", "Reliable"]},
        ],
    }
    plain_out = tmp_path / "plain"
    plain_res = build_deck(plain_deck, plain_out)
    assert plain_res["ok"] is True
    plain_mjs = (plain_out / "export_pptx.mjs").read_text(encoding="utf-8")
    assert "executive-summary.pptx" in plain_mjs
    assert 'from "pptxgenjs"' in plain_mjs
    assert "@excalidraw/mermaid-to-excalidraw" not in plain_mjs


def test_build_deck_rejects_broken_manifest(tmp_path: Path) -> None:
    res = build_deck(BROKEN_FIXTURE, tmp_path / "broken-out")
    assert res["ok"] is False
    assert res["files"] == []
    assert len(res["errors"]) >= 2


def test_verify_deck_overflow_and_max_iterations(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="max_iterations"):
        verify_deck(CLEAN_FIXTURE, max_iterations=4)

    # Clean built deck passes verification
    reveal_out = tmp_path / "reveal-clean"
    build_deck(CLEAN_FIXTURE, reveal_out, engine_override="reveal")
    clean_verify = verify_deck(reveal_out, max_iterations=3, root=tmp_path)
    assert clean_verify["ok"] is True
    assert clean_verify["viewport"] == {"width": 1280, "height": 720}
    assert clean_verify["errors"] == []

    # Broken manifest fails verification with structured defects + remediation hints
    broken_verify = verify_deck(BROKEN_FIXTURE, max_iterations=2)
    assert broken_verify["ok"] is False
    assert broken_verify["defects"]
    assert broken_verify["remediation_hints"]

    # Oversized HTML triggers 1280x720 overflow detection
    overflow_html = tmp_path / "overflow.html"
    long_text = " ".join(["overflow"] * 120)
    overflow_html.write_text(
        f"""<!DOCTYPE html>
<html><body style="margin:0">
<section style="width:1280px;height:720px;overflow:hidden;font-size:36px;">
  <h1>Crowded Slide</h1>
  <p>{long_text}</p>
</section>
</body></html>""",
        encoding="utf-8",
    )
    html_verify = verify_deck(overflow_html, max_iterations=1, root=tmp_path)
    assert html_verify["ok"] is False
    assert any(d["code"] == "DOM_OVERFLOW" for d in html_verify["defects"])


def test_export_deck_pptx_pdf_html_and_missing_binaries(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest_dir = tmp_path / "deck-proj"
    manifest_dir.mkdir()
    manifest_path = manifest_dir / "deck.manifest.json"
    manifest_path.write_text(CLEAN_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")

    with pytest.raises(ValueError, match="Unsupported export format"):
        export_deck(manifest_path, fmt="docx", root=tmp_path)

    # 1. Missing `node` returns structured MISSING_BINARY with exact remediation & script_path
    with patch("brickai.studios.deck_builder.shutil.which", return_value=None):
        no_node = export_deck(manifest_path, fmt="pptx", out_dir="dist-marp", root=tmp_path)
    assert no_node["ok"] is False
    assert no_node["code"] == "MISSING_BINARY"
    assert (
        no_node["remediation"]
        == "Install Node.js and pptxgenjs (`npm install pptxgenjs`) then run `node export_pptx.mjs`"
    )
    assert no_node["script_path"] == str(tmp_path / "dist-marp" / "export_pptx.mjs")
    assert (tmp_path / "dist-marp" / "export_pptx.mjs").is_file()

    # 2. `node` present but `pptxgenjs` package missing -> MISSING_BINARY
    with (
        patch("brickai.studios.deck_builder.shutil.which", return_value="/usr/bin/node"),
        patch("brickai.studios.deck_builder.subprocess.run") as mock_run,
    ):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["node", "export_pptx.mjs"],
            returncode=1,
            stdout="",
            stderr="Error [ERR_MODULE_NOT_FOUND]: Cannot find package 'pptxgenjs'",
        )
        no_pkg = export_deck(tmp_path / "dist-marp", fmt="pptx", root=tmp_path)
    assert no_pkg["ok"] is False
    assert no_pkg["code"] == "MISSING_BINARY"
    assert no_pkg["missing_binary"] == "pptxgenjs"
    assert no_pkg["script_path"] == str(tmp_path / "dist-marp" / "export_pptx.mjs")

    # 3. Mocked `node export_pptx.mjs` success
    with (
        patch("brickai.studios.deck_builder.shutil.which", return_value="/usr/bin/node"),
        patch("brickai.studios.deck_builder.subprocess.run") as mock_run,
    ):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["node", "export_pptx.mjs"],
            returncode=0,
            stdout="PPTX written\n",
            stderr="",
        )
        ok_pptx = export_deck(tmp_path / "dist-marp", fmt="pptx", root=tmp_path)
    assert ok_pptx["ok"] is True
    assert ok_pptx["format"] == "pptx"
    assert ok_pptx["returncode"] == 0
    assert ok_pptx["output_path"].endswith(".pptx")
    assert ok_pptx["script_path"] == str(tmp_path / "dist-marp" / "export_pptx.mjs")

    # 4. HTML export for Marp returns built deck.html directly
    ok_html = export_deck(tmp_path / "dist-marp", fmt="html", root=tmp_path)
    assert ok_html["ok"] is True
    assert ok_html["format"] == "html"
    assert ok_html["output_path"] == str(tmp_path / "dist-marp" / "deck.html")

    # 5. PDF export checks binary and runs subprocess when available
    with patch("brickai.studios.deck_builder.shutil.which", return_value=None):
        no_pdf_bin = export_deck(tmp_path / "dist-marp", fmt="pdf", root=tmp_path)
    assert no_pdf_bin["ok"] is False
    assert no_pdf_bin["code"] == "MISSING_BINARY"

    with (
        patch("brickai.studios.deck_builder.shutil.which", return_value="/usr/bin/marp"),
        patch("brickai.studios.deck_builder.subprocess.run") as mock_run,
    ):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["marp", "slides.md", "--pdf"],
            returncode=0,
            stdout="PDF written\n",
            stderr="",
        )
        rc_cli = cli_main(
            ["deck", "export", "dist-marp", "--format", "pdf", "--root", str(tmp_path), "--json"]
        )
    assert rc_cli == 0
    cli_pdf = json.loads(capsys.readouterr().out)
    assert cli_pdf["ok"] is True
    assert cli_pdf["format"] == "pdf"
    assert cli_pdf["output_path"].endswith(".pdf")
