# ADR 0008: Compact host context by default

Date: 2026-11-29. Status: accepted for local default; complex-task quality impact requires more matched runs.

## Context

The generated host entry listed every Skill and domain guide before a task was known. It was 3,243 bytes. In the 2026-11-29 design pair, the toolkit variant read additional guidance in two large command outputs and used 10.77% more reported input tokens than baseline. Earlier attempts to preload a whole Skill, link all native Skills, or require a routing command increased total input use or hurt a quality check; see `docs/EVALUATION.md`. A catalog listing cannot itself guarantee that agents avoid unnecessary reads.

## Decision

The default host block is now a 1,224-byte compact route: simple familiar work proceeds without toolkit reads; substantial, unfamiliar or risky work opens one primary resource; a short list covers common task types; other tasks use `core/context.py` once. Broad host file listings exclude the nested toolkit. `--full-index` preserves the old Skill/guide list for hosts that need it. Root agent entries no longer require `bootstrap/START.md` on every request. `--inline-primary` remains experimental and opt-in.

Safety and verification requirements remain in the compact entry. The admission gate for catalog resources remains in `core/context.py`. A high-risk task can still read multiple relevant references when needed; this is a selection rule, not a hard cap that discards requirements.

## Evidence, tradeoffs and limits

The default block fell from 667 to 274 `cl100k_base` proxy tokens (−58.92%), and from 3,243 to 1,224 bytes (−62.26%). `codex debug prompt-input` in isolated hosts confirmed one marked block in each variant. Across the diagnostic content fields, the proxy count fell from 13,578 to 13,165 (−3.04%). These are static prompt sizes, **not** model-reported usage or a measurement of a five-hour quota. User-global instructions and Skills dominate the counted content; tool definitions add context outside that count. BrickAITools cannot remove them. A shorter startup list may make rare resources less obvious; `core/context.py` and `--full-index` preserve discovery.

One matched, exact-output README edit used 56,440 input tokens with the full index and 54,863 with the compact entry (−2.79%) on `gpt-6.2-sol`; both passed. The full-index run came first and cache behavior differed. This is narrow provider-reported evidence, not a general estimate of task cost or the five-hour quota. Revisit the default after varied matched tasks show no quality loss and lower reported input use. Do not claim a universal token or time saving.

## External alternative reviewed

[Ponytail](https://github.com/DietrichGebert/ponytail) uses a reuse-first Skill, always-on hooks and a bounded codebase map. Its [review](../ecosystem/PONYTAIL_REVIEW.md) found the reuse rule useful but the full plugin duplicative of `controlled-implementation` and `ub-mode`. The rule was added to those on-demand Skills; the hooks and map are not part of this decision.
