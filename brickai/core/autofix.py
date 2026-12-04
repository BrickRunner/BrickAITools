"""Deterministic auto-formatting, linting, and syntax validation."""

from __future__ import annotations

import ast
import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

try:
    from brickai.core.paths import resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    from paths import resolve_within_root

PYTHON_EXTS = frozenset({".py"})
JS_FAMILY_EXTS = frozenset({".js", ".ts", ".tsx", ".jsx"})
WEB_EXTRA_EXTS = frozenset({".css", ".json"})
JS_WEB_EXTS = JS_FAMILY_EXTS | WEB_EXTRA_EXTS
GO_EXTS = frozenset({".go"})


def _run_cmd(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
    )


def _normalize_text_file(path: Path) -> bool:
    """Strip trailing whitespace per line and ensure a single trailing newline."""
    original = path.read_text(encoding="utf-8")
    if original == "":
        return False
    lines = [line.rstrip() for line in original.splitlines()]
    while lines and lines[-1] == "":
        lines.pop()
    normalized = ("\n".join(lines) + "\n") if lines else ""
    if normalized != original:
        path.write_text(normalized, encoding="utf-8")
        return True
    return False


def _validate_syntax(path: Path) -> dict[str, Any] | None:
    """Validate syntax for Python and JSON files when external linters are absent."""
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8")
    if suffix == ".py":
        try:
            ast.parse(text, filename=str(path))
        except SyntaxError as exc:
            return {
                "file": str(path),
                "line": exc.lineno,
                "offset": exc.offset,
                "message": f"SyntaxError: {exc.msg}",
            }
    elif suffix == ".json":
        try:
            json.loads(text)
        except json.JSONDecodeError as exc:
            return {
                "file": str(path),
                "line": exc.lineno,
                "offset": exc.colno,
                "message": f"JSONDecodeError: {exc.msg}",
            }
    return None


def _record_tool(tools_used: list[str], name: str) -> None:
    if name not in tools_used:
        tools_used.append(name)


def _collect_subprocess_error(
    proc: subprocess.CompletedProcess[str],
    tool_name: str,
    files: list[Path],
    remaining_errors: list[dict[str, Any]],
) -> None:
    if proc.returncode == 0:
        return
    output = (proc.stderr or proc.stdout or f"{tool_name} exited with code {proc.returncode}").strip()
    remaining_errors.append(
        {
            "file": str(files[0]) if len(files) == 1 else ", ".join(str(f) for f in files),
            "tool": tool_name,
            "message": output,
        }
    )


def autofix_files(
    paths: list[str | Path],
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Run deterministic formatters/linters or safe built-in normalizers on ``paths``."""
    work_root = Path(root).resolve() if root is not None else Path.cwd().resolve()
    resolved_files: list[Path] = []
    remaining_errors: list[dict[str, Any]] = []
    tools_used: list[str] = []

    for raw in paths:
        try:
            if root is not None:
                target, _ = resolve_within_root(raw, work_root)
            else:
                p = Path(raw)
                target = (p if p.is_absolute() else work_root / p).resolve()
        except ValueError as exc:
            remaining_errors.append({"file": str(raw), "message": str(exc)})
            continue

        if not target.is_file():
            remaining_errors.append({"file": str(target), "message": "File not found"})
            continue
        resolved_files.append(target)

    before_contents: dict[Path, str] = {}
    for target in resolved_files:
        try:
            before_contents[target] = target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            remaining_errors.append({"file": str(target), "message": str(exc)})

    valid_files = [f for f in resolved_files if f in before_contents]

    py_files = [f for f in valid_files if f.suffix.lower() in PYTHON_EXTS]
    js_web_files = [f for f in valid_files if f.suffix.lower() in JS_WEB_EXTS]
    go_files = [f for f in valid_files if f.suffix.lower() in GO_EXTS]

    # Python files
    if py_files:
        ruff_bin = shutil.which("ruff")
        if ruff_bin:
            _record_tool(tools_used, "ruff")
            file_args = [str(f) for f in py_files]
            check_proc = _run_cmd([ruff_bin, "check", "--fix", *file_args], work_root)
            _collect_subprocess_error(check_proc, "ruff check", py_files, remaining_errors)
            fmt_proc = _run_cmd([ruff_bin, "format", *file_args], work_root)
            _collect_subprocess_error(fmt_proc, "ruff format", py_files, remaining_errors)
        else:
            _record_tool(tools_used, "builtin-normalizer")
            for py_file in py_files:
                _normalize_text_file(py_file)
                err = _validate_syntax(py_file)
                if err is not None:
                    remaining_errors.append(err)

    # JS / TS / CSS / JSON files
    if js_web_files:
        biome_bin = shutil.which("biome")
        if biome_bin:
            _record_tool(tools_used, "biome")
            proc = _run_cmd([biome_bin, "check", "--write", *[str(f) for f in js_web_files]], work_root)
            _collect_subprocess_error(proc, "biome", js_web_files, remaining_errors)
        else:
            eslint_bin = shutil.which("eslint")
            prettier_bin = shutil.which("prettier")
            js_only = [f for f in js_web_files if f.suffix.lower() in JS_FAMILY_EXTS]
            if eslint_bin and js_only:
                _record_tool(tools_used, "eslint")
                proc = _run_cmd([eslint_bin, "--fix", *[str(f) for f in js_only]], work_root)
                _collect_subprocess_error(proc, "eslint", js_only, remaining_errors)
            if prettier_bin:
                _record_tool(tools_used, "prettier")
                proc = _run_cmd([prettier_bin, "--write", *[str(f) for f in js_web_files]], work_root)
                _collect_subprocess_error(proc, "prettier", js_web_files, remaining_errors)
            else:
                _record_tool(tools_used, "builtin-normalizer")
                for web_file in js_web_files:
                    _normalize_text_file(web_file)
                    err = _validate_syntax(web_file)
                    if err is not None:
                        remaining_errors.append(err)

    # Go files
    if go_files:
        gofmt_bin = shutil.which("gofmt")
        if gofmt_bin:
            _record_tool(tools_used, "gofmt")
            proc = _run_cmd([gofmt_bin, "-w", *[str(f) for f in go_files]], work_root)
            _collect_subprocess_error(proc, "gofmt", go_files, remaining_errors)
        else:
            _record_tool(tools_used, "builtin-normalizer")
            for go_file in go_files:
                _normalize_text_file(go_file)

    fixed_files: list[str] = []
    for target in valid_files:
        try:
            after = target.read_text(encoding="utf-8")
        except OSError:
            continue
        if after != before_contents[target]:
            fixed_files.append(str(target))

    return {
        "ok": len(remaining_errors) == 0,
        "fixed_files": fixed_files,
        "tools_used": tools_used,
        "remaining_errors": remaining_errors,
    }
