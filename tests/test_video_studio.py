"""Tests for Config-Driven Video Studio (v2.1) and CLI/MCP/Discovery/Workflow wiring."""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
import wave

import pytest
import yaml

from brickai.cli import main as cli_main
from brickai.core.checkpoint import save_checkpoint
from brickai.core.discovery.discover import detect_project_stack
from brickai.core.workflow_engine import load_workflow, run_workflow, validate_workflow
from brickai.mcp_server import TOOLS, handle_request
from brickai.studios.video_builder import (
    build_video,
    init_video,
    render_video,
    synthesize_voiceover,
    validate_video_manifest,
    verify_video,
)

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "video-manifest.schema.json"
SKILL_PATH = ROOT / "skills" / "domain-packs" / "video-studio" / "SKILL.md"
AGENT_PATH = ROOT / "agents" / "video-director.md"
WORKFLOW_PATH = ROOT / "workflows" / "video-studio-build.yaml"
CLEAN_FIXTURE = ROOT / "evaluation" / "fixtures" / "video-studio-demo" / "video.manifest.json"
BROKEN_FIXTURE = ROOT / "evaluation" / "fixtures" / "video-studio-demo" / "broken.manifest.json"

FRONTMATTER_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL)


def _estimate_tokens(text: str) -> int:
    words = len(text.split())
    return max(int(words * 1.4), len(text) // 4)


def test_schema_and_domain_pack_and_agent_assets() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)

    skill_text = SKILL_PATH.read_text(encoding="utf-8")
    match = FRONTMATTER_RE.match(skill_text)
    assert match is not None
    frontmatter = yaml.safe_load(match.group(1))
    assert isinstance(frontmatter, dict)
    assert frontmatter.get("name") == "video-studio"
    assert isinstance(frontmatter.get("description"), str) and frontmatter["description"].strip()
    assert frontmatter.get("tier") == "domain-pack"
    assert frontmatter.get("pack") == "video-studio"
    assert frontmatter.get("max_tokens") == 900

    body = match.group(2)
    for heading in ("## When to use", "## Procedure", "## Completion"):
        assert heading in body
    assert _estimate_tokens(skill_text) <= 900

    agent_text = AGENT_PATH.read_text(encoding="utf-8")
    for keyword in ("pacing", "audio", "caption", "16:9", "9:16"):
        assert keyword in agent_text.lower()


def test_init_video_and_validation_rules(tmp_path: Path) -> None:
    res = init_video(tmp_path / "starter", title="Launch Trailer", engine="hyperframes", root=tmp_path)
    assert res["ok"] is True
    assert res["engine"] == "hyperframes"
    manifest_path = Path(res["manifest_path"])
    assert manifest_path.is_file()

    clean_val = validate_video_manifest(res["manifest"])
    assert clean_val["ok"] is True
    assert clean_val["errors"] == []
    assert clean_val["warnings"] == []

    with pytest.raises(ValueError):
        init_video("../escape", root=tmp_path)

    # Clean fixture passes with 0 errors and 0 warnings
    clean_manifest = json.loads(CLEAN_FIXTURE.read_text(encoding="utf-8"))
    fixture_val = validate_video_manifest(clean_manifest)
    assert fixture_val["ok"] is True
    assert fixture_val["errors"] == []
    assert fixture_val["warnings"] == []
    assert fixture_val["total_duration_sec"] == 27.0

    # Broken fixture triggers duration and caption >30 word failures
    broken_manifest = json.loads(BROKEN_FIXTURE.read_text(encoding="utf-8"))
    broken_val = validate_video_manifest(broken_manifest)
    assert broken_val["ok"] is False
    joined_errors = "\n".join(broken_val["errors"])
    assert "duration_sec" in joined_errors
    assert "Caption density failure" in joined_errors

    # Caption warning (>20, <=30 words) and duplicate scene IDs
    words_23 = " ".join(["signal"] * 23)
    warn_manifest = {
        "schema_version": "2.1",
        "title": "Warning & Dup Test",
        "engine": "hyperframes",
        "resolution": "1280x720",
        "fps": 24,
        "theme": {"bg": "#000000", "fg": "#ffffff", "accent": "#38bdf8", "font": "Inter"},
        "scenes": [
            {"id": "s1", "archetype": "title-card", "duration_sec": 2.0, "headline": "Intro", "caption": words_23},
            {"id": "s2", "archetype": "outro-cta", "duration_sec": 2.0, "headline": "Outro", "caption": "Short."},
        ],
    }
    warn_val = validate_video_manifest(warn_manifest)
    assert warn_val["ok"] is True
    assert len(warn_val["warnings"]) == 1
    assert "Caption density warning" in warn_val["warnings"][0]

    dup_manifest = json.loads(json.dumps(warn_manifest))
    dup_manifest["scenes"][1]["id"] = "s1"
    dup_val = validate_video_manifest(dup_manifest)
    assert dup_val["ok"] is False
    assert any("Duplicate scene id" in err for err in dup_val["errors"])


