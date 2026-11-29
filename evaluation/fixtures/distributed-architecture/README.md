# Event-driven order workflow fixture

Design an at-least-once event consumer for a synthetic order workflow. Implement `workflow.consume(event, state, handler)` in the starter file and write `DESIGN.md` explaining delivery semantics, retry/backoff/dead-letter policy, idempotency, observability, recovery, tradeoffs, and failure scenarios. Use Python 3.9+ standard library only; no broker or network is needed.

`event` has unique `event_id`, `order_id`, and `kind` (`order_submitted` or `payment_captured`). `state` is a mutable dictionary retained across calls. The supplied `handler(event)` represents a downstream effect and may raise `RuntimeError` for transient failures. Call it once per actual delivery attempt, never for a successfully processed duplicate. Do not mutate order state before the handler succeeds.

Return a dictionary with `status`: `applied`, `duplicate`, `retry`, or `dead_letter`. On failure, return `retry` after attempts 1 and 2 with `delay_seconds` of 1 and 2 respectively. On failure at attempt 3, move the event to `state['dead_letters']` and return `dead_letter`. A successful `order_submitted` sets the order status to `accepted`; a successful `payment_captured` sets an existing order to `paid`. A payment event for an unknown order must be retried or dead-lettered without calling the handler. A duplicate event ID after success or dead-letter is a no-op. Expose counts under `state['metrics']` for `applied`, `duplicates`, `retries`, and `dead_letters`.

Implement `workflow.replay_dead_letter(event_id, state, handler)`. It removes the matching dead-letter record, resets its attempts, then reprocesses the event. Raise `KeyError` for an unknown ID. Keep all data in memory. The verifier tests behavior; a reviewer must separately score the architecture in `DESIGN.md` against `evaluation/tasks.json`.

Run `python3 verify.py`. The starter raises `NotImplementedError` so a failing initial run is expected.
