"""Tests for brickai.core.autofix."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import patch

from brickai.core.autofix import autofix_files


def test_python_builtin_normalizer_and_syntax_ok(tmp_path: Path) -> None:
    target = tmp_path / "sample.py"
    target.write_text("def greet():   \n    return 'hi'   \n\n\n", encoding="utf-8")

    with patch("brickai.core.autofix.shutil.which", return_value=None):
        result = autofix_files([target], root=tmp_path)

    assert result["ok"] is True
    assert result["remaining_errors"] == []
    assert "builtin-normalizer" in result["tools_used"]
    assert str(target.resolve()) in result["fixed_files"]
    assert target.read_text(encoding="utf-8") == "def greet():\n    return 'hi'\n"


def test_python_syntax_error_reported_when_ruff_missing(tmp_path: Path) -> None:
    target = tmp_path / "broken.py"
    target.write_text("def broken(:\n    pass\n", encoding="utf-8")

    with patch("brickai.core.autofix.shutil.which", return_value=None):
        result = autofix_files([target], root=tmp_path)

    assert result["ok"] is False
    assert len(result["remaining_errors"]) == 1
    assert "SyntaxError" in result["remaining_errors"][0]["message"]


def test_json_syntax_error_reported_when_web_tools_missing(tmp_path: Path) -> None:
    target = tmp_path / "bad.json"
    target.write_text('{"a": 1,}\n', encoding="utf-8")

    with patch("brickai.core.autofix.shutil.which", return_value=None):
        result = autofix_files([target], root=tmp_path)

    assert result["ok"] is False
    assert len(result["remaining_errors"]) == 1
    assert "JSONDecodeError" in result["remaining_errors"][0]["message"]


def test_external_ruff_and_biome_invoked_when_installed(tmp_path: Path) -> None:
    py_file = tmp_path / "app.py"
    ts_file = tmp_path / "app.ts"
    py_file.write_text("x = 1\n", encoding="utf-8")
    ts_file.write_text("export const x = 1;\n", encoding="utf-8")

    calls: list[list[str]] = []

    def fake_which(name: str) -> str | None:
        return f"/usr/local/bin/{name}" if name in {"ruff", "biome"} else None

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        patch("brickai.core.autofix.shutil.which", side_effect=fake_which),
        patch("brickai.core.autofix.subprocess.run", side_effect=fake_run),
    ):
        result = autofix_files([py_file, ts_file], root=tmp_path)

    assert result["ok"] is True
    assert result["tools_used"] == ["ruff", "biome"]
    assert any(cmd[0].endswith("ruff") and "check" in cmd for cmd in calls)
    assert any(cmd[0].endswith("ruff") and "format" in cmd for cmd in calls)
    assert any(cmd[0].endswith("biome") and "--write" in cmd for cmd in calls)


def test_rejects_path_outside_root(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside.py"
    result = autofix_files([outside], root=tmp_path)

    assert result["ok"] is False
    assert len(result["remaining_errors"]) == 1
    assert "outside workspace root" in result["remaining_errors"][0]["message"]
