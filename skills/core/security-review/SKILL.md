---
name: security-review
description: Audit changes against OWASP risks, secret leaks, policy_guard boundaries, and brickai audit findings before release.
tier: core
triggers:
  - security
  - auth
  - secrets
  - owasp
  - trust boundary
required_tools:
  - brickai_audit_security
  - brickai_get_symbol_map
  - brickai_verify_claim
max_tokens: 900
---

# Security Review

## When to use

Use when modifying authentication, authorization, input parsing, file/path handling, subprocess/shell calls, dependencies, secrets, or external network boundaries.

## Procedure

1. **Run automated static audit**:
   - Execute `brickai_audit_security` (or `brickai audit`) across modified files and inspect all findings by severity.
   - Confirm `brickai/core/policy_guard.py` rules (workspace confinement, blocked destructive commands, secret-pattern hygiene) are respected.
2. **Map trust boundaries and OWASP risks**:
   - Trace untrusted inputs from entry point to sink: injection (SQL/command/template/XSS), SSRF, path traversal, deserialization, and broken access control (IDOR/missing authz).
   - Verify least-privilege permissions, explicit schema validation, safe defaults, and secure headers/CORS/CSRF where applicable.
3. **Check secrets and supply chain**:
   - Confirm zero hardcoded tokens, API keys, private keys, or sensitive PII in source, fixtures, logs, or error messages.
   - Verify dependency versions/hashes and avoid unpinned remote script execution.
4. **Remediate or document residual risk**:
   - Fix High/Critical issues before completion; document any accepted residual risk and required compensating controls.

## Completion

Security review is complete when `brickai audit` reports zero unresolved High/Critical defects, trust boundaries are verified, and a `security-reviewer` pass confirms mitigation evidence.
