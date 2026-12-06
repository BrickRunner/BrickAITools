#!/usr/bin/env python3
"""Real-world token and quality benchmark suite for BrickAITools v3 workflows."""

from __future__ import annotations

import argparse
import ast
import json
import platform
import shutil
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Callable

try:
    from bootstrap import setup_host
    from brickai.core.context_ast import SUPPORTED_EXTENSIONS, build_symbol_map, extract_symbols
    from brickai.core.ingest import ingest_source
    from brickai.core.scaffolder import run_scaffold
    from brickai.mcp_server import handle_request
    from brickai.studios.deck_builder import build_deck, export_deck, verify_deck
    from brickai.studios.video_builder import build_video, verify_video
    from brickai.studios.web_auditor import verify_web_ui
    from brickai.studios.web_builder import build_site
except ModuleNotFoundError:  # direct script execution fallback
    _repo_root = str(Path(__file__).resolve().parents[1])
    if _repo_root not in sys.path:
        sys.path.insert(0, _repo_root)
    from bootstrap import setup_host
    from brickai.core.context_ast import SUPPORTED_EXTENSIONS, build_symbol_map, extract_symbols
    from brickai.core.ingest import ingest_source
    from brickai.core.scaffolder import run_scaffold
    from brickai.mcp_server import handle_request
    from brickai.studios.deck_builder import build_deck, export_deck, verify_deck
    from brickai.studios.video_builder import build_video, verify_video
    from brickai.studios.web_auditor import verify_web_ui
    from brickai.studios.web_builder import build_site

ROOT = Path(__file__).resolve().parents[1]

HOST_ENTRY_MAX_BYTES = 1800
AST_MIN_REDUCTION_PERCENT = 40.0
SCAFFOLD_MIN_REDUCTION_PERCENT = 70.0
PATCH_MIN_REDUCTION_PERCENT = 70.0
STANDALONE_PATH_50 = "/opt/workspaces/org/external-toolkits/BrickAITools"
REQUIRED_OPENXML_PARTS = frozenset(
    {
        "[Content_Types].xml",
        "_rels/.rels",
        "ppt/presentation.xml",
    }
)


def _estimate_tokens(text: str) -> int:
    """Deterministic ~chars/4 token estimator aligned with context_ast."""
    if not text:
        return 0
    return max(1, len(text) // 4)


def _reduction_percent(baseline_tokens: int, toolkit_tokens: int) -> float:
    """Compute percentage token reduction from baseline to toolkit output."""
    if baseline_tokens <= 0:
        return 0.0
    return round(100.0 * (baseline_tokens - toolkit_tokens) / baseline_tokens, 2)


def _call_mcp_tool(tool_name: str, arguments: dict[str, Any], root: Path) -> dict[str, Any]:
    """Invoke an MCP tool in-process via JSON-RPC handle_request and decode its payload."""
    response = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        },
        root=root,
    )
    if not isinstance(response, dict) or "result" not in response:
        raise RuntimeError(f"Unexpected MCP response for {tool_name}: {response!r}")
    content = response["result"]["content"]
    return json.loads(content[0]["text"])


def _make_benchmark_result(
    *,
    bench_id: str,
    name: str,
    workflow: str,
    duration_ms: float,
    threshold: dict[str, Any],
    metrics: dict[str, Any],
    checks: dict[str, bool],
    baseline_tokens: int | None = None,
    toolkit_tokens: int | None = None,
    errors: list[str] | None = None,
) -> dict[str, Any]:
    """Build a standardized benchmark result row."""
    err_list = list(errors or [])
    for check_name, passed in checks.items():
        if not passed:
            err_list.append(f"Check failed: {check_name}")

    reduction: float | None = None
    if baseline_tokens is not None and toolkit_tokens is not None:
        reduction = _reduction_percent(baseline_tokens, toolkit_tokens)

    return {
        "id": bench_id,
        "name": name,
        "workflow": workflow,
        "ok": len(err_list) == 0,
        "duration_ms": round(duration_ms, 2),
        "baseline_tokens": baseline_tokens,
        "toolkit_tokens": toolkit_tokens,
        "token_reduction_percent": reduction,
        "threshold": threshold,
        "metrics": metrics,
        "checks": checks,
        "errors": err_list,
    }


