"""Declarative YAML workflow loader, validator, review aggregator, and Spec-Gate runner."""

from __future__ import annotations

import inspect
import json
import os
import re
import subprocess
import sys
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable

try:
    from brickai.core.autofix import GO_EXTS, JS_WEB_EXTS, PYTHON_EXTS, autofix_files
    from brickai.core.checkpoint import load_checkpoint
    from brickai.core.paths import repo_root, resolve_within_root
    from brickai.core.security_audit import audit_project
except ModuleNotFoundError:  # direct script execution fallback
    from autofix import GO_EXTS, JS_WEB_EXTS, PYTHON_EXTS, autofix_files  # type: ignore[no-redef]
    from checkpoint import load_checkpoint  # type: ignore[no-redef]
    from paths import repo_root, resolve_within_root  # type: ignore[no-redef]
    from security_audit import audit_project  # type: ignore[no-redef]

SEVERITY_ORDER: dict[str, int] = {
    "CRITICAL": 0,
    "HIGH": 1,
    "MEDIUM": 2,
    "LOW": 3,
    "INFO": 4,
}
SEVERITY_ALIASES: dict[str, str] = {
    "CRITICAL": "CRITICAL",
    "CRIT": "CRITICAL",
    "HIGH": "HIGH",
    "ERROR": "HIGH",
    "MEDIUM": "MEDIUM",
    "MED": "MEDIUM",
    "WARN": "MEDIUM",
    "WARNING": "MEDIUM",
    "LOW": "LOW",
    "INFO": "INFO",
    "NOTE": "LOW",
}
STAGE_ID_RE = re.compile(r"^[a-z0-9]+(?:[_-][a-z0-9]+)*$")
TASK_ID_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
_INT_RE = re.compile(r"^-?\d+$")
_FLOAT_RE = re.compile(r"^-?\d+\.\d+$")
_SKIP_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        "dist",
        "build",
        ".brickai",
        "evaluation",
    }
)
_AUTOFIX_EXTS = PYTHON_EXTS | JS_WEB_EXTS | GO_EXTS


def _strip_inline_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_double and ch == "\\":
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx].rstrip()
    return line.rstrip()


def _split_key_value(text: str) -> tuple[str, str] | None:
    in_single = False
    in_double = False
    bracket_depth = 0
    brace_depth = 0
    for idx, ch in enumerate(text):
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch == "[":
                bracket_depth += 1
            elif ch == "]":
                bracket_depth = max(0, bracket_depth - 1)
            elif ch == "{":
                brace_depth += 1
            elif ch == "}":
                brace_depth = max(0, brace_depth - 1)
            elif ch == ":" and bracket_depth == 0 and brace_depth == 0:
                if idx + 1 == len(text) or text[idx + 1].isspace():
                    key = text[:idx].strip()
                    rest = text[idx + 1 :].strip()
                    return key, rest
    return None


def _split_flow_items(inner: str) -> list[str]:
    items: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    escaped = False
    depth = 0
    for ch in inner:
        if escaped:
            buf.append(ch)
            escaped = False
            continue
        if in_double and ch == "\\":
            buf.append(ch)
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif not in_single and not in_double:
            if ch in "[{":
                depth += 1
            elif ch in "]}":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                part = "".join(buf).strip()
                if part:
                    items.append(part)
                buf = []
                continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _unquote(raw: str) -> str:
    if len(raw) >= 2 and raw[0] == "'" and raw[-1] == "'":
        return raw[1:-1].replace("''", "'")
    if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
        inner = raw[1:-1]
        return (
            inner.replace('\\"', '"')
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace("\\\\", "\\")
        )
    return raw


def _parse_scalar(raw: str) -> Any:
    text = raw.strip()
    if not text:
        return ""
    if (text[0] == '"' and text[-1] == '"') or (text[0] == "'" and text[-1] == "'"):
        if len(text) >= 2:
            return _unquote(text)
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(item) for item in _split_flow_items(inner)]
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        if not inner:
            return {}
        mapping: dict[str, Any] = {}
        for item in _split_flow_items(inner):
            kv = _split_key_value(item)
            if kv is None:
                raise ValueError(f"Invalid inline YAML mapping entry: {item!r}")
            k, v = kv
            mapping[_unquote(k)] = _parse_scalar(v)
        return mapping
    lower = text.lower()
    if lower in {"null", "~"}:
        return None
    if lower == "true":
        return True
    if lower == "false":
        return False
    if _INT_RE.fullmatch(text):
        return int(text)
    if _FLOAT_RE.fullmatch(text):
        return float(text)
    return text


