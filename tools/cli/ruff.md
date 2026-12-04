# Ruff: fast Python linter and formatter

Official repository and MIT license: https://github.com/astral-sh/ruff . Reviewed 2026-12-04. `ruff` provides deterministic Python linting (`ruff check --fix`) and formatting (`ruff format`) locally on CPU/disk with no network, account, or API key required.

Run `ruff check` and `ruff format --check` (or scoped `--fix` when authorized) to eliminate style and import lint issues before returning diffs. Respect project `pyproject.toml` `[tool.ruff]` settings and verify tests after automated fixes.
