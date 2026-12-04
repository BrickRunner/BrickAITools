"""AST and symbol-map extraction for compact codebase context."""

from __future__ import annotations

import ast
import fnmatch
import re
from pathlib import Path

from brickai.core.paths import repo_root

SUPPORTED_EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".rs", ".sql"}

ALWAYS_EXCLUDED_DIRS = {
    "node_modules",
    ".venv",
    "dist",
    ".git",
    "__pycache__",
    ".brickai",
}

ALWAYS_EXCLUDED_PREFIXES = ("evaluation/runs/",)

ENTRYPOINT_NAMES = {
    "cli.py",
    "main.py",
    "app.py",
    "index.ts",
    "index.tsx",
    "index.js",
    "server.py",
}

try:  # pragma: no cover - optional dependency
    import tree_sitter as _tree_sitter  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional dependency
    _tree_sitter = None


def _estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _format_py_signature(node: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    args_src = ast.unparse(node.args)
    ret_src = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    return f"{prefix} {node.name}({args_src}){ret_src}"


def _extract_python_symbols(source: str, filename: str) -> list[dict]:
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError:
        return []

    symbols: list[dict] = []

    def visit_block(body: list[ast.stmt], is_top_level: bool = False) -> None:
        for node in body:
            end_line = getattr(node, "end_lineno", None) or node.lineno
            if is_top_level and isinstance(node, ast.Import):
                names = [
                    f"{alias.name} as {alias.asname}" if alias.asname else alias.name
                    for alias in node.names
                ]
                symbols.append(
                    {
                        "kind": "import",
                        "name": ", ".join(alias.name for alias in node.names),
                        "signature": f"import {', '.join(names)}",
                        "start_line": node.lineno,
                        "end_line": end_line,
                    }
                )
            elif is_top_level and isinstance(node, ast.ImportFrom):
                mod = "." * node.level + (node.module or "")
                names = [
                    f"{alias.name} as {alias.asname}" if alias.asname else alias.name
                    for alias in node.names
                ]
                symbols.append(
                    {
                        "kind": "import",
                        "name": mod or ", ".join(alias.name for alias in node.names),
                        "signature": f"from {mod} import {', '.join(names)}",
                        "start_line": node.lineno,
                        "end_line": end_line,
                    }
                )
            elif isinstance(node, ast.ClassDef):
                bases = [ast.unparse(base) for base in node.bases]
                sig = (
                    f"class {node.name}({', '.join(bases)})"
                    if bases
                    else f"class {node.name}"
                )
                symbols.append(
                    {
                        "kind": "class",
                        "name": node.name,
                        "signature": sig,
                        "start_line": node.lineno,
                        "end_line": end_line,
                    }
                )
                visit_block(node.body, is_top_level=False)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                symbols.append(
                    {
                        "kind": kind,
                        "name": node.name,
                        "signature": _format_py_signature(node),
                        "start_line": node.lineno,
                        "end_line": end_line,
                    }
                )
                visit_block(node.body, is_top_level=False)

    visit_block(tree.body, is_top_level=True)
    return symbols


def _find_brace_end(lines: list[str], start_idx: int) -> int:
    """Find 1-based end line for a brace-delimited block starting at 0-based start_idx."""
    depth = 0
    seen_open = False
    for idx in range(start_idx, len(lines)):
        line = lines[idx]
        in_single = False
        in_double = False
        escaped = False
        for ch in line:
            if escaped:
                escaped = False
                continue
            if ch == "\\":
                escaped = True
                continue
            if ch == "'" and not in_double:
                in_single = not in_single
                continue
            if ch == '"' and not in_single:
                in_double = not in_double
                continue
            if in_single or in_double:
                continue
            if ch == "{":
                depth += 1
                seen_open = True
            elif ch == "}":
                depth -= 1
                if seen_open and depth <= 0:
                    return idx + 1
        if idx == start_idx and not seen_open and line.rstrip().endswith(";"):
            return idx + 1
    return start_idx + 1


def _find_sql_end(lines: list[str], start_idx: int) -> int:
    for idx in range(start_idx, len(lines)):
        if ";" in lines[idx]:
            return idx + 1
    return start_idx + 1


_TS_JS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"^\s*(?:export\s+(?:default\s+)?)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\([^)]*\)"
        ),
        "function",
    ),
    (
        re.compile(
            r"^\s*(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)"
        ),
        "class",
    ),
    (
        re.compile(r"^\s*(?:export\s+)?interface\s+([A-Za-z_$][\w$]*)"),
        "interface",
    ),
    (
        re.compile(r"^\s*(?:export\s+)?type\s+([A-Za-z_$][\w$]*)\s*="),
        "type",
    ),
    (
        re.compile(
            r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=]+)?=\s*(?:async\s+)?\([^)]*\)\s*=>"
        ),
        "function",
    ),
    (
        re.compile(
            r"^\s*(?:app|router)\.(get|post|put|patch|delete|options|head)\(\s*['\"]([^'\"]+)['\"]"
        ),
        "route",
    ),
]

