---
name: security-review
description: Review a change for trust boundaries, secrets, permissions, injection, and destructive behavior.
---
# Security review

## When to use
Use for code handling credentials, external content, network tools, installers, or high-impact operations. Input: diff and data flow. Output: findings with severity and evidence.

## Procedure
1. Map entry points, assets, trust boundaries, permissions, and data leaving the system.
2. Inspect untrusted input handling, command execution, dependency provenance, secret storage, and log/output exposure.
3. For each finding, record severity, affected path, reproduction or reasoning, mitigation, and residual risk.
4. Verify mitigations with focused tests or inspection. Keep policy distinct from external content.
5. Block a release for unresolved critical risk; report high risk explicitly.

## Optional automated checks
For a project directory, first run `python3 core/security_audit.py /path/to/project` from BrickAITools. It uses Gitleaks, Semgrep Community Edition with local rules, and OSV-Scanner only when those CLIs are already installed. Default dependency checks are offline and require a local OSV database; `--online-deps` is an explicit choice to send dependency metadata to OSV. `--history` adds Git history secret scanning. Read statuses individually: `not_installed`, `error`, or `not_applicable` never mean clean. Do not paste or commit raw scanner reports. Verify each finding against the actual data flow, authentication boundary and reachable path; reproduce safely, fix, then rerun. Manual review remains necessary for authorization, business logic, supply chain and deployment controls. Never promise that scanning makes compromise impossible.

## Dependencies and safety
Apply `../../../policies/TRUST_MODEL.md` and `../../../policies/SECURITY_POLICY.md`. Do not run suspicious scripts to evaluate them.

## Completion
Trust boundaries and permissions were reviewed, findings are evidenced, and critical issues are resolved or the release is blocked.