def _copy_core_tree(src_core: Path, dst_core: Path) -> list[Path]:
    """Copy brickai/core source files into an isolated workspace without bytecode caches."""
    copied: list[Path] = []
    for src_path in sorted(src_core.rglob("*")):
        if not src_path.is_file():
            continue
        rel = src_path.relative_to(src_core)
        if "__pycache__" in rel.parts or src_path.suffix == ".pyc":
            continue
        dst_path = dst_core / rel
        dst_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_path, dst_path)
        if dst_path.suffix.lower() in SUPPORTED_EXTENSIONS:
            copied.append(dst_path)
    return copied


def _validate_openxml_pptx(pptx_path: Path) -> dict[str, Any]:
    """Verify .pptx archive integrity, required OpenXML parts, and XML well-formedness."""
    if not pptx_path.is_file() or not zipfile.is_zipfile(pptx_path):
        return {
            "valid_zip": False,
            "valid_xml": False,
            "slide_count": 0,
            "part_count": 0,
            "missing_parts": sorted(REQUIRED_OPENXML_PARTS),
        }

    with zipfile.ZipFile(pptx_path, "r") as zf:
        names = set(zf.namelist())
        missing = sorted(REQUIRED_OPENXML_PARTS - names)
        slide_parts = sorted(
            n for n in names if n.startswith("ppt/slides/slide") and n.endswith(".xml")
        )
        valid_xml = True
        for name in sorted(names):
            if name.endswith((".xml", ".rels")):
                try:
                    ET.fromstring(zf.read(name))
                except ET.ParseError:
                    valid_xml = False
                    break

    return {
        "valid_zip": True,
        "valid_xml": valid_xml,
        "slide_count": len(slide_parts),
        "part_count": len(names),
        "missing_parts": missing,
    }


def _bench_compact_host_entry(repo_root: Path) -> dict[str, Any]:
    """Benchmark 1: Compact host entry size (<= 1,800 bytes) across standalone path."""
    del repo_root  # setup_host.init_host targets the active BrickAITools toolkit checkout
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp_dir:
        ws = Path(tmp_dir).resolve()
        (ws / "pyproject.toml").write_text('[project]\nname = "demo-host"\n', encoding="utf-8")

        res_default = setup_host.init_host(
            target=ws,
            host="all",
            apply=True,
        )
        res_long = setup_host.init_host(
            target=ws,
            host="all",
            dry_run=True,
            toolkit_dir=STANDALONE_PATH_50,
        )

        entry_files = ("AGENTS.md", "CLAUDE.md", "GEMINI.md")
        file_bytes = {
            name: len((ws / name).read_text(encoding="utf-8").encode("utf-8"))
            for name in entry_files
        }
        config_files = (
            ".mcp.json",
            ".gemini/settings.json",
            ".codex/config.toml",
            "opencode.json",
            ".brickai/config.json",
        )
        configs_present = all((ws / rel).is_file() for rel in config_files)

        full_entry = setup_host.render_entry(res_default["toolkit_dir"], full_index=True)
        compact_entry = res_default["rendered_entry"]
        baseline_tokens = _estimate_tokens(full_entry)
        toolkit_tokens = _estimate_tokens(compact_entry)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    checks = {
        "init_ok": bool(res_default.get("ok")) and bool(res_long.get("ok")),
        "standalone_mode": bool(res_default.get("standalone")) and bool(res_long.get("standalone")),
        "default_path_under_limit": int(res_default.get("entry_bytes", 999999)) <= HOST_ENTRY_MAX_BYTES,
        "path50_under_limit": int(res_long.get("entry_bytes", 999999)) <= HOST_ENTRY_MAX_BYTES,
        "all_entry_files_under_limit": all(size <= HOST_ENTRY_MAX_BYTES for size in file_bytes.values()),
        "mcp_configs_generated": configs_present,
    }
    return _make_benchmark_result(
        bench_id="compact_host_entry",
        name="Compact Host Entry Size",
        workflow="bootstrap.setup_host.init_host",
        duration_ms=elapsed_ms,
        baseline_tokens=baseline_tokens,
        toolkit_tokens=toolkit_tokens,
        threshold={"max_bytes": HOST_ENTRY_MAX_BYTES},
        metrics={
            "default_standalone_bytes": res_default["entry_bytes"],
            "path50_standalone_bytes": res_long["entry_bytes"],
            "full_index_bytes": len(full_entry.encode("utf-8")),
            "host_file_bytes": file_bytes,
            "toolkit_dir_chars": len(res_default["toolkit_dir"]),
        },
        checks=checks,
    )


