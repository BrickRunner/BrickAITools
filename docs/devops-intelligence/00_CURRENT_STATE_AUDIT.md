# 00. Current State Audit — BrickAITools (Pre-BDI)

**Audit date:** 2026-12-22
**Repository:** `https://github.com/BrickRunner/BrickAITools.git`
**HEAD at audit:** `64f58ff` (`chore(release): set real v5.0.0 sha256 in Formula/brickai.rb`)
**Python runtime audited:** Python 3.9.6 (`requires-python = ">=3.9"`)

## 1. Repository overview

BrickAITools v5.0.0 is a zero-runtime-dependency Python package (`dependencies = []` in `pyproject.toml`) distributed as a CLI (`brickai`), an MCP JSON-RPC 2.0 server (stdio and HTTP/SSE), and a local Web UI Control Plane, accompanied by Node/VS Code companion packages and a Homebrew formula.

Baseline verification executed before changes:
- `python3 -m pytest -q` → **361 passed in 25.31s**
- `python3 tests/validate.py --require-schema` → **Checked 102 resources: 0 issue(s)**
- `python3 -m brickai.core.manifest_compiler --check` → **Verified 102 resources from 11 files -> manifests/resources.bundle.json**

## 2. Module map & extension points

| Path | Role | Reused by BDI |
|---|---|---|
| `brickai/__init__.py` | Package version (`__version__ = "5.0.0"`) | Version reference |
| `brickai/core/paths.py` | `repo_root()`, `resolve_within_root()` | Bounded path resolution & traversal prevention |
| `brickai/core/policy_guard.py` | `redact_secrets()`, `validate_workspace_path()`, `PolicyViolation`, SSRF URL checks, command guards | Secret redaction, path containment, policy errors |
| `brickai/core/security_audit.py` | Read-only, opt-in `gitleaks`/`semgrep`/`osv-scanner` runner with secret-safe summaries | Security findings ingestion & normalization |
| `brickai/core/memory.py` | SQLite FTS5 store with secret redaction & TTL pruning | Persistence pattern reference |
| `brickai/core/checkpoint.py` | Atomic `.brickai/checkpoints/*.json` persistence | `.brickai/` state directory convention |
| `brickai/core/pr_reviewer.py` | Deterministic multi-agent diff reviewer (`architecture`, `security`, `performance`, ...) | Complementary diff review (unchanged) |
| `brickai/core/deployer.py` | Deploy preflight & config adapters (`cloudflare`, `vercel`, `docker`, `fly`) | Complementary deploy preflight (unchanged) |
| `brickai/cli.py` | Main `argparse` CLI (`brickai <cmd>`) | New `brickai devops <subcmd>` namespace |
| `brickai/mcp_server.py` | JSON-RPC 2.0 MCP server (14 existing tools) | New `brickai_devops_*` read/plan/diagnose tools |
| `brickai/ui_server.py` | Local `ThreadingHTTPServer` Control Plane with EN/RU i18n | Mount `/api/v1/devops/...` + DevOps tab |
| `brickai/devops/` *(new)* | BrickAITools DevOps Intelligence domain package | New modular control plane |

## 3. Existing CI/CD & distribution platforms

1. **GitHub Actions (`.github/workflows/ci.yml`)** — runs on `push`/`pull_request` to `main`: manifest check, `tests/validate.py --require-schema`, `pytest -q`, `brickai doctor --json`.
2. **GitHub Actions (`.github/workflows/brickai-review.yml`)** — automated PR review workflow.
3. **GitHub Actions (`.github/workflows/release.yml`)** — triggered on tags matching `v*`:
   - Builds Python wheel & sdist + `SHA256SUMS.txt`
   - Packages `vscode-brickai` `.vsix`
   - Creates **GitHub Release** (`softprops/action-gh-release@v2`)
   - Publishes **PyPI** (`pypa/gh-action-pypi-publish@release/v1` via Trusted Publishing/OIDC)
   - Publishes **VS Code Marketplace** & **Open VSX** (when `VSCE_PAT` / `OVSX_PAT` secrets are set)
   - Publishes **npm** `create-brickai` (when `NPM_TOKEN` secret is set)
4. **Homebrew (`Formula/brickai.rb`)** — installs from GitHub tag tarball with SHA-256 checksum.

## 4. Compatibility constraints

- Zero mandatory third-party runtime dependencies (`dependencies = []` must remain true).
- Python 3.9+ compatibility (`from __future__ import annotations`, no 3.10-only union syntax at runtime in annotations evaluated eagerly, no `match/case`).
- Existing CLI commands, MCP tool names, UI tabs, and 361 existing tests must not regress.
- All repository files under `.brickai/` remain workspace-local and secret-redacted.
- Untracked pre-existing file `packages/vscode-brickai/vscode-brickai-5.0.0.vsix` left untouched.

## 5. Overlapping functionality

- `brickai/core/policy_guard.py` already provides secret redaction (`redact_secrets`) and safe path validation (`validate_workspace_path`). BDI reuses these directly instead of duplicating regexes.
- `brickai/core/security_audit.py` already runs optional external scanners read-only; BDI normalizes its output into `SecurityFinding` records.
- `brickai/core/deployer.py` checks deploy preflight configs; BDI complements it with release candidate tracking, immutable digests, approvals, and rollback tracking.

## 6. Key technical risks

- GitHub Actions YAML generation without a YAML parser dependency: mitigated by deterministic template rendering + structural/security static validation.
- External network calls in tests: mitigated by injectable HTTP transport in `GitHubProvider` and mock-backed contract tests.
- Untrusted repository code execution: mitigated by isolated temporary workspaces, strict path allowlists, argument-array subprocess execution (no `shell=True`), stripped environments, and hard timeouts.
- Prompt injection in repository content/logs: mitigated by deterministic policy checks outside any model and explicit untrusted-content scanning.
