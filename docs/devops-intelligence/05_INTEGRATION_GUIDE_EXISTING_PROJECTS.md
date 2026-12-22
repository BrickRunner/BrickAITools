# 05. Как влить BDI в существующие проекты с BrickAITools

Этот гайд пошагово показывает, как подключить **BrickAITools DevOps Intelligence (BDI)** в проекты, где уже используется BrickAITools (`v5.0.0` или ниже), **без поломки текущих конфигов, CLI, MCP и CI**.

---

## Вариант 1 — Обновить установленный пакет (рекомендуемый)

Если проект использует `brickai` через pip / Homebrew / npm:

```bash
# 1. Обновить BrickAITools
pip install --upgrade brickai
# или через Homebrew:
brew update && brew upgrade brickai

# 2. Проверить версию и статус BDI
brickai --version          # ожидается 5.1.0
brickai devops status --json
```

> Никаких новых обязательных зависимостей не добавлено (`dependencies = []`).
> Существующие команды (`brickai init`, `doctor`, `audit`, `mcp serve`, `ui`, `review`, `launch`) продолжают работать без изменений.

---

## Вариант 2 — Если BrickAITools встроен как git-submodule или локальная папка

```bash
cd path/to/your-project
git submodule update --remote BrickAITools   # если submodule
# или:
cd BrickAITools && git pull origin main && pip install -e ".[dev]"
```

Проверьте целостность:
```bash
python3 -m pytest -q
python3 -m brickai.cli devops status --json
```

---

## Шаг 1. Сделать read-only скан существующего проекта

В корне вашего проекта выполните (записи в репозиторий не будет, создаётся только локальная БД `.brickai/devops.sqlite3`):

```bash
brickai devops scan --path . --json
```

Вы получите:
- `project.id` (сохраните его, например `prj_...`)
- `profile` — стек, пакетные менеджеры, lockfile'ы, тесты, существующие `.github/workflows/*`, предупреждения о prompt-injection
- `maturity` — оценка зрелости по 8 измерениям (неизвестные данные помечены как `unknown`)

Убедитесь, что `.brickai/` добавлен в `.gitignore`:
```bash
echo ".brickai/" >> .gitignore
```

---

## Шаг 2. Сгенерировать CI/CD план и проверить diff (без перезаписи ваших воркфлоу)

```bash
brickai devops plan <project_id> --target-path .github/workflows/brickai-ci.yml --json
```

BDI:
- **НЕ** перезаписывает ваши существующие воркфлоу (они попадают в `conflicts` как сохранённые);
- генерирует отдельный `brickai-ci.yml` с `permissions: contents: read`, закреплёнными версиями actions, таймаутами и concurrency;
- прогоняет статический валидатор (`validate_github_workflow`).

При желании проверить готовый файл вручную:
```bash
brickai devops validate <plan_id> --json
```

---

## Шаг 3. Подключить MCP-инструменты BDI (опционально)

Если в проекте уже настроен MCP-сервер `brickai mcp serve` (в Claude Code, Codex, Gemini CLI, Cursor и т.д.), **перенастраивать ничего не нужно** — 6 новых инструментов регистрируются автоматически при перезапуске MCP-сессии:

- `brickai_devops_status`
- `brickai_devops_scan`
- `brickai_devops_maturity`
- `brickai_devops_plan_workflow`
- `brickai_devops_validate_workflow`
- `brickai_devops_diagnose`

---

## Шаг 4. Локальный HTTP API и вебхуки (опционально)

При запуске `brickai ui` автоматически становятся доступны эндпоинты `/api/v1/devops/...`.

Для приёма GitHub-вебхуков задайте секрет в окружении:
```bash
export BRICKAI_GITHUB_WEBHOOK_SECRET="<YOUR_WEBHOOK_SECRET>"
```
И настройте GitHub Webhook на `POST /api/v1/devops/webhooks/github?project_id=<project_id>` (Content-Type: `application/json`, события: `workflow_run`, `pull_request`, `push`, `deployment_status`).

---

## Шаг 5. Безопасный режим и откат

- **По умолчанию** проекты создаются с уровнем автономности `L1` (только чтение и рекомендации).
- Чтобы перевести конкретный проект в Assisted (`L2` — создание веток и draft PR): `--autonomy L2`.
- **Экстренная остановка** всех мутирующих операций:
  ```bash
  brickai devops emergency-stop on --reason "pause automation"
  ```
- **Полное отключение фича-флагом** (без удаления пакета):
  ```bash
  export BRICKAI_BDI_ENABLED=0
  ```
- **Откат:** удалите `.brickai/devops.sqlite3` и откатите версию пакета `pip install brickai==5.0.0`.

---

## English quick summary

1. Upgrade BrickAITools: `pip install --upgrade brickai` (or `brew upgrade brickai`). Zero new runtime dependencies.
2. Add `.brickai/` to `.gitignore`.
3. Run a read-only profile & maturity scan: `brickai devops scan --path . --json`.
4. Generate a validated CI workflow proposal without touching existing workflows: `brickai devops plan <project_id> --json`.
5. Restart your MCP client to pick up the 6 new `brickai_devops_*` tools automatically.
6. Set `BRICKAI_GITHUB_WEBHOOK_SECRET` if ingesting GitHub webhooks on `/api/v1/devops/webhooks/github`.
7. Toggle off anytime via `BRICKAI_BDI_ENABLED=0` or `brickai devops emergency-stop on`.
