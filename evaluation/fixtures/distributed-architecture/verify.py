"""Behavior checks for an at-least-once order consumer."""
import unittest
from workflow import consume, replay_dead_letter


class WorkflowContract(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.submitted = {"event_id": "e-1", "order_id": "o-1", "kind": "order_submitted"}
        self.calls = []

    def handler(self, event):
        self.calls.append(event["event_id"])

    def test_success_and_duplicate(self):
        self.assertEqual(consume(self.submitted, self.state, self.handler)["status"], "applied")
        self.assertEqual(self.state["orders"]["o-1"], "accepted")
        self.assertEqual(consume(self.submitted, self.state, self.handler)["status"], "duplicate")
        self.assertEqual(self.calls, ["e-1"])
        payment = {"event_id": "e-2", "order_id": "o-1", "kind": "payment_captured"}
        self.assertEqual(consume(payment, self.state, self.handler)["status"], "applied")
        self.assertEqual(self.state["orders"]["o-1"], "paid")
        self.assertEqual(self.state["metrics"]["applied"], 2)
        self.assertEqual(self.state["metrics"]["duplicates"], 1)

    def test_retry_backoff_dead_letter_and_replay(self):
        def fails(event):
            self.calls.append(event["event_id"])
            raise RuntimeError("temporary failure")
        for delay in (1, 2):
            result = consume(self.submitted, self.state, fails)
            self.assertEqual(result, {"status": "retry", "delay_seconds": delay})
            self.assertNotIn("o-1", self.state.get("orders", {}))
        self.assertEqual(consume(self.submitted, self.state, fails)["status"], "dead_letter")
        self.assertEqual(self.state["dead_letters"], [self.submitted])
        self.assertEqual(consume(self.submitted, self.state, self.handler)["status"], "duplicate")
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(self.state["metrics"]["retries"], 2)
        self.assertEqual(self.state["metrics"]["dead_letters"], 1)
        self.assertEqual(replay_dead_letter("e-1", self.state, self.handler)["status"], "applied")
        self.assertEqual(self.state["dead_letters"], [])
        self.assertEqual(self.state["orders"]["o-1"], "accepted")
        with self.assertRaises(KeyError):
            replay_dead_letter("missing", self.state, self.handler)

    def test_out_of_order_payment(self):
        payment = {"event_id": "early", "order_id": "absent", "kind": "payment_captured"}
        self.assertEqual(consume(payment, self.state, self.handler), {"status": "retry", "delay_seconds": 1})
        self.assertEqual(self.calls, [])
        self.assertEqual(consume(payment, self.state, self.handler), {"status": "retry", "delay_seconds": 2})
        self.assertEqual(consume(payment, self.state, self.handler)["status"], "dead_letter")
        self.assertEqual(self.state.get("orders", {}), {})


if __name__ == "__main__":
    unittest.main()
