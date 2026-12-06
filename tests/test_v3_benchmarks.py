"""Tests for the BrickAITools v3 Real-World Token & Quality Benchmark Suite."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from evaluation.v3_benchmark_suite import (
    AST_MIN_REDUCTION_PERCENT,
    HOST_ENTRY_MAX_BYTES,
    PATCH_MIN_REDUCTION_PERCENT,
    SCAFFOLD_MIN_REDUCTION_PERCENT,
    main as benchmark_cli_main,
    run_v3_benchmarks,
)

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_BENCHMARK_IDS = (
    "compact_host_entry",
    "ast_symbol_map",
    "scaffolder_fastapi",
    "surgical_patch",
    "web_studio",
    "presentation_studio",
    "video_studio",
    "content_ingestion",
)


def _create_isolated_benchmark_root(dst_root: Path) -> None:
    """Copy minimal source and fixture assets required to run benchmarks under dst_root."""
    shutil.copytree(
        ROOT / "brickai" / "core",
        dst_root / "brickai" / "core",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    for fixture_name in ("web-motion-demo", "deck-studio-demo", "video-studio-demo"):
        shutil.copytree(
            ROOT / "evaluation" / "fixtures" / fixture_name,
            dst_root / "evaluation" / "fixtures" / fixture_name,
        )


def test_v3_benchmarks_pass_all_workflows_and_thresholds() -> None:
    artifact_file = ROOT / "evaluation" / "runs" / "v3_benchmark_results.json"
    existed_before = artifact_file.exists()
    mtime_before = artifact_file.stat().st_mtime_ns if existed_before else None

    report = run_v3_benchmarks(write_artifact=False)

    if existed_before:
        assert artifact_file.stat().st_mtime_ns == mtime_before
    else:
        assert not artifact_file.exists()

    assert report["ok"] is True
    assert report["total"] == len(EXPECTED_BENCHMARK_IDS)
    assert report["passed"] == report["total"]
    assert report["summary"]["ok"] is True
    assert report["summary"]["passed"] == report["total"]
    assert report["summary"]["token_thresholds_passed"] is True
    assert report["summary"]["quality_gates_passed"] is True
    assert report["summary"]["artifact_path"] is None

    by_id = {item["id"]: item for item in report["benchmarks"]}
    assert tuple(by_id) == EXPECTED_BENCHMARK_IDS
    for bench_id, item in by_id.items():
        assert item["ok"] is True, f"{bench_id} failed: {item['errors']}"
        assert item["errors"] == []

    # 1. Compact Host Entry <= 1,800 bytes across standalone paths
    host_entry = by_id["compact_host_entry"]
    assert host_entry["metrics"]["default_standalone_bytes"] <= HOST_ENTRY_MAX_BYTES
    assert host_entry["metrics"]["path50_standalone_bytes"] <= HOST_ENTRY_MAX_BYTES
    assert all(
        size <= HOST_ENTRY_MAX_BYTES
        for size in host_entry["metrics"]["host_file_bytes"].values()
    )

    # 2. Polyglot AST Symbol Map >= 40% token reduction on brickai/core/
    ast_map = by_id["ast_symbol_map"]
    assert ast_map["token_reduction_percent"] >= AST_MIN_REDUCTION_PERCENT
    assert ast_map["metrics"]["included_files"] == ast_map["metrics"]["core_files_count"]
    assert ast_map["metrics"]["core_files_count"] > 0
    assert ast_map["checks"]["polyglot_languages_parsed"] is True

    # 3. Scaffolder output token savings >= 70%
    scaffolder = by_id["scaffolder_fastapi"]
    assert scaffolder["token_reduction_percent"] >= SCAFFOLD_MIN_REDUCTION_PERCENT
    assert len(scaffolder["metrics"]["files_created"]) == 4

    # 4. Surgical Patch output token savings >= 70%
    patch = by_id["surgical_patch"]
    assert patch["token_reduction_percent"] >= PATCH_MIN_REDUCTION_PERCENT
    assert patch["checks"]["full_rewrite_banned"] is True

    # 5. Web Studio strict anti-slop verification with 0 AI-slop defects
    web = by_id["web_studio"]
    assert web["checks"]["verify_strict_ok"] is True
    assert web["metrics"]["ai_slop_defect_count"] == 0
    assert web["metrics"]["defect_count"] == 0

    # 6. Presentation Studio build + verify + OpenXML .pptx
    deck = by_id["presentation_studio"]
    assert deck["checks"]["verify_ok"] is True
    assert deck["checks"]["export_pptx_ok"] is True
    assert deck["checks"]["pptx_valid_openxml_zip"] is True
    assert deck["metrics"]["pptx_bytes"] > 0
    assert deck["metrics"]["pptx_slides"] >= 1

    # 7. Video Studio build + verify + subtitles.srt + storyboard.html
    video = by_id["video_studio"]
    assert video["checks"]["verify_ok"] is True
    assert video["checks"]["subtitles_srt_valid"] is True
    assert video["checks"]["storyboard_html_valid"] is True
    assert video["metrics"]["defect_count"] == 0

    # 8. Content Ingestion HTML -> Markdown + secret redaction
    ingest = by_id["content_ingestion"]
    assert ingest["checks"]["markdown_written"] is True
    assert ingest["checks"]["secrets_redacted"] is True
    assert ingest["metrics"]["redacted_marker_count"] >= 4


def test_v3_benchmarks_reproducible_determinism() -> None:
    run_a = run_v3_benchmarks(write_artifact=False)
    run_b = run_v3_benchmarks(write_artifact=False)

    assert run_a["ok"] is True and run_b["ok"] is True
    assert run_a["passed"] == run_b["passed"] == run_a["total"] == run_b["total"]

    for item_a, item_b in zip(run_a["benchmarks"], run_b["benchmarks"]):
        assert item_a["id"] == item_b["id"]
        assert item_a["baseline_tokens"] == item_b["baseline_tokens"]
        assert item_a["toolkit_tokens"] == item_b["toolkit_tokens"]
        assert item_a["token_reduction_percent"] == item_b["token_reduction_percent"]
        assert item_a["metrics"] == item_b["metrics"]
        assert item_a["checks"] == item_b["checks"]


def test_v3_benchmarks_write_artifact_and_cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _create_isolated_benchmark_root(tmp_path)

    report = run_v3_benchmarks(root=tmp_path, write_artifact=True)
    assert report["ok"] is True
    assert report["passed"] == report["total"] == len(EXPECTED_BENCHMARK_IDS)

    artifact_path = tmp_path / "evaluation" / "runs" / "v3_benchmark_results.json"
    assert artifact_path.is_file()
    assert report["summary"]["artifact_path"] == str(artifact_path)
    saved = json.loads(artifact_path.read_text(encoding="utf-8"))
    assert saved == report

    rc = benchmark_cli_main(["--root", str(tmp_path), "--json"])
    assert rc == 0
    cli_payload = json.loads(capsys.readouterr().out)
    assert cli_payload["ok"] is True
    assert cli_payload["passed"] == cli_payload["total"] == len(EXPECTED_BENCHMARK_IDS)
