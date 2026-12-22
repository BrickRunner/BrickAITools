# 02. Architecture and Architecture Decision Records (ADRs)

## Architecture overview

BDI is implemented as a modular, zero-dependency control plane under `brickai/devops/`:

```text
BrickAITools CLI / MCP Server / Local Web UI Control Plane
                       │
            brickai/devops/api.py & cli_cmd.py & mcp_tools.py
                       │
            DevOpsIntelligenceService (facade)
         ┌─────────────┼─────────────┐
   Project Domain  Workflow Domain  Operations Domain
   - profiler.py   - templates.py   - pipeline_monitor.py
   - maturity.py   - workflow_arch  - diagnostics.py
                                    - remediation.py
                                    - releases.py
                                    - observability.py
         └─────────────┼─────────────┘
               PolicyEngine (policy.py)
               DevOpsStore (storage.py / SQLite WAL)
         ┌─────────────┴─────────────┐
   LocalRepoProvider            GitHubProvider
```

## ADRs

### ADR-001: Provider-neutral adapter abstraction
- **Context:** BDI must support GitHub first and allow GitLab/self-hosted Git later without coupling core domain logic to GitHub SDKs.
- **Decision:** Define `ProviderAdapter` in `brickai/devops/providers/base.py` with discoverable `capabilities` and typed `ProviderResult.unsupported(...)`.
- **Consequences:** Core modules never import `urllib` or GitHub payload shapes directly except inside adapters.

### ADR-002: Single-database SQLite WAL persistence with append-only audit
- **Context:** BrickAITools has zero mandatory runtime dependencies (`dependencies = []`) and uses SQLite in `brickai/core/memory.py`.
- **Decision:** Store BDI entities in `.brickai/devops.sqlite3` with WAL mode, secret redaction on write (`policy_guard.redact_secrets`), SQLite triggers blocking `UPDATE`/`DELETE` on `audit_events`, delivery deduplication via primary key, and idempotent `domain_events`.
- **Consequences:** Durable state without adding PostgreSQL/Redis operational overhead.

### ADR-003: Deterministic policy enforcement outside the LLM
- **Context:** Prompt instructions cannot enforce security boundaries.
- **Decision:** Implement `PolicyEngine` with strict precedence (`platform hard safety > org > project > environment > session`), `HARD_BLOCKED_ACTIONS`, global `emergency_stop`, and fingerprinted time-limited `Approval` records.
- **Consequences:** Lower-level policies can only tighten restrictions, never weaken them.

### ADR-004: Isolated workspace execution for remediation
- **Context:** Repository code and test commands are untrusted.
- **Decision:** Copy repository into a temporary directory (`tempfile.mkdtemp`), enforce path allowlists and traversal checks, strip environment variables, execute `subprocess.run` with argument arrays (never `shell=True`) and hard timeout, and remove the workspace in `finally`.
- **Consequences:** Main application process and source repository remain untouched during verification.

### ADR-005: Versioned workflow templates as supply-chain assets
- **Context:** Generated CI/CD workflows run code on pull requests.
- **Decision:** Store immutable versioned `WorkflowTemplate` definitions in `brickai/devops/templates.py` with pinned action refs, `permissions: contents: read`, explicit timeouts, concurrency limits, and static policy validation (`validate_github_workflow`).
- **Consequences:** Unsafe workflows (`write-all`, `pull_request_target`, `@main`, embedded secrets) are rejected before PR creation.

### ADR-006: Opt-in, anonymized cross-project intelligence
- **Context:** Users may connect multiple repositories.
- **Decision:** Project records are scoped by `project_id`. `ObservabilityManager.aggregate_insights(opt_in=False)` returns empty aggregates by default and only emits anonymized counts when explicitly opted in.
- **Consequences:** Zero source code, secrets, or logs cross project boundaries.
