"""AST and symbol-map extraction for compact codebase context."""

from __future__ import annotations

from bisect import bisect_right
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


def _format_py_decorator(dec: ast.expr, source: str) -> str:
    segment = ast.get_source_segment(source, dec) if source else None
    if segment is not None and "\n" not in segment and "#" not in segment:
        rendered = segment.strip()
    else:
        rendered = ast.unparse(dec).strip()
    if len(rendered) > 100:
        rendered = rendered[:97] + "..."
    return f"@{rendered}"


def _format_py_decorators(decorator_list: list[ast.expr], source: str) -> str:
    if not decorator_list:
        return ""
    parts = [_format_py_decorator(dec, source) for dec in decorator_list]
    if len(parts) > 3:
        return " ".join(parts[:3]) + f" (+{len(parts) - 3})"
    return " ".join(parts)


def _format_py_signature(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    source: str = "",
) -> str:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    args_src = ast.unparse(node.args)
    ret_src = f" -> {ast.unparse(node.returns)}" if node.returns is not None else ""
    base = f"{prefix} {node.name}({args_src}){ret_src}"
    dec_prefix = _format_py_decorators(node.decorator_list, source)
    return f"{dec_prefix} {base}" if dec_prefix else base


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
                start_line = min([d.lineno for d in node.decorator_list] + [node.lineno])
                bases = [ast.unparse(base) for base in node.bases]
                base_sig = (
                    f"class {node.name}({', '.join(bases)})"
                    if bases
                    else f"class {node.name}"
                )
                dec_prefix = _format_py_decorators(node.decorator_list, source)
                sig = f"{dec_prefix} {base_sig}" if dec_prefix else base_sig
                symbols.append(
                    {
                        "kind": "class",
                        "name": node.name,
                        "signature": sig,
                        "start_line": start_line,
                        "end_line": end_line,
                    }
                )
                visit_block(node.body, is_top_level=False)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start_line = min([d.lineno for d in node.decorator_list] + [node.lineno])
                kind = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                symbols.append(
                    {
                        "kind": kind,
                        "name": node.name,
                        "signature": _format_py_signature(node, source),
                        "start_line": start_line,
                        "end_line": end_line,
                    }
                )
                visit_block(node.body, is_top_level=False)

    visit_block(tree.body, is_top_level=True)
    return symbols


def _mask_source(source: str, suffix: str) -> tuple[str, str]:
    """Return (code_mask, comment_free) with identical length and newline positions.

    ``code_mask`` masks comments, string/char/raw/regex literals, and template text
    (while preserving ``${...}`` interpolation expressions) so brace and paren
    tracking ignores non-code tokens. ``comment_free`` masks only comments so
    extracted signatures preserve literal values such as route paths.
    """
    n = len(source)
    code_chars = list(source)
    clean_chars = list(source)

    def mask_range(chars: list[str], start: int, end: int) -> None:
        for idx in range(start, end):
            if chars[idx] != "\n":
                chars[idx] = " "

    def find_js_quote_end(start: int, quote: str) -> int | None:
        idx = start + 1
        while idx < n:
            ch = source[idx]
            if ch == "\\":
                idx += 2
                continue
            if ch == "\n":
                return None
            if ch == quote:
                return idx
            idx += 1
        return None

    def find_js_regex_end(start: int) -> int | None:
        # Check preceding non-whitespace character / token in code_chars.
        prev_idx = start - 1
        while prev_idx >= 0 and code_chars[prev_idx].isspace():
            prev_idx -= 1
        if prev_idx >= 0:
            prev_ch = code_chars[prev_idx]
            if prev_ch == "<":
                return None
            if prev_ch.isalnum() or prev_ch in ("_", "$"):
                word_start = prev_idx
                while word_start > 0 and (
                    code_chars[word_start - 1].isalnum()
                    or code_chars[word_start - 1] in ("_", "$")
                ):
                    word_start -= 1
                word = "".join(code_chars[word_start : prev_idx + 1])
                if word not in {
                    "return",
                    "case",
                    "throw",
                    "typeof",
                    "instanceof",
                    "in",
                    "of",
                    "delete",
                    "void",
                    "yield",
                    "await",
                    "new",
                    "else",
                    "do",
                }:
                    return None
            elif prev_ch in (")", "]"):
                return None
            elif prev_ch in ("+", "-") and prev_idx > 0 and code_chars[prev_idx - 1] == prev_ch:
                return None

        idx = start + 1
        in_class = False
        while idx < n:
            ch = source[idx]
            if ch == "\n":
                return None
            if ch == "\\":
                idx += 2
                continue
            if ch == "[":
                in_class = True
            elif ch == "]" and in_class:
                in_class = False
            elif ch == "/" and not in_class:
                return idx
            idx += 1
        return None

    is_js = suffix in {".ts", ".tsx", ".js", ".jsx"}
    is_go = suffix == ".go"
    is_rs = suffix == ".rs"

    stack: list[dict[str, int | str]] = [{"mode": "code", "brace_depth": 0}]
    i = 0
    while i < n:
        top = stack[-1]
        mode = top["mode"]

        if mode == "template":
            ch = source[i]
            if ch == "\\":
                end = min(n, i + 2)
                mask_range(code_chars, i, end)
                i = end
                continue
            if source[i : i + 2] == "${":
                stack.append({"mode": "expr", "brace_depth": 1})
                i += 2
                continue
            if ch == "`":
                stack.pop()
                i += 1
                continue
            if ch != "\n":
                code_chars[i] = " "
            i += 1
            continue

        # "code" or "expr" mode
        ch = source[i]

        # Line comments
        if source[i : i + 2] == "//":
            end = source.find("\n", i)
            if end == -1:
                end = n
            mask_range(code_chars, i, end)
            mask_range(clean_chars, i, end)
            i = end
            continue

        # Block comments (nested in Rust)
        if source[i : i + 2] == "/*":
            end = i + 2
            if is_rs:
                depth = 1
                while end < n and depth > 0:
                    if source[end : end + 2] == "/*":
                        depth += 1
                        end += 2
                    elif source[end : end + 2] == "*/":
                        depth -= 1
                        end += 2
                    else:
                        end += 1
            else:
                close = source.find("*/", i + 2)
                end = (close + 2) if close != -1 else n
            mask_range(code_chars, i, end)
            mask_range(clean_chars, i, end)
            i = end
            continue

        if is_js:
            if ch == "`":
                stack.append({"mode": "template", "brace_depth": 0})
                i += 1
                continue
            if ch in ('"', "'"):
                end_quote = find_js_quote_end(i, ch)
                if end_quote is not None:
                    mask_range(code_chars, i + 1, end_quote)
                    i = end_quote + 1
                    continue
                # Unclosed quote on same line (e.g. JSX text apostrophe "Don't")
                i += 1
                continue
            if ch == "/":
                end_re = find_js_regex_end(i)
                if end_re is not None:
                    mask_range(code_chars, i + 1, end_re)
                    i = end_re + 1
                    continue

        elif is_go:
            if ch == "`":
                close_bt = source.find("`", i + 1)
                end_bt = close_bt if close_bt != -1 else n
                mask_range(code_chars, i + 1, end_bt)
                i = (close_bt + 1) if close_bt != -1 else n
                continue
            if ch in ('"', "'"):
                end_quote = find_js_quote_end(i, ch)
                if end_quote is not None:
                    mask_range(code_chars, i + 1, end_quote)
                    i = end_quote + 1
                    continue
                i += 1
                continue

        elif is_rs:
            # Rust raw strings: r"...", r#"..."#, br#"..."#, cr#"..."#
            if ch in ("r", "b", "c") and (
                i == 0 or not (source[i - 1].isalnum() or source[i - 1] == "_")
            ):
                r_pos = i + 1 if ch in ("b", "c") and i + 1 < n and source[i + 1] == "r" else (i if ch == "r" else -1)
                if r_pos != -1:
                    hash_pos = r_pos + 1
                    while hash_pos < n and source[hash_pos] == "#":
                        hash_pos += 1
                    if hash_pos < n and source[hash_pos] == '"':
                        hashes = hash_pos - (r_pos + 1)
                        closing = '"' + ("#" * hashes)
                        close_raw = source.find(closing, hash_pos + 1)
                        end_raw = close_raw if close_raw != -1 else n
                        mask_range(code_chars, hash_pos + 1, end_raw)
                        i = (close_raw + len(closing)) if close_raw != -1 else n
                        continue

            if ch == '"':
                idx = i + 1
                while idx < n:
                    if source[idx] == "\\":
                        idx += 2
                        continue
                    if source[idx] == '"':
                        break
                    idx += 1
                end_str = idx if idx < n else n
                mask_range(code_chars, i + 1, end_str)
                i = (idx + 1) if idx < n else n
                continue

            if ch == "'":
                if i + 1 < n and source[i + 1] == "\\":
                    end_char = find_js_quote_end(i, "'")
                    if end_char is not None:
                        mask_range(code_chars, i + 1, end_char)
                        i = end_char + 1
                        continue
                elif i + 2 < n and source[i + 1] not in ("'", "\n") and source[i + 2] == "'":
                    mask_range(code_chars, i + 1, i + 2)
                    i += 3
                    continue
                # Otherwise it's a Rust lifetime ('a, 'static, '_)
                i += 1
                continue

        if mode == "expr":
            if ch == "{":
                top["brace_depth"] = int(top["brace_depth"]) + 1
            elif ch == "}":
                new_depth = int(top["brace_depth"]) - 1
                top["brace_depth"] = new_depth
                if new_depth <= 0:
                    stack.pop()

        i += 1

    return "".join(code_chars), "".join(clean_chars)