def _tokenize_yaml_lines(text: str) -> list[tuple[int, str]]:
    tokens: list[tuple[int, str]] = []
    for raw_line in text.splitlines():
        if "\t" in raw_line[: len(raw_line) - len(raw_line.lstrip("\t "))]:
            raise ValueError("Tabs are not supported for YAML indentation in subset parser.")
        cleaned = _strip_inline_comment(raw_line)
        stripped = cleaned.strip()
        if not stripped or stripped in {"---", "..."}:
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        tokens.append((indent, stripped))
    return tokens


def _parse_yaml_sequence(
    tokens: list[tuple[int, str]],
    idx: int,
    seq_indent: int,
) -> tuple[list[Any], int]:
    result: list[Any] = []
    while idx < len(tokens):
        indent, text = tokens[idx]
        if indent < seq_indent:
            break
        if indent > seq_indent:
            raise ValueError(f"Unexpected indentation at YAML sequence item: {text!r}")
        if not (text == "-" or text.startswith("- ")):
            break

        item_body = text[1:].strip()
        idx += 1
        if not item_body:
            if idx < len(tokens) and tokens[idx][0] > seq_indent:
                nested, idx = _parse_yaml_block(tokens, idx, tokens[idx][0])
                result.append(nested)
            else:
                result.append(None)
            continue

        kv = _split_key_value(item_body)
        if kv is not None:
            key, val_raw = kv
            item_map: dict[str, Any] = {}
            item_indent = seq_indent + 2
            if val_raw:
                item_map[_unquote(key)] = _parse_scalar(val_raw)
            elif idx < len(tokens) and tokens[idx][0] > seq_indent:
                child_indent = tokens[idx][0]
                nested_val, idx = _parse_yaml_block(tokens, idx, child_indent)
                item_map[_unquote(key)] = nested_val
            else:
                item_map[_unquote(key)] = None

            if idx < len(tokens) and tokens[idx][0] >= item_indent:
                more_indent = tokens[idx][0]
                if not (tokens[idx][1] == "-" or tokens[idx][1].startswith("- ")):
                    extra_map, idx = _parse_yaml_mapping(tokens, idx, more_indent)
                    item_map.update(extra_map)
            result.append(item_map)
        else:
            result.append(_parse_scalar(item_body))
    return result, idx


def _parse_yaml_mapping(
    tokens: list[tuple[int, str]],
    idx: int,
    map_indent: int,
) -> tuple[dict[str, Any], int]:
    result: dict[str, Any] = {}
    while idx < len(tokens):
        indent, text = tokens[idx]
        if indent < map_indent:
            break
        if indent > map_indent:
            raise ValueError(f"Unexpected indentation in YAML mapping: {text!r}")
        if text == "-" or text.startswith("- "):
            break

        kv = _split_key_value(text)
        if kv is None:
            raise ValueError(f"Expected 'key: value' in YAML mapping, got: {text!r}")
        key_raw, val_raw = kv
        key = _unquote(key_raw)
        idx += 1

        if val_raw:
            result[key] = _parse_scalar(val_raw)
            continue

        if idx < len(tokens):
            next_indent, next_text = tokens[idx]
            if next_indent > map_indent:
                nested, idx = _parse_yaml_block(tokens, idx, next_indent)
                result[key] = nested
                continue
            if next_indent == map_indent and (next_text == "-" or next_text.startswith("- ")):
                nested_seq, idx = _parse_yaml_sequence(tokens, idx, next_indent)
                result[key] = nested_seq
                continue
        result[key] = None
    return result, idx


def _parse_yaml_block(
    tokens: list[tuple[int, str]],
    idx: int,
    indent: int,
) -> tuple[Any, int]:
    _, text = tokens[idx]
    if text == "-" or text.startswith("- "):
        return _parse_yaml_sequence(tokens, idx, indent)
    return _parse_yaml_mapping(tokens, idx, indent)


def _parse_yaml_subset(text: str) -> dict[str, Any]:
    """Deterministic stdlib YAML-subset parser supporting maps, lists, scalars, and comments."""
    tokens = _tokenize_yaml_lines(text)
    if not tokens:
        raise ValueError("Workflow YAML is empty.")
    parsed, next_idx = _parse_yaml_block(tokens, 0, tokens[0][0])
    if next_idx != len(tokens):
        raise ValueError(f"Unparsed trailing YAML content at token {tokens[next_idx]!r}")
    if not isinstance(parsed, dict):
        raise ValueError("Workflow YAML root must be a mapping.")
    return parsed


def load_workflow(path: str | Path) -> dict[str, Any]:
    """Load a workflow YAML file via PyYAML if installed, else deterministic stdlib fallback."""
    wf_path = Path(path)
    if not wf_path.is_file():
        raise FileNotFoundError(f"Workflow file not found: {wf_path}")
    text = wf_path.read_text(encoding="utf-8")

    yaml_mod = None
    try:
        import yaml as _yaml  # type: ignore[import-untyped]

        if _yaml is not None and hasattr(_yaml, "safe_load"):
            yaml_mod = _yaml
    except ImportError:
        yaml_mod = None

    if yaml_mod is not None:
        loaded = yaml_mod.safe_load(text)
    else:
        loaded = _parse_yaml_subset(text)

    if not isinstance(loaded, dict):
        raise ValueError(f"Workflow file {str(wf_path)!r} must decode to a mapping.")
    return loaded


