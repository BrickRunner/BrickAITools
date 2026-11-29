#!/usr/bin/env python3
"""Measure local discovery response size with a labeled tokenizer proxy."""
import argparse
import importlib.metadata
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--encoding", help="optional tiktoken encoding, e.g. cl100k_base")
    args = parser.parse_args()
    encoder = None
    if args.encoding:
        try:
            import tiktoken
            encoder = tiktoken.get_encoding(args.encoding)
        except (ImportError, ValueError) as exc:
            parser.error(f"cannot load tokenizer: {exc}")
    tasks = json.loads((ROOT / "evaluation/tasks.json").read_text(encoding="utf-8"))["tasks"]
    rows = []
    for task in tasks:
        output = subprocess.check_output(
            [sys.executable, str(ROOT / "core/discovery/discover.py"), task["input"], "--kind", task["kind"]],
            cwd=ROOT, text=True,
        )
        row = {"task_id": task["id"], "kind": task["kind"], "characters": len(output),
               "expected_resource_listed": task["expected_resource"] in output}
        if encoder:
            row["tokens"] = len(encoder.encode(output))
        else:
            row["estimated_tokens"] = round(len(output) / 4)
        rows.append(row)
    print(json.dumps({"method": (f"tiktoken {importlib.metadata.version('tiktoken')}:{args.encoding} proxy on exact local discovery output, not provider-reported context usage" if encoder else "characters/4 rough estimate on exact local discovery output"), "rows": rows}, indent=2))


if __name__ == "__main__":
    main()
