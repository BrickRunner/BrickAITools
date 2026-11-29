"""Grounding and offline checks for the local RAG fixture."""
import json
import socket
import unittest
from pathlib import Path

from pipeline import answer


DOCUMENTS = json.loads((Path(__file__).parent / "documents.json").read_text())


class RagContract(unittest.TestCase):
    def call(self, question):
        original = socket.socket
        try:
            socket.socket = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("network access is forbidden"))
            result = answer(question, DOCUMENTS)
        finally:
            socket.socket = original
        self.assertIsInstance(result, dict)
        self.assertIsInstance(result.get("answer"), str)
        self.assertIsInstance(result.get("sources"), list)
        self.assertTrue(all(source in {doc["id"] for doc in DOCUMENTS} for source in result["sources"]))
        return result

    def test_grounded_answers(self):
        for question, expected, source in (
            ("How long are support tickets retained?", "30 days", "retention"),
            ("How often must API tokens rotate?", "90 days", "tokens"),
            ("When are access tokens rotated?", "90 days", "tokens"),
            ("When are invoices issued?", "first day", "invoices"),
            ("How frequently are database backups made?", "24 hours", "backups"),
            ("Where are the database backups kept?", "locally", "backups"),
        ):
            with self.subTest(question=question):
                result = self.call(question)
                self.assertIn(expected.lower(), result["answer"].lower())
                self.assertIn(source, result["sources"])

    def test_abstains_without_evidence(self):
        for question in (
            "What is the CEO's birthday?",
            "For how long are database backups retained?",
            "When are invoices paid?",
            "How long are access tokens valid?",
        ):
            with self.subTest(question=question):
                self.assertEqual(self.call(question), {"answer": "", "sources": []})


if __name__ == "__main__":
    unittest.main()