def _skip_ws(text: str, pos: int, limit: int) -> int:
    while pos < limit and text[pos].isspace():
        pos += 1
    return pos


def _find_matching(
    code_mask: str, open_pos: int, open_ch: str, close_ch: str, limit: int
) -> int | None:
    if open_pos >= limit or code_mask[open_pos] != open_ch:
        return None
    depth = 0
    for idx in range(open_pos, limit):
        ch = code_mask[idx]
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
            if depth == 0:
                return idx
    return None


def _skip_angle(code_mask: str, open_pos: int, limit: int) -> int | None:
    if open_pos >= limit or code_mask[open_pos] != "<":
        return None
    angle_depth = 0
    paren_depth = 0
    bracket_depth = 0
    brace_depth = 0
    for idx in range(open_pos, limit):
        ch = code_mask[idx]
        if ch == "(":
            paren_depth += 1
        elif ch == ")":
            paren_depth = max(0, paren_depth - 1)
        elif ch == "[":
            bracket_depth += 1
        elif ch == "]":
            bracket_depth = max(0, bracket_depth - 1)
        elif ch == "{":
            if angle_depth > 0 and paren_depth == 0 and bracket_depth == 0 and brace_depth == 0:
                # Hit body brace before closing generics -> abort generic scan.
                return None
            brace_depth += 1
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
        elif ch == ";" and paren_depth == 0 and bracket_depth == 0 and brace_depth == 0:
            return None
        elif ch == "<" and paren_depth == 0 and bracket_depth == 0 and brace_depth == 0:
            angle_depth += 1
        elif ch == ">" and paren_depth == 0 and bracket_depth == 0 and brace_depth == 0:
            if idx > open_pos and code_mask[idx - 1] in ("-", "="):
                continue
            angle_depth -= 1
            if angle_depth == 0:
                return idx
    return None


def _is_statement_start(code_mask: str, pos: int, block_start: int) -> bool:
    idx = pos - 1
    while idx >= block_start and code_mask[idx] in (" ", "\t", "\r"):
        idx -= 1
    if idx < block_start:
        return True
    return code_mask[idx] in ("\n", ";", "{", "}")


def _clean_signature(comment_free: str, start_pos: int, end_pos: int) -> str:
    return re.sub(r"\s+", " ", comment_free[start_pos:end_pos]).strip()


