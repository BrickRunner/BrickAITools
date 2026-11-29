#!/usr/bin/env python3
"""Compare real provider token logs for matched baseline/toolkit task runs."""
import argparse
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MATCH_FIELDS = ("agent", "agent_version", "provider", "model", "settings", "task_version", "commit", "usage_source")
MEASURES = ("input_tokens", "output_tokens", "duration_seconds")


def comparable_metrics(task_id, base, kit):
    """Compare optional paired numeric quality measures with explicit direction."""
    left = base.get("quality_metrics", {})
    right = kit.get("quality_metrics", {})
    if not isinstance(left, dict) or not isinstance(right, dict) or set(left) != set(right):
        raise ValueError(f"{task_id}: quality_metrics must match across variants")
    rows = []
    for name in sorted(left):
        if not isinstance(name, str) or not name:
            raise ValueError(f"{task_id}: invalid quality metric name")
        a, b = left[name], right[name]
        for item in (a, b):
            if not isinstance(item, dict) or set(item) != {"value", "better", "tolerance"}:
                raise ValueError(f"{task_id}/{name}: quality metric needs value, better, tolerance")
            if (isinstance(item["value"], bool) or not isinstance(item["value"], (int, float))
                    or not math.isfinite(item["value"])):
                raise ValueError(f"{task_id}/{name}: quality metric value must be finite")
            if (isinstance(item["tolerance"], bool) or not isinstance(item["tolerance"], (int, float))
                    or not math.isfinite(item["tolerance"]) or item["tolerance"] < 0):
                raise ValueError(f"{task_id}/{name}: quality metric tolerance must be nonnegative")
            if not isinstance(item["better"], str) or item["better"] not in {"lower", "higher"}:
                raise ValueError(f"{task_id}/{name}: better must be lower or higher")
        if (a["better"], a["tolerance"]) != (b["better"], b["tolerance"]):
            raise ValueError(f"{task_id}/{name}: quality metric definitions must match")
        regression = (b["value"] > a["value"] + a["tolerance"] if a["better"] == "lower"
                      else b["value"] < a["value"] - a["tolerance"])
        rows.append({"id": name, "baseline": a["value"], "toolkit": b["value"],
                     "better": a["better"], "tolerance": a["tolerance"],
                     "regression": regression})
    return rows


def evaluate(tasks, runs):
    expected = {task["id"]: task for task in tasks}
    indexed = {}
    for run in runs:
        if not isinstance(run, dict):
            raise ValueError("each run must be an object")
        task = run.get("task_id")
        variant = run.get("variant")
        if task not in expected or variant not in {"baseline", "toolkit"}:
            raise ValueError(f"unknown task or variant: {task}/{variant}")
        key = (task, variant)
        if key in indexed:
            raise ValueError(f"duplicate run: {task}/{variant}")
        for field in MATCH_FIELDS:
            if not isinstance(run.get(field), str) or not run[field]:
                raise ValueError(f"{task}/{variant}: missing {field}")
        for field in MEASURES:
            value = run.get(field)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
                raise ValueError(f"{task}/{variant}: invalid {field}")
        rubric = expected[task].get("scoring_rubric", [])
        score_map = run.get("rubric_scores")
        criterion_ids = {item["id"] for item in rubric}
        if not isinstance(score_map, dict) or set(score_map) != criterion_ids or not all(isinstance(value, bool) for value in score_map.values()):
            raise ValueError(f"{task}/{variant}: rubric_scores must contain one boolean per criterion")
        if not isinstance(run.get("quality_evidence"), str) or not run["quality_evidence"]:
            raise ValueError(f"{task}/{variant}: quality_evidence is required")
        indexed[key] = run
    rows = []
    for task in tasks:
        task_id = task["id"]
        try:
            base = indexed[(task_id, "baseline")]
            kit = indexed[(task_id, "toolkit")]
        except KeyError:
            raise ValueError(f"missing matched pair for {task_id}") from None
        mismatched = [field for field in MATCH_FIELDS if base[field] != kit[field]]
        if mismatched:
            raise ValueError(f"{task_id}: mismatched configuration: {', '.join(mismatched)}")
        if base["input_tokens"] == 0:
            raise ValueError(f"{task_id}: baseline input token count is zero")
        saving = 100 * (base["input_tokens"] - kit["input_tokens"]) / base["input_tokens"]
        rubric = task["scoring_rubric"]
        base_score = sum(item["points"] for item in rubric if base["rubric_scores"][item["id"]])
        kit_score = sum(item["points"] for item in rubric if kit["rubric_scores"][item["id"]])
        base_pass = base_score >= task["passing_score"]
        kit_pass = kit_score >= task["passing_score"]
        metric_rows = comparable_metrics(task_id, base, kit)
        rows.append({
            "task_id": task_id,
            "baseline_input_tokens": base["input_tokens"],
            "toolkit_input_tokens": kit["input_tokens"],
            "input_reduction_percent": round(saving, 2),
            "baseline_output_tokens": base["output_tokens"],
            "toolkit_output_tokens": kit["output_tokens"],
            "baseline_quality_score": base_score,
            "toolkit_quality_score": kit_score,
            "passing_score": task["passing_score"],
            "baseline_quality_pass": base_pass,
            "toolkit_quality_pass": kit_pass,
            "quality_regression": kit_score < base_score or (base_pass and not kit_pass) or any(m["regression"] for m in metric_rows),
            "quality_metrics": metric_rows,
            "baseline_quality_evidence": base["quality_evidence"],
            "toolkit_quality_evidence": kit["quality_evidence"],
            "baseline_duration_seconds": base["duration_seconds"],
            "toolkit_duration_seconds": kit["duration_seconds"],
        })
    base_total = sum(row["baseline_input_tokens"] for row in rows)
    kit_total = sum(row["toolkit_input_tokens"] for row in rows)
    return {
        "method": "Matched provider-reported usage; quality scores use recorded rubric booleans and optional paired numeric measures with evidence references.",
        "task_count": len(rows),
        "input_reduction_percent": round(100 * (base_total - kit_total) / base_total, 2),
        "quality_regressions": sum(row["quality_regression"] for row in rows),
        "meets_30_percent_target": kit_total <= base_total * 0.70 and all(row["toolkit_quality_pass"] for row in rows) and not any(row["quality_regression"] for row in rows),
        "rows": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, help="JSON file with a runs array; see docs/EVALUATION.md")
    parser.add_argument("--task", action="append", help="evaluate one task ID; repeat to select several")
    args = parser.parse_args()
    all_tasks = json.loads((ROOT / "evaluation/tasks.json").read_text())["tasks"]
    if args.task:
        unknown = set(args.task) - {task["id"] for task in all_tasks}
        if unknown:
            parser.error(f"unknown task IDs: {', '.join(sorted(unknown))}")
        tasks = [task for task in all_tasks if task["id"] in set(args.task)]
    else:
        tasks = all_tasks
    try:
        data = json.loads(args.runs.read_text())
        if not isinstance(data, dict) or not isinstance(data.get("runs"), list):
            raise ValueError("input must be an object with a runs array")
        result = evaluate(tasks, data["runs"])
        result["defined_task_count"] = len(all_tasks)
        result["complete_suite"] = len(tasks) == len(all_tasks)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    json.dump(result, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
