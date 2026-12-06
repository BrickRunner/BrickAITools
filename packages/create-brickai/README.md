# create-brickai

Zero-dependency Node ESM initializer for **BrickAITools** — bootstrap host agent instructions (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`), auto-detected domain packs, and MCP server wiring (`.mcp.json`, `.gemini/settings.json`, `.codex/config.toml`, `opencode.json`) in any repository.

## Prerequisites

- **Node.js >= 18**
- **Python 3.9+** with `brickai` installed (via `pip install brickai`, `pipx install brickai`, or `brew install brickai`)

## Quick Start

```sh
# Preview planned host files and MCP config without writing
npx create-brickai --dry-run

# Apply configuration for all supported coding agents
npx create-brickai --apply

# Target a specific host and domain profile
npx create-brickai ./my-app --host claude --profile creative --apply
```

## Options

| Flag | Description | Default |
| --- | --- | --- |
| `--host <host>` | `all`, `claude`, `codex`, `gemini`, `opencode` | `all` |
| `--profile <profile>` | `auto`, `minimal`, `fullstack`, `creative`, `ai-app` | `auto` |
| `--dry-run` | Preview planned files without writing | `false` |
| `--apply` | Write host entries and MCP configuration files | `false` |
| `--target <dir>` | Target project directory | `.` |
| `--toolkit-dir <dir>` | BrickAITools path relative to target | auto |
| `--full-index` | Use expanded host instruction index | `false` |
| `--json` | Emit structured JSON output | `false` |
| `-v, --version` | Print wrapper version | — |
| `-h, --help` | Print CLI usage help | — |

## Links

- Repository: https://github.com/BrickRunner/BrickAITools
- Issues: https://github.com/BrickRunner/BrickAITools/issues

## License

MIT
