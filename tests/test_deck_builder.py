"""Tests for brickai.studios.deck_builder and Presentation Studio assets."""

from __future__ import annotations

import json
from pathlib import Path
import posixpath
import shutil
import subprocess
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

import pytest

from brickai.cli import main as cli_main
from brickai.studios.deck_builder import (
    _SHARED_DECK_CSS,
    _write_stdlib_pptx,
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

    # 1. Missing `node` automatically falls back to zero-dep `python-stdlib-openxml`
    with patch("brickai.studios.deck_builder.shutil.which", return_value=None):
        no_node = export_deck(manifest_path, fmt="pptx", out_dir="dist-marp", root=tmp_path)
    assert no_node["ok"] is True
    assert no_node["format"] == "pptx"
    assert no_node["backend"] == "python-stdlib-openxml"
    pptx_out = Path(no_node["output_path"])
    assert pptx_out.is_file()
    assert pptx_out.suffix == ".pptx"
    assert zipfile.is_zipfile(pptx_out)
    assert no_node["script_path"] == str(tmp_path / "dist-marp" / "export_pptx.mjs")
    assert (tmp_path / "dist-marp" / "export_pptx.mjs").is_file()

    with zipfile.ZipFile(pptx_out, "r") as zf:
        names = set(zf.namelist())
        expected_parts = {
            "[Content_Types].xml",
            "_rels/.rels",
            "ppt/presentation.xml",
            "ppt/_rels/presentation.xml.rels",
            "ppt/theme/theme1.xml",
            "ppt/slideMasters/slideMaster1.xml",
            "ppt/slideMasters/_rels/slideMaster1.xml.rels",
            "ppt/slideLayouts/slideLayout1.xml",
            "ppt/slideLayouts/_rels/slideLayout1.xml.rels",
            "ppt/slides/slide1.xml",
            "ppt/slides/_rels/slide1.xml.rels",
            "ppt/slides/slide5.xml",
            "ppt/slides/_rels/slide5.xml.rels",
            "ppt/notesSlides/notesSlide1.xml",
        }
        assert expected_parts <= names
        for name in names:
            if name.endswith(".xml") or name.endswith(".rels"):
                ET.fromstring(zf.read(name))
        slide1_xml = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        slide2_xml = zf.read("ppt/slides/slide2.xml").decode("utf-8")
        slide3_xml = zf.read("ppt/slides/slide3.xml").decode("utf-8")
        notes1_xml = zf.read("ppt/notesSlides/notesSlide1.xml").decode("utf-8")
        assert "BrickAITools v2.0" in slide1_xml
        assert "Config-driven Presentation Studio" in slide1_xml
        assert "Write one validated deck.manifest.json" in slide2_xml
        assert "Verification Outcomes" in slide3_xml
        assert "&lt;=50" in slide3_xml or "<=50" in slide3_xml
        assert "Introduce the unified manifest workflow." in notes1_xml

    # 2. `node` present but `pptxgenjs` package missing -> falls back to `python-stdlib-openxml`
    pptx_out.unlink()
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
    assert no_pkg["ok"] is True
    assert no_pkg["format"] == "pptx"
    assert no_pkg["backend"] == "python-stdlib-openxml"
    assert no_pkg["script_path"] == str(tmp_path / "dist-marp" / "export_pptx.mjs")
    assert zipfile.is_zipfile(Path(no_pkg["output_path"]))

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
    assert ok_pptx["backend"] == "pptxgenjs"
    assert ok_pptx["returncode"] == 0
    assert ok_pptx["output_path"].endswith(".pptx")
    assert ok_pptx["script_path"] == str(tmp_path / "dist-marp" / "export_pptx.mjs")

    # 4. HTML export for Marp returns built deck.html directly
    ok_html = export_deck(tmp_path / "dist-marp", fmt="html", root=tmp_path)
    assert ok_html["ok"] is True
    assert ok_html["format"] == "html"
    assert ok_html["output_path"] == str(tmp_path / "dist-marp" / "deck.html")

    # 5. PDF export checks binary and runs subprocess when available (still MISSING_BINARY)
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


def test_deck_escape_hatches_and_stdlib_pptx_custom_slides(tmp_path: Path) -> None:
    manifest = {
        "schema_version": "1.0",
        "title": "Custom & Escape Deck",
        "author": "Pro User",
        "engine": "marp",
        "theme": "light",
        "aspect_ratio": "4:3",
        "custom_css": ".custom-callout { border: 2px solid #0284c7; padding: 16px; }",
        "slides": [
            {
                "id": "cover",
                "layout": "cover-hero",
                "title": "Escape Hatches & XML <Test>",
                "subtitle": "R&D \"2026\" Deck",
                "notes": "Verify & validate XML escaping.",
            },
            {
                "id": "custom-html-slide",
                "layout": "custom",
                "title": "Custom HTML Slot",
                "custom_html": '<div class="custom-callout"><style>.ignored{color:red}</style><p>Custom HTML Panel</p></div>',
                "notes": "Speaker note for custom HTML slide.",
            },
            {
                "id": "custom-md-slide",
                "layout": "custom",
                "custom_markdown": "## Bespoke Markdown\n\n- Alpha item\n- Beta item",
            },
        ],
    }

    val = validate_deck_manifest(manifest)
    assert val["ok"] is True, val["errors"]

    bad_manifest = dict(manifest, custom_css=99)
    assert validate_deck_manifest(bad_manifest)["ok"] is False

    # Build across all three engines + export_pptx.mjs
    for eng in ("slidev", "reveal", "marp"):
        out_dir = tmp_path / f"custom-{eng}"
        res = build_deck(manifest, out_dir, engine_override=eng, root=tmp_path)
        assert res["ok"] is True, res["errors"]
        pptx_mjs = (out_dir / "export_pptx.mjs").read_text(encoding="utf-8")
        assert "CUSTOM_CSS" in pptx_mjs
        assert ".custom-callout" in pptx_mjs
        assert "Custom HTML Panel" in pptx_mjs
        assert "Bespoke Markdown" in pptx_mjs
        if shutil.which("node"):
            chk = subprocess.run(
                ["node", "--check", str(out_dir / "export_pptx.mjs")],
                capture_output=True,
                text=True,
                check=False,
            )
            assert chk.returncode == 0, chk.stderr

        if eng == "slidev":
            slidev_md = (out_dir / "slides.md").read_text(encoding="utf-8")
            assert (out_dir / "style.css").is_file()
            assert ".custom-callout" in (out_dir / "style.css").read_text(encoding="utf-8")
            assert ".custom-callout" in slidev_md
            assert "## Bespoke Markdown" in slidev_md
            assert '<div class="custom-callout">' in slidev_md
        elif eng == "reveal":
            rev_html = (out_dir / "index.html").read_text(encoding="utf-8")
            assert ".custom-callout" in rev_html
            assert '<div class="custom-callout">' in rev_html
            assert "<h2>Bespoke Markdown</h2>" in rev_html
            assert verify_deck(out_dir, root=tmp_path)["ok"] is True
        elif eng == "marp":
            marp_md = (out_dir / "slides.md").read_text(encoding="utf-8")
            marp_html = (out_dir / "deck.html").read_text(encoding="utf-8")
            assert "  .custom-callout { border: 2px solid #0284c7; padding: 16px; }" in marp_md
            assert "## Bespoke Markdown" in marp_md
            assert '<div class="custom-callout">' in marp_html
            assert ".custom-callout" in marp_html
            assert verify_deck(out_dir, root=tmp_path)["ok"] is True

    # Direct _write_stdlib_pptx verification (file path + directory path)
    direct_file = _write_stdlib_pptx(manifest, tmp_path / "direct" / "custom-out.pptx")
    assert direct_file.is_file()
    assert zipfile.is_zipfile(direct_file)
    with zipfile.ZipFile(direct_file, "r") as zf:
        for name in zf.namelist():
            if name.endswith(".xml") or name.endswith(".rels"):
                ET.fromstring(zf.read(name))
        s1 = zf.read("ppt/slides/slide1.xml").decode("utf-8")
        s2 = zf.read("ppt/slides/slide2.xml").decode("utf-8")
        s3 = zf.read("ppt/slides/slide3.xml").decode("utf-8")
        assert "Escape Hatches &amp; XML &lt;Test&gt;" in s1
        assert "Custom HTML Panel" in s2
        assert "Bespoke Markdown" in s3

    dir_out = _write_stdlib_pptx(manifest, tmp_path / "direct-dir")
    assert dir_out == tmp_path / "direct-dir" / "custom-escape-deck.pptx"
    assert zipfile.is_zipfile(dir_out)

    with zipfile.ZipFile(dir_out, "r") as zf:
        names = set(zf.namelist())
        ct_root = ET.fromstring(zf.read("[Content_Types].xml"))
        overrides = {
            el.attrib["PartName"].lstrip("/")
            for el in ct_root
            if el.tag.endswith("Override")
        }
        for name in names:
            if name.endswith(".xml") and name != "[Content_Types].xml":
                assert name in overrides
            if name.endswith(".rels"):
                rels_root = ET.fromstring(zf.read(name))
                base = "" if name == "_rels/.rels" else posixpath.dirname(posixpath.dirname(name))
                for rel in rels_root:
                    target = rel.attrib["Target"]
                    resolved_part = (
                        posixpath.normpath(posixpath.join(base, target))
                        if base
                        else posixpath.normpath(target)
                    )
                    assert resolved_part in names

    # Fallback works even if export_pptx.mjs and marp are absent (slides.md only)
    md_only_dir = tmp_path / "md-only"
    md_only_dir.mkdir()
    (md_only_dir / "slides.md").write_text(
        "---\nmarp: true\n---\n\n# Fallback Title\n\n- Point One\n",
        encoding="utf-8",
    )
    with patch("brickai.studios.deck_builder.shutil.which", return_value=None):
        md_fallback = export_deck(md_only_dir, fmt="pptx", root=tmp_path)
    assert md_fallback["ok"] is True
    assert md_fallback["backend"] == "python-stdlib-openxml"
    assert zipfile.is_zipfile(Path(md_fallback["output_path"]))


def test_swiss_editorial_theme_css_and_interactive_player(tmp_path: Path) -> None:
    css_lower = _SHARED_DECK_CSS.lower()
    for banned in ("#38bdf8", "#0f172a", "#1e293b", "linear-gradient"):
        assert banned not in css_lower
    for token in (
        "--deck-bg",
        "--deck-surface",
        "--deck-fg",
        "--deck-muted",
        "--deck-border",
        "--deck-accent",
        "#fafaf9",
        "#09090b",
        "#ea580c",
        "tabular-nums",
        "-0.025em",
        "border-radius: 6px",
    ):
        assert token in css_lower

    skill_text = SKILL_PATH.read_text(encoding="utf-8")
    assert "executive-light" in skill_text
    assert "#38bdf8" in skill_text and "Forbidden" in skill_text

    def _sample_manifest(theme_name: str, engine: str) -> dict[str, object]:
        return {
            "schema_version": "1.0",
            "title": f"Theme Check {theme_name}",
            "engine": engine,
            "theme": theme_name,
            "slides": [
                {
                    "id": "cover",
                    "layout": "cover-hero",
                    "title": "Swiss Editorial Deck",
                    "subtitle": "Clean typography and open space",
                    "notes": "Opening remarks for slide 1.",
                },
                {
                    "id": "kpis",
                    "layout": "big-metric-callout",
                    "title": "Key Outcomes",
                    "metrics": [{"label": "Precision", "value": "99.4%", "delta": "+4.2 pts"}],
                    "notes": "Explain KPI methodology on slide 2.",
                },
                {
                    "id": "closing",
                    "layout": "closing-cta",
                    "title": "Next Steps",
                    "cta": {"label": "Review Plan", "url": "https://example.com"},
                    "notes": "Confirm rollout timeline.",
                },
            ],
        }

    for light_theme in ("executive-light", "light", "swiss-paper", "default", "minimal"):
        rev_dir = tmp_path / f"rev-{light_theme}"
        assert build_deck(_sample_manifest(light_theme, "reveal"), rev_dir)["ok"] is True
        rev_html = (rev_dir / "index.html").read_text(encoding="utf-8")
        assert '<body data-deck-theme="light">' in rev_html
        assert 'class="reveal deck-player" data-deck-theme="light"' in rev_html

        marp_dir = tmp_path / f"marp-{light_theme}"
        assert build_deck(_sample_manifest(light_theme, "marp"), marp_dir)["ok"] is True
        marp_html = (marp_dir / "deck.html").read_text(encoding="utf-8")
        assert '<body data-deck-theme="light">' in marp_html

    for dark_theme in ("dark", "obsidian", "spatial-3d-dark", "midnight"):
        rev_dir = tmp_path / f"rev-{dark_theme}"
        assert build_deck(_sample_manifest(dark_theme, "reveal"), rev_dir)["ok"] is True
        rev_html = (rev_dir / "index.html").read_text(encoding="utf-8")
        assert '<body data-deck-theme="dark">' in rev_html
        assert 'class="reveal deck-player" data-deck-theme="dark"' in rev_html

        marp_dir = tmp_path / f"marp-{dark_theme}"
        assert build_deck(_sample_manifest(dark_theme, "marp"), marp_dir)["ok"] is True
        marp_html = (marp_dir / "deck.html").read_text(encoding="utf-8")
        assert '<body data-deck-theme="dark">' in marp_html

    exec_dir = tmp_path / "exec-light-player"
    assert build_deck(_sample_manifest("executive-light", "reveal"), exec_dir)["ok"] is True
    exec_html = (exec_dir / "index.html").read_text(encoding="utf-8")
    for marker in (
        'class="deck-stage"',
        'id="deck-counter">01 / 03<',
        'id="deck-progress-fill"',
        'id="deck-prev-btn"',
        'id="deck-next-btn"',
        'id="deck-notes-btn"',
        'id="deck-overview-btn"',
        'id="deck-fullscreen-btn"',
        'id="deck-notes-drawer"',
        'id="deck-overview"',
        '"KeyS"',
        '"KeyO"',
        '"KeyF"',
        '"ArrowRight"',
        '"Space"',
        '"PageDown"',
        '"ArrowLeft"',
        '"PageUp"',
        "prefers-reduced-motion: reduce",
    ):
        assert marker in exec_html
    assert "#38bdf8" not in exec_html.lower()

    verify_res = verify_deck(exec_dir, max_iterations=3, root=tmp_path)
    assert verify_res["ok"] is True

    if shutil.which("node"):
        script_body = exec_html.split("<script>", 1)[1].rsplit("</script>", 1)[0]
        player_js = tmp_path / "player-check.js"
        player_js.write_text(script_body, encoding="utf-8")
        js_chk = subprocess.run(
            ["node", "--check", str(player_js)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert js_chk.returncode == 0, js_chk.stderr

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return

    with sync_playwright() as p:
        browser = None
        for launch_kwargs in ({}, {"channel": "chrome"}):
            try:
                browser = p.chromium.launch(**launch_kwargs)
                break
            except Exception:
                continue
        if browser is None:
            return

        try:
            page = browser.new_page(viewport={"width": 1280, "height": 720})
            page.goto((exec_dir / "index.html").resolve().as_uri(), wait_until="load")

            assert page.evaluate("document.body.dataset.deckTheme") == "light"
            assert page.evaluate(
                "getComputedStyle(document.body).getPropertyValue('--deck-bg').trim()"
            ) == "#fafaf9"
            assert page.evaluate(
                "getComputedStyle(document.body).getPropertyValue('--deck-accent').trim()"
            ) == "#ea580c"
            assert page.locator("#deck-counter").inner_text() == "01 / 03"
            assert page.evaluate(
                "Array.from(document.querySelectorAll('section')).every(s => s.clientWidth === 1280 && s.clientHeight === 720 && s.scrollHeight <= s.clientHeight + 2 && s.scrollWidth <= s.clientWidth + 2)"
            )

            page.keyboard.press("ArrowRight")
            assert page.locator("#deck-counter").inner_text() == "02 / 03"
            assert page.evaluate("document.querySelectorAll('section.is-active')[0].dataset.slideIndex") == "1"

            page.keyboard.press("Space")
            assert page.locator("#deck-counter").inner_text() == "03 / 03"

            page.keyboard.press("ArrowLeft")
            assert page.locator("#deck-counter").inner_text() == "02 / 03"

            page.keyboard.press("KeyS")
            assert page.evaluate("!document.getElementById('deck-notes-drawer').hidden")
            assert "Explain KPI methodology on slide 2." in page.locator("#deck-notes-body").inner_text()

            page.keyboard.press("KeyS")
            assert page.evaluate("document.getElementById('deck-notes-drawer').hidden")

            page.keyboard.press("KeyO")
            assert page.evaluate("!document.getElementById('deck-overview').hidden")
            assert page.locator(".deck-thumb").count() == 3
            assert page.locator("section").count() == 3

            page.locator(".deck-thumb").first.click()
            assert page.evaluate("document.getElementById('deck-overview').hidden")
            assert page.locator("#deck-counter").inner_text() == "01 / 03"

            # Verify dark theme tokens in browser as well
            dark_dir = tmp_path / "rev-obsidian"
            page.goto((dark_dir / "index.html").resolve().as_uri(), wait_until="load")
            assert page.evaluate("document.body.dataset.deckTheme") == "dark"
            assert page.evaluate(
                "getComputedStyle(document.body).getPropertyValue('--deck-bg').trim()"
            ) == "#09090b"
        finally:
            browser.close()
