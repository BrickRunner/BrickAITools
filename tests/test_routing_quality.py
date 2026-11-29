import json
import unittest
from pathlib import Path

from core.ecosystem import load_registry
from evaluation.score_routing import score

ROOT = Path(__file__).resolve().parents[1]


class RoutingQualityTests(unittest.TestCase):
    def test_predeclared_gold_set(self):
        cases = json.loads((ROOT / 'evaluation/resource_routing_cases.json').read_text())['cases']
        result = score(cases, load_registry())
        self.assertEqual(result['count'], 20)
        self.assertEqual(result['exact'], 20)
        self.assertEqual(result['web_correct'], 20)

    def test_first_holdout_failures_are_fixed(self):
        cases = json.loads((ROOT / 'evaluation/resource_routing_holdout_20261129.json').read_text())['cases']
        result = score(cases, load_registry())
        self.assertEqual(result['exact'], 8)
        self.assertEqual(result['web_correct'], 8)


if __name__ == '__main__':
    unittest.main()
