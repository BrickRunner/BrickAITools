# BrickAITools v2.0.0 — Security Audit Report

## 1. Toolchain Execution Summary
Command executed: `python3 -m brickai.cli audit --json` (artifact: `evaluation/runs/v2_audit_report.json`).

| Scanner | Installed | Prod Code Findings (Crit/High/Med) | Test Fixture Hits | Status |
| :--- | :---: | :---: | :---: | :---: |
| Gitleaks | Yes | 0 / 0 / 0 | 3 (`tests/test_policy_guard.py`) | PASS (prod clean) |
| Semgrep | Yes | 0 / 0 / 0 | 0 | PASS (`102` scanned, `801` skipped) |
| OSV-Scanner | Yes | 0 / 0 / 0 | 0 | INCOMPLETE (offline mode, exit `127`) |
| Built-in Policy & AST Scanner | Yes | 0 / 0 / 0 | 3 (`tests/test_policy_guard.py`, `tests/test_memory.py`) | PASS (prod clean) |

> [!NOTE]
> All 3 `gitleaks` hits and 3 `builtin` hits (`non_test = 0`) are intentional synthetic secret-redaction test fixtures inside `tests/test_policy_guard.py` and `tests/test_memory.py` used to verify `redact_secrets()`. Zero real credentials or vulnerabilities were detected in `brickai/`, `bootstrap/`, `core/`, `manifests/`, `skills/`, `workflows/`, or `templates/`.

## 2. Sandbox & Redaction Verification
- **Path traversal & symlink escape blocking** (`policy_guard.py`, `scaffolder.py`, `patcher.py`, `checkpoint.py`): PASS (`tests/test_policy_guard.py`, `tests/test_patcher.py`).
- **SSRF private-IP / loopback / metadata blocking** (`validate_url` in `gated-network` mode): PASS (`tests/test_policy_guard.py`).
- **Destructive command denylist** (`rm -rf /`, `curl | sh`, `git push --force` to `main/master`, credential exfiltration): PASS (`tests/test_policy_guard.py`).
- **Secret redaction in checkpoints and episodic memory** (`redact_secrets` before SQLite/JSON write): PASS (`tests/test_policy_guard.py`, `tests/test_memory.py`, `tests/test_checkpoint.py`).
