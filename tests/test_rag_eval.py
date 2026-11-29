import json
import subprocess
import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / '.agents/skills/local-rag-pipeline/scripts/evaluate.py'
spec = spec_from_file_location('rag_eval', SCRIPT)
rag_eval = module_from_spec(spec)
spec.loader.exec_module(rag_eval)


class RagEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.cases = {
            'place': {'id': 'place', 'question': 'Where are backups kept?',
                      'expected_sources': ['backups'], 'required_text': 'stored locally'},
            'missing': {'id': 'missing', 'question': 'How long are backups kept?',
                        'abstain': True},
        }
        self.documents = {'backups': {'id': 'backups',
                                     'text': 'Backups are made daily and stored locally.'}}

    def test_accepts_supported_answer_and_abstention(self):
        predictions = {
            'place': {'id': 'place', 'answer': 'Backups are stored locally.',
                      'sources': ['backups']},
            'missing': {'id': 'missing', 'answer': '', 'sources': []},
        }
        result = rag_eval.evaluate(self.cases, predictions, self.documents)
        self.assertEqual((result['passed'], result['total']), (2, 2))
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            for name, data in (('cases', list(self.cases.values())),
                               ('predictions', list(predictions.values())),
                               ('documents', list(self.documents.values()))):
                (base / f'{name}.json').write_text(json.dumps(data))
            run = subprocess.run([sys.executable, str(SCRIPT), '--cases', str(base / 'cases.json'),
                                  '--predictions', str(base / 'predictions.json'),
                                  '--documents', str(base / 'documents.json')],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(run.stdout)['passed'], 2)

    def test_rejects_related_fact_and_wrong_citation(self):
        predictions = {
            'place': {'id': 'place', 'answer': 'Backups are stored locally.',
                      'sources': ['other']},
            'missing': {'id': 'missing', 'answer': 'Backups are made daily.',
                        'sources': ['backups']},
        }
        result = rag_eval.evaluate(self.cases, predictions, self.documents)
        self.assertEqual(result['passed'], 0)
        self.assertTrue(all(not row['passed'] for row in result['rows']))

    def test_rejects_missing_prediction_and_invalid_oracle(self):
        with self.assertRaisesRegex(ValueError, 'must not be empty'):
            rag_eval.evaluate({}, {})
        with self.assertRaisesRegex(ValueError, 'prediction IDs differ'):
            rag_eval.evaluate(self.cases, {}, self.documents)
        predictions = {key: {'id': key, 'answer': '', 'sources': []}
                       for key in self.cases}
        self.cases['place']['expected_sources'] = ['nonexistent']
        with self.assertRaisesRegex(ValueError, 'expected source missing'):
            rag_eval.evaluate(self.cases, predictions, self.documents)


if __name__ == '__main__':
    unittest.main()
