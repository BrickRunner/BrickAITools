# Проверки исследовательского этапа и реализации

## Компактный хостовый вход (2026-11-29)

`python3 -m unittest tests.test_host_setup -q` проверяет замену полного индекса компактным, идемпотентность установки, сохранение чужих инструкций и возврат к полному списку через `--full-index`; 10 тестов, OK. Полная регрессия `python3 -m unittest discover -s tests -p 'test*.py' -q`: 88 тестов, OK; `python3 tests/validate.py --require-schema`: 48 ресурсов, 0 замечаний; `compileall` для изменённых модулей: OK. `codex debug prompt-input` в двух изолированных хостах подтвердил, что оба блока видимы без запуска модели. Размер и прокси-токены приведены в `evaluation/host_entry_size_results.json` и `evaluation/prompt_visibility_compact_20261129.json`. В одной парной задаче Codex обе стороны точно изменили README; компактный блок израсходовал 54 863 против 56 440 входных токенов. Влияние на качество сложных задач и пятичасовой лимит **не проверено**.

## Дизайн-интеграция (2026-11-29)

`python3 tests/validate.py --require-schema`: 48 ресурсов, 0 замечаний. `python3 -m unittest discover -s tests -p 'test*.py' -q`: 87 тестов, OK. `python3 ~/.codex/skills/.system/skill-creator/scripts/quick_validate.py .agents/skills/interface-design`: Skill is valid. Контрольные маршруты в `tests/test_discovery.py` и `tests/test_ecosystem.py` отличают лендинг, дашборд, компонент и мобильный интерфейс от UX-аудита и CAD; `tests/test_context.py` проверяет отказ от неразрешённого автоматического выбора Hero Guide при сохранении явного `--id`. UI Craft `0.13.0` на временных CSS-файлах дал два ожидаемых finding/exit 1, clean/exit 0 и missing/exit 2. `codex debug prompt-input` содержит `interface-design`. Дополнительный парный Codex-прогон на одной дизайн-задаче подтвердил чтение Skill и рабочий add-book flow, но дал +10,77% входных и +10,40% выходных токенов; слепой оценки качества нет. Артефакты: `evaluation/runs/design_pair_20261129/`, подробности: `docs/design/DESIGN_INTEGRATION_REPORT.md`.

## Проверка ub-mode (2026-11-29)

`python3 -m unittest discover -s tests -p 'test*.py' -q`: **84 теста, OK**. Новые проверки в `tests/test_discovery.py` выбирают `ub-mode` для англоязычной и русскоязычной задачи о чистом коде/TDD и не подменяют им обычную реализацию. `tests/test_host_setup.py` подтвердил наличие Skill в генерируемом индексе и загрузку через `core/context.py`. Два теста архивных наблюдений исправлены: снимки Codex/OpenCode за 2026-11-28 больше не приравниваются к текущему реестру, но их целостность и дата проверяются. `python3 tests/validate.py --require-schema`: **41 ресурс, 0 замечаний**. `python3 -m compileall -q core bootstrap tests`: **OK**. `codex debug prompt-input` показал `ub-mode` в модельном контексте; диагностический вывод `opencode --pure debug skill` был усечён. Реальные агентские задачи, качество сгенерированного кода и расход токенов нового Skill **не измерялись**.

## Проверка интеграции безопасности (2026-11-28)

`python3 -m unittest discover -s tests -p 'test*.py' -q`: **82 теста, OK**. `python3 tests/validate.py --require-schema`: **40 ресурсов, 0 замечаний**. Восемь новых тестов `tests/test_security_audit.py` проверяют безопасную краткую выдачу без значений секретов и строк исходника, офлайн OSV и отключение метрик Semgrep, неполный статус при отсутствии CLI/таймауте, отказ от бинарника в проверяемом проекте и внешнего симлинка, второй проход по скрытому `.semgrepignore` исходнику, явную обработку нестандартных requirements и нулевого инвентаря, отдельное включение Git истории и сети. `python3 core/security_audit.py .` без временного PATH завершился кодом 1 и `status=incomplete`: три сканера отсутствуют в системном PATH. Во временном PATH настоящие Gitleaks, Semgrep и OSV обнаружили ожидаемые проблемы контрольной заготовки; сетевой запуск на BrickAITools дал `clean` для этих ограниченных проверок (Semgrep 489 файлов, OSV три пакета), офлайн запуск остался `incomplete` без базы. См. `docs/security/SECURITY_INTEGRATION_REPORT.md`.

## Проверка автовыбора модели (2026-11-28)

`python3 -m unittest discover -s tests -p 'test*.py' -q`: 74 теста, OK. Новые сценарии в `tests/test_model_selection.py` проверяют русские/английские сигналы сложности, минимальный достаточный уровень, запрет понижения уровня сложной задачи, отказ без установленной модели, запрет платных/непроверенных профилей, отсутствие сетевого выбора без разрешения и безопасное построение аргументов всех четырёх CLI. End-to-end CLI с подставными `ollama` и `codex` подтвердил передачу текста задачи одним аргументом и выбранного локального ID через `--model`; настоящая модель не вызывалась. `python3 tests/validate.py --require-schema`: 37 ресурсов, 0 замечаний. `ollama list` на этой машине вернул `could not connect to ollama server`, поэтому реальное качество, расход токенов и запуск Codex/OpenCode с локальной моделью остаются непроверенными. Отдельный парный benchmark потребуется до включения выбора по умолчанию.

