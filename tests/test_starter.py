"""Tests for brickai.core.starter, examples/, packages/vscode-brickai/, and release workflow."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from brickai.core.starter import (
    STARTER_TEMPLATES,
    TEMPLATE_PROFILES,
    create_project,
)
from brickai.studios.deck_builder import build_deck, validate_deck_manifest
from brickai.studios.video_builder import build_video, validate_video_manifest
from brickai.studios.web_auditor import detect_ai_slop
from brickai.studios.web_builder import build_site, validate_site_manifest

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_TEMPLATE_FILES = {
    "saas-fullstack": {"README.md", ".gitignore", "pyproject.toml", "app.py", "tests/test_smoke.py"},
    "creative-landing": {"README.md", ".gitignore", "site.manifest.json"},
    "deck-keynote": {"README.md", ".gitignore", "deck.manifest.json"},
    "video-explainer": {"README.md", ".gitignore", "video.manifest.json"},
    "ai-rag-app": {"README.md", ".gitignore", "pyproject.toml", "app.py", "tests/test_smoke.py"},
}


def test_starter_templates_and_profiles() -> None:
    assert STARTER_TEMPLATES == (
        "saas-fullstack",
        "creative-landing",
        "deck-keynote",
        "video-explainer",
        "ai-rag-app",
    )
    assert TEMPLATE_PROFILES == {
        "saas-fullstack": "fullstack",
        "creative-landing": "creative",
        "deck-keynote": "creative",
        "video-explainer": "creative",
        "ai-rag-app": "ai-app",
    }


def test_create_project_rejects_invalid_inputs_and_escapes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with pytest.raises(ValueError, match="Unknown starter template"):
        create_project("unknown-template", tmp_path / "demo", root=tmp_path)

    with pytest.raises(ValueError, match="outside workspace root"):
        create_project("creative-landing", "../outside", root=tmp_path)

    real_dir = tmp_path / "real"
    real_dir.mkdir()
    symlink_target = tmp_path / "link-target"
    symlink_target.symlink_to(real_dir, target_is_directory=True)
    with pytest.raises(ValueError, match="symlinked directory"):
        create_project("creative-landing", symlink_target, root=tmp_path)

    abs_res = create_project(
        "creative-landing",
        tmp_path / "abs-landing",
        name="Absolute Landing",
        dry_run=True,
        root=None,
    )
    assert abs_res["ok"] is True
    assert abs_res["dry_run"] is True
    assert not (tmp_path / "abs-landing").exists()

    monkeypatch.chdir(tmp_path)
    rel_res = create_project(
        "deck-keynote",
        "rel-deck",
        dry_run=False,
        root=None,
    )
    assert rel_res["ok"] is True
    assert Path(rel_res["target"]) == (tmp_path / "rel-deck").resolve()
    assert (tmp_path / "rel-deck" / "deck.manifest.json").is_file()


@pytest.mark.parametrize("template", STARTER_TEMPLATES)
def test_create_project_dry_run_all_templates(template: str, tmp_path: Path) -> None:
    target = tmp_path / f"dry-{template}"
    res = create_project(
        template,
        target,
        name=f"Demo {template}",
        dry_run=True,
        root=tmp_path,
    )
    assert res["ok"] is True
    assert res["template"] == template
    assert res["profile"] == TEMPLATE_PROFILES[template]
    assert res["dry_run"] is True
    assert res["written_files"] == []
    assert res["init_host"] is None
    assert not target.exists()
    assert set(res["files"]) == EXPECTED_TEMPLATE_FILES[template]

    rendered = res["rendered"]
    if template == "creative-landing":
        val = validate_site_manifest(json.loads(rendered["site.manifest.json"]))
        assert val["ok"] is True, val
        assert val["errors"] == []
    elif template == "deck-keynote":
        val = validate_deck_manifest(json.loads(rendered["deck.manifest.json"]))
        assert val["ok"] is True, val
        assert val["errors"] == []
    elif template == "video-explainer":
        val = validate_video_manifest(json.loads(rendered["video.manifest.json"]))
        assert val["ok"] is True, val
        assert val["errors"] == []


@pytest.mark.parametrize("template", STARTER_TEMPLATES)
def test_create_project_apply_all_templates(template: str, tmp_path: Path) -> None:
    target = tmp_path / f"proj-{template}"
    res = create_project(
        template,
        target,
        name=f"Studio {template}",
        dry_run=False,
        root=tmp_path,
    )
    assert res["ok"] is True
    assert res["dry_run"] is False
    assert res["init_host"] is not None
    assert res["init_host"]["ok"] is True
    assert res["init_host"]["profile"] == TEMPLATE_PROFILES[template]

    for rel_path in EXPECTED_TEMPLATE_FILES[template]:
        assert (target / rel_path).is_file(), f"missing {rel_path}"

    cfg = json.loads((target / ".brickai" / "config.json").read_text(encoding="utf-8"))
    assert cfg["profile"] == TEMPLATE_PROFILES[template]
    assert (target / "AGENTS.md").is_file()
    assert (target / "CLAUDE.md").is_file()
    assert (target / "GEMINI.md").is_file()
    assert (target / ".mcp.json").is_file()

    if template == "creative-landing":
        manifest = json.loads((target / "site.manifest.json").read_text(encoding="utf-8"))
        val = validate_site_manifest(manifest)
        assert val["ok"] is True, val
        built = build_site(target / "site.manifest.json", tmp_path / "dist-site")
        assert built["ok"] is True, built
        slop = detect_ai_slop(
            (tmp_path / "dist-site" / "index.html").read_text(encoding="utf-8"),
            (tmp_path / "dist-site" / "styles.css").read_text(encoding="utf-8"),
            strict_design=True,
        )
        assert slop == [], slop
    elif template == "deck-keynote":
        manifest = json.loads((target / "deck.manifest.json").read_text(encoding="utf-8"))
        val = validate_deck_manifest(manifest)
        assert val["ok"] is True, val
        assert val["warnings"] == []
    elif template == "video-explainer":
        manifest = json.loads((target / "video.manifest.json").read_text(encoding="utf-8"))
        val = validate_video_manifest(manifest)
        assert val["ok"] is True, val
        assert val["warnings"] == []
    else:
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q"],
            cwd=str(target),
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stdout + "\n" + proc.stderr


def test_examples_manifests_pass_studio_validation(tmp_path: Path) -> None:
    site_manifest_path = ROOT / "examples" / "creative-landing" / "site.manifest.json"
    deck_manifest_path = ROOT / "examples" / "deck-keynote" / "deck.manifest.json"
    video_manifest_path = ROOT / "examples" / "video-explainer" / "video.manifest.json"

    site_manifest = json.loads(site_manifest_path.read_text(encoding="utf-8"))
    site_val = validate_site_manifest(site_manifest)
    assert site_val["ok"] is True, site_val
    site_out = tmp_path / "example-site"
    site_build = build_site(site_manifest_path, site_out)
    assert site_build["ok"] is True, site_build
    slop = detect_ai_slop(
        (site_out / "index.html").read_text(encoding="utf-8"),
        (site_out / "styles.css").read_text(encoding="utf-8"),
        strict_design=True,
    )
    assert slop == [], slop

    deck_manifest = json.loads(deck_manifest_path.read_text(encoding="utf-8"))
    deck_val = validate_deck_manifest(deck_manifest)
    assert deck_val["ok"] is True, deck_val
    assert deck_val["warnings"] == []
    deck_build = build_deck(deck_manifest_path, tmp_path / "example-deck")
    assert deck_build["ok"] is True, deck_build

    video_manifest = json.loads(video_manifest_path.read_text(encoding="utf-8"))
    video_val = validate_video_manifest(video_manifest)
    assert video_val["ok"] is True, video_val
    assert video_val["warnings"] == []
    video_build = build_video(video_manifest_path, tmp_path / "example-video")
    assert video_build["ok"] is True, video_build


def test_vscode_extension_manifest_and_syntax() -> None:
    ext_dir = ROOT / "packages" / "vscode-brickai"
    pkg = json.loads((ext_dir / "package.json").read_text(encoding="utf-8"))
    assert pkg["main"] == "./extension.js"
    commands = {item["command"] for item in pkg["contributes"]["commands"]}
    assert commands == {
        "brickai.openControlPlane",
        "brickai.openPreview",
        "brickai.openWebviewPreview",
        "brickai.runDoctor",
    }
    assert pkg["icon"] == "media/icon.png"
    assert (ext_dir / "media" / "icon.png").is_file()
    assert (ext_dir / "media" / "preview.png").is_file()
    assert (ext_dir / "README.md").is_file()

    ext_js = (ext_dir / "extension.js").read_text(encoding="utf-8")
    for expected in (
        "createStatusBarItem",
        "brickai.openControlPlane",
        "brickai.openPreview",
        "brickai.openWebviewPreview",
        "createWebviewPanel",
        "brickai.runDoctor",
        "simpleBrowser.show",
    ):
        assert expected in ext_js

    node_bin = shutil.which("node")
    assert node_bin is not None, "node is required to check extension.js syntax"
    proc = subprocess.run(
        [node_bin, "--check", str(ext_dir / "extension.js")],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_release_workflow_oidc_and_npm_guards() -> None:
    workflow_path = ROOT / ".github" / "workflows" / "release.yml"
    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))

    # PyYAML parses bare `on:` key in YAML 1.1 as boolean True
    on_section = workflow.get("on", workflow.get(True))
    assert on_section["push"]["tags"] == ["v*"]

    jobs = workflow["jobs"]
    assert "publish-pypi" in jobs
    pypi_job = jobs["publish-pypi"]
    assert pypi_job["permissions"]["id-token"] == "write"
    assert any(
        step.get("uses") == "pypa/gh-action-pypi-publish@release/v1"
        for step in pypi_job["steps"]
    )

    assert "publish-npm" in jobs
    npm_job = jobs["publish-npm"]
    npm_yaml = yaml.safe_dump(npm_job)
    assert "packages/create-brickai" in npm_yaml
    assert "NPM_TOKEN" in npm_yaml
