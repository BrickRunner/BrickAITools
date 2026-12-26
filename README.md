# BrickAITools v5.2.0

[English](README.md) · [Русский](README.ru.md)

**Staff-Grade AI Engineering & Design Studio OS** — a zero-runtime-dependency Python CLI (`brickai`), native **27-tool** stdio + HTTP/SSE MCP Control Plane, polyglot AST symbol mapper & SQLite FTS5 episodic memory, **Spec-Driven Harness** (`brickai spec`, `Immutability Guard` locked contract tests, `RETRY_BUDGET_EXCEEDED`, `Simplification Pass`), **Cross-Model Adversarial Reviewer** (`brickai review --cross-model --exclude-family`), Git pre-commit guard hooks (`brickai hooks install`), ephemeral Docker/Podman/worktree sandbox (`brickai sandbox`), Staff-Engineer KPI tracker (`brickai kpi`), and **Design Mode v3.2** (10 curated archetypes, A/B Art Direction via `brickai design brief`, Anti-AI-Slop v2.0 + Craft Gates, 2026 WebGPU/TSL/R3F & Native Motion, and live Playwright Chrome visual verification).

![BrickAITools Local Control Plane Preview](docs/assets/control-plane-preview.svg)

---

## 10-Second Install

![BrickAITools Install & Studio OS Walkthrough](docs/assets/brickai-demo.gif)

Requires **Python 3.9+** (zero required third-party runtime dependencies). Node.js >= 18 is optional for `create-brickai`.

```sh
# 1. Isolated CLI via pipx (from PyPI when published, or directly from GitHub)
pipx install brickai
# Or from repository / local clone:
pipx install git+https://github.com/BrickRunner/BrickAITools.git

# 2. Zero-dependency Node ESM bootstrapper (initializes host instructions & MCP config)
npx create-brickai --apply

# 3. Homebrew (see Formula/brickai.rb)
brew install --HEAD Formula/brickai.rb

# 4. Editable development install with test extras
pip install -e ".[dev]"
```

---

## Quickstart

```sh
# Initialize compact host instructions (AGENTS.md, CLAUDE.md, GEMINI.md),
# auto-detected domain packs, MCP config, and Git pre-commit guard hooks:
brickai init --host all --profile auto --apply --target .
brickai hooks install

# Staff-Grade Spec-Driven & Design Mode v3.2 workflow:
brickai spec task-01 "Add idempotent checkout" --tier high --lock-test tests/contracts/
brickai design brief "Nexus" "Crypto perpetuals trading platform" --3d
brickai review --cross-model gemini --exclude-family claude
brickai sandbox "pytest -q" --backend auto --read-only
brickai kpi --commits 50

# Scaffold boilerplate deterministically instead of burning LLM output tokens
brickai scaffold --list
brickai scaffold fastapi-service --out-dir ./services/api

# Create a brand-new project from a starter template (saas-fullstack, creative-landing, deck-keynote, video-explainer, ai-rag-app)
brickai new creative-landing ./my-landing

# Launch the bilingual (EN / RU) local Web UI Control Plane (Obsidian / Paper theme, doctor, catalog, Spec-Gate, memory)
brickai ui
# Or dump the self-contained Control Plane HTML:
brickai ui --dump-html

# Sync team memory & Design-DNA via Git:
brickai memory sync export --file .brickai/team_memory.json

# Preview any built Web, Deck, or Video studio directory with live hot-reload
brickai preview ./dist

# Start the workspace-confined JSON-RPC 2.0 MCP stdio server & inspect environment health
brickai mcp serve --root .
brickai doctor --json
```

Supported `--profile` values for `brickai init` and `npx create-brickai`: `auto`, `minimal`, `fullstack`, `creative`, `ai-app`.

---

## Key Capabilities

![BrickAITools Studio OS Pipeline](docs/assets/studios-overview.svg)

