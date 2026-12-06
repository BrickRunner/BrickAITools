"""Tests for brickai.core.deployer (deploy preflight and platform adapters)."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from brickai.core.deployer import ALLOWED_PLATFORMS, deploy_preflight


def test_allowed_platforms_tuple() -> None:
    assert ALLOWED_PLATFORMS == ("cloudflare", "vercel", "docker", "fly")


def test_unsupported_platform_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unsupported platform"):
        deploy_preflight("heroku", tmp_path, root=tmp_path)


def test_all_four_platforms_dry_run_and_apply_deterministic(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("print('hello brickai')\n", encoding="utf-8")

    expected_names = {
        "cloudflare": {"wrangler.toml"},
        "vercel": {"vercel.json"},
        "docker": {"Dockerfile", ".dockerignore"},
        "fly": {"fly.toml"},
    }

    for platform in ALLOWED_PLATFORMS:
        proj_dir = tmp_path / f"proj_{platform}"
        proj_dir.mkdir()
        (proj_dir / "main.py").write_text("def run():\n    return 42\n", encoding="utf-8")

        # Default (apply=False) does not write files
        preview = deploy_preflight(
            platform,
            proj_dir,
            project_name="Demo App",
            root=tmp_path,
        )
        assert preview["ok"] is True
        assert preview["platform"] == platform
        assert preview["dry_run"] is True
        assert preview["written_files"] == []
        assert {Path(p).name for p in preview["planned_files"]} == expected_names[platform]
        for fname in expected_names[platform]:
            assert not (proj_dir / fname).exists()

        # apply=True with dry_run=True still does not write files
        dry = deploy_preflight(
            platform,
            proj_dir,
            apply=True,
            dry_run=True,
            project_name="Demo App",
            root=tmp_path,
        )
        assert dry["ok"] is True
        assert dry["dry_run"] is True
        assert dry["written_files"] == []
        for fname in expected_names[platform]:
            assert not (proj_dir / fname).exists()

        # apply=True without dry_run writes deterministic config files
        applied = deploy_preflight(
            platform,
            proj_dir,
            apply=True,
            project_name="Demo App",
            root=tmp_path,
        )
        assert applied["ok"] is True
        assert applied["dry_run"] is False
        assert applied["written_files"] == applied["planned_files"]
        for fname in expected_names[platform]:
            assert (proj_dir / fname).is_file()

        # Determinism check: identical output on second run
        second = deploy_preflight(
            platform,
            proj_dir,
            apply=True,
            project_name="Demo App",
            root=tmp_path,
        )
        assert second["rendered"] == applied["rendered"]

    wrangler = (tmp_path / "proj_cloudflare" / "wrangler.toml").read_text(encoding="utf-8")
    assert 'name = "demo-app"' in wrangler
    assert "compatibility_date" in wrangler

    vercel_cfg = json.loads((tmp_path / "proj_vercel" / "vercel.json").read_text(encoding="utf-8"))
    assert vercel_cfg["name"] == "demo-app"
    assert vercel_cfg["version"] == 2

    dockerfile = (tmp_path / "proj_docker" / "Dockerfile").read_text(encoding="utf-8")
    dockerignore = (tmp_path / "proj_docker" / ".dockerignore").read_text(encoding="utf-8")
    assert "-slim" in dockerfile
    assert "USER " in dockerfile
    assert "USER root" not in dockerfile
    assert ".env" in dockerignore

    fly_toml = (tmp_path / "proj_fly" / "fly.toml").read_text(encoding="utf-8")
    assert 'app = "demo-app"' in fly_toml
    assert "[http_service]" in fly_toml


def test_env_exposure_blocks_unless_gitignored(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>Hello</h1>\n", encoding="utf-8")
    (tmp_path / ".env").write_text("PUBLIC_URL=https://example.com\n", encoding="utf-8")

    blocked = deploy_preflight("vercel", tmp_path, apply=True, root=tmp_path)
    assert blocked["ok"] is False
    assert blocked["preflight"]["ok"] is False
    assert blocked["preflight"]["env"]["ok"] is False
    assert ".env" in blocked["preflight"]["env"]["exposed_files"]
    assert blocked["written_files"] == []
    assert not (tmp_path / "vercel.json").exists()

    # Adding .env to .gitignore unblocks deploy
    (tmp_path / ".gitignore").write_text(".env\n.env.*\n!.env.example\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text("PUBLIC_URL=\n", encoding="utf-8")

    allowed = deploy_preflight("vercel", tmp_path, apply=True, root=tmp_path)
    assert allowed["ok"] is True
    assert allowed["preflight"]["env"]["ok"] is True
    assert ".env" in allowed["preflight"]["env"]["ignored_files"]
    assert (tmp_path / "vercel.json").is_file()


def test_anchored_gitignore_still_catches_nested_unignored_env(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("/.env\n", encoding="utf-8")
    (tmp_path / ".env").write_text("OK=1\n", encoding="utf-8")
    sub = tmp_path / "backend"
    sub.mkdir()
    (sub / ".env").write_text("LEAK=1\n", encoding="utf-8")

    res = deploy_preflight("docker", tmp_path, apply=True, root=tmp_path)
    assert res["ok"] is False
    assert res["code"] == "DEPLOY_BLOCKED_ENV"
    assert "backend/.env" in res["preflight"]["env"]["exposed_files"]
    assert ".env" in res["preflight"]["env"]["ignored_files"]
    assert res["written_files"] == []


def test_subprocess_shell_true_blocks_in_non_test_code(tmp_path: Path) -> None:
    (tmp_path / "runner.py").write_text(
        "import subprocess\nsubprocess.run('ls', shell=True)\n",
        encoding="utf-8",
    )
    res = deploy_preflight("cloudflare", tmp_path, apply=True, root=tmp_path)
    assert res["ok"] is False
    assert res["code"] == "DEPLOY_BLOCKED_SECURITY"
    assert res["written_files"] == []


def test_high_security_finding_blocks_non_test_but_allows_tests(tmp_path: Path) -> None:
    tests_dir = tmp_path / "tests"
    tests_dir.mkdir()
    # Test fixture with a fake AWS key and shell=True should NOT block deploy
    fake_aws_prefix = "AKIA"
    fake_aws_key = fake_aws_prefix + "IOSFODNN7EXAMPLE"
    (tests_dir / "test_sample.py").write_text(
        f'FAKE_KEY = "{fake_aws_key}"\n',
        encoding="utf-8",
    )
    (tmp_path / "helper.py").write_text(
        "def safe_eval_note():\n    return eval('1 + 1')\n",  # MEDIUM only
        encoding="utf-8",
    )

    clean_res = deploy_preflight("fly", tmp_path, apply=True, root=tmp_path)
    assert clean_res["ok"] is True
    assert len(clean_res["preflight"]["security"]["ignored_test_findings"]) == 1
    assert (tmp_path / "fly.toml").is_file()

    # Now add a HIGH secret in non-test production code
    (tmp_path / "fly.toml").unlink()
    (tmp_path / "config.py").write_text(
        f'AWS_KEY = "{fake_aws_key}"\n',
        encoding="utf-8",
    )

    blocked = deploy_preflight("fly", tmp_path, apply=True, root=tmp_path)
    assert blocked["ok"] is False
    assert blocked["code"] == "DEPLOY_BLOCKED_SECURITY"
    assert blocked["written_files"] == []
    assert not (tmp_path / "fly.toml").exists()
    assert len(blocked["preflight"]["security"]["blocking_findings"]) == 1


def test_critical_finding_from_builtin_scan_blocks_deploy(tmp_path: Path) -> None:
    (tmp_path / "app.py").write_text("print('ok')\n", encoding="utf-8")
    mock_scan = {
        "status": "findings",
        "scanned_files": 1,
        "findings": [
            {
                "rule": "builtin.critical-issue",
                "path": "app.py",
                "line": 1,
                "severity": "CRITICAL",
            }
        ],
    }
    with patch("brickai.core.security_audit.builtin_scan", return_value=mock_scan):
        res = deploy_preflight("cloudflare", tmp_path, apply=True, root=tmp_path)

    assert res["ok"] is False
    assert res["code"] == "DEPLOY_BLOCKED_SECURITY"
    assert res["written_files"] == []
    assert not (tmp_path / "wrangler.toml").exists()


def test_path_escape_rejection(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside_deploy_dir"
    outside.mkdir(exist_ok=True)
    try:
        with pytest.raises(ValueError, match="outside workspace root"):
            deploy_preflight("docker", "../outside_deploy_dir", root=tmp_path)

        with pytest.raises(ValueError, match="outside workspace root"):
            deploy_preflight("docker", outside, root=tmp_path)

        symlink_escape = tmp_path / "linked_outside"
        symlink_escape.symlink_to(outside)
        with pytest.raises(ValueError, match="outside workspace root"):
            deploy_preflight("docker", symlink_escape, root=tmp_path)
    finally:
        if (tmp_path / "linked_outside").is_symlink():
            (tmp_path / "linked_outside").unlink()
        if outside.exists():
            outside.rmdir()
