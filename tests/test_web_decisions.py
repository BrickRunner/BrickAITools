import json
import unittest
from pathlib import Path

from evaluation.score_web_decisions import score

ROOT = Path(__file__).resolve().parents[1]


class WebDecisionTests(unittest.TestCase):
    def test_predeclared_decisions(self):
        cases = json.loads((ROOT / 'evaluation/web_decision_cases.json').read_text())['cases']
        result = score(cases)
        self.assertEqual(result['count'], 7)
        self.assertEqual(result['decision_correct'], 7)
        self.assertEqual(result['source_correct'], 7)


if __name__ == '__main__':
    unittest.main()
