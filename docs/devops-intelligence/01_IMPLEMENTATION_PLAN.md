# 01. BDI Implementation Plan

## 1. Architecture fit

BDI is added as a self-contained, zero-dependency domain package `brickai/devops/` that integrates cleanly with existing BrickAITools entry points (`cli.py`, `mcp_server.py`, `ui_server.py`) and reuses `brickai/core/policy_guard.py`, `brickai/core/paths.py`, and `brickai/core/security_audit.py`.

## 2. Module layout

```text
brickai/devops/
  __init__.py              # Public exports, feature flag (BRICKAI_BDI_ENABLED)
  models.py                # 12 core domain entities, state enums, transitions, API envelope
  storage.py               # Durable SQLite store (WAL), migrations, append-only audit, dedup, outbox
  policy.py                # Deterministic Policy Engine (L0-L4, risk tiers, precedence, approvals, emergency stop)
  providers/
    __init__.py
    base.py                # ProviderAdapter protocol, capabilities, unsupported_capability helper
    local.py               # Bounded read-only local repository provider
    github.py              # GitHub REST API v3 adapter (stdlib urllib) + webhook HMAC verifier
  profiler.py              # Bounded read-only repository scanner -> versioned ProjectProfile
  maturity.py              # Deterministic 8-dimension MaturityEngine with unknowns & gap ranking
  templates.py             # Versioned TemplateRegistry (6 workflow packs)
  workflow_architect.py    # WorkflowPlan builder, GitHub Actions renderer, validator, diff preview
  pipeline_monitor.py      # Webhook ingestion, deduplication, status normalization, stale handling
  diagnostics.py           # Log redaction, failure classification, evidence-linked diagnosis
  remediation.py           # Isolated workspace, allowlisted patcher, bounded test runner, draft PR
  releases.py              # SecurityFinding normalization, Release/Deployment/Rollback governance
  observability.py         # Health signals, SLI/SLO checks, opt-in privacy-safe aggregate insights
  service.py               # DevOpsIntelligenceService facade (project isolation + audit + events)
  api.py                   # /api/v1/devops/... HTTP route dispatcher
```

## 3. Milestone execution order

1. **M1 — Foundations & Repository Profiling:** `models.py`, `storage.py`, `policy.py`, `providers/`, `profiler.py`, `audit_events`.
2. **M2 — Workflow Architect & Maturity:** `maturity.py`, `templates.py`, `workflow_architect.py`.
3. **M3 — PR & Pipeline Monitoring:** `pipeline_monitor.py`, webhook verification, `api.py`, UI tab.
4. **M4 — Diagnostics & Assisted Remediation:** `diagnostics.py`, `remediation.py`.
5. **M5 — Security & Release Governance:** `releases.py`, approval lifecycle, provenance/SBOM metadata.
6. **M6 — Observability & Cross-Project Intelligence:** `observability.py`, opt-in aggregate insights.

## 4. Integration surfaces

- **CLI:** `brickai devops <subcommand>` with `--json` support.
- **MCP:** `brickai_devops_scan`, `brickai_devops_maturity`, `brickai_devops_plan_workflow`, `brickai_devops_validate_workflow`, `brickai_devops_diagnose`, `brickai_devops_status`.
- **Web UI / API:** `/api/v1/devops/...` JSON endpoints + DevOps Intelligence tab inside `brickai/ui_server.py`.

## 5. Rollback plan

- BDI tables live in a dedicated `.brickai/devops.sqlite3` database; existing BrickAITools data is never mutated.
- Feature can be disabled via `BRICKAI_BDI_ENABLED=0` (read/control plane gated cleanly without breaking existing commands).
- Reversible by removing the `brickai/devops/` package and its thin hook lines in `cli.py`, `mcp_server.py`, and `ui_server.py`.
