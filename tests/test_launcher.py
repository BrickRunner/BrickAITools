"""Tests for brickai.core.launcher end-to-end project launcher."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import pytest

from brickai.core.launcher import APP_STARTER_TEMPLATE, launch_project
from brickai.core.policy_guard import PolicyViolation
from brickai.studios.deck_builder import verify_deck
from brickai.studios.video_builder import verify_video
from brickai.studios.web_auditor import verify_web_ui


SAMPLE_BRIEF_MD = """# LedgerPulse

Real-time multi-currency treasury and invoice reconciliation for distributed finance teams.

## Key Capabilities
- **Instant Ledger Sync**: Reconcile Stripe, Wise, and bank feeds in under 200 milliseconds.
- **Policy Guardrails**: Enforce role-based approvals and immutable audit logs on every payout.
- **Multi-Currency FX Engine**: Deterministic precision rounding across 38 settlement currencies.
- **Audit Packet Export**: Generate signed CSV, JSON, and OpenXML reports in one click.
"""


def test_launch_project_dry_run_inline_text_creates_no_files(tmp_path: Path) -> None:
    target = tmp_path / "dry-launch"
    brief = (
        "SignalDock — Edge observability/CLI platform for robotics fleets.\n"
        "- Live telemetry streaming across intermittent links\n"
        "- Deterministic incident replay timelines\n"
        "- Zero-config anomaly threshold alerts\n"
    )

    result = launch_project(brief, target, dry_run=True, root=tmp_path)

    assert result["ok"] is True
    assert result["status"] == "dry_run"
    assert result["dry_run"] is True
    assert result["project_name"] == "SignalDock"
    assert result["slug"] == "signaldock"
    assert result["out_dir"] == str(target.resolve())
    assert not target.exists()
    assert not Path(result["report_path"]).exists()

    summary = result["brief_summary"]
    assert summary["backend"] == "inline-text"
    assert 3 <= len(summary["features"]) <= 5
    assert "robotics" in summary["tagline"].lower()

    for key in ("app", "web", "deck", "video"):
        entry = result["deliverables"][key]
        assert entry["ok"] is True
        assert entry["status"] == "planned"
        assert entry["written_files"] == []
        assert len(entry["planned_files"]) >= 3

    assert "Launch Report — SignalDock" in str(result["report_markdown"])


def test_launch_project_real_run_from_markdown_brief(tmp_path: Path) -> None:
    brief_file = tmp_path / "brief.md"
    brief_file.write_text(SAMPLE_BRIEF_MD, encoding="utf-8")
    out_dir = tmp_path / "ledgerpulse-launch"

    result = launch_project(str(brief_file), out_dir, root=tmp_path)

    assert result["ok"] is True
    assert result["status"] == "launched"
    assert result["dry_run"] is False
    assert result["project_name"] == "LedgerPulse"
    assert result["slug"] == "ledgerpulse"

    summary = result["brief_summary"]
    assert summary["backend"] == "stdlib-text"
    assert 3 <= len(summary["features"]) <= 5
    assert "treasury" in summary["tagline"].lower()

    # Step 7: LAUNCH_REPORT.md
    report_path = Path(result["report_path"])
    assert report_path == (out_dir / "LAUNCH_REPORT.md").resolve()
    assert report_path.is_file()
    report_text = report_path.read_text(encoding="utf-8")
    assert "LedgerPulse" in report_text
    assert "`app/`" in report_text
    assert "`web/`" in report_text
    assert "`deck/`" in report_text
    assert "`video/`" in report_text

    # Step 3: App starter
    app_dir = out_dir / "app"
    assert result["deliverables"]["app"]["template"] == APP_STARTER_TEMPLATE
    assert (app_dir / "app.py").is_file()
    assert (app_dir / "pyproject.toml").is_file()
    assert (app_dir / "tests" / "test_smoke.py").is_file()
    assert (app_dir / "AGENTS.md").is_file()
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"],
        cwd=str(app_dir),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr

    # Step 4: Web Studio + strict anti-AI-slop audit
    web_dir = out_dir / "web"
    assert (web_dir / "site.manifest.json").is_file()
    assert (web_dir / "index.html").is_file()
    assert (web_dir / "styles.css").is_file()
    assert (web_dir / "app.js").is_file()
    assert (web_dir / "SiteApp.tsx").is_file()
    assert result["deliverables"]["web"]["ai_slop_defects"] == 0
    web_audit = verify_web_ui(
        web_dir,
        out_dir=tmp_path / "web-audit",
        root=tmp_path,
        strict_design=True,
    )
    assert web_audit["ok"] is True, web_audit
    assert web_audit["defects"] == []

    # Step 5: Deck Studio (HTML player + OpenXML PPTX)
    deck_dir = out_dir / "deck"
    assert (deck_dir / "deck.manifest.json").is_file()
    assert (deck_dir / "index.html").is_file()
    assert (deck_dir / "export_pptx.mjs").is_file()
    deck_html = (deck_dir / "index.html").read_text(encoding="utf-8")
    assert "deck-player" in deck_html
    deck_verify = verify_deck(deck_dir, root=tmp_path)
    assert deck_verify["ok"] is True, deck_verify
    assert deck_verify["errors"] == []
    assert deck_verify["warnings"] == []
    pptx_path = Path(str(result["deliverables"]["deck"]["pptx_path"]))
    assert pptx_path.is_file()
    assert zipfile.is_zipfile(pptx_path)

    # Step 6: Video Studio (manifest + HTML preview + SRT + storyboard)
    video_dir = out_dir / "video"
    assert (video_dir / "video.manifest.json").is_file()
    assert (video_dir / "index.html").is_file()
    assert (video_dir / "styles.css").is_file()
    assert (video_dir / "render.sh").is_file()
    assert (video_dir / "subtitles.srt").is_file()
    assert (video_dir / "storyboard.html").is_file()
    assert "-->" in (video_dir / "subtitles.srt").read_text(encoding="utf-8")
    video_verify = verify_video(video_dir, root=tmp_path)
    assert video_verify["ok"] is True, video_verify
    assert video_verify["errors"] == []
    assert video_verify["warnings"] == []


def test_launch_project_plain_text_redacts_secrets_and_falls_back_without_binaries(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Simulate an environment with no ffmpeg/hyperframes/node binaries available.
    monkeypatch.setattr(shutil, "which", lambda _binary: None)

    fake_secret = "sk-proj-" + "1234567890abcdef123456"
    brief = (
        f"Build an obsidian dark mode telemetry control plane (never expose {fake_secret}) "
        "for distributed API/CLI teams."
    )
    out_dir = tmp_path / "obsidian-launch"

    result = launch_project(brief, out_dir, name="Aether Telemetry", root=tmp_path)

    assert result["ok"] is True
    assert result["project_name"] == "Aether Telemetry"
    assert result["deliverables"]["web"]["design_preset"] == "spatial-3d-dark"
    assert result["deliverables"]["deck"]["pptx_backend"] == "python-stdlib-openxml"
    assert result["deliverables"]["video"]["render_mode"] == "html-preview"
    assert result["deliverables"]["video"]["ffmpeg_available"] is False

    site_manifest = json.loads((out_dir / "web" / "site.manifest.json").read_text(encoding="utf-8"))
    assert site_manifest["design_preset"] == "spatial-3d-dark"
    report_text = Path(result["report_path"]).read_text(encoding="utf-8")
    assert fake_secret not in report_text
    assert fake_secret not in json.dumps(result)


def test_launch_project_rejects_invalid_inputs_and_escapes(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="non-empty"):
        launch_project("   ", tmp_path / "out", root=tmp_path)

    with pytest.raises(ValueError, match="outside workspace root"):
        launch_project("Valid brief", "../escape-out", root=tmp_path)

    with pytest.raises(PolicyViolation, match="DISALLOWED_URL_SCHEME"):
        launch_project("ftp://example.com/brief.md", tmp_path / "out", root=tmp_path)

    with pytest.raises(ValueError, match="outside workspace root"):
        launch_project("../outside-brief.md", tmp_path / "out", root=tmp_path)

    real_dir = tmp_path / "real"
    real_dir.mkdir()
    sym_out = tmp_path / "sym-out"
    sym_out.symlink_to(real_dir, target_is_directory=True)
    with pytest.raises(ValueError, match="symlinked directory"):
        launch_project("Valid brief", sym_out, root=tmp_path)


def test_launch_project_with_path_object_and_no_explicit_root(tmp_path: Path) -> None:
    brief_path = tmp_path / "product_brief.md"
    brief_path.write_text(
        "# PulseBoard\n\nMinimal release telemetry for solo developers.\n- Fast setup\n- Clean UI\n- Export ready\n",
        encoding="utf-8",
    )
    out_dir = tmp_path / "pulse-out"

    result = launch_project(brief_path, out_dir, dry_run=True)

    assert result["ok"] is True
    assert result["project_name"] == "PulseBoard"
    assert result["brief_summary"]["backend"] == "stdlib-text"
    assert not out_dir.exists()