def _strip_angle_generics(text: str) -> str:
    out: list[str] = []
    depth = 0
    for idx, ch in enumerate(text):
        if ch == "<":
            depth += 1
        elif ch == ">" and depth > 0:
            if idx > 0 and text[idx - 1] in ("-", "="):
                continue
            depth -= 1
        elif depth == 0:
            out.append(ch)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def _scan_ts_header_to_body(
    code_mask: str, pos: int, limit: int, *, allow_asi_end: bool = True
) -> tuple[int | None, int | None, int]:
    """Scan TS/JS header after params to body '{', ';', or ASI end.

    Returns (body_open_pos, body_close_pos, decl_end_pos).
    """
    paren = 0
    bracket = 0
    seen_colon = False
    i = pos
    last_non_ws = pos - 1
    while i < limit:
        ch = code_mask[i]
        if ch == "(":
            paren += 1
            last_non_ws = i
        elif ch == ")":
            paren = max(0, paren - 1)
            last_non_ws = i
        elif ch == "[":
            bracket += 1
            last_non_ws = i
        elif ch == "]":
            bracket = max(0, bracket - 1)
            last_non_ws = i
        elif paren == 0 and bracket == 0:
            if ch == ":" and not seen_colon:
                seen_colon = True
                last_non_ws = i
            elif ch == "{":
                close_b = _find_matching(code_mask, i, "{", "}", limit)
                if seen_colon and close_b is not None:
                    after = _skip_ws(code_mask, close_b + 1, limit)
                    if after < limit and code_mask[after] in ("{", "|", "&", ";"):
                        i = close_b + 1
                        last_non_ws = close_b
                        continue
                end_pos = close_b if close_b is not None else i
                return i, close_b, end_pos
            elif ch == ";":
                return None, None, i
            elif ch == "\n" and allow_asi_end:
                prev_ch = code_mask[last_non_ws] if last_non_ws >= pos else ""
                nxt = _skip_ws(code_mask, i + 1, limit)
                nxt_ch = code_mask[nxt] if nxt < limit else ""
                if prev_ch not in (":", "|", "&", ",", "(", "[", "<", "=") and nxt_ch not in (
                    "{",
                    "|",
                    "&",
                ):
                    return None, None, max(pos, last_non_ws)
            elif not ch.isspace():
                last_non_ws = i
        i += 1
    return None, None, max(pos, last_non_ws)


def _scan_ts_arrow_end(code_mask: str, body_pos: int, limit: int) -> tuple[int, int | None]:
    """Find end position of an arrow body after '=>' at body_pos."""
    ch = code_mask[body_pos] if body_pos < limit else ""
    if ch == "{":
        close_b = _find_matching(code_mask, body_pos, "{", "}", limit)
        if close_b is None:
            return body_pos, None
        after = close_b + 1
        while after < limit and code_mask[after] in (" ", "\t"):
            after += 1
        end_pos = after if (after < limit and code_mask[after] == ";") else close_b
        return end_pos, close_b
    if ch == "(":
        close_p = _find_matching(code_mask, body_pos, "(", ")", limit)
        if close_p is None:
            return body_pos, None
        after = close_p + 1
        while after < limit and code_mask[after] in (" ", "\t"):
            after += 1
        end_pos = after if (after < limit and code_mask[after] == ";") else close_p
        return end_pos, None

    paren = 0
    bracket = 0
    brace = 0
    i = body_pos
    last_non_ws = body_pos
    while i < limit:
        c = code_mask[i]
        if c == "(":
            paren += 1
        elif c == ")":
            paren = max(0, paren - 1)
        elif c == "[":
            bracket += 1
        elif c == "]":
            bracket = max(0, bracket - 1)
        elif c == "{":
            brace += 1
        elif c == "}":
            brace = max(0, brace - 1)
        elif paren == 0 and bracket == 0 and brace == 0:
            if c == ";":
                return i, None
            if c == "\n":
                prev_ch = code_mask[last_non_ws] if last_non_ws >= body_pos else ""
                nxt = _skip_ws(code_mask, i + 1, limit)
                nxt_ch = code_mask[nxt] if nxt < limit else ""
                if prev_ch not in ("=", "+", "-", "*", "/", "|", "&", "?", ":", ",", ".") and nxt_ch not in (
                    ".",
                    "?",
                    ":",
                ):
                    return last_non_ws, None
        if not c.isspace():
            last_non_ws = i
        i += 1
    return last_non_ws, None


def _scan_ts_type_end(code_mask: str, pos: int, limit: int) -> int:
    paren = 0
    bracket = 0
    brace = 0
    i = pos
    last_non_ws = pos
    while i < limit:
        c = code_mask[i]
        if c == "(":
            paren += 1
        elif c == ")":
            paren = max(0, paren - 1)
        elif c == "[":
            bracket += 1
        elif c == "]":
            bracket = max(0, bracket - 1)
        elif c == "{":
            brace += 1
        elif c == "}":
            brace = max(0, brace - 1)
        elif paren == 0 and bracket == 0 and brace == 0:
            if c == ";":
                return i
            if c == "\n":
                prev_ch = code_mask[last_non_ws] if last_non_ws >= pos else ""
                nxt = _skip_ws(code_mask, i + 1, limit)
                nxt_ch = code_mask[nxt] if nxt < limit else ""
                if prev_ch not in ("=", "|", "&", ",", "(", "[", "<", ":") and nxt_ch not in (
                    "|",
                    "&",
                    "?",
                    ":",
                ):
                    return last_non_ws
        if not c.isspace():
            last_non_ws = i
        i += 1
    return last_non_ws


