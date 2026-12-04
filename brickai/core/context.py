#!/usr/bin/env python3
"""Print one matching local resource for an agent task without loading the library."""
import argparse
import json
from pathlib import Path

from discovery.discover import rank_intent, terms
from ecosystem import admitted, route_task

ROOT = Path(__file__).resolve().parents[2]


def select(query, resources, resource_id=None, domain=None, kind=None):
    if resource_id:
        selected = next((item for item in resources if item["id"] == resource_id), None)
        if selected is None:
            raise ValueError(f"unknown resource ID: {resource_id}")
        if domain and selected["domain"] != domain:
            raise ValueError(f"{resource_id}: domain does not match {domain}")
        if kind and selected["kind"] != kind:
            raise ValueError(f"{resource_id}: kind does not match {kind}")
        return selected, []
    if not domain and not kind:
        route = route_task(query, resources)
        if not route["selected"]:
            return None, []
        by_id = {item["id"]: item for item in resources}
        return by_id[route["selected"][0]], route["selected"][1:]
    matches = rank_intent(query, [item for item in resources if admitted(item)], domain, kind)
    if not matches:
        return None, []
    selected = matches[0][1]
    metadata = " ".join((selected["id"], selected["title"], " ".join(selected["tags"]),
                         selected["description"]))
    if len(terms(query) & terms(metadata)) < 2:
        return None, []
    return selected, [item["id"] for _, item in matches[1:3]]


def render(selected, alternatives, resources, toolkit_dir="BrickAITools"):
    if selected is None:
        return "No matching local resource. Use ordinary engineering judgment and verify version-sensitive facts.\n"
    rel = Path(selected["path"])
    path = (ROOT / rel).resolve()
    if rel.is_absolute() or ".." in rel.parts or not path.is_relative_to(ROOT) or not path.is_file():
        raise ValueError(f"unsafe or missing registered resource: {selected['id']}")
    body = path.read_text(encoding="utf-8")
    if selected["kind"] == "skill" and body.startswith("---\n"):
        parts = body.split("---\n", 2)
        if len(parts) == 3:
            body = parts[2].lstrip()
    index = {item["id"]: item for item in resources}
    refs = [index[dep] for dep in selected["dependencies"] if dep in index]
    lines = [f"Selected: {selected['id']} ({selected['kind']}; {selected['verification']})",
             f"Source: {toolkit_dir}/{selected['path']}", body.rstrip()]
    if refs:
        lines.append("Optional registered references: " + ", ".join(
            f"{item['id']} ({toolkit_dir}/{item['path']})" for item in refs))
    if alternatives:
        lines.append("Other possible matches: " + ", ".join(alternatives))
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", help="short task description")
    parser.add_argument("--file", type=Path, help="read task description from a local file")
    parser.add_argument("--id", help="exact registered resource ID; overrides automatic matching")
    parser.add_argument("--domain", help="exact domain ID")
    parser.add_argument("--kind", choices=("skill", "knowledge", "workflow", "role", "tool"))
    parser.add_argument("--toolkit-dir", default="BrickAITools",
                        help="path displayed in source and reference lines")
    args = parser.parse_args()
    if not (args.task or args.file or args.id):
        parser.error("provide --task, --file, or --id")
    try:
        file_text = args.file.read_text(encoding="utf-8") if args.file and not args.id else ""
        query = (args.task or "") + (".\n" if args.task and file_text else "") + file_text
        resources = json.loads((ROOT / "manifests/resources.json").read_text(encoding="utf-8"))["resources"]
        selected, alternatives = select(query, resources, args.id, args.domain, args.kind)
        print(render(selected, alternatives, resources, args.toolkit_dir), end="")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
