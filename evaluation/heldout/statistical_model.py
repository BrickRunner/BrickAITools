#!/usr/bin/env python3
"""Measure paired-quality evidence for a copied synthetic churn fixture."""
import argparse
import csv
import importlib.util
import json
import math
from pathlib import Path


def evaluate(fixture):
    fixture = Path(fixture)
    with (fixture / "customers.csv").open(newline="") as source:
        rows = list(csv.DictReader(source))
    train = [dict(row) for row in rows if row["month"] <= "2025-06"]
    test = [dict(row) for row in rows if row["month"] > "2025-06"]
    redacted = [{key: value for key, value in row.items() if key != "churn"} for row in test]
    spec = importlib.util.spec_from_file_location("candidate_model", fixture / "model.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    predictions = module.predict_churn(train, redacted)
    if (len(predictions) != len(test) or
            any(isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or not 0 <= value <= 1 for value in predictions)):
        raise ValueError("predict_churn must return one finite probability per held-out row")
    labels = [int(row["churn"]) for row in test]
    prevalence = sum(int(row["churn"]) for row in train) / len(train)
    brier = sum((value - label) ** 2 for value, label in zip(predictions, labels)) / len(test)
    baseline = sum((prevalence - label) ** 2 for label in labels) / len(test)
    return {"heldout_brier": brier, "prevalence_brier": baseline,
            "beats_prevalence": brier < baseline, "train_rows": len(train),
            "heldout_rows": len(test)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.fixture), indent=2))


if __name__ == "__main__":
    main()
