---
name: mobile-crossplatform
description: Build reliable React Native, Expo, Flutter, and PWA apps with offline-first sync, verified deep linking, secure token storage, accessible touch targets, and release gates.
tier: domain-pack
pack: mobile-crossplatform
triggers:
  - react-native
  - expo
  - flutter
  - pwa
  - mobile
  - deep link
  - offline-first
required_tools:
  - brickai_detect_stack
  - brickai_patch
  - brickai_search_official_docs
  - brickai_verify_claim
max_tokens: 900
---

# Mobile & Cross-Platform

## When to use

Use when building or updating React Native, Expo, Flutter, Capacitor, or Progressive Web App (PWA) clients, including navigation, local persistence, native permissions, and store/release readiness.

## Procedure

1. **Design offline-first state and secure storage**:
   - Store auth tokens and sensitive credentials only in OS-backed secure storage (`expo-secure-store`, Keychain/Keystore), never in `AsyncStorage` or `localStorage`.
   - Queue mutations locally with idempotency keys and deterministic conflict resolution when connectivity drops; surface clear sync/offline status in the UI.
2. **Configure safe deep linking and navigation**:
   - Validate Universal Links (`apple-app-site-association`) and App Links (`assetlinks.json`), and sanitize all incoming route parameters before navigating or fetching.
   - Guard authenticated routes cleanly on cold start and resume so expired sessions redirect without race conditions.
3. **Enforce mobile ergonomics and release gates**:
   - Ensure interactive touch targets meet `>= 44x44pt` / `48x48dp`, respect safe-area insets and dynamic text scaling, and handle keyboard avoidance.
   - Verify bundle/asset budgets, cold-start latency, permission prompts (minimal scope with clear rationale), and smoke tests on both iOS and Android targets (or mobile viewports + service worker for PWAs).

## Completion

Mobile work is complete when auth tokens use secure storage, offline/deep-link flows are tested, touch/safe-area checks pass, and target platform build/lint/test gates succeed.
