# BrickAITools v2.0.0 — Release Checklist

- **Date:** 2026-12-04
- **Target Version:** `2.0.0`

## Definition of Done (DoD) Sign-Off
- [x] **AC-01 .. AC-19** verified as PASS (see `IMPLEMENTATION_REPORT.md`).
- [x] **Full Test Suite:** `python3 -m pytest -q` -> `223 passed, 0 failed, 0 skipped`.
- [x] **Schema & Registry Gate:** `python3 tests/validate.py --require-schema` -> `Checked 65 resources: 0 issue(s)`.
- [x] **Manifest Compiler Gate:** `python3 -m brickai.core.manifest_compiler --check` -> `Verified 65 resources from 10 files`.
- [x] **CLI Smoke Gates:** `brickai --help`, `brickai doctor --json`, `brickai init --dry-run --target .`, `brickai build-manifests --check`, `brickai scaffold --list`, `brickai audit --json` executed and verified.
- [x] **MCP Server Smoke Gate:** `initialize`, `tools/list` (12 tools), and `tools/call` verified (`tests/test_mcp_server.py`).
- [x] **Studio Smoke Fixtures:** Clean and broken fixtures verified for both `web_builder`/`web_auditor` and `deck_builder`.
- [x] **Repository Hygiene:** `.gitignore` excludes `evaluation/runs/` and `.brickai/`; no ephemeral dated JSON clutter committed.
- [x] **Mandatory Reports:** All 4 reports generated in `docs/v2/reports/`.
- [x] **ADRs Authored:** `0010` through `0015` created in `docs/adr/`.

## Optional Post-Release Environment Steps (Optional Binaries)
- Install optional external binaries if desired for full native tooling: `pip install ruff`, `npm i -g @biomejs/biome`, `playwright install chromium`, `brew install ast-grep`.
- Run `brickai audit --online-deps` (with network access) or provide `--osv-db` for offline dependency CVE scanning.
- Push `main` to `origin/main` when ready (`git push origin main`).
