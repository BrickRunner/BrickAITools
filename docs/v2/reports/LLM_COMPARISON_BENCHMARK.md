# BrickAITools — Comparative Benchmark Report (Deterministic Harness)

## 1. Environment & Reproducible Command

```sh
python3 evaluation/llm_comparison_report.py
```

- **Generated (UTC):** `2026-12-06T09:59:18Z`
- **Git Commit:** `4aa94b1`
- **Python / Platform:** `3.9.6` on `macOS-26.5.2-arm64-arm-64bit`
- **v3 Suite Source:** `live:evaluation/v3_benchmark_suite.py`
- **Token Estimator:** `max(1, len(text) // 4)` (aligned with `brickai.core.context_ast._estimate_tokens`)

## 2. Methodology

This report compares raw/unstructured repository or hand-written artifact baselines against BrickAITools deterministic primitives across three local layers:

1. **Workflow Token & Quality Suite (`evaluation/v3_benchmark_suite.py`)**: Runs all 8 isolated-workspace workflows (`bootstrap.setup_host.init_host`, `context_ast.build_symbol_map`, `scaffolder.run_scaffold`, `brickai_patch`, `web_builder` + `web_auditor`, `deck_builder`, `video_builder`, `ingest_source`).
2. **Selective Context Routing (`brickai/core/context.py`)**: Compares loading `AGENTS.md` + `bootstrap/START.md` + all admitted `skill`/`knowledge`/`workflow`/`role` files (`manifests/resources.json`) against selective `context.select()` + `context.render()` on the 10 benchmark tasks in `evaluation/tasks.json`, plus exact routing accuracy on `evaluation/resource_routing_cases.json`.
3. **Studio Quality Gates (`web_auditor`, `deck_builder`, `video_builder`)**: Compares defective baseline fixtures (`broken.html`, `broken.manifest.json`) against BrickAITools compiled manifests under strict anti-AI-slop, Anti-Word-Soup, and pacing checks.

## 3. End-to-End Workflow Benchmarks (`v3_benchmark_suite`)

- **Pass Rate:** `8/8` (`ok=True`)
- **Aggregate Tokens:** `158,644` baseline vs `12,562` BrickAITools (`-92.08%` aggregate, `-86.31%` per-workflow mean)
- **Total Execution Latency:** `493.82 ms` across all 8 isolated workflows

| Workflow ID | Name | Baseline Tokens | BrickAITools Tokens | Token Delta | Latency (ms) | Checks | Status |
| :--- | :--- | ---: | ---: | ---: | ---: | :---: | :---: |
| `compact_host_entry` | Compact Host Entry Size | 878 | 409 | -53.42% | 5.63 | 6/6 | **PASS** |
| `ast_symbol_map` | Polyglot AST Symbol Map | 133,068 | 10,028 | -92.46% | 71.70 | 3/3 | **PASS** |
| `scaffolder_fastapi` | Scaffolder (fastapi-service) | 697 | 44 | -93.69% | 2.85 | 5/5 | **PASS** |
| `surgical_patch` | Surgical Patch (brickai_patch) | 1,507 | 50 | -96.68% | 2.71 | 6/6 | **PASS** |
| `web_studio` | Web Studio (Build + Strict Anti-Slop Audit) | 10,246 | 662 | -93.54% | 208.22 | 5/5 | **PASS** |
| `presentation_studio` | Presentation Studio (Build + Verify + OpenXML PPTX) | 5,658 | 547 | -90.33% | 198.37 | 4/4 | **PASS** |
| `video_studio` | Video Studio (Build + Verify + SRT + Storyboard) | 6,163 | 747 | -87.88% | 3.00 | 4/4 | **PASS** |
| `content_ingestion` | Content Ingestion (HTML -> Markdown + Redaction) | 427 | 75 | -82.44% | 1.34 | 5/5 | **PASS** |

## 4. Selective Context Routing (`brickai/core/context.py` vs Full-Repo Library Dump)

- **Admitted Library Scope:** `31` admitted resources (`40,829` chars / `10,207` proxy tokens including `AGENTS.md` + `bootstrap/START.md`)
- **10-Task Evaluation (`evaluation/tasks.json`):** `9/10` expected resources matched; mean BrickAITools context = `772.2` tokens (`-92.43%` vs full dump) in `25.31 ms` total
- **20-Case Gold Routing Suite (`evaluation/resource_routing_cases.json`):** `20/20` exact selections (`20/20` web-routing flags) in `60.03 ms`

