"""Deterministic project and component scaffolder backed by templates/scaffolds/."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

try:
    from brickai.core.autofix import autofix_files
    from brickai.core.paths import repo_root, resolve_within_root
except ModuleNotFoundError:  # direct script execution fallback
    from autofix import autofix_files
    from paths import repo_root, resolve_within_root

ALLOWED_DECK_ENGINES = frozenset({"slidev", "reveal", "marp"})


def _scaffolds_dir() -> Path:
    return repo_root() / "templates" / "scaffolds"


def _to_snake(value: str) -> str:
    step1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", value.strip())
    step2 = re.sub(r"[^a-zA-Z0-9]+", "_", step1)
    return step2.strip("_").lower() or "item"


def _to_pascal(value: str) -> str:
    parts = [part for part in re.split(r"[^a-zA-Z0-9]+", _to_snake(value)) if part]
    return "".join(part[:1].upper() + part[1:] for part in parts) or "Item"


def _load_specs() -> dict[str, tuple[Path, dict[str, Any]]]:
    base = _scaffolds_dir()
    specs: dict[str, tuple[Path, dict[str, Any]]] = {}
    if not base.is_dir():
        return specs
    for spec_path in sorted(base.glob("*/spec.json")):
        data = json.loads(spec_path.read_text(encoding="utf-8"))
        template_id = data.get("id")
        if isinstance(template_id, str) and template_id:
            specs[template_id] = (spec_path.parent, data)
    return specs


def list_scaffolds() -> list[dict[str, Any]]:
    """Return metadata for all available scaffold templates."""
    specs = _load_specs()
    result: list[dict[str, Any]] = []
    for template_id in sorted(specs):
        _, spec = specs[template_id]
        result.append(
            {
                "id": template_id,
                "description": spec.get("description", ""),
                "required_keys": list(spec.get("required_keys", [])),
                "optional_keys": dict(spec.get("optional_keys", {})),
                "files": [entry["output"] for entry in spec.get("files", [])],
            }
        )
    return result


def _build_context(template_id: str, config: dict[str, Any], spec: dict[str, Any]) -> dict[str, str]:
    context: dict[str, str] = {}
    for key, default in spec.get("optional_keys", {}).items():
        context[key] = str(default)
    for key, val in config.items():
        context[key] = str(val)

    raw_name = str(config.get("name") or config.get("title") or template_id)
    name_snake = _to_snake(raw_name)
    name_pascal = _to_pascal(raw_name)
    context["name_snake"] = name_snake
    context["name_pascal"] = name_pascal

    prefix = context.get("prefix", "").strip()
    context["route_prefix"] = prefix if prefix else f"/{name_snake}"
    if not context.get("title"):
        context["section_title"] = name_pascal
    else:
        context["section_title"] = context["title"]
    return context


def run_scaffold(
    template_id: str,
    config: dict[str, Any],
    out_dir: str | Path,
    dry_run: bool = False,
    root: str | Path | None = None,
) -> dict[str, Any]:
    """Validate config, render a scaffold template, and optionally write + autofix files."""
    try:
        target_out_dir, workspace_root = resolve_within_root(out_dir, root)
    except ValueError as exc:
        return {"ok": False, "code": "PATH_OUTSIDE_WORKSPACE", "message": str(exc)}

    specs = _load_specs()
    if template_id not in specs:
        return {
            "ok": False,
            "code": "UNKNOWN_TEMPLATE",
            "message": f"Unknown scaffold template '{template_id}'.",
            "available": sorted(specs),
        }

    if not isinstance(config, dict):
        return {
            "ok": False,
            "code": "INVALID_CONFIG",
            "message": "config must be a dict",
        }

    template_dir, spec = specs[template_id]
    required_keys = list(spec.get("required_keys", []))
    missing = [
        key
        for key in required_keys
        if key not in config or config[key] is None or str(config[key]).strip() == ""
    ]
    if missing:
        return {
            "ok": False,
            "code": "MISSING_CONFIG_KEYS",
            "message": f"Missing required config keys for '{template_id}': {', '.join(missing)}",
            "missing_keys": missing,
        }

    if template_id == "deck-starter":
        engine = str(config.get("engine", spec.get("optional_keys", {}).get("engine", "slidev")))
        if engine not in ALLOWED_DECK_ENGINES:
            return {
                "ok": False,
                "code": "INVALID_CONFIG",
                "message": f"Unsupported deck engine '{engine}'. Expected one of: {sorted(ALLOWED_DECK_ENGINES)}",
            }

    context = _build_context(template_id, config, spec)
    rendered: dict[str, str] = {}
    written_paths: list[Path] = []

    for entry in spec.get("files", []):
        tmpl_path = template_dir / entry["template"]
        rel_out = entry["output"].format(**context)
        try:
            dest_path, _ = resolve_within_root(target_out_dir / rel_out, workspace_root)
        except ValueError as exc:
            return {"ok": False, "code": "PATH_OUTSIDE_WORKSPACE", "message": str(exc)}

        content = tmpl_path.read_text(encoding="utf-8").format(**context)
        rendered[str(dest_path)] = content
        written_paths.append(dest_path)

    autofix_result: dict[str, Any] | None = None
    if not dry_run:
        for dest_path in written_paths:
            dest_path.parent.mkdir(parents=True, exist_ok=True)
            dest_path.write_text(rendered[str(dest_path)], encoding="utf-8")
        autofix_result = autofix_files(written_paths, root=workspace_root)

    return {
        "ok": True,
        "template_id": template_id,
        "out_dir": str(target_out_dir),
        "dry_run": dry_run,
        "files": [str(p) for p in written_paths],
        "rendered": rendered if dry_run else None,
        "autofix": autofix_result,
    }