_TS_ROUTE_HEAD_RE = re.compile(
    r"(?:app|router)\.(get|post|put|patch|delete|options|head)\s*\("
)
_TS_ROUTE_PATH_RE = re.compile(r"^\s*(['\"])([^'\"]+)\1")
_TS_FUNC_HEAD_RE = re.compile(
    r"(?:export\s+(?:default\s+)?)?(?:async\s+)?function\b(?:\s*\*)?(?:\s+([A-Za-z_$][\w$]*))?\s*(?=[<(])"
)
_TS_CLASS_HEAD_RE = re.compile(
    r"(?:export\s+(?:default\s+)?)?(?:abstract\s+)?class\s+([A-Za-z_$][\w$]*)\b"
)
_TS_IFACE_HEAD_RE = re.compile(
    r"(?:export\s+)?(?:declare\s+)?interface\s+([A-Za-z_$][\w$]*)\b"
)
_TS_TYPE_HEAD_RE = re.compile(
    r"(?:export\s+)?(?:declare\s+)?type\s+([A-Za-z_$][\w$]*)\b"
)
_TS_VAR_HEAD_RE = re.compile(
    r"(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\b"
)
_TS_METHOD_HEAD_RE = re.compile(
    r"(?:(?:public|private|protected|static|readonly|override|abstract|async|get|set)\s+)*(?:\*\s*)?([A-Za-z_$][\w$]*)\s*(?=[<(])"
)
_TS_FIELD_ARROW_HEAD_RE = re.compile(
    r"(?:(?:public|private|protected|static|readonly|override)\s+)*([A-Za-z_$][\w$]*)\b"
)
_TS_IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*")
_TS_KEYWORDS = frozenset(
    {
        "if",
        "else",
        "for",
        "while",
        "do",
        "switch",
        "case",
        "catch",
        "with",
        "return",
        "throw",
        "typeof",
        "delete",
        "void",
        "await",
        "yield",
        "super",
        "new",
        "import",
        "export",
    }
)


def _find_ts_arrow_from_assign(
    code_mask: str, eq_pos: int, limit: int
) -> tuple[int, int] | None:
    """From '=' of a const/let/var/field declaration, return (arrow_pos, body_pos) if arrow fn."""
    p = _skip_ws(code_mask, eq_pos + 1, limit)
    if p < limit and code_mask[p : p + 5] == "async" and (
        p + 5 == limit or not (code_mask[p + 5].isalnum() or code_mask[p + 5] in ("_", "$"))
    ):
        p = _skip_ws(code_mask, p + 5, limit)
    if p < limit and code_mask[p] == "<":
        end_angle = _skip_angle(code_mask, p, limit)
        if end_angle is None:
            return None
        p = _skip_ws(code_mask, end_angle + 1, limit)
    if p >= limit:
        return None
    if code_mask[p] == "(":
        close_p = _find_matching(code_mask, p, "(", ")", limit)
        if close_p is None:
            return None
        p = _skip_ws(code_mask, close_p + 1, limit)
    else:
        ident_m = _TS_IDENT_RE.match(code_mask, p, limit)
        if not ident_m or ident_m.group(0) in _TS_KEYWORDS:
            return None
        p = _skip_ws(code_mask, ident_m.end(), limit)

    # Scan optional ': ReturnType' up to top-level '=>'
    paren = 0
    bracket = 0
    brace = 0
    angle = 0
    if p < limit and code_mask[p] == ":":
        p += 1
        while p < limit:
            c = code_mask[p]
            if c == "(":
                paren += 1
            elif c == ")":
                paren = max(0, paren - 1)
            elif c == "[":
                bracket += 1
            elif c == "]":
                bracket = max(0, bracket - 1)
            elif c == "{":
                brace += 1
            elif c == "}":
                brace = max(0, brace - 1)
            elif c == "<" and paren == 0 and bracket == 0 and brace == 0:
                angle += 1
            elif c == ">" and paren == 0 and bracket == 0 and brace == 0:
                if code_mask[p - 1 : p + 1] in ("=>", "->"):
                    if code_mask[p - 1 : p + 1] == "=>" and angle == 0:
                        arrow_pos = p - 1
                        body_pos = _skip_ws(code_mask, p + 1, limit)
                        return arrow_pos, body_pos
                elif angle > 0:
                    angle -= 1
            elif c == ";" and paren == 0 and bracket == 0 and brace == 0:
                return None
            p += 1
        return None

    if p + 1 < limit and code_mask[p : p + 2] == "=>":
        body_pos = _skip_ws(code_mask, p + 2, limit)
        return p, body_pos
    return None


def _find_ts_assign_eq(code_mask: str, pos: int, limit: int) -> int | None:
    """Scan optional ': Type' after variable/field name to find assignment '='."""
    p = _skip_ws(code_mask, pos, limit)
    if p >= limit:
        return None
    if code_mask[p] == "=" and code_mask[p : p + 2] not in ("==", "=>"):
        return p
    if code_mask[p] != ":":
        return None

    paren = 0
    bracket = 0
    brace = 0
    angle = 0
    i = p + 1
    while i < limit:
        c = code_mask[i]
        if c == "(":
            paren += 1
        elif c == ")":
            paren = max(0, paren - 1)
        elif c == "[":
            bracket += 1
        elif c == "]":
            bracket = max(0, bracket - 1)
        elif c == "{":
            brace += 1
        elif c == "}":
            brace = max(0, brace - 1)
        elif c == "<" and paren == 0 and bracket == 0 and brace == 0:
            angle += 1
        elif c == ">" and paren == 0 and bracket == 0 and brace == 0:
            if i > 0 and code_mask[i - 1] not in ("=", "-") and angle > 0:
                angle -= 1
        elif paren == 0 and bracket == 0 and brace == 0 and angle == 0:
            if c == "=":
                if code_mask[i : i + 2] in ("==", "=>"):
                    i += 2
                    continue
                if i > 0 and code_mask[i - 1] in ("!", "<", ">"):
                    i += 1
                    continue
                return i
            if c == ";":
                return None
        i += 1
    return None


def _extract_ts_arrow_decl(
    source: str,
    code_mask: str,
    comment_free: str,
    line_starts: list[int],
    suffix: str,
    start_pos: int,
    name_end: int,
    name: str,
    kind: str,
    block_end: int,
    symbols: list[dict],
) -> int | None:
    eq_pos = _find_ts_assign_eq(code_mask, name_end, block_end)
    if eq_pos is None:
        return None
    arrow_info = _find_ts_arrow_from_assign(code_mask, eq_pos, block_end)
    if arrow_info is None:
        return None
    arrow_pos, body_pos = arrow_info
    end_pos, body_close = _scan_ts_arrow_end(code_mask, body_pos, block_end)
    symbols.append(
        {
            "kind": kind,
            "name": name,
            "signature": _clean_signature(comment_free, start_pos, arrow_pos + 2),
            "start_line": bisect_right(line_starts, min(start_pos, max(0, len(source) - 1))),
            "end_line": bisect_right(line_starts, min(end_pos, max(0, len(source) - 1))),
        }
    )
    if body_pos < block_end and code_mask[body_pos] == "{" and body_close is not None:
        _extract_ts_block(
            source,
            code_mask,
            comment_free,
            line_starts,
            suffix,
            body_pos + 1,
            body_close,
            "function",
            symbols,
        )
    return end_pos + 1


