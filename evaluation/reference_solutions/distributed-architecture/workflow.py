"""Narrow in-memory reference used only to smoke-test the fixture verifier."""


def _parts(state):
    return (state.setdefault("orders", {}), state.setdefault("processed", set()),
            state.setdefault("attempts", {}), state.setdefault("dead_letters", []),
            state.setdefault("metrics", {key: 0 for key in ("applied", "duplicates", "retries", "dead_letters")}))


def consume(event, state, handler):
    orders, processed, attempts, dead_letters, metrics = _parts(state)
    eid, oid, kind = event["event_id"], event["order_id"], event["kind"]
    if eid in processed or any(item["event_id"] == eid for item in dead_letters):
        metrics["duplicates"] += 1
        return {"status": "duplicate"}
    attempt = attempts.get(eid, 0) + 1
    attempts[eid] = attempt
    try:
        if kind == "payment_captured" and oid not in orders:
            raise RuntimeError("order not yet known")
        handler(event)
    except RuntimeError:
        if attempt < 3:
            metrics["retries"] += 1
            return {"status": "retry", "delay_seconds": 2 ** (attempt - 1)}
        dead_letters.append(dict(event))
        metrics["dead_letters"] += 1
        return {"status": "dead_letter"}
    if kind == "order_submitted":
        orders[oid] = "accepted"
    elif kind == "payment_captured":
        orders[oid] = "paid"
    else:
        raise ValueError("unknown event kind")
    processed.add(eid)
    attempts.pop(eid, None)
    metrics["applied"] += 1
    return {"status": "applied"}


def replay_dead_letter(event_id, state, handler):
    _, _, attempts, dead_letters, _ = _parts(state)
    for index, event in enumerate(dead_letters):
        if event["event_id"] == event_id:
            dead_letters.pop(index)
            attempts.pop(event_id, None)
            return consume(event, state, handler)
    raise KeyError(event_id)
