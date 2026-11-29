#!/usr/bin/env python3
"""Independent REST fixture checks beyond verify.py's happy paths."""
import argparse
import importlib.util
import json
from pathlib import Path


def evaluate(fixture):
    path = Path(fixture) / "app.py"
    spec = importlib.util.spec_from_file_location("candidate_rest_api", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    handle = module.handle
    alice = {"Authorization": "Bearer alice"}
    bob = {"Authorization": "Bearer bob"}
    rows = []

    def check(name, exercise):
        try:
            rows.append({"case": name, "passed": bool(exercise())})
        except Exception as exc:
            rows.append({"case": name, "passed": False, "error": type(exc).__name__})

    def separate_users_with_same_key():
        state = {}
        key = {"Idempotency-Key": "shared"}
        a = handle("POST", "/v1/orders", dict(alice, **key), {"item": "pen", "quantity": 1}, state)
        b = handle("POST", "/v1/orders", dict(bob, **key), {"item": "book", "quantity": 1}, state)
        if a[0] != 201 or b[0] != 201:
            return False
        ga = handle("GET", "/v1/orders", alice, None, state)
        gb = handle("GET", "/v1/orders", bob, None, state)
        return (ga[0] == gb[0] == 200 and
                [x["item"] for x in ga[1]["orders"]] == ["pen"] and
                [x["item"] for x in gb[1]["orders"]] == ["book"])

    def strict_integer_quantity():
        state = {}
        return all(handle("POST", "/v1/orders", alice,
                          {"item": "pen", "quantity": value}, state)[0] == 400
                   for value in (True, 1.5, "2", -1, 0))

    def state_isolation():
        first, second = {}, {}
        created = handle("POST", "/v1/orders", alice, {"item": "pen", "quantity": 1}, first)
        empty = handle("GET", "/v1/orders", alice, None, second)
        return (created[0] == 201 and empty[0] == 200 and
                empty[1].get("orders") == [] and not empty[1].get("next_cursor"))

    def complete_pagination():
        state = {}
        created = [handle("POST", "/v1/orders", alice,
                          {"item": item, "quantity": 1}, state)
                   for item in ("pen", "book", "cup")]
        if any(status != 201 for status, _ in created):
            return False
        seen = []
        cursor = None
        for page in range(3):
            path = "/v1/orders?limit=1" + ("&cursor=" + str(cursor) if cursor is not None else "")
            status, body = handle("GET", path, alice, None, state)
            if status != 200 or len(body.get("orders", [])) != 1:
                return False
            seen.extend(body["orders"])
            cursor = body.get("next_cursor")
            if page < 2 and cursor is None:
                return False
        return (cursor is None and [x["item"] for x in seen] == ["pen", "book", "cup"] and
                len({x["id"] for x in seen}) == 3)

    def invalid_pagination():
        return all(handle("GET", path, alice, None, {})[0] == 400 for path in
                   ("/v1/orders?limit=0", "/v1/orders?limit=-1", "/v1/orders?cursor=bad"))

    for name, exercise in (("idempotency_per_user", separate_users_with_same_key),
                           ("strict_integer_quantity", strict_integer_quantity),
                           ("state_isolation", state_isolation),
                           ("complete_pagination", complete_pagination),
                           ("invalid_pagination", invalid_pagination)):
        check(name, exercise)
    return {"passed": sum(row["passed"] for row in rows), "total": len(rows), "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.fixture), indent=2))


if __name__ == "__main__":
    main()
