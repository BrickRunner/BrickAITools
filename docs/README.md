# BrickAITools v4.0.0 — Документация / Documentation

[Русский (`README.ru.md`)](../README.ru.md) · [English (`README.md`)](../README.md) · [Индекс документации](FINAL_DOCUMENTATION_INDEX.md)

**BrickAITools v4.0.0** — AI Engineering & Creative Studio OS: устанавливаемый Python-пакет (`brickai`) без обязательных сторонних runtime-зависимостей, нативный 14-инструментный stdio MCP-сервер, полиглотная AST-карта символов и память на SQLite FTS5, детерминированный Policy & Sandbox Guard, параллельный оркестратор на `git worktree`, три конфиг-управляемые креативные студии (Web/3D, Presentation Decks, Video) и локальный Web UI Control Plane.

---

## Быстрый старт (v4.0.0, RU)

Требуется **Python 3.9+** (Node.js >= 18 опционален для `npx create-brickai`).

```sh
# Установка через pipx или editable-режим для разработки
pipx install brickai
# Или из локального клона:
pip install -e ".[dev]"

# Или через Node ESM-инициализатор / Homebrew
npx create-brickai --apply
brew install --HEAD ../Formula/brickai.rb
```

Инициализация хост-проекта, настройка MCP и запуск Control Plane:

```sh
brickai init --host all --profile auto --dry-run --target .
brickai init --host all --profile auto --apply --target .
brickai ui
brickai mcp serve --root .
brickai doctor --json
```

### Поддерживаемые агенты и адаптеры

| Агент / Клиент | Адаптер | Конфигурация |
| :--- | :--- | :--- |
| Claude Code | [adapters/claude-code](adapters/claude-code/README.md) | `CLAUDE.md`, `.mcp.json` |
| Codex CLI | [adapters/codex](adapters/codex/README.md) | `AGENTS.md`, `.codex/config.toml` |
| Gemini CLI | [adapters/gemini](adapters/gemini/README.md) | `GEMINI.md`, `.gemini/settings.json` |
| OpenCode | [adapters/opencode](adapters/opencode/README.md) | `AGENTS.md`, `opencode.json` |
| Cline (MCP) | [adapters/cline](adapters/cline/README.md) | `.cline/mcp_settings.json` |
| Block Goose (MCP) | [adapters/goose](adapters/goose/README.md) | `~/.config/goose/config.yaml` |
| Универсальный хост | [adapters/generic](adapters/generic/README.md) | `bootstrap/START.md` |

### Ключевые ресурсы и отчёты v2–v4

- [Отчёт о реализации (v2/v4)](v2/reports/IMPLEMENTATION_REPORT.md) и [Отчёт о тестах и бенчмарках](v2/reports/TEST_AND_BENCHMARK_REPORT.md).
- [ADR-0015: Zero-Boilerplate и точечные правки](adr/0015-zero-boilerplate-and-surgical-edits.md) и [все ADR (`0001`–`0015`)](adr/).
- [Архитектура](ARCHITECTURE.md), [Настройка агентов](AGENT_SETUP.md), [Индекс документации](FINAL_DOCUMENTATION_INDEX.md), [Руководство участника](CONTRIBUTING.md).
- [Базовые навыки (6 Core Skills)](../skills/core/), [Доменные пакеты (16 Domain Packs)](../skills/domain-packs/), [Декларативные YAML-процессы (5 Workflows)](../workflows/).
- [Каталог ресурсов (102 OSS-ресурса)](../manifests/resources.bundle.json), [Политика безопасности](../policies/SECURITY_POLICY.md) и [Политика внешнего контента](../policies/EXTERNAL_CONTENT_POLICY.md).

### Проверка и разработка (из корня BrickAITools)

```sh
python3 tests/validate.py --require-schema
python3 -m brickai.core.manifest_compiler --check
python3 -m pytest -q
python3 scripts/check_release_ready.py
```

<details>
<summary>Архивный способ подключения v1.x (локальная копия без установки пакета)</summary>

Для автономного копирования без установки CLI (`rsync` + `bootstrap/setup_host.py`):

```sh
rsync -a --exclude='.git' /path/to/BrickAITools/ ./BrickAITools/
python3 BrickAITools/bootstrap/setup_host.py --host . --agent codex --apply
python3 BrickAITools/core/context.py --task "debug a failing Python test"
```

Подробности исторического этапа v1.x: [маршрутизатор задач](../core/task_router.py), [поиск контекста](../core/context.py), [руководство по внешним источникам](ecosystem/IMPLEMENTATION_GUIDE.md), [статус v1.x](IMPLEMENTATION_STATUS.md), [отчёт о тестах v1.x](FINAL_TEST_REPORT.md).

</details>

---

## Quick Start (v4.0.0, English)

Requires **Python 3.9+** (Node.js >= 18 is optional for `npx create-brickai`).

```sh
# Install via pipx or editable mode for development
pipx install brickai
# Or from a local clone:
pip install -e ".[dev]"

# Or via Node ESM bootstrapper / Homebrew
npx create-brickai --apply
brew install --HEAD ../Formula/brickai.rb
```

Initialize a host project, wire MCP servers, and open the local Control Plane:

```sh
brickai init --host all --profile auto --dry-run --target .
brickai init --host all --profile auto --apply --target .
brickai ui
brickai mcp serve --root .
brickai doctor --json
```

### Supported Agents & Adapters

- **Instruction & MCP hosts**: [Claude Code](adapters/claude-code/README.md), [Codex](adapters/codex/README.md), [Gemini CLI](adapters/gemini/README.md), [OpenCode](adapters/opencode/README.md), [Generic](adapters/generic/README.md)
- **MCP clients**: [Cline](adapters/cline/README.md), [Block Goose](adapters/goose/README.md)
- **Packages**: [`packages/create-brickai`](../packages/create-brickai/README.md), [`Formula/brickai.rb`](../Formula/brickai.rb)

### Key Documents & Reports

- [Implementation Report](v2/reports/IMPLEMENTATION_REPORT.md) · [Test & Benchmark Report](v2/reports/TEST_AND_BENCHMARK_REPORT.md) · [Release Checklist](v2/reports/RELEASE_CHECKLIST.md) · [Security Audit Report](v2/reports/SECURITY_AUDIT_REPORT.md)
- [ADR-0015: Zero-Boilerplate and Surgical Edits](adr/0015-zero-boilerplate-and-surgical-edits.md) · [Architecture](ARCHITECTURE.md) · [Agent Setup](AGENT_SETUP.md) · [Documentation Index](FINAL_DOCUMENTATION_INDEX.md) · [Contributor Guide](CONTRIBUTING.md)
- [Core Skills (6)](../skills/core/) · [Domain Packs (16)](../skills/domain-packs/) · [YAML Workflows (5)](../workflows/) · [Compiled Catalog (102 resources)](../manifests/resources.bundle.json)
- [Security Policy](../policies/SECURITY_POLICY.md) · [External Content Policy](../policies/EXTERNAL_CONTENT_POLICY.md)

### Verification (from BrickAITools root)

```sh
python3 tests/validate.py --require-schema
python3 -m brickai.core.manifest_compiler --check
python3 -m pytest -q
python3 scripts/check_release_ready.py
```
