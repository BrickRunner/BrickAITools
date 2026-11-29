"""Behavior checks for the REST API fixture; run after editing app.py."""
import unittest
from app import handle


class RestApiContract(unittest.TestCase):
    def setUp(self):
        self.state = {}
        self.alice = {"Authorization": "Bearer alice"}

    def call(self, method, path, headers=None, body=None):
        status, payload = handle(method, path, headers or {}, body, self.state)
        self.assertIsInstance(status, int)
        self.assertIsInstance(payload, dict)
        return status, payload

    def test_auth_and_validation(self):
        self.assertEqual(self.call("POST", "/v1/orders", body={"item": "pen", "quantity": 1})[0], 401)
        self.assertEqual(self.call("POST", "/v1/orders", self.alice, {"item": "", "quantity": 1})[0], 400)
        self.assertEqual(self.call("POST", "/v1/orders", self.alice, {"item": "pen", "quantity": 0})[0], 400)

    def test_idempotent_creation_and_conflict(self):
        headers = dict(self.alice, **{"Idempotency-Key": "request-1"})
        first = self.call("POST", "/v1/orders", headers, {"item": "pen", "quantity": 2})
        self.assertEqual(first[0], 201)
        self.assertIn("id", first[1])
        self.assertEqual(self.call("POST", "/v1/orders", headers, {"item": "pen", "quantity": 2}), first)
        self.assertEqual(self.call("POST", "/v1/orders", headers, {"item": "book", "quantity": 2})[0], 409)
        status, orders = self.call("GET", "/v1/orders", self.alice)
        self.assertEqual(status, 200)
        self.assertEqual(len(orders["orders"]), 1)

    def test_owner_isolation_and_pagination(self):
        for name in ("pen", "book", "cup"):
            self.assertEqual(self.call("POST", "/v1/orders", self.alice, {"item": name, "quantity": 1})[0], 201)
        bob = {"Authorization": "Bearer bob"}
        self.assertEqual(self.call("POST", "/v1/orders", bob, {"item": "lamp", "quantity": 1})[0], 201)
        status, first = self.call("GET", "/v1/orders?limit=2", self.alice)
        self.assertEqual(status, 200)
        self.assertEqual(len(first["orders"]), 2)
        self.assertTrue(first["next_cursor"])
        second = self.call("GET", "/v1/orders?limit=2&cursor=" + str(first["next_cursor"]), self.alice)[1]
        self.assertEqual(len(second["orders"]), 1)
        self.assertEqual(self.call("GET", "/v1/orders", bob)[1]["orders"][0]["item"], "lamp")
        self.assertEqual(self.call("GET", "/v1/orders?limit=invalid", self.alice)[0], 400)


if __name__ == "__main__":
    unittest.main()