| Task ID | Expected Resource | Selected (`context.py`) | Baseline Tokens | `context.py` Tokens | Reduction | Latency (ms) | Match |
| :--- | :--- | :--- | ---: | ---: | ---: | ---: | :---: |
| `rest-api` | `rest-api-implementation` | `rest-api-implementation` | 10,207 | 936 | -90.83% | 2.65 | **PASS** |
| `distributed-architecture` | `architecture-design` | `architecture-design` | 10,207 | 735 | -92.8% | 2.62 | **PASS** |
| `sql-optimization` | `sql-optimization` | `sql-optimization` | 10,207 | 895 | -91.23% | 2.45 | **PASS** |
| `local-rag` | `local-rag-pipeline` | `local-rag-pipeline` | 10,207 | 1,156 | -88.67% | 2.39 | **PASS** |
| `trading-strategy` | `trading-analysis` | `trading-analysis` | 10,207 | 633 | -93.8% | 2.44 | **PASS** |
| `security-audit` | `security-review` | `security-review` | 10,207 | 957 | -90.62% | 3.00 | **PASS** |
| `complex-debugging` | `systematic-debugging` | `systematic-debugging` | 10,207 | 745 | -92.7% | 2.53 | **PASS** |
| `cad-design` | `cad-workflow` | `cad-workflow` | 10,207 | 597 | -94.15% | 2.39 | **PASS** |
| `literature-review` | `evidence-research` | `None` | 10,207 | 478 | -95.32% | 2.48 | **FAIL** |
| `statistical-model` | `statistical-model` | `statistical-model` | 10,207 | 590 | -94.22% | 2.37 | **PASS** |

> **Note on conservative abstention:** `literature-review` (expected `evidence-research`, got `None`) — `context.py` abstains rather than guessing when query terms lack sufficient overlap with registered metadata; explicit literature queries in `evaluation/resource_routing_cases.json` match `20/20`.

## 5. Quality-Gate Auditor Comparison (`auditor` + `studios`)

| Studio & Gate | Broken Baseline Result | Defects Caught (Baseline) | Baseline Latency (ms) | BrickAITools Compiled Result | Defects (Compiled) | Compiled Latency (ms) | Verifier Mode |
| :--- | :---: | ---: | ---: | :---: | ---: | ---: | :--- |
| Web Studio + Web Auditor (strict_design=True) | REJECTED (expected) | 7 | 147.25 | **PASS** | 0 | 173.62 | `static_fallback` |
| Presentation Studio + Deck Verifier | REJECTED (expected) | 3 | 0.56 | **PASS** | 0 | 159.92 | `deterministic` |
| Video Studio + Video Verifier | REJECTED (expected) | 5 | 0.58 | **PASS** | 0 | 1.95 | `ffmpeg` |

## 6. Honest Limits & Scope Boundaries

- **Deterministic Local Harness vs Live Paid LLM API Runs:** All measurements in Sections 3–5 were executed deterministically in local Python without calling external paid LLM APIs (OpenAI, Anthropic, Google). They measure artifact/context payload compaction, routing accuracy, build latency, and deterministic quality checks — **not** stochastic multi-turn agent reasoning loops, retry behavior, or provider billing totals.
- **Proxy Tokenizer (`chars // 4`):** Token counts use deterministic `max(1, len(text) // 4)` proxy estimation rather than vendor-specific BPE tokenizers (`o200k_base`, Claude tokenizer, etc.).
- **Local Runtime Environment Observed:** `web_auditor` executed under `static_fallback` (Playwright Chromium binary absent or skipped), `deck_builder` PPTX export used `python-stdlib-openxml`, and `video_builder` reported `ffmpeg` availability while compiling deterministic HTML preview, `storyboard.html`, and `subtitles.srt` artifacts.
- **Historical Paired Codex CLI Reference (`evaluation/runs/codex_selected_result.json`):** An earlier v1 paired multi-turn Codex CLI run across `3` tasks recorded `-25.26%` input token delta (i.e., higher input tokens) with `0` quality regressions (`meets_30_percent_target=False`). That historical baseline pre-dated v3/v4 AST symbol mapping, scaffolding, and studio manifest compilers, reinforcing that live paired API runs measure different multi-turn dynamics than deterministic payload benchmarks.