def _is_safe_file_within(candidate: Path, base: Path) -> bool:
    try:
        resolved_base = base.resolve()
        resolved_cand = candidate.resolve()
    except (OSError, RuntimeError):
        return False
    if not resolved_cand.is_relative_to(resolved_base):
        return False
    return resolved_cand.is_file()


def _resolve_reviewer_path(
    entry: Any,
    workspace_root: Path,
    toolkit_root: Path,
) -> tuple[str | None, str | None]:
    raw_ref: str | None = None
    if isinstance(entry, str):
        raw_ref = entry.strip()
    elif isinstance(entry, dict):
        raw_ref = str(entry.get("path") or entry.get("role") or entry.get("id") or "").strip()

    if not raw_ref:
        return None, f"Invalid reviewer entry {entry!r}: must be a non-empty string or mapping."

    rel_path = Path(raw_ref)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        return None, f"Unsafe reviewer path {raw_ref!r}: must stay within workspace/toolkit root."

    candidates: list[Path] = []
    if "/" in raw_ref or "\\" in raw_ref or raw_ref.endswith(".md"):
        candidates.append(rel_path)
    else:
        candidates.append(Path("agents") / f"{raw_ref}.md")
        candidates.append(Path("agents") / f"{raw_ref}-reviewer.md")

    for cand in candidates:
        ws_cand = workspace_root / cand
        if _is_safe_file_within(ws_cand, workspace_root):
            return cand.as_posix(), None
        tk_cand = toolkit_root / cand
        if _is_safe_file_within(tk_cand, toolkit_root):
            return cand.as_posix(), None

    tried = ", ".join(c.as_posix() for c in candidates)
    return None, f"Reviewer path not found for {raw_ref!r} (checked: {tried})."


def validate_workflow(
    workflow: dict[str, Any],
    root: Path | str | None = None,
) -> dict[str, Any]:
    """Validate workflow schema, Spec-Gate invariants, stage dependencies, and reviewer paths."""
    toolkit_root = repo_root()
    workspace_root = Path(root).resolve() if root is not None else toolkit_root
    errors: list[str] = []
    warnings: list[str] = []
    resolved_reviewers: dict[str, str] = {}

    if not isinstance(workflow, dict):
        return {
            "ok": False,
            "errors": ["Workflow must be a mapping/dictionary."],
            "warnings": [],
            "name": None,
            "version": None,
            "stage_count": 0,
            "resolved_reviewers": {},
        }

    schema_path = toolkit_root / "schemas" / "workflow.schema.json"
    if schema_path.is_file():
        try:
            import jsonschema  # type: ignore[import-untyped]

            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            validator = jsonschema.Draft202012Validator(
                schema, format_checker=jsonschema.FormatChecker()
            )
            for err in validator.iter_errors(workflow):
                loc = "/".join(str(p) for p in err.absolute_path) or "root"
                errors.append(f"Schema error at {loc}: {err.message}")
        except ImportError:
            pass

    for req_key in ("name", "version", "stages"):
        if req_key not in workflow or workflow[req_key] in (None, ""):
            msg = f"Missing required workflow field '{req_key}'."
            if msg not in errors:
                errors.append(msg)

    name = workflow.get("name")
    if name is not None and (not isinstance(name, str) or not name.strip()):
        errors.append("Workflow 'name' must be a non-empty string.")

    version = workflow.get("version")
    if version is not None and (isinstance(version, bool) or not isinstance(version, (str, int, float))):
        errors.append("Workflow 'version' must be a string or number.")

    stages = workflow.get("stages")
    if not isinstance(stages, list) or not stages:
        if "Workflow 'stages' must be a non-empty list." not in errors:
            errors.append("Workflow 'stages' must be a non-empty list.")
        return {
            "ok": False,
            "errors": errors,
            "warnings": warnings,
            "name": name,
            "version": version,
            "stage_count": 0,
            "resolved_reviewers": {},
        }

    seen_ids: set[str] = set()
    stage_by_id: dict[str, dict[str, Any]] = {}
    for idx, stage in enumerate(stages):
        if not isinstance(stage, dict):
            errors.append(f"Stage at index {idx} must be a mapping.")
            continue
        stage_id = stage.get("id")
        if not isinstance(stage_id, str) or not STAGE_ID_RE.fullmatch(stage_id):
            errors.append(f"Stage at index {idx} has invalid id {stage_id!r}.")
            continue
        if stage_id in seen_ids:
            errors.append(f"Duplicate stage id {stage_id!r}.")
            continue

        requires = stage.get("requires", [])
        if requires is not None:
            if not isinstance(requires, list) or not all(
                isinstance(dep, str) and dep for dep in requires
            ):
                errors.append(f"Stage '{stage_id}' field 'requires' must be a list of strings.")
            else:
                for dep in requires:
                    if dep not in seen_ids:
                        errors.append(
                            f"Stage '{stage_id}' requires unknown or later stage '{dep}'."
                        )

        seen_ids.add(stage_id)
        stage_by_id[stage_id] = stage

        reviewers = stage.get("reviewers")
        if reviewers is not None:
            if not isinstance(reviewers, list) or not reviewers:
                errors.append(f"Stage '{stage_id}' field 'reviewers' must be a non-empty list.")
            else:
                for rev in reviewers:
                    resolved, err_msg = _resolve_reviewer_path(rev, workspace_root, toolkit_root)
                    if err_msg is not None:
                        errors.append(f"Stage '{stage_id}': {err_msg}")
                    elif resolved is not None:
                        resolved_reviewers[str(rev)] = resolved

    spec_gate = stage_by_id.get("spec_gate")
    if spec_gate is None:
        errors.append("Workflow must define a 'spec_gate' stage.")
    else:
        if spec_gate.get("blocking") is not True:
            errors.append("Stage 'spec_gate' must set 'blocking: true'.")
        if spec_gate.get("requires_approval") is not True:
            errors.append("Stage 'spec_gate' must set 'requires_approval: true'.")

    for gated_id in ("implement", "manifest_authoring"):
        gated_stage = stage_by_id.get(gated_id)
        if gated_stage is not None:
            reqs = gated_stage.get("requires")
            if not isinstance(reqs, list) or "spec_gate" not in reqs:
                errors.append(f"Stage '{gated_id}' must declare 'requires: [spec_gate]'.")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "name": name,
        "version": version,
        "stage_count": len(stages),
        "resolved_reviewers": resolved_reviewers,
    }