def _extract_ts_block(
    source: str,
    code_mask: str,
    comment_free: str,
    line_starts: list[int],
    suffix: str,
    block_start: int,
    block_end: int,
    scope_kind: str,
    symbols: list[dict],
) -> None:
    def line_of(pos: int) -> int:
        return bisect_right(line_starts, min(pos, max(0, len(source) - 1)))

    paren_depth = 0
    bracket_depth = 0
    brace_depth = 0
    i = block_start

    while i < block_end:
        ch = code_mask[i]
        if ch.isspace():
            i += 1
            continue

        at_top_stmt = (
            paren_depth == 0
            and bracket_depth == 0
            and brace_depth == 0
            and _is_statement_start(code_mask, i, block_start)
        )

        if at_top_stmt:
            # Routes can appear at top-level or inside registerRoutes() functions.
            route_m = _TS_ROUTE_HEAD_RE.match(code_mask, i, block_end)
            if route_m:
                open_p = route_m.end() - 1
                close_p = _find_matching(code_mask, open_p, "(", ")", block_end)
                inner_limit = close_p if close_p is not None else block_end
                path_m = _TS_ROUTE_PATH_RE.match(comment_free[open_p + 1 : inner_limit])
                if path_m:
                    end_pos = close_p if close_p is not None else open_p
                    after = end_pos + 1
                    while after < block_end and code_mask[after] in (" ", "\t"):
                        after += 1
                    if after < block_end and code_mask[after] == ";":
                        end_pos = after
                    brace_in_call = code_mask.find("{", open_p + 1, inner_limit)
                    sig_end = brace_in_call if brace_in_call != -1 else (end_pos + 1)
                    symbols.append(
                        {
                            "kind": "route",
                            "name": f"{route_m.group(1).upper()} {path_m.group(2)}",
                            "signature": _clean_signature(comment_free, i, sig_end),
                            "start_line": line_of(i),
                            "end_line": line_of(end_pos),
                        }
                    )
                    i = end_pos + 1
                    continue

            if scope_kind == "top" and ch == "(":
                close_iife = _find_matching(code_mask, i, "(", ")", block_end)
                if close_iife is not None:
                    inner_txt = code_mask[i + 1 : close_iife]
                    if "=>" in inner_txt or re.search(r"\bfunction\b", inner_txt):
                        inner_brace = code_mask.find("{", i + 1, close_iife)
                        if inner_brace != -1:
                            inner_close = _find_matching(
                                code_mask, inner_brace, "{", "}", close_iife
                            )
                            if inner_close is not None:
                                _extract_ts_block(
                                    source,
                                    code_mask,
                                    comment_free,
                                    line_starts,
                                    suffix,
                                    inner_brace + 1,
                                    inner_close,
                                    "top",
                                    symbols,
                                )
                                after = _skip_ws(code_mask, close_iife + 1, block_end)
                                if after < block_end and code_mask[after] == "(":
                                    call_close = _find_matching(
                                        code_mask, after, "(", ")", block_end
                                    )
                                    if call_close is not None:
                                        after = _skip_ws(code_mask, call_close + 1, block_end)
                                if after < block_end and code_mask[after] == ";":
                                    after += 1
                                i = after
                                continue

            if scope_kind in ("top", "function"):
                fn_m = _TS_FUNC_HEAD_RE.match(code_mask, i, block_end)
                if fn_m:
                    name = fn_m.group(1) or "default"
                    p = fn_m.end()
                    if p < block_end and code_mask[p] == "<":
                        end_a = _skip_angle(code_mask, p, block_end)
                        p = _skip_ws(code_mask, end_a + 1, block_end) if end_a is not None else p
                    if p < block_end and code_mask[p] == "(":
                        close_p = _find_matching(code_mask, p, "(", ")", block_end)
                        if close_p is not None:
                            body_open, body_close, end_pos = _scan_ts_header_to_body(
                                code_mask, close_p + 1, block_end
                            )
                            sig_end = body_open if body_open is not None else (end_pos + 1)
                            kind = (
                                "component"
                                if suffix in {".tsx", ".jsx"} and name[:1].isupper()
                                else "function"
                            )
                            symbols.append(
                                {
                                    "kind": kind,
                                    "name": name,
                                    "signature": _clean_signature(comment_free, i, sig_end),
                                    "start_line": line_of(i),
                                    "end_line": line_of(end_pos),
                                }
                            )
                            if body_open is not None and body_close is not None:
                                _extract_ts_block(
                                    source,
                                    code_mask,
                                    comment_free,
                                    line_starts,
                                    suffix,
                                    body_open + 1,
                                    body_close,
                                    "function",
                                    symbols,
                                )
                            i = end_pos + 1
                            continue

                cls_m = _TS_CLASS_HEAD_RE.match(code_mask, i, block_end)
                if cls_m:
                    name = cls_m.group(1)
                    body_open, body_close, end_pos = _scan_ts_header_to_body(
                        code_mask, cls_m.end(), block_end, allow_asi_end=False
                    )
                    if body_open is not None:
                        symbols.append(
                            {
                                "kind": "class",
                                "name": name,
                                "signature": _clean_signature(comment_free, i, body_open),
                                "start_line": line_of(i),
                                "end_line": line_of(end_pos),
                            }
                        )
                        if body_close is not None:
                            _extract_ts_block(
                                source,
                                code_mask,
                                comment_free,
                                line_starts,
                                suffix,
                                body_open + 1,
                                body_close,
                                "class",
                                symbols,
                            )
                        i = end_pos + 1
                        continue

            if scope_kind == "top":

                iface_m = _TS_IFACE_HEAD_RE.match(code_mask, i, block_end)
                if iface_m:
                    name = iface_m.group(1)
                    body_open, _, end_pos = _scan_ts_header_to_body(
                        code_mask, iface_m.end(), block_end, allow_asi_end=False
                    )
                    if body_open is not None:
                        symbols.append(
                            {
                                "kind": "interface",
                                "name": name,
                                "signature": _clean_signature(comment_free, i, body_open),
                                "start_line": line_of(i),
                                "end_line": line_of(end_pos),
                            }
                        )
                        i = end_pos + 1
                        continue

                type_m = _TS_TYPE_HEAD_RE.match(code_mask, i, block_end)
                if type_m:
                    name = type_m.group(1)
                    p = _skip_ws(code_mask, type_m.end(), block_end)
                    if p < block_end and code_mask[p] == "<":
                        end_a = _skip_angle(code_mask, p, block_end)
                        if end_a is not None:
                            p = _skip_ws(code_mask, end_a + 1, block_end)
                    if p < block_end and code_mask[p] == "=" and code_mask[p : p + 2] != "=>":
                        end_pos = _scan_ts_type_end(code_mask, p + 1, block_end)
                        rhs_start = _skip_ws(code_mask, p + 1, end_pos + 1)
                        if rhs_start < block_end and code_mask[rhs_start] == "{":
                            sig = _clean_signature(comment_free, i, rhs_start)
                        else:
                            sig = _clean_signature(comment_free, i, end_pos + 1)
                            if len(sig) > 140:
                                sig = sig[:137] + "..."
                        symbols.append(
                            {
                                "kind": "type",
                                "name": name,
                                "signature": sig,
                                "start_line": line_of(i),
                                "end_line": line_of(end_pos),
                            }
                        )
                        i = end_pos + 1
                        continue

                var_m = _TS_VAR_HEAD_RE.match(code_mask, i, block_end)
                if var_m:
                    name = var_m.group(1)
                    kind = (
                        "component"
                        if suffix in {".tsx", ".jsx"} and name[:1].isupper()
                        else "function"
                    )
                    next_i = _extract_ts_arrow_decl(
                        source,
                        code_mask,
                        comment_free,
                        line_starts,
                        suffix,
                        i,
                        var_m.end(),
                        name,
                        kind,
                        block_end,
                        symbols,
                    )
                    if next_i is not None:
                        i = next_i
                        continue

            elif scope_kind == "class":
                meth_m = _TS_METHOD_HEAD_RE.match(code_mask, i, block_end)
                if meth_m and meth_m.group(1) not in _TS_KEYWORDS:
                    name = meth_m.group(1)
                    p = meth_m.end()
                    if p < block_end and code_mask[p] == "<":
                        end_a = _skip_angle(code_mask, p, block_end)
                        p = _skip_ws(code_mask, end_a + 1, block_end) if end_a is not None else p
                    if p < block_end and code_mask[p] == "(":
                        close_p = _find_matching(code_mask, p, "(", ")", block_end)
                        if close_p is not None:
                            body_open, body_close, end_pos = _scan_ts_header_to_body(
                                code_mask, close_p + 1, block_end
                            )
                            sig_end = body_open if body_open is not None else (end_pos + 1)
                            symbols.append(
                                {
                                    "kind": "method",
                                    "name": name,
                                    "signature": _clean_signature(comment_free, i, sig_end),
                                    "start_line": line_of(i),
                                    "end_line": line_of(end_pos),
                                }
                            )
                            if body_open is not None and body_close is not None:
                                _extract_ts_block(
                                    source,
                                    code_mask,
                                    comment_free,
                                    line_starts,
                                    suffix,
                                    body_open + 1,
                                    body_close,
                                    "function",
                                    symbols,
                                )
                            i = end_pos + 1
                            continue

                field_m = _TS_FIELD_ARROW_HEAD_RE.match(code_mask, i, block_end)
                if field_m and field_m.group(1) not in _TS_KEYWORDS:
                    next_i = _extract_ts_arrow_decl(
                        source,
                        code_mask,
                        comment_free,
                        line_starts,
                        suffix,
                        i,
                        field_m.end(),
                        field_m.group(1),
                        "method",
                        block_end,
                        symbols,
                    )
                    if next_i is not None:
                        i = next_i
                        continue

        if ch == "(":
            paren_depth += 1
        elif ch == ")":
            paren_depth = max(0, paren_depth - 1)
        elif ch == "[":
            bracket_depth += 1
        elif ch == "]":
            bracket_depth = max(0, bracket_depth - 1)
        elif ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
        i += 1


