"""Surgical file patching with workspace boundaries, rewrite ban, and AST codemods."""

from __future__ import annotations

import ast
import difflib
import fnmatch
import io
import json
import keyword
import shutil
import subprocess
import tempfile
import tokenize
from pathlib import Path
from typing import Any

try:
    from brickai.core.autofix import autofix_files
    from brickai.core.paths import resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    from autofix import autofix_files
    from paths import resolve_within_root

MAX_FULL_REWRITE_LINES = 80


def _error(code: str, message: str, **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"ok": False, "code": code, "message": message}
    payload.update(extra)
    return payload


def _nearest_hint(text: str, search: str, suffix: str) -> dict[str, Any]:
    """Find the closest line range and enclosing Python AST symbol for a failed search."""
    lines = text.splitlines()
    search_lines = [line.strip() for line in search.splitlines() if line.strip()]
    probe = search_lines[0] if search_lines else search.strip()

    best_line = 1
    best_ratio = -1.0
    for idx, line in enumerate(lines, start=1):
        ratio = difflib.SequenceMatcher(None, probe, line.strip()).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
            best_line = idx

    start_hint = max(1, best_line - 2)
    end_hint = min(len(lines), best_line + max(2, len(search_lines)))
    hint: dict[str, Any] = {
        "line_range": [start_hint, end_hint],
        "similarity": round(best_ratio, 3),
    }

    if suffix == ".py":
        try:
            tree = ast.parse(text)
            enclosing: list[tuple[int, str]] = []
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    node_start = getattr(node, "lineno", 0)
                    node_end = getattr(node, "end_lineno", node_start)
                    if node_start <= best_line <= node_end:
                        enclosing.append((node_end - node_start, node.name))
            if enclosing:
                enclosing.sort(key=lambda item: item[0])
                hint["nearest_symbol"] = enclosing[0][1]
        except SyntaxError:
            pass

    return hint


def _ast_has_symbol(tree: ast.AST, symbol: str) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == symbol:
            return True
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == symbol:
            return True
        if isinstance(node, ast.arg) and node.arg == symbol:
            return True
        if isinstance(node, ast.Attribute) and node.attr == symbol:
            return True
        if isinstance(node, ast.alias) and (node.name == symbol or node.asname == symbol):
            return True
        if isinstance(node, ast.keyword) and node.arg == symbol:
            return True
    return False


def _rename_python_symbol(text: str, old_symbol: str, new_symbol: str) -> tuple[str, int]:
    """Rename ``old_symbol`` to ``new_symbol`` across Python identifier tokens."""
    tree = ast.parse(text)
    if not _ast_has_symbol(tree, old_symbol):
        raise LookupError(f"Symbol '{old_symbol}' not found in Python AST")

    lines_with_ends = text.splitlines(keepends=True)
    line_offsets: list[int] = [0]
    for line in lines_with_ends:
        line_offsets.append(line_offsets[-1] + len(line))

    spans: list[tuple[int, int]] = []
    tokens = tokenize.generate_tokens(io.StringIO(text).readline)
    for tok in tokens:
        if tok.type == tokenize.NAME and tok.string == old_symbol:
            s_line, s_col = tok.start
            e_line, e_col = tok.end
            start_off = line_offsets[s_line - 1] + s_col
            end_off = line_offsets[e_line - 1] + e_col
            spans.append((start_off, end_off))

    if not spans:
        raise LookupError(f"Symbol '{old_symbol}' not found in token stream")

    updated = text
    for start_off, end_off in reversed(spans):
        updated = updated[:start_off] + new_symbol + updated[end_off:]
    return updated, len(spans)


def _run_ast_grep(
    ast_grep_bin: str,
    target: Path,
    edits: list[dict[str, str]],
    dry_run: bool,
    workspace_root: Path,
) -> tuple[str, int]:
    """Apply pattern/rewrite rules via ``ast-grep`` on a file or temp copy."""
    work_file = target
    tmp_dir: tempfile.TemporaryDirectory[str] | None = None
    if dry_run:
        tmp_dir = tempfile.TemporaryDirectory()
        work_file = Path(tmp_dir.name) / target.name
        work_file.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")

    try:
        applied = 0
        for edit in edits:
            pattern = edit.get("pattern") or edit.get("search")
            rewrite = edit.get("rewrite") if "rewrite" in edit else edit.get("replace")
            if not isinstance(pattern, str) or not isinstance(rewrite, str):
                raise ValueError("ast-grep edits require string 'pattern'/'rewrite' (or 'search'/'replace')")
            proc = subprocess.run(
                [ast_grep_bin, "run", "--pattern", pattern, "--rewrite", rewrite, "--update-all", str(work_file)],
                cwd=str(workspace_root),
                capture_output=True,
                text=True,
                check=False,
            )
            if proc.returncode not in (0, 1):
                raise RuntimeError((proc.stderr or proc.stdout or "ast-grep failed").strip())
            applied += 1
        return work_file.read_text(encoding="utf-8"), applied
    finally:
        if tmp_dir is not None:
            tmp_dir.cleanup()