## Проверки реализации (2026-11-28)

| Проверка | Команда/артефакт | Результат |
|---|---|---|
| Реестр и схемы | `python3 tests/validate.py --require-schema` | 37 ресурсов, 0 замечаний; старые 33 ID сохранены |
| Регрессия | `python3 -m unittest discover -s tests -p 'test*.py' -q` | 67 тестов, OK; семь новых сценариев маршрута, admission, фильтры, 429, offline, limiter, HTML, MCP-конфиг, stale/missing |
| Компиляция | `python3 -m compileall -q core bootstrap evaluation tests .agents/skills/local-rag-pipeline/scripts` | OK |
| Публичный поиск | `python3 core/research/search.py github 'modelcontextprotocol servers' --limit 2`; аналогично Crossref `'retrieval augmented generation'` | Оба `status=ok`; Crossref ответил заголовком `1/1s`; содержимое результатов не считалось доказательством официальности |
| Проверка URL | `python3 core/health.py --network` | `reachable` для 4 allowlisted официальных URL; остальные ссылки всего репозитория не обходились |
| Локальное извлечение | Отдельный venv, pypdf 6.21.4, Trafilatura 2.0.0 | HTML-текст извлечён, script отброшен; пустой PDF открыт, извлечения текста из содержательного PDF не проверяли |
| MCP установка/удаление | Временный npm-каталог, `@playwright/mcp@0.0.86`; `core/integrations/playwright_mcp.py`; временное переименование каталога | Конфиг проходит проверку; при отсутствии пакета ошибка ограничена MCP, офлайн маршрутизатор продолжает работать |
| MCP end-to-end | `python3 evaluation/pilot_playwright_mcp.py --package-root /tmp/brickaitools-playwright-pilot/node_modules/@playwright/mcp --output evaluation/runs/ecosystem_playwright_pilot_20261128.json` | handshake, 25 tools, локальный переход, snapshot и click — passed; агентский runtime не проверен |
| Токены и независимое качество | `evaluation/runs/ecosystem_three_way_20261128_01/comparison.json` | 30/30 основных проверок, но новый кандидат +26,73% входа к базе и Brier хуже обеих альтернатив; quality gate fail |
| Отказы | `tests/test_ecosystem.py` | Нет совпадения, offline, недоступный Skill, устаревшая запись, MCP off, API 429, локальный лимит — ожидаемое поведение |
| Адаптеры | `codex mcp -c ... get playwright`; `claude ...`, `gemini --skip-trust skills list` | Codex конфигурацию распознал; Claude account hold; Gemini `UNSUPPORTED_CLIENT`; OpenCode task execution не проведён |

**Не пройдено/не подтверждено:** экономия контекста без ухудшения качества; фактическая автоматическая маршрутизация и MCP-исполнение во всех четырёх агентах; полный link/dependency/security audit стороннего ПО; OCR сканов; независимый production end-to-end. По quality gate новый вход откатан к прежнему, версия 1.0 не выпускается. Таблица ниже — **архивный снимок до реализации**, а не актуальный статус.

Дата: 2026-11-28. Никакой внешний MCP или Skill не устанавливался; это аудит и план до согласования.

| Проверка | Команда / источник | Результат |
|---|---|---|
| Структура и реестр | `python3 tests/validate.py --require-schema` | 33 ресурса, 0 замечаний |
| Модульная регрессия | `python3 -m unittest discover -s tests -p 'test*.py' -q` | 56 тестов, OK |
| Локальный выбор, 7 сценариев | `core/discovery/discover.py` → `rank` на строках `docs/WEB_RESEARCH_AUDIT.md` | 1 локальный выбор и пустой результат работают; свежесть, несколько источников и конфликт не поддержаны; MCP только каталог |
| Лицензии/бесплатность внешних ресурсов | Официальные ссылки в `FREE_RESOURCE_CATALOG.md` и `COST_AND_LICENSE_AUDIT.md` | Проверена часть shortlist; остальные помечены «требует проверки» |
| Ссылки | Точечные открытия первоисточников, HTTP 200 для Hero guide; проверка 11 новых Markdown файлов | Все относительные ссылки новых документов разрешаются; не проведён полный автоматический обход внешних ссылок всего репозитория |
| Установка/удаление новых ресурсов | Не выполнялась до согласования | Не проверено |
| Все четыре адаптера на одной задаче | Архив `evaluation/agent_discovery/` | Только Codex выполнял задачи; OpenCode обнаружил Skills, Claude и Gemini заблокированы |
| Веб-поиск, offline/API down/лимит | Нет такого движка в текущем коде | Не проверено; P0/P1 критерий |
| MCP off, повреждённый Skill, устаревший ресурс | Нет активного MCP/health gate | Не проверено; P0/P1 критерий |
| Реальные токены и качество | `evaluation/runs/frozen_git_v1_1_20261128_01/comparison.json` | Текущий набор +13,86% входа, RAG 6/7→5/7; новый вариант не существует |
| Безопасность | `docs/security/REVIEW_2026-11-28.md`, `RESOURCE_SECURITY_AUDIT.md` | Локальный обзор; независимого аудита внешнего кода нет |

Итог: тесты существующего ядра прошли в указанной области. Пункты 4–16 раздела 15 нового ТЗ не могут считаться завершёнными для ещё не согласованных интеграций; их приёмка описана в `INTEGRATION_PLAN.md`.