### ADR-0015 Zero-Boilerplate & Surgical Edits
- **Polyglot AST Symbol Map (`brickai context map`)**: Token-budgeted AST map (`--max-tokens 4000`) reducing discovery input by **-92.3%** (`100,190 -> 7,716` tokens on `brickai/core/`).
- **Deterministic Scaffolder (`brickai scaffold`)**: 5 built-in templates (`fastapi-service`, `react-motion-section`, `r3f-scene`, `deck-starter`, `github-ci`), **-93.69%** tokens vs. generated boilerplate.
- **Surgical Patcher (`brickai patch`)**: Bounded `SEARCH/REPLACE` blocks and Python `ast_codemod` renames that explicitly reject `> 80`-line full-file rewrites (`FULL_REWRITE_BANNED`, **-96.68%** edit tokens).
- **Linter-First Auto-Fix (`brickai autofix`)**: Runs `ruff`, `biome`/`eslint`/`prettier`, `gofmt`, or built-in normalizer + syntax checks; `brickai.core.autofix.autofix_files(..., typecheck=True)` also supports `tsc`, `pyright`, `mypy`, `go vet`, and `cargo check`. See [ADR-0015](docs/adr/0015-zero-boilerplate-and-surgical-edits.md).

### Spec-Gate & Parallel Git-Worktree Workers
- **Checkpoints & Spec-Gate (`brickai checkpoint`, `brickai workflow run`)**: Atomic `.brickai/checkpoints/*.json` state enforcing `spec_approved: true` before implementation stages execute.
- **Parallel Worktree Execution (`brickai workflow parallel`)**: Isolates concurrent tasks across dedicated `git worktree` branches via `--tasks <tasks.json> --max-workers 4`.

### Design-DNA & Episodic Memory
- **SQLite FTS5 BM25 Memory (`brickai memory record|query|prune`)**: Local (`.brickai/memory.db`) and global (`~/.brickai/memory.db`) episodic memory with automatic secret redaction and TTL pruning.
- **Global Design-DNA (`brickai memory design-dna --save-json ...|--show`)**: Persists typography, palette, theme, and banned-pattern preferences globally across projects.

### 3 Config-Driven Creative Studios
- **Web & 3D Studio (`brickai web-build`, `brickai web-verify`, `brickai web-extract`)**: Compiles `site.manifest.json` using 4 presets (`editorial-swiss`, `spatial-3d-dark`, `neo-brutalist-craft`, `minimal-luxury` in [`manifests/design_presets/`](manifests/design_presets/)) and verifies output with Playwright + deterministic static Anti-AI-Slop checks & Vision Critic (`-93.54%` tokens).
- **Presentation Studio (`brickai deck init|build|verify|export`)**: Compiles `deck.manifest.json` across `slidev`, `reveal`, and `marp` with Swiss/Editorial 16:9 interactive player, consecutive-layout and `> 85`-word overflow gates, and native OpenXML `.pptx` / `pdf` / `html` export (`-90.33%` tokens).
- **Video Studio (`brickai video init|build|verify|render|voiceover`)**: Compiles `video.manifest.json` for `hyperframes`, `motion-canvas`, and `manim`, generating `subtitles.srt`, `storyboard.html`, local TTS voiceovers (`kokoro`, `piper`, `say`, `espeak-ng`) with auto-sync, and `ffmpeg-direct` MP4 rendering (`-87.88%` tokens).

### Content Ingestion, Deploy Preflight & Asset Bridges
- **SSRF-Guarded Ingestion (`brickai ingest`)**: Converts public `http(s)` URLs or local files into secret-redacted Markdown (`-82.44%` tokens).
- **Deploy Preflight (`brickai deploy <cloudflare|vercel|docker|fly>`)**: Scans for exposed `.env` files and high-severity security findings before generating platform deployment configs.
- **Figma & Blender Bridges (`brickai bridge figma|figma-mcp|blender|blender-script`)**: Imports Figma/DTCG & `talk-to-figma-mcp` tokens into design presets, attaches Blender `.glb` assets to manifests, and generates `bpy` export scripts for `blender-mcp`.

---

## Complete Inventory

