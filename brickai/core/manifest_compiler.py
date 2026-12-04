"""Compile and validate modular resource manifests into bundled outputs."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

try:
    from brickai.core.paths import repo_root
except ModuleNotFoundError:  # direct script execution fallback
    from paths import repo_root

ID_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_schema_validator(schema_path: Path) -> Any | None:
    if not schema_path.is_file():
        return None
    try:
        import jsonschema
    except ImportError:
        return None
    schema = _load_json(schema_path)
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


def compile_manifests(
    root: Path | str | None = None,
    check_only: bool = False,
    strict: bool = False,
) -> dict[str, Any]:
    """Merge modular manifests under manifests/resources/*.json and validate them."""
    repo = repo_root(root)
    manifests_dir = repo / "manifests"
    resources_dir = manifests_dir / "resources"
    bundle_path = manifests_dir / "resources.bundle.json"
    legacy_path = manifests_dir / "resources.json"
    domains_path = manifests_dir / "domains.json"
    schema_path = repo / "schemas" / "resource.schema.json"

    issues: list[str] = []
    valid_domains: set[str] | None = None

    if not domains_path.is_file():
        issues.append("missing manifests/domains.json")
    else:
        try:
            domains_doc = _load_json(domains_path)
            domain_entries = domains_doc.get("domains") if isinstance(domains_doc, dict) else None
            if not isinstance(domain_entries, list):
                issues.append("manifests/domains.json must contain a domains array")
            else:
                valid_domains = {
                    entry["id"]
                    for entry in domain_entries
                    if isinstance(entry, dict) and isinstance(entry.get("id"), str)
                }
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            issues.append(f"invalid manifests/domains.json: {exc}")

    if not resources_dir.is_dir():
        issues.append("missing manifests/resources directory")
        result = {
            "ok": False,
            "count": 0,
            "files": [],
            "issues": issues,
            "bundle_path": str(bundle_path),
        }
        if strict:
            raise ValueError("; ".join(issues))
        return result

    files = sorted(resources_dir.glob("*.json"), key=lambda path: path.name)
    if not files:
        issues.append("no manifest files found in manifests/resources/")

    validator = None
    try:
        validator = _load_schema_validator(schema_path)
    except Exception as exc:
        issues.append(f"invalid schemas/resource.schema.json: {exc}")

    merged: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for file_path in files:
        rel_name = f"manifests/resources/{file_path.name}"
        try:
            doc = _load_json(file_path)
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            issues.append(f"{rel_name}: unreadable JSON ({exc})")
            continue

        if not isinstance(doc, dict):
            issues.append(f"{rel_name}: root must be a JSON object")
            continue
        if doc.get("schema_version") != "1.0":
            issues.append(f"{rel_name}: schema_version must be '1.0'")
        items = doc.get("resources")
        if not isinstance(items, list):
            issues.append(f"{rel_name}: resources must be a list")
            continue

        if validator is not None:
            for error in validator.iter_errors(doc):
                location = "/".join(map(str, error.absolute_path)) or "root"
                issues.append(f"{rel_name} schema {location}: {error.message}")

        for item in items:
            if not isinstance(item, dict):
                issues.append(f"{rel_name}: resource entry must be an object")
                continue
            rid = item.get("id")
            if not isinstance(rid, str) or not ID_PATTERN.fullmatch(rid):
                issues.append(f"{rel_name}: invalid resource id {rid!r}")
            elif rid in seen_ids:
                issues.append(f"{rel_name}: duplicate resource id {rid!r}")
            else:
                seen_ids.add(rid)

            domain = item.get("domain")
            if valid_domains is not None and (not isinstance(domain, str) or domain not in valid_domains):
                issues.append(f"{rel_name}: resource {rid!r} has unknown domain {domain!r}")

            merged.append(item)

    for item in merged:
        rid = item.get("id", "?")
        deps = item.get("dependencies", [])
        if not isinstance(deps, list):
            issues.append(f"resource {rid!r}: dependencies must be a list")
            continue
        for dep in deps:
            if not isinstance(dep, str) or dep not in seen_ids:
                issues.append(f"resource {rid!r}: unresolved dependency {dep!r}")

    rendered = json.dumps({"schema_version": "1.0", "resources": merged}, indent=2, ensure_ascii=False) + "\n"

    if check_only:
        if not bundle_path.is_file():
            issues.append("manifests/resources.bundle.json does not exist")
        else:
            try:
                existing = bundle_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                issues.append(f"cannot read manifests/resources.bundle.json: {exc}")
            else:
                if existing != rendered:
                    issues.append("manifests/resources.bundle.json is out of date")
    elif not issues:
        bundle_path.write_text(rendered, encoding="utf-8")
        legacy_path.write_text(rendered, encoding="utf-8")

    ok = len(issues) == 0
    result = {
        "ok": ok,
        "count": len(merged),
        "files": [f.name for f in files],
        "issues": issues,
        "bundle_path": str(bundle_path),
    }
    if strict and not ok:
        raise ValueError("; ".join(issues))
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compile modular BrickAITools resource manifests.")
    parser.add_argument("--check", action="store_true", help="Verify manifests/resources.bundle.json is up to date.")
    parser.add_argument("--root", type=Path, default=None, help="Repository root path override.")
    args = parser.parse_args(argv)

    result = compile_manifests(root=args.root, check_only=args.check)
    if result["issues"]:
        for issue in result["issues"]:
            print(f"FAIL: {issue}", file=sys.stderr)
        return 1
    mode = "Verified" if args.check else "Compiled"
    print(f"{mode} {result['count']} resources from {len(result['files'])} files -> {result['bundle_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