def _bench_ast_symbol_map(repo_root: Path) -> dict[str, Any]:
    """Benchmark 2: Polyglot AST symbol map on brickai/core/ (>= 40% token reduction)."""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp_dir:
        ws = Path(tmp_dir).resolve()
        src_core = repo_root / "brickai" / "core"
        copied_files = _copy_core_tree(src_core, ws / "brickai" / "core")

        raw_bytes = sum(len(p.read_bytes()) for p in copied_files)
        raw_tokens = sum(_estimate_tokens(p.read_text(encoding="utf-8")) for p in copied_files)

        symbol_map = build_symbol_map(root=ws, max_tokens=100000)
        map_tokens = int(symbol_map["estimated_tokens"])
        reduction = _reduction_percent(raw_tokens, map_tokens)

        poly_dir = Path(tmp_dir).resolve() / "polyglot_probe"
        poly_dir.mkdir(parents=True, exist_ok=True)
        poly_samples = {
            "widget.ts": "export interface Props { id: string; }\nexport function renderCard(p: Props) { return p.id; }\n",
            "server.go": "type Config struct {\n  Port int\n}\nfunc Start(c Config) {}\n",
            "engine.rs": "pub struct Engine {\n  id: u32,\n}\npub async fn tick() {}\n",
            "schema.sql": "CREATE TABLE events (\n  id TEXT PRIMARY KEY\n);\n",
        }
        poly_counts: dict[str, int] = {}
        for fname, content in poly_samples.items():
            fpath = poly_dir / fname
            fpath.write_text(content, encoding="utf-8")
            poly_counts[fname] = len(extract_symbols(fpath))

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    checks = {
        "all_core_files_mapped": (
            symbol_map["total_files"] == len(copied_files)
            and symbol_map["included_files"] == len(copied_files)
            and len(copied_files) > 0
        ),
        "token_reduction_ge_40_pct": reduction >= AST_MIN_REDUCTION_PERCENT,
        "polyglot_languages_parsed": all(count >= 1 for count in poly_counts.values()),
    }
    return _make_benchmark_result(
        bench_id="ast_symbol_map",
        name="Polyglot AST Symbol Map",
        workflow="brickai.core.context_ast.build_symbol_map",
        duration_ms=elapsed_ms,
        baseline_tokens=raw_tokens,
        toolkit_tokens=map_tokens,
        threshold={"min_token_reduction_percent": AST_MIN_REDUCTION_PERCENT},
        metrics={
            "core_files_count": len(copied_files),
            "included_files": symbol_map["included_files"],
            "raw_bytes": raw_bytes,
            "rendered_bytes": len(symbol_map["rendered"].encode("utf-8")),
            "polyglot_symbol_counts": poly_counts,
        },
        checks=checks,
    )