def _normalize_severity(raw: Any) -> str:
    label = str(raw or "LOW").strip().upper()
    return SEVERITY_ALIASES.get(label, "LOW")


def _finding_dedup_key(finding: dict[str, Any]) -> tuple[str, str, str]:
    label = str(
        finding.get("rule")
        or finding.get("title")
        or finding.get("code")
        or finding.get("id")
        or finding.get("message")
        or ""
    ).strip().lower()
    filepath = str(finding.get("file") or finding.get("path") or "").strip()
    line = finding.get("line")
    line_key = "" if line is None else str(line).strip()
    return label, filepath, line_key


def aggregate_reviews(findings: list[dict[str, Any]]) -> dict[str, Any]:
    """Deduplicate findings by (rule/title, file, line) and sort CRITICAL > HIGH > MEDIUM > LOW."""
    if not isinstance(findings, list):
        raise ValueError("findings must be a list of finding mappings.")

    deduped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for raw in findings:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        sev = _normalize_severity(item.get("severity"))
        item["severity"] = sev
        key = _finding_dedup_key(item)

        existing = deduped.get(key)
        if existing is None:
            deduped[key] = item
        else:
            existing_rank = SEVERITY_ORDER.get(existing["severity"], 99)
            new_rank = SEVERITY_ORDER.get(sev, 99)
            if new_rank < existing_rank:
                deduped[key] = item

    def _sort_key(item: dict[str, Any]) -> tuple[int, str, int, str]:
        sev_rank = SEVERITY_ORDER.get(item["severity"], 99)
        filepath = str(item.get("file") or item.get("path") or "")
        raw_line = item.get("line")
        try:
            line_num = int(raw_line) if raw_line is not None else 0
        except (TypeError, ValueError):
            line_num = 0
        label = str(item.get("rule") or item.get("title") or item.get("code") or "")
        return sev_rank, filepath, line_num, label

    ordered = sorted(deduped.values(), key=_sort_key)
    counts = {"CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "LOW": 0}
    for item in ordered:
        sev = item["severity"]
        if sev in counts:
            counts[sev] += 1

    return {
        "ok": True,
        "total": len(ordered),
        "duplicates_removed": len(findings) - len(ordered),
        "has_critical": counts["CRITICAL"] > 0,
        "counts": counts,
        "findings": ordered,
    }


def _collect_source_files(workspace_root: Path) -> list[Path]:
    collected: list[Path] = []
    for current, dirs, files in os.walk(workspace_root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
        for name in sorted(files):
            path = Path(current) / name
            if path.is_symlink() or not path.is_file():
                continue
            if path.suffix.lower() in _AUTOFIX_EXTS:
                collected.append(path)
    return collected


def _invoke_gate_runner(
    gate_runner: Callable[..., Any],
    stage: dict[str, Any],
    workspace_root: Path,
) -> dict[str, Any]:
    sig = inspect.signature(gate_runner)
    params = list(sig.parameters.values())
    accepts_var_kw = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in params)
    names = [p.name for p in params]

    if "gate" in names or "gate_name" in names:
        gates = stage.get("gates") or [stage["id"]]
        combined_findings: list[dict[str, Any]] = []
        gate_results: list[Any] = []
        all_ok = True
        for gate in gates:
            gate_label = gate.get("name") if isinstance(gate, dict) else str(gate)
            kwargs: dict[str, Any] = {
                "gate": gate_label,
                "gate_name": gate_label,
                "stage": stage,
                "stage_id": stage["id"],
                "root": workspace_root,
            }
            filtered = kwargs if accepts_var_kw else {k: v for k, v in kwargs.items() if k in names}
            out = gate_runner(**filtered)
            gate_results.append(out)
            if isinstance(out, dict):
                if out.get("ok") is False:
                    all_ok = False
                if isinstance(out.get("findings"), list):
                    combined_findings.extend(out["findings"])
            elif out is False:
                all_ok = False
        return {"ok": all_ok, "gates": gate_results, "findings": combined_findings}

    if accepts_var_kw:
        out = gate_runner(
            stage_id=stage["id"],
            stage=stage,
            gates=stage.get("gates", []),
            root=workspace_root,
        )
    elif len(params) == 0:
        out = gate_runner()
    elif len(params) == 1:
        arg = stage["id"] if names[0] in {"stage_id", "name", "id"} else stage
        out = gate_runner(arg)
    else:
        first_arg: Any = stage["id"] if names[0] in {"stage_id", "name", "id"} else stage
        second_arg: Any = workspace_root if names[1] in {"root", "workspace", "workspace_root"} else stage
        out = gate_runner(first_arg, second_arg)

    if isinstance(out, dict):
        result = dict(out)
        result.setdefault("ok", True)
        return result
    if isinstance(out, bool):
        return {"ok": out}
    return {"ok": True, "result": out}


def _audit_findings_from_report(report: dict[str, Any]) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    scanners = report.get("scanners", {})
    if not isinstance(scanners, dict):
        return collected
    for scanner_name, data in scanners.items():
        if not isinstance(data, dict):
            continue
        for row in data.get("findings", []):
            if isinstance(row, dict):
                collected.append(
                    {
                        "rule": row.get("rule") or row.get("id") or scanner_name,
                        "file": row.get("path") or row.get("file") or row.get("source") or "",
                        "line": row.get("line"),
                        "severity": row.get("severity") or "HIGH",
                        "scanner": scanner_name,
                    }
                )
    return collected


def _run_builtin_stage(
    stage: dict[str, Any],
    workspace_root: Path,
) -> tuple[bool, dict[str, Any], list[dict[str, Any]]]:
    stage_id = stage["id"]
    gates = [
        g.get("name") if isinstance(g, dict) else str(g)
        for g in (stage.get("gates") or [])
    ]
    findings: list[dict[str, Any]] = []
    details: dict[str, Any] = {}
    stage_ok = True

    if stage_id == "autofix" or "autofix" in gates:
        targets = _collect_source_files(workspace_root)
        if targets:
            af_res = autofix_files(targets, root=workspace_root)
        else:
            af_res = {"ok": True, "fixed_files": [], "tools_used": [], "remaining_errors": []}
        details["autofix"] = af_res
        if not af_res.get("ok", True):
            stage_ok = False

    if "pytest" in gates:
        has_tests = (workspace_root / "tests").is_dir() or any(workspace_root.glob("test_*.py"))
        if has_tests:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q"],
                cwd=str(workspace_root),
                capture_output=True,
                text=True,
                check=False,
            )
            passed = proc.returncode in {0, 5}
            details["pytest"] = {"ok": passed, "returncode": proc.returncode}
            if not passed:
                stage_ok = False
        else:
            details["pytest"] = {"ok": True, "skipped": True, "reason": "no tests in workspace"}

    if "brickai_audit_security" in gates or "audit_security" in gates:
        audit_res = audit_project(workspace_root, offline=True)
        extracted = _audit_findings_from_report(audit_res)
        findings.extend(extracted)
        audit_ok = audit_res.get("status") not in {"findings", "blocked"}
        details["brickai_audit_security"] = {"ok": audit_ok, "status": audit_res.get("status")}
        if not audit_ok:
            stage_ok = False

    if "playwright_static_gate" in gates or stage_id == "web_verify":
        if (workspace_root / "index.html").is_file() or (workspace_root / "site.manifest.json").is_file():
            from brickai.studios.web_auditor import verify_web_ui

            target = workspace_root / "index.html" if (workspace_root / "index.html").is_file() else workspace_root
            web_res = verify_web_ui(path=target, root=workspace_root)
            details["web_verify"] = web_res
            if not web_res.get("ok", False):
                stage_ok = False
        else:
            details["web_verify"] = {"ok": True, "skipped": True, "reason": "no web artifacts found"}

    if any(g in gates for g in ("anti_word_soup", "dom_overflow")) or stage_id == "deck_verify":
        manifest = workspace_root / "deck.manifest.json"
        if manifest.is_file():
            from brickai.studios.deck_builder import verify_deck

            deck_res = verify_deck(manifest, root=workspace_root)
            details["deck_verify"] = deck_res
            if not deck_res.get("ok", False):
                stage_ok = False
        else:
            details["deck_verify"] = {"ok": True, "skipped": True, "reason": "no deck.manifest.json found"}

    if any(g in gates for g in ("video_pacing", "caption_density", "media_syntax")) or stage_id == "video_verify":
        manifest = workspace_root / "video.manifest.json"
        if manifest.is_file() or (workspace_root / "scene.py").is_file():
            from brickai.studios.video_builder import verify_video

            video_res = verify_video(workspace_root, root=workspace_root)
            details["video_verify"] = video_res
            if not video_res.get("ok", False):
                stage_ok = False
        else:
            details["video_verify"] = {"ok": True, "skipped": True, "reason": "no video.manifest.json found"}

    return stage_ok, details, findings


