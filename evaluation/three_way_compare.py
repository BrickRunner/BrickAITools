#!/usr/bin/env python3
"""Aggregate a matched baseline/control/toolkit Codex run without proxy tokens."""
import argparse
import json
from pathlib import Path

from trace_metrics import summarize as trace_summary

VARIANTS = ("baseline", "control", "toolkit")


def compare(root):
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text())
    variants = {}
    task_names = sorted(manifest["prompts"])
    for variant in VARIANTS:
        rows = []
        for task in task_names:
            path = root / task / variant
            record = json.loads((path / "result.json").read_text())
            trace = trace_summary(path / "trace.jsonl")
            heldout = None
            if record.get("heldout") and record["heldout"].get("output"):
                try:
                    heldout = json.loads(record["heldout"]["output"])
                except json.JSONDecodeError:
                    heldout = {"parse_error": True}
            rows.append({"task": task, "input_tokens": (record.get("usage") or {}).get("input_tokens"),
                         "output_tokens": (record.get("usage") or {}).get("output_tokens"),
                         "duration_seconds": record["duration_seconds"],
                         "passed": record["exit_code"] == 0 and record["verify_exit_code"] == 0,
                         "heldout": heldout,
                         "commands": trace["command_executions"],
                         "observed_read_calls": trace["read_command_executions"],
                         "observed_unique_paths": trace["unique_read_paths"]})
        variants[variant] = {
            "task_count": len(rows), "primary_passed": sum(row["passed"] for row in rows),
            "input_tokens": sum(row["input_tokens"] or 0 for row in rows),
            "output_tokens": sum(row["output_tokens"] or 0 for row in rows),
            "duration_seconds": round(sum(row["duration_seconds"] for row in rows), 2),
            "commands": sum(row["commands"] for row in rows),
            "observed_read_calls": sum(row["observed_read_calls"] for row in rows),
            "observed_unique_paths_sum": sum(row["observed_unique_paths"] for row in rows),
            "rows": rows,
        }
    base = variants["baseline"]["input_tokens"]
    return {"scope": "matched tasks/model/settings in one three-phase run",
            "source": str(root), "model": manifest["model"],
            "limitations": "Read paths cover only observable cat/sed shell commands; automatic instructions and other tools are not counted. Duration is service-sensitive. Semantic quality needs review.",
            "input_change_vs_baseline_percent": {
                variant: round((variants[variant]["input_tokens"] / base - 1) * 100, 2) if base else None
                for variant in ("control", "toolkit")},
            "variants": variants}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    args = parser.parse_args()
    print(json.dumps(compare(args.run), indent=2))


if __name__ == "__main__":
    main()