| Layer | Count | Source |
| :--- | :---: | :--- |
| **OSS Resource Catalog** | **102** (`70` tools, `13` skills, `14` knowledge, `2` workflows, `3` roles) | [`manifests/resources.bundle.json`](manifests/resources.bundle.json) |
| **Native MCP Tools (stdio JSON-RPC 2.0)** | **14** (`brickai_detect_stack` .. `brickai_ingest`) | [`brickai/mcp_server.py`](brickai/mcp_server.py) |
| **Core Engineering Skills** | **6** (`architecture-design`, `controlled-implementation`, `requirements`, `security-review`, `systematic-debugging`, `verification`) | [`skills/core/`](skills/core/) |
| **Auto-Activated Domain Packs** | **16** (Web/3D, Deck, Video, Auth/Payments, DB Migrations, Mobile, AppSec, Load Testing, AI/LLM Agents, etc.) | [`skills/domain-packs/`](skills/domain-packs/) |
| **Declarative YAML Workflows** | **5** (`standard-feature`, `high-risk-change`, `web-studio-build`, `presentation-build`, `video-studio-build`) | [`workflows/`](workflows/) |

---

## Verified Benchmarks

Measured directly against this repository (`python3 -m pytest -q`, `python3 tests/validate.py --require-schema`, `python3 evaluation/llm_comparison_report.py`, `python3 scripts/check_release_ready.py`) — see [LLM Comparative Benchmark Report](docs/v2/reports/LLM_COMPARISON_BENCHMARK.md):

| Check / Benchmark | Baseline | BrickAITools v5.0.0 | Result |
| :--- | :---: | :---: | :---: |
| **Full Test Suite (`pytest`)** | — | `361 passed` (`0` failed, `0` skipped, `25.99s`) | PASS |
| **Registry & Schema Validator** | — | `102` resources (`0` issue(s)) | PASS |
| **Release Readiness (`check_release_ready.py`)** | — | `pyproject.toml`, `create-brickai`, `Formula/brickai.rb`, manifests | PASS |
| **Aggregate Token Reduction (`v3_benchmark_suite`)** | `158,644` tokens | `12,562` tokens | **-92.08%** (`8/8` gates PASS) |
| **Context Routing (`evaluation/tasks.json`)** | `10,207` tokens | `772.2` mean tokens | **-92.43%** (`9/10` exact, `20/20` routing) |

---

## Documentation, Adapters & Packages

- [Documentation Overview (RU / EN)](docs/README.md)
- [Documentation Index](docs/FINAL_DOCUMENTATION_INDEX.md)
- [v2/v4 Implementation Report](docs/v2/reports/IMPLEMENTATION_REPORT.md) & [Test & Benchmark Report](docs/v2/reports/TEST_AND_BENCHMARK_REPORT.md)
- [Architecture](docs/ARCHITECTURE.md) & [ADR-0015: Zero-Boilerplate & Surgical Edits](docs/adr/0015-zero-boilerplate-and-surgical-edits.md)
- [Agent Setup Guide](docs/AGENT_SETUP.md) & [Bootstrap Entry](bootstrap/START.md)
- **Host & MCP Adapters**:
  - [Claude Code](docs/adapters/claude-code/README.md) · [Codex](docs/adapters/codex/README.md) · [Gemini CLI](docs/adapters/gemini/README.md) · [OpenCode](docs/adapters/opencode/README.md)
  - [Cline MCP](docs/adapters/cline/README.md) · [Block Goose MCP](docs/adapters/goose/README.md) · [Generic](docs/adapters/generic/README.md)
- **Packages & Distribution**:
  - [`packages/create-brickai`](packages/create-brickai/README.md) (`npx create-brickai`)
  - [`packages/vscode-brickai`](packages/vscode-brickai/README.md) (VS Code & Cursor Companion + Embedded Webview)
  - [`Formula/brickai.rb`](Formula/brickai.rb) (`brew tap BrickRunner/homebrew-tap && brew install brickai`)
  - [`.github/workflows/brickai-review.yml`](.github/workflows/brickai-review.yml) (5-specialist PR Review GitHub Action)
  - Optional browser & linters (`playwright`, `ruff`, `biome`, `ast-grep`): `brickai setup-tools --apply`
- **Policies**: [Security Policy](policies/SECURITY_POLICY.md) · [External Content Policy](policies/EXTERNAL_CONTENT_POLICY.md) · [Tool Permission Policy](policies/TOOL_PERMISSION_POLICY.md)