_GO_FUNC_KW_RE = re.compile(r"func\b")
_GO_IDENT_RE = re.compile(r"[A-Za-z_]\w*")
_GO_TYPE_HEAD_RE = re.compile(
    r"type\s+([A-Za-z_]\w*)(?:\s*\[[^\]]*\])?\s+(struct|interface)\b"
)


def _extract_go_symbols(
    source: str,
    code_mask: str,
    comment_free: str,
    line_starts: list[int],
) -> list[dict]:
    symbols: list[dict] = []
    n = len(code_mask)

    def line_of(pos: int) -> int:
        return bisect_right(line_starts, min(pos, max(0, len(source) - 1)))

    paren_depth = 0
    bracket_depth = 0
    brace_depth = 0
    i = 0

    while i < n:
        ch = code_mask[i]
        if ch.isspace():
            i += 1
            continue

        if (
            paren_depth == 0
            and bracket_depth == 0
            and brace_depth == 0
            and _is_statement_start(code_mask, i, 0)
        ):
            if _GO_FUNC_KW_RE.match(code_mask, i, n):
                p = _skip_ws(code_mask, i + 4, n)
                if p < n and code_mask[p] == "(":
                    close_recv = _find_matching(code_mask, p, "(", ")", n)
                    if close_recv is not None:
                        p = _skip_ws(code_mask, close_recv + 1, n)
                    else:
                        p = n
                ident_m = _GO_IDENT_RE.match(code_mask, p, n)
                if ident_m:
                    name = ident_m.group(0)
                    p = _skip_ws(code_mask, ident_m.end(), n)
                    if p < n and code_mask[p] == "[":
                        close_t = _find_matching(code_mask, p, "[", "]", n)
                        if close_t is not None:
                            p = _skip_ws(code_mask, close_t + 1, n)
                    if p < n and code_mask[p] == "(":
                        close_p = _find_matching(code_mask, p, "(", ")", n)
                        if close_p is not None:
                            scan = close_p + 1
                            ret_paren = 0
                            ret_bracket = 0
                            body_open: int | None = None
                            end_pos = close_p
                            last_non_ws = close_p
                            while scan < n:
                                sc = code_mask[scan]
                                if sc == "(":
                                    ret_paren += 1
                                elif sc == ")":
                                    ret_paren = max(0, ret_paren - 1)
                                elif sc == "[":
                                    ret_bracket += 1
                                elif sc == "]":
                                    ret_bracket = max(0, ret_bracket - 1)
                                elif ret_paren == 0 and ret_bracket == 0:
                                    if sc == "{":
                                        # Distinguish inline interface{}/struct{} return type vs body '{'.
                                        close_b = _find_matching(code_mask, scan, "{", "}", n)
                                        after_b = _skip_ws(
                                            code_mask, (close_b + 1) if close_b is not None else scan + 1, n
                                        )
                                        if (
                                            close_b is not None
                                            and after_b < n
                                            and code_mask[after_b] == "{"
                                        ):
                                            scan = after_b
                                            continue
                                        body_open = scan
                                        end_pos = close_b if close_b is not None else scan
                                        break
                                    if sc == "\n":
                                        prev_ch = code_mask[last_non_ws] if last_non_ws >= close_p else ""
                                        nxt = _skip_ws(code_mask, scan + 1, n)
                                        nxt_ch = code_mask[nxt] if nxt < n else ""
                                        if prev_ch not in (",", "(", "[") and nxt_ch != "{":
                                            end_pos = last_non_ws
                                            break
                                if not sc.isspace():
                                    last_non_ws = scan
                                scan += 1

                            sig_end = body_open if body_open is not None else (end_pos + 1)
                            symbols.append(
                                {
                                    "kind": "function",
                                    "name": name,
                                    "signature": _clean_signature(comment_free, i, sig_end),
                                    "start_line": line_of(i),
                                    "end_line": line_of(end_pos),
                                }
                            )
                            i = end_pos + 1
                            continue

            type_m = _GO_TYPE_HEAD_RE.match(code_mask, i, n)
            if type_m:
                name = type_m.group(1)
                kind = type_m.group(2)
                p = _skip_ws(code_mask, type_m.end(), n)
                if p < n and code_mask[p] == "{":
                    close_b = _find_matching(code_mask, p, "{", "}", n)
                    end_pos = close_b if close_b is not None else p
                    symbols.append(
                        {
                            "kind": kind,
                            "name": name,
                            "signature": _clean_signature(comment_free, i, p),
                            "start_line": line_of(i),
                            "end_line": line_of(end_pos),
                        }
                    )
                    i = end_pos + 1
                    continue

        if ch == "(":
            paren_depth += 1
        elif ch == ")":
            paren_depth = max(0, paren_depth - 1)
        elif ch == "[":
            bracket_depth += 1
        elif ch == "]":
            bracket_depth = max(0, bracket_depth - 1)
        elif ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
        i += 1

    return symbols


