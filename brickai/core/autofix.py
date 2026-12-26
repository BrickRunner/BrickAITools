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
TS_EXTS = frozenset({".ts", ".tsx"})
JS_FAMILY_EXTS = frozenset({".js", ".ts", ".tsx", ".jsx"})
WEB_EXTRA_EXTS = frozenset({".css", ".json"})
JS_WEB_EXTS = JS_FAMILY_EXTS | WEB_EXTRA_EXTS
GO_EXTS = frozenset({".go"})
RUST_EXTS = frozenset({".rs"})


def _run_cmd(cmd: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        check=False,
        shell=False,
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


def _strip_noisy_output(raw: str, *, max_lines: int = 25, max_chars: int = 3000) -> str:
    """Strip noisy build/test logs to preserve agent context (Noise Stripping)."""
    lines = [line for line in raw.splitlines() if line.strip()]
    if len(lines) > max_lines:
        omitted = len(lines) - max_lines
        head = lines[:10]
        tail = lines[-(max_lines - 10) :]
        text = "\n".join([*head, f"... [truncated {omitted} noisy lines] ...", *tail])
    else:
        text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[: max_chars - 32] + "\n... [output truncated] ..."
    return text


def _collect_subprocess_error(
    proc: subprocess.CompletedProcess[str],
    tool_name: str,
    files: list[Path],
    remaining_errors: list[dict[str, Any]],
) -> None:
    if proc.returncode == 0:
        return
    parts = [part.strip() for part in (proc.stderr, proc.stdout) if part and part.strip()]
    raw_output = "\n".join(parts) if parts else f"{tool_name} exited with code {proc.returncode}"
    output = _strip_noisy_output(raw_output)
    remaining_errors.append(
        {
            "file": str(files[0]) if len(files) == 1 else ", ".join(str(f) for f in files),
            "tool": tool_name,
            "message": output,
        }
    )


def _has_importlinter_config(work_root: Path) -> bool:
    if (work_root / ".importlinter").is_file() or (work_root / "setup.cfg").is_file() and "[importlinter]" in (work_root / "setup.cfg").read_text(encoding="utf-8", errors="ignore"):
        return True
    pyproject = work_root / "pyproject.toml"
    if pyproject.is_file():
        return "[tool.importlinter]" in pyproject.read_text(encoding="utf-8", errors="ignore")
    return False


def _run_architecture_checks(
    valid_files: list[Path],
    work_root: Path,
    remaining_errors: list[dict[str, Any]],
) -> list[str]:
    """Run configured executable architecture boundary & duplication tools if installed."""
    arch_checks_run: list[str] = []
    py_files = [f for f in valid_files if f.suffix.lower() in PYTHON_EXTS]
    js_files = [f for f in valid_files if f.suffix.lower() in JS_FAMILY_EXTS]

    if py_files and _has_importlinter_config(work_root):
        lint_imports_bin = shutil.which("lint-imports")
        if lint_imports_bin:
            _record_tool(arch_checks_run, "import-linter")
            proc = _run_cmd([lint_imports_bin], work_root)
            _collect_subprocess_error(proc, "import-linter", py_files, remaining_errors)

    if js_files:
        dep_cfg = next(
            (
                p
                for name in (".dependency-cruiser.cjs", ".dependency-cruiser.js", ".dependency-cruiser.json")
                if (p := work_root / name).is_file()
            ),
            None,
        )
        depcruise_bin = shutil.which("depcruise") if dep_cfg else None
        if dep_cfg and depcruise_bin:
            _record_tool(arch_checks_run, "dependency-cruiser")
            proc = _run_cmd([depcruise_bin, "--config", str(dep_cfg), *[str(f) for f in js_files]], work_root)
            _collect_subprocess_error(proc, "dependency-cruiser", js_files, remaining_errors)

    if valid_files and (work_root / ".jscpd.json").is_file():
        jscpd_bin = shutil.which("jscpd")
        if jscpd_bin:
            _record_tool(arch_checks_run, "jscpd")
            proc = _run_cmd([jscpd_bin, "--silent", "--exitCode", "1", *[str(f) for f in valid_files]], work_root)
            _collect_subprocess_error(proc, "jscpd", valid_files, remaining_errors)

    return arch_checks_run


def _run_typecheckers(
    valid_files: list[Path],
    work_root: Path,
    remaining_errors: list[dict[str, Any]],
) -> list[str]:
    """Detect and run available language type-checkers safely inside ``work_root``."""
    typecheckers_run: list[str] = []
    ts_files = [f for f in valid_files if f.suffix.lower() in TS_EXTS]
    py_files = [f for f in valid_files if f.suffix.lower() in PYTHON_EXTS]
    go_files = [f for f in valid_files if f.suffix.lower() in GO_EXTS]
    rs_files = [f for f in valid_files if f.suffix.lower() in RUST_EXTS]

    if ts_files:
        tsc_bin = shutil.which("tsc")
        if tsc_bin:
            _record_tool(typecheckers_run, "tsc")
            cmd = (
                [tsc_bin, "--noEmit"]
                if (work_root / "tsconfig.json").is_file()
                else [tsc_bin, "--noEmit", *[str(f) for f in ts_files]]
            )
            proc = _run_cmd(cmd, work_root)
            _collect_subprocess_error(proc, "tsc", ts_files, remaining_errors)

    if py_files:
        pyright_bin = shutil.which("pyright")
        mypy_bin = shutil.which("mypy")
        if pyright_bin:
            _record_tool(typecheckers_run, "pyright")
            proc = _run_cmd([pyright_bin, *[str(f) for f in py_files]], work_root)
            _collect_subprocess_error(proc, "pyright", py_files, remaining_errors)
        elif mypy_bin:
            _record_tool(typecheckers_run, "mypy")
            proc = _run_cmd([mypy_bin, *[str(f) for f in py_files]], work_root)
            _collect_subprocess_error(proc, "mypy", py_files, remaining_errors)

    if go_files:
        go_bin = shutil.which("go")
        if go_bin:
            _record_tool(typecheckers_run, "go vet")
            cmd = (
                [go_bin, "vet", "./..."]
                if (work_root / "go.mod").is_file()
                else [go_bin, "vet", *[str(f) for f in go_files]]
            )
            proc = _run_cmd(cmd, work_root)
            _collect_subprocess_error(proc, "go vet", go_files, remaining_errors)

    if rs_files:
        cargo_bin = shutil.which("cargo")
        if cargo_bin:
            _record_tool(typecheckers_run, "cargo check")
            proc = _run_cmd([cargo_bin, "check"], work_root)
            _collect_subprocess_error(proc, "cargo check", rs_files, remaining_errors)

    return typecheckers_run


def autofix_files(
    paths: list[str | Path],
    root: Path | str | None = None,
    *,
    typecheck: bool = False,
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

    typecheckers_run: list[str] = []
    if typecheck and valid_files:
        typecheckers_run = _run_typecheckers(valid_files, work_root, remaining_errors)

    arch_checks_run: list[str] = []
    if valid_files:
        arch_checks_run = _run_architecture_checks(valid_files, work_root, remaining_errors)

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
        "typecheckers_run": typecheckers_run,
        "architecture_checks_run": arch_checks_run,
        "remaining_errors": remaining_errors,
    }
