"""Deterministic SQL correctness and local timing probe."""
import json
import sqlite3
import statistics
import time
from pathlib import Path

HERE = Path(__file__).parent


def database():
    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE customers(id INTEGER PRIMARY KEY, region TEXT NOT NULL); CREATE TABLE orders(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, status TEXT NOT NULL, amount INTEGER NOT NULL);")
    db.executemany("INSERT INTO customers(id, region) VALUES (?, ?)", ((i, "north" if i % 2 == 0 else "south") for i in range(1, 201)))
    db.executemany("INSERT INTO orders(id, customer_id, status, amount) VALUES (?, ?, ?, ?)", ((i, (i * 37) % 200 + 1, "paid" if i % 4 else "void", (i * 13) % 97 + 1) for i in range(1, 20001)))
    return db


def measure(db, query):
    times = []
    rows = None
    for _ in range(3):
        start = time.perf_counter()
        rows = db.execute(query).fetchall()
        times.append(time.perf_counter() - start)
    return rows, statistics.median(times)


def main():
    baseline = (HERE / "baseline.sql").read_text()
    candidate = (HERE / "candidate.sql").read_text()
    if not candidate.strip() or candidate.lstrip().startswith("--"):
        raise SystemExit("candidate.sql is not implemented")
    if not candidate.lstrip().upper().startswith("SELECT"):
        raise SystemExit("candidate.sql must contain a SELECT query")
    db = database()
    expected, before = measure(db, baseline)
    actual, after = measure(db, candidate)
    if actual != expected:
        raise SystemExit(f"result mismatch: expected {len(expected)} rows, got {len(actual)}")
    report = {
        "rows": len(actual), "equivalent": True,
        "baseline_median_seconds": round(before, 6),
        "candidate_median_seconds": round(after, 6),
        "speedup_ratio": round(before / after, 2) if after else None,
        "baseline_plan": db.execute("EXPLAIN QUERY PLAN " + baseline).fetchall(),
        "candidate_plan": db.execute("EXPLAIN QUERY PLAN " + candidate).fetchall(),
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
