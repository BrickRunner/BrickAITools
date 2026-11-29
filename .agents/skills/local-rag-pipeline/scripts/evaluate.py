#!/usr/bin/env python3
"""Score local QA predictions against a fixed, independently authored JSON case set.

Cases: [{"id": "q1", "question": "...", "expected_sources": ["doc-id"],
         "required_text": "supported phrase"},
        {"id": "q2", "question": "...", "abstain": true}]
Predictions: [{"id": "q1", "answer": "...", "sources": ["doc-id"]}, ...]
This checks explicit expectations, not semantic truth or process isolation.
"""
import argparse
import json
import sys
from pathlib import Path


def load_rows(path, label):
    rows = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(rows, list):
        raise ValueError(f"{label} must be a JSON array")
    indexed = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not row["id"]:
            raise ValueError(f"{label} rows require a nonempty string id")
        if row["id"] in indexed:
            raise ValueError(f"{label} contains duplicate id {row['id']}")
        indexed[row["id"]] = row
    return indexed


def evaluate(cases, predictions, documents=None):
    if not cases:
        raise ValueError("case set must not be empty")
    if set(cases) != set(predictions):
        missing = sorted(set(cases) - set(predictions))
        extra = sorted(set(predictions) - set(cases))
        raise ValueError(f"prediction IDs differ from cases; missing={missing}, extra={extra}")
    document_ids = set(documents) if documents is not None else None
    rows = []
    for case_id, case in cases.items():
        prediction = predictions[case_id]
        question = case.get("question")
        if not isinstance(question, str) or not question.strip():
            raise ValueError(f"{case_id}: question must be a nonempty string")
        abstain = case.get("abstain", False)
        if not isinstance(abstain, bool):
            raise ValueError(f"{case_id}: abstain must be boolean")
        expected = case.get("expected_sources", [])
        required = case.get("required_text", "")
        if (not isinstance(expected, list) or
                not all(isinstance(source, str) and source for source in expected) or
                len(expected) != len(set(expected)) or not isinstance(required, str)):
            raise ValueError(f"{case_id}: invalid expected sources or required text")
        if abstain and (expected or required):
            raise ValueError(f"{case_id}: abstention must not specify evidence")
        if not abstain and (not expected or not required.strip()):
            raise ValueError(f"{case_id}: answerable case needs sources and required text")
        if document_ids is not None and not set(expected) <= document_ids:
            raise ValueError(f"{case_id}: expected source missing from documents")
        answer = prediction.get("answer")
        sources = prediction.get("sources")
        if (not isinstance(answer, str) or not isinstance(sources, list) or
                not all(isinstance(source, str) and source for source in sources) or
                len(sources) != len(set(sources))):
            raise ValueError(f"{case_id}: prediction needs string answer and unique source IDs")
        if document_ids is not None and not set(sources) <= document_ids:
            passed = False
            reason = "unknown cited source"
        elif abstain:
            passed = answer == "" and sources == []
            reason = "unexpected answer" if not passed else ""
        else:
            passed = (bool(answer.strip()) and bool(sources) and
                      set(sources) <= set(expected) and
                      required.casefold() in answer.casefold())
            reason = "answer text or citation differs from expected evidence" if not passed else ""
        rows.append({"id": case_id, "question": question, "passed": passed,
                     "reason": reason, "sources": sources})
    return {"passed": sum(row["passed"] for row in rows), "total": len(rows),
            "rows": rows,
            "limits": "Checks fixed expected phrases and source IDs; human review must judge semantic grounding and source rights."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--documents", type=Path,
                        help="optional JSON list of local passages with id and text")
    args = parser.parse_args()
    try:
        cases = load_rows(args.cases, "cases")
        predictions = load_rows(args.predictions, "predictions")
        documents = load_rows(args.documents, "documents") if args.documents else None
        result = evaluate(cases, predictions, documents)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    sys.exit(result["passed"] != result["total"])


if __name__ == "__main__":
    main()