_RS_FN_HEAD_RE = re.compile(
    r"(?:pub(?:\s*\([^)]*\))?\s+)?(?:default\s+)?(?:const\s+)?(?:async\s+)?(?:unsafe\s+)?(?:extern(?:\s+\"[^\"]*\")?\s+)?fn\s+([A-Za-z_]\w*)\b"
)
_RS_TYPE_HEAD_RE = re.compile(
    r"(?:pub(?:\s*\([^)]*\))?\s+)?(?:unsafe\s+)?(struct|enum|trait|mod)\s+([A-Za-z_]\w*)\b"
)
_RS_IMPL_HEAD_RE = re.compile(r"(?:unsafe\s+)?impl\b")


def _scan_rs_to_brace_or_semi(
    code_mask: str, pos: int, limit: int
) -> tuple[str | None, int]:
    paren = 0
    bracket = 0
    angle = 0
    i = pos
    while i < limit:
        c = code_mask[i]
        if c == "(":
            paren += 1
        elif c == ")":
            paren = max(0, paren - 1)
        elif c == "[":
            bracket += 1
        elif c == "]":
            bracket = max(0, bracket - 1)
        elif c == "<" and paren == 0 and bracket == 0:
            angle += 1
        elif c == ">" and paren == 0 and bracket == 0:
            if i > 0 and code_mask[i - 1] in ("-", "="):
                i += 1
                continue
            if angle > 0:
                angle -= 1
        elif paren == 0 and bracket == 0 and angle == 0:
            if c in ("{", ";"):
                return c, i
        i += 1
    return None, limit


