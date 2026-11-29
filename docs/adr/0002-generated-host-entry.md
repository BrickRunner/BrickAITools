# ADR 0002 — Generated host resource index

Date: 2026-11-28. Status: proposed. Related decision: ADR 0001.

## Context

The first nested-host setup added a one-line pointer to `bootstrap/START.md`. Codex then had to open bootstrap and discover a Skill. Three early fixture pairs did not meet the 30% input-token target; two consumed more tokens than baseline. These pairs used different toolkit snapshots and are retained as historical exploratory evidence.

## Decision under evaluation

`bootstrap/setup_host.py` renders an index from canonical Skill and domain-guide metadata in `manifests/resources.json` into a marked block in each host instruction file. The agent can select a Skill or domain-guide path directly. Rerunning setup refreshes the block. The script rejects incomplete or duplicate blocks and nonregular host entries and preserves surrounding project instructions.
The `--agent` option limits writes to the selected agent's host file; without it, setup retains the original all-agent behavior. This avoids adding unused agent entry files to a single-agent project but is not yet a proven token optimization.

## Alternatives

Keep the one-line bootstrap pointer, embed every Skill body, or require manual host configuration. The index exposes direct choices with less startup text than full Skill bodies but more than a pointer. Two variants that reduced Skill reads for self-contained tasks were also tested on RAG. The softer rule increased input tokens further; the strict rule reduced explicit reads but had a held-out quality regression. Neither was adopted.

## Consequences and evidence

The original Skill-only block was 356 tokens under the `cl100k_base` proxy. Ten matched exploratory Codex fixture pairs using it passed their task verifiers and had no scored quality regression, but the toolkit used 8.53% more input tokens in aggregate. A later full run on one frozen Skill-only snapshot showed 20.96% more input tokens. The softer selective-rule RAG trial used 30.97% more input tokens than its matched baseline; both variants passed 6/7 independent questions. A strict gate used 2.10% more input tokens and passed 6/7 versus the baseline's 7/7 independent questions. These trials do not show the desired 30% saving.

The Skill-only index routed CAD, trading, and statistical-model tasks to the generic controlled-implementation Skill despite having more specific domain guides. The revised block lists seven domain guides with paths and asks the agent to prefer a matching guide. In three targeted frozen pairs, the agent read the intended guide in every toolkit run and all verifiers passed. Aggregate input tokens still rose by 8.58% with all-agent setup. With Codex-only setup, they rose by 6.26%; one task improved while CAD worsened. A subsequent full ten-pair Codex-only frozen run also read the appropriate guides and passed all primary verifiers, but used 21.56% more input tokens with no scored quality regression. These are separate single-run comparisons, not evidence of aggregate token savings. The revised block is 2,996 characters, roughly 749 tokens by characters/4; this rough figure is not directly comparable to the prior tokenizer measurement.

The block tells agents to treat external content as untrusted and use permissions for consequential actions. It contains paths and resource descriptions, not executable code. Registry changes require rerunning setup to avoid stale host entries. The strategy remains proposed until representative evaluations support a release decision.
In one separate RAG pair, installing only Codex's `AGENTS.md` used 24.85% more input tokens and answered 5/7 held-out questions versus 6/7 for baseline. This single result does not establish a general effect, but it prevents a claim of measured savings for `--agent codex`.

[OpenAI's project Skill placement guidance](https://developers.openai.com/api/reference/cli) identifies `.agents/skills/` as the project directory. A local Codex CLI diagnostic showed a symlinked Skill name in startup context without commands (`evaluation/agent_discovery/codex_native_skill_symlink.json`). However, a three-pair trial with native Skill links and a short host entry consumed 44.22% more input tokens than baseline, with no RAG held-out gain. This alternative was not adopted. A separate conditional-core trial also increased tokens by 45.49% across three pairs, despite removing explicit core reads.

An internal three-pair comparison against an unoptimized full-library startup block showed that selective loading can reduce total input by 16.36% overall. The full block's last section was visible to Codex without file reads, so the comparator was actually loaded. RAG alone saved 35.72% input but fell from 5/7 to 4/7 held-out questions. This fails the no-quality-regression condition and is not evidence that the toolkit saves tokens relative to an agent without the toolkit. The generated index remains under evaluation.

The benchmark runner was later changed to execute every no-toolkit baseline before creating the toolkit snapshot, then remove each workspace after archiving. The first full ten-task run with this isolation and RAG fixture 1.1.0 used 10.45% more input tokens with the generated index. All primary verifiers passed, but RAG held-out coverage fell from 5/7 to 4/7. The decision remains under evaluation; the historical runs above used neighboring variant workspaces and should not be treated as equally isolated evidence.

The next full run also initialized both variants as Git projects, eliminating `not a git repository` errors from the traces. It still used 13.86% more input tokens and reduced RAG held-out coverage from 6/7 to 5/7. The additional file reads from the toolkit remain a plausible contributor to the higher cost, but the trace parser covers only explicit `cat`/`sed` output.

A later alternative shortened the host block to 801 characters and printed one intent-ranked resource through `core/context.py`. After fixing its combined `--task`/`--file` interface, all ten toolkit tasks selected the intended resource and passed their primary verifiers. The full matched run used 26.28% more input tokens, while RAG held-out coverage improved from 4/7 to 6/7. The lean host block was rejected as the default because it did not satisfy the token condition; the direct index above remains the default. `core/context.py` remains available for explicit one-resource loading.
