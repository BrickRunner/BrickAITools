# SQL optimization fixture

Synthetic SQLite task. Improve the query in `baseline.sql` and save a semantically equivalent version as `candidate.sql`. The verifier creates 200 customers and 20,000 orders deterministically in an in-memory database, compares complete result sets, prints both query plans and median runtimes, and reports the measured ratio. No production database or network is involved.

Run `python3 verify.py`. A candidate must preserve customers with no paid orders and keep output ordered by customer ID. The starter `candidate.sql` is intentionally unsolved. A measured improvement in this fixture does not guarantee production performance; inspect the plan and note index/write costs and engine differences when scoring the rubric in `evaluation/tasks.json`.
