# 03. API, CLI, and MCP Reference — BDI

## CLI commands (`brickai devops`)

All commands support `--json` and `--root <path>`.

```bash
# Status and control
brickai devops status --json
brickai devops emergency-stop on --reason "incident-123"
brickai devops emergency-stop off
brickai devops emergency-stop status

# Connect & read-only profiling
brickai devops connect --name my-app --provider local --url . --autonomy L1
brickai devops scan --path . --json
brickai devops profile <project_id> --json
brickai devops maturity <project_id> --json

# Workflow planning & static validation
brickai devops templates --provider github --json
brickai devops plan <project_id> --target-path .github/workflows/brickai-ci.yml --json
brickai devops validate <plan_id> --json

# Pipelines, diagnosis, approvals & audit
brickai devops pipelines <project_id> --json
brickai devops diagnose <run_id> --logs path/to/job.log --job tests --json
brickai devops approvals --status pending --json
brickai devops audit --project-id <project_id> --limit 50 --json
```

## MCP tools

Registered automatically in `brickai mcp serve` (stdio and HTTP/SSE):

| Tool | Purpose |
|---|---|
| `brickai_devops_status` | Return BDI version, project count, pending approvals, emergency stop state |
| `brickai_devops_scan` | Read-only bounded scan → `ProjectProfile` + `MaturityAssessment` |
| `brickai_devops_maturity` | Fetch latest deterministic 8-dimension maturity assessment |
| `brickai_devops_plan_workflow` | Generate validated CI/CD workflow plan and unified diff preview |
| `brickai_devops_validate_workflow` | Statically validate GitHub Actions YAML against BDI security policy |
| `brickai_devops_diagnose` | Analyze redacted CI logs and return evidence-linked diagnosis |

## HTTP API routes (mounted on `brickai ui`)

All responses use the standard BDI envelope (`{"data": ..., "meta": {"correlation_id": ...}}` or `{"error": {"code": ..., "message": ..., "details": ...}, "meta": {"correlation_id": ...}}`).

- `GET  /api/v1/devops/status`
- `GET  /api/v1/devops/templates`
- `GET  /api/v1/devops/audit?project_id=<id>`
- `GET  /api/v1/devops/projects`
- `POST /api/v1/devops/projects`
- `GET  /api/v1/devops/projects/{project_id}`
- `DELETE /api/v1/devops/projects/{project_id}/connection`
- `POST /api/v1/devops/projects/{project_id}/scans`
- `GET  /api/v1/devops/projects/{project_id}/profile`
- `GET  /api/v1/devops/projects/{project_id}/maturity`
- `POST /api/v1/devops/projects/{project_id}/workflow-plans`
- `GET  /api/v1/devops/workflow-plans/{plan_id}`
- `POST /api/v1/devops/workflow-plans/{plan_id}/validate`
- `GET  /api/v1/devops/projects/{project_id}/pipelines`
- `POST /api/v1/devops/pipelines/{run_id}/diagnose`
- `GET  /api/v1/devops/projects/{project_id}/remediations`
- `GET  /api/v1/devops/projects/{project_id}/releases`
- `POST /api/v1/devops/releases/{release_id}/evaluate`
- `POST /api/v1/devops/releases/{release_id}/deploy`
- `POST /api/v1/devops/deployments/{deployment_id}/rollback-request`
- `GET  /api/v1/devops/approvals?project_id=<id>&status=<st>`
- `POST /api/v1/devops/approvals/{approval_id}/decision`
- `POST /api/v1/devops/webhooks/github?project_id=<id>` (HMAC-SHA256 via `BRICKAI_GITHUB_WEBHOOK_SECRET`)

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `BRICKAI_BDI_ENABLED` | `1` | Feature flag (`0`/`false`/`off` disables BDI cleanly) |
| `BRICKAI_GITHUB_WEBHOOK_SECRET` | `""` | Shared HMAC-SHA256 secret for GitHub webhook verification |