def _resolve_workflow_file(workflow_path: str | Path, workspace_root: Path) -> Path:
    raw = Path(workflow_path)
    if raw.is_absolute():
        return raw.resolve()
    ws_candidate = (workspace_root / raw).resolve()
    if ws_candidate.is_file():
        return ws_candidate
    tk_candidate = (repo_root() / raw).resolve()
    if tk_candidate.is_file():
        return tk_candidate
    return ws_candidate


def run_workflow(
    workflow_path: str | Path,
    *,
    task_id: str | None = None,
    dry_run: bool = False,
    root: Path | str | None = None,
    gate_runner: Callable[..., Any] | None = None,
) -> dict[str, Any]:
    """Validate and execute/simulate a declarative YAML workflow with Spec-Gate enforcement."""
    workspace_root = Path(root).resolve() if root is not None else repo_root()
    resolved_path = _resolve_workflow_file(workflow_path, workspace_root)
    workflow = load_workflow(resolved_path)
    validation = validate_workflow(workflow, root=workspace_root)

    if not validation["ok"]:
        return {
            "ok": False,
            "code": "INVALID_WORKFLOW",
            "workflow": workflow.get("name") or resolved_path.stem,
            "workflow_path": str(resolved_path),
            "task_id": task_id,
            "dry_run": dry_run,
            "errors": validation["errors"],
            "warnings": validation["warnings"],
            "stages": [],
            "review_summary": aggregate_reviews([]),
        }

    checkpoint: dict[str, Any] | None = None
    spec_approved: bool | None = None
    if task_id is not None:
        checkpoint = load_checkpoint(task_id, root=workspace_root)
        spec_approved = bool(checkpoint is not None and checkpoint.get("spec_approved") is True)
    elif not dry_run:
        spec_approved = False

    if checkpoint is not None:
        retry_count = int(checkpoint.get("retry_count", 0))
        max_retries = int(checkpoint.get("max_retries", 2))
        if retry_count > max_retries:
            return {
                "ok": False,
                "blocked_at": "retry_budget",
                "code": "RETRY_BUDGET_EXCEEDED",
                "retry_count": retry_count,
                "max_retries": max_retries,
                "remediation": (
                    f"Retry budget exceeded ({retry_count} > {max_retries}) for task '{task_id}'. "
                    "Stop patching, revert the failing diff, and return to spec_gate for root-cause re-planning."
                ),
                "workflow": workflow["name"],
                "workflow_path": str(resolved_path),
                "task_id": task_id,
                "dry_run": dry_run,
                "spec_approved": spec_approved,
                "stages": [],
                "review_summary": aggregate_reviews([]),
            }

    stage_results: list[dict[str, Any]] = []
    stage_statuses: dict[str, str] = {}
    all_findings: list[dict[str, Any]] = []
    overall_ok = True

    for stage in workflow["stages"]:
        stage_id = stage["id"]
        reqs = list(stage.get("requires", []))

        if stage_id == "spec_gate":
            if dry_run and task_id is None:
                stage_statuses[stage_id] = "simulated"
                stage_results.append(
                    {
                        "id": stage_id,
                        "status": "simulated",
                        "blocking": True,
                        "requires_approval": True,
                        "spec_approved": None,
                    }
                )
                continue

            if spec_approved is not True:
                stage_statuses[stage_id] = "blocked"
                stage_results.append(
                    {
                        "id": stage_id,
                        "status": "blocked",
                        "blocking": True,
                        "requires_approval": True,
                        "spec_approved": False,
                    }
                )
                target_id = task_id or "<task_id>"
                return {
                    "ok": False,
                    "blocked_at": "spec_gate",
                    "code": "SPEC_GATE_BLOCKED",
                    "remediation": (
                        f"Spec-Gate approval required before running '{workflow['name']}'. "
                        f"Approve with: brickai checkpoint save {target_id} --spec-approved --spec-summary '<summary>'"
                    ),
                    "workflow": workflow["name"],
                    "workflow_path": str(resolved_path),
                    "task_id": task_id,
                    "dry_run": dry_run,
                    "spec_approved": False,
                    "stages": stage_results,
                    "review_summary": aggregate_reviews([]),
                }

            status = "simulated" if dry_run else "passed"
            stage_statuses[stage_id] = status
            stage_results.append(
                {
                    "id": stage_id,
                    "status": status,
                    "blocking": True,
                    "requires_approval": True,
                    "spec_approved": True,
                }
            )
            continue

        if any(stage_statuses.get(dep) in {"failed", "blocked", "skipped"} for dep in reqs):
            stage_statuses[stage_id] = "skipped"
            stage_results.append({"id": stage_id, "status": "skipped", "requires": reqs})
            continue

        entry: dict[str, Any] = {"id": stage_id, "requires": reqs}
        for meta_key in ("skill", "role", "tool", "manifest", "mode", "gates", "reviewers"):
            if meta_key in stage:
                entry[meta_key] = stage[meta_key]

        if dry_run:
            stage_statuses[stage_id] = "simulated"
            entry["status"] = "simulated"
            stage_results.append(entry)
            continue

        has_gates = bool(stage.get("gates")) or stage_id in {
            "autofix",
            "verify",
            "web_verify",
            "deck_verify",
            "video_verify",
            "parallel_review",
        }
        if gate_runner is not None and (has_gates or stage.get("mode") == "parallel"):
            runner_out = _invoke_gate_runner(gate_runner, stage, workspace_root)
            stage_ok = bool(runner_out.get("ok", True))
            if isinstance(runner_out.get("findings"), list):
                all_findings.extend(runner_out["findings"])
            entry["gate_output"] = runner_out
        else:
            stage_ok, details, stage_findings = _run_builtin_stage(stage, workspace_root)
            if details:
                entry["details"] = details
            all_findings.extend(stage_findings)

        status = "passed" if stage_ok else "failed"
        if not stage_ok:
            overall_ok = False
        stage_statuses[stage_id] = status
        entry["status"] = status
        stage_results.append(entry)

    review_summary = aggregate_reviews(all_findings)
    return {
        "ok": overall_ok,
        "workflow": workflow["name"],
        "workflow_path": str(resolved_path),
        "task_id": task_id,
        "dry_run": dry_run,
        "spec_approved": spec_approved,
        "resolved_reviewers": validation["resolved_reviewers"],
        "stages": stage_results,
        "review_summary": review_summary,
    }


