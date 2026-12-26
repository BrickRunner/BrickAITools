"""Tests for brickai.mcp_server (JSON-RPC 2.0 MCP control plane)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import types
from pathlib import Path
from unittest.mock import patch

from brickai.mcp_server import TOOLS, handle_request, serve_stdio

ROOT = Path(__file__).resolve().parents[1]


def _call_tool(name: str, arguments: dict, *, root: Path | None = None, req_id: int = 1) -> tuple[dict, dict]:
    resp = handle_request(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
        root=root,
    )
    assert resp is not None
    assert "result" in resp
    text = resp["result"]["content"][0]["text"]
    return resp["result"], json.loads(text)


def test_initialize_notifications_ping_and_tools_list() -> None:
    init_resp = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2024-11-05", "clientInfo": {"name": "pytest"}},
        }
    )
    assert init_resp is not None
    assert init_resp["result"]["protocolVersion"] == "2024-11-05"
    assert init_resp["result"]["serverInfo"]["name"] == "brickai"
    assert "tools" in init_resp["result"]["capabilities"]

    notif_resp = handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert notif_resp is None

    ping_resp = handle_request({"jsonrpc": "2.0", "id": 2, "method": "ping"})
    assert ping_resp == {"jsonrpc": "2.0", "id": 2, "result": {}}

    list_resp = handle_request({"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    assert list_resp is not None
    listed = list_resp["result"]["tools"]
    assert len(listed) == 27
    assert len(TOOLS) == 27

    expected_names = {
        "brickai_detect_stack",
        "brickai_get_symbol_map",
        "brickai_scaffold",
        "brickai_patch",
        "brickai_search_official_docs",
        "brickai_verify_claim",
        "brickai_route_model",
        "brickai_memory_query",
        "brickai_audit_security",
        "brickai_verify_web_ui",
        "brickai_build_presentation",
        "brickai_build_video",
        "brickai_checkpoint",
        "brickai_ingest",
        "brickai_review_pr",
        "brickai_run_workflow",
        "brickai_doctor",
        "brickai_sandbox_run",
        "brickai_kpi_report",
        "brickai_spec_init",
        "brickai_design_brief",
        "brickai_devops_status",
        "brickai_devops_scan",
        "brickai_devops_maturity",
        "brickai_devops_plan_workflow",
        "brickai_devops_validate_workflow",
        "brickai_devops_diagnose",
    }
    listed_names = {tool["name"] for tool in listed}
    assert "brickai_build_video" in listed_names
    assert "brickai_ingest" in listed_names
    assert listed_names == expected_names
    for tool in listed:
        assert isinstance(tool["description"], str) and tool["description"]
        assert isinstance(tool["inputSchema"], dict)
        assert tool["inputSchema"]["type"] == "object"


def test_protocol_errors() -> None:
    unknown_tool = handle_request(
        {
            "jsonrpc": "2.0",
            "id": 10,
            "method": "tools/call",
            "params": {"name": "does_not_exist", "arguments": {}},
        }
    )
    assert unknown_tool is not None
    assert unknown_tool["error"]["code"] == -32602

    unknown_method = handle_request({"jsonrpc": "2.0", "id": 11, "method": "resources/list"})
    assert unknown_method is not None
    assert unknown_method["error"]["code"] == -32601

    bad_ver = handle_request({"jsonrpc": "1.0", "id": 12, "method": "ping"})
    assert bad_ver is not None
    assert bad_ver["error"]["code"] == -32600


def test_detect_stack_symbol_map_scaffold_and_patch(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = ["fastapi", "pytest"]\n',
        encoding="utf-8",
    )
    (tmp_path / "package.json").write_text(
        json.dumps({"dependencies": {"react": "^18.0.0", "three": "^0.160.0"}}),
        encoding="utf-8",
    )
    (tmp_path / "Dockerfile").write_text("FROM python:3.11-slim\n", encoding="utf-8")
    (tmp_path / ".github" / "workflows").mkdir(parents=True)
    (tmp_path / ".github" / "workflows" / "ci.yml").write_text("name: ci\n", encoding="utf-8")
    (tmp_path / "app.py").write_text(
        "def greet(name: str) -> str:\n    return f'hello {name}'\n",
        encoding="utf-8",
    )

    _, stack = _call_tool("brickai_detect_stack", {}, root=tmp_path)
    assert stack["ok"] is True
    assert "python" in stack["languages"]
    assert "javascript" in stack["languages"]
    assert "fastapi" in stack["frameworks"]
    assert "react" in stack["frameworks"]
    assert "threejs" in stack["frameworks"]
    assert "docker" in stack["infra"]
    assert "github-actions" in stack["infra"]
    assert "software-engineering" in stack["recommended_domain_packs"]
    assert "design-ux" in stack["recommended_domain_packs"]
    assert "devops-cloud" in stack["recommended_domain_packs"]

    _, sym_map = _call_tool("brickai_get_symbol_map", {"max_tokens": 2000}, root=tmp_path)
    assert sym_map["ok"] is True
    assert "def greet" in sym_map["rendered"]

    _, scaf_list = _call_tool("brickai_scaffold", {"action": "list"}, root=tmp_path)
    assert scaf_list["ok"] is True
    assert scaf_list["count"] == 5

    _, scaf_run = _call_tool(
        "brickai_scaffold",
        {"template_id": "fastapi-service", "config": {"name": "orders"}, "out_dir": "svc"},
        root=tmp_path,
    )
    assert scaf_run["ok"] is True
    assert (tmp_path / "svc" / "router.py").is_file()

    _, patched = _call_tool(
        "brickai_patch",
        {
            "file_path": "app.py",
            "edits": [{"search": "hello {name}", "replace": "hi {name}"}],
            "run_autofix": False,
        },
        root=tmp_path,
    )
    assert patched["ok"] is True
    assert "hi {name}" in (tmp_path / "app.py").read_text(encoding="utf-8")

    large = tmp_path / "big.py"
    large.write_text("\n".join(f"v_{i} = {i}" for i in range(90)) + "\n", encoding="utf-8")
    res_ban, banned = _call_tool(
        "brickai_patch",
        {"file_path": "big.py", "full_content": "v_0 = 1\n"},
        root=tmp_path,
    )
    assert res_ban["isError"] is True
    assert banned["code"] == "FULL_REWRITE_BANNED"


def test_docs_search_cache_and_verify_claim(tmp_path: Path) -> None:
    html_file = tmp_path / "doc.html"
    html_file.write_text(
        "<html><body><main><p>FastAPI 0.115 supports Annotated dependencies cleanly.</p></main></body></html>",
        encoding="utf-8",
    )

    _, offline_docs = _call_tool(
        "brickai_search_official_docs",
        {"task": "Find official FastAPI security docs", "offline": True},
        root=tmp_path,
    )
    assert offline_docs["ok"] is True
    assert offline_docs["cached"] is False
    assert offline_docs["status"] == "offline_needs_sources"

    fake_live = {
        "task": "Find official FastAPI security docs",
        "internet_needed": True,
        "offline": False,
        "status": "source_checked_claim_unverified",
        "checked_live": True,
        "checked_url": "https://fastapi.tiangolo.com/tutorial/security/",
    }
    with patch("brickai.mcp_server.task_sources.investigate", return_value=fake_live) as mocked:
        _, first = _call_tool(
            "brickai_search_official_docs",
            {"task": "Find official FastAPI security docs", "offline": False},
            root=tmp_path,
        )
        assert first["ok"] is True
        assert first["cached"] is False
        assert first["checked_live"] is True
        assert mocked.call_count == 1

        _, second = _call_tool(
            "brickai_search_official_docs",
            {"task": "Find official FastAPI security docs", "offline": False},
            root=tmp_path,
        )
        assert second["ok"] is True
        assert second["cached"] is True
        assert second["checked_url"] == "https://fastapi.tiangolo.com/tutorial/security/"
        assert mocked.call_count == 1

    _, claim_res = _call_tool(
        "brickai_verify_claim",
        {
            "local_file": "doc.html",
            "quote": "supports Annotated dependencies",
            "records": [
                {
                    "topic": "fastapi",
                    "claim": "supports Annotated dependencies",
                    "url": "https://fastapi.tiangolo.com/",
                    "verified_at": "2026-12-01",
                },
                {
                    "topic": "fastapi",
                    "claim": "supports Annotated dependencies",
                    "url": "https://github.com/fastapi/fastapi",
                    "verified_at": "2026-12-01",
                },
            ],
        },
        root=tmp_path,
    )
    assert claim_res["ok"] is True
    assert claim_res["quote_status"] == "found_in_local_source"
    assert claim_res["evidence_assessment"]["status"] == "consistent_unverified"


def test_route_memory_audit_checkpoint_and_studio_modules(tmp_path: Path) -> None:
    _, route = _call_tool(
        "brickai_route_model",
        {"task": "Implement authentication architecture", "agent": "claude", "requires_vision": True},
        root=tmp_path,
    )
    assert route["ok"] is True
    assert route["architect_model"]["tier"] == "deep"
    assert route["editor_model"]["tier"] == "fast"
    assert route["vision_critic_model"]["role"] == "vision_critic"

    # Memory alias brickai_memory_record + brickai_memory_query + prune
    _, rec = _call_tool(
        "brickai_memory_record",
        {
            "kind": "adr",
            "title": "ADR 0015 token sk-proj-secret1234567890abcd",
            "content": "Use brickai_patch for edits",
            "tags": ["adr", "mcp"],
        },
        root=tmp_path,
    )
    assert rec["ok"] is True
    assert "sk-proj-secret1234567890abcd" not in rec["record"]["title"]

    _, qry = _call_tool(
        "brickai_memory_query",
        {"query": "brickai_patch", "kind": "adr"},
        root=tmp_path,
    )
    assert qry["ok"] is True
    assert qry["count"] == 1

    _, prn = _call_tool("brickai_memory_query", {"action": "prune"}, root=tmp_path)
    assert prn["ok"] is True
    assert prn["deleted"] == 0

    # Security audit
    (tmp_path / "clean.py").write_text("def ok():\n    return 1\n", encoding="utf-8")
    _, audit = _call_tool("brickai_audit_security", {"path": "."}, root=tmp_path)
    assert audit["ok"] is True
    assert audit["scanners"]["builtin"]["status"] == "clean"

    # Checkpoint save/load/list
    _, cp_save = _call_tool(
        "brickai_checkpoint",
        {"action": "save", "task_id": "mcp-cp-1", "spec_approved": True, "phase": "verify"},
        root=tmp_path,
    )
    assert cp_save["ok"] is True
    _, cp_load = _call_tool(
        "brickai_checkpoint",
        {"action": "load", "task_id": "mcp-cp-1"},
        root=tmp_path,
    )
    assert cp_load["found"] is True
    assert cp_load["checkpoint"]["spec_approved"] is True
    _, cp_list = _call_tool("brickai_checkpoint", {"action": "list"}, root=tmp_path)
    assert cp_list["count"] == 1

    # Content ingestion (local HTML -> MD + out_path + SSRF rejection)
    (tmp_path / "sample.html").write_text(
        "<html><head><title>MCP Ingest</title></head>"
        "<body><nav>Menu</nav><h1>Hello MCP</h1><p>Token sk-proj-1234567890abcdef123456</p></body></html>",
        encoding="utf-8",
    )
    ing_res, ing_payload = _call_tool(
        "brickai_ingest",
        {"source": "sample.html", "out_path": "docs/sample.md", "max_chars": 500},
        root=tmp_path,
    )
    assert ing_res["isError"] is False
    assert ing_payload["ok"] is True
    assert ing_payload["backend"] == "stdlib-html"
    assert "# Hello MCP" in ing_payload["markdown"]
    assert "Menu" not in ing_payload["markdown"]
    assert "sk-proj-1234567890abcdef123456" not in ing_payload["markdown"]
    assert (tmp_path / "docs" / "sample.md").is_file()

    ssrf_res, ssrf_payload = _call_tool(
        "brickai_ingest",
        {"source": "http://127.0.0.1/admin"},
        root=tmp_path,
    )
    assert ssrf_res["isError"] is True
    assert ssrf_payload["ok"] is False
    assert ssrf_payload["code"] == "BLOCKED_IP_ADDRESS"

    # Phase 3/4 modules absent -> structured NOT_AVAILABLE error
    with patch.dict(
        sys.modules,
        {"brickai.studios.web_auditor": None, "brickai.studios.deck_builder": None},
    ):
        web_res, web_payload = _call_tool("brickai_verify_web_ui", {"url": "http://127.0.0.1:3000"}, root=tmp_path)
        assert web_res["isError"] is True
        assert web_payload["code"] == "NOT_AVAILABLE"

        deck_res, deck_payload = _call_tool("brickai_build_presentation", {"engine": "slidev"}, root=tmp_path)
        assert deck_res["isError"] is True
        assert deck_payload["code"] == "NOT_AVAILABLE"

    # Phase 3/4 modules dynamically present -> delegates cleanly
    fake_auditor = types.ModuleType("brickai.studios.web_auditor")
    fake_auditor.verify_web_ui = lambda url=None, root=None: {"ok": True, "url": url, "root": str(root)}  # type: ignore[attr-defined]
    fake_deck = types.ModuleType("brickai.studios.deck_builder")
    fake_deck.build_deck = lambda engine=None, root=None: {"ok": True, "engine": engine}  # type: ignore[attr-defined]
    with patch.dict(
        sys.modules,
        {"brickai.studios.web_auditor": fake_auditor, "brickai.studios.deck_builder": fake_deck},
    ):
        web_ok, web_ok_payload = _call_tool(
            "brickai_verify_web_ui", {"url": "http://127.0.0.1:3000"}, root=tmp_path
        )
        assert web_ok["isError"] is False
        assert web_ok_payload["url"] == "http://127.0.0.1:3000"

        deck_ok, deck_ok_payload = _call_tool(
            "brickai_build_presentation", {"engine": "marp"}, root=tmp_path
        )
        assert deck_ok["isError"] is False
        assert deck_ok_payload["engine"] == "marp"


def test_serve_stdio_content_length_framing(tmp_path: Path) -> None:
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    raw_in = b"".join(
        f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body
        for body in (json.dumps(m).encode("utf-8") for m in messages)
    )
    in_buf = io.BytesIO(raw_in)
    out_buf = io.BytesIO()

    rc = serve_stdio(root=tmp_path, stdin=in_buf, stdout=out_buf)
    assert rc == 0

    out_bytes = out_buf.getvalue()
    parsed_responses: list[dict] = []
    pos = 0
    while pos < len(out_bytes):
        header_end = out_bytes.index(b"\r\n\r\n", pos)
        header = out_bytes[pos:header_end].decode("ascii")
        assert header.lower().startswith("content-length:")
        length = int(header.split(":", 1)[1].strip())
        body_start = header_end + 4
        parsed_responses.append(json.loads(out_bytes[body_start : body_start + length].decode("utf-8")))
        pos = body_start + length

    assert [resp["id"] for resp in parsed_responses] == [1, 2]
    assert len(parsed_responses[1]["result"]["tools"]) == 27


def test_stdio_subprocess_smoke(tmp_path: Path) -> None:
    (tmp_path / "main.py").write_text("def run():\n    return 42\n", encoding="utf-8")
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT)

    proc = subprocess.Popen(
        [sys.executable, "-m", "brickai.cli", "mcp", "serve", "--root", str(tmp_path)],
        cwd=str(ROOT),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        assert proc.stdin is not None and proc.stdout is not None
        reqs = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "brickai_detect_stack", "arguments": {}}},
        ]
        stdin_payload = "".join(json.dumps(req) + "\n" for req in reqs).encode("utf-8")
        out_data, err_data = proc.communicate(input=stdin_payload, timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()

    assert proc.returncode == 0, f"stderr: {err_data.decode('utf-8', errors='replace')}"
    lines = [line for line in out_data.decode("utf-8").splitlines() if line.strip()]
    assert len(lines) == 4  # notification produced no output
    responses = [json.loads(line) for line in lines]
    assert [r["id"] for r in responses] == [1, 2, 3, 4]
    assert len(responses[2]["result"]["tools"]) == 27
    stack_payload = json.loads(responses[3]["result"]["content"][0]["text"])
    assert stack_payload["ok"] is True
    assert "python" in stack_payload["languages"]
