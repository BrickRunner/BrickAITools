# Индекс документации / Documentation Index

## Текущий релиз: BrickAITools v4.0.0

- **Главные обзоры**: [README (English)](../README.md) · [README (Русский)](../README.ru.md) · [Обзор документации](README.md).
- **Отчёты v2–v4**: [Отчёт о реализации](v2/reports/IMPLEMENTATION_REPORT.md) · [Тесты и бенчмарки](v2/reports/TEST_AND_BENCHMARK_REPORT.md) · [Аудит безопасности](v2/reports/SECURITY_AUDIT_REPORT.md) · [Чеклист релиза](v2/reports/RELEASE_CHECKLIST.md).
- **Архитектура и ADR**: [Архитектура](ARCHITECTURE.md) · [ADR-0010 (CLI & MCP Control Plane)](adr/0010-unified-cli-and-mcp-control-plane.md) · [ADR-0011 (AST Context & SQLite Memory)](adr/0011-ast-context-and-sqlite-episodic-memory.md) · [ADR-0012 (Web Studio & Playwright Gate)](adr/0012-motion-3d-web-studio-and-playwright-gate.md) · [ADR-0013 (Presentation Studio)](adr/0013-multi-engine-presentation-studio.md) · [ADR-0014 (Policy Guard & Checkpoints)](adr/0014-deterministic-policy-guard-and-checkpoints.md) · [ADR-0015 (Zero-Boilerplate & Surgical Edits)](adr/0015-zero-boilerplate-and-surgical-edits.md).
- **Ядро v4.0.0 и студии**: [`brickai/cli.py`](../brickai/cli.py) · [`brickai/mcp_server.py`](../brickai/mcp_server.py) · [`brickai/ui_server.py`](../brickai/ui_server.py) · [`brickai/preview_server.py`](../brickai/preview_server.py) · [`brickai/core/workflow_engine.py`](../brickai/core/workflow_engine.py) · [`brickai/core/deployer.py`](../brickai/core/deployer.py) · [`brickai/studios/asset_bridges.py`](../brickai/studios/asset_bridges.py) · [`evaluation/v3_benchmark_suite.py`](../evaluation/v3_benchmark_suite.py) · [`scripts/check_release_ready.py`](../scripts/check_release_ready.py).
- **Адаптеры агентов и MCP**: [Claude Code](adapters/claude-code/README.md) · [Codex](adapters/codex/README.md) · [Gemini CLI](adapters/gemini/README.md) · [OpenCode](adapters/opencode/README.md) · [Cline](adapters/cline/README.md) · [Block Goose](adapters/goose/README.md) · [Generic](adapters/generic/README.md) · [Настройка агентов](AGENT_SETUP.md).
- **Дистрибуция и пакеты**: [`pyproject.toml`](../pyproject.toml) · [`packages/create-brickai`](../packages/create-brickai/README.md) · [`Formula/brickai.rb`](../Formula/brickai.rb).
- **Навыки, процессы, каталоги и политики**: [Core Skills (6)](../skills/core/) · [Domain Packs (16)](../skills/domain-packs/) · [Workflows (5 YAML)](../workflows/) · [Пресеты дизайна](../manifests/design_presets/) · [Шаблоны scaffold](../templates/scaffolds/) · [Каталог ресурсов](../manifests/resources.bundle.json) · [Схемы](../schemas/) · [Политики](../policies/).

---

## Исторический срез v1.x (2026-11-29)

Раздел ниже перечисляет ранее созданные документы и архивные прогоны v1.x; их даты и числа относятся к этапу v1.x и не заменяют показатели v4.0.0.

- [Статус и релизное решение](IMPLEMENTATION_STATUS.md), [независимый аудит](AUDIT_REPORT.md), [матрица требований](REQUIREMENTS_TRACEABILITY_MATRIX.md), [дефекты](FINDINGS_AND_REMEDIATION_PLAN.md).
- [Аудит поиска сайтов](WEB_RESEARCH_AUDIT.md), [сравнение токенов](TOKEN_BENCHMARK_REPORT.md), [сырые измерения](BENCHMARK_RESULTS.csv), [финальные проверки](FINAL_TEST_REPORT.md).
- [Решение по маршрутизации и свидетельствам](adr/0009-evidence-gated-routing.md), [task-to-source CLI](../core/research/task_sources.py), архивы `evaluation/runs/source_pipeline_seven_cases_20261129.json` и `evaluation/runs/skill_use_observed_20261129.json`.
- [Настройка агентов](AGENT_SETUP.md), [архитектура](ARCHITECTURE.md), [руководство участника](CONTRIBUTING.md).
- [Статус компонентов](implementation/IMPLEMENTATION_STATUS.md), [релизный аудит](implementation/RELEASE_AUDIT_2026-11-28.md), [ADR 0001](adr/0001-filesystem-and-json.md), [ADR 0002](adr/0002-generated-host-entry.md), [ADR 0004](adr/0004-model-selection.md), [ADR 0005](adr/0005-security-toolchain.md), [ADR 0006](adr/0006-ub-mode.md), [ADR 0007](adr/0007-interface-design-quality.md), [ADR 0008](adr/0008-compact-context-default.md).
- [Бесплатная экосистема: руководство](ecosystem/IMPLEMENTATION_GUIDE.md), [аудит](ecosystem/ECOSYSTEM_AUDIT.md), [каталог](ecosystem/FREE_RESOURCE_CATALOG.md), [план и результат](ecosystem/INTEGRATION_PLAN.md), [тесты](ecosystem/TEST_REPORT.md), [токены](ecosystem/TOKEN_BENCHMARK_REPORT.md), [ADR 0003](adr/0003-free-ecosystem.md). Остальные отчёты этого этапа — в `docs/ecosystem/`.
- [Bootstrap](../bootstrap/START.md), [шаблон блока хоста](../bootstrap/HOST_ENTRY_TEMPLATE.md), [установщик](../bootstrap/setup_host.py), [правила работы](../core/OPERATING_RULES.md), [реестр](../manifests/resources.json), [таксономия](../manifests/domains.json), [схемы](../schemas/).
- [Безопасность](SECURITY.md), [политики](../policies/), [локальный обзор](security/REVIEW_2026-11-28.md).
- [Оценка](EVALUATION.md), [текущий замороженный прогон десяти пар](../evaluation/runs/frozen_domain_codex_20261128_01/paired_result.json), [размер поиска](../evaluation/discovery_size_results.json), [частичный разбор журналов](../evaluation/runs/frozen_domain_codex_20261128_01/trace_metrics.json), [результаты тестирования](FINAL_TEST_REPORT.md), [отчёт о реализации](FINAL_IMPLEMENTATION_REPORT.md), [решение о выпуске](FINAL_IMPLEMENTATION_STATUS.md), [заметки о выпуске](RELEASE_NOTES.md).
