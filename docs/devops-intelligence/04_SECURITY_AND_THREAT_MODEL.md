# 04. Security Model and Threat Mitigations

## Non-negotiable controls implemented

1. **Least-privilege provider permissions:** Generated workflows declare `permissions: contents: read`. No `write-all` or `pull_request_target` allowed.
2. **Webhook signature verification:** `GitHubProvider.verify_webhook()` checks payload size (`<= 2 MiB`), constant-time HMAC-SHA256 (`hmac.compare_digest`), event allowlist, and mandatory `X-GitHub-Delivery` deduplication.
3. **Secret redaction:** All persisted JSON payloads, audit details, diagnostics logs, and remediation outputs pass through `brickai.core.policy_guard.redact_secrets()`.
4. **No secrets in model context:** Sensitive files (`.env`, `*.pem`, `*.key`, `credentials.json`, etc.) are refused by `LocalRepoProvider.read_file()`.
5. **Isolated repository execution:** `RemediationEngine.prepare_and_verify()` runs patches and tests inside a disposable temporary directory with stripped env, argument-array execution, and timeouts.
6. **No direct writes to default branch:** `GitHubProvider.create_branch()` and `upsert_file_on_branch()` hard-reject `main`, `master`, and `default_branch`.
7. **No automatic PR merge:** `auto_merge_pr` is in `HARD_BLOCKED_ACTIONS`; PRs are always created with `draft=True`.
8. **No production deployment without explicit approval:** `production_deployment` requires a valid, unexpired, fingerprint-matched `Approval`.
9. **No live trading or financial actions:** `live_trading_order` and `live_financial_action` are permanently blocked.
10. **Append-only audit trail:** SQLite triggers prevent `UPDATE` and `DELETE` on `audit_events`.
11. **Prompt-injection defenses:** Suspicious instructions in README/docs/manifests/logs are flagged by `scan_text_for_prompt_injection()` and treated strictly as untrusted data.
12. **Global emergency stop:** `brickai devops emergency-stop on` blocks all mutating actions immediately.

## Residual risks & limits

- BDI's local remediation runner executes inside a temp directory with stripped env, not a kernel/container sandbox (Docker/Firecracker). For untrusted public forks, run BDI workers inside an isolated container/VM.
- Static workflow validation checks structure and security policies without invoking a remote GitHub Actions parser (`actionlint` is optional when installed).
