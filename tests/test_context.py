import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "core/context.py"


class ContextTests(unittest.TestCase):
    def test_reads_one_registered_resource_for_task_file(self):
        task = ROOT / "evaluation/fixtures/security-audit/README.md"
        result = subprocess.run([sys.executable, str(SCRIPT), "--file", str(task)],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Selected: security-review (skill; reviewed)", result.stdout)
        self.assertIn("# Security review", result.stdout)
        self.assertNotIn("# Local RAG pipeline", result.stdout)
        combined = subprocess.run([sys.executable, str(SCRIPT), "--task",
                                   "Audit third-party configuration", "--file", str(task)],
                                  capture_output=True, text=True)
        self.assertEqual(combined.returncode, 0, combined.stderr)
        self.assertIn("Selected: security-review", combined.stdout)

    def test_exact_override_and_missing_match(self):
        exact = subprocess.run([sys.executable, str(SCRIPT), "--id", "local-rag-pipeline"],
                               capture_output=True, text=True)
        self.assertEqual(exact.returncode, 0, exact.stderr)
        self.assertIn("Selected: local-rag-pipeline", exact.stdout)
        missing = subprocess.run([sys.executable, str(SCRIPT), "--task", "xyzzyquux"],
                                 capture_output=True, text=True)
        self.assertEqual(missing.returncode, 0, missing.stderr)
        self.assertIn("No matching local resource", missing.stdout)

    def test_catalog_only_design_reference_is_not_selected_implicitly(self):
        selected = subprocess.run([sys.executable, str(SCRIPT), "--task",
                                   "Make an animated hero from Hero Guide"],
                                  capture_output=True, text=True)
        self.assertEqual(selected.returncode, 0, selected.stderr)
        self.assertIn("Selected: interface-design", selected.stdout)
        explicit = subprocess.run([sys.executable, str(SCRIPT), "--id", "hero-guide"],
                                  capture_output=True, text=True)
        self.assertEqual(explicit.returncode, 0, explicit.stderr)
        self.assertIn("Selected: hero-guide", explicit.stdout)

    def test_default_entry_abstains_on_unrelated_and_ambiguous_tasks(self):
        for task in ("Write a sonnet about a database", "help with model validation"):
            with self.subTest(task=task):
                result = subprocess.run([sys.executable, str(SCRIPT), "--task", task],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("No matching local resource", result.stdout)

    def test_default_entry_preserves_multi_resource_selection(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--task",
                                 "Implement REST API with authorization and security review"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Selected: rest-api-implementation", result.stdout)
        self.assertIn("Other possible matches: security-review", result.stdout)


if __name__ == "__main__":
    unittest.main()
