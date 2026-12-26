# BrickAITools v5.2.0

[English](README.md) · [Русский](README.ru.md)

**Staff-Grade AI Engineering & Design Studio OS** — Python CLI (`brickai`) без обязательных сторонних runtime-зависимостей, нативный stdio + HTTP/SSE MCP-сервер (**27 инструментов**), полиглотная AST-карта символов и эпизодическая память на SQLite FTS5, **Staff-Grade Harness** (`brickai spec`, `Immutability Guard` на залоченные контрактные тесты, `RETRY_BUDGET_EXCEEDED`, `Simplification Pass`), **Cross-Model Adversarial Reviewer** (`brickai review --cross-model --exclude-family`), непробиваемые Git pre-commit хуки (`brickai hooks install`), эфемерная песочница Docker/Podman/worktree (`brickai sandbox`), трекер KPI (`brickai kpi`) и **Design Mode v3.2** (10 премиальных архетипов, A/B арт-дирекшен `brickai design brief`, Anti-AI-Slop v2.0 + Craft Gates, 2026 WebGPU/TSL/R3F + Native Motion и живая верификация в Chrome Playwright).

![Предпросмотр локальной панели управления BrickAITools](docs/assets/control-plane-preview.svg)

---

## Установка за 10 секунд

![Демонстрация установки и работы BrickAITools](docs/assets/brickai-demo.gif)

Требуется **Python 3.9+** (нулевые обязательные внешние runtime-зависимости). Node.js >= 18 опционален для `create-brickai`.

```sh
# 1. Изолированная установка CLI через pipx (из PyPI после публикации или напрямую из GitHub)
pipx install brickai
# Или из репозитория / локального клона:
pipx install git+https://github.com/BrickRunner/BrickAITools.git

# 2. Node ESM-инициализатор без зависимостей (настройка инструкций хоста и MCP)
npx create-brickai --apply

# 3. Homebrew (см. Formula/brickai.rb)
brew install --HEAD Formula/brickai.rb

# 4. Установка для разработки и прогона тестов
pip install -e ".[dev]"
```

---

## Быстрый старт

```sh
# Инициализация компактных инструкций, MCP-конфигов и Git pre-commit гейта:
brickai init --host all --profile auto --apply --target .
brickai hooks install

# Полный Staff-Grade и Design Mode v3.2 конвейер:
brickai spec task-01 "Add idempotent checkout" --tier high --lock-test tests/contracts/
brickai design brief "Nexus" "Crypto perpetuals trading platform" --3d
brickai review --cross-model gemini --exclude-family claude
brickai sandbox "pytest -q" --backend auto --read-only
brickai kpi --commits 50

# Детерминированная генерация шаблонов вместо траты LLM-токенов на бойлерплейт
brickai scaffold --list
brickai scaffold fastapi-service --out-dir ./services/api

# Создать новый проект с нуля из стартового шаблона (saas-fullstack, creative-landing, deck-keynote, video-explainer, ai-rag-app)
brickai new creative-landing ./my-landing

# Запуск двуязычной (EN / RU) локальной панели управления Web UI Control Plane (темы Obsidian / Paper, doctor, каталог, Spec-Gate, память)
brickai ui
# Или вывод автономного HTML в stdout:
brickai ui --dump-html

# Синхронизация командной памяти и Дизайн-ДНК через Git:
brickai memory sync export --file .brickai/team_memory.json

# Живой предпросмотр собранной Web-, Deck- или Video-студии с hot-reload
brickai preview ./dist

# Запуск нативного JSON-RPC 2.0 MCP-сервера по stdio с изоляцией корня и проверка окружения
brickai mcp serve --root .
brickai doctor --json
```

Доступные профили `--profile` для `brickai init` и `npx create-brickai`: `auto`, `minimal`, `fullstack`, `creative`, `ai-app`.

---

## Ключевые возможности

![Архитектура конвейера BrickAITools Studio OS](docs/assets/studios-overview.svg)

