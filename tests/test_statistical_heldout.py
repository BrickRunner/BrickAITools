import shutil
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = spec_from_file_location("statistical_heldout", ROOT / "evaluation/heldout/statistical_model.py")
heldout = module_from_spec(spec)
spec.loader.exec_module(heldout)


class StatisticalHeldoutTests(unittest.TestCase):
    def test_reference_solution_beats_prevalence(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            shutil.copy2(ROOT / "evaluation/fixtures/statistical-model/customers.csv", fixture / "customers.csv")
            shutil.copy2(ROOT / "evaluation/reference_solutions/statistical-model/model.py", fixture / "model.py")
            result = heldout.evaluate(fixture)
            self.assertEqual((result["train_rows"], result["heldout_rows"]), (90, 30))
            self.assertTrue(result["beats_prevalence"])

    def test_constant_predictor_does_not_beat_itself(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = Path(directory)
            shutil.copy2(ROOT / "evaluation/fixtures/statistical-model/customers.csv", fixture / "customers.csv")
            (fixture / "model.py").write_text(
                "def predict_churn(train, test):\n"
                "    prevalence = sum(int(row['churn']) for row in train) / len(train)\n"
                "    return [prevalence] * len(test)\n")
            result = heldout.evaluate(fixture)
            self.assertAlmostEqual(result["heldout_brier"], result["prevalence_brier"])
            self.assertFalse(result["beats_prevalence"])


if __name__ == "__main__":
    unittest.main()