_GO_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(r"^\s*func\s+(?:\([^)]+\)\s+)?([A-Za-z_]\w*)\s*\([^)]*\)"),
        "function",
    ),
    (re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+struct\b"), "struct"),
    (re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+interface\b"), "interface"),
]

_RS_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)\s*(?:<[^>]*>)?\s*\([^)]*\)"
        ),
        "function",
    ),
    (
        re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?struct\s+([A-Za-z_]\w*)"),
        "struct",
    ),
    (
        re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?enum\s+([A-Za-z_]\w*)"),
        "enum",
    ),
    (
        re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?trait\s+([A-Za-z_]\w*)"),
        "trait",
    ),
    (
        re.compile(r"^\s*impl(?:<[^>]*>)?\s+([A-Za-z_]\w*(?:\s+for\s+[A-Za-z_]\w*)?)"),
        "impl",
    ),
]

_SQL_PATTERN = re.compile(
    r"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:TEMP(?:ORARY)?\s+)?"
    r"(TABLE|VIEW|MATERIALIZED\s+VIEW|FUNCTION|PROCEDURE|INDEX|TRIGGER)"
    r"\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][\w.\"]*)",
    re.IGNORECASE,
)


def _extract_regex_symbols(source: str, suffix: str) -> list[dict]:
    lines = source.splitlines()
    symbols: list[dict] = []

    if suffix == ".sql":
        for idx, line in enumerate(lines):
            match = _SQL_PATTERN.match(line)
            if match:
                kind = re.sub(r"\s+", "_", match.group(1).strip().lower())
                name = match.group(2).strip('"')
                symbols.append(
                    {
                        "kind": kind,
                        "name": name,
                        "signature": line.strip().rstrip("{").strip(),
                        "start_line": idx + 1,
                        "end_line": _find_sql_end(lines, idx),
                    }
                )
        return symbols

    if suffix in {".ts", ".tsx", ".js", ".jsx"}:
        patterns = _TS_JS_PATTERNS
    elif suffix == ".go":
        patterns = _GO_PATTERNS
    elif suffix == ".rs":
        patterns = _RS_PATTERNS
    else:
        return []

    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped or stripped.startswith(("//", "/*", "*")):
            continue
        for pattern, kind in patterns:
            match = pattern.match(line)
            if not match:
                continue
            if kind == "route":
                name = f"{match.group(1).upper()} {match.group(2)}"
            else:
                name = match.group(1)
                if (
                    suffix in {".tsx", ".jsx"}
                    and kind == "function"
                    and name[:1].isupper()
                ):
                    kind = "component"
            signature = stripped.rstrip("{").strip()
            symbols.append(
                {
                    "kind": kind,
                    "name": name,
                    "signature": signature,
                    "start_line": idx + 1,
                    "end_line": _find_brace_end(lines, idx),
                }
            )
            break

    return symbols


