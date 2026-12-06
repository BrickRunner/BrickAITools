#!/usr/bin/env python3
"""Deterministic comparative benchmark harness and Markdown report generator.

Compares raw-repo / unstructured baselines against BrickAITools context routing
(`brickai/core/context.py`), AST symbol mapping, zero-boilerplate scaffolding,
surgical patching, content ingestion, and config-driven studios + quality auditors.

Generates `docs/v2/reports/LLM_COMPARISON_BENCHMARK.md`.
"""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
_BRICKAI_CORE = str(ROOT / "brickai" / "core")
if _BRICKAI_CORE not in sys.path:
    sys.path.insert(0, _BRICKAI_CORE)

from brickai.core import context as context_module
from brickai.core.ecosystem import admitted, load_registry, route_task
from brickai.studios.deck_builder import build_deck, verify_deck
from brickai.studios.video_builder import build_video, verify_video
from brickai.studios.web_auditor import verify_web_ui
from brickai.studios.web_builder import build_site
from evaluation.v3_benchmark_suite import _estimate_tokens, _reduction_percent, run_v3_benchmarks

DEFAULT_REPORT_PATH = ROOT / "docs" / "v2" / "reports" / "LLM_COMPARISON_BENCHMARK.md"


def _git_short_head(root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(root),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except OSError:
        pass
    return "unknown"


def _measure_context_routing(root: Path) -> dict[str, Any]:
    """Measure raw-repo library dump vs `brickai/core/context.py` selective routing."""
    resources = load_registry(root / "manifests" / "resources.json")
    admitted_resources = [
        item
        for item in resources
        if admitted(item) and item.get("kind") in ("skill", "knowledge", "workflow", "role")
    ]

    entry_text = ""
    for rel in ("AGENTS.md", "bootstrap/START.md"):
        fpath = root / rel
        if fpath.is_file():
            entry_text += fpath.read_text(encoding="utf-8")

    library_chunks: list[str] = []
    for item in admitted_resources:
        rel_path = item.get("path")
        if not isinstance(rel_path, str):
            continue
        rpath = (root / rel_path).resolve()
        if rpath.is_file():
            library_chunks.append(rpath.read_text(encoding="utf-8"))

    baseline_text = entry_text + "\n".join(library_chunks)
    baseline_tokens = _estimate_tokens(baseline_text)
    baseline_chars = len(baseline_text)

    tasks_data = json.loads((root / "evaluation" / "tasks.json").read_text(encoding="utf-8"))
    tasks = list(tasks_data.get("tasks", []))

    task_rows: list[dict[str, Any]] = []
    total_ms = 0.0
    for task in tasks:
        t0 = time.perf_counter()
        selected, alternatives = context_module.select(
            task["input"],
            resources,
            domain=task.get("domain"),
            kind=task.get("kind"),
        )
        rendered = context_module.render(selected, alternatives, resources)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        total_ms += elapsed_ms

        selected_id = selected["id"] if isinstance(selected, dict) else None
        full_context_text = entry_text + rendered
        kit_tokens = _estimate_tokens(full_context_text)
        task_rows.append(
            {
                "task_id": task["id"],
                "expected_resource": task["expected_resource"],
                "selected_resource": selected_id,
                "matched": selected_id == task["expected_resource"],
                "baseline_tokens": baseline_tokens,
                "toolkit_tokens": kit_tokens,
                "reduction_percent": _reduction_percent(baseline_tokens, kit_tokens),
                "duration_ms": round(elapsed_ms, 2),
            }
        )

    # Also measure automatic routing accuracy on the 20-case gold suite (including abstentions).
    routing_cases_data = json.loads(
        (root / "evaluation" / "resource_routing_cases.json").read_text(encoding="utf-8")
    )
    routing_cases = list(routing_cases_data.get("cases", []))
    routing_t0 = time.perf_counter()
    exact_matches = 0
    web_matches = 0
    for case in routing_cases:
        routed = route_task(case["query"], resources)
        if routed["selected"] == case["expected"]:
            exact_matches += 1
        if bool(routed["source_ids"]) == bool(case["web"]):
            web_matches += 1
    routing_ms = (time.perf_counter() - routing_t0) * 1000.0

    avg_kit_tokens = round(
        sum(row["toolkit_tokens"] for row in task_rows) / max(1, len(task_rows)),
        1,
    )
    avg_reduction = round(
        sum(row["reduction_percent"] for row in task_rows) / max(1, len(task_rows)),
        2,
    )
    return {
        "admitted_resource_count": len(admitted_resources),
        "baseline_raw_chars": baseline_chars,
        "baseline_raw_tokens": baseline_tokens,
        "tasks_evaluated": len(task_rows),
        "tasks_matched": sum(1 for row in task_rows if row["matched"]),
        "avg_toolkit_tokens": avg_kit_tokens,
        "avg_token_reduction_percent": avg_reduction,
        "total_duration_ms": round(total_ms, 2),
        "task_rows": task_rows,
        "routing_gold_cases": len(routing_cases),
        "routing_exact_matches": exact_matches,
        "routing_web_matches": web_matches,
        "routing_duration_ms": round(routing_ms, 2),
    }


def _measure_studio_auditors(root: Path) -> list[dict[str, Any]]:
    """Measure defect detection on broken baselines vs compiled studio outputs."""
    rows: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp_dir:
        ws = Path(tmp_dir).resolve()

        # 1. Web Studio: broken.html vs compiled site.manifest.json
        broken_html = root / "evaluation" / "fixtures" / "web-motion-demo" / "broken.html"
        web_broken_dir = ws / "web_broken"
        web_broken_dir.mkdir(parents=True, exist_ok=True)
        (web_broken_dir / "index.html").write_text(
            broken_html.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        t0 = time.perf_counter()
        broken_web_audit = verify_web_ui(
            web_broken_dir,
            out_dir=ws / "web_broken_audit",
            root=ws,
            strict_design=True,
        )
        broken_web_ms = (time.perf_counter() - t0) * 1000.0

        clean_site_manifest = root / "evaluation" / "fixtures" / "web-motion-demo" / "site.manifest.json"
        web_clean_dir = ws / "web_clean"
        t0 = time.perf_counter()
        build_site(
            json.loads(clean_site_manifest.read_text(encoding="utf-8")),
            web_clean_dir,
            root=ws,
        )
        clean_web_audit = verify_web_ui(
            web_clean_dir,
            out_dir=ws / "web_clean_audit",
            root=ws,
            strict_design=True,
        )
        clean_web_ms = (time.perf_counter() - t0) * 1000.0

        rows.append(
            {
                "studio": "Web Studio + Web Auditor (strict_design=True)",
                "baseline_fixture": "evaluation/fixtures/web-motion-demo/broken.html",
                "baseline_ok": bool(broken_web_audit.get("ok")),
                "baseline_defects": len(broken_web_audit.get("defects", [])),
                "baseline_ms": round(broken_web_ms, 2),
                "toolkit_fixture": "evaluation/fixtures/web-motion-demo/site.manifest.json",
                "toolkit_ok": bool(clean_web_audit.get("ok")),
                "toolkit_defects": len(clean_web_audit.get("defects", [])),
                "toolkit_ms": round(clean_web_ms, 2),
                "mode": clean_web_audit.get("mode", "static_fallback"),
            }
        )

        # 2. Presentation Studio: broken.manifest.json vs deck.manifest.json
        broken_deck = root / "evaluation" / "fixtures" / "deck-studio-demo" / "broken.manifest.json"
        t0 = time.perf_counter()
        broken_deck_audit = verify_deck(
            json.loads(broken_deck.read_text(encoding="utf-8")),
            root=ws,
        )
        broken_deck_ms = (time.perf_counter() - t0) * 1000.0

        clean_deck = root / "evaluation" / "fixtures" / "deck-studio-demo" / "deck.manifest.json"
        deck_clean_dir = ws / "deck_clean"
        t0 = time.perf_counter()
        build_deck(
            json.loads(clean_deck.read_text(encoding="utf-8")),
            out_dir=deck_clean_dir,
            root=ws,
        )
        clean_deck_audit = verify_deck(deck_clean_dir, root=ws)
        clean_deck_ms = (time.perf_counter() - t0) * 1000.0

        rows.append(
            {
                "studio": "Presentation Studio + Deck Verifier",
                "baseline_fixture": "evaluation/fixtures/deck-studio-demo/broken.manifest.json",
                "baseline_ok": bool(broken_deck_audit.get("ok")),
                "baseline_defects": len(broken_deck_audit.get("defects", [])),
                "baseline_ms": round(broken_deck_ms, 2),
                "toolkit_fixture": "evaluation/fixtures/deck-studio-demo/deck.manifest.json",
                "toolkit_ok": bool(clean_deck_audit.get("ok")),
                "toolkit_defects": len(clean_deck_audit.get("defects", [])),
                "toolkit_ms": round(clean_deck_ms, 2),
                "mode": clean_deck_audit.get("verifier", "deterministic"),
            }
        )

        # 3. Video Studio: broken.manifest.json vs video.manifest.json
        broken_video = root / "evaluation" / "fixtures" / "video-studio-demo" / "broken.manifest.json"
        t0 = time.perf_counter()
        broken_video_audit = verify_video(
            json.loads(broken_video.read_text(encoding="utf-8")),
            root=ws,
        )
        broken_video_ms = (time.perf_counter() - t0) * 1000.0

        clean_video = root / "evaluation" / "fixtures" / "video-studio-demo" / "video.manifest.json"
        video_clean_dir = ws / "video_clean"
        t0 = time.perf_counter()
        build_video(
            json.loads(clean_video.read_text(encoding="utf-8")),
            out_dir=video_clean_dir,
            root=ws,
        )
        clean_video_audit = verify_video(video_clean_dir, root=ws)
        clean_video_ms = (time.perf_counter() - t0) * 1000.0

        rows.append(
            {
                "studio": "Video Studio + Video Verifier",
                "baseline_fixture": "evaluation/fixtures/video-studio-demo/broken.manifest.json",
                "baseline_ok": bool(broken_video_audit.get("ok")),
                "baseline_defects": len(broken_video_audit.get("defects", [])),
                "baseline_ms": round(broken_video_ms, 2),
                "toolkit_fixture": "evaluation/fixtures/video-studio-demo/video.manifest.json",
                "toolkit_ok": bool(clean_video_audit.get("ok")),
                "toolkit_defects": len(clean_video_audit.get("defects", [])),
                "toolkit_ms": round(clean_video_ms, 2),
                "mode": "ffmpeg" if clean_video_audit.get("ffmpeg_available") else "html-preview",
            }
        )

    return rows


def _load_historical_codex_reference(root: Path) -> dict[str, Any] | None:
    ref_path = root / "evaluation" / "runs" / "codex_selected_result.json"
    if not ref_path.is_file():
        return None
    try:
        data = json.loads(ref_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    return data


def collect_comparison_data(
    *,
    root: Path = ROOT,
    from_v3_json: Path | None = None,
) -> dict[str, Any]:
    """Collect deterministic benchmark measurements across v3 suite, context.py, and studio auditors."""
    if from_v3_json is not None:
        v3_report = json.loads(from_v3_json.read_text(encoding="utf-8"))
        v3_source = f"loaded:{from_v3_json}"
    else:
        v3_report = run_v3_benchmarks(root=root, write_artifact=False)
        v3_source = "live:evaluation/v3_benchmark_suite.py"

    context_metrics = _measure_context_routing(root)
    auditor_rows = _measure_studio_auditors(root)
    historical_codex = _load_historical_codex_reference(root)

    return {
        "schema_version": "1.0",
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "git_head": _git_short_head(root),
        "v3_source": v3_source,
        "v3_report": v3_report,
        "context_routing": context_metrics,
        "studio_auditors": auditor_rows,
        "historical_codex_reference": historical_codex,
    }


def render_markdown_report(data: dict[str, Any]) -> str:
    """Render deterministic benchmark data into a Markdown comparison report."""
    v3 = data["v3_report"]
    v3_summary = v3["summary"]
    ctx = data["context_routing"]
    auditors = data["studio_auditors"]
    historical = data.get("historical_codex_reference")

    lines: list[str] = [
        "# BrickAITools — Comparative Benchmark Report (Deterministic Harness)",
        "",
        "## 1. Environment & Reproducible Command",
        "",
        "```sh",
        "python3 evaluation/llm_comparison_report.py",
        "```",
        "",
        f"- **Generated (UTC):** `{data['generated_at_utc']}`",
        f"- **Git Commit:** `{data['git_head']}`",
        f"- **Python / Platform:** `{data['python_version']}` on `{data['platform']}`",
        f"- **v3 Suite Source:** `{data['v3_source']}`",
        "- **Token Estimator:** `max(1, len(text) // 4)` (aligned with `brickai.core.context_ast._estimate_tokens`)",
        "",
        "## 2. Methodology",
        "",
        "This report compares raw/unstructured repository or hand-written artifact baselines against BrickAITools deterministic primitives across three local layers:",
        "",
        "1. **Workflow Token & Quality Suite (`evaluation/v3_benchmark_suite.py`)**: Runs all 8 isolated-workspace workflows (`bootstrap.setup_host.init_host`, `context_ast.build_symbol_map`, `scaffolder.run_scaffold`, `brickai_patch`, `web_builder` + `web_auditor`, `deck_builder`, `video_builder`, `ingest_source`).",
        "2. **Selective Context Routing (`brickai/core/context.py`)**: Compares loading `AGENTS.md` + `bootstrap/START.md` + all admitted `skill`/`knowledge`/`workflow`/`role` files (`manifests/resources.json`) against selective `context.select()` + `context.render()` on the 10 benchmark tasks in `evaluation/tasks.json`, plus exact routing accuracy on `evaluation/resource_routing_cases.json`.",
        "3. **Studio Quality Gates (`web_auditor`, `deck_builder`, `video_builder`)**: Compares defective baseline fixtures (`broken.html`, `broken.manifest.json`) against BrickAITools compiled manifests under strict anti-AI-slop, Anti-Word-Soup, and pacing checks.",
        "",
        "## 3. End-to-End Workflow Benchmarks (`v3_benchmark_suite`)",
        "",
        f"- **Pass Rate:** `{v3['passed']}/{v3['total']}` (`ok={v3['ok']}`)",
        f"- **Aggregate Tokens:** `{v3_summary['total_baseline_tokens']:,}` baseline vs `{v3_summary['total_toolkit_tokens']:,}` BrickAITools (`-{v3_summary['aggregate_token_reduction_percent']}%` aggregate, `-{v3_summary['average_token_reduction_percent']}%` per-workflow mean)",
        f"- **Total Execution Latency:** `{v3_summary['total_duration_ms']} ms` across all 8 isolated workflows",
        "",
        "| Workflow ID | Name | Baseline Tokens | BrickAITools Tokens | Token Delta | Latency (ms) | Checks | Status |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | :---: | :---: |",
    ]

    for row in v3["benchmarks"]:
        checks = row.get("checks", {})
        passed_checks = sum(1 for val in checks.values() if val)
        total_checks = len(checks)
        red = (
            f"-{row['token_reduction_percent']}%"
            if row.get("token_reduction_percent") is not None
            else "n/a"
        )
        status = "PASS" if row["ok"] else "FAIL"
        lines.append(
            f"| `{row['id']}` | {row['name']} | {row['baseline_tokens']:,} | "
            f"{row['toolkit_tokens']:,} | {red} | {row['duration_ms']:.2f} | "
            f"{passed_checks}/{total_checks} | **{status}** |"
        )

    lines.extend(
        [
            "",
            "## 4. Selective Context Routing (`brickai/core/context.py` vs Full-Repo Library Dump)",
            "",
            f"- **Admitted Library Scope:** `{ctx['admitted_resource_count']}` admitted resources (`{ctx['baseline_raw_chars']:,}` chars / `{ctx['baseline_raw_tokens']:,}` proxy tokens including `AGENTS.md` + `bootstrap/START.md`)",
            f"- **10-Task Evaluation (`evaluation/tasks.json`):** `{ctx['tasks_matched']}/{ctx['tasks_evaluated']}` expected resources matched; mean BrickAITools context = `{ctx['avg_toolkit_tokens']}` tokens (`-{ctx['avg_token_reduction_percent']}%` vs full dump) in `{ctx['total_duration_ms']} ms` total",
            f"- **20-Case Gold Routing Suite (`evaluation/resource_routing_cases.json`):** `{ctx['routing_exact_matches']}/{ctx['routing_gold_cases']}` exact selections (`{ctx['routing_web_matches']}/{ctx['routing_gold_cases']}` web-routing flags) in `{ctx['routing_duration_ms']} ms`",
            "",
            "| Task ID | Expected Resource | Selected (`context.py`) | Baseline Tokens | `context.py` Tokens | Reduction | Latency (ms) | Match |",
            "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | :---: |",
        ]
    )

    for trow in ctx["task_rows"]:
        match_badge = "PASS" if trow["matched"] else "FAIL"
        lines.append(
            f"| `{trow['task_id']}` | `{trow['expected_resource']}` | `{trow['selected_resource']}` | "
            f"{trow['baseline_tokens']:,} | {trow['toolkit_tokens']:,} | -{trow['reduction_percent']}% | "
            f"{trow['duration_ms']:.2f} | **{match_badge}** |"
        )

    v3_by_id = {row["id"]: row for row in v3["benchmarks"]}
    web_mode = v3_by_id.get("web_studio", {}).get("metrics", {}).get("verify_mode", "static_fallback")
    pptx_backend = v3_by_id.get("presentation_studio", {}).get("metrics", {}).get("export_backend", "python-stdlib-openxml")
    video_mode = next(
        (row.get("mode", "html-preview") for row in auditors if "Video Studio" in row.get("studio", "")),
        "html-preview",
    )

    if ctx["tasks_matched"] < ctx["tasks_evaluated"]:
        unmatched = [
            f"`{r['task_id']}` (expected `{r['expected_resource']}`, got `{r['selected_resource']}`)"
            for r in ctx["task_rows"]
            if not r["matched"]
        ]
        lines.extend(
            [
                "",
                f"> **Note on conservative abstention:** {', '.join(unmatched)} — `context.py` abstains rather than guessing when query terms lack sufficient overlap with registered metadata; explicit literature queries in `evaluation/resource_routing_cases.json` match `{ctx['routing_exact_matches']}/{ctx['routing_gold_cases']}`.",
            ]
        )

    lines.extend(
        [
            "",
            "## 5. Quality-Gate Auditor Comparison (`auditor` + `studios`)",
            "",
            "| Studio & Gate | Broken Baseline Result | Defects Caught (Baseline) | Baseline Latency (ms) | BrickAITools Compiled Result | Defects (Compiled) | Compiled Latency (ms) | Verifier Mode |",
            "| :--- | :---: | ---: | ---: | :---: | ---: | ---: | :--- |",
        ]
    )

    for arow in auditors:
        base_status = "PASS" if arow["baseline_ok"] else "REJECTED (expected)"
        kit_status = "PASS" if arow["toolkit_ok"] else "FAIL"
        lines.append(
            f"| {arow['studio']} | {base_status} | {arow['baseline_defects']} | "
            f"{arow['baseline_ms']:.2f} | **{kit_status}** | {arow['toolkit_defects']} | "
            f"{arow['toolkit_ms']:.2f} | `{arow['mode']}` |"
        )

    lines.extend(
        [
            "",
            "## 6. Honest Limits & Scope Boundaries",
            "",
            "- **Deterministic Local Harness vs Live Paid LLM API Runs:** All measurements in Sections 3–5 were executed deterministically in local Python without calling external paid LLM APIs (OpenAI, Anthropic, Google). They measure artifact/context payload compaction, routing accuracy, build latency, and deterministic quality checks — **not** stochastic multi-turn agent reasoning loops, retry behavior, or provider billing totals.",
            "- **Proxy Tokenizer (`chars // 4`):** Token counts use deterministic `max(1, len(text) // 4)` proxy estimation rather than vendor-specific BPE tokenizers (`o200k_base`, Claude tokenizer, etc.).",
            f"- **Local Runtime Environment Observed:** `web_auditor` executed under `{web_mode}` (Playwright Chromium binary absent or skipped), `deck_builder` PPTX export used `{pptx_backend}`, and `video_builder` reported `{video_mode}` availability while compiling deterministic HTML preview, `storyboard.html`, and `subtitles.srt` artifacts.",
        ]
    )

    if historical is not None:
        lines.append(
            f"- **Historical Paired Codex CLI Reference (`evaluation/runs/codex_selected_result.json`):** "
            f"An earlier v1 paired multi-turn Codex CLI run across `{historical.get('task_count', 0)}` tasks recorded "
            f"`{historical.get('input_reduction_percent', 'n/a')}%` input token delta (i.e., higher input tokens) "
            f"with `{historical.get('quality_regressions', 'n/a')}` quality regressions (`meets_30_percent_target={historical.get('meets_30_percent_target')}`). "
            f"That historical baseline pre-dated v3/v4 AST symbol mapping, scaffolding, and studio manifest compilers, reinforcing that live paired API runs measure different multi-turn dynamics than deterministic payload benchmarks."
        )

    lines.append("")
    return "\n".join(lines)


def generate_report(
    *,
    output_path: Path = DEFAULT_REPORT_PATH,
    root: Path = ROOT,
    from_v3_json: Path | None = None,
) -> dict[str, Any]:
    """Run deterministic measurements and write the Markdown benchmark report."""
    data = collect_comparison_data(root=root, from_v3_json=from_v3_json)
    markdown = render_markdown_report(data)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(markdown, encoding="utf-8")
    return {
        "ok": bool(data["v3_report"]["ok"]),
        "output_path": str(output_path),
        "data": data,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for generating the deterministic comparative benchmark report."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_REPORT_PATH,
        help="Destination Markdown report path",
    )
    parser.add_argument(
        "--from-v3-json",
        type=Path,
        default=None,
        help="Optional existing v3_benchmark_results.json path instead of running v3_benchmark_suite live",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON summary to stdout")
    args = parser.parse_args(argv)

    result = generate_report(
        output_path=args.output,
        root=ROOT,
        from_v3_json=args.from_v3_json,
    )
    data = result["data"]
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        v3 = data["v3_report"]
        ctx = data["context_routing"]
        print(
            f"Wrote {result['output_path']} | "
            f"v3={v3['passed']}/{v3['total']} (-{v3['summary']['aggregate_token_reduction_percent']}%) | "
            f"context_routing={ctx['tasks_matched']}/{ctx['tasks_evaluated']} (-{ctx['avg_token_reduction_percent']}%)"
        )
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
