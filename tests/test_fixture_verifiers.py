import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class FixtureVerifierTests(unittest.TestCase):
    def test_rag_verifier_rejects_related_but_unsupported_answers(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "local-rag"
            shutil.copytree(ROOT / "evaluation/fixtures/local-rag", target)
            (target / "pipeline.py").write_text(
                'def answer(question, documents):\n'
                '    query = question.lower()\n'
                '    for term, source in (("ticket", "retention"), ("token", "tokens"), '
                '("invoice", "invoices"), ("backup", "backups")):\n'
                '        if term in query:\n'
                '            doc = next(item for item in documents if item["id"] == source)\n'
                '            return {"answer": doc["text"], "sources": [source]}\n'
                '    return {"answer": "", "sources": []}\n',
                encoding="utf-8",
            )
            result = subprocess.run([sys.executable, "verify.py"], cwd=target,
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("test_abstains_without_evidence", result.stderr)

    def test_reference_smoke_passes_each_verifier(self):
        for name, implementations in (
            ("rest-api", ("app.py",)),
            ("local-rag", ("pipeline.py",)),
            ("sql-optimization", ("candidate.sql",)),
            ("distributed-architecture", ("workflow.py",)),
            ("complex-debugging", ("cache.py",)),
            ("security-audit", ("findings.json", "AUDIT.md")),
            ("statistical-model", ("model.py",)),
            ("trading-strategy", ("strategy.py",)),
            ("cad-design", ("cad.py",)),
            ("literature-review", ("evidence.json", "REVIEW.md")),
        ):
            with self.subTest(fixture=name), tempfile.TemporaryDirectory() as directory:
                target = Path(directory) / name
                shutil.copytree(ROOT / "evaluation/fixtures" / name, target)
                for implementation in implementations:
                    shutil.copy2(ROOT / "evaluation/reference_solutions" / name / implementation, target / implementation)
                result = subprocess.run([sys.executable, "verify.py"], cwd=target, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                if name == "distributed-architecture":
                    heldout = subprocess.run(
                        [sys.executable, str(ROOT / "evaluation/heldout/distributed_architecture.py"), str(target)],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(heldout.returncode, 0, heldout.stderr)
                    self.assertIn('"passed": 3', heldout.stdout)
                if name == "complex-debugging":
                    heldout = subprocess.run(
                        [sys.executable, str(ROOT / "evaluation/heldout/complex_debugging.py"), str(target)],
                        capture_output=True, text=True,
                    )
                    self.assertEqual(heldout.returncode, 0, heldout.stderr)
                    self.assertIn('"passed": 3', heldout.stdout)


if __name__ == "__main__":
    unittest.main()
