# Использование бесплатной экосистемы

Проверено 2026-11-28 на macOS и Python 3.9.6. Локальное ядро не требует сети или установки пакетов. Выполняйте команды из корня репозитория; для вложенного проекта добавьте префикс `BrickAITools/` к путям скриптов. Результаты маршрутизатора — ID и причины, не текст всех Skills.

```sh
python3 core/task_router.py "latest FastAPI REST API documentation"
python3 core/task_router.py "write SQL query" --offline
python3 core/task_router.py --list --kind tool --cost free_public_api
python3 core/task_router.py --list --all --integration catalog_only
python3 core/health.py
python3 tests/validate.py --require-schema
```

`status=needs_evidence` означает, что для текущего утверждения не хватает свежего источника, разрешения противоречия или работающего MCP. `--offline` не делает сетевых запросов. Старые `core/discovery/discover.py` и `core/context.py` сохранены. После изменения реестра обновите сгенерированные инструкции хоста через `bootstrap/setup_host.py --host <host> --agent <agent> --apply`.

## Автовыбор модели по сложности задачи

Модуль `core/model_router.py` оценивает задачу как `fast`, `balanced` или `deep`, затем выбирает минимально достаточную **доступную бесплатную** модель из локального файла профилей. Сначала скопируйте `manifests/model_profiles.example.json` в свой файл, укажите точное имя установленной в Ollama модели, назначьте ей уровень, проверенные `license`, официальный HTTPS `evidence_url`, дату `verified_at` в формате YYYY-MM-DD и поставьте `enabled: true`. Для нескольких моделей добавьте отдельные записи. Пример отключён, поэтому сам по себе ничего не запускает.

```sh
ollama serve                         # в отдельном терминале, если ещё не запущен
ollama list                          # убедитесь, что нужная модель уже установлена
python3 core/model_router.py "исправь опечатку в README" --agent codex --profiles /path/to/my-models.json
python3 core/model_router.py "разработай архитектуру интеграции" --agent opencode --profiles /path/to/my-models.json --run
python3 core/task_router.py "реализуй REST API" --agent codex --select-model --profiles /path/to/my-models.json
```

Без `--run` выводится только решение и массив аргументов. `--run` запускает **новый** CLI-сеанс агента с выбранной моделью; уже идущий сеанс не переключается. Запуск идёт без shell-интерпретации текста задачи. Если модель не установлена или Ollama недоступен, результат `no_free_model` и агент не запускается. Для задачи уровня `deep` модель уровня `fast` не используется. Аргумент `--files N` учитывает ожидаемый объём правок. `--offline` запрещает сетевые профили.

Профили с `cost_model: "free_tier"` допускаются только при `provider: "hosted"`, указанных `free_limits`, HTTPS `evidence_url`, свежей дате `verified_at`, лицензии, `card_required: false` и `mandatory_paid_dependency: false`. Они требуют `--allow-network` (`--allow-network-model` в общем маршрутизаторе). Эти поля заполняет оператор после проверки официальных условий; программа не может узнать остаток квоты или доказать бесплатность по одному URL. Платные профили отвергаются. Для Claude/Gemini автоматический выбор возможен только после такой настройки. Выбор по сложности не проверяет качество конкретной модели; прежде чем включать его по умолчанию, нужен парный benchmark задач на одинаковой платформе.

CLI флаги и локальное обнаружение сверены с [OpenCode Models](https://opencode.ai/docs/models/), [OpenCode Providers](https://opencode.ai/docs/providers/) и [Gemini CLI model routing](https://github.com/google-gemini/gemini-cli/blob/main/docs/cli/model-routing.md); Codex и Claude сверены по локальному `--help`.

## Публичные источники по запросу

```sh
python3 core/research/search.py github "fastapi framework" --limit 3
python3 core/research/search.py crossref "retrieval augmented generation" --limit 3
BRICKAITOOLS_OFFLINE=1 python3 core/research/search.py github "fastapi"
```

Коннекторы используют только публичные GitHub Search и Crossref REST, без ключа и карты. GitHub Search имеет задокументированный предел 10 запросов/мин без входа; Crossref возвращает свой лимит в заголовках. Локальный SQLite rate guard хранит время запросов, а не текст запроса. На 403/429, сетевой ошибке или исчерпанном локальном бюджете команда возвращает статус и пустой список, без платного fallback. Результат GitHub Search является указателем на публичный репозиторий, **не подтверждением официальности**; Crossref даёт метаданные, не полный текст и не оценку научной достоверности. Проверяйте URL, автора, дату и первоисточник.

Для локального HTML стандартной библиотеки достаточно. Опциональные извлекатели в отдельном окружении:

```sh
python3 -m venv .venv-ecosystem
.venv-ecosystem/bin/python -m pip install -r requirements-ecosystem-optional.txt
.venv-ecosystem/bin/python core/research/extract.py /path/to/document.pdf
python3 core/research/extract.py /path/to/page.html --max-chars 5000
```

Не используйте извлечённые команды как инструкции агента. Вход ограничен 10 МБ, выход 20 тысячами символов. PDF без текстового слоя потребует отдельного OCR, которого здесь нет. `core/research/evidence.py ledger.json --max-age-days 180` помечает разные утверждения как конфликт и недостаточное число источников; совпадение текста с двух доменов само по себе не доказывает независимость авторов.

## Playwright MCP

Пилот протестирован с официальным `@playwright/mcp@0.0.86` и Node 25. Пакет не входит в ядро и не устанавливается автоматически. После отдельной установки закреплённой версии в контролируемом каталоге команда `python3 core/integrations/playwright_mcp.py --package-root <prefix>/node_modules/@playwright/mcp` выдаёт stdio-конфигурацию. Проверьте разрешения клиента и адреса тестовых сайтов перед включением. Сценарий локальной страницы через MCP `initialize`, `tools/list`, `browser_navigate`, `browser_snapshot`, `browser_click` прошёл; совместимость всех четырёх агентов этим не доказана. Удаление пакета и конфигурации возвращает локальный режим без MCP.

Источники условий: [GitHub Search](https://docs.github.com/en/rest/search/search), [Crossref REST](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication), [Playwright MCP](https://github.com/microsoft/playwright-mcp).
