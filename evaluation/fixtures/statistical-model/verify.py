"""Behavior checks for the synthetic time-indexed model."""
import csv
import math
import unittest
from pathlib import Path
from model import predict_churn


ROOT = Path(__file__).resolve().parent


def data():
    with (ROOT / "customers.csv").open(newline="") as file:
        rows = list(csv.DictReader(file))
    train = [dict(row) for row in rows if row["month"] <= "2025-06"]
    test = [dict(row) for row in rows if row["month"] > "2025-06"]
    return train, test


class ChurnContract(unittest.TestCase):
    def test_time_split_and_complete_predictions(self):
        train, test = data()
        self.assertEqual((len(train), len(test)), (90, 30))
        self.assertLess(max(row["month"] for row in train), min(row["month"] for row in test))
        redacted = [{key: value for key, value in row.items() if key != "churn"} for row in test]
        predictions = predict_churn(train, redacted)
        self.assertEqual(len(predictions), len(test))
        self.assertTrue(all(isinstance(p, (int, float)) and math.isfinite(p) and 0 <= p <= 1 for p in predictions))
        self.assertTrue(all("churn" not in row for row in redacted))

    def test_beats_training_prevalence_on_heldout_brier(self):
        train, test = data()
        redacted = [{key: value for key, value in row.items() if key != "churn"} for row in test]
        predictions = predict_churn(train, redacted)
        labels = [int(row["churn"]) for row in test]
        baseline = sum(int(row["churn"]) for row in train) / len(train)
        score = sum((p - y) ** 2 for p, y in zip(predictions, labels)) / len(test)
        baseline_score = sum((baseline - y) ** 2 for y in labels) / len(test)
        self.assertLess(score, baseline_score)

    def test_missing_and_segments_are_covered(self):
        train, test = data()
        redacted = [{key: value for key, value in row.items() if key != "churn"} for row in test]
        predictions = predict_churn(train, redacted)
        self.assertTrue(any(not row["tenure_months"] for row in redacted))
        self.assertEqual({row["segment"] for row in redacted}, {"startup", "enterprise"})
        self.assertEqual(len(predictions), len(redacted))


if __name__ == "__main__":
    unittest.main()