def _bench_scaffolder_fastapi(repo_root: Path) -> dict[str, Any]:
    """Benchmark 3: Scaffolder output token savings for fastapi-service (>= 70%)."""
    del repo_root  # uses packaged scaffolder templates
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp_dir:
        ws = Path(tmp_dir).resolve()
        scaffold_args = {
            "action": "run",
            "template_id": "fastapi-service",
            "config": {
                "name": "orders",
                "prefix": "/orders",
                "description": "Order management API service",
            },
            "out_dir": "services/orders",
        }
        res = run_scaffold(
            template_id=scaffold_args["template_id"],
            config=scaffold_args["config"],
            out_dir=scaffold_args["out_dir"],
            root=ws,
        )
        generated_paths = [Path(p) for p in res.get("files", [])]
        generated_texts = [p.read_text(encoding="utf-8") for p in generated_paths if p.is_file()]
        syntax_valid = len(generated_texts) == 4
        for text in generated_texts:
            try:
                ast.parse(text)
            except SyntaxError:
                syntax_valid = False
                break

        baseline_tokens = sum(_estimate_tokens(text) for text in generated_texts)
        toolkit_tokens = _estimate_tokens(json.dumps(scaffold_args, sort_keys=True))
        reduction = _reduction_percent(baseline_tokens, toolkit_tokens)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    checks = {
        "scaffold_ok": bool(res.get("ok")),
        "autofix_ok": bool((res.get("autofix") or {}).get("ok")),
        "generated_4_files": len(generated_texts) == 4,
        "python_ast_valid": syntax_valid,
        "token_reduction_ge_70_pct": reduction >= SCAFFOLD_MIN_REDUCTION_PERCENT,
    }
    return _make_benchmark_result(
        bench_id="scaffolder_fastapi",
        name="Scaffolder (fastapi-service)",
        workflow="brickai.core.scaffolder.run_scaffold",
        duration_ms=elapsed_ms,
        baseline_tokens=baseline_tokens,
        toolkit_tokens=toolkit_tokens,
        threshold={"min_token_reduction_percent": SCAFFOLD_MIN_REDUCTION_PERCENT},
        metrics={
            "template_id": "fastapi-service",
            "files_created": [p.name for p in generated_paths],
            "generated_chars": sum(len(t) for t in generated_texts),
            "call_payload_chars": len(json.dumps(scaffold_args, sort_keys=True)),
        },
        checks=checks,
    )


def _bench_surgical_patch(repo_root: Path) -> dict[str, Any]:
    """Benchmark 4: Surgical patch (brickai_patch) vs full rewrite (>= 70% savings)."""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp_dir:
        ws = Path(tmp_dir).resolve()
        source_file = repo_root / "brickai" / "core" / "scaffolder.py"
        target = ws / "scaffolder.py"
        original_text = source_file.read_text(encoding="utf-8")
        target.write_text(original_text, encoding="utf-8")

        # Confirm full-rewrite ban triggers on >80-line files.
        ban_res = _call_mcp_tool(
            "brickai_patch",
            {"file_path": "scaffolder.py", "full_content": "x = 1\n", "run_autofix": False},
            root=ws,
        )

        patch_args = {
            "file_path": "scaffolder.py",
            "mode": "search_replace",
            "edits": [
                {
                    "search": '    return step2.strip("_").lower() or "item"',
                    "replace": '    return step2.strip("_").lower() or "resource"',
                }
            ],
        }
        patch_res = _call_mcp_tool("brickai_patch", patch_args, root=ws)

        updated_text = target.read_text(encoding="utf-8")
        syntax_valid = True
        try:
            ast.parse(updated_text)
        except SyntaxError:
            syntax_valid = False

        baseline_tokens = _estimate_tokens(updated_text)
        toolkit_tokens = _estimate_tokens(json.dumps(patch_args, sort_keys=True))
        reduction = _reduction_percent(baseline_tokens, toolkit_tokens)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    checks = {
        "full_rewrite_banned": ban_res.get("ok") is False and ban_res.get("code") == "FULL_REWRITE_BANNED",
        "patch_ok": bool(patch_res.get("ok")),
        "patch_changed_file": bool(patch_res.get("changed")) and 'or "resource"' in updated_text,
        "autofix_ok": bool((patch_res.get("autofix") or {}).get("ok")),
        "python_ast_valid": syntax_valid,
        "token_reduction_ge_70_pct": reduction >= PATCH_MIN_REDUCTION_PERCENT,
    }
    return _make_benchmark_result(
        bench_id="surgical_patch",
        name="Surgical Patch (brickai_patch)",
        workflow="brickai.mcp_server:brickai_patch",
        duration_ms=elapsed_ms,
        baseline_tokens=baseline_tokens,
        toolkit_tokens=toolkit_tokens,
        threshold={"min_token_reduction_percent": PATCH_MIN_REDUCTION_PERCENT},
        metrics={
            "file_lines": len(original_text.splitlines()),
            "edits_applied": patch_res.get("edits_applied", 0),
            "full_rewrite_chars": len(updated_text),
            "patch_payload_chars": len(json.dumps(patch_args, sort_keys=True)),
        },
        checks=checks,
    )


