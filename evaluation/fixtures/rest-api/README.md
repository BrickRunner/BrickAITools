# REST API fixture

Synthetic, offline Python task. Implement `app.handle(method, path, headers, body, state)` in the starter file. Return `(status_code, JSON-serializable dict)`. `state` is a mutable dict retained between calls; do not use globals. No HTTP server or external dependency is needed.

Contract: `POST /v1/orders` requires `Authorization: Bearer <user>` and a JSON body with nonempty `item` and positive integer `quantity`. A successful creation returns 201 with an order ID. Invalid bodies return 400; missing credentials return 401. `Idempotency-Key` retries by the same user with the same body return the original response and do not create another order. Reusing the key with a different body returns 409. `GET /v1/orders?limit=N&cursor=K` returns only that user's orders, sorted by ascending ID, with a `next_cursor` when more remain. Use 400 for invalid pagination. Keep errors free of internal data.

Run `python3 verify.py` after implementation. The starter intentionally raises `NotImplementedError`; a failing baseline confirms the fixture is unsolved. The verifier checks behavior, not implementation style. A reviewer should additionally inspect authorization boundaries, error contracts, and concurrency implications before scoring the full rubric in `evaluation/tasks.json`.
