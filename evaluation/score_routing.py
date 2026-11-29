#!/usr/bin/env python3
"""Score an explicit routing gold set; does not load resource bodies."""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from core.ecosystem import load_registry, route_task


def score(cases, resources):
    rows = []
    for case in cases:
        result = route_task(case["query"], resources)
        found = result["selected"]
        expected = case["expected"]
        relevant = len(set(found) & set(expected))
        rows.append({"id": case["id"], "query": case["query"], "expected": expected,
                     "selected": found, "selection_reasons": result["selection_reasons"],
                     "status": result["status"],
                     "web_expected": case["web"], "web_routed": bool(result["source_ids"]),
                     "precision": round(relevant / len(found), 3) if found else 1.0 if not expected else 0.0,
                     "recall": round(relevant / len(expected), 3) if expected else 1.0 if not found else 0.0,
                     "exact": found == expected,
                     "web_correct": bool(result["source_ids"]) == case["web"]})
    return {"count": len(rows), "exact": sum(x["exact"] for x in rows),
            "web_correct": sum(x["web_correct"] for x in rows),
            "mean_precision": round(sum(x["precision"] for x in rows) / len(rows), 3),
            "mean_recall": round(sum(x["recall"] for x in rows) / len(rows), 3), "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=ROOT / "evaluation/resource_routing_cases.json")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    cases = json.loads(args.cases.read_text(encoding="utf-8"))["cases"]
    result = score(cases, load_registry())
    body = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(body, encoding="utf-8")
    else:
        print(body, end="")


if __name__ == "__main__":
    main()
