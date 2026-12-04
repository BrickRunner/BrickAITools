---
name: devops-cloud-sre
description: Harden and automate infrastructure with Docker, Kubernetes, Terraform, and GitHub Actions scaffolds, non-root pinned images, probes/PDBs, safe rollbacks, and SLOs.
tier: domain-pack
pack: devops-cloud-sre
triggers:
  - docker
  - kubernetes
  - terraform
  - github actions
  - ci/cd
  - sre
required_tools:
  - brickai_scaffold
  - brickai_patch
  - brickai_audit_security
  - brickai_verify_claim
max_tokens: 900
---

# DevOps, Cloud & SRE

## When to use

Use when authoring Dockerfiles, Kubernetes manifests, Terraform modules, CI/CD pipelines, observability configs, or incident/SLO runbooks.

## Procedure

1. **Scaffold repeatable automation**:
   - Start CI pipelines from `brickai_scaffold` (`github-ci`) and pin GitHub Actions to commit SHAs with minimal `permissions`.
   - Keep Terraform state remote, locked, and modular with explicit variable validation and zero hardcoded credentials.
2. **Harden containers and Kubernetes workloads**:
   - Use multi-stage builds, non-root `USER`, read-only root filesystems where possible, and base images pinned by version + SHA256 digest.
   - Define CPU/memory `requests` and `limits`, `startupProbe`, `readinessProbe`, `livenessProbe`, graceful `preStop`/SIGTERM handling, and `PodDisruptionBudget` (`PDB`) for HA services.
3. **Design for observability, SLOs, and fast rollback**:
   - Emit structured JSON logs, Prometheus/OTel metrics (RED/USE), and trace correlation IDs; bind alerts to user-facing SLO burn rates rather than noisy thresholds.
   - Document and test rollback steps (Helm/Argo revision rollback, Terraform plan/revert, feature-flag kill switch) before production rollout.
   - Validate manifests (`docker build`, `kubectl --dry-run=client`, `terraform validate`, `brickai audit`) prior to merge.

## Completion

Infrastructure changes are complete when static validation and `brickai audit` pass with zero unpinned images or leaked secrets, probes/PDBs are configured, and rollback is verified.