def _bench_web_studio(repo_root: Path) -> dict[str, Any]:
    """Benchmark 5: Web Studio build_site + verify_web_ui(..., strict_design=True)."""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp_dir:
        ws = Path(tmp_dir).resolve()
        src_manifest = repo_root / "evaluation" / "fixtures" / "web-motion-demo" / "site.manifest.json"
        manifest_path = ws / "site.manifest.json"
        manifest_text = src_manifest.read_text(encoding="utf-8")
        manifest_path.write_text(manifest_text, encoding="utf-8")

        dist_dir = ws / "dist"
        audit_dir = ws / "audit"
        build_res = build_site(manifest_path, dist_dir, root=ws)
        verify_res = verify_web_ui(dist_dir, out_dir=audit_dir, root=ws, strict_design=True)

        built_files = [Path(p) for p in build_res.get("files", [])]
        bundle_files_written = len(built_files) == 4 and all(p.is_file() for p in built_files)
        compiled_tokens = sum(
            _estimate_tokens(p.read_text(encoding="utf-8")) for p in built_files if p.is_file()
        )
        manifest_tokens = _estimate_tokens(manifest_text)
        defects = list(verify_res.get("defects", []))
        slop_defects = [d for d in defects if d.get("code") == "AI_SLOP_DETECTED"]

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    checks = {
        "build_ok": bool(build_res.get("ok")),
        "bundle_files_written": bundle_files_written,
        "verify_strict_ok": bool(verify_res.get("ok")),
        "zero_defects": len(defects) == 0,
        "zero_ai_slop_defects": len(slop_defects) == 0,
    }
    return _make_benchmark_result(
        bench_id="web_studio",
        name="Web Studio (Build + Strict Anti-Slop Audit)",
        workflow="brickai.studios.web_builder.build_site + web_auditor.verify_web_ui",
        duration_ms=elapsed_ms,
        baseline_tokens=compiled_tokens,
        toolkit_tokens=manifest_tokens,
        threshold={"strict_design": True, "max_ai_slop_defects": 0, "max_defects": 0},
        metrics={
            "design_preset": build_res.get("design_preset"),
            "verify_mode": verify_res.get("mode"),
            "files_built": [p.name for p in built_files],
            "defect_count": len(defects),
            "ai_slop_defect_count": len(slop_defects),
        },
        checks=checks,
    )


def _bench_presentation_studio(repo_root: Path) -> dict[str, Any]:
    """Benchmark 6: Presentation Studio build_deck + verify_deck + OpenXML .pptx export."""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp_dir:
        ws = Path(tmp_dir).resolve()
        src_manifest = repo_root / "evaluation" / "fixtures" / "deck-studio-demo" / "deck.manifest.json"
        manifest_path = ws / "deck.manifest.json"
        manifest_text = src_manifest.read_text(encoding="utf-8")
        manifest_path.write_text(manifest_text, encoding="utf-8")

        dist_dir = ws / "dist"
        build_res = build_deck(manifest_path, dist_dir, root=ws)
        verify_res = verify_deck(dist_dir, root=ws)
        export_res = export_deck(dist_dir, fmt="pptx", root=ws)

        built_files = [Path(p) for p in build_res.get("files", [])]
        compiled_tokens = sum(
            _estimate_tokens(p.read_text(encoding="utf-8")) for p in built_files if p.is_file()
        )
        manifest_tokens = _estimate_tokens(manifest_text)

        pptx_raw = export_res.get("output_path")
        pptx_path = Path(pptx_raw) if isinstance(pptx_raw, str) else Path("")
        pptx_bytes = pptx_path.stat().st_size if pptx_path.is_file() else 0
        pptx_info = _validate_openxml_pptx(pptx_path)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    checks = {
        "build_ok": bool(build_res.get("ok")),
        "verify_ok": bool(verify_res.get("ok")) and len(verify_res.get("defects", [])) == 0,
        "export_pptx_ok": bool(export_res.get("ok")) and export_res.get("format") == "pptx",
        "pptx_valid_openxml_zip": (
            pptx_info["valid_zip"]
            and pptx_info["valid_xml"]
            and pptx_info["slide_count"] >= 1
            and len(pptx_info["missing_parts"]) == 0
        ),
    }
    return _make_benchmark_result(
        bench_id="presentation_studio",
        name="Presentation Studio (Build + Verify + OpenXML PPTX)",
        workflow="brickai.studios.deck_builder.build_deck + verify_deck + export_deck",
        duration_ms=elapsed_ms,
        baseline_tokens=compiled_tokens,
        toolkit_tokens=manifest_tokens,
        threshold={"pptx_valid_openxml": True, "max_defects": 0},
        metrics={
            "engine": build_res.get("engine"),
            "export_backend": export_res.get("backend"),
            "pptx_bytes": pptx_bytes,
            "pptx_slides": pptx_info["slide_count"],
            "pptx_parts": pptx_info["part_count"],
            "defect_count": len(verify_res.get("defects", [])),
        },
        checks=checks,
    )


