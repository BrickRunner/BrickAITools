# Block Goose MCP adapter

Connect BrickAITools' native 12-tool stdio MCP server (`brickai mcp serve`) to Block Goose via `~/.config/goose/config.yaml`.

## Configuration

Register `brickai` under `extensions` in `~/.config/goose/config.yaml`, pinning `--root` to the target project workspace:

```yaml
extensions:
  brickai:
    enabled: true
    type: stdio
    name: brickai
    cmd: brickai
    args:
      - mcp
      - serve
      - --root
      - /absolute/path/to/workspace
    timeout: 300
```

If running from an uninstalled checkout without `brickai` on `PATH`, set `cmd: python3`, pass `PYTHONPATH=/absolute/path/to/BrickAITools` in `envs`, and use `args: ["-m", "brickai.cli", "mcp", "serve", "--root", "/absolute/path/to/workspace"]`.

## Notes

- `--root` enforces workspace path confinement inside [`brickai/mcp_server.py`](../../../brickai/mcp_server.py).
- Exposed tools over JSON-RPC 2.0 stdio: `brickai_detect_stack`, `brickai_get_symbol_map`, `brickai_scaffold`, `brickai_patch`, `brickai_search_official_docs`, `brickai_verify_claim`, `brickai_route_model`, `brickai_memory_query`, `brickai_audit_security`, `brickai_verify_web_ui`, `brickai_build_presentation`, and `brickai_checkpoint`.
- For general host instruction setup, see [setup](../../AGENT_SETUP.md). State: documented; live Block Goose client execution not tested in this environment.
