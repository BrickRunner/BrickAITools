# BrickAITools

Локальная библиотека инструкций, навыков и инструментов для ИИ агентов, работающих с кодом. Добавьте её в проект и установите короткий маршрут в корневой файл инструкций агента. Агент сможет выбирать ресурс под задачу, не загружая всю библиотеку в контекст.

[Русский](#быстрый-старт) · [English](#quick-start-english) · [Индекс документации](FINAL_DOCUMENTATION_INDEX.md)

## Быстрый старт

Нужны Python 3.9+ и `rsync`. Выполняйте команды **из корня своего проекта**. Замените `/path/to/BrickAITools` на путь к этой локальной копии:

```sh
rsync -a --exclude='.git' /path/to/BrickAITools/ ./BrickAITools/
python3 BrickAITools/bootstrap/setup_host.py --host . --agent codex --apply
```

Замените `codex` на `claude`, `gemini` или `opencode` для своего агента. Если используете несколько, опустите `--agent`: скрипт подготовит `AGENTS.md`, `CLAUDE.md` и `GEMINI.md`. Без `--apply` команда показывает план, не меняя файлы. Существующие инструкции вне блока BrickAITools сохраняются; повторный запуск обновляет блок.

Запустите агента **из корня своего проекта** и дайте ему обычную задачу, например: «Добавь REST API для заметок с тестами». Агент прочитает корневой файл инструкций и при необходимости откроет один подходящий Skill или руководство из `BrickAITools/`. Для OpenCode CLI укажите каталог явно:

```sh
opencode run --dir /absolute/path/to/my-project "Add a notes REST API with tests"
```

Команда копирует библиотеку без её Git метаданных; изменения можно сохранить вместе с вашим проектом. Для другого имени каталога передайте `--toolkit-dir <имя>`: путь должен указывать на эту копию внутри проекта. Настроенный GitHub remote пока не содержит коммитов, поэтому установка через `git submodule add` сейчас недоступна.

### Как это работает

| Агент | `--agent` | Файл инструкций в вашем проекте |
| --- | --- | --- |
| Codex | `codex` | `AGENTS.md` |
| Claude Code | `claude` | `CLAUDE.md` |
| Gemini CLI | `gemini` | `GEMINI.md` |
| OpenCode | `opencode` | `AGENTS.md` |

Установщик добавляет компактный блок с путём к библиотеке. Для простой знакомой задачи агент работает напрямую; для большой, незнакомой или рискованной открывает один подходящий ресурс. Если выбор неочевиден, он может выполнить:

```sh
python3 BrickAITools/core/context.py --task "debug a failing Python test"
```

Команда печатает выбранный локальный Skill или руководство. `--full-index` добавляет в инструкции полный список ресурсов, но увеличивает стартовый контекст. Для агента без поддержки этих файлов передайте инструкцию: «Прочитай `BrickAITools/bootstrap/START.md`, затем выбери один подходящий ресурс для задачи». Подробности и проверенная совместимость: [настройка агентов](AGENT_SETUP.md).

Для документации, зависящей от версии, определите версию установленного OpenCode и проверьте короткую фразу: `python3 BrickAITools/core/research/task_sources.py "Find official OpenCode Skills documentation" --detect-tool-version opencode --quote "Agent skills let OpenCode discover reusable instructions"`. `--installed-version` остаётся для версии, независимо установленной другим способом. `major_label_matches_reported` подтверждает совпадение метки major-версии, `found_in_page` — буквальное вхождение фразы. Прочитайте соседний `quote_context`: он может содержать отрицание или ограничения. `claim_status=unverified` сохраняется до проверки смысла и поведения на установленном клиенте.

### Что входит

- [Навыки](../.agents/skills/) для отладки, безопасности, REST API, интерфейсов, локального RAG и других задач.
- [Маршрутизатор задач](../core/task_router.py) и [поиск контекста](../core/context.py) для ручного выбора ресурса.
- [Руководство по внешним источникам](ecosystem/IMPLEMENTATION_GUIDE.md) для необязательного поиска документации и дополнительных инструментов.
- [Политика безопасности](../policies/SECURITY_POLICY.md) и [политика внешнего контента](../policies/EXTERNAL_CONTENT_POLICY.md).

Для локального ядра не нужны установка пакета, учётная запись, сеть или фоновый сервис. Каталог ресурсов не устанавливает внешние инструменты и MCP серверы. Возможности самого агента зависят от его настроек и прав; после подключения проверьте, что он видит корневые инструкции. Текущие результаты и ограничения: [статус](IMPLEMENTATION_STATUS.md) и [отчёт о тестах](FINAL_TEST_REPORT.md). Версия 1.0 ещё не выпущена.

### Разработка

Из корня BrickAITools выполните `python3 tests/validate.py` и `python3 -m unittest discover -s tests`. Дополнительно: [архитектура](ARCHITECTURE.md), [исходное техническое задание](BrickAITools_Documentation/) и [руководство для участников](CONTRIBUTING.md).

---

## English

BrickAITools is a local library of instructions, skills, and tools for coding agents. Add it to a project and install a short route in the agent's root instruction file. The agent can then select a resource for the task without loading the whole library into context.

### Quick start (English)

Requires Python 3.9+ and `rsync`. Run these commands **from your project's root**. Replace `/path/to/BrickAITools` with the path to this local checkout:

```sh
rsync -a --exclude='.git' /path/to/BrickAITools/ ./BrickAITools/
python3 BrickAITools/bootstrap/setup_host.py --host . --agent codex --apply
```

Replace `codex` with `claude`, `gemini`, or `opencode` for your agent. If you use several agents, omit `--agent` to prepare `AGENTS.md`, `CLAUDE.md`, and `GEMINI.md`. Without `--apply`, the command previews the change. Existing instructions outside the BrickAITools block are preserved; rerunning updates the block.

Start the agent **from your project's root** and give it a normal task, such as “Add a notes REST API with tests.” The agent reads the root instruction file and opens one relevant Skill or guide from `BrickAITools/` when useful. For OpenCode CLI, pass the project directory explicitly:

```sh
opencode run --dir /absolute/path/to/my-project "Add a notes REST API with tests"
```

The command copies the library without its Git metadata, so you can track it with your project. If you use another directory name, pass `--toolkit-dir <name>`; it must point to this checkout inside the project. The configured GitHub remote has no commits yet, so `git submodule add` cannot be used at present.

### How it works

| Agent | `--agent` | Instruction file in your project |
| --- | --- | --- |
| Codex | `codex` | `AGENTS.md` |
| Claude Code | `claude` | `CLAUDE.md` |
| Gemini CLI | `gemini` | `GEMINI.md` |
| OpenCode | `opencode` | `AGENTS.md` |

The installer adds a compact block pointing to the library. For small familiar tasks, the agent works directly. For substantial, unfamiliar, or high-risk work, it opens one relevant resource. When the choice is unclear, it can run:

```sh
python3 BrickAITools/core/context.py --task "debug a failing Python test"
```

The command prints a selected local Skill or guide. `--full-index` adds every resource to the instructions but uses more startup context. For an agent that does not support these instruction files, tell it: “Read `BrickAITools/bootstrap/START.md`, then select one relevant resource for this task.” See [agent setup](AGENT_SETUP.md) for details and tested compatibility.

For versioned documentation, use `core/research/task_sources.py` with `--detect-tool-version opencode` and `--quote` to check the installed OpenCode CLI and a short exact phrase. Use `--installed-version` when the version was established independently. `major_label_matches_reported` checks the page's major label; `found_in_page` checks literal text. Read `quote_context` for negation and caveats. Neither establishes runtime behavior, so `claim_status` remains `unverified` until that behavior is tested.

### Included resources

- [Skills](../.agents/skills/) cover debugging, security, REST APIs, interfaces, local RAG, and other tasks.
- The [task router](../core/task_router.py) and [context selector](../core/context.py) support manual resource selection.
- The [external sources guide](ecosystem/IMPLEMENTATION_GUIDE.md) covers optional documentation discovery and extra tools.
- The [security policy](../policies/SECURITY_POLICY.md) and [external content policy](../policies/EXTERNAL_CONTENT_POLICY.md) cover secrets and untrusted material.

The local core needs no package installation, account, network, or background service. A catalog entry does not install an external tool or MCP server. Agent capabilities still depend on settings and permissions; after setup, check that it sees the root instructions. See the [status](IMPLEMENTATION_STATUS.md) and [test report](FINAL_TEST_REPORT.md) for current results and limits. Version 1.0 is not yet released.

### Development

From the BrickAITools root, run `python3 tests/validate.py` and `python3 -m unittest discover -s tests`. See the [architecture](ARCHITECTURE.md), [original specifications](BrickAITools_Documentation/), and [contributor guide](CONTRIBUTING.md) for more context.
