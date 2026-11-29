import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("paired_benchmark", ROOT / "evaluation/paired_benchmark.py")
benchmark = module_from_spec(spec)
spec.loader.exec_module(benchmark)


def pair(quality=True):
    common = {"task_id": "sample", "agent": "fixture", "agent_version": "1", "provider": "fixture", "model": "fixture-model", "settings": "fixed", "task_version": "1", "commit": "fixture", "usage_source": "fixture-log", "quality_evidence": "fixture-check", "output_tokens": 50, "duration_seconds": 1.0}
    return [dict(common, variant="baseline", input_tokens=100, rubric_scores={"c1": True}), dict(common, variant="toolkit", input_tokens=60, rubric_scores={"c1": quality})]


TASKS = [{"id": "sample", "scoring_rubric": [{"id": "c1", "points": 1}], "passing_score": 1}]


class PairedBenchmarkTests(unittest.TestCase):
    def test_matched_pair(self):
        result = benchmark.evaluate(TASKS, pair())
        self.assertEqual(result["input_reduction_percent"], 40.0)
        self.assertTrue(result["meets_30_percent_target"])

    def test_quality_regression_fails_target(self):
        result = benchmark.evaluate(TASKS, pair(False))
        self.assertEqual(result["quality_regressions"], 1)
        self.assertFalse(result["meets_30_percent_target"])

    def test_mismatched_model_rejected(self):
        runs = pair()
        runs[1]["model"] = "different"
        with self.assertRaisesRegex(ValueError, "mismatched configuration"):
            benchmark.evaluate(TASKS, runs)

    def test_missing_pair_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing matched pair"):
            benchmark.evaluate(TASKS, pair()[:1])

    def test_missing_rubric_score_rejected(self):
        runs = pair()
        runs[1]["rubric_scores"] = {}
        with self.assertRaisesRegex(ValueError, "rubric_scores"):
            benchmark.evaluate(TASKS, runs)

    def test_numeric_quality_regression_fails_target_despite_passing_rubric(self):
        runs = pair()
        runs[0]["quality_metrics"] = {"brier": {"value": 0.12, "better": "lower", "tolerance": 0}}
        runs[1]["quality_metrics"] = {"brier": {"value": 0.17, "better": "lower", "tolerance": 0}}
        result = benchmark.evaluate(TASKS, runs)
        self.assertEqual(result["quality_regressions"], 1)
        self.assertTrue(result["rows"][0]["toolkit_quality_pass"])
        self.assertFalse(result["meets_30_percent_target"])

    def test_numeric_quality_tolerance_and_direction(self):
        runs = pair()
        runs[0]["quality_metrics"] = {"recall": {"value": 0.8, "better": "higher", "tolerance": 0.02}}
        runs[1]["quality_metrics"] = {"recall": {"value": 0.79, "better": "higher", "tolerance": 0.02}}
        self.assertEqual(benchmark.evaluate(TASKS, runs)["quality_regressions"], 0)

    def test_mismatched_numeric_quality_measure_rejected(self):
        runs = pair()
        runs[0]["quality_metrics"] = {"brier": {"value": 0.12, "better": "lower", "tolerance": 0}}
        with self.assertRaisesRegex(ValueError, "quality_metrics must match"):
            benchmark.evaluate(TASKS, runs)

    def test_invalid_numeric_quality_direction_rejected(self):
        runs = pair()
        metric = {"value": 0.12, "better": [], "tolerance": 0}
        runs[0]["quality_metrics"] = {"brier": metric}
        runs[1]["quality_metrics"] = {"brier": metric}
        with self.assertRaisesRegex(ValueError, "better must be"):
            benchmark.evaluate(TASKS, runs)


if __name__ == "__main__":
    unittest.main()
