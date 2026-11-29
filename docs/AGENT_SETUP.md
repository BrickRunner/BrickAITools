# Agent setup and compatibility

## OpenCode CLI host selection, проверено 2026-11-29

Для сквозного теста изолированной REST-заготовки понадобился явный `opencode run --dir /absolute/path/to/host "<task>"`. Без `--dir` процесс, запущенный с `cwd` временного host, всё равно открыл исходный BrickAITools; этот прогон признан ошибкой тестового harness. С `--dir` OpenCode 1.18.29 прочитал host README, `rest-api-implementation/SKILL.md`, два references, реализовал `app.py`, создал `EVALUATION.md` и прошёл `python3 verify.py` (3/3). Доказательство: `evaluation/runs/opencode_rest_live_20261129_02/` и `evaluation/agent_discovery/agent_probe_current_20261129.json`. Это один CLI и одна инженерная задача; автоматическое обнаружение root `AGENTS.md` в trace отдельно не видно.

## Compact host entry (2026-11-29)

`setup_host.py --apply` now writes a short host block by default. It directs small, familiar tasks to work without opening BrickAITools files and substantial or high-risk tasks to one relevant Skill or guide. Other tasks can use `core/context.py --task "<short task>"` once. The complete Skill and domain-guide list remains available with `--full-index`; this is an opt-in mode that uses more startup context. Existing marked blocks are replaced on rerun, while surrounding project instructions are preserved. `--inline-primary` remains experimental and can use more tokens than either index.

The generated block decreased from 667 to 274 `cl100k_base` proxy tokens. This is not provider-reported task usage; the counted content fields in the Codex diagnostic changed by only about 3.0%, while global instructions and tools remain. See [`ADR 0008`](adr/0008-compact-context-default.md) and [`token report`](ecosystem/TOKEN_BENCHMARK_REPORT.md).

## Free ecosystem addendum (2026-11-28)

`core/task_router.py` and `core/research/search.py` are opt-in CLI commands; the generated host entry remains on its prior, benchmarked layout because the new default candidate increased input tokens and worsened Brier score. `core/integrations/playwright_mcp.py` emits a pinned Playwright MCP stdio preview but does not register a server. Codex `mcp -c ... get playwright` recognized the temporary config; direct protocol and UI checks passed in `evaluation/runs/ecosystem_playwright_pilot_20261128.json`. This is not an agent task execution. Claude Code remains blocked by account hold and Gemini CLI by `UNSUPPORTED_CLIENT`; OpenCode's earlier 11-Skill discovery does not prove task use. See `docs/ecosystem/RESOURCE_COMPATIBILITY_MATRIX.md` and `docs/ecosystem/IMPLEMENTATION_GUIDE.md`.

Reviewed against official agent documentation on 2026-11-28. Root instruction files are available when an agent starts in this repository. For a nested `BrickAITools/` directory, run `python3 BrickAITools/bootstrap/setup_host.py --host . --agent codex` from the host root to preview, then add `--apply`. Select `opencode`, `claude`, or `gemini` as needed. Omitting `--agent` writes all three host files for a project that uses several agents. The command inserts a marked compact block into the selected file (`AGENTS.md`, `CLAUDE.md`, or `GEMINI.md`). Existing text outside the block is preserved; rerunning updates the generated block. The default source is `bootstrap/HOST_ENTRY_COMPACT_TEMPLATE.md`; `--full-index` uses `bootstrap/HOST_ENTRY_TEMPLATE.md` and current names and descriptions from `manifests/resources.json`.

| Agent | Observed version | Entry | Skill path | Local evidence |
|---|---|---|---|---|
| Codex | 0.172.0 | `AGENTS.md` | `.agents/skills/` | Root entry and 11 Skills observed; ten paired fixture tasks executed |
| Claude Code | 2.1.314 | `CLAUDE.md` | `.claude/skills/` symlinks | Read-only task blocked by account hold |
| OpenCode | 1.18.29 | `AGENTS.md` | `.agents/skills/`, `.claude/skills/` | 11 project Skills enumerated; task execution unavailable without provider credentials on this machine |
| Gemini CLI | 0.62.0 | `GEMINI.md` | `.agents/skills/` | Skill listing blocked by `UNSUPPORTED_CLIENT` |
| Generic Markdown agent | varies | explicit read request | registry/manual read | fallback only |

`interface-design` is a direct route in the compact block. `ub-mode` and other resources remain discoverable through `python3 BrickAITools/core/context.py --task "<short task>"` or the `--full-index` entry. Unit tests verify both entry modes and local selection. Codex prompt diagnostics see the compact block; the design pair confirmed one Codex task read `interface-design`. Historical counts in the table describe the earlier observation, not the current 13-Skill registry.

Codex instruction and Skill discovery: [AGENTS.md guide](https://learn.chatgpt.com/docs/agent-configuration/agents-md), [Skills guide](https://learn.chatgpt.com/docs/build-skills). Claude: [memory](https://code.claude.com/docs/en/memory), [Skills](https://code.claude.com/docs/en/skills). OpenCode: [instructions](https://opencode.ai/docs/instructions), [Skills](https://opencode.ai/docs/skills). Gemini CLI: [context](https://geminicli.com/docs/cli/gemini-md/), [Skills](https://geminicli.com/docs/cli/skills/). Adapter details: [Codex](adapters/codex/README.md), [Claude](adapters/claude-code/README.md), [OpenCode](adapters/opencode/README.md), [Gemini](adapters/gemini/README.md), [generic](adapters/generic/README.md).

The compact host block makes common Skill choices visible at startup but does not guarantee that a CLI automatically registers Skills inside a nested toolkit. The agent can read the selected Skill path explicitly. Authentication, trust settings, and local agent policy can still prevent loading. On this machine Claude Code reported an account hold, and Gemini CLI returned `IneligibleTierError: UNSUPPORTED_CLIENT` after session-only trust was enabled. Check the agent's loaded instructions and Skill list on each host.

`--inline-primary` is an experimental alternative for a host with a regular `README.md` of at most 64 KiB: it selects one resource from that README and places its full text in the generated host block. If the README is missing, symlinked, too large, or has no match, the ordinary index is installed. Re-run setup after changing the README and check relevance when the task changes. In two three-task Codex comparisons, this mode increased total input tokens by 12.56% and 18.96% versus no toolkit, so it is not the default. The second comparison avoided explicit rereading of the selected Skill but still read references; RAG quality improved, while aggregate token efficiency did not (`evaluation/runs/inline_primary_20261128_01/`, `evaluation/runs/inline_primary_dedup_20261128_01/`).

A Codex-only experiment linked the toolkit Skills into the host's native `.agents/skills/` directory and confirmed one Skill name was visible without a file read. Three matched tasks then used 44.22% more total input tokens than baseline, so native symlinks are not the default installer behavior. The measured result and its limited scope are recorded in `evaluation/runs/native_skills_20261128_01/comparison.json`.
## Предварительный выбор Skill для Codex

Для проекта с известным основным типом работ можно передать точный идентификатор Skill при настройке хоста:

```sh
python3 BrickAITools/bootstrap/setup_host.py --host . --agent codex --primary-resource local-rag-pipeline --apply
```

Режим помещает один проверенный при ревью Skill в блок BrickAITools. Для других задач агент может воспользоваться локальным поиском. Настройки хоста вне блока сохраняются. Повтор стандартной команды без `--primary-resource` возвращает обычный компактный блок. Этот режим экспериментальный. Данные о расходе и проверках качества приведены в [токеновом отчёте](TOKEN_BENCHMARK_REPORT.md).