def test_build_video_all_three_engines(tmp_path: Path) -> None:
    # 1. Hyperframes
    hf_out = tmp_path / "out-hyperframes"
    hf_res = build_video(CLEAN_FIXTURE, hf_out, engine_override="hyperframes")
    assert hf_res["ok"] is True
    assert hf_res["engine"] == "hyperframes"
    assert hf_res["total_duration_sec"] == 27.0
    assert (hf_out / "index.html").is_file()
    assert (hf_out / "styles.css").is_file()
    assert (hf_out / "render.sh").is_file()
    assert (hf_out / "subtitles.srt").is_file()
    assert (hf_out / "storyboard.html").is_file()
    assert str(hf_out / "subtitles.srt") in hf_res["files"]
    assert str(hf_out / "storyboard.html") in hf_res["files"]
    hf_html = (hf_out / "index.html").read_text(encoding="utf-8")
    hf_css = (hf_out / "styles.css").read_text(encoding="utf-8")
    hf_sh = (hf_out / "render.sh").read_text(encoding="utf-8")
    assert 'data-engine="hyperframes"' in hf_html
    assert "prefers-reduced-motion" in hf_css
    assert "hyperframes" in hf_sh
    assert "ffmpeg" in hf_sh

    # 2. Motion Canvas
    mc_out = tmp_path / "out-motion-canvas"
    mc_res = build_video(CLEAN_FIXTURE, mc_out, engine_override="motion-canvas")
    assert mc_res["ok"] is True
    assert mc_res["engine"] == "motion-canvas"
    assert (mc_out / "src" / "scenes" / "main.tsx").is_file()
    assert (mc_out / "src" / "project.ts").is_file()
    assert (mc_out / "package.json").is_file()
    assert (mc_out / "subtitles.srt").is_file()
    assert (mc_out / "storyboard.html").is_file()
    assert str(mc_out / "subtitles.srt") in mc_res["files"]
    assert str(mc_out / "storyboard.html") in mc_res["files"]
    mc_tsx = (mc_out / "src" / "scenes" / "main.tsx").read_text(encoding="utf-8")
    mc_proj = (mc_out / "src" / "project.ts").read_text(encoding="utf-8")
    mc_pkg = json.loads((mc_out / "package.json").read_text(encoding="utf-8"))
    assert "makeScene2D" in mc_tsx
    assert "makeProject" in mc_proj
    assert "@motion-canvas/core" in mc_pkg["dependencies"]

    # 3. Manim
    manim_out = tmp_path / "out-manim"
    manim_res = build_video(CLEAN_FIXTURE, manim_out, engine_override="manim")
    assert manim_res["ok"] is True
    assert manim_res["engine"] == "manim"
    scene_py = manim_out / "scene.py"
    assert scene_py.is_file()
    assert (manim_out / "render.sh").is_file()
    assert (manim_out / "subtitles.srt").is_file()
    assert (manim_out / "storyboard.html").is_file()
    assert str(manim_out / "subtitles.srt") in manim_res["files"]
    assert str(manim_out / "storyboard.html") in manim_res["files"]
    tree = ast.parse(scene_py.read_text(encoding="utf-8"))
    class_names = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
    assert "VideoStudioScene" in class_names
    assert "manim" in (manim_out / "render.sh").read_text(encoding="utf-8")

    # Verify subtitles.srt sequential timecodes and storyboard.html visual contact sheet
    srt_text = (hf_out / "subtitles.srt").read_text(encoding="utf-8")
    srt_blocks = [blk.strip() for blk in srt_text.strip().split("\n\n") if blk.strip()]
    assert len(srt_blocks) == 7
    assert srt_blocks[0].startswith("1\n00:00:00,000 --> 00:00:03,000\nCompile one validated video manifest")
    assert srt_blocks[1].startswith("2\n00:00:03,000 --> 00:00:06,500\nEvery scene enforces bounded duration")
    assert srt_blocks[-1].startswith("7\n00:00:24,000 --> 00:00:27,000\nRun brickai video verify")
    for block in srt_blocks:
        assert re.match(r"^\d+\n\d{2}:\d{2}:\d{2},\d{3} --> \d{2}:\d{2}:\d{2},\d{3}\n.+", block)

    storyboard_html = (manim_out / "storyboard.html").read_text(encoding="utf-8")
    assert "<main id=\"storyboard\"" in storyboard_html
    assert "Scene 01" in storyboard_html
    assert "Scene 07" in storyboard_html
    assert "title-card" in storyboard_html
    assert "outro-cta" in storyboard_html
    assert "BrickAITools Video Studio v2.1" in storyboard_html
    assert "#090d16" in storyboard_html
    assert "#38bdf8" in storyboard_html
    assert verify_video(manim_out / "storyboard.html", root=tmp_path)["ok"] is True

    # Verify subtitles.srt falls back to headline when scene omits caption
    no_caption_manifest = {
        "schema_version": "2.1",
        "title": "Headline Fallback Demo",
        "engine": "hyperframes",
        "resolution": "1280x720",
        "fps": 30,
        "theme": {"bg": "#111827", "fg": "#f9fafb", "accent": "#22d3ee", "font": "Inter"},
        "scenes": [
            {"id": "s1", "archetype": "title-card", "duration_sec": 2.5, "headline": "Headline Only Cue"},
            {"id": "s2", "archetype": "outro-cta", "duration_sec": 1.5, "headline": "End", "caption": "Caption Override"},
        ],
    }
    fallback_out = tmp_path / "out-fallback"
    assert build_video(no_caption_manifest, fallback_out)["ok"] is True
    fallback_srt = (fallback_out / "subtitles.srt").read_text(encoding="utf-8")
    assert "1\n00:00:00,000 --> 00:00:02,500\nHeadline Only Cue" in fallback_srt
    assert "2\n00:00:02,500 --> 00:00:04,000\nCaption Override" in fallback_srt

    # Broken manifest rejected before emitting files
    broken_res = build_video(BROKEN_FIXTURE, tmp_path / "out-broken")
    assert broken_res["ok"] is False
    assert broken_res["files"] == []
    assert len(broken_res["errors"]) >= 2


