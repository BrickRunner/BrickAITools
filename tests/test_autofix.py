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


def test_typecheck_false_keeps_default_behavior_when_checkers_installed(tmp_path: Path) -> None:
    py_file = tmp_path / "app.py"
    ts_file = tmp_path / "app.ts"
    py_file.write_text("x = 1\n", encoding="utf-8")
    ts_file.write_text("export const x = 1;\n", encoding="utf-8")

    calls: list[list[str]] = []

    def fake_which(name: str) -> str | None:
        return f"/usr/local/bin/{name}" if name in {"ruff", "biome", "tsc", "pyright"} else None

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        patch("brickai.core.autofix.shutil.which", side_effect=fake_which),
        patch("brickai.core.autofix.subprocess.run", side_effect=fake_run),
    ):
        result = autofix_files([py_file, ts_file], root=tmp_path)

    assert result["ok"] is True
    assert result["typecheckers_run"] == []
    assert not any(cmd[0].endswith(("tsc", "pyright")) for cmd in calls)


def test_typecheck_true_runs_mocked_tsc_pyright_go_vet_and_cargo_check(tmp_path: Path) -> None:
    py_file = tmp_path / "app.py"
    ts_file = tmp_path / "app.tsx"
    go_file = tmp_path / "main.go"
    rs_file = tmp_path / "lib.rs"
    py_file.write_text("x: int = 1\n", encoding="utf-8")
    ts_file.write_text("export const x: number = 1;\n", encoding="utf-8")
    go_file.write_text("package main\nfunc main() {}\n", encoding="utf-8")
    rs_file.write_text("pub fn ok() -> i32 { 1 }\n", encoding="utf-8")

    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_which(name: str) -> str | None:
        return f"/usr/local/bin/{name}" if name in {"tsc", "pyright", "go", "cargo"} else None

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, dict(kwargs)))
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        patch("brickai.core.autofix.shutil.which", side_effect=fake_which),
        patch("brickai.core.autofix.subprocess.run", side_effect=fake_run),
    ):
        result = autofix_files(
            [py_file, ts_file, go_file, rs_file],
            root=tmp_path,
            typecheck=True,
        )

    assert result["ok"] is True
    assert result["remaining_errors"] == []
    assert result["typecheckers_run"] == ["tsc", "pyright", "go vet", "cargo check"]

    tc_calls = [(cmd, kw) for cmd, kw in calls if any(tok in cmd[0] for tok in ("tsc", "pyright", "go", "cargo"))]
    assert len(tc_calls) == 4
    for _, kw in tc_calls:
        assert kw.get("shell") is False
        assert kw.get("cwd") == str(tmp_path.resolve())
    assert any(cmd[0].endswith("tsc") and "--noEmit" in cmd and str(ts_file.resolve()) in cmd for cmd, _ in tc_calls)
    assert any(cmd[0].endswith("pyright") and str(py_file.resolve()) in cmd for cmd, _ in tc_calls)
    assert any(cmd[0].endswith("go") and cmd[1] == "vet" for cmd, _ in tc_calls)
    assert any(cmd[0].endswith("cargo") and cmd[1] == "check" for cmd, _ in tc_calls)


def test_typecheck_true_reports_tsc_pyright_errors_and_mypy_fallback(tmp_path: Path) -> None:
    (tmp_path / "tsconfig.json").write_text("{}", encoding="utf-8")
    py_file = tmp_path / "typed.py"
    ts_file = tmp_path / "typed.ts"
    py_file.write_text("x: int = 'bad'\n", encoding="utf-8")
    ts_file.write_text("export const x: number = 'bad';\n", encoding="utf-8")

    # 1. pyright + tsc both fail -> errors appended to remaining_errors and ok=False
    def fake_which_both(name: str) -> str | None:
        return f"/usr/local/bin/{name}" if name in {"tsc", "pyright"} else None

    def fake_run_fail(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if cmd[0].endswith("tsc"):
            assert cmd == ["/usr/local/bin/tsc", "--noEmit"]
            return subprocess.CompletedProcess(cmd, 2, stdout="typed.ts(1,14): error TS2322", stderr="")
        if cmd[0].endswith("pyright"):
            return subprocess.CompletedProcess(cmd, 1, stdout="typed.py:1:10 - error: Type mismatch", stderr="")
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    with (
        patch("brickai.core.autofix.shutil.which", side_effect=fake_which_both),
        patch("brickai.core.autofix.subprocess.run", side_effect=fake_run_fail),
    ):
        fail_res = autofix_files([py_file, ts_file], root=tmp_path, typecheck=True)

    assert fail_res["ok"] is False
    assert fail_res["typecheckers_run"] == ["tsc", "pyright"]
    assert len(fail_res["remaining_errors"]) == 2
    assert {err["tool"] for err in fail_res["remaining_errors"]} == {"tsc", "pyright"}
    assert any("TS2322" in err["message"] for err in fail_res["remaining_errors"])
    assert any("Type mismatch" in err["message"] for err in fail_res["remaining_errors"])

    # 2. mypy fallback when pyright is missing
    def fake_which_mypy(name: str) -> str | None:
        return "/usr/local/bin/mypy" if name == "mypy" else None

    def fake_run_ok(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(cmd, 0, stdout="Success: no issues found", stderr="")

    with (
        patch("brickai.core.autofix.shutil.which", side_effect=fake_which_mypy),
        patch("brickai.core.autofix.subprocess.run", side_effect=fake_run_ok),
    ):
        mypy_res = autofix_files([py_file], root=tmp_path, typecheck=True)

    assert mypy_res["ok"] is True
    assert mypy_res["typecheckers_run"] == ["mypy"]
