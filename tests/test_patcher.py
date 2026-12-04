"""Tests for brickai.core.patcher."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from brickai.core.patcher import apply_patch


def test_workspace_boundary_blocks_traversal_and_symlink(tmp_path: Path) -> None:
    outside = tmp_path.parent / "secret.py"
    outside.write_text("SECRET = 1\n", encoding="utf-8")
    try:
        res_trav = apply_patch("../secret.py", full_content="x = 2\n", root=tmp_path)
        assert res_trav["ok"] is False
        assert res_trav["code"] == "PATH_OUTSIDE_WORKSPACE"

        link_path = tmp_path / "escape.py"
        link_path.symlink_to(outside)
        res_sym = apply_patch(link_path, full_content="x = 2\n", root=tmp_path)
        assert res_sym["ok"] is False
        assert res_sym["code"] == "PATH_OUTSIDE_WORKSPACE"
    finally:
        outside.unlink(missing_ok=True)


def test_full_rewrite_banned_above_80_lines(tmp_path: Path) -> None:
    target = tmp_path / "large.py"
    target.write_text("\n".join(f"x_{i} = {i}" for i in range(85)) + "\n", encoding="utf-8")

    res = apply_patch(target, full_content="x = 1\n", root=tmp_path)
    assert res["ok"] is False
    assert res["code"] == "FULL_REWRITE_BANNED"
    assert "SEARCH/REPLACE" in res["remediation"]

    forced = apply_patch(target, full_content="x = 1\n", force_full_rewrite=True, run_autofix=False, root=tmp_path)
    assert forced["ok"] is True
    assert target.read_text(encoding="utf-8") == "x = 1\n"


def test_search_replace_success_and_dry_run(tmp_path: Path) -> None:
    target = tmp_path / "mod.py"
    target.write_text("def add(a, b):\n    return a - b\n", encoding="utf-8")

    dry = apply_patch(
        target,
        edits=[{"search": "return a - b", "replace": "return a + b"}],
        dry_run=True,
        root=tmp_path,
    )
    assert dry["ok"] is True
    assert dry["dry_run"] is True
    assert "return a + b" in dry["preview"]
    assert "return a - b" in target.read_text(encoding="utf-8")

    applied = apply_patch(
        target,
        edits=[{"search": "return a - b", "replace": "return a + b"}],
        run_autofix=False,
        root=tmp_path,
    )
    assert applied["ok"] is True
    assert applied["changed"] is True
    assert "return a + b" in target.read_text(encoding="utf-8")


def test_search_replace_mismatch_and_ambiguous(tmp_path: Path) -> None:
    target = tmp_path / "hints.py"
    target.write_text(
        "def alpha():\n    value = 1\n    return value\n\ndef beta():\n    value = 1\n    return value\n",
        encoding="utf-8",
    )

    ambiguous = apply_patch(
        target,
        edits=[{"search": "value = 1", "replace": "value = 2"}],
        root=tmp_path,
    )
    assert ambiguous["ok"] is False
    assert ambiguous["code"] == "AMBIGUOUS_MATCH"
    assert ambiguous["match_count"] == 2

    mismatch = apply_patch(
        target,
        edits=[{"search": "def alpha():\n    value = 999", "replace": "pass"}],
        root=tmp_path,
    )
    assert mismatch["ok"] is False
    assert mismatch["code"] == "PATCH_MISMATCH"
    assert mismatch["hint"]["nearest_symbol"] == "alpha"
    assert len(mismatch["hint"]["line_range"]) == 2


def test_ast_codemod_python_symbol_rename(tmp_path: Path) -> None:
    target = tmp_path / "rename.py"
    target.write_text(
        '"""old_fn docstring."""\n'
        "def old_fn(x):\n"
        "    # old_fn comment\n"
        "    return x + 1\n\n"
        "result = old_fn(2)\n",
        encoding="utf-8",
    )

    res = apply_patch(
        target,
        mode="ast_codemod",
        old_symbol="old_fn",
        new_symbol="new_fn",
        run_autofix=False,
        root=tmp_path,
    )
    assert res["ok"] is True
    updated = target.read_text(encoding="utf-8")
    assert "def new_fn(x):" in updated
    assert "result = new_fn(2)" in updated
    assert '"""old_fn docstring."""' in updated
    assert "# old_fn comment" in updated


def test_ast_codemod_uses_ast_grep_when_installed(tmp_path: Path) -> None:
    target = tmp_path / "app.ts"
    target.write_text("const a = oldCall(1);\n", encoding="utf-8")

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        target.write_text("const a = newCall(1);\n", encoding="utf-8")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        patch("brickai.core.patcher.shutil.which", return_value="/usr/local/bin/ast-grep"),
        patch("brickai.core.patcher.subprocess.run", side_effect=fake_run),
    ):
        res = apply_patch(
            target,
            mode="ast_codemod",
            edits=[{"pattern": "oldCall($A)", "rewrite": "newCall($A)"}],
            run_autofix=False,
            root=tmp_path,
        )

    assert res["ok"] is True
    assert target.read_text(encoding="utf-8") == "const a = newCall(1);\n"