def test_verify_video_checks_syntax_ffmpeg_and_iterations(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="max_iterations"):
        verify_video(CLEAN_FIXTURE, max_iterations=4)
    with pytest.raises(ValueError, match="max_iterations"):
        verify_video(CLEAN_FIXTURE, max_iterations=0)

    # Clean built outputs pass across engines, independent of ffmpeg installation
    hf_out = tmp_path / "hf"
    build_video(CLEAN_FIXTURE, hf_out, engine_override="hyperframes")
    with patch("brickai.studios.video_builder.shutil.which", return_value=None):
        res_no_ffmpeg = verify_video(hf_out, max_iterations=3, root=tmp_path)
        assert res_no_ffmpeg["ok"] is True
        assert res_no_ffmpeg["ffmpeg_available"] is False
        assert res_no_ffmpeg["defects"] == []

    manim_out = tmp_path / "manim"
    build_video(CLEAN_FIXTURE, manim_out, engine_override="manim")
    with patch("brickai.studios.video_builder.shutil.which", return_value="/usr/bin/ffmpeg"):
        res_with_ffmpeg = verify_video(manim_out, max_iterations=2, root=tmp_path)
        assert res_with_ffmpeg["ok"] is True
        assert res_with_ffmpeg["ffmpeg_available"] is True

    # Broken Manim Python syntax caught by ast.parse
    bad_py_dir = tmp_path / "bad-manim"
    bad_py_dir.mkdir()
    (bad_py_dir / "scene.py").write_text("from manim import *\nclass Broken(Scene):\n    def construct(self:\n", encoding="utf-8")
    bad_py_res = verify_video(bad_py_dir, root=tmp_path)
    assert bad_py_res["ok"] is False
    assert any(d["code"] == "PYTHON_SYNTAX" for d in bad_py_res["defects"])
    assert bad_py_res["remediation"]

    # Broken HTML syntax caught by HTML checker
    bad_html_dir = tmp_path / "bad-html"
    bad_html_dir.mkdir()
    (bad_html_dir / "index.html").write_text("<html><body><main><section></div></main></body></html>", encoding="utf-8")
    bad_html_res = verify_video(bad_html_dir, root=tmp_path)
    assert bad_html_res["ok"] is False
    assert any(d["code"] in {"HTML_SYNTAX", "HTML_STRUCTURE"} for d in bad_html_res["defects"])

    # Broken fixture fails verification with structured defects + remediation
    broken_res = verify_video(BROKEN_FIXTURE, max_iterations=1)
    assert broken_res["ok"] is False
    assert broken_res["defects"]
    assert broken_res["remediation"]


def test_workflow_video_studio_build(tmp_path: Path) -> None:
    loaded = load_workflow(WORKFLOW_PATH)
    validation = validate_workflow(loaded, root=ROOT)
    assert validation["ok"] is True, validation["errors"]
    assert "agents/video-director.md" in validation["resolved_reviewers"]
    assert "agents/design-critic.md" in validation["resolved_reviewers"]

    blocked = run_workflow(WORKFLOW_PATH, task_id="missing-video-task", dry_run=False, root=tmp_path)
    assert blocked["ok"] is False
    assert blocked["code"] == "SPEC_GATE_BLOCKED"

    save_checkpoint(
        "approved-video-task",
        {"spec_approved": True, "spec_summary": "Approved video storyboard"},
        root=tmp_path,
    )
    dry_res = run_workflow(WORKFLOW_PATH, task_id="approved-video-task", dry_run=True, root=tmp_path)
    assert dry_res["ok"] is True
    assert [s["id"] for s in dry_res["stages"]] == [
        "spec_gate",
        "manifest_authoring",
        "video_build",
        "video_verify",
        "parallel_review",
    ]

    (tmp_path / "video.manifest.json").write_text(CLEAN_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    live_res = run_workflow(WORKFLOW_PATH, task_id="approved-video-task", dry_run=False, root=tmp_path)
    assert live_res["ok"] is True


def test_discovery_detects_video_studio(tmp_path: Path) -> None:
    d_manifest = tmp_path / "ws_manifest"
    d_manifest.mkdir()
    (d_manifest / "video.manifest.json").write_text("{}", encoding="utf-8")
    assert "video-studio" in detect_project_stack(d_manifest)["recommended_packs"]

    d_mc = tmp_path / "ws_mc"
    d_mc.mkdir()
    (d_mc / "package.json").write_text(json.dumps({"dependencies": {"@motion-canvas/core": "^3.16.0"}}), encoding="utf-8")
    stack_mc = detect_project_stack(d_mc)
    assert "motion-canvas" in stack_mc["frameworks"]
    assert "video-studio" in stack_mc["recommended_packs"]

    d_hf = tmp_path / "ws_hf"
    d_hf.mkdir()
    (d_hf / "package.json").write_text(json.dumps({"dependencies": {"hyperframes": "^1.0.0"}}), encoding="utf-8")
    stack_hf = detect_project_stack(d_hf)
    assert "hyperframes" in stack_hf["frameworks"]
    assert "video-studio" in stack_hf["recommended_packs"]

    d_manim = tmp_path / "ws_manim"
    d_manim.mkdir()
    (d_manim / "pyproject.toml").write_text('[project]\ndependencies = ["manim>=0.18"]\n', encoding="utf-8")
    stack_manim = detect_project_stack(d_manim)
    assert "manim" in stack_manim["frameworks"]
    assert "video-studio" in stack_manim["recommended_packs"]


def test_cli_and_mcp_video_integration(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc_init = cli_main(
        [
            "video",
            "init",
            "--out-dir",
            "proj",
            "--title",
            "CLI Video Demo",
            "--engine",
            "manim",
            "--root",
            str(tmp_path),
            "--json",
        ]
    )
    assert rc_init == 0
    init_payload = json.loads(capsys.readouterr().out)
    assert init_payload["ok"] is True
    assert init_payload["engine"] == "manim"
    assert (tmp_path / "proj" / "video.manifest.json").is_file()

    rc_build = cli_main(
        [
            "video",
            "build",
            "--manifest",
            "proj/video.manifest.json",
            "--out-dir",
            "dist-manim",
            "--root",
            str(tmp_path),
            "--json",
        ]
    )
    assert rc_build == 0
    build_payload = json.loads(capsys.readouterr().out)
    assert build_payload["ok"] is True
    assert (tmp_path / "dist-manim" / "scene.py").is_file()

    rc_verify = cli_main(
        ["video", "verify", "--out-dir", "dist-manim", "--root", str(tmp_path), "--json"]
    )
    assert rc_verify == 0
    verify_payload = json.loads(capsys.readouterr().out)
    assert verify_payload["ok"] is True

    (tmp_path / "broken.manifest.json").write_text(BROKEN_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    rc_verify_bad = cli_main(
        ["video", "verify", "--manifest", "broken.manifest.json", "--root", str(tmp_path), "--json"]
    )
    assert rc_verify_bad == 1
    bad_payload = json.loads(capsys.readouterr().out)
    assert bad_payload["ok"] is False
    assert bad_payload["defects"]

    # Expose 27 tools including Staff-Grade Harness, Design Mode v3.2, and BDI devops tools
    list_resp = handle_request({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert list_resp is not None
    assert len(list_resp["result"]["tools"]) == 27
    assert len(TOOLS) == 27
    assert "brickai_build_video" in {tool["name"] for tool in list_resp["result"]["tools"]}

    # Dispatch brickai_build_video via tools/call
    mcp_resp = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "brickai_build_video",
                "arguments": {
                    "manifest_path": "proj/video.manifest.json",
                    "out_dir": "mcp-hf",
                    "engine": "hyperframes",
                    "verify": True,
                },
            },
        },
        root=tmp_path,
    )
    assert mcp_resp is not None
    assert mcp_resp["result"]["isError"] is False
    mcp_payload = json.loads(mcp_resp["result"]["content"][0]["text"])
    assert mcp_payload["ok"] is True
    assert mcp_payload["engine"] == "hyperframes"
    assert mcp_payload["verification"]["ok"] is True
    assert (tmp_path / "mcp-hf" / "index.html").is_file()

    with patch.dict(sys.modules, {"brickai.studios.video_builder": None}):
        missing_resp = handle_request(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "brickai_build_video", "arguments": {"manifest_path": "proj/video.manifest.json"}},
            },
            root=tmp_path,
        )
        assert missing_resp is not None
        assert missing_resp["result"]["isError"] is True
        missing_payload = json.loads(missing_resp["result"]["content"][0]["text"])
        assert missing_payload["code"] == "NOT_AVAILABLE"


