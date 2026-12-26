"""Multi-agent deterministic PR diff reviewer for BrickAITools."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import subprocess
from typing import Any

from brickai.core.paths import repo_root
from brickai.core.policy_guard import redact_secrets
from brickai.core.workflow_engine import aggregate_reviews

SPECIALIST_ROLES: tuple[str, ...] = (
    "architecture",
    "security",
    "performance",
    "design-critic",
    "video-director",
)

_DIFF_GIT_RE = re.compile(r"^diff --git a/(.*?) b/(.*?)$")
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,\d+)? \+(\d+)(?:,\d+)? @@(.*)$")

_AWS_KEY_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:AKIA[0-9A-Za-z]{12,}|ASIA[0-9A-Z]{16})(?![A-Za-z0-9])"
)
_SK_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_-])sk-[A-Za-z0-9_-]{10,}(?![A-Za-z0-9_-])")
_GH_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,})(?![A-Za-z0-9_])"
)
_PRIVATE_KEY_RE = re.compile(r"-----BEGIN\s+(?:[A-Z0-9]+\s+)*PRIVATE KEY-----")
_HARDCODED_CRED_RE = re.compile(
    r"\b[A-Za-z0-9_]*(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?token|"
    r"auth[_-]?token|private[_-]?key)\b"
    r"\s*[:=]\s*([\"'])(?!\[REDACTED\])((?:\\.|(?!\1)[^\r\n]){3,})\1",
    re.IGNORECASE,
)
_EVAL_EXEC_RE = re.compile(r"(?<![.\w])(?:eval|exec)\s*\(")
_SHELL_TRUE_RE = re.compile(r"\bshell\s*=\s*True\b")
_SQL_FSTRING_RE = re.compile(
    r"""(?i)\bf(["'])(?:\\.|(?!\1)[^\r\n])*\b(?:SELECT|INSERT|UPDATE|DELETE|DROP|ALTER)\b(?:\\.|(?!\1)[^\r\n])*\{[^}]+\}"""
)
_SQL_TEMPLATE_RE = re.compile(
    r"""(?i)`[^`]*\b(?:SELECT|INSERT|UPDATE|DELETE|DROP|ALTER)\b[^`]*\$\{[^}]+\}"""
)
_SQL_CONCAT_RE = re.compile(
    r"""(?i)(["'])(?:\\.|(?!\1)[^\r\n])*\b(?:SELECT|INSERT|UPDATE|DELETE|DROP|ALTER)\b(?:\\.|(?!\1)[^\r\n])*\1\s*(?:\+|%\s*[(\w\"']|\.format\s*\()"""
)
_DOM_XSS_RE = re.compile(r"\.(?:innerHTML|outerHTML)\s*=|\bdangerouslySetInnerHTML\b")
_DEPENDENCY_MANIFEST_NAMES = frozenset(
    {"pyproject.toml", "package.json", "requirements.txt", "go.mod", "cargo.toml"}
)

_PY_DEF_RE = re.compile(r"^(\s*)(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_JS_DEF_RE = re.compile(
    r"^(\s*)(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*\("
)
_PY_WILDCARD_IMPORT_RE = re.compile(r"^\s*from\s+\S+\s+import\s+\*")
_PY_IMPORT_RE = re.compile(
    r"^\s*(?:from\s+([A-Za-z0-9_.]+)\s+import\b|import\s+([A-Za-z0-9_.]+))"
)
_FUTURE_ANNOT_RE = re.compile(r"^\s*from\s+__future__\s+import\s+annotations\b")
_TODO_RE = re.compile(r"\b(?:TODO|FIXME)\b")
_NOT_IMPL_RE = re.compile(r"\bNotImplementedError\b")
_TEST_SKIP_RE = re.compile(
    r"(?:pytest\.mark\.(?:skip|skipif|xfail)|@unittest\.skip|\b(?:it|test|describe)\.(?:skip|only)\s*\()"
)
_PY_BROAD_EXCEPT_RE = re.compile(r"^\s*except(?:\s+(?:Exception|BaseException)(?:\s+as\s+\w+)?)?\s*:\s*(?:pass\b.*)?$")
_EMPTY_JS_CATCH_RE = re.compile(r"\bcatch\s*(?:\([^)]*\))?\s*\{\s*\}")
_PY_BRANCH_RE = re.compile(r"\b(?:if|elif|for|while|except|and|or)\b")

_PY_LOOP_RE = re.compile(r"^(\s*)(?:async\s+)?(?:for|while)\b")
_JS_LOOP_RE = re.compile(r"\b(?:for|while)\s*\(|\.(?:forEach|map)\s*\(")
_IO_OP_RE = re.compile(
    r"\.(?:read_text|read_bytes|read|readlines|iter_lines|execute|query|fetchall|fetchone)\s*\("
    r"|\b(?:open|os\.walk|rglob|glob|json\.load|requests\.(?:get|post)|urllib\.request\.urlopen)\s*\("
    r"|\brange\s*\(\s*\d{3,}\s*\)"
)
_NPLUS1_OP_RE = re.compile(
    r"\.(?:execute|query|fetchall|fetchone)\s*\("
    r"|\b(?:requests\.(?:get|post|put|delete)|httpx\.|urllib\.request\.urlopen|fetch)\s*\("
)
_TIME_SLEEP_RE = re.compile(r"\btime\.sleep\s*\(")
_SELECT_STAR_RE = re.compile(r"(?i)\bSELECT\s+\*\s+FROM\b")

_DESIGN_EXTS = frozenset({".html", ".htm", ".css", ".scss", ".tsx", ".jsx"})
_GRADIENT_RE = re.compile(r"(?i)(?:linear|radial|conic)-gradient\s*\(|bg-gradient-to-")
_BACKDROP_BLUR_RE = re.compile(
    r"(?i)(?:-webkit-)?backdrop-filter\s*:\s*[^;{}]*\bblur\s*\(|(?<![a-z0-9-])backdrop-blur(?:-[a-z0-9\[\]-]+)?(?![a-z0-9-])"
)
_SLOP_PALETTE_RE = re.compile(
    r"(?<![0-9a-fA-F])#(?:7c5cff|6366f1|8b5cf6|a855f7|22d3ee|06b6d4)(?:[0-9a-fA-F]{2})?(?![0-9a-fA-F])"
    r"|(?<![a-z0-9-])blur-(?:2xl|3xl)(?![a-z0-9-])"
    r'|\bclass(?:Name)?\s*=\s*["\'][^"\']*\borb\b[^"\']*["\']',
    re.IGNORECASE,
)
_GENERIC_FONT_RE = re.compile(
    r"""(?:font-family|--font[a-z0-9_-]*)\s*:\s*[^;\r\n]*\b(?:Inter|Roboto)\b"""
    r"""|\bfontFamily\s*:\s*["'][^"']*\b(?:Inter|Roboto)\b""",
    re.IGNORECASE,
)
_STYLE_SURFACE_HINT_RE = re.compile(
    r"(?i)(?:border-radius|box-shadow|background(?:-color)?|backdrop-filter|rounded-(?:xl|2xl|3xl)|\.card\b|\.panel\b)"
)
_HAIRLINE_HINT_RE = re.compile(r"(?i)(?:\b1px\b|--hairline\b)")

_SERVER_PATH_HINTS = ("server", "api", "route", "handler", "endpoint", "mcp", "async", "worker")


@dataclass
class _FileDiff:
    path: str
    is_new: bool = False
    is_deleted: bool = False
    added_lines: list[tuple[int, str, str]] = field(default_factory=list)


def _clean_diff_path(raw: str) -> str:
    cleaned = raw.strip().strip('"')
    return cleaned[2:] if cleaned.startswith(("a/", "b/")) else cleaned


def _is_comment_line(line: str, path: str) -> bool:
    stripped = line.lstrip()
    if not stripped:
        return True
    suffix = Path(path).suffix.lower()
    if suffix == ".py":
        return stripped.startswith("#")
    if suffix in {".js", ".jsx", ".ts", ".tsx", ".css", ".scss"}:
        return stripped.startswith("//") or stripped.startswith("/*")
    return False


def _make_finding(
    role: str,
    rule: str,
    severity: str,
    filepath: str,
    line: int | None,
    message: str,
    remediation: str,
) -> dict[str, Any]:
    return {
        "role": role,
        "rule": rule,
        "severity": severity,
        "file": filepath,
        "line": line,
        "message": redact_secrets(message),
        "remediation": remediation,
    }


def _parse_unified_diff(
    changed_files: list[str],
    diff_text: str,
) -> tuple[list[str], list[_FileDiff]]:
    files_by_path: dict[str, _FileDiff] = {}
    ordered_paths: list[str] = []

    def _ensure_file(path: str) -> _FileDiff:
        norm = path.strip() or "<diff>"
        if norm not in files_by_path:
            files_by_path[norm] = _FileDiff(path=norm)
            ordered_paths.append(norm)
        return files_by_path[norm]

    for entry in changed_files:
        if isinstance(entry, str) and entry.strip():
            _ensure_file(_clean_diff_path(entry))

    current: _FileDiff | None = None
    new_line_no = 0
    hunk_ctx = ""
    fallback_line_no = 0

    for raw_line in diff_text.splitlines():
        git_match = _DIFF_GIT_RE.match(raw_line)
        if git_match:
            current = _ensure_file(_clean_diff_path(git_match.group(2)))
            new_line_no = 0
            hunk_ctx = ""
            continue
        if raw_line.startswith("new file mode "):
            if current is not None:
                current.is_new = True
            continue
        if raw_line.startswith("--- "):
            if raw_line[4:].strip() == "/dev/null" and current is not None:
                current.is_new = True
            continue
        if raw_line.startswith("+++ "):
            plus_path = raw_line[4:].strip()
            if plus_path == "/dev/null":
                if current is not None:
                    current.is_deleted = True
            else:
                current = _ensure_file(_clean_diff_path(plus_path))
            continue
        hunk_match = _HUNK_RE.match(raw_line)
        if hunk_match:
            new_line_no = int(hunk_match.group(2))
            hunk_ctx = hunk_match.group(3).strip()
            if int(hunk_match.group(1)) == 0 and current is not None:
                current.is_new = True
            continue
        if raw_line.startswith("+"):
            if current is None:
                current = _ensure_file(ordered_paths[0] if ordered_paths else "<diff>")
            if new_line_no <= 0:
                fallback_line_no += 1
                line_no = fallback_line_no
            else:
                line_no = new_line_no
                new_line_no += 1
            current.added_lines.append((line_no, raw_line[1:], hunk_ctx))
        elif not raw_line.startswith(("-", "\\")) and new_line_no > 0:
            new_line_no += 1

    return ordered_paths, [files_by_path[p] for p in ordered_paths]


def _check_secrets_on_line(filepath: str, line_no: int, text: str) -> list[dict[str, Any]]:
    if "[REDACTED]" in text:
        return []
    if (
        _AWS_KEY_RE.search(text)
        or _SK_TOKEN_RE.search(text)
        or _GH_TOKEN_RE.search(text)
        or _PRIVATE_KEY_RE.search(text)
    ):
        return [
            _make_finding(
                "security",
                "security.hardcoded-secret",
                "CRITICAL",
                filepath,
                line_no,
                "Hardcoded token, API key, or private key material detected.",
                "Move credentials to environment variables or a secret manager and rotate exposed keys.",
            )
        ]
    cred_match = _HARDCODED_CRED_RE.search(text)
    if cred_match and not cred_match.group(2).strip().startswith("${"):
        return [
            _make_finding(
                "security",
                "security.hardcoded-credential",
                "CRITICAL",
                filepath,
                line_no,
                "Hardcoded password or secret assignment detected.",
                "Read secrets from runtime configuration or environment variables.",
            )
        ]
    return []


def _check_unsafe_code_on_line(filepath: str, line_no: int, text: str) -> list[dict[str, Any]]:
    if _is_comment_line(text, filepath):
        return []
    hits: list[dict[str, Any]] = []
    if _EVAL_EXEC_RE.search(text):
        hits.append(
            _make_finding(
                "security",
                "security.unsafe-eval-exec",
                "HIGH",
                filepath,
                line_no,
                "Dynamic code execution via eval()/exec() detected.",
                "Replace eval()/exec() with ast.literal_eval(), explicit dispatch, or JSON parsing.",
            )
        )
    if _SHELL_TRUE_RE.search(text):
        hits.append(
            _make_finding(
                "security",
                "security.subprocess-shell-true",
                "HIGH",
                filepath,
                line_no,
                "Subprocess invocation with shell=True detected.",
                "Pass an argument list with shell=False.",
            )
        )
    if _SQL_FSTRING_RE.search(text) or _SQL_TEMPLATE_RE.search(text) or _SQL_CONCAT_RE.search(text):
        hits.append(
            _make_finding(
                "security",
                "security.sql-interpolation",
                "CRITICAL",
                filepath,
                line_no,
                "SQL query constructed with string interpolation or concatenation.",
                "Use parameterized queries / bound placeholders instead of string formatting.",
            )
        )
    if _DOM_XSS_RE.search(text):
        hits.append(
            _make_finding(
                "security",
                "security.dom-xss-sink",
                "HIGH",
                filepath,
                line_no,
                "Unsafe DOM HTML injection sink (innerHTML / dangerouslySetInnerHTML) detected.",
                "Use textContent or sanitized DOM builders instead of raw HTML assignment.",
            )
        )
    return hits


def _check_security(file_diffs: list[_FileDiff]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for fdiff in file_diffs:
        if not fdiff.is_deleted and Path(fdiff.path).name.lower() in _DEPENDENCY_MANIFEST_NAMES and fdiff.added_lines:
            first_line = fdiff.added_lines[0][0]
            findings.append(
                _make_finding(
                    "security",
                    "security.dependency-manifest-modified",
                    "MEDIUM",
                    fdiff.path,
                    first_line,
                    f"Dependency manifest '{fdiff.path}' modified in diff (Dependency Gate).",
                    "Confirm explicit Plan Mode approval, verify package authenticity/license, and run osv-scanner/pip-audit/npm audit.",
                )
            )
        for line_no, text, _ in fdiff.added_lines:
            findings.extend(_check_secrets_on_line(fdiff.path, line_no, text))
            findings.extend(_check_unsafe_code_on_line(fdiff.path, line_no, text))
    return findings


def _flush_py_func(
    state: dict[str, Any] | None,
    filepath: str,
    findings: list[dict[str, Any]],
) -> None:
    if state is None:
        return
    span = state["last_nonblank_count"]
    if span > 80:
        findings.append(
            _make_finding(
                "architecture",
                "architecture.large-function",
                "MEDIUM",
                filepath,
                state["start_line"],
                f"Added function '{state['name']}' spans {span} lines (>80).",
                "Split into smaller single-purpose helpers.",
            )
        )


def _check_large_py_functions(fdiff: _FileDiff, findings: list[dict[str, Any]]) -> None:
    active: dict[str, Any] | None = None
    for line_no, text, _ in fdiff.added_lines:
        stripped = text.strip()
        indent = len(text) - len(text.lstrip(" "))
        py_match = _PY_DEF_RE.match(text)
        if py_match:
            if active is not None and indent <= active["indent"]:
                _flush_py_func(active, fdiff.path, findings)
                active = None
            if active is None:
                active = {
                    "name": py_match.group(2),
                    "indent": len(py_match.group(1)),
                    "start_line": line_no,
                    "count": 1,
                    "last_nonblank_count": 1,
                }
                continue
        if active is not None:
            if stripped and indent <= active["indent"]:
                _flush_py_func(active, fdiff.path, findings)
                active = None
            else:
                active["count"] += 1
                if stripped:
                    active["last_nonblank_count"] = active["count"]
    _flush_py_func(active, fdiff.path, findings)


def _check_large_js_functions(fdiff: _FileDiff, findings: list[dict[str, Any]]) -> None:
    js_active: dict[str, Any] | None = None
    for line_no, text, _ in fdiff.added_lines:
        js_match = _JS_DEF_RE.match(text)
        if js_active is None and js_match:
            opens = text.count("{")
            js_active = {
                "name": js_match.group(2),
                "start_line": line_no,
                "count": 1,
                "depth": opens - text.count("}"),
                "saw_open": opens > 0,
            }
            if js_active["saw_open"] and js_active["depth"] <= 0:
                js_active = None
            continue
        if js_active is not None:
            js_active["count"] += 1
            opens = text.count("{")
            if opens > 0:
                js_active["saw_open"] = True
            js_active["depth"] += opens - text.count("}")
            if js_active["saw_open"] and js_active["depth"] <= 0:
                if js_active["count"] > 80:
                    findings.append(
                        _make_finding(
                            "architecture",
                            "architecture.large-function",
                            "MEDIUM",
                            fdiff.path,
                            js_active["start_line"],
                            f"Added function '{js_active['name']}' spans {js_active['count']} lines (>80).",
                            "Extract focused helper functions.",
                        )
                    )
                js_active = None


def _module_name_for_py(filepath: str) -> str:
    norm = Path(filepath).as_posix()
    if norm.endswith("/__init__.py"):
        norm = norm[: -len("/__init__.py")]
    elif norm.endswith(".py"):
        norm = norm[:-3]
    return norm.replace("/", ".")


def _record_py_imports(
    filepath: str,
    line_no: int,
    text: str,
    py_imports: dict[str, list[tuple[int, str]]],
) -> None:
    imp_match = _PY_IMPORT_RE.match(text)
    if not imp_match:
        return
    mod = (imp_match.group(1) or imp_match.group(2) or "").strip()
    if mod:
        py_imports.setdefault(filepath, []).append((line_no, mod))
    if imp_match.group(1) and " import " in text:
        tail = text.split(" import ", 1)[1].split("#", 1)[0]
        for part in tail.split(","):
            sym = part.strip().split(" as ", 1)[0].strip()
            if sym and sym != "*" and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", sym):
                py_imports.setdefault(filepath, []).append((line_no, f"{mod}.{sym}"))


def _check_circular_imports(
    py_imports: dict[str, list[tuple[int, str]]],
    findings: list[dict[str, Any]],
) -> None:
    module_to_file = {_module_name_for_py(path): path for path in py_imports}
    seen_cycles: set[tuple[str, str]] = set()
    for src_path, imports in py_imports.items():
        src_mod = _module_name_for_py(src_path)
        for line_no, target_mod in imports:
            if target_mod == src_mod:
                findings.append(
                    _make_finding(
                        "architecture",
                        "architecture.circular-import",
                        "HIGH",
                        src_path,
                        line_no,
                        f"Self-referential circular import of '{target_mod}' detected.",
                        "Extract shared types/helpers into a lower-level module.",
                    )
                )
                continue
            peer_path = module_to_file.get(target_mod)
            if peer_path and peer_path != src_path:
                peer_imports = {mod for _, mod in py_imports.get(peer_path, [])}
                if src_mod in peer_imports:
                    pair = (min(src_path, peer_path), max(src_path, peer_path))
                    if pair not in seen_cycles:
                        seen_cycles.add(pair)
                        findings.append(
                            _make_finding(
                                "architecture",
                                "architecture.circular-import",
                                "HIGH",
                                src_path,
                                line_no,
                                f"Mutual circular import between '{src_mod}' and '{target_mod}'.",
                                "Break the cycle by extracting shared interfaces into a dependency-free module.",
                            )
                        )


def _check_file_architecture(
    fdiff: _FileDiff,
    py_imports: dict[str, list[tuple[int, str]]],
    findings: list[dict[str, Any]],
) -> None:
    norm_path = Path(fdiff.path).as_posix()
    is_py = norm_path.endswith(".py")
    has_future_annotations = False
    has_py_code = False

    for line_no, text, _ in fdiff.added_lines:
        is_comment = _is_comment_line(text, fdiff.path)
        if is_py and _FUTURE_ANNOT_RE.match(text):
            has_future_annotations = True
        if is_py and not is_comment and text.strip():
            has_py_code = True
        if is_py and not is_comment:
            if _PY_WILDCARD_IMPORT_RE.match(text):
                findings.append(
                    _make_finding(
                        "architecture",
                        "architecture.wildcard-import",
                        "MEDIUM",
                        fdiff.path,
                        line_no,
                        "Broad wildcard import ('from ... import *') detected.",
                        "Import explicit symbols instead of using wildcard imports.",
                    )
                )
            _record_py_imports(fdiff.path, line_no, text, py_imports)
        if _TODO_RE.search(text):
            findings.append(
                _make_finding(
                    "architecture",
                    "architecture.todo-placeholder",
                    "LOW",
                    fdiff.path,
                    line_no,
                    "Unresolved TODO/FIXME placeholder introduced in diff.",
                    "Resolve the placeholder or track it with an explicit issue before merging.",
                )
            )
        if not is_comment and _NOT_IMPL_RE.search(text):
            findings.append(
                _make_finding(
                    "architecture",
                    "architecture.not-implemented",
                    "MEDIUM",
                    fdiff.path,
                    line_no,
                    "NotImplementedError placeholder introduced in diff.",
                    "Complete the implementation or guard behind an explicit feature contract.",
                )
            )

    if (
        is_py
        and fdiff.is_new
        and has_py_code
        and (norm_path.startswith("brickai/") or "/brickai/" in norm_path)
        and not has_future_annotations
    ):
        first_line = fdiff.added_lines[0][0] if fdiff.added_lines else 1
        findings.append(
            _make_finding(
                "architecture",
                "architecture.missing-future-annotations",
                "MEDIUM",
                fdiff.path,
                first_line,
                "New brickai Python module is missing 'from __future__ import annotations'.",
                "Add 'from __future__ import annotations' at the top of the module for Python 3.9 compatibility.",
            )
        )


def _is_test_path(filepath: str) -> bool:
    norm = Path(filepath).as_posix().lower()
    name = Path(filepath).name.lower()
    return (
        "/tests/" in f"/{norm}"
        or name.startswith("test_")
        or "_test." in name
        or ".test." in name
        or ".spec." in name
    )


def _check_reward_hacking(fdiff: _FileDiff, findings: list[dict[str, Any]]) -> None:
    """Detect test skipping and silent exception swallowing introduced in diff."""
    is_test = _is_test_path(fdiff.path)
    suffix = Path(fdiff.path).suffix.lower()
    prev_broad_except: tuple[int, int] | None = None

    for line_no, text, _ in fdiff.added_lines:
        is_comment = _is_comment_line(text, fdiff.path)
        stripped = text.strip()
        if is_test and not is_comment and _TEST_SKIP_RE.search(text):
            findings.append(
                _make_finding(
                    "architecture",
                    "quality.test-skip-introduced",
                    "HIGH",
                    fdiff.path,
                    line_no,
                    "Test skip/xfail/only directive introduced in diff (potential reward hacking).",
                    "Fix the underlying behavior or emit a SPEC_DISPUTE instead of skipping tests.",
                )
            )
        if suffix == ".py" and not is_comment:
            indent = len(text) - len(text.lstrip(" "))
            if prev_broad_except is not None:
                ex_line, ex_indent = prev_broad_except
                if stripped == "pass" and indent > ex_indent:
                    findings.append(
                        _make_finding(
                            "architecture",
                            "quality.silent-exception-swallow",
                            "HIGH",
                            fdiff.path,
                            ex_line,
                            "Broad exception silently swallowed with 'pass'.",
                            "Handle a specific exception explicitly, log/re-raise, or propagate a typed domain error.",
                        )
                    )
                prev_broad_except = None
            if _PY_BROAD_EXCEPT_RE.match(text):
                if stripped.endswith("pass"):
                    findings.append(
                        _make_finding(
                            "architecture",
                            "quality.silent-exception-swallow",
                            "HIGH",
                            fdiff.path,
                            line_no,
                            "Broad exception silently swallowed inline with 'pass'.",
                            "Handle a specific exception explicitly, log/re-raise, or propagate a typed domain error.",
                        )
                    )
                else:
                    prev_broad_except = (line_no, indent)
        elif suffix in {".js", ".jsx", ".ts", ".tsx"} and not is_comment and _EMPTY_JS_CATCH_RE.search(text):
            findings.append(
                _make_finding(
                    "architecture",
                    "quality.silent-exception-swallow",
                    "HIGH",
                    fdiff.path,
                    line_no,
                    "Empty catch block silently swallows errors.",
                    "Handle or re-throw the error explicitly instead of ignoring it.",
                )
            )


def _flush_py_complexity(
    state: dict[str, Any] | None,
    filepath: str,
    findings: list[dict[str, Any]],
) -> None:
    if state is None:
        return
    if state["complexity"] > 10:
        findings.append(
            _make_finding(
                "architecture",
                "architecture.high-complexity",
                "MEDIUM",
                filepath,
                state["start_line"],
                f"Added function '{state['name']}' has high cyclomatic complexity ({state['complexity']} > 10).",
                "Extract branch logic into small single-purpose helpers with early returns.",
            )
        )
    if state["max_depth"] > 3:
        findings.append(
            _make_finding(
                "architecture",
                "architecture.deep-nesting",
                "LOW",
                filepath,
                state["start_line"],
                f"Added function '{state['name']}' exceeds nesting depth 3 (depth {state['max_depth']}).",
                "Flatten nested blocks using guard clauses and early returns.",
            )
        )


def _check_py_complexity(fdiff: _FileDiff, findings: list[dict[str, Any]]) -> None:
    """Check added Python functions for cyclomatic complexity (>10) and deep nesting (>3)."""
    active: dict[str, Any] | None = None
    for line_no, text, _ in fdiff.added_lines:
        stripped = text.strip()
        if not stripped or _is_comment_line(text, fdiff.path):
            continue
        indent = len(text) - len(text.lstrip(" "))
        py_match = _PY_DEF_RE.match(text)
        if py_match:
            if active is not None and indent <= active["indent"]:
                _flush_py_complexity(active, fdiff.path, findings)
                active = None
            if active is None:
                active = {
                    "name": py_match.group(2),
                    "indent": len(py_match.group(1)),
                    "start_line": line_no,
                    "complexity": 1,
                    "max_depth": 0,
                }
                continue
        if active is not None:
            if indent <= active["indent"]:
                _flush_py_complexity(active, fdiff.path, findings)
                active = None
            else:
                branches = len(_PY_BRANCH_RE.findall(stripped))
                active["complexity"] += branches
                rel_depth = max(0, (indent - active["indent"]) // 4 - 1)
                if rel_depth > active["max_depth"]:
                    active["max_depth"] = rel_depth
    _flush_py_complexity(active, fdiff.path, findings)


def _check_architecture(file_diffs: list[_FileDiff]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    py_imports: dict[str, list[tuple[int, str]]] = {}
    for fdiff in file_diffs:
        if fdiff.is_deleted:
            continue
        suffix = Path(fdiff.path).suffix.lower()
        if suffix == ".py":
            _check_large_py_functions(fdiff, findings)
            _check_py_complexity(fdiff, findings)
        elif suffix in {".js", ".jsx", ".ts", ".tsx"}:
            _check_large_js_functions(fdiff, findings)
        _check_reward_hacking(fdiff, findings)
        _check_file_architecture(fdiff, py_imports, findings)
    _check_circular_imports(py_imports, findings)
    return findings


def _emit_nested_loop_findings(
    filepath: str,
    nested_loops: dict[int, tuple[int, bool]],
    findings: list[dict[str, Any]],
) -> None:
    for _, (inner_line, has_io_flag) in sorted(nested_loops.items()):
        if has_io_flag:
            findings.append(
                _make_finding(
                    "performance",
                    "performance.nested-loop-io",
                    "HIGH",
                    filepath,
                    inner_line,
                    "Nested loop over large/read/query operation detected.",
                    "Hoist reads/queries outside loops or pre-index lookups.",
                )
            )


def _check_perf_line_hazards(
    filepath: str,
    line_no: int,
    text: str,
    hunk_ctx: str,
    *,
    in_loop: bool,
    in_async_func: bool,
    is_server_file: bool,
    findings: list[dict[str, Any]],
) -> None:
    if in_loop and _NPLUS1_OP_RE.search(text):
        findings.append(
            _make_finding(
                "performance",
                "performance.n-plus-one",
                "HIGH",
                filepath,
                line_no,
                "Potential N+1 query or network call inside loop.",
                "Batch queries or fetch required records in a single bulk operation.",
            )
        )
    if _TIME_SLEEP_RE.search(text):
        hunk_async = "async def " in hunk_ctx
        hunk_server = any(tok in hunk_ctx for tok in ("do_GET", "do_POST", "handle_", "serve_"))
        if in_async_func or hunk_async or is_server_file or hunk_server:
            findings.append(
                _make_finding(
                    "performance",
                    "performance.blocking-sleep",
                    "HIGH",
                    filepath,
                    line_no,
                    "Blocking time.sleep() call in async or server request path.",
                    "Use asyncio.sleep() in async coroutines or non-blocking event/condition waits.",
                )
            )
    if _SELECT_STAR_RE.search(text):
        findings.append(
            _make_finding(
                "performance",
                "performance.select-star",
                "MEDIUM",
                filepath,
                line_no,
                "Unbounded 'SELECT * FROM' query detected.",
                "Project explicit columns and verify index/LIMIT coverage.",
            )
        )


def _check_file_performance(fdiff: _FileDiff, findings: list[dict[str, Any]]) -> None:
    suffix = Path(fdiff.path).suffix.lower()
    is_server_file = any(hint in fdiff.path.lower() for hint in _SERVER_PATH_HINTS)
    loop_stack: list[tuple[int, int, bool]] = []
    nested_loops: dict[int, tuple[int, bool]] = {}
    in_async_func = False
    async_indent = -1

    for line_no, text, hunk_ctx in fdiff.added_lines:
        if _is_comment_line(text, fdiff.path):
            continue
        stripped = text.strip()
        indent = len(text) - len(text.lstrip(" "))
        if in_async_func and stripped and indent <= async_indent:
            in_async_func = False
            async_indent = -1
        if re.match(r"^\s*async\s+def\b", text):
            in_async_func = True
            async_indent = indent
        while loop_stack and stripped and indent <= loop_stack[-1][0]:
            loop_stack.pop()

        is_loop = bool(_PY_LOOP_RE.match(text)) if suffix == ".py" else bool(_JS_LOOP_RE.search(text))
        has_io = bool(_IO_OP_RE.search(text))
        if is_loop:
            loop_stack.append((indent, line_no, has_io))
            if len(loop_stack) >= 2:
                outer_line = loop_stack[-2][1]
                prev_inner, prev_io = nested_loops.get(outer_line, (line_no, False))
                nested_loops[outer_line] = (prev_inner, prev_io or has_io or loop_stack[-2][2])
        elif len(loop_stack) >= 2 and has_io:
            outer_line = loop_stack[-2][1]
            prev_inner, _ = nested_loops.get(outer_line, (line_no, False))
            nested_loops[outer_line] = (prev_inner, True)

        _check_perf_line_hazards(
            fdiff.path,
            line_no,
            text,
            hunk_ctx,
            in_loop=bool(loop_stack),
            in_async_func=in_async_func,
            is_server_file=is_server_file,
            findings=findings,
        )

    _emit_nested_loop_findings(fdiff.path, nested_loops, findings)


def _check_performance(file_diffs: list[_FileDiff]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for fdiff in file_diffs:
        _check_file_performance(fdiff, findings)
    return findings


def _check_design_file(fdiff: _FileDiff, findings: list[dict[str, Any]]) -> None:
    gradient_lines: list[int] = []
    has_surface_styling = False
    has_hairline = False

    for line_no, text, _ in fdiff.added_lines:
        if _is_comment_line(text, fdiff.path):
            continue
        if _STYLE_SURFACE_HINT_RE.search(text):
            has_surface_styling = True
        if _HAIRLINE_HINT_RE.search(text):
            has_hairline = True
        grad_matches = _GRADIENT_RE.findall(text)
        if grad_matches:
            gradient_lines.extend([line_no] * len(grad_matches))
        if _BACKDROP_BLUR_RE.search(text):
            findings.append(
                _make_finding(
                    "design-critic",
                    "design-critic.backdrop-blur",
                    "MEDIUM",
                    fdiff.path,
                    line_no,
                    "AI-slop glassmorphism ('backdrop-filter: blur' / 'backdrop-blur') detected.",
                    "Replace frosted glass blur with solid surface hierarchy and 1px hairline borders.",
                )
            )
        if _SLOP_PALETTE_RE.search(text):
            findings.append(
                _make_finding(
                    "design-critic",
                    "design-critic.palette-drift",
                    "MEDIUM",
                    fdiff.path,
                    line_no,
                    "Generic purple/cyan AI-slop palette or glowing orb styling detected.",
                    "Use a restrained single-accent palette over obsidian/paper neutral surfaces.",
                )
            )
        if _GENERIC_FONT_RE.search(text):
            findings.append(
                _make_finding(
                    "design-critic",
                    "design-critic.generic-font-stack",
                    "LOW",
                    fdiff.path,
                    line_no,
                    "Generic Inter/Roboto font stack detected without distinctive display/mono pairing.",
                    "Pair an intentional display/sans/mono stack (e.g. Space Grotesk, IBM Plex Sans, JetBrains Mono).",
                )
            )

    if len(gradient_lines) >= 2:
        findings.append(
            _make_finding(
                "design-critic",
                "design-critic.excessive-gradients",
                "MEDIUM",
                fdiff.path,
                gradient_lines[0],
                f"Excessive gradient usage ({len(gradient_lines)} gradients in diff).",
                "Replace decorative gradients with crisp 1px hairline borders and flat surface contrast.",
            )
        )
    if has_surface_styling and not has_hairline:
        findings.append(
            _make_finding(
                "design-critic",
                "design-critic.missing-hairline",
                "LOW",
                fdiff.path,
                fdiff.added_lines[0][0],
                "UI surface styles added without 1px hairline border craft.",
                "Define crisp 1px hairline borders (e.g. border: 1px solid var(--hairline)) on containers.",
            )
        )


def _check_design_critic(file_diffs: list[_FileDiff]) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for fdiff in file_diffs:
        if Path(fdiff.path).suffix.lower() in _DESIGN_EXTS and fdiff.added_lines:
            _check_design_file(fdiff, findings)
    return findings


def _is_manifest_candidate(fdiff: _FileDiff) -> bool:
    name = Path(fdiff.path).name.lower()
    if Path(fdiff.path).suffix.lower() != ".json":
        return False
    if any(tok in name for tok in ("video.manifest", "deck.manifest", "video", "deck", "storyboard")):
        return True
    added_blob = "\n".join(text for _, text, _ in fdiff.added_lines)
    return any(tok in added_blob for tok in ('"scenes"', '"slides"', '"fps"', '"archetype"'))


def _validate_deck_manifest(
    doc: dict[str, Any],
    filepath: str,
    line_no: int,
    findings: list[dict[str, Any]],
) -> None:
    slides = doc.get("slides")
    if not isinstance(slides, list) or not slides:
        findings.append(
            _make_finding(
                "video-director",
                "video-director.missing-slides",
                "HIGH",
                filepath,
                line_no,
                "Deck manifest is missing a non-empty 'slides' array.",
                "Provide at least one structured slide object in 'slides'.",
            )
        )
    if not doc.get("theme"):
        findings.append(
            _make_finding(
                "video-director",
                "video-director.missing-theme",
                "MEDIUM",
                filepath,
                line_no,
                "Deck manifest is missing required 'theme' field.",
                "Specify a valid theme name or token object.",
            )
        )


def _validate_video_manifest(
    doc: dict[str, Any],
    filepath: str,
    line_no: int,
    findings: list[dict[str, Any]],
) -> None:
    if "fps" not in doc or isinstance(doc.get("fps"), bool) or not isinstance(doc.get("fps"), int):
        findings.append(
            _make_finding(
                "video-director",
                "video-director.missing-fps",
                "HIGH",
                filepath,
                line_no,
                "Video manifest is missing integer 'fps' field.",
                "Set 'fps' (24-60) in the video manifest.",
            )
        )
    if "resolution" not in doc or not isinstance(doc.get("resolution"), str) or not doc.get("resolution"):
        findings.append(
            _make_finding(
                "video-director",
                "video-director.missing-resolution",
                "HIGH",
                filepath,
                line_no,
                "Video manifest is missing 'resolution' field (e.g. '1920x1080').",
                "Set 'resolution' to '1920x1080', '1080x1920', or '1280x720'.",
            )
        )
    scenes = doc.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        findings.append(
            _make_finding(
                "video-director",
                "video-director.missing-scenes",
                "HIGH",
                filepath,
                line_no,
                "Video manifest is missing a non-empty 'scenes' array.",
                "Add one or more scenes with id, archetype, and duration_sec.",
            )
        )
        return
    for idx, scene in enumerate(scenes):
        if not isinstance(scene, dict):
            continue
        dur = scene.get("duration_sec") if "duration_sec" in scene else scene.get("duration")
        scene_id = scene.get("id") or f"index {idx}"
        if dur is None or isinstance(dur, bool) or not isinstance(dur, (int, float)):
            findings.append(
                _make_finding(
                    "video-director",
                    "video-director.missing-duration",
                    "HIGH",
                    filepath,
                    line_no,
                    f"Scene '{scene_id}' is missing numeric 'duration_sec' / 'duration'.",
                    "Set scene duration_sec within 0.5 <= duration_sec <= 60.",
                )
            )
        elif float(dur) < 0.5 or float(dur) > 60.0:
            findings.append(
                _make_finding(
                    "video-director",
                    "video-director.pacing-out-of-bounds",
                    "MEDIUM",
                    filepath,
                    line_no,
                    f"Scene '{scene_id}' duration {dur}s is outside pacing bounds [0.5, 60].",
                    "Keep every scene between 0.5s and 60s.",
                )
            )


def _load_manifest_dict(
    added_text: str,
    filepath: str,
    workspace_root: Path | None,
) -> dict[str, Any] | None:
    try:
        candidate = json.loads(added_text)
        if isinstance(candidate, dict):
            return candidate
    except json.JSONDecodeError:
        pass
    if workspace_root is not None:
        on_disk = workspace_root / filepath
        if on_disk.is_file() and not on_disk.is_symlink():
            try:
                candidate = json.loads(on_disk.read_text(encoding="utf-8"))
                if isinstance(candidate, dict):
                    return candidate
            except (OSError, UnicodeError, json.JSONDecodeError):
                pass
    return None


def _check_partial_manifest_text(
    added_text: str,
    filepath: str,
    line_no: int,
    findings: list[dict[str, Any]],
) -> None:
    lower_path = filepath.lower()
    if "deck" in lower_path and "video" not in lower_path:
        if '"slides"' not in added_text:
            findings.append(
                _make_finding(
                    "video-director",
                    "video-director.missing-slides",
                    "HIGH",
                    filepath,
                    line_no,
                    "Deck manifest diff is missing 'slides' schema field.",
                    "Include a non-empty 'slides' array.",
                )
            )
        return
    for key, rule in (
        ("fps", "video-director.missing-fps"),
        ("resolution", "video-director.missing-resolution"),
        ("scenes", "video-director.missing-scenes"),
    ):
        if f'"{key}"' not in added_text:
            findings.append(
                _make_finding(
                    "video-director",
                    rule,
                    "HIGH",
                    filepath,
                    line_no,
                    f"Video manifest diff is missing '{key}' schema field.",
                    f"Define '{key}' in video manifest.",
                )
            )
    if '"duration"' not in added_text and '"duration_sec"' not in added_text:
        findings.append(
            _make_finding(
                "video-director",
                "video-director.missing-duration",
                "HIGH",
                filepath,
                line_no,
                "Video manifest diff is missing 'duration' / 'duration_sec' field.",
                "Specify scene duration within 0.5-60 seconds.",
            )
        )


def _check_video_director(
    file_diffs: list[_FileDiff],
    workspace_root: Path | None,
) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for fdiff in file_diffs:
        if fdiff.is_deleted or not fdiff.added_lines or not _is_manifest_candidate(fdiff):
            continue
        first_line = fdiff.added_lines[0][0]
        added_text = "\n".join(text for _, text, _ in fdiff.added_lines)
        parsed_doc = _load_manifest_dict(added_text, fdiff.path, workspace_root)
        if parsed_doc is None:
            _check_partial_manifest_text(added_text, fdiff.path, first_line, findings)
            continue
        lower_path = fdiff.path.lower()
        engine = str(parsed_doc.get("engine", "")).lower()
        is_deck = (
            "deck" in lower_path or "slides" in parsed_doc or engine in {"slidev", "reveal", "marp"}
        ) and "video" not in lower_path and "scenes" not in parsed_doc
        if is_deck:
            _validate_deck_manifest(parsed_doc, fdiff.path, first_line, findings)
        else:
            _validate_video_manifest(parsed_doc, fdiff.path, first_line, findings)
    return findings


def _build_role_breakdown(ordered_findings: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    breakdown: dict[str, dict[str, Any]] = {}
    for role in SPECIALIST_ROLES:
        role_items = [item for item in ordered_findings if item.get("role") == role]
        counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
        for item in role_items:
            sev = item.get("severity", "LOW")
            if sev in counts:
                counts[sev] += 1
        if counts["CRITICAL"] > 0 or counts["HIGH"] > 0:
            role_status = "fail"
        elif role_items:
            role_status = "warn"
        else:
            role_status = "pass"
        breakdown[role] = {
            "role": role,
            "status": role_status,
            "count": len(role_items),
            "counts": counts,
            "findings": role_items,
        }
    return breakdown


def _render_markdown_report(
    *,
    status: str,
    changed_files: list[str],
    summary: dict[str, Any],
    roles: dict[str, dict[str, Any]],
    findings: list[dict[str, Any]],
) -> str:
    counts = summary.get("counts", {})
    lines = [
        "## BrickAITools Multi-Agent PR Review",
        "",
        f"- **Status:** `{status}`",
        f"- **Changed files:** {len(changed_files)}",
        (
            "- **Findings:** "
            f"{summary.get('total', 0)} "
            f"(CRITICAL: {counts.get('CRITICAL', 0)}, "
            f"HIGH: {counts.get('HIGH', 0)}, "
            f"MEDIUM: {counts.get('MEDIUM', 0)}, "
            f"LOW: {counts.get('LOW', 0)})"
        ),
        "",
        "### Specialist Roles",
        "",
        "| Role | Status | Findings |",
        "| --- | --- | ---: |",
    ]
    for role in SPECIALIST_ROLES:
        info = roles[role]
        lines.append(f"| `{role}` | `{info['status']}` | {info['count']} |")

    lines.extend(["", "### Findings"])
    if not findings:
        lines.extend(["", "No issues found across all 5 specialist roles."])
    else:
        lines.append("")
        for item in findings:
            loc = item.get("file") or "<diff>"
            if item.get("line") is not None:
                loc = f"{loc}:{item['line']}"
            lines.append(
                f"- **[{item['severity']}]** `{item['role']}` ({item['rule']}) at `{loc}`: "
                f"{item['message']} — *{item['remediation']}*"
            )
    return redact_secrets("\n".join(lines) + "\n")


def _collect_gh_pr_diff(pr_number: int, workspace_root: Path) -> dict[str, Any]:
    if isinstance(pr_number, bool) or not isinstance(pr_number, int) or pr_number <= 0:
        raise ValueError("pr_number must be a positive integer")
    try:
        proc = subprocess.run(
            ["gh", "pr", "diff", str(pr_number)],
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            shell=False,
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(f"Failed to invoke gh pr diff: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "gh pr diff failed").strip()
        raise RuntimeError(f"gh pr diff {pr_number} failed: {detail}")
    diff_text = proc.stdout
    changed_files, _ = _parse_unified_diff([], diff_text)
    return {
        "ok": True,
        "mode": "gh_pr",
        "base": None,
        "head": None,
        "pr_number": pr_number,
        "root": str(workspace_root),
        "changed_files": changed_files,
        "diff_text": diff_text,
    }


def _collect_git_diff(base: str, head: str, workspace_root: Path) -> dict[str, Any]:
    if not isinstance(base, str) or not base.strip() or base.strip().startswith("-"):
        raise ValueError(f"Invalid git base ref: {base!r}")
    if not isinstance(head, str) or not head.strip() or head.strip().startswith("-"):
        raise ValueError(f"Invalid git head ref: {head!r}")
    base_ref = base.strip()
    head_ref = head.strip()

    names_proc = subprocess.run(
        ["git", "diff", "--name-only", base_ref, head_ref],
        cwd=str(workspace_root),
        capture_output=True,
        text=True,
        shell=False,
        check=False,
    )
    if names_proc.returncode != 0:
        detail = (names_proc.stderr or names_proc.stdout or "git diff --name-only failed").strip()
        raise RuntimeError(f"git diff --name-only failed: {detail}")

    diff_proc = subprocess.run(
        ["git", "diff", "-U3", base_ref, head_ref],
        cwd=str(workspace_root),
        capture_output=True,
        text=True,
        shell=False,
        check=False,
    )
    if diff_proc.returncode != 0:
        detail = (diff_proc.stderr or diff_proc.stdout or "git diff -U3 failed").strip()
        raise RuntimeError(f"git diff -U3 failed: {detail}")

    changed_files = [line.strip() for line in names_proc.stdout.splitlines() if line.strip()]
    return {
        "ok": True,
        "mode": "git",
        "base": base_ref,
        "head": head_ref,
        "pr_number": None,
        "root": str(workspace_root),
        "changed_files": changed_files,
        "diff_text": diff_proc.stdout,
    }


def collect_diff(
    base: str = "HEAD~1",
    head: str = "HEAD",
    pr_number: int | None = None,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Collect changed file list and unified diff from local git refs or GitHub PR."""
    workspace_root = Path(root).resolve() if root is not None else repo_root()
    if not workspace_root.is_dir():
        raise ValueError(f"Workspace root is not an existing directory: {workspace_root}")
    if pr_number is not None:
        return _collect_gh_pr_diff(pr_number, workspace_root)
    return _collect_git_diff(base, head, workspace_root)


def review_diff_content(
    changed_files: list[str],
    diff_text: str,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Run deterministic multi-agent checks across all 5 specialist roles on a unified diff."""
    if not isinstance(changed_files, list):
        raise ValueError("changed_files must be a list of file paths")
    if not isinstance(diff_text, str):
        raise ValueError("diff_text must be a string")

    workspace_root = Path(root).resolve() if root is not None else None
    ordered_paths, file_diffs = _parse_unified_diff(changed_files, diff_text)

    raw_findings: list[dict[str, Any]] = []
    raw_findings.extend(_check_security(file_diffs))
    raw_findings.extend(_check_architecture(file_diffs))
    raw_findings.extend(_check_performance(file_diffs))
    raw_findings.extend(_check_design_critic(file_diffs))
    raw_findings.extend(_check_video_director(file_diffs, workspace_root))

    summary = aggregate_reviews(raw_findings)
    ordered_findings = summary["findings"]
    counts = summary["counts"]
    if counts["CRITICAL"] > 0 or counts["HIGH"] > 0:
        status = "changes_requested"
    elif summary["total"] > 0:
        status = "comment"
    else:
        status = "approved"

    roles = _build_role_breakdown(ordered_findings)
    markdown = _render_markdown_report(
        status=status,
        changed_files=ordered_paths,
        summary=summary,
        roles=roles,
        findings=ordered_findings,
    )

    return {
        "ok": True,
        "status": status,
        "summary": summary,
        "roles": roles,
        "findings": ordered_findings,
        "markdown": markdown,
        "changed_files": ordered_paths,
    }


_VERDICT_LINE_RE = re.compile(r"(?im)^\s*VERDICT\s*:\s*(APPROVED|REVISE)\b")
_CROSS_MODEL_AGENTS = frozenset({"claude", "codex", "gemini", "opencode"})


def parse_adversarial_verdict(raw_output: str) -> dict[str, Any]:
    """Parse fail-closed APPROVED/REVISE verdict from cross-model reviewer output."""
    if not isinstance(raw_output, str) or not raw_output.strip():
        return {
            "ok": False,
            "verdict": "BLOCKED",
            "fail_closed": True,
            "reason": "Empty reviewer output (fail-closed).",
            "blocking_findings": [],
        }

    # Try JSON payload first (raw or fenced)
    json_match = re.search(r"\{[\s\S]*\"verdict\"[\s\S]*\}", raw_output)
    if json_match:
        try:
            parsed = json.loads(json_match.group(0))
            verdict = str(parsed.get("verdict", "")).strip().upper()
            if verdict in {"APPROVED", "REVISE"}:
                findings = parsed.get("blocking_findings", [])
                return {
                    "ok": verdict == "APPROVED",
                    "verdict": verdict,
                    "fail_closed": False,
                    "blocking_findings": findings if isinstance(findings, list) else [],
                    "raw_parsed": parsed,
                }
        except json.JSONDecodeError:
            pass

    line_match = _VERDICT_LINE_RE.search(raw_output)
    if line_match:
        verdict = line_match.group(1).upper()
        return {
            "ok": verdict == "APPROVED",
            "verdict": verdict,
            "fail_closed": False,
            "blocking_findings": [],
        }

    return {
        "ok": False,
        "verdict": "BLOCKED",
        "fail_closed": True,
        "reason": "Reviewer output lacked a valid APPROVED/REVISE verdict (fail-closed).",
        "blocking_findings": [],
    }


def cross_model_review(
    diff_text: str,
    *,
    reviewer_agent: str,
    reviewer_model: str | None = None,
    exclude_family: str | None = None,
    spec_text: str = "",
    root: Path | str | None = None,
    timeout: int = 120,
    runner: Any = None,
) -> dict[str, Any]:
    """Run an independent cross-model adversarial review with fail-closed verdict parsing."""
    agent = reviewer_agent.strip().lower()
    if agent not in _CROSS_MODEL_AGENTS:
        return {
            "ok": False,
            "verdict": "BLOCKED",
            "fail_closed": True,
            "code": "UNSUPPORTED_REVIEWER_AGENT",
            "reason": f"Unsupported reviewer_agent {reviewer_agent!r}; expected one of {sorted(_CROSS_MODEL_AGENTS)}.",
        }

    if exclude_family:
        needle = exclude_family.strip().lower()
        haystack = f"{agent} {reviewer_model or ''}".lower()
        if needle and needle in haystack:
            return {
                "ok": False,
                "verdict": "BLOCKED",
                "fail_closed": True,
                "code": "SAME_FAMILY_REJECTED",
                "reason": f"Reviewer '{agent}/{reviewer_model or 'default'}' matches excluded family '{exclude_family}'.",
            }

    workspace_root = Path(root).resolve() if root is not None else repo_root()
    reviewer_doc = workspace_root / "agents" / "reviewer.md"
    protocol = (
        reviewer_doc.read_text(encoding="utf-8", errors="ignore")
        if reviewer_doc.is_file()
        else "Review the diff across contract, security, concurrency, performance, hidden defects, and compatibility. End with VERDICT: APPROVED or VERDICT: REVISE."
    )
    bounded_diff = diff_text[:24000]
    prompt = (
        f"{protocol}\n\n"
        f"## Specification\n{spec_text or '(no spec provided)'}\n\n"
        f"## Unified Diff\n```diff\n{bounded_diff}\n```\n"
    )

    if agent == "claude":
        cmd = ["claude", "-p", *(("--model", reviewer_model) if reviewer_model else ()), prompt]
    elif agent == "codex":
        cmd = ["codex", "exec", *(("-m", reviewer_model) if reviewer_model else ()), prompt]
    elif agent == "gemini":
        cmd = ["gemini", *(("-m", reviewer_model) if reviewer_model else ()), "-p", prompt]
    else:
        cmd = ["opencode", "run", *(("-m", reviewer_model) if reviewer_model else ()), prompt]

    exec_fn = runner or subprocess.run
    try:
        proc = exec_fn(
            cmd,
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "ok": False,
            "verdict": "BLOCKED",
            "fail_closed": True,
            "code": "REVIEWER_EXECUTION_FAILED",
            "reason": f"Cross-model reviewer failed to execute: {exc}",
        }

    if proc.returncode != 0:
        err_msg = (proc.stderr or proc.stdout or f"exit code {proc.returncode}").strip()[:500]
        return {
            "ok": False,
            "verdict": "BLOCKED",
            "fail_closed": True,
            "code": "REVIEWER_NONZERO_EXIT",
            "reason": err_msg,
        }

    verdict_res = parse_adversarial_verdict(proc.stdout or "")
    verdict_res["reviewer_agent"] = agent
    verdict_res["reviewer_model"] = reviewer_model
    verdict_res["exclude_family"] = exclude_family
    return verdict_res


def review_pr(
    base: str = "HEAD~1",
    head: str = "HEAD",
    pr_number: int | None = None,
    post: bool = False,
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Collect a PR/git diff, run all 5 specialist review roles, and optionally post via gh."""
    workspace_root = Path(root).resolve() if root is not None else repo_root()
    diff_info = collect_diff(
        base=base,
        head=head,
        pr_number=pr_number,
        root=workspace_root,
    )
    report = review_diff_content(
        diff_info["changed_files"],
        diff_info["diff_text"],
        root=workspace_root,
    )
    report["base"] = diff_info["base"]
    report["head"] = diff_info["head"]
    report["pr_number"] = pr_number
    report["posted"] = False

    if post and pr_number is not None:
        try:
            proc = subprocess.run(
                ["gh", "pr", "comment", str(pr_number), "--body", report["markdown"]],
                cwd=str(workspace_root),
                capture_output=True,
                text=True,
                shell=False,
                check=False,
            )
        except OSError as exc:
            raise RuntimeError(f"Failed to invoke gh pr comment: {exc}") from exc
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "gh pr comment failed").strip()
            raise RuntimeError(f"gh pr comment {pr_number} failed: {detail}")
        report["posted"] = True

    return report
