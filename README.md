# BrickAITools v3.0.0

AI Engineering & Creative Studio OS — unified CLI, native stdio MCP Control Plane, AST context & SQLite FTS5 episodic memory, deterministic Policy & Sandbox Guard, Config-Driven Web / Deck / Video Studios, and a zero-dependency Local Web UI Control Plane.

## Quickstart

Requires **Python 3.9+** with zero required third-party runtime dependencies.

### 1. Install

```sh
# Recommended isolated CLI install via pipx
pipx install git+https://github.com/BrickRunner/BrickAITools.git

# Or install from a local clone
git clone https://github.com/BrickRunner/BrickAITools.git
cd BrickAITools
pipx install .

# Or install editable for development & tests
pip install -e ".[dev]"

# Or install via Homebrew (see Formula/brickai.rb)
brew install --HEAD Formula/brickai.rb
```

### 2. Initialize a Host Project

Generate compact agent instructions (`AGENTS.md`, `CLAUDE.md`, `GEMINI.md`), auto-detected domain packs, and MCP server wiring (`.mcp.json`, `.gemini/settings.json`, `.codex/config.toml`, `opencode.json`, `.brickai/config.json`):

```sh
brickai init --host all --dry-run --target .
brickai init --host all --apply --target .
```

### 3. Launch the Local Web UI Control Plane

Inspect runtime health (`doctor`), browse the compiled Resource Catalog (`manifests/resources.bundle.json`), manage Spec-Gate task checkpoints, search local & global FTS5 memory, and copy Studio quick-commands:

```sh
brickai ui
# Custom bind / headless flags
brickai ui --host 127.0.0.1 --port 8765 --no-open
# Print self-contained Control Plane HTML and exit 0
brickai ui --dump-html
```

### 4. Start the Native MCP Server

Run the JSON-RPC 2.0 MCP server over stdio, confined to the target workspace root:

```sh
brickai mcp serve --root .
```

### 5. Run Environment Diagnostics

```sh
brickai doctor --json
```

---

## Creative & Verification Studios

### Web Studio (`web-build`, `web-verify`, `web-extract`)

Config-driven motion & 3D web site compiler (`editorial-swiss`, `spatial-3d-dark`, `neo-brutalist-craft`, `minimal-luxury` presets), design-token extractor, and Playwright + deterministic static fallback auditor with built-in Anti-AI-Slop checks:

```sh
brickai web-build --spec site.manifest.json --out-dir dist
brickai web-verify --path dist --json
brickai web-extract --source https://example.com --name brand-tokens --out-dir tokens
```

### Presentation Deck Studio (`deck`)

Compile and verify `deck.manifest.json` across `slidev`, `reveal`, and `marp` engines with `1280x720` layout-alternation & word-budget checks, and export to `pptx`, `pdf`, or `html`:

```sh
brickai deck init --engine slidev --out-dir deck
brickai deck build --manifest deck/deck.manifest.json --out-dir deck/dist
brickai deck verify --manifest deck/deck.manifest.json
brickai deck export deck/dist --format pptx
```

### Video Studio (`video`)

Compile, verify, render, and synthesize local TTS voiceovers (`kokoro`, `piper`, `say`, `espeak-ng`) for `hyperframes`, `motion-canvas`, and `manim`:

```sh
brickai video init --engine hyperframes --out-dir video
brickai video build --manifest video/video.manifest.json --out-dir video/dist
brickai video verify video/dist
brickai video render video/dist
brickai video voiceover video/video.manifest.json --provider auto
```

---

## Core Engineering Engine

- **AST Symbol Map (`brickai context map`)**: Token-budgeted AST context map (`--max-tokens 4000`).
- **Episodic & Global Memory (`brickai memory`)**: SQLite FTS5 BM25 search with secret redaction and TTL pruning (`record`, `query`, `prune`).
- **Scaffolder & Surgical Patcher (`brickai scaffold`, `brickai patch`, `brickai autofix`)**: Template scaffolding, bounded `SEARCH/REPLACE` and AST codemod edits, and formatting.
- **Checkpoints & Spec-Gate (`brickai checkpoint`, `brickai workflow run`)**: Atomic `.brickai/checkpoints/*.json` persistence with `spec_approved` enforcement.
- **Content Ingestion (`brickai ingest`)**: SSRF-guarded URL & local document conversion into secret-redacted Markdown.
- **Security Audit (`brickai audit`)**: Built-in secret/AST scan plus optional `gitleaks`, `semgrep`, and `osv-scanner` integration.

---

## Documentation & Policies

- [Documentation Overview (RU / EN)](docs/README.md)
- [Documentation Index](docs/FINAL_DOCUMENTATION_INDEX.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Agent Setup Guide](docs/AGENT_SETUP.md)
- [Bootstrap Entry](bootstrap/START.md)
- [Compiled Resource Catalog](manifests/resources.bundle.json)
- [Homebrew Formula](Formula/brickai.rb)
- [Security Policy](policies/SECURITY_POLICY.md)
- [External Content Policy](policies/EXTERNAL_CONTENT_POLICY.md)

## Verification

```sh
python3 -m brickai.core.manifest_compiler --check
python3 tests/validate.py --require-schema
python3 -m pytest -q
```