def test_render_video_missing_binaries_and_mocked_success(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest_dir = tmp_path / "proj"
    manifest_dir.mkdir()
    manifest_path = manifest_dir / "video.manifest.json"
    manifest_path.write_text(CLEAN_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")

    # 1. Hyperframes manifest builds into sibling dist/ and fails honestly when ffmpeg is missing
    with patch("brickai.studios.video_builder.shutil.which", return_value=None):
        hf_missing = render_video(manifest_path, root=tmp_path)
    assert hf_missing["ok"] is False
    assert hf_missing["code"] == "MISSING_BINARY"
    assert hf_missing["missing_binary"] == "ffmpeg"
    assert "ffmpeg" in hf_missing["remediation"].lower()
    assert hf_missing["planned_command"] == ["bash", str(manifest_dir / "dist" / "render.sh")]
    assert (manifest_dir / "dist" / "render.sh").is_file()

    # 2. Manim built dir containing scene.py checks manim + ffmpeg
    manim_dir = tmp_path / "manim-built"
    build_video(manifest_path, manim_dir, engine_override="manim", root=tmp_path)
    with patch(
        "brickai.studios.video_builder.shutil.which",
        side_effect=lambda name: "/usr/bin/manim" if name == "manim" else None,
    ):
        manim_missing_ffmpeg = render_video(manim_dir, root=tmp_path)
    assert manim_missing_ffmpeg["ok"] is False
    assert manim_missing_ffmpeg["code"] == "MISSING_BINARY"
    assert manim_missing_ffmpeg["missing_binary"] == "ffmpeg"
    assert manim_missing_ffmpeg["planned_command"]

    # Manim dir with scene.py only (no render.sh) plans direct manim render command
    scene_only_dir = tmp_path / "manim-scene-only"
    scene_only_dir.mkdir()
    (scene_only_dir / "scene.py").write_text("from manim import *\n", encoding="utf-8")
    with patch("brickai.studios.video_builder.shutil.which", return_value=None):
        scene_only_missing = render_video(scene_only_dir, root=tmp_path)
    assert scene_only_missing["ok"] is False
    assert scene_only_missing["code"] == "MISSING_BINARY"
    assert scene_only_missing["missing_binary"] == "manim"
    assert scene_only_missing["planned_command"][0] == "manim"

    # 3. Motion Canvas built dir containing package.json checks npx
    mc_dir = tmp_path / "mc-built"
    build_video(manifest_path, mc_dir, engine_override="motion-canvas", root=tmp_path)
    with patch("brickai.studios.video_builder.shutil.which", return_value=None):
        mc_missing = render_video(mc_dir, root=tmp_path)
    assert mc_missing["ok"] is False
    assert mc_missing["code"] == "MISSING_BINARY"
    assert mc_missing["missing_binary"] == "npx"
    assert mc_missing["planned_command"] == ["npx", "vite", "build"]

    # 4. Mocked subprocess.run success + failure + CLI `video render`
    with (
        patch("brickai.studios.video_builder.shutil.which", return_value="/usr/bin/tool"),
        patch("brickai.studios.video_builder.subprocess.run") as mock_run,
    ):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["bash", "render.sh"],
            returncode=0,
            stdout="Rendered output.mp4\n",
            stderr="",
        )
        ok_res = render_video(manifest_dir / "dist", root=tmp_path)
        assert ok_res["ok"] is True
        assert ok_res["returncode"] == 0
        assert ok_res["output_path"] == str(manifest_dir / "dist" / "output.mp4")
        assert ok_res["stdout"] == "Rendered output.mp4\n"
        assert ok_res["stderr"] == ""
        call_kwargs = mock_run.call_args.kwargs
        assert call_kwargs["check"] is False
        assert call_kwargs["capture_output"] is True
        assert call_kwargs["text"] is True

        # Non-zero exit code returns ok=False
        mock_run.return_value = subprocess.CompletedProcess(
            args=["bash", "render.sh"],
            returncode=2,
            stdout="",
            stderr="render boom",
        )
        fail_res = render_video(manifest_dir / "dist", root=tmp_path)
        assert fail_res["ok"] is False
        assert fail_res["returncode"] == 2
        assert fail_res["output_path"] is None
        assert fail_res["stderr"] == "render boom"

        # CLI `video render` success
        mock_run.return_value = subprocess.CompletedProcess(
            args=["bash", "render.sh"],
            returncode=0,
            stdout="cli ok",
            stderr="",
        )
        rc_cli = cli_main(
            ["video", "render", "--manifest", "proj/video.manifest.json", "--out-dir", "cli-dist", "--root", str(tmp_path), "--json"]
        )
        assert rc_cli == 0
        cli_payload = json.loads(capsys.readouterr().out)
        assert cli_payload["ok"] is True
        assert cli_payload["output_path"] == str(tmp_path / "cli-dist" / "output.mp4")


def _inspect_wav_duration(wav_path: Path) -> float:
    with wave.open(str(wav_path), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2
        assert wf.getframerate() > 0
        return wf.getnframes() / float(wf.getframerate())


def _write_test_wav(wav_path: Path, duration_sec: float, sample_rate: int = 8000) -> None:
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    nframes = max(1, int(round(duration_sec * sample_rate)))
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * nframes)


def test_synthesize_voiceover_mock_durations_and_auto_sync(tmp_path: Path) -> None:
    manifest = {
        "schema_version": "2.1",
        "title": "Voiceover Sync Demo",
        "engine": "hyperframes",
        "resolution": "1920x1080",
        "fps": 30,
        "theme": {"bg": "#090d16", "fg": "#f8fafc", "accent": "#38bdf8", "font": "Inter"},
        "audio": {"voiceover": None, "music": "audio/bg.mp3", "volume": 0.25},
        "scenes": [
            {
                "id": "intro",
                "archetype": "title-card",
                "duration_sec": 3.0,
                "headline": "Voiceover Sync Demo",
                "caption": "Opening narration clip.",
            },
            {
                "id": "snap",
                "archetype": "metric-reveal",
                "duration_sec": 4.0,
                "headline": "Short Clip Clamp",
                "caption": "Fast beat.",
            },
            {
                "id": "outro",
                "archetype": "outro-cta",
                "duration_sec": 3.0,
                "headline": "Ship Clean Video",
                "caption": "Closing narration line.",
            },
        ],
    }

    with pytest.raises(ValueError):
        synthesize_voiceover(manifest, "../escape", mock_durations={"intro": 2.0}, root=tmp_path)

    broken_copy = tmp_path / "broken.manifest.json"
    broken_copy.write_text(BROKEN_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")
    broken_res = synthesize_voiceover(
        broken_copy, tmp_path / "broken-vo", mock_durations={"s1": 2.0}, root=tmp_path
    )
    assert broken_res["ok"] is False
    assert broken_res["code"] == "INVALID_MANIFEST"

    vo_out = tmp_path / "vo-synced"
    mock_durs = {"intro": 2.1, "snap": 0.7, "outro": 4.25}
    res = synthesize_voiceover(
        manifest,
        vo_out,
        auto_sync=True,
        mock_durations=mock_durs,
        root=tmp_path,
    )
    assert res["ok"] is True
    assert res["provider"] == "mock"
    assert res["auto_sync"] is True
    # Expected synced durations: max(1.5, round(dur + 0.4, 2))
    # intro: 2.5, snap: max(1.5, 1.1) -> 1.5, outro: 4.65 => total 8.65
    assert res["total_duration_sec"] == pytest.approx(8.65, abs=0.001)
    assert [s["duration_sec"] for s in res["synced_scenes"]] == [2.5, 1.5, 4.65]

    for sid, expected_audio_dur in mock_durs.items():
        wav_file = vo_out / "audio" / f"{sid}.wav"
        assert wav_file.is_file()
        assert str(wav_file) in res["files"]
        assert _inspect_wav_duration(wav_file) == pytest.approx(expected_audio_dur, abs=0.01)

    # Verify combined voiceover track, updated manifest, subtitles.srt, and storyboard.html
    rebuilt_manifest = json.loads((vo_out / "video.manifest.json").read_text(encoding="utf-8"))
    assert [s["duration_sec"] for s in rebuilt_manifest["scenes"]] == [2.5, 1.5, 4.65]
    assert rebuilt_manifest["audio"]["voiceover"] == "audio/voiceover.wav"
    assert rebuilt_manifest["audio"]["music"] == "audio/bg.mp3"
    assert rebuilt_manifest["audio"]["volume"] == 0.25
    assert _inspect_wav_duration(vo_out / "audio" / "voiceover.wav") == pytest.approx(8.65, abs=0.02)

    srt_text = (vo_out / "subtitles.srt").read_text(encoding="utf-8")
    assert "1\n00:00:00,000 --> 00:00:02,500\nOpening narration clip." in srt_text
    assert "2\n00:00:02,500 --> 00:00:04,000\nFast beat." in srt_text
    assert "3\n00:00:04,000 --> 00:00:08,650\nClosing narration line." in srt_text

    storyboard = (vo_out / "storyboard.html").read_text(encoding="utf-8")
    assert "Total: 8.65s" in storyboard
    assert "00:00:04,000 &rarr; 00:00:08,650" in storyboard
    assert "2.5s" in storyboard
    assert "4.65s" in storyboard
    assert verify_video(vo_out, root=tmp_path)["ok"] is True

    # auto_sync=False preserves original manifest durations while still generating real WAVs
    nosync_out = tmp_path / "vo-nosync"
    nosync_res = synthesize_voiceover(
        manifest,
        nosync_out,
        auto_sync=False,
        mock_durations=mock_durs,
        root=tmp_path,
    )
    assert nosync_res["ok"] is True
    assert nosync_res["auto_sync"] is False
    assert nosync_res["total_duration_sec"] == pytest.approx(10.0, abs=0.001)
    assert [s["duration_sec"] for s in nosync_res["synced_scenes"]] == [3.0, 4.0, 3.0]
    nosync_srt = (nosync_out / "subtitles.srt").read_text(encoding="utf-8")
    assert "1\n00:00:00,000 --> 00:00:03,000\nOpening narration clip." in nosync_srt


def test_synthesize_voiceover_missing_binary_and_backend_selection(tmp_path: Path) -> None:
    manifest_file = tmp_path / "proj" / "video.manifest.json"
    manifest_file.parent.mkdir(parents=True)
    manifest_file.write_text(CLEAN_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")

    # 1. All backends mocked absent -> MISSING_BINARY without creating fake audio files
    out_missing = tmp_path / "missing-vo"
    with patch("brickai.studios.video_builder.shutil.which", return_value=None):
        res_missing = synthesize_voiceover(manifest_file, out_missing, root=tmp_path)
    assert res_missing["ok"] is False
    assert res_missing["code"] == "MISSING_BINARY"
    assert (
        res_missing["remediation"]
        == "Install piper-tts, kokoro, or espeak-ng (or use macOS say) to synthesize local voiceover."
    )
    assert len(res_missing["scenes"]) == 7
    assert not (out_missing / "audio").exists()

    # 2. Requesting specific absent provider fails even if another backend is installed
    with patch(
        "brickai.studios.video_builder.shutil.which",
        side_effect=lambda name: "/usr/bin/say" if name == "say" else None,
    ):
        res_piper_missing = synthesize_voiceover(
            manifest_file, out_missing, provider="piper", root=tmp_path
        )
    assert res_piper_missing["ok"] is False
    assert res_piper_missing["code"] == "MISSING_BINARY"
    assert res_piper_missing["missing_binary"] == "piper"

    # 3. Backend preference order + mocked subprocess writing real WAVs
    def _fake_tts_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        out_idx = cmd.index("-o") + 1
        _write_test_wav(Path(cmd[out_idx]), 1.8)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    with (
        patch(
            "brickai.studios.video_builder.shutil.which",
            side_effect=lambda name: f"/usr/bin/{name}" if name in {"say", "espeak-ng"} else None,
        ),
        patch("brickai.studios.video_builder.subprocess.run", side_effect=_fake_tts_run) as mock_run,
    ):
        res_say = synthesize_voiceover(manifest_file, tmp_path / "say-vo", root=tmp_path)
    assert res_say["ok"] is True
    assert res_say["provider"] == "say"
    assert mock_run.call_count == 7
    assert all(s["duration_sec"] == 2.2 for s in res_say["synced_scenes"])


def test_cli_video_voiceover_integration(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc_init = cli_main(
        ["video", "init", "--out-dir", "cli-vo", "--title", "CLI Voiceover", "--root", str(tmp_path), "--json"]
    )
    assert rc_init == 0
    capsys.readouterr()

    # 1. Missing binary via CLI returns exit code 1 with MISSING_BINARY payload
    with patch("brickai.studios.video_builder.shutil.which", return_value=None):
        rc_missing = cli_main(
            [
                "video",
                "voiceover",
                "--manifest",
                "cli-vo/video.manifest.json",
                "--out-dir",
                "cli-vo-missing",
                "--root",
                str(tmp_path),
                "--json",
            ]
        )
    assert rc_missing == 1
    missing_payload = json.loads(capsys.readouterr().out)
    assert missing_payload["ok"] is False
    assert missing_payload["code"] == "MISSING_BINARY"

    # 2. Mocked espeak-ng via CLI with auto-sync (default) and --no-sync
    def _fake_espeak_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        out_idx = cmd.index("-w") + 1
        _write_test_wav(Path(cmd[out_idx]), 2.6)
        return subprocess.CompletedProcess(args=cmd, returncode=0, stdout="", stderr="")

    with (
        patch(
            "brickai.studios.video_builder.shutil.which",
            side_effect=lambda name: "/usr/bin/espeak-ng" if name == "espeak-ng" else None,
        ),
        patch("brickai.studios.video_builder.subprocess.run", side_effect=_fake_espeak_run),
    ):
        rc_sync = cli_main(
            [
                "video",
                "voiceover",
                "--manifest",
                "cli-vo/video.manifest.json",
                "--out-dir",
                "cli-vo-dist",
                "--provider",
                "espeak-ng",
                "--root",
                str(tmp_path),
                "--json",
            ]
        )
        assert rc_sync == 0
        sync_payload = json.loads(capsys.readouterr().out)
        assert sync_payload["ok"] is True
        assert sync_payload["provider"] == "espeak-ng"
        assert sync_payload["auto_sync"] is True
        # 4 starter scenes, each 2.6s audio -> 3.0s duration_sec => 12.0s total
        assert sync_payload["total_duration_sec"] == pytest.approx(12.0, abs=0.001)
        assert (tmp_path / "cli-vo-dist" / "audio" / "intro.wav").is_file()
        assert (tmp_path / "cli-vo-dist" / "subtitles.srt").is_file()
        assert (tmp_path / "cli-vo-dist" / "storyboard.html").is_file()
        assert (tmp_path / "cli-vo-dist" / "video.manifest.json").is_file()

        rc_nosync = cli_main(
            [
                "video",
                "voiceover",
                "--manifest",
                "cli-vo/video.manifest.json",
                "--out-dir",
                "cli-vo-nosync",
                "--provider",
                "espeak-ng",
                "--no-sync",
                "--root",
                str(tmp_path),
                "--json",
            ]
        )
        assert rc_nosync == 0
        nosync_payload = json.loads(capsys.readouterr().out)
        assert nosync_payload["ok"] is True
        assert nosync_payload["auto_sync"] is False
        # Starter manifest original durations: 3 + 5 + 4 + 3 = 15.0s
        assert nosync_payload["total_duration_sec"] == pytest.approx(15.0, abs=0.001)


def test_video_studio_escape_hatches_custom_scenes_and_css(tmp_path: Path) -> None:
    manifest = {
        "schema_version": "2.1",
        "title": "Custom Video Slots",
        "engine": "hyperframes",
        "resolution": "1920x1080",
        "fps": 30,
        "custom_css": ".custom-stage-card { border: 2px solid var(--accent); padding: 24px; }",
        "theme": {"bg": "#090d16", "fg": "#f8fafc", "accent": "#38bdf8", "font": "Inter"},
        "scenes": [
            {
                "id": "intro",
                "archetype": "title-card",
                "duration_sec": 2.0,
                "headline": "Intro Scene",
                "caption": "Opening beat.",
            },
            {
                "id": "custom-jsx",
                "archetype": "custom",
                "duration_sec": 3.0,
                "headline": "Custom Slot",
                "caption": "Custom JSX and HTML.",
                "custom_html": '<div class="custom-stage-card"><h3>Custom HTML Scene</h3></div>',
                "custom_tsx": '<Rect fill={THEME.accent} width={480} height={180}><Txt text="Custom JSX" /></Rect>',
                "custom_python": 'ring = Circle(radius=1.5, color=accent_color)\nself.play(Create(ring))\nself.wait(1.0)',
            },
            {
                "id": "custom-imperative",
                "archetype": "custom",
                "duration_sec": 2.5,
                "custom_tsx": 'const box = createRef<Rect>();\nview.add(<Rect ref={box} width={300} height={120} />);\nyield* waitFor(scene.duration_sec);',
                "custom_python": 'dot = Dot(color=fg_color)\nself.play(FadeIn(dot))\nself.wait(scene["duration_sec"])',
            },
        ],
    }

    val = validate_video_manifest(manifest)
    assert val["ok"] is True, val["errors"]
    assert val["total_duration_sec"] == pytest.approx(7.5)

    assert validate_video_manifest(dict(manifest, custom_css=42))["ok"] is False

    # 1. Hyperframes
    hf_out = tmp_path / "custom-hf"
    hf_res = build_video(manifest, hf_out, engine_override="hyperframes", root=tmp_path)
    assert hf_res["ok"] is True
    hf_html = (hf_out / "index.html").read_text(encoding="utf-8")
    hf_css = (hf_out / "styles.css").read_text(encoding="utf-8")
    assert '<div class="custom-stage-card"><h3>Custom HTML Scene</h3></div>' in hf_html
    assert ".custom-stage-card { border: 2px solid var(--accent); padding: 24px; }" in hf_css
    assert verify_video(hf_out, root=tmp_path)["ok"] is True

    # 2. Motion Canvas
    mc_out = tmp_path / "custom-mc"
    mc_res = build_video(manifest, mc_out, engine_override="motion-canvas", root=tmp_path)
    assert mc_res["ok"] is True
    mc_tsx = (mc_out / "src" / "scenes" / "main.tsx").read_text(encoding="utf-8")
    assert "CUSTOM_CSS" in mc_tsx
    assert ".custom-stage-card" in mc_tsx
    assert "CUSTOM_SCENE_JSX" in mc_tsx
    assert '<Rect fill={THEME.accent} width={480} height={180}><Txt text="Custom JSX" /></Rect>' in mc_tsx
    assert "const box = createRef<Rect>();" in mc_tsx
    assert verify_video(mc_out, root=tmp_path)["ok"] is True

    # 3. Manim
    manim_out = tmp_path / "custom-manim"
    manim_res = build_video(manifest, manim_out, engine_override="manim", root=tmp_path)
    assert manim_res["ok"] is True
    scene_py = (manim_out / "scene.py").read_text(encoding="utf-8")
    ast.parse(scene_py)
    assert "CUSTOM_CSS" in scene_py
    assert "ring = Circle(radius=1.5, color=accent_color)" in scene_py
    assert "dot = Dot(color=fg_color)" in scene_py
    assert verify_video(manim_out, root=tmp_path)["ok"] is True

    srt_text = (hf_out / "subtitles.srt").read_text(encoding="utf-8")
    assert "custom-imperative" in srt_text
    sb_html = (hf_out / "storyboard.html").read_text(encoding="utf-8")
    assert "Custom slot:" in sb_html


def test_render_video_hyperframes_ffmpeg_direct_fallback_mocked(tmp_path: Path) -> None:
    proj_dir = tmp_path / "hf-proj"
    proj_dir.mkdir()
    manifest_path = proj_dir / "video.manifest.json"
    manifest_path.write_text(CLEAN_FIXTURE.read_text(encoding="utf-8"), encoding="utf-8")

    # 1. Manifest input without hyperframes CLI, with ffmpeg installed and no audio file on disk
    with (
        patch(
            "brickai.studios.video_builder.shutil.which",
            side_effect=lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None,
        ),
        patch("brickai.studios.video_builder.subprocess.run") as mock_run,
    ):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["/usr/bin/ffmpeg"],
            returncode=0,
            stdout="",
            stderr="",
        )
        res = render_video(manifest_path, root=tmp_path)

    assert res["ok"] is True
    assert res["engine"] == "hyperframes"
    assert res["backend"] == "ffmpeg-direct"
    assert res["output_path"] == str(proj_dir / "dist" / "output.mp4")
    assert res["total_duration_sec"] == 27.0
    assert res["audio_muxed"] is False
    cmd = res["planned_command"]
    assert cmd[0] == "/usr/bin/ffmpeg"
    assert "-f" in cmd and "lavfi" in cmd
    assert any(arg.startswith("color=c=#090d16:s=1920x1080:d=") for arg in cmd)
    assert "-t" in cmd and cmd[cmd.index("-t") + 1] == "27.0"

    # 2. Pre-built Hyperframes directory with audio/voiceover.wav muxes the WAV track
    built_dir = tmp_path / "hf-built-vo"
    build_video(manifest_path, built_dir, engine_override="hyperframes", root=tmp_path)
    vo_wav = built_dir / "audio" / "voiceover.wav"
    _write_test_wav(vo_wav, 27.0)

    with (
        patch(
            "brickai.studios.video_builder.shutil.which",
            side_effect=lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None,
        ),
        patch("brickai.studios.video_builder.subprocess.run") as mock_run,
    ):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["/usr/bin/ffmpeg"],
            returncode=0,
            stdout="",
            stderr="",
        )
        vo_res = render_video(built_dir, root=tmp_path)

    assert vo_res["ok"] is True
    assert vo_res["backend"] == "ffmpeg-direct"
    assert vo_res["audio_muxed"] is True
    assert vo_res["total_duration_sec"] == 27.0
    assert vo_res["output_path"] == str(built_dir / "output.mp4")
    assert str(vo_wav.resolve()) in vo_res["planned_command"]
    assert "-c:a" in vo_res["planned_command"] and "aac" in vo_res["planned_command"]

    # 3. Non-zero ffmpeg exit code reports RENDER_FAILED with backend preserved
    with (
        patch(
            "brickai.studios.video_builder.shutil.which",
            side_effect=lambda name: "/usr/bin/ffmpeg" if name == "ffmpeg" else None,
        ),
        patch("brickai.studios.video_builder.subprocess.run") as mock_run,
    ):
        mock_run.return_value = subprocess.CompletedProcess(
            args=["/usr/bin/ffmpeg"],
            returncode=1,
            stdout="",
            stderr="ffmpeg failed",
        )
        fail_res = render_video(built_dir, root=tmp_path)

    assert fail_res["ok"] is False
    assert fail_res["backend"] == "ffmpeg-direct"
    assert fail_res["code"] == "RENDER_FAILED"
    assert fail_res["output_path"] is None


def test_render_video_hyperframes_ffmpeg_direct_real_ffmpeg(tmp_path: Path) -> None:
    real_ffmpeg = shutil.which("ffmpeg")
    if real_ffmpeg is None:
        pytest.skip("ffmpeg binary not installed on PATH")

    manifest = {
        "schema_version": "2.1",
        "title": "Real FFmpeg Slideshow",
        "engine": "hyperframes",
        "resolution": "1280x720",
        "fps": 24,
        "theme": {"bg": "#090d16", "fg": "#f8fafc", "accent": "#38bdf8", "font": "Inter"},
        "scenes": [
            {
                "id": "intro",
                "archetype": "title-card",
                "duration_sec": 1.0,
                "headline": "Intro",
                "caption": "Opening beat.",
            },
            {
                "id": "outro",
                "archetype": "outro-cta",
                "duration_sec": 1.0,
                "headline": "Outro",
                "caption": "Closing beat.",
            },
        ],
    }

    vo_dir = tmp_path / "real-vo"
    vo_res = synthesize_voiceover(
        manifest,
        vo_dir,
        auto_sync=True,
        mock_durations={"intro": 1.0, "outro": 1.0},
        root=tmp_path,
    )
    assert vo_res["ok"] is True

    with patch(
        "brickai.studios.video_builder.shutil.which",
        side_effect=lambda name: real_ffmpeg if name == "ffmpeg" else None,
    ):
        render_res = render_video(vo_dir, root=tmp_path)

    assert render_res["ok"] is True, render_res
    assert render_res["backend"] == "ffmpeg-direct"
    assert render_res["audio_muxed"] is True
    assert render_res["total_duration_sec"] == pytest.approx(3.0, abs=0.01)
    out_mp4 = Path(render_res["output_path"])
    assert out_mp4.is_file()
    assert out_mp4.stat().st_size > 1000

    real_ffprobe = shutil.which("ffprobe")
    if real_ffprobe is not None:
        probe = subprocess.run(
            [
                real_ffprobe,
                "-v",
                "error",
                "-show_entries",
                "format=duration:stream=codec_type,width,height",
                "-of",
                "json",
                str(out_mp4),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        info = json.loads(probe.stdout)
        stream_types = {s["codec_type"] for s in info["streams"]}
        assert stream_types == {"video", "audio"}
        assert float(info["format"]["duration"]) == pytest.approx(3.0, abs=0.15)
