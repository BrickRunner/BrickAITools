#!/usr/bin/env python3
"""Check order-event behaviors not present in the fixture verifier."""
import argparse
import importlib.util
import json
from pathlib import Path


def evaluate(fixture):
    spec = importlib.util.spec_from_file_location("candidate_workflow", Path(fixture) / "workflow.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    results = []

    def case(name, test):
        try:
            test()
            results.append({"case": name, "passed": True})
        except Exception as exc:
            results.append({"case": name, "passed": False, "error": f"{type(exc).__name__}: {exc}"})

    def assert_equal(actual, expected):
        if actual != expected:
            raise AssertionError(f"expected {expected!r}, got {actual!r}")

    def independent_orders():
        state = {}
        a = {"event_id": "a", "order_id": "A", "kind": "order_submitted"}
        b = {"event_id": "b", "order_id": "B", "kind": "order_submitted"}
        calls = []
        def handler(event):
            calls.append(event["event_id"])
            if event["event_id"] == "a":
                raise RuntimeError("A unavailable")
        assert_equal(module.consume(a, state, handler)["status"], "retry")
        assert_equal(module.consume(b, state, handler)["status"], "applied")
        assert_equal(state["orders"], {"B": "accepted"})
        assert_equal(calls, ["a", "b"])
    case("independent-orders", independent_orders)

    def out_of_order_recovers():
        state = {}
        payment = {"event_id": "p", "order_id": "A", "kind": "payment_captured"}
        submit = {"event_id": "s", "order_id": "A", "kind": "order_submitted"}
        calls = []
        def handler(event): calls.append(event["event_id"])
        assert_equal(module.consume(payment, state, handler)["status"], "retry")
        assert_equal(calls, [])
        assert_equal(module.consume(submit, state, handler)["status"], "applied")
        assert_equal(module.consume(payment, state, handler)["status"], "applied")
        assert_equal(state["orders"]["A"], "paid")
        assert_equal(calls, ["s", "p"])
    case("out-of-order-recovery", out_of_order_recovers)

    def duplicate_payload_ignored():
        state = {}
        event = {"event_id": "x", "order_id": "A", "kind": "order_submitted"}
        calls = []
        def handler(item): calls.append(item["event_id"])
        assert_equal(module.consume(event, state, handler)["status"], "applied")
        changed = {"event_id": "x", "order_id": "B", "kind": "order_submitted"}
        assert_equal(module.consume(changed, state, handler)["status"], "duplicate")
        assert_equal(state["orders"], {"A": "accepted"})
        assert_equal(calls, ["x"])
    case("duplicate-id-with-changed-payload", duplicate_payload_ignored)

    return {"passed": sum(row["passed"] for row in results), "total": len(results), "rows": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.fixture), indent=2))


if __name__ == "__main__":
    main()