def _path_matches_any(rel_posix: str, patterns: list[str]) -> bool:
    norm = rel_posix.lstrip("./")
    for raw in patterns:
        pat = raw.strip().lstrip("./").rstrip("/")
        if not pat:
            continue
        if norm == pat or norm.startswith(pat + "/") or fnmatch.fnmatch(norm, pat):
            return True
    return False


def _load_active_checkpoint_guards(
    workspace_root: Path,
    task_id: str | None = None,
) -> tuple[list[str], list[str]]:
    """Collect locked_test_paths (active tasks) and allowed_write_scope (explicit task_id)."""
    checkpoints_dir = workspace_root / ".brickai" / "checkpoints"
    if not checkpoints_dir.is_dir():
        return [], []

    locked: list[str] = []
    allowed_scope: list[str] = []
    paths = (
        [checkpoints_dir / f"{task_id}.json"]
        if task_id
        else sorted(checkpoints_dir.glob("*.json"))
    )
    for cp_path in paths:
        if not cp_path.is_file():
            continue
        try:
            data = json.loads(cp_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        if task_id is None and data.get("status") != "in_progress":
            continue
        cp_locked = data.get("locked_test_paths", [])
        if isinstance(cp_locked, list):
            locked.extend(p for p in cp_locked if isinstance(p, str))
        if task_id is not None:
            cp_scope = data.get("allowed_write_scope", [])
            if isinstance(cp_scope, list):
                allowed_scope.extend(p for p in cp_scope if isinstance(p, str))
    return locked, allowed_scope


def _check_checkpoint_guards(
    target: Path,
    workspace_root: Path,
    *,
    task_id: str | None = None,
    locked_test_paths: list[str] | None = None,
) -> dict[str, Any] | None:
    """Block edits to locked contract tests (Immutability Guard) or out-of-scope files."""
    try:
        rel_posix = target.relative_to(workspace_root).as_posix()
    except ValueError:
        return None

    cp_locked, allowed_scope = _load_active_checkpoint_guards(workspace_root, task_id=task_id)
    all_locked = [*(locked_test_paths or []), *cp_locked]
    if all_locked and _path_matches_any(rel_posix, all_locked):
        return _error(
            "LOCKED_TEST_VIOLATION",
            f"Refusing to modify locked contract test '{rel_posix}'.",
            locked_file=rel_posix,
            remediation="Do not modify locked contract tests. Revert test edits or emit a SPEC_DISPUTE.",
        )

    if task_id is not None and allowed_scope and not _path_matches_any(rel_posix, allowed_scope):
        return _error(
            "OUTSIDE_WRITE_SCOPE",
            f"Target '{rel_posix}' is outside allowed_write_scope for task '{task_id}'.",
            allowed_write_scope=allowed_scope,
            remediation="Stay within the step's allowed_write_scope or update the checkpoint plan.",
        )
    return None


def apply_patch(
    file_path: str | Path,
    edits: list[dict[str, str]] | None = None,
    mode: str = "search_replace",
    full_content: str | None = None,
    force_full_rewrite: bool = False,
    dry_run: bool = False,
    run_autofix: bool = True,
    old_symbol: str | None = None,
    new_symbol: str | None = None,
    root: str | Path | None = None,
    task_id: str | None = None,
    locked_test_paths: list[str] | None = None,
) -> dict[str, Any]:
    """Apply a surgical edit, full write (<=80 lines), or AST codemod within workspace."""
    try:
        target, workspace_root = resolve_within_root(file_path, root)
    except ValueError as exc:
        return _error("PATH_OUTSIDE_WORKSPACE", str(exc))

    guard_err = _check_checkpoint_guards(
        target,
        workspace_root,
        task_id=task_id,
        locked_test_paths=locked_test_paths,
    )
    if guard_err is not None:
        return guard_err

    original_text = ""
    file_exists = target.is_file()
    if file_exists:
        original_text = target.read_text(encoding="utf-8")

    # Full-file rewrite path and >80-line guard
    if full_content is not None:
        if file_exists and len(original_text.splitlines()) > MAX_FULL_REWRITE_LINES and not force_full_rewrite:
            return _error(
                "FULL_REWRITE_BANNED",
                f"Refusing full rewrite of '{target}' ({len(original_text.splitlines())} lines > {MAX_FULL_REWRITE_LINES}).",
                remediation="Use SEARCH/REPLACE blocks via edits=[{search, replace}]",
            )
        new_text = full_content
        edits_applied = 1
        effective_mode = "full_write"
    elif mode == "search_replace":
        if not file_exists:
            return _error("FILE_NOT_FOUND", f"Target file does not exist: {target}")
        if not edits:
            return _error("INVALID_EDITS", "search_replace mode requires non-empty edits=[{search, replace}]")

        current_text = original_text
        edits_applied = 0
        for idx, edit in enumerate(edits):
            if not isinstance(edit, dict):
                return _error("INVALID_EDITS", f"Edit at index {idx} must be a dict")
            search = edit.get("search")
            replace = edit.get("replace")
            if not isinstance(search, str) or not search or not isinstance(replace, str):
                return _error("INVALID_EDITS", f"Edit at index {idx} must have non-empty string 'search' and string 'replace'")

            count = current_text.count(search)
            if count == 0:
                return _error(
                    "PATCH_MISMATCH",
                    f"Search block at index {idx} did not match any text in '{target}'.",
                    hint=_nearest_hint(current_text, search, target.suffix.lower()),
                )
            if count > 1:
                return _error(
                    "AMBIGUOUS_MATCH",
                    f"Search block at index {idx} matched {count} times; provide more context.",
                    match_count=count,
                )
            current_text = current_text.replace(search, replace, 1)
            edits_applied += 1

        new_text = current_text
        effective_mode = "search_replace"
    elif mode == "ast_codemod":
        if not file_exists:
            return _error("FILE_NOT_FOUND", f"Target file does not exist: {target}")

        ast_grep_bin = shutil.which("ast-grep") or shutil.which("sg")
        if ast_grep_bin and edits and not old_symbol:
            try:
                new_text, edits_applied = _run_ast_grep(ast_grep_bin, target, edits, dry_run, workspace_root)
            except (ValueError, RuntimeError) as exc:
                return _error("CODEMOD_FAILED", str(exc))
            effective_mode = "ast_codemod"
        elif target.suffix.lower() == ".py" and old_symbol is not None and new_symbol is not None:
            if not old_symbol.isidentifier():
                return _error("INVALID_SYMBOL", f"Invalid old_symbol: '{old_symbol}'")
            if not new_symbol.isidentifier() or keyword.iskeyword(new_symbol):
                return _error("INVALID_SYMBOL", f"Invalid new_symbol: '{new_symbol}'")
            try:
                new_text, edits_applied = _rename_python_symbol(original_text, old_symbol, new_symbol)
            except SyntaxError as exc:
                return _error("SYNTAX_ERROR", f"Cannot parse Python file: {exc.msg}", line=exc.lineno)
            except LookupError as exc:
                return _error("SYMBOL_NOT_FOUND", str(exc))
            effective_mode = "ast_codemod"
        else:
            return _error(
                "UNSUPPORTED_CODEMOD",
                "ast_codemod requires old_symbol/new_symbol on .py files or ast-grep with pattern/rewrite edits.",
            )
    else:
        return _error("INVALID_MODE", f"Unsupported patch mode: '{mode}'")

    autofix_result: dict[str, Any] | None = None
    if not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        # ast_codemod via ast-grep already wrote when not dry_run, but writing new_text keeps behavior uniform.
        target.write_text(new_text, encoding="utf-8")
        if run_autofix:
            autofix_result = autofix_files([target], root=workspace_root)

    return {
        "ok": True,
        "file": str(target),
        "mode": effective_mode,
        "dry_run": dry_run,
        "changed": new_text != original_text,
        "edits_applied": edits_applied,
        "autofix": autofix_result,
        "preview": new_text if dry_run else None,
    }
