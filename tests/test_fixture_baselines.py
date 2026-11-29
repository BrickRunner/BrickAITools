import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FixtureBaselineTests(unittest.TestCase):
    def test_starters_fail_for_intentional_missing_implementation(self):
        expected = {
            "rest-api": "NotImplementedError",
            "local-rag": "NotImplementedError",
            "sql-optimization": "candidate.sql is not implemented",
            "distributed-architecture": "NotImplementedError",
            "complex-debugging": "AssertionError: 'old' != 'new'",
            "security-audit": "FileNotFoundError",
            "statistical-model": "NotImplementedError",
            "trading-strategy": "NotImplementedError",
            "cad-design": "NotImplementedError",
            "literature-review": "FileNotFoundError",
        }
        for name, marker in expected.items():
            with self.subTest(fixture=name):
                result = subprocess.run(
                    [sys.executable, "verify.py"],
                    cwd=ROOT / "evaluation/fixtures" / name,
                    capture_output=True, text=True,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(marker, result.stderr)


if __name__ == "__main__":
    unittest.main()
