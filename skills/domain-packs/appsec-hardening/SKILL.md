---
name: appsec-hardening
description: Harden applications against OWASP Top 10 and API Top 10 risks with strict CSP/HSTS/CORS headers, SSRF/SQLi/XSS/deserialization guards, rate limiting, and brickai audit scans.
tier: domain-pack
pack: appsec-hardening
triggers:
  - owasp
  - appsec
  - csp
  - cors
  - ssrf
  - sqli
  - xss
  - rate limit
  - gitleaks
  - semgrep
required_tools:
  - brickai_audit_security
  - brickai_patch
  - brickai_verify_claim
max_tokens: 900
---

# AppSec Hardening

## When to use

Use when performing project-level security hardening, reviewing trust boundaries, configuring HTTP security headers, or remediating findings from static/dependency scanners.

## Procedure

1. **Lock down transport and browser security headers**:
   - Enforce `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `frame-ancestors` / `X-Frame-Options`, and a restrictive `Content-Security-Policy` (avoid `unsafe-inline`/`unsafe-eval`).
   - Configure CORS with an explicit origin allowlist; never combine `Access-Control-Allow-Origin: *` or reflected `Origin` with `Access-Control-Allow-Credentials: true`.
2. **Eliminate injection, SSRF, and unsafe deserialization**:
   - Use parameterized queries/ORM bindings everywhere (no string-interpolated SQL), context-aware output encoding for XSS, and safe parsers (never `pickle`, `yaml.load` without `SafeLoader`, or `eval`).
   - Guard outbound URL fetches against SSRF: enforce `http`/`https` schemes, block loopback/private/link-local/metadata IPs after DNS resolution, and disable uncontrolled redirects.
   - Apply per-IP/per-identity rate limiting and payload size limits on auth, search, upload, and webhook endpoints.
3. **Run automated security gates**:
   - Execute `brickai audit` (`gitleaks`, `semgrep`, `osv-scanner`) and address or document every finding before merge.

## Completion

AppSec hardening is complete when security headers and allowlists are verified, injection/SSRF/rate-limit negative tests pass, and `brickai audit` reports zero unresolved high/critical issues.