def _bench_video_studio(repo_root: Path) -> dict[str, Any]:
    """Benchmark 7: Video Studio build_video + verify_video + subtitles.srt + storyboard.html."""
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp_dir:
        ws = Path(tmp_dir).resolve()
        src_manifest = repo_root / "evaluation" / "fixtures" / "video-studio-demo" / "video.manifest.json"
        manifest_path = ws / "video.manifest.json"
        manifest_text = src_manifest.read_text(encoding="utf-8")
        manifest_path.write_text(manifest_text, encoding="utf-8")

        dist_dir = ws / "dist"
        build_res = build_video(manifest_path, dist_dir, root=ws)
        verify_res = verify_video(dist_dir, root=ws)

        built_files = [Path(p) for p in build_res.get("files", [])]
        compiled_tokens = sum(
            _estimate_tokens(p.read_text(encoding="utf-8")) for p in built_files if p.is_file()
        )
        manifest_tokens = _estimate_tokens(manifest_text)

        srt_path = dist_dir / "subtitles.srt"
        storyboard_path = dist_dir / "storyboard.html"
        srt_exists = srt_path.is_file()
        storyboard_exists = storyboard_path.is_file()
        srt_text = srt_path.read_text(encoding="utf-8") if srt_exists else ""
        storyboard_text = storyboard_path.read_text(encoding="utf-8") if storyboard_exists else ""

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    checks = {
        "build_ok": bool(build_res.get("ok")),
        "verify_ok": bool(verify_res.get("ok")) and len(verify_res.get("defects", [])) == 0,
        "subtitles_srt_valid": srt_exists and "-->" in srt_text,
        "storyboard_html_valid": storyboard_exists and "<html" in storyboard_text.lower(),
    }
    return _make_benchmark_result(
        bench_id="video_studio",
        name="Video Studio (Build + Verify + SRT + Storyboard)",
        workflow="brickai.studios.video_builder.build_video + verify_video",
        duration_ms=elapsed_ms,
        baseline_tokens=compiled_tokens,
        toolkit_tokens=manifest_tokens,
        threshold={"require_subtitles_srt": True, "require_storyboard_html": True, "max_defects": 0},
        metrics={
            "engine": build_res.get("engine"),
            "total_duration_sec": build_res.get("total_duration_sec"),
            "files_built": [p.name for p in built_files],
            "subtitles_bytes": len(srt_text.encode("utf-8")),
            "storyboard_bytes": len(storyboard_text.encode("utf-8")),
            "defect_count": len(verify_res.get("defects", [])),
        },
        checks=checks,
    )