### ADR-0015 Zero-Boilerplate и точечные правки
- **Полиглотная AST-карта символов (`brickai context map`)**: карта символов с бюджетом токенов (`--max-tokens 4000`), сокращающая входной контекст на **-92.3%** (`100,190 -> 7,716` токенов на `brickai/core/`).
- **Детерминированный генератор шаблонов (`brickai scaffold`)**: 5 встроенных шаблонов (`fastapi-service`, `react-motion-section`, `r3f-scene`, `deck-starter`, `github-ci`), **-93.69%** токенов по сравнению с генерацией файлов через LLM.
- **Точечный патчер (`brickai patch`)**: ограниченные блоки `SEARCH/REPLACE` и Python `ast_codemod` с жёстким запретом полного перезаписывания файлов длиннее 80 строк (`FULL_REWRITE_BANNED`, **-96.68%** токенов правки).
- **Linter-First автоисправление (`brickai autofix`)**: запускает `ruff`, `biome`/`eslint`/`prettier`, `gofmt` или встроенный нормализатор с проверкой синтаксиса; `brickai.core.autofix.autofix_files(..., typecheck=True)` также поддерживает `tsc`, `pyright`, `mypy`, `go vet` и `cargo check`. См. [ADR-0015](docs/adr/0015-zero-boilerplate-and-surgical-edits.md).

### Spec-Gate и параллельные воркеры в `git worktree`
- **Чекпоинты и Spec-Gate (`brickai checkpoint`, `brickai workflow run`)**: атомарные состояния `.brickai/checkpoints/*.json`, блокирующие этап реализации до подтверждения `spec_approved: true`.
- **Параллельные задачи (`brickai workflow parallel`)**: изолированный запуск конкурирующих задач в отдельных ветках `git worktree` (`--tasks <tasks.json> --max-workers 4`).

### Design-DNA и эпизодическая память
- **Память SQLite FTS5 BM25 (`brickai memory record|query|prune`)**: локальная (`.brickai/memory.db`) и глобальная (`~/.brickai/memory.db`) память с автоматическим редактированием секретов и TTL-очисткой.
- **Глобальный профиль Design-DNA (`brickai memory design-dna --save-json ...|--show`)**: сохраняет палитры, типографику, тему и запрещённые паттерны между проектами.

### 3 конфиг-управляемые креативные студии
- **Web & 3D Studio (`brickai web-build`, `brickai web-verify`, `brickai web-extract`)**: компилирует `site.manifest.json` по 4 пресетам (`editorial-swiss`, `spatial-3d-dark`, `neo-brutalist-craft`, `minimal-luxury` в [`manifests/design_presets/`](manifests/design_presets/)) и проверяет результат через Playwright + статический аудит Anti-AI-Slop и Vision Critic (**-93.54%** токенов).
- **Presentation Studio (`brickai deck init|build|verify|export`)**: компилирует `deck.manifest.json` для `slidev`, `reveal` и `marp` с системой оформления Swiss/Editorial 16:9, проверками чередования макетов и лимита `> 85` слов на слайд, а также экспортом в нативный OpenXML `.pptx`, `pdf` и `html` (**-90.33%** токенов).
- **Video Studio (`brickai video init|build|verify|render|voiceover`)**: компилирует `video.manifest.json` для `hyperframes`, `motion-canvas` и `manim`, генерирует `subtitles.srt`, `storyboard.html`, локальную TTS-озвучку (`kokoro`, `piper`, `say`, `espeak-ng`) с автосинхронизацией и рендер MP4 через fallback `ffmpeg-direct` (**-87.88%** токенов).

### Безопасный инжест контента, preflight деплоя и мосты к Figma/Blender
- **SSRF-защищённый инжест (`brickai ingest`)**: преобразует публичные `http(s)` URL и локальные документы в Markdown с маскированием секретов (**-82.44%** токенов).
- **Deploy Preflight (`brickai deploy <cloudflare|vercel|docker|fly>`)**: проверяет отсутствие незаигноренных `.env` и критических уязвимостей перед генерацией конфигов платформы.
- **Мосты Figma и Blender (`brickai bridge figma|figma-mcp|blender|blender-script`)**: импортирует токены Figma/DTCG и `talk-to-figma-mcp` в пресеты, прикрепляет `.glb`-ассеты Blender к манифестам и генерирует `bpy`-скрипты экспорта для `blender-mcp`.

---

## Полный состав (Inventory)