def _extract_rs_block(
    source: str,
    code_mask: str,
    comment_free: str,
    line_starts: list[int],
    block_start: int,
    block_end: int,
    symbols: list[dict],
) -> None:
    def line_of(pos: int) -> int:
        return bisect_right(line_starts, min(pos, max(0, len(source) - 1)))

    paren_depth = 0
    bracket_depth = 0
    brace_depth = 0
    i = block_start

    while i < block_end:
        ch = code_mask[i]
        if ch.isspace():
            i += 1
            continue

        at_stmt = (
            paren_depth == 0
            and bracket_depth == 0
            and brace_depth == 0
            and _is_statement_start(code_mask, i, block_start)
        )

        if at_stmt:
            # Skip Rust attributes #[...] / #![...] cleanly.
            if code_mask[i : i + 2] == "#[" or code_mask[i : i + 3] == "#![":
                open_b = code_mask.find("[", i, block_end)
                close_b = _find_matching(code_mask, open_b, "[", "]", block_end)
                if close_b is not None:
                    i = close_b + 1
                    continue

            fn_m = _RS_FN_HEAD_RE.match(code_mask, i, block_end)
            if fn_m:
                name = fn_m.group(1)
                p = _skip_ws(code_mask, fn_m.end(), block_end)
                if p < block_end and code_mask[p] == "<":
                    end_a = _skip_angle(code_mask, p, block_end)
                    p = _skip_ws(code_mask, end_a + 1, block_end) if end_a is not None else p
                if p < block_end and code_mask[p] == "(":
                    close_p = _find_matching(code_mask, p, "(", ")", block_end)
                    if close_p is not None:
                        term_ch, term_pos = _scan_rs_to_brace_or_semi(
                            code_mask, close_p + 1, block_end
                        )
                        if term_ch == "{":
                            close_b = _find_matching(code_mask, term_pos, "{", "}", block_end)
                            end_pos = close_b if close_b is not None else term_pos
                            symbols.append(
                                {
                                    "kind": "function",
                                    "name": name,
                                    "signature": _clean_signature(comment_free, i, term_pos),
                                    "start_line": line_of(i),
                                    "end_line": line_of(end_pos),
                                }
                            )
                            i = end_pos + 1
                            continue
                        if term_ch == ";":
                            symbols.append(
                                {
                                    "kind": "function",
                                    "name": name,
                                    "signature": _clean_signature(comment_free, i, term_pos + 1),
                                    "start_line": line_of(i),
                                    "end_line": line_of(term_pos),
                                }
                            )
                            i = term_pos + 1
                            continue

            impl_m = _RS_IMPL_HEAD_RE.match(code_mask, i, block_end)
            if impl_m:
                p = _skip_ws(code_mask, impl_m.end(), block_end)
                if p < block_end and code_mask[p] == "<":
                    end_a = _skip_angle(code_mask, p, block_end)
                    p = _skip_ws(code_mask, end_a + 1, block_end) if end_a is not None else p
                term_ch, term_pos = _scan_rs_to_brace_or_semi(code_mask, p, block_end)
                if term_ch == "{":
                    close_b = _find_matching(code_mask, term_pos, "{", "}", block_end)
                    end_pos = close_b if close_b is not None else term_pos
                    header_slice = comment_free[p:term_pos]
                    where_m = re.search(r"\bwhere\b", header_slice)
                    target_raw = header_slice[: where_m.start()] if where_m else header_slice
                    target_name = _strip_angle_generics(target_raw)
                    if target_name:
                        symbols.append(
                            {
                                "kind": "impl",
                                "name": target_name,
                                "signature": _clean_signature(comment_free, i, term_pos),
                                "start_line": line_of(i),
                                "end_line": line_of(end_pos),
                            }
                        )
                        if close_b is not None:
                            _extract_rs_block(
                                source,
                                code_mask,
                                comment_free,
                                line_starts,
                                term_pos + 1,
                                close_b,
                                symbols,
                            )
                        i = end_pos + 1
                        continue

            type_m = _RS_TYPE_HEAD_RE.match(code_mask, i, block_end)
            if type_m:
                kind = type_m.group(1)
                name = type_m.group(2)
                term_ch, term_pos = _scan_rs_to_brace_or_semi(
                    code_mask, type_m.end(), block_end
                )
                if term_ch == "{":
                    close_b = _find_matching(code_mask, term_pos, "{", "}", block_end)
                    end_pos = close_b if close_b is not None else term_pos
                    symbols.append(
                        {
                            "kind": kind,
                            "name": name,
                            "signature": _clean_signature(comment_free, i, term_pos),
                            "start_line": line_of(i),
                            "end_line": line_of(end_pos),
                        }
                    )
                    if kind in {"trait", "mod"} and close_b is not None:
                        _extract_rs_block(
                            source,
                            code_mask,
                            comment_free,
                            line_starts,
                            term_pos + 1,
                            close_b,
                            symbols,
                        )
                    i = end_pos + 1
                    continue
                if term_ch == ";" and kind == "struct":
                    symbols.append(
                        {
                            "kind": kind,
                            "name": name,
                            "signature": _clean_signature(comment_free, i, term_pos + 1),
                            "start_line": line_of(i),
                            "end_line": line_of(term_pos),
                        }
                    )
                    i = term_pos + 1
                    continue

        if ch == "(":
            paren_depth += 1
        elif ch == ")":
            paren_depth = max(0, paren_depth - 1)
        elif ch == "[":
            bracket_depth += 1
        elif ch == "]":
            bracket_depth = max(0, bracket_depth - 1)
        elif ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth = max(0, brace_depth - 1)
        i += 1


def _find_sql_end(lines: list[str], start_idx: int) -> int:
    for idx in range(start_idx, len(lines)):
        if ";" in lines[idx]:
            return idx + 1
    return start_idx + 1


_SQL_PATTERN = re.compile(
    r"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:TEMP(?:ORARY)?\s+)?"
    r"(TABLE|VIEW|MATERIALIZED\s+VIEW|FUNCTION|PROCEDURE|INDEX|TRIGGER)"
    r"\s+(?:IF\s+NOT\s+EXISTS\s+)?([A-Za-z_][\w.\"]*)",
    re.IGNORECASE,
)


def _extract_regex_symbols(source: str, suffix: str) -> list[dict]:
    if suffix == ".sql":
        lines = source.splitlines()
        symbols: list[dict] = []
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

    if suffix not in {".ts", ".tsx", ".js", ".jsx", ".go", ".rs"}:
        return []

    code_mask, comment_free = _mask_source(source, suffix)
    line_starts = [0]
    for idx, ch in enumerate(source):
        if ch == "\n":
            line_starts.append(idx + 1)

    if suffix in {".ts", ".tsx", ".js", ".jsx"}:
        symbols = []
        _extract_ts_block(
            source,
            code_mask,
            comment_free,
            line_starts,
            suffix,
            0,
            len(code_mask),
            "top",
            symbols,
        )
        return symbols

    if suffix == ".go":
        return _extract_go_symbols(source, code_mask, comment_free, line_starts)

    symbols = []
    _extract_rs_block(
        source,
        code_mask,
        comment_free,
        line_starts,
        0,
        len(code_mask),
        symbols,
    )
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
