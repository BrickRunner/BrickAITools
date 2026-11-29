# ADR 0005: Optional local security audit pipeline

Date: 2026-11-28. Status: implemented; all three CLI pilots verified on a controlled fixture.

## Context

BrickAITools had a manual security-review Skill, checklist and policy, but no executable checks for leaked secrets, risky code patterns or known vulnerable dependencies. A security claim needs coverage across these distinct failure modes. A scanner cannot prove that a project is impossible to compromise.

## Decision

Extend the existing security-review Skill and register three optional CLI tools: Gitleaks (MIT) for current files and optional Git history, Semgrep Community Edition (LGPL-2.1) with five project-authored local rules, and OSV-Scanner V2 (Apache-2.0) for dependency advisories. The standard-library wrapper `core/security_audit.py` discovers already installed binaries, runs them with fixed argument vectors outside the target directory, drops unrelated environment credentials, blocks project-local executables and outside-project symlinks, uses temporary raw reports, and emits only bounded finding metadata. Gitleaks uses a trusted config extending its built-in rules instead of project-supplied suppressions. It never installs scanners or applies fixes. OSV is offline by default, with `--no-resolve`; `--online-deps` must be explicit. Missing scanner, missing database or parse error cannot be reported as clean.

## Alternatives and limits

Bandit is a useful Python-only alternative but duplicates part of the chosen Semgrep role. Trivy covers more artifact types but adds a larger operational footprint; no concrete image/configuration scan requirement was present. Hosted SAST and secret scanning were excluded from the free local core. External Semgrep skill collections were read as references, not copied: their licenses and generated rules need per-file review; the existing Skill already owns the workflow. Pattern rules are narrow and may have false positives or miss complex data flows. OSV only detects published vulnerabilities for recognized dependencies and a sufficiently recent database. Further manual review, application tests and deployment hardening remain necessary.

## Validation

Structural registry validation, unit tests for scanner contracts, redaction, network default, missing tools and executable/symlink blocking, and full project regression. Pinned Gitleaks, Semgrep and OSV were run from a temporary tool directory against a controlled fixture, yielding the expected secret, shell-execution and dependency-advisory signals. A malicious `.semgrepignore` hid the shell file on the first pass; a bounded second pass over explicit source paths recovered the finding. Gitleaks and Semgrep returned clean on BrickAITools under this narrow rule coverage, while offline OSV reported an error because no local database was prepared. A full user project audit remains unverified.
