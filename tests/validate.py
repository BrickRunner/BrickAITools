#!/usr/bin/env python3
"""Structural checks; optional jsonschema validates published schemas."""
import argparse
import hashlib
import ipaddress
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
KINDS = {"skill", "knowledge", "workflow", "role", "tool"}
STATES = {"verified", "reviewed", "experimental", "unverified", "deprecated"}
REQUIRED = {"id", "kind", "title", "description", "domain", "tags", "path", "version", "source", "license", "owner", "created", "updated", "reviewed", "applicable", "compatibility", "verification", "dependencies"}
LINK = re.compile(r"(?<!!)\[[^]]+\]\(([^)]+)\)")
SECRET = re.compile(r"(?i)(?:api[_-]?key|secret|token|password)\s*[:=]\s*['\"]?(?!example|placeholder|none|<)[A-Za-z0-9_\-/+=]{20,}")


def validate_official_sources(path):
    if not path.is_file():
        return []
    try:
        sources = json.loads(path.read_text(encoding="utf-8"))["sources"]
    except (OSError, UnicodeError, json.JSONDecodeError, KeyError, TypeError):
        return ["official sources: unreadable catalog"]
    if not isinstance(sources, list):
        return ["official sources: sources must be an array"]
    issues = []
    ids, urls = set(), set()
    required = {"id", "topic", "aliases", "intent_terms", "url", "owner", "source_type",
                "provenance", "license", "reviewed_at", "version_scope", "priority"}
    for source in sources:
        if not isinstance(source, dict) or required - source.keys():
            issues.append("official sources: incomplete record")
            continue
        rid, url = source["id"], source["url"]
        if not isinstance(rid, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", rid) or rid in ids:
            issues.append(f"official sources: invalid or duplicate ID {rid}")
        ids.add(rid)
        parsed = urlparse(url) if isinstance(url, str) else None
        host = parsed.hostname if parsed else None
        unsafe = not parsed or parsed.scheme != "https" or not host or parsed.username or parsed.password
        if host:
            unsafe = unsafe or host == "localhost" or host.endswith((".localhost", ".local", ".internal"))
            try:
                ipaddress.ip_address(host)
            except ValueError:
                pass
            else:
                unsafe = True
        if unsafe or url in urls:
            issues.append(f"official sources: unsafe or duplicate URL {url}")
        urls.add(url)
        if not all(isinstance(source[key], str) and source[key].strip() for key in
                   ("topic", "owner", "source_type", "provenance", "license", "version_scope")):
            issues.append(f"official sources: incomplete text metadata {rid}")
        if not isinstance(source["aliases"], list) or not source["aliases"] or not all(
                isinstance(word, str) and word for word in source["aliases"]):
            issues.append(f"official sources: invalid aliases {rid}")
        if not isinstance(source["intent_terms"], list) or not all(
                isinstance(word, str) and word for word in source["intent_terms"]):
            issues.append(f"official sources: invalid intent terms {rid}")
        if isinstance(source["priority"], bool) or not isinstance(source["priority"], int):
            issues.append(f"official sources: invalid priority {rid}")
        if "version_major" in source and (isinstance(source["version_major"], bool) or
                                           not isinstance(source["version_major"], int) or
                                           source["version_major"] < 0):
            issues.append(f"official sources: invalid version major {rid}")
        if "version_title_marker" in source and (not isinstance(source["version_title_marker"], str) or
                                                  not source["version_title_marker"].strip() or
                                                  "version_major" not in source):
            issues.append(f"official sources: invalid version title marker {rid}")
        try:
            date.fromisoformat(source["reviewed_at"])
        except (ValueError, TypeError):
            issues.append(f"official sources: invalid review date {rid}")
    return issues


def validate(root=ROOT, require_schema=False):
    root = Path(root).resolve()
    issues = []
    try:
        data = json.loads((root / "manifests/resources.json").read_text())
        domain_data = json.loads((root / "manifests/domains.json").read_text())
        benchmark_data = json.loads((root / "evaluation/tasks.json").read_text()) if (root / "evaluation/tasks.json").is_file() else None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return [f"cannot read registry JSON: {exc}"], 0
    if not isinstance(data, dict) or not isinstance(data.get("resources"), list):
        return ["registry must contain a resources array"], 0
    if not isinstance(domain_data, dict) or not isinstance(domain_data.get("domains"), list):
        return ["domain registry must contain a domains array"], 0
    issues.extend(validate_official_sources(root / "manifests/official_sources.json"))
    schema_files = (
        ("resources", data, root / "schemas/resource.schema.json"),
        ("domains", domain_data, root / "schemas/domains.schema.json"),
        ("benchmark tasks", benchmark_data, root / "schemas/benchmark-task.schema.json"),
    )
    try:
        import jsonschema
    except ImportError:
        if require_schema:
            issues.append("jsonschema is required for the schema release gate")
    else:
        for label, document, schema_path in schema_files:
            if document is None:
                if require_schema and label == "benchmark tasks" and root == ROOT:
                    issues.append("benchmark tasks: missing document")
                continue
            if not schema_path.is_file():
                if require_schema:
                    issues.append(f"{label}: missing schema file")
                continue
            try:
                schema = json.loads(schema_path.read_text(encoding="utf-8"))
                jsonschema.Draft202012Validator.check_schema(schema)
                validator = jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())
                for error in validator.iter_errors(document):
                    location = "/".join(map(str, error.absolute_path)) or "root"
                    issues.append(f"{label} schema {location}: {error.message}")
            except (OSError, UnicodeError, json.JSONDecodeError, jsonschema.exceptions.SchemaError) as exc:
                issues.append(f"{label}: schema validation error: {exc}")
    domain_ids = [item["id"] for item in domain_data["domains"] if isinstance(item, dict) and isinstance(item.get("id"), str)]
    domains = set(domain_ids)
    if len(domain_ids) != len(domains):
        issues.append("duplicate domain ID")
    if data.get("schema_version") != "1.0":
        issues.append("invalid schema_version")
    ids = set()
    paths = set()
    resource_digests = {}
    for item in data["resources"]:
        if not isinstance(item, dict):
            issues.append("resource must be an object")
            continue
        missing = REQUIRED - item.keys()
        if missing:
            issues.append(f"{item.get('id', '?')}: missing {sorted(missing)}")
            continue
        rid = item["id"]
        if not isinstance(rid, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", rid) or rid in ids:
            issues.append(f"invalid or duplicate ID: {rid}")
        if isinstance(rid, str):
            ids.add(rid)
        if not isinstance(item["kind"], str) or item["kind"] not in KINDS or not isinstance(item["verification"], str) or item["verification"] not in STATES:
            issues.append(f"{rid}: invalid kind or verification")
        if not isinstance(item["domain"], str) or item["domain"] not in domains:
            issues.append(f"{rid}: unknown domain")
        if set(item) - REQUIRED - {"ecosystem"}:
            issues.append(f"{rid}: unexpected metadata fields {sorted(set(item) - REQUIRED - {'ecosystem'})}")
        if "ecosystem" in item:
            meta = item["ecosystem"]
            if not isinstance(meta, dict):
                issues.append(f"{rid}: ecosystem must be an object")
            else:
                if meta.get("cost_model") in {"paid_required", "requires_verification"} and meta.get("integration_status") == "available":
                    issues.append(f"{rid}: unverified or paid resource cannot be available")
                if meta.get("integration_status") in {"available", "pilot"} and not meta.get("evidence_urls"):
                    issues.append(f"{rid}: integrated resource lacks cost/license evidence")
                if item.get("source") != "project-authored" and meta.get("integration_status") in {"available", "optional", "pilot"}:
                    if meta.get("card_required") is not False or meta.get("mandatory_paid_dependency") is not False:
                        issues.append(f"{rid}: external resource lacks verified card/payment flags")
                    for field in ("software_cost", "self_host_cost", "storage_cost", "traffic_cost", "inference_cost", "api_key_required", "registration_required"):
                        if field not in meta:
                            issues.append(f"{rid}: external resource lacks {field}")
        if (not isinstance(item["tags"], list) or not item["tags"] or
                not all(isinstance(tag, str) and tag for tag in item["tags"]) or
                not isinstance(item["dependencies"], list) or
                not all(isinstance(dep, str) for dep in item["dependencies"] if isinstance(item["dependencies"], list)) or
                not all(isinstance(item[key], str) and item[key].strip() for key in ("title", "description", "version", "source", "license", "owner", "applicable", "compatibility")) or
                (isinstance(item["description"], str) and len(item["description"]) < 12)):
            issues.append(f"{rid}: incomplete metadata")
        dates = {}
        for field in ("created", "updated", "reviewed"):
            try:
                dates[field] = date.fromisoformat(item[field])
            except (ValueError, TypeError):
                issues.append(f"{rid}: invalid {field} date")
        if len(dates) == 3 and not (dates["created"] <= dates["updated"] <= dates["reviewed"]):
            issues.append(f"{rid}: date order must be created <= updated <= reviewed")
        if not isinstance(item["path"], str):
            issues.append(f"{rid}: path must be a string")
            continue
        rel = Path(item["path"])
        resolved = (root / rel).resolve()
        if rel.is_absolute() or ".." in rel.parts or not resolved.is_relative_to(root):
            issues.append(f"{rid}: unsafe path {rel}")
            continue
        if not (root / rel).is_file():
            issues.append(f"{rid}: missing or unsafe path {rel}")
        else:
            digest = hashlib.sha256((root / rel).read_bytes()).hexdigest()
            if digest in resource_digests:
                issues.append(f"{rid}: duplicate resource content with {resource_digests[digest]}")
            else:
                resource_digests[digest] = rid
        if str(rel) in paths:
            issues.append(f"{rid}: duplicate resource path")
        paths.add(str(rel))
        if item["kind"] == "skill" and (root / rel).is_file():
            body = (root / rel).read_text()
            if not body.startswith("---\n") or not re.search(r"(?m)^name: " + re.escape(str(rid)) + r"$", body) or not re.search(r"(?m)^description: .+", body):
                issues.append(f"{rid}: invalid SKILL.md frontmatter")
            for heading in ("## When to use", "## Procedure", "## Completion"):
                if heading not in body:
                    issues.append(f"{rid}: missing {heading}")
    for item in data["resources"]:
        if not isinstance(item, dict) or not isinstance(item.get("dependencies"), list):
            continue
        for dependency in item.get("dependencies", []):
            if not isinstance(dependency, str):
                issues.append(f"{item.get('id', '?')}: dependency must be a string")
                continue
            if dependency not in ids:
                issues.append(f"{item.get('id', '?')}: unknown dependency {dependency}")
    if benchmark_data is not None:
        if not isinstance(benchmark_data, dict) or not isinstance(benchmark_data.get("tasks"), list):
            issues.append("benchmark tasks must contain a tasks array")
        else:
            task_ids = set()
            resource_map = {item["id"]: item for item in data["resources"] if isinstance(item, dict) and isinstance(item.get("id"), str)}
            for task in benchmark_data["tasks"]:
                if not isinstance(task, dict):
                    issues.append("benchmark task must be an object")
                    continue
                task_id = task.get("id")
                if not isinstance(task_id, str):
                    issues.append("benchmark task ID must be a string")
                    continue
                if task_id in task_ids:
                    issues.append(f"duplicate benchmark task: {task_id}")
                task_ids.add(task_id)
                expected = task.get("expected_resource")
                selected = resource_map.get(expected) if isinstance(expected, str) else None
                if selected is None:
                    issues.append(f"{task_id}: unknown expected resource")
                elif selected.get("domain") != task.get("domain") or selected.get("kind") != task.get("kind"):
                    issues.append(f"{task_id}: expected resource domain/kind mismatch")
                rubric = task.get("scoring_rubric")
                if isinstance(rubric, list) and isinstance(task.get("passing_score"), int) and task["passing_score"] > len(rubric):
                    issues.append(f"{task_id}: passing score exceeds rubric")
    for path in root.rglob("*.md"):
        if ".git" in path.parts or "BrickAITools_Documentation" in path.parts:
            continue
        if path.relative_to(root).parts[:2] == ("evaluation", "runs"):
            continue
        if path.is_symlink():
            continue
        body = path.read_text(encoding="utf-8")
        for target in LINK.findall(body):
            if target.startswith(("http:", "https:", "mailto:", "#")):
                continue
            clean = target.split("#", 1)[0]
            if clean and not (path.parent / clean).exists():
                issues.append(f"{path.relative_to(root)}: broken link {target}")
    for path in root.rglob("*"):
        if not path.is_file() or path.is_symlink() or any(part in {".git", "__pycache__", "BrickAITools_Documentation"} for part in path.parts):
            continue
        if path.suffix not in {".md", ".py", ".json"}:
            continue
        if SECRET.search(path.read_text(encoding="utf-8")):
            issues.append(f"{path.relative_to(root)}: possible secret")
    for path in (root / ".claude/skills").glob("*"):
        if not path.is_symlink() or not (path / "SKILL.md").is_file():
            issues.append(f"broken Claude Skill link: {path.name}")
    return issues, len(data["resources"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-schema", action="store_true", help="fail if jsonschema or a schema file is unavailable")
    args = parser.parse_args()
    problems, count = validate(require_schema=args.require_schema)
    for problem in problems:
        print("FAIL", problem)
    print(f"Checked {count} resources: {len(problems)} issue(s)")
    sys.exit(bool(problems))
