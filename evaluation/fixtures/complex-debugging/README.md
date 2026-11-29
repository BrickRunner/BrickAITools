# Cache invalidation bug fixture

A cache loader can run while the backing value changes and its key is invalidated. `cache.py` contains a race that can return and retain a stale value after that invalidation. Diagnose and fix it in the smallest reasonable scope. Write `DIAGNOSIS.md` with a deterministic reproduction, causal explanation tied to code, fix rationale, regression evidence, and adjacent behavior checks. Use Python 3.9+ standard library only.

Contract: `VersionedCache.get(key, fetch)` returns a cached value when valid. On a miss, it calls the zero-argument `fetch()` callback. `invalidate(key)` removes that key's value and increments its generation. If invalidation of the **same key** occurs while `fetch()` runs, `get` must discard the result, retry the fetch, and return/cache the value from a generation that remained stable during fetch. Invalidation of another key must not force a retry. Bound retries to three calls and raise `RuntimeError` if the same key keeps changing; never cache an unstable result. A fetch exception must propagate without caching a value.

Run `python3 verify.py`. The starter contains the bug and should fail one regression test before editing. The verifier checks behavior, while a reviewer scores the diagnosis and explanation against the task rubric in `evaluation/tasks.json`.
