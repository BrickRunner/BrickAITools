#!/usr/bin/env python3
"""Static context-loading probe; NOT an agent token/quality benchmark."""
import argparse
import importlib.metadata
import json
from pathlib import Path
from importlib.util import module_from_spec, spec_from_file_location

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--encoding", help="optional tiktoken encoding name")
args = parser.parse_args()
encoder = None
if args.encoding:
    try:
        import tiktoken
        encoder = tiktoken.get_encoding(args.encoding)
    except (ImportError, ValueError) as exc:
        parser.error(f"cannot load tokenizer: {exc}")
spec = spec_from_file_location("discover", ROOT / "core/discovery/discover.py")
discover = module_from_spec(spec)
spec.loader.exec_module(discover)
registry = json.loads((ROOT / "manifests/resources.json").read_text())["resources"]
tasks = json.loads((ROOT / "evaluation/tasks.json").read_text())["tasks"]
body = lambda path: (ROOT / path).read_text(encoding="utf-8")
entry = body("AGENTS.md") + body("bootstrap/START.md")
all_resources = "".join(body(item["path"]) for item in registry if item["kind"] in ("skill", "knowledge"))
rows = []
for task in tasks:
    matches = discover.rank(task["input"], registry, task["domain"], task["kind"])
    if not matches:
        raise SystemExit(f"No resource discovered for {task['id']}")
    chosen = matches[0][1]
    if chosen["id"] != task["expected_resource"]:
        raise SystemExit(f"Misrouted {task['id']}: {chosen['id']} != {task['expected_resource']}")
    summary = f"{chosen['id']} {chosen['description']} {chosen['path']}"
    selected = entry + summary + body(chosen["path"])
    baseline = entry + all_resources
    row = {"task": task["id"], "baseline_characters": len(baseline), "selected_characters": len(selected), "character_reduction_percent": round(100 * (1 - len(selected) / len(baseline)), 1), "selected_resource": chosen["id"]}
    if encoder:
        before = len(encoder.encode(baseline))
        after = len(encoder.encode(selected))
        row.update({"baseline_tokens": before, "selected_tokens": after, "token_reduction_percent": round(100 * (1 - after / before), 1)})
    rows.append(row)
result = {"method": "Static comparison: identical entry plus all Skill/knowledge bodies versus entry, one CLI-style summary, and selected body. This does not measure agent usage, output quality, or task completion.", "tokenizer": f"tiktoken {importlib.metadata.version('tiktoken')}:{args.encoding} proxy encoding" if encoder else None, "rows": rows}
out = ROOT / "evaluation/context_probe_results.json"
out.write_text(json.dumps(result, indent=2) + "\n")
print(f"Wrote {out.relative_to(ROOT)} for {len(rows)} task definitions")
