"""Fixture-only reference for verifier smoke tests."""
from urllib.parse import parse_qs, urlparse


def handle(method, path, headers, body, state):
    token = headers.get("Authorization", "")
    if not token.startswith("Bearer ") or not token[7:].strip():
        return 401, {"error": "unauthorized"}
    user = token[7:].strip()
    parsed = urlparse(path)
    if parsed.path != "/v1/orders":
        return 404, {"error": "not found"}
    orders = state.setdefault("orders", [])
    if method == "POST":
        if not isinstance(body, dict) or not isinstance(body.get("item"), str) or not body["item"].strip() or type(body.get("quantity")) is not int or body["quantity"] <= 0:
            return 400, {"error": "invalid order"}
        key = headers.get("Idempotency-Key")
        saved = state.setdefault("keys", {})
        identity = (user, key)
        if key and identity in saved:
            old_body, response = saved[identity]
            return response if old_body == body else (409, {"error": "conflict"})
        order = {"id": len(orders) + 1, "item": body["item"], "quantity": body["quantity"], "owner": user}
        orders.append(order)
        response = (201, {"id": order["id"], "item": order["item"], "quantity": order["quantity"]})
        if key:
            saved[identity] = (body.copy(), response)
        return response
    if method == "GET":
        query = parse_qs(parsed.query)
        try:
            limit = int(query.get("limit", [20])[0])
            cursor = int(query.get("cursor", [0])[0])
            if limit < 1 or cursor < 0:
                raise ValueError()
        except ValueError:
            return 400, {"error": "invalid pagination"}
        visible = [order for order in orders if order["owner"] == user and order["id"] > cursor]
        page = visible[:limit]
        return 200, {"orders": [{key: value for key, value in order.items() if key != "owner"} for order in page], "next_cursor": page[-1]["id"] if len(visible) > limit else None}
    return 405, {"error": "method not allowed"}