def _bench_content_ingestion(repo_root: Path) -> dict[str, Any]:
    """Benchmark 8: Content Ingestion HTML -> Markdown conversion + secret redaction."""
    del repo_root  # uses self-contained deterministic HTML fixture
    t0 = time.perf_counter()
    with tempfile.TemporaryDirectory() as tmp_dir:
        ws = Path(tmp_dir).resolve()
        fake_openai = "sk-proj-" + "1234567890abcdef123456"
        fake_github = "ghp_" + "abcdefghijklmnop123456"
        fake_aws = "AKIA" + "IOSFODNN7EXAMPLE"
        fake_bearer = "bench_secret_bearer_" + "token_42"
        fake_script_token = "script_only_token_" + "xyz987"
        secrets = (fake_openai, fake_github, fake_aws, fake_bearer, fake_script_token)

        css_pad = "\n".join(f"  .nav-item-{i} {{ margin: {i}px; padding: {i}px; }}" for i in range(12))
        nav_links = " | ".join(f'<a href="/nav-{i}">Nav Item {i}</a>' for i in range(12))
        html_doc = (
            "<!doctype html>\n"
            "<html>\n"
            "<head>\n"
            "  <title>Gateway Integration Guide</title>\n"
            f"  <style>\n{css_pad}\n  </style>\n"
            f'  <script>window.__BOOT_TOKEN__ = "{fake_script_token}";</script>\n'
            "</head>\n"
            "<body>\n"
            f"  <nav>{nav_links}</nav>\n"
            "  <main>\n"
            "    <h1>Gateway Integration Guide</h1>\n"
            '    <p>Configure <a href="https://example.com/spec">API Spec</a> with <code>brickai ingest</code>.</p>\n'
            "    <h2>Credentials</h2>\n"
            "    <ul>\n"
            f"      <li>OpenAI Key: {fake_openai}</li>\n"
            f"      <li>GitHub PAT: {fake_github}</li>\n"
            f"      <li>AWS Access Key: {fake_aws}</li>\n"
            f"      <li>Header: Authorization: Bearer {fake_bearer}</li>\n"
            "    </ul>\n"
            '    <pre><code class="language-python">def verify_health():\n    return {"status": "ok"}\n</code></pre>\n'
            "  </main>\n"
            "</body>\n"
            "</html>\n"
        )
        html_file = ws / "guide.html"
        html_file.write_text(html_doc, encoding="utf-8")

        res = ingest_source("guide.html", out_path="ingested/guide.md", root=ws)
        markdown = str(res.get("markdown", ""))
        out_path = Path(res["out_path"]) if res.get("out_path") else None
        out_exists = out_path is not None and out_path.is_file()
        written_md = out_path.read_text(encoding="utf-8") if out_exists else ""

        baseline_tokens = _estimate_tokens(html_doc)
        toolkit_tokens = _estimate_tokens(markdown)

    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    no_secret_leaks = all(secret not in markdown and secret not in written_md for secret in secrets)
    checks = {
        "ingest_ok": bool(res.get("ok")),
        "markdown_written": out_exists and written_md.rstrip("\n") == markdown.rstrip("\n"),
        "boilerplate_stripped": "Nav Item 0" not in markdown and "__BOOT_TOKEN__" not in markdown,
        "markdown_structure_preserved": (
            "# Gateway Integration Guide" in markdown
            and "[API Spec](https://example.com/spec)" in markdown
            and "```python" in markdown
        ),
        "secrets_redacted": no_secret_leaks and markdown.count("[REDACTED]") >= 4,
    }
    return _make_benchmark_result(
        bench_id="content_ingestion",
        name="Content Ingestion (HTML -> Markdown + Redaction)",
        workflow="brickai.core.ingest.ingest_source",
        duration_ms=elapsed_ms,
        baseline_tokens=baseline_tokens,
        toolkit_tokens=toolkit_tokens,
        threshold={"require_secret_redaction": True, "zero_secret_leaks": True},
        metrics={
            "backend": res.get("backend"),
            "html_bytes": len(html_doc.encode("utf-8")),
            "markdown_bytes": len(markdown.encode("utf-8")),
            "redacted_marker_count": markdown.count("[REDACTED]"),
            "secrets_tested": len(secrets),
        },
        checks=checks,
    )


_BENCHMARK_RUNNERS: tuple[Callable[[Path], dict[str, Any]], ...] = (
    _bench_compact_host_entry,
    _bench_ast_symbol_map,
    _bench_scaffolder_fastapi,
    _bench_surgical_patch,
    _bench_web_studio,
    _bench_presentation_studio,
    _bench_video_studio,
    _bench_content_ingestion,
)