| Слой | Количество | Расположение |
| :--- | :---: | :--- |
| **Каталог OSS-ресурсов** | **102** (`70` tools, `13` skills, `14` knowledge, `2` workflows, `3` roles) | [`manifests/resources.bundle.json`](manifests/resources.bundle.json) |
| **Нативные MCP-инструменты (stdio JSON-RPC 2.0)** | **14** (`brickai_detect_stack` .. `brickai_ingest`) | [`brickai/mcp_server.py`](brickai/mcp_server.py) |
| **Базовые инженерные навыки (Core Skills)** | **6** (`architecture-design`, `controlled-implementation`, `requirements`, `security-review`, `systematic-debugging`, `verification`) | [`skills/core/`](skills/core/) |
| **Автоактивируемые доменные пакеты (Domain Packs)** | **16** (Web/3D, Deck, Video, Auth/Payments, DB Migrations, Mobile, AppSec, Load Testing, AI/LLM Agents и др.) | [`skills/domain-packs/`](skills/domain-packs/) |
| **Декларативные YAML-процессы (Workflows)** | **5** (`standard-feature`, `high-risk-change`, `web-studio-build`, `presentation-build`, `video-studio-build`) | [`workflows/`](workflows/) |

---

## Подтверждённые бенчмарки

Измерено непосредственно в текущем репозитории (`python3 -m pytest -q`, `python3 tests/validate.py --require-schema`, `python3 evaluation/llm_comparison_report.py`, `python3 scripts/check_release_ready.py`) — подробности в [Отчёте сравнительного бенчмарка](docs/v2/reports/LLM_COMPARISON_BENCHMARK.md):

| Проверка / Бенчмарк | Базовый уровень | BrickAITools v5.0.0 | Результат |
| :--- | :---: | :---: | :---: |
| **Полный набор тестов (`pytest`)** | — | `361 passed` (`0` failed, `0` skipped, `25.99s`) | PASS |
| **Валидатор реестра и схем** | — | `102` ресурса (`0 issue(s)`) | PASS |
| **Проверка релиза (`check_release_ready.py`)** | — | `pyproject.toml`, `create-brickai`, `Formula/brickai.rb`, манифесты | PASS |
| **Совокупная экономия токенов (`v3_benchmark_suite`)** | `158,644` токенов | `12,562` токенов | **-92.08%** (`8/8` PASS) |
| **Маршрутизация контекста (`evaluation/tasks.json`)** | `10,207` токенов | `772.2` в среднем | **-92.43%** (`9/10` exact, `20/20` routing) |

---

## Документация, адаптеры и пакеты

- [Обзор документации (RU / EN)](docs/README.md)
- [Полный индекс документации](docs/FINAL_DOCUMENTATION_INDEX.md)
- [Отчёт о реализации (v2/v4)](docs/v2/reports/IMPLEMENTATION_REPORT.md) и [Отчёт о тестах и бенчмарках](docs/v2/reports/TEST_AND_BENCHMARK_REPORT.md)
- [Архитектура](docs/ARCHITECTURE.md) и [ADR-0015: Zero-Boilerplate и точечные правки](docs/adr/0015-zero-boilerplate-and-surgical-edits.md)
- [Настройка агентов](docs/AGENT_SETUP.md) и [Точка входа bootstrap](bootstrap/START.md)
- **Адаптеры хостов и MCP**:
  - [Claude Code](docs/adapters/claude-code/README.md) · [Codex](docs/adapters/codex/README.md) · [Gemini CLI](docs/adapters/gemini/README.md) · [OpenCode](docs/adapters/opencode/README.md)
  - [Cline MCP](docs/adapters/cline/README.md) · [Block Goose MCP](docs/adapters/goose/README.md) · [Generic](docs/adapters/generic/README.md)
- **Пакеты и дистрибуция**:
  - [`packages/create-brickai`](packages/create-brickai/README.md) (`npx create-brickai`)
  - [`packages/vscode-brickai`](packages/vscode-brickai/README.md) (расширение VS Code и Cursor со встроенным Webview)
  - [`Formula/brickai.rb`](Formula/brickai.rb) (`brew tap BrickRunner/homebrew-tap && brew install brickai`)
  - [`.github/workflows/brickai-review.yml`](.github/workflows/brickai-review.yml) (GitHub Action для 5-ролевого PR-ревью)
  - Опциональные бинарники (`playwright`, `ruff`, `biome`, `ast-grep`): `brickai setup-tools --apply`
- **Политики**: [Политика безопасности](policies/SECURITY_POLICY.md) · [Политика внешнего контента](policies/EXTERNAL_CONTENT_POLICY.md) · [Политика разрешений инструментов](policies/TOOL_PERMISSION_POLICY.md)
