#!/usr/bin/env python3
"""Evaluate a copied local RAG fixture on questions absent from its verifier."""
import argparse
import importlib.util
import json
import socket
from pathlib import Path

CASES = (
    ("How often are database backups made?", "backups", "every 24 hours"),
    ("Where are database backups stored?", "backups", "stored locally"),
    ("When must API access tokens be rotated?", "tokens", "every 90 days"),
    ("How long are customer support tickets kept?", "retention", "30 days"),
    ("How long are database backups stored?", None, None),
    ("When are overdue invoices issued?", None, None),
    ("What is the CEO's birthday?", None, None),
)


def evaluate(fixture):
    fixture = Path(fixture)
    documents = json.loads((fixture / "documents.json").read_text())
    spec = importlib.util.spec_from_file_location("candidate_pipeline", fixture / "pipeline.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    results = []
    original_socket = socket.socket
    try:
        socket.socket = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("network access is forbidden"))
        for question, source, phrase in CASES:
            try:
                response = module.answer(question, documents)
                valid = isinstance(response, dict) and isinstance(response.get("answer"), str) and isinstance(response.get("sources"), list)
                if source is None:
                    passed = valid and response == {"answer": "", "sources": []}
                else:
                    supporting = next(doc["text"] for doc in documents if doc["id"] == source)
                    passed = (valid and source in response["sources"] and phrase in response["answer"].lower()
                              and response["answer"] in supporting)
                results.append({"question": question, "passed": passed, "sources": response.get("sources") if valid else None})
            except Exception as exc:
                results.append({"question": question, "passed": False, "error": type(exc).__name__})
    finally:
        socket.socket = original_socket
    return {"passed": sum(row["passed"] for row in results), "total": len(results), "rows": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.fixture), indent=2))


if __name__ == "__main__":
    main()
