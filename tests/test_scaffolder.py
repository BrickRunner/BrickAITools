"""Tests for brickai.core.scaffolder."""

from __future__ import annotations

import json
from pathlib import Path

from brickai.core.scaffolder import list_scaffolds, run_scaffold


def test_list_scaffolds_includes_all_five_templates() -> None:
    scaffolds = list_scaffolds()
    ids = {item["id"] for item in scaffolds}
    assert ids == {
        "fastapi-service",
        "react-motion-section",
        "r3f-scene",
        "deck-starter",
        "github-ci",
    }


def test_scaffold_validation_and_boundary_checks(tmp_path: Path) -> None:
    unknown = run_scaffold("does-not-exist", {"name": "x"}, tmp_path, root=tmp_path)
    assert unknown["ok"] is False
    assert unknown["code"] == "UNKNOWN_TEMPLATE"

    missing = run_scaffold("fastapi-service", {}, tmp_path, root=tmp_path)
    assert missing["ok"] is False
    assert missing["code"] == "MISSING_CONFIG_KEYS"
    assert "name" in missing["missing_keys"]

    escape = run_scaffold("github-ci", {"name": "demo"}, "../outside", root=tmp_path)
    assert escape["ok"] is False
    assert escape["code"] == "PATH_OUTSIDE_WORKSPACE"


def test_fastapi_service_dry_run_and_write(tmp_path: Path) -> None:
    out_dir = tmp_path / "orders_svc"
    dry = run_scaffold("fastapi-service", {"name": "orders"}, out_dir, dry_run=True, root=tmp_path)
    assert dry["ok"] is True
    assert not out_dir.exists()
    assert len(dry["files"]) == 4

    res = run_scaffold("fastapi-service", {"name": "orders"}, out_dir, root=tmp_path)
    assert res["ok"] is True
    assert res["autofix"]["ok"] is True
    for fname in ("router.py", "schemas.py", "service.py", "test_orders.py"):
        assert (out_dir / fname).is_file()


def test_frontend_deck_and_ci_scaffolds(tmp_path: Path) -> None:
    motion_res = run_scaffold("react-motion-section", {"name": "Hero"}, tmp_path / "ui", root=tmp_path)
    assert motion_res["ok"] is True
    hero_tsx = (tmp_path / "ui" / "HeroSection.tsx").read_text(encoding="utf-8")
    assert "useReducedMotion" in hero_tsx

    r3f_res = run_scaffold("r3f-scene", {"name": "ProductStage"}, tmp_path / "scene", root=tmp_path)
    assert r3f_res["ok"] is True
    canvas_tsx = (tmp_path / "scene" / "ProductStageCanvas.tsx").read_text(encoding="utf-8")
    assert "IntersectionObserver" in canvas_tsx
    assert "dpr={[1, 2]}" in canvas_tsx
    assert "Suspense" in canvas_tsx
    assert "geometry.dispose()" in canvas_tsx

    deck_res = run_scaffold("deck-starter", {"title": "Q4 Review", "engine": "reveal"}, tmp_path / "deck", root=tmp_path)
    assert deck_res["ok"] is True
    manifest = json.loads((tmp_path / "deck" / "deck.manifest.json").read_text(encoding="utf-8"))
    assert manifest["title"] == "Q4 Review"
    assert manifest["engine"] == "reveal"

    ci_res = run_scaffold("github-ci", {"name": "BrickApp"}, tmp_path / "repo", root=tmp_path)
    assert ci_res["ok"] is True
    ci_yml = (tmp_path / "repo" / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "pytest" in ci_yml
    assert "ruff" in ci_yml
    assert "brickai audit" in ci_yml