def _validate_worktree_tasks(
    tasks: list[dict[str, Any]],
    workspace_root: Path,
) -> list[dict[str, Any]]:
    if not isinstance(tasks, list):
        raise ValueError("tasks must be a list of task mappings.")

    worktrees_base, resolved_root = resolve_within_root(
        Path(".brickai") / "worktrees", workspace_root
    )
    validated: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for idx, task in enumerate(tasks):
        if not isinstance(task, Mapping):
            raise ValueError(f"Task at index {idx} must be a mapping.")
        task_id = task.get("id")
        if not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id):
            raise ValueError(
                f"Task at index {idx} has invalid id {task_id!r}; must match ^[a-zA-Z0-9_-]+$."
            )
        if task_id in seen_ids:
            raise ValueError(f"Duplicate task id {task_id!r}.")
        seen_ids.add(task_id)

        title = task.get("title")
        prompt = task.get("prompt")
        if title is not None and not isinstance(title, str):
            raise ValueError(f"Task {task_id!r} field 'title' must be a string.")
        if prompt is not None and not isinstance(prompt, str):
            raise ValueError(f"Task {task_id!r} field 'prompt' must be a string.")
        has_title = isinstance(title, str) and bool(title.strip())
        has_prompt = isinstance(prompt, str) and bool(prompt.strip())
        if not (has_title or has_prompt):
            raise ValueError(
                f"Task {task_id!r} must include a non-empty 'title' or 'prompt'."
            )

        wt_path, _ = resolve_within_root(
            Path(".brickai") / "worktrees" / task_id, resolved_root
        )
        if wt_path.parent != worktrees_base:
            raise ValueError(
                f"Worktree path for {task_id!r} escaped '{worktrees_base}'."
            )

        validated.append(
            {
                "id": task_id,
                "title": title,
                "prompt": prompt,
                "task": dict(task),
                "wt_path": wt_path,
            }
        )

    return validated