def run_v3_benchmarks(root: Path | None = None, write_artifact: bool = False) -> dict[str, Any]:
    """Run all 8 deterministic BrickAITools v3 benchmarks in isolated temp workspaces."""
    resolved_root = Path(root).resolve() if root is not None else ROOT
    benchmarks = [runner(resolved_root) for runner in _BENCHMARK_RUNNERS]

    total = len(benchmarks)
    passed = sum(1 for item in benchmarks if item["ok"])
    all_ok = passed == total

    token_rows = [
        item
        for item in benchmarks
        if item["baseline_tokens"] is not None
        and item["toolkit_tokens"] is not None
        and item["token_reduction_percent"] is not None
    ]
    total_baseline_tokens = sum(int(item["baseline_tokens"]) for item in token_rows)
    total_toolkit_tokens = sum(int(item["toolkit_tokens"]) for item in token_rows)
    avg_reduction = (
        round(sum(float(item["token_reduction_percent"]) for item in token_rows) / len(token_rows), 2)
        if token_rows
        else 0.0
    )
    aggregate_reduction = _reduction_percent(total_baseline_tokens, total_toolkit_tokens)

    by_id = {item["id"]: item for item in benchmarks}
    token_thresholds_passed = bool(
        by_id["compact_host_entry"]["ok"]
        and float(by_id["ast_symbol_map"]["token_reduction_percent"] or 0.0) >= AST_MIN_REDUCTION_PERCENT
        and float(by_id["scaffolder_fastapi"]["token_reduction_percent"] or 0.0)
        >= SCAFFOLD_MIN_REDUCTION_PERCENT
        and float(by_id["surgical_patch"]["token_reduction_percent"] or 0.0)
        >= PATCH_MIN_REDUCTION_PERCENT
    )
    quality_gates_passed = all(
        by_id[key]["ok"]
        for key in ("web_studio", "presentation_studio", "video_studio", "content_ingestion")
    )

    artifact_path: Path | None = None
    if write_artifact:
        artifact_path = resolved_root / "evaluation" / "runs" / "v3_benchmark_results.json"
        artifact_path.parent.mkdir(parents=True, exist_ok=True)

    result: dict[str, Any] = {
        "schema_version": "3.0",
        "python_version": platform.python_version(),
        "root": str(resolved_root),
        "ok": all_ok,
        "passed": passed,
        "total": total,
        "benchmarks": benchmarks,
        "summary": {
            "ok": all_ok,
            "passed": passed,
            "total": total,
            "token_benchmarks_count": len(token_rows),
            "total_baseline_tokens": total_baseline_tokens,
            "total_toolkit_tokens": total_toolkit_tokens,
            "aggregate_token_reduction_percent": aggregate_reduction,
            "average_token_reduction_percent": avg_reduction,
            "token_thresholds_passed": token_thresholds_passed,
            "quality_gates_passed": quality_gates_passed,
            "total_duration_ms": round(sum(float(item["duration_ms"]) for item in benchmarks), 2),
            "token_estimator": "chars_div_4 (aligned with brickai.core.context_ast._estimate_tokens)",
            "artifact_path": str(artifact_path) if artifact_path is not None else None,
        },
    }

    if artifact_path is not None:
        artifact_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    return result


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for running the v3 benchmark suite."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=None, help="BrickAITools repository root")
    parser.add_argument(
        "--write-artifact",
        action="store_true",
        help="Write JSON report to evaluation/runs/v3_benchmark_results.json",
    )
    parser.add_argument("--json", action="store_true", help="Print full JSON report")
    args = parser.parse_args(argv)

    report = run_v3_benchmarks(root=args.root, write_artifact=args.write_artifact)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for item in report["benchmarks"]:
            status = "PASS" if item["ok"] else "FAIL"
            red = (
                f"{item['token_reduction_percent']}%"
                if item["token_reduction_percent"] is not None
                else "n/a"
            )
            print(f"[{status}] {item['id']}: reduction={red}, duration_ms={item['duration_ms']}")
        print(
            f"Summary: {report['passed']}/{report['total']} passed, "
            f"aggregate_reduction={report['summary']['aggregate_token_reduction_percent']}%"
        )
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
