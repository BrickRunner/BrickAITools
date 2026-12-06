---
name: auth-and-payments
description: Implement secure authentication (OAuth2, JWT, Passkeys), RBAC/IDOR authorization, CSRF/SameSite protections, and Stripe/Paddle webhook verification with idempotency keys.
tier: domain-pack
pack: auth-and-payments
triggers:
  - oauth2
  - jwt
  - passkeys
  - rbac
  - idor
  - csrf
  - stripe
  - paddle
  - webhook
  - payments
required_tools:
  - brickai_scaffold
  - brickai_patch
  - brickai_search_official_docs
  - brickai_audit_security
max_tokens: 900
---

# Auth & Payments

## When to use

Use when implementing or modifying authentication flows (OAuth2/OIDC, JWT, Passkeys/WebAuthn), session/CSRF controls, RBAC/object-level authorization, or payment/subscription webhooks (Stripe, Paddle).

## Procedure

1. **Harden authentication and session boundaries**:
   - Prefer short-lived access tokens with rotating refresh tokens or `HttpOnly`, `Secure`, `SameSite=Lax`/`Strict` cookies.
   - Verify JWT `alg`, `iss`, `aud`, and `exp` strictly against pinned keys; never accept `alg=none` or unvalidated `kid`/`jku` headers.
   - Enforce CSRF tokens on state-changing cookie-authenticated routes and validate OAuth2 `state` + PKCE `code_verifier`.
2. **Enforce server-side RBAC and anti-IDOR checks**:
   - Derive actor identity from verified session/token claims, never from request body or client-supplied `user_id`/`tenant_id`.
   - Scope every read, update, and delete query by tenant and ownership before returning data or mutating state.
3. **Verify payment webhooks and idempotency**:
   - Verify raw-body cryptographic signatures (e.g., `Stripe-Signature`, Paddle signature) with constant-time comparison before parsing or acting on events.
   - Require `Idempotency-Key` on payment/checkout mutations and deduplicate webhook `event.id` in a unique-constrained table to prevent double-crediting or replay.
   - Never trust client-supplied prices, discounts, or entitlements; recompute totals and fulfillment state from server records.

## Completion

Auth and payment work is complete when unauthorized/IDOR negative tests, forged-signature webhook rejections, idempotent replay tests, and `brickai audit` all pass.
