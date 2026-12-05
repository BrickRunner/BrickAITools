# Cline MCP adapter

Connect BrickAITools' native 12-tool stdio MCP server (`brickai mcp serve`) to Cline via `.cline/mcp_settings.json`.

## Configuration

Add the `brickai` server entry to `.cline/mcp_settings.json`, pinning `--root` to the target project workspace:

```json
{
  "mcpServers": {
    "brickai": {
      "command": "brickai",
      "args": ["mcp", "serve", "--root", "/absolute/path/to/workspace"],
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

If running from an uninstalled checkout without `brickai` on `PATH`, use `python3` with `PYTHONPATH` pointing to the BrickAITools repository and `args: ["-m", "brickai.cli", "mcp", "serve", "--root", "/absolute/path/to/workspace"]`.

## Notes

- `--root` enforces workspace path confinement inside [`brickai/mcp_server.py`](../../../brickai/mcp_server.py).
- Leave `autoApprove` empty until you have reviewed mutating tools (`brickai_scaffold`, `brickai_patch`, `brickai_checkpoint`).
- All 12 control-plane tools (`brickai_detect_stack`, `brickai_get_symbol_map`, `brickai_scaffold`, `brickai_patch`, `brickai_search_official_docs`, `brickai_verify_claim`, `brickai_route_model`, `brickai_memory_query`, `brickai_audit_security`, `brickai_verify_web_ui`, `brickai_build_presentation`, `brickai_checkpoint`) communicate over JSON-RPC 2.0 stdio.
- For general host instruction setup, see [setup](../../AGENT_SETUP.md). State: documented; live Cline client execution not tested in this environment.
