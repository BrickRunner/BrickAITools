# BrickAITools v2.0.0 — Test & Benchmark Report

## 1. Test Suite Summary
- **Total Tests:** `223` | **Passed:** `223` | **Failed:** `0` | **Skipped:** `0`
- **Command Executed:** `python3 -m pytest -q` (`12.79s`)
- **Registry & Schema Validator:** `python3 tests/validate.py --require-schema` -> `Checked 65 resources: 0 issue(s)`
- **Manifest Compiler:** `python3 -m brickai.core.manifest_compiler --check` -> `Verified 65 resources from 10 files`

## 2. Input & Output Token Efficiency Benchmarks (v1 vs v2)
Measurements recorded in `evaluation/runs/v2_phase6_evidence.json` and `python3 evaluation/score_routing.py`:

| Metric | v1.x / Naive Baseline | v2.0.0 Measured | Delta | Target | Status |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Compact Host Entry (bytes, `BrickAITools/`) | 3,243 bytes | 1,627 bytes | -49.83% | `<= 1,800` | PASS |
| Repo Discovery Input (tokens, AST vs raw `brickai/core/`) | 56,889 tokens | 3,860 tokens | -93.21% | `-40%+` | PASS |
| Scaffolder Output (tokens, `fastapi-service` config vs files) | 698 tokens | 19 tokens | -97.28% | `-70%+` | PASS |
| Code Edit Output (tokens, `brickai_patch` vs full rewrite) | 8,539 tokens | 19 tokens | -99.78% | `-70%+` | PASS |
| Web Studio Output (tokens, `site.manifest.json` vs bundle) | 6,489 tokens | 663 tokens | -89.78% | `-70%+` | PASS |
| Deck Studio Output (tokens, `deck.manifest.json` vs Reveal HTML) | 1,146 tokens | 547 tokens | -52.27% | config-driven | PASS |
| Routing Accuracy (`evaluation/score_routing.py`, 20 cases) | 100.0% | 100.0% (20/20) | 0.0% (preserved) | `>= 95%` | PASS |

## 3. Studio & Edit Engine Quality Gate Results
- **Zero-Boilerplate Scaffolder:** 5 built-in templates (`fastapi-service`, `react-motion-section`, `r3f-scene`, `deck-starter`, `github-ci`) render deterministically (`tests/test_scaffolder.py`).
- **Surgical Patcher & Autofix:** Full-file rewrite banned on `> 80`-line files (`FULL_REWRITE_BANNED`), `SEARCH/REPLACE` and Python `ast` codemod applied, built-in normalizer/AST validator executed at 0 LLM tokens (`tests/test_patcher.py`, `tests/test_autofix.py`).
- **Web Motion & 3D Gate:** 4 design presets validated, `site.manifest.json` compiled, `web_auditor.py` caught `broken.html` defects and passed clean build (`tests/test_web_studio.py`).
- **Presentation Studio Gate:** Slidev, Reveal.js, and Marp outputs compiled; `deck_builder.py` caught consecutive identical layouts and `> 85`-word overflow fixture while passing clean deck (`tests/test_deck_builder.py`).
