"""End-to-end integration tests for external projects using BrickAITools."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from bootstrap import setup_host

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_HOST_FILES = (
    "AGENTS.md",
    "CLAUDE.md",
    "GEMINI.md",
    ".mcp.json",
    ".gemini/settings.json",
    ".codex/config.toml",
    "opencode.json",
    ".brickai/config.json",
)

EXPECTED_MCP_TOOLS = {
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


def _create_external_project(project_dir: Path) -> None:
    resolved = project_dir.resolve()
    assert not resolved.is_relative_to(ROOT), f"{resolved} must be outside {ROOT}"

    (project_dir / "package.json").write_text(
        json.dumps(
            {
                "name": "external-sample-app",
                "version": "1.0.0",
                "dependencies": {"react": "^18.3.0", "tailwindcss": "^3.4.0"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (project_dir / "app.py").write_text(
        '"""External project module."""\n\n\n'
        "def compute_invoice_total(unit_price: float, quantity: int) -> float:\n"
        '    """Calculate line-item total."""\n'
        "    return round(unit_price * quantity, 2)\n",
        encoding="utf-8",
    )
    (project_dir / "README.md").write_text(
        "# External Sample App\n\nStandalone project outside BrickAITools.\n",
        encoding="utf-8",
    )


def _run_mcp_subprocess(
    server_cfg: dict,
    cwd: Path,
    requests: list[dict],
) -> list[dict]:
    cmd = [server_cfg["command"], *server_cfg["args"]]
    env = dict(os.environ)
    env.update(server_cfg.get("env", {}))

    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        payload = "".join(json.dumps(req) + "\n" for req in requests).encode("utf-8")
        out_data, err_data = proc.communicate(input=payload, timeout=15)
    finally:
        if proc.poll() is None:
            proc.kill()

    assert proc.returncode == 0, (
        f"MCP subprocess failed: {err_data.decode('utf-8', errors='replace')}"
    )
    lines = [line for line in out_data.decode("utf-8").splitlines() if line.strip()]
    return [json.loads(line) for line in lines]


def _parse_tool_payload(response: dict) -> tuple[dict, dict]:
    assert "result" in response, f"Unexpected JSON-RPC response: {response}"
    result = response["result"]
    text = result["content"][0]["text"]
    return result, json.loads(text)


def _verify_mcp_roundtrip(server_cfg: dict, project_dir: Path, task_id: str) -> None:
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "clientInfo": {"name": "external-e2e"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "brickai_detect_stack", "arguments": {}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "brickai_get_symbol_map", "arguments": {"max_tokens": 2000}},
        },
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {
                "name": "brickai_checkpoint",
                "arguments": {
                    "action": "save",
                    "task_id": task_id,
                    "spec_approved": True,
                    "spec_summary": "External project end-to-end check",
                    "phase": "verify",
                    "status": "in_progress",
                },
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {
                "name": "brickai_checkpoint",
                "arguments": {"action": "load", "task_id": task_id},
            },
        },
    ]

    responses = _run_mcp_subprocess(server_cfg, project_dir, requests)
    assert [resp["id"] for resp in responses] == [1, 2, 3, 4, 5, 6]

    init_res = responses[0]["result"]
    assert init_res["protocolVersion"] == "2024-11-05"
    assert init_res["serverInfo"]["name"] == "brickai"
    assert "tools" in init_res["capabilities"]

    tools = responses[1]["result"]["tools"]
    assert len(tools) == 27
    assert {tool["name"] for tool in tools} == EXPECTED_MCP_TOOLS

    stack_res, stack_payload = _parse_tool_payload(responses[2])
    assert stack_res["isError"] is False
    assert stack_payload["ok"] is True
    assert Path(stack_payload["root"]).resolve() == project_dir.resolve()
    assert "python" in stack_payload["languages"]
    assert "javascript" in stack_payload["languages"]
    assert "react" in stack_payload["frameworks"]
    assert "tailwindcss" in stack_payload["frameworks"]
    assert "mcp" in stack_payload["infra"]

    sym_res, sym_payload = _parse_tool_payload(responses[3])
    assert sym_res["isError"] is False
    assert sym_payload["ok"] is True
    assert "compute_invoice_total" in sym_payload["rendered"]
    assert "app.py" in sym_payload["rendered"]
    assert "mcp_server.py" not in sym_payload["rendered"]

    save_res, save_payload = _parse_tool_payload(responses[4])
    assert save_res["isError"] is False
    assert save_payload["ok"] is True
    assert save_payload["action"] == "save"
    assert save_payload["checkpoint"]["spec_approved"] is True
    assert (project_dir / ".brickai" / "checkpoints" / f"{task_id}.json").is_file()

    load_res, load_payload = _parse_tool_payload(responses[5])
    assert load_res["isError"] is False
    assert load_payload["ok"] is True
    assert load_payload["action"] == "load"
    assert load_payload["found"] is True
    assert load_payload["checkpoint"]["task_id"] == task_id
    assert load_payload["checkpoint"]["spec_approved"] is True
    assert load_payload["checkpoint"]["spec_summary"] == "External project end-to-end check"


def test_compact_template_size_and_mcp_triggers() -> None:
    path_50 = "/opt/workspaces/org/external-toolkits/BrickAITools"
    assert len(path_50) == 50

    for toolkit_path in ("BrickAITools", ROOT.as_posix(), path_50):
        rendered = setup_host.render_entry(toolkit_path)
        size_bytes = len(rendered.encode("utf-8"))
        assert size_bytes <= 1800, f"{toolkit_path} rendered to {size_bytes} bytes (> 1800)"
        assert "\n\nFor official documentation" in rendered
        web_section = rendered.split("\n\nFor official documentation", 1)[1]
        assert "--detect-tool-version opencode" in web_section
        for trigger in (
            "ADR-0015",
            "Spec-Gate",
            "brickai_get_symbol_map",
            "brickai_ingest",
            "brickai_scaffold",
            "brickai_patch",
            "brickai_checkpoint",
            "brickai_verify_web_ui",
            "--strict-design",
            "brickai_build_presentation",
            "brickai_build_video",
        ):
            assert trigger in rendered, f"Missing {trigger!r} in compact host entry"


def test_external_project_init_host_and_mcp_e2e(tmp_path: Path) -> None:
    _create_external_project(tmp_path)

    res = setup_host.init_host(target=tmp_path, host="all", apply=True)
    assert res["ok"] is True
    assert res["dry_run"] is False
    assert res["standalone"] is True
    assert res["entry_bytes"] <= 1800
    assert res["toolkit_dir"] == ROOT.as_posix()

    for rel_path in EXPECTED_HOST_FILES:
        file_path = tmp_path / rel_path
        assert file_path.is_file(), f"Missing generated host file: {rel_path}"

    for entry_name in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
        entry_text = (tmp_path / entry_name).read_text(encoding="utf-8")
        assert len(entry_text.encode("utf-8")) <= 1800
        assert "<!-- BEGIN BrickAITools -->" in entry_text
        assert "brickai_get_symbol_map" in entry_text
        assert "brickai_checkpoint" in entry_text

    mcp_json = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    server_cfg = mcp_json["mcpServers"]["brickai"]
    assert server_cfg["args"][-4:] == ["mcp", "serve", "--root", "."]

    gemini_json = json.loads((tmp_path / ".gemini" / "settings.json").read_text(encoding="utf-8"))
    assert gemini_json["mcpServers"]["brickai"] == server_cfg

    codex_toml = (tmp_path / ".codex" / "config.toml").read_text(encoding="utf-8")
    assert "[mcp_servers.brickai]" in codex_toml
    assert json.dumps(server_cfg["command"]) in codex_toml

    opencode_json = json.loads((tmp_path / "opencode.json").read_text(encoding="utf-8"))
    assert opencode_json["mcp"]["brickai"]["command"] == [
        server_cfg["command"],
        *server_cfg["args"],
    ]

    brickai_cfg = json.loads((tmp_path / ".brickai" / "config.json").read_text(encoding="utf-8"))
    assert brickai_cfg["schema_version"] == "2.0"
    assert brickai_cfg["mcp_server"]["command"] == server_cfg["command"]
    assert brickai_cfg["mcp_server"]["args"] == server_cfg["args"]

    _verify_mcp_roundtrip(server_cfg, tmp_path, "ext-e2e-1")


def test_external_project_python_module_fallback_mcp_e2e(tmp_path: Path) -> None:
    _create_external_project(tmp_path)

    with patch.object(setup_host.shutil, "which", return_value=None):
        res = setup_host.init_host(target=tmp_path, host="all", apply=True)

    assert res["standalone"] is True
    assert res["entry_bytes"] <= 1800

    mcp_json = json.loads((tmp_path / ".mcp.json").read_text(encoding="utf-8"))
    server_cfg = mcp_json["mcpServers"]["brickai"]
    assert server_cfg["command"] == sys.executable
    assert server_cfg["args"] == ["-m", "brickai.cli", "mcp", "serve", "--root", "."]
    assert server_cfg["env"] == {"PYTHONPATH": str(ROOT)}

    _verify_mcp_roundtrip(server_cfg, tmp_path, "ext-fallback-1")
