---
name: ai-llm-agents
description: Build production AI/LLM features and RAG agents with structured JSON outputs, prompt-injection defense, eval harnesses, streaming UI (assistant-ui), token budgets, and mem0/docling.
tier: domain-pack
pack: ai-llm-agents
triggers:
  - llm
  - openai
  - anthropic
  - langchain
  - llamaindex
  - mem0
  - assistant-ui
  - rag
  - agent
  - prompt injection
required_tools:
  - brickai_get_symbol_map
  - brickai_patch
  - brickai_verify_claim
  - brickai_memory_record
max_tokens: 900
---

# AI & LLM Agents

## When to use

Use when building LLM-powered features, tool-calling agents, RAG pipelines (`docling`, `mem0`), structured-output extractors, or streaming chat interfaces (`assistant-ui`).

## Procedure

1. **Enforce structured outputs and tool-call boundaries**:
   - Constrain model responses with strict JSON Schemas / Pydantic models and validate outputs before acting on them.
   - Restrict agent tools to least-privilege actions, require explicit confirmation for state-changing or external side effects, and enforce max-step, timeout, and token/cost budgets per request.
2. **Defend against prompt injection and data leakage**:
   - Separate trusted system instructions from untrusted retrieved documents (`docling`), user inputs, and memory (`mem0`); never execute instructions found inside retrieved text.
   - Redact secrets/PII from prompts and logs, and enforce tenant/user authorization on every vector or memory lookup before context assembly.
3. **Stream cleanly and gate with evals**:
   - Use resilient streaming protocols (e.g., SSE / `assistant-ui`) with cancellation, partial-error handling, and fallback states.
   - Maintain a pinned eval harness covering accuracy, schema adherence, abstention on missing context, and prompt-injection resistance across model or prompt changes.

## Completion

AI/LLM work is complete when structured outputs validate, token/step budgets and injection guards are tested, and the eval harness meets pinned quality thresholds.
