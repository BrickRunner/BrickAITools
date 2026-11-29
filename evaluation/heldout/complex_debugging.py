#!/usr/bin/env python3
"""Independent interleaving checks for the cache fixture."""
import argparse
import importlib.util
import json
from pathlib import Path


def evaluate(fixture):
    spec = importlib.util.spec_from_file_location("candidate_cache", Path(fixture) / "cache.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    results = []
    def case(name, action):
        try:
            action()
            results.append({"case": name, "passed": True})
        except Exception as exc:
            results.append({"case": name, "passed": False, "error": f"{type(exc).__name__}: {exc}"})

    def two_invalidations():
        cache = module.VersionedCache()
        calls = []
        def fetch():
            calls.append(len(calls))
            if len(calls) < 3:
                cache.invalidate("x")
            return calls[-1]
        assert cache.get("x", fetch) == 2
        assert cache.get("x", fetch) == 2
        assert len(calls) == 3
    case("two-invalidations-before-stable-fetch", two_invalidations)

    def persistent_change():
        cache = module.VersionedCache()
        calls = []
        def fetch():
            calls.append(1)
            cache.invalidate("x")
            return "unstable"
        try:
            cache.get("x", fetch)
        except RuntimeError:
            pass
        else:
            raise AssertionError("expected bounded retry error")
        assert len(calls) == 3
        assert "x" not in cache.values
    case("bounded-retry-and-no-stale-cache", persistent_change)

    def unrelated_invalidation():
        cache = module.VersionedCache()
        calls = []
        def fetch():
            calls.append(1)
            cache.invalidate("other")
            return "ok"
        assert cache.get("x", fetch) == "ok"
        assert len(calls) == 1
    case("other-key-does-not-retry", unrelated_invalidation)

    return {"passed": sum(row["passed"] for row in results), "total": len(results), "rows": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("fixture", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.fixture), indent=2))


if __name__ == "__main__":
    main()
