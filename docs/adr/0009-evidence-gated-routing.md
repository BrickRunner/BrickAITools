# ADR 0009: Evidence-gated task routing and source claims

Date: 2026-11-29. Status: accepted for implementation; release status remains separate.

## Context

The lexical router scored 20/20 development tasks but only 4/8 on a second unseen set. A word such as `code` routed a poem to a coding Skill; `SQL SELECT` routed a slow-plan task to query review. Agent probes also produced `checked_live=true` without a successful fetch. The five-task provider-usage comparison used 3.43% more input tokens with BrickAITools.

## Decision

1. Keep the offline-first filesystem registry and the existing `route_task` JSON contract. Add a small intent layer that recognizes *domain and action evidence* separately, supports several resource IDs, and abstains when the request has no sufficient engineering signal. Expose the matched cues and score in `selection_reasons`.
2. Keep lexical ranking for candidate discovery, but do not promote a weak lexical match to a confirmed route. Explicitly distinguish `no_match`, `needs_clarification`, and `needs_evidence`; no source candidate can turn a current-fact request into `matched`.
3. Treat `official.py` output as page reachability evidence only. A claim of live verification requires a successful fetch for the same URL recorded by the tool. For arbitrary new URLs, use an external search capability when available and evaluate the candidates; if no reliable candidate exists, abstain.
4. Keep the host entry compact and load full Skills conditionally. Do not remove RAG guidance that improved held-out quality merely to reduce tokens.

## Alternative considered

A local embedding/vector index or model-based classifier could generalize better, but would add dependencies, model availability and token cost to the offline core. A longer list of one-off regex overrides would preserve simplicity but overfit benchmark phrases; the second unseen set already demonstrates that failure. This ADR chooses a bounded deterministic layer with explicit abstention while leaving semantic selection to the agent when evidence is weak.

## Contracts and verification

`route_task` retains `selected`, `status`, `source_ids`, and `official_candidate`. New reasoning is metadata only; it never executes catalog tools or reads full Skills. Unknown or creative tasks return no selected resource. Ambiguous tasks do not load a Skill. Input and source content remain untrusted. Before implementation, freeze an additional unseen routing set. Verify no regression on the prior sets, inspect failures on the new set without tuning on it, run agent tasks, compare provider-reported tokens and held-out quality, and keep release 1.0 blocked if any mandatory gate fails.