def extract_symbols(file_path: Path | str) -> list[dict]:
    """Extract symbols and line ranges from a supported source file."""
    path = Path(file_path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS or not path.is_file():
        return []

    try:
        source = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []

    if suffix == ".py":
        return _extract_python_symbols(source, str(path))

    # Optional tree-sitter hook; deterministic regex extractor is the guaranteed fallback.
    if _tree_sitter is not None:  # pragma: no cover - optional dependency
        pass

    return _extract_regex_symbols(source, suffix)


def _load_gitignore_patterns(root: Path) -> list[str]:
    gitignore = root / ".gitignore"
    if not gitignore.is_file():
        return []
    patterns: list[str] = []
    for raw_line in gitignore.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        patterns.append(line)
    return patterns


def _is_excluded(rel_posix: str, gitignore_patterns: list[str]) -> bool:
    parts = rel_posix.split("/")
    if any(part in ALWAYS_EXCLUDED_DIRS for part in parts):
        return True
    if any(rel_posix.startswith(prefix) or rel_posix == prefix.rstrip("/") for prefix in ALWAYS_EXCLUDED_PREFIXES):
        return True

    basename = parts[-1]
    for pattern in gitignore_patterns:
        anchored = pattern.startswith("/")
        clean = pattern.lstrip("/")
        if clean.endswith("/"):
            dir_pat = clean.rstrip("/")
            if anchored:
                if rel_posix.startswith(dir_pat + "/") or rel_posix == dir_pat:
                    return True
            else:
                if any(fnmatch.fnmatch(part, dir_pat) for part in parts[:-1]) or fnmatch.fnmatch(rel_posix, dir_pat + "/*"):
                    return True
        else:
            if anchored:
                if fnmatch.fnmatch(rel_posix, clean):
                    return True
            else:
                if fnmatch.fnmatch(basename, clean) or fnmatch.fnmatch(rel_posix, clean):
                    return True
    return False


def _file_priority(rel_posix: str) -> int:
    basename = rel_posix.rsplit("/", 1)[-1]
    if basename in ENTRYPOINT_NAMES:
        return 0
    if rel_posix.startswith("brickai/core/") or rel_posix.startswith("src/"):
        return 1
    if (
        rel_posix.startswith("tests/")
        or rel_posix.startswith("test/")
        or basename.startswith("test_")
        or basename.endswith(("_test.py", ".test.ts", ".spec.ts", ".test.js", ".spec.js"))
    ):
        return 3
    return 2


def _render_file_block(rel_posix: str, symbols: list[dict]) -> str:
    lines = [f"## {rel_posix}"]
    for sym in symbols:
        lines.append(f"L{sym['start_line']}-L{sym['end_line']}: {sym['signature']}")
    return "\n".join(lines)


def build_symbol_map(
    root: str | Path | None = None,
    max_tokens: int = 4000,
    target_files: list[str] | None = None,
) -> dict:
    """Build a prioritized, token-budgeted symbol map for the repository."""
    root_path = Path(root).resolve() if root is not None else repo_root()
    gitignore_patterns = _load_gitignore_patterns(root_path)

    candidates: list[tuple[int, str, Path]] = []
    if target_files is not None:
        for item in target_files:
            candidate = Path(item)
            if not candidate.is_absolute():
                candidate = (root_path / candidate).resolve()
            else:
                candidate = candidate.resolve()
            if not candidate.is_file() or candidate.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            try:
                rel_posix = candidate.relative_to(root_path).as_posix()
            except ValueError:
                rel_posix = candidate.as_posix()
            if _is_excluded(rel_posix, gitignore_patterns):
                continue
            candidates.append((_file_priority(rel_posix), rel_posix, candidate))
    else:
        for path in root_path.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTENSIONS:
                continue
            rel_posix = path.relative_to(root_path).as_posix()
            if _is_excluded(rel_posix, gitignore_patterns):
                continue
            candidates.append((_file_priority(rel_posix), rel_posix, path))

    candidates.sort(key=lambda item: (item[0], item[1]))
    total_files = len(candidates)

    included_files: list[dict] = []
    rendered_blocks: list[str] = []
    current_text = ""

    for priority, rel_posix, path in candidates:
        symbols = extract_symbols(path)
        block = _render_file_block(rel_posix, symbols)
        candidate_text = f"{current_text}\n\n{block}" if current_text else block
        if _estimate_tokens(candidate_text) <= max_tokens:
            current_text = candidate_text
            rendered_blocks.append(block)
            included_files.append(
                {
                    "path": rel_posix,
                    "priority": priority,
                    "symbol_count": len(symbols),
                    "symbols": symbols,
                }
            )
            continue

        # If nothing fits yet and budget is tight, include a truncated slice of the first file.
        if not included_files and max_tokens > 0:
            fitted_symbols: list[dict] = []
            for sym in symbols:
                trial_block = _render_file_block(rel_posix, fitted_symbols + [sym])
                if _estimate_tokens(trial_block) > max_tokens:
                    break
                fitted_symbols.append(sym)
            if fitted_symbols:
                trial_block = _render_file_block(rel_posix, fitted_symbols)
                current_text = trial_block
                rendered_blocks.append(trial_block)
                included_files.append(
                    {
                        "path": rel_posix,
                        "priority": priority,
                        "symbol_count": len(fitted_symbols),
                        "symbols": fitted_symbols,
                    }
                )
        break

    estimated_tokens = _estimate_tokens(current_text) if current_text else 0
    return {
        "root": str(root_path),
        "total_files": total_files,
        "included_files": len(included_files),
        "estimated_tokens": estimated_tokens,
        "max_tokens": max_tokens,
        "files": included_files,
        "rendered": current_text,
    }