def _cleanup_worktrees(
    created_worktrees: list[Path],
    workspace_root: Path,
    *,
    prune: bool,
) -> None:
    for wt_path in reversed(created_worktrees):
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(wt_path)],
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            shell=False,
            check=False,
        )
    if prune:
        subprocess.run(
            ["git", "worktree", "prune"],
            cwd=str(workspace_root),
            capture_output=True,
            text=True,
            shell=False,
            check=False,
        )


def run_parallel_worktrees(
    tasks: list[dict[str, Any]],
    *,
    root: str | Path | None = None,
    dry_run: bool = False,
    worker_fn: Callable[[dict[str, Any], Path], dict[str, Any]] | None = None,
    max_workers: int = 4,
) -> dict[str, Any]:
    """Run task workers concurrently in isolated detached git worktrees and aggregate findings."""
    if isinstance(max_workers, bool) or not isinstance(max_workers, int) or max_workers < 1:
        raise ValueError("max_workers must be a positive integer.")

    workspace_root = Path(root).resolve() if root is not None else repo_root()
    validated = _validate_worktree_tasks(tasks, workspace_root)

    if dry_run:
        planned = []
        for item in validated:
            entry: dict[str, Any] = {
                "id": item["id"],
                "worktree_path": str(item["wt_path"]),
                "status": "planned",
            }
            if item["title"] is not None:
                entry["title"] = item["title"]
            if item["prompt"] is not None:
                entry["prompt"] = item["prompt"]
            planned.append(entry)
        return {
            "ok": True,
            "dry_run": True,
            "tasks": planned,
            "aggregated_review": {"total": 0, "findings": []},
        }

    if not validated:
        return {
            "ok": True,
            "dry_run": False,
            "tasks": [],
            "aggregated_review": aggregate_reviews([]),
        }

    worktrees_base, workspace_root = resolve_within_root(
        Path(".brickai") / "worktrees", workspace_root
    )
    worktrees_base.mkdir(parents=True, exist_ok=True)

    created_worktrees: list[Path] = []
    git_attempted = False
    all_findings: list[dict[str, Any]] = []
    task_results: list[dict[str, Any]] = []
    overall_ok = True

    def _run_one(task_copy: dict[str, Any], wt_path: Path) -> dict[str, Any]:
        if worker_fn is None:
            return {"ok": True, "status": "ready"}
        out = worker_fn(task_copy, wt_path)
        if not isinstance(out, dict):
            raise TypeError(f"worker_fn must return a dict, got {type(out).__name__}")
        return out

    try:
        for item in validated:
            wt_path = item["wt_path"]
            if wt_path.exists():
                raise RuntimeError(f"Worktree path already exists: {wt_path}")
            git_attempted = True
            proc = subprocess.run(
                ["git", "worktree", "add", "--detach", str(wt_path), "HEAD"],
                cwd=str(workspace_root),
                capture_output=True,
                text=True,
                shell=False,
                check=False,
            )
            if proc.returncode != 0:
                detail = (proc.stderr or proc.stdout or "git worktree add failed").strip()
                raise RuntimeError(
                    f"Failed to create git worktree for {item['id']!r}: {detail}"
                )
            created_worktrees.append(wt_path)

        effective_workers = min(max_workers, len(validated))
        futures = []
        with ThreadPoolExecutor(max_workers=effective_workers) as executor:
            for item in validated:
                fut = executor.submit(_run_one, dict(item["task"]), item["wt_path"])
                futures.append((item, fut))
            for item, fut in futures:
                worker_out = fut.result()
                task_ok = bool(worker_out.get("ok", True))
                if not task_ok:
                    overall_ok = False
                findings = worker_out.get("findings")
                if isinstance(findings, list):
                    all_findings.extend(findings)
                task_entry: dict[str, Any] = {
                    "id": item["id"],
                    "worktree_path": str(item["wt_path"]),
                    "ok": task_ok,
                    "status": str(
                        worker_out.get("status", "completed" if task_ok else "failed")
                    ),
                    "result": worker_out,
                }
                if item["title"] is not None:
                    task_entry["title"] = item["title"]
                if item["prompt"] is not None:
                    task_entry["prompt"] = item["prompt"]
                task_results.append(task_entry)
    finally:
        _cleanup_worktrees(created_worktrees, workspace_root, prune=git_attempted)

    return {
        "ok": overall_ok,
        "dry_run": False,
        "tasks": task_results,
        "aggregated_review": aggregate_reviews(all_findings),
    }
