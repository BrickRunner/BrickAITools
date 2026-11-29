# Матрица требований BrickAITools

## Проверка кандидата к публикации

| ID | Требование | Компоненты | Статус | Доказательство | Дефект или риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| BTA-13 / F-06 | Устойчивая экономия при сохранении качества | `bootstrap/setup_host.py`, `evaluation/run_frozen_codex.py` | Partially Confirmed | Два пятизадачных повтора одного снимка, −2,51% экономии суммарно, 10/10 основные проверки, REST и отладка без регрессии, RAG лучше | Результат меняет знак между повторами | Замер нового механизма на независимых сценариях | Предварительный выбор Skill доступен явно, экономия не заявляется |
| BTA-07 / F-20 | Проверять смысл и применимость к установленной версии | `core/research/`, два изолированных runtime smoke | Partially Confirmed | OpenCode 1.18.29 загрузил Skill, FastAPI 0.128.8 указал tokenUrl без добавления маршрута | Проверены два конкретных факта | Расширить набор проверок для других технологий | Сохранены официальные ссылки и наблюдаемое поведение |

## Проверка preflight-маршрута (2026-11-29)

| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| BTA-03 / F-21 | Агент надёжно использует выбранный механизм управления контекстом | `evaluation/runs/preflight_{probe,required_probe}_20261129_01/`, экспериментальный frozen `core/preflight.py` | Partially Confirmed | Условная инструкция: 0 вызовов, +15,67% input и RAG 7/7→5/7; обязательная: 1 вызов на задачу, +33,23% input при равном REST/RAG качестве | Условный маршрут не гарантирует вызов, обязательный preflight не даёт экономии в двух задачах | Иной механизм должен реально уменьшать модельные ходы и пройти полный gate | Оба кандидата отклонены; не включать CLI в продукт без выигрыша |

## Последний gate токенов и качества (2026-11-29)

| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| BTA-13 / F-06 | Устойчивая экономия фактических токенов без потери качества | `docs/TOKEN_BENCHMARK_REPORT.md`, `evaluation/runs/{rag_evaluation_scope_probe,rest_reuse_scope_probe,rag_focused_skill_probe}_20261129_01/` | Partially Confirmed | Provider usage и независимые рубрики измерены: кандидаты +8,15%, +2,60%, +27,83% input к текущему toolkit; REST 5/5, RAG 7/7 при равном качестве в двух пробах | Ни один новый вариант не экономит; последний полный benchmark даёт 5,80% перерасхода | Выигравший узкую проверку кандидат, затем несколько полных пятизадачных повторов одного snapshot | Три кандидата отклонены; искать системный источник дополнительных модельных шагов |
| BTA-14 / качество REST | Независимо проверять качество REST в token benchmark | `evaluation/heldout/rest_api.py`, `evaluation/run_frozen_codex.py`, `tests/test_frozen_runner.py` | Partially Confirmed | Новый evaluator дал 5/5 на семи архивных реализациях и 0/5 на заведомо неверной; runner unit test прошёл | Не запускался как часть нового полного пятизадачного benchmark | Запустить будущие matched runs с сохранённым held-out в `results.json` | Пять контрактных edge cases включены в runner |

## Повторная оценка экономии и web-фактов (2026-11-29)

| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| BTA-13 / F-06 | Снизить фактические токены без снижения качества в полном benchmark | `evaluation/runs/{inspection_pass_probe,ponytail_rule_only_probe}_20261129_01/`, `docs/TOKEN_BENCHMARK_REPORT.md` | Partially Confirmed | Provider usage и качество измерены: однопроходный кандидат +14,16%, правило Ponytail без карты +6,22% input к control; RAG 7/7 | Ни один вариант не экономит в сумме; последний полный тест toolkit даёт 5,80% перерасхода | Несколько полных пятизадачных повторов нового выигравшего узкую пробу варианта | Оба кандидата отклонены; искать подтверждённые из trace лишние шаги |
| BTA-07 / F-20 | Проверять смысл web-утверждения и применимость к установленной версии | `core/research/{official,task_sources}.py`, `evaluation/live_opencode_detected_version_claim_context_20261129.json`, `evaluation/runs/opencode_claim_semantics_v2_20261129/` | Partially Confirmed | CLI сам обнаружил OpenCode 1.18.29 и выбрал V1 docs; контекст из статьи; агент дважды правильно отверг один ложный claim | Семантика оценивается агентом, не автоматически; runtime-отрицание и другие технологии не проверены | Набор положительных/отрицательных/условных claims по нескольким версиям и runtime probes | Добавлены локальный version probe и ограниченный контекст цитаты; не выдавать `verified` без дополнительного доказательства |

## Текущие проверки Ponytail и версий (2026-11-29)

| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| BTA-13 / F-06 | Сокращать фактический provider usage без ухудшения качества | `docs/TOKEN_BENCHMARK_REPORT.md`, `evaluation/ponytail_probe_results_20261129.json` | Partially Confirmed | Два повторения Ponytail-кандидата дали −17,42% input к текущему toolkit в 4 узких задачах, но RAG held-out 7/7→3/7; map-only дал +13,84% input в 2 RAG повторах | Ни один кандидат не даёт экономию без регрессии; последний полный пятизадачный тест показывает 5,80% перерасхода | Повторить 5 типов задач на точном финальном snapshot с provider usage и held-out качеством | Кандидаты отклонены; устранять измеренные лишние чтения без потери RAG |
| BTA-07 / F-20 | Искать официальные факты для применимой версии и не приписывать им неподтверждённый смысл | `core/research/{official,task_sources}.py`, `manifests/official_sources.json`, host/Skill, `evaluation/runs/opencode_web_v1_20261129_v2/` | Partially Confirmed | Живой OpenCode 1.18.29 после правки передал оба флага, получил страницу V1, `quote_status=found_in_page`, `version_status=major_label_matches_reported`, `claim_status=unverified`; unit suite 126/126 | Сообщённая версия не сверяется инструментом автоматически; exact quote и title не доказывают runtime факт; новые технологии не охвачены | Агентские V1/V2/несовпадение и runtime проверка конкретного утверждения | Добавлен version-scoped каталог и отказ от семантического `verified` без доказательства |

| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| BTA-P01 / текущий snapshot | Экономить фактические токены без снижения качества | `evaluation/runs/final_quote_gate_20261129_0{1,3}/`, `docs/BENCHMARK_RESULTS.csv` | Partially Confirmed | 2×5 полных пар: baseline 1 183 653, toolkit 1 252 261 input, экономия −5,80%; primary 10/10 обе стороны, RAG лучше | Экономия неустойчива; jobs между повторами различались, для четырёх задач нет глубокой rubric | Несколько повторов при одинаковом execution concurrency и held-out rubric | Снижать измеренные лишние ходы и чтения, сохраняя RAG качество; `_02` с disk failure исключён |

| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| AUD-WEB / F-19 | Проверять наличие короткого точного фрагмента на известной странице | `core/research/official.py`, `core/research/task_sources.py`, `tests/test_official_sources.py`, `tests/test_task_sources.py` | Partially Confirmed | 23/23 узких теста; live FastAPI `OAuth2` → `found_in_page`, вымышленная фраза → `quote_not_found` | Текстовое совпадение не доказывает смысл, применимость версии или доверие к новому сайту | Реальные агентские задачи с цитатой, версией и HTTP trace | `--quote` на reviewed HTML; `claim_status=unverified` до отдельной проверки факта |


| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| AUD-WEB / F-18 | Не считать совпадение непроверенных записей доказательством факта | `core/research/evidence.py`, `tests/test_ecosystem.py` | Partially Confirmed | 13/13 узких тестов; CLI на двух фиктивных URL вернул `consistent_unverified` и `independence_verified=false` | Извлечение и проверка реального passage/версии по-прежнему отсутствуют | Сквозной web claim с точным URL и HTTP trace | Убран ложный `supported`; для полного подтверждения нужен fetched evidence ledger |


## Последнее уточнение проверки источника (2026-11-29)

| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| AUD-WEB / F-17 | Приписывать live-проверку именно открытой странице | `core/research/official.py`, `core/research/task_sources.py`, `tests/test_official_sources.py`, `tests/test_task_sources.py` | Partially Confirmed | 20/20 узких и 117/117 общих unit tests; живой FastAPI smoke с совпадающим `final_url` | Перенаправление проверено имитацией, а не end-to-end запуском агента с реальным redirect | Агентский trace на реальном redirect и отказ при неуспешной загрузке | `checked_url` теперь равен `final_url`; отсутствие URL или изменение host/порта запрещает `checked_live` |


## Дополнение по внешним источникам и OpenCode (2026-11-29)

| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| AUD-WEB / F-04 | Находить полезный сайт под новую техническую тему | `core/research/task_sources.py`, `core/research/search.py` | Partially Confirmed | Живой Litestar запрос дал точный repo и homepage кандидат; 16 unit-сценариев `task_sources.py` | Владелец нового сайта не подтверждён автоматически, GitHub поиск ограничен техническими репозиториями | Новые технологии, ложные совпадения, авторитет владельца | Не повышать кандидата без независимой проверки; добавить проверяемый owner resolver |
| AUD-WEB / F-05 | Проверять страницу, дату и утверждение | `core/research/official.py`, `task_sources.py` | Partially Confirmed | Живой FastAPI fetch дал `checked_live=true` для точного `checked_url`; claim unverified | Нет автоматической проверки факта или установленной версии | End-to-end задачи с содержанием страницы и конфликтами | Добавить ledger «claim ↔ passage ↔ URL ↔ version» с abstention |
| BTA-05.3 | OpenCode загружает Skill и выполняет задачу | `.agents/skills/`, `AGENTS.md`, `core/context.py`, `evaluation/runs/opencode_rest_live_20261129_02/` | Partially Confirmed | OpenCode 1.18.29 прочитал `systematic-debugging`, затем в чистом host с явным `--dir` загрузил `rest-api-implementation`, references, написал код/документацию и прошёл 3/3 REST tests | Только одна инженерная задача; автозагрузка root entry в trace не видна | Дополнительные задачи и проверка входа/ошибок | Quick-start уточнён: для CLI указывать `--dir` |
| BTA-05.2/05.4 | Claude/Gemini live compatibility | `CLAUDE.md`, `GEMINI.md`, adapters | Blocked | Claude account hold, Gemini unsupported client + untrusted folder (без trust override) | Клиенты недоступны для задачи | Штатно восстановить доступ; Gemini доверять только через `/trust` | Повторить discovery/Skill/workflow после доступа |
| BTA-P01 (последний snapshot) | Сократить фактический расход токенов без потери качества | `evaluation/runs/prod_gate_web_v2_20261129_0{1,3}/`, `docs/TOKEN_BENCHMARK_REPORT.md` | Partially Confirmed | 2×5 полных пар: 1 171 436 baseline vs 1 274 968 toolkit input, −8,84% экономии; 10/10 primary обе стороны, RAG лучше в обоих | Функция экономии не подтверждена; промежуточный повтор недействителен из-за отсутствия usage | Новая реализация и несколько повторов на финальном snapshot с held-out rubric | Уменьшать реально измеренный контекст, не удаляя материал, улучшивший RAG |
| BTA-08.1 (Skill практика) | Каждый Skill полезен в работе агента | 13 `SKILL.md`, `evaluation/skill_use_observed_20261129.json` | Partially Confirmed | 9/13 имеют наблюдаемое чтение в ограниченных trace; REST и debugging/ RAG имеют task results | 4 Skills без наблюдаемого чтения, чтение не доказывает качество | Отдельная agent task + rubric на каждый Skill | Уточнить инструкции только по подтверждённым сбоям |

## Дополнение ADR 0009 (2026-11-29)

| ID | Требование | Файлы | Статус | Доказательство | Дефект/риск | Необходимая проверка | Исправление |
|---|---|---|---|---|---|---|---|
| BTA-02.3 | Выбрать релевантные ресурсы для задачи | `core/routing/intent.py`, `core/ecosystem.py`, `evaluation/resource_routing_adr9_*.json` | Partially Confirmed | 20/20 development, 8/8 holdout1, 8/8 unseen v2, 12/12 frozen unseen v3; `selection_reasons` сохраняет cue | Небольшие синтетические наборы и rule-based выбор могут не обобщиться | Следующий независимый корпус и реальные agent tasks | Слой намерения введён; доучитывать только подтверждённые сбои |
| BTA-02.4 | Загружать выбранный Skill по входной команде | `core/context.py`, `tests/test_context.py` | Partially Confirmed | 101 unit tests; поэма и неоднозначный запрос не загружают Skill, REST+security сохраняет альтернативу | Не подтверждено, что все агенты вызывают команду | Живые прогоны каждого заявленного клиента | Единый маршрут подключён; адаптеры проверять отдельно |
| BTA-P01 | Снизить реальные токены без потери качества | `evaluation/runs/prod_gate_20261129_0{1,2}/`, `docs/BENCHMARK_RESULTS.csv` | Partially Confirmed | 2×5 пар: 1 246 228 baseline vs 1 206 361 toolkit input, +3,20%; отдельные повторы +6,52% и −0,08%; 10/10 primary обе стороны, RAG 6/7 → 7/7 | Цель 30% не достигнута, вариативность велика, rubrics частичны | Дополнительные повторы и сценарии no-resource/current-source с trace-аудитом | Уменьшать повторное чтение только после измерения и без ухудшения held-out |
| BTA-P08 / BTA-10 | Сканировать секреты, код и зависимости | `core/security_audit.py`, `evaluation/security_scan_final_release_gate_20261129.json` | Partially Confirmed | Gitleaks/Semgrep/OSV `clean`, 642 файла и 4 package records, exit 0 | Нет commit history, ручного threat review и локальной OSV базы | Scan истории после первого commit, независимые сценарии инъекций | Сканеры установлены; поддерживать pinned версии и явно выбирать online/offline режим |

Источник: `docs/BrickAITools_Documentation/MASTER_ASSIGNMENT.md` (BTA-MEA-001), секции 2–20; связанные спецификации в `docs/BrickAITools_Documentation/specifications/`. Проверено 2026-11-29. `Confirmed` означает поведение в указанном масштабе проверки, а не универсальный успех. В каждом ряду после доказательства указаны риск, требуемая проверка и исправление.

## Актуализация после пяти направлений

Строки ниже уточняют исходную матрицу и имеют приоритет для текущего snapshot; остальные строки основной таблицы действуют без изменения.

| ID | Статус | Новое доказательство | Остаточный риск / проверка |
|---|---|---|---|
| BTA-02.3 | Partially Confirmed | 20/20 development; первый holdout 6/8 → 8/8 после настройки; второй unseen v2 **4/8 exact**; `selection_reasons` в CLI | Лексические правила слабо обобщаются на новые формулировки; нужен более надёжный multi-intent/abstention механизм и новый unseen набор. |
| BTA-02.4 | Partially Confirmed | В пяти Codex парах наблюдаемые чтения имеют 0 повторов `cat`/`sed`; RAG загрузил Skill и helper выборочно | Другие чтения и автоматическая загрузка не измерены. |
| BTA-P01 / §4 | Not Implemented | Новый provider usage: 600 247 → 620 819 входных токенов, экономия −3,43%; RAG held-out улучшился 6/7 → 7/7 | Совокупная экономия не достигнута; нужны изменения с парным тестом и повторами. |
| BTA-08.1 | Partially Confirmed | Пять новых парных задач Codex 5/5 primary на каждой стороне | Не все 13 Skills были активированы, полная semantic rubric отсутствует. |
| BTA-14 | Partially Confirmed | Новый frozen snapshot и две категории agent probes; source truth дополнительно проверен trace-аудитом | Один запуск/вариант, нет полного покрытия всех пяти целевых типов в единой серии. |
| AUD-WEB | Partially Confirmed | 7/7 offline decision cases; два live page checks; неизвестная тема abstain | Каталог имеет лишь небольшой reviewed seed, web claims не извлекаются/не доказываются; первый agent probe ложно заявил `checked_live`, повтор v3 исправил один случай. |
| BTA-19 | Not Implemented | Новый snapshot сохраняет 5/5 primary pass, но использует больше input | Релизный gate закрыт. |

| ID | Требование | Компоненты | Статус | Доказательство | Дефект/риск; следующая проверка; исправление |
|---|---|---|---|---|---|
| BTA-02.1 | Добавить к существующему проекту | `bootstrap/setup_host.py`, templates | Partially Confirmed | Временный host: preview/apply/reapply сохранил пользовательский `AGENTS.md` | Нет живого прогона всех агентов; проверить отдельные host-пары; уточнить quick-start. |
| BTA-02.2 | Понять проект, классифицировать задачу | `AGENTS.md`, `core/task_router.py` | Partially Confirmed | CLI выдаёт classification; Codex текущего сеанса читает проект | Классификация поверхностная; добавить независимые критерии/fixtures. |
| BTA-02.3 | Найти только релевантные ресурсы | `core/discovery/`, `core/ecosystem.py`, registry | Partially Confirmed | Exact debug и REST+security после исправления | Ложные близкие совпадения, нет общей композиции; расширить adversarial test set. |
| BTA-02.4 | Загружать только нужный Skill/reference | `core/context.py`, host entry | Partially Confirmed | `context.py` читает один selected body; остальные IDs/refs как строки | Релевантность может быть плохой; считать реально прочитанные файлы в agent trace. |
| BTA-02.5 | Планировать, выполнять, проверять, документировать | workflows, Skills, archived Codex runs | Partially Confirmed | 10 архивных Codex fixture verifiers прошли | Синтетические rubrics не покрывают production; провести живые задачи с held-out оценкой. |
| BTA-P01 / §4 | Экономить реальные токены без падения качества | evaluation, compact host | Not Implemented | Архивный candidate +26.73% input, Brier хуже; одна compact пара −2.79% input | Цель 30% не выполнена; новый парный прогон после исправлений. |
| BTA-P02 / §4 | L0–L5, progressive disclosure | `AGENTS.md`, `context.py`, registry, references | Partially Confirmed | Малый вход и selective body по команде | Реальная экономия и отсутствие повторных чтений не подтверждены; trace instrumentation. |
| BTA-P03 / §5 | Один canonical источник, тонкие адаптеры | `.agents/skills`, `.claude/skills`, adapters | Partially Confirmed | Canonical файлы и symlinks, 5 adapter docs | Текущий live discovery трёх агентов не доказан; проверить CLI отдельно. |
| BTA-P04 / §6 | Offline-first core без сервиса | Python core, registry | Confirmed | `route_task(..., offline=True)` и 88+ локальных тестов работают без сети | Проверено для Python 3.9.6; повторить на поддерживаемых ОС. |
| BTA-P05 / §15 | Documentation-first gate | specs, ADR, plan | Implemented, Not Tested | Документы и 8 ADR существуют | Истории Git нет; последовательность подготовки не доказать; новая работа должна вести датированный журнал. |
| BTA-P06/07/11 | Модульность, отсутствие ненужных сервисов/копий | `core/`, `.agents/`, manifests | Partially Confirmed | Основной путь локальный; symlink Skills | Внешние глобальные инструкции увеличивают контекст; измерять пути и повторы. |
| BTA-P08 / §10 | Недоверенный внешний контент и permissions | `policies/`, `security_audit.py` | Partially Confirmed | Политики и unit tests на unsafe URL/symlink; внешний скан `incomplete` | Независимого red-team нет; сканировать и тестировать injection fixtures. |
| BTA-P09/12 | Evidence-based statuses | tests, reports, registry | Partially Confirmed | Старые отчёты честно отмечают отрицательные benchmark | Старый `docs/IMPLEMENTATION_STATUS.md` смешивает исторические числа; обновить текущий срез. |
| BTA-P10 / §8 | Provenance/license/version/review knowledge | `manifests/resources.json`, `knowledge/` | Partially Confirmed | Schema 48/0; поля присутствуют | Ссылки/лицензии не проверены вручную для каждой записи; выборочная и периодическая проверка. |
| BTA-05.1 | Codex compatibility | `AGENTS.md`, `.agents/skills`, adapter | Partially Confirmed | Текущий сеанс, архивные Codex task runs | После этого patch нового pair нет; повторить. |
| BTA-05.2 | Claude Code compatibility | `CLAUDE.md`, `.claude/skills`, adapter | Blocked | `claude -p` exit 1: account hold | Восстановить официальный доступ, запустить discovery/Skill/task. |
| BTA-05.3 | OpenCode compatibility | `AGENTS.md`, `.agents/skills`, adapter | Partially Confirmed | CLI 1.18.29 стартует, но debug output не подтвердил project Skills | Проверить чистый config/host и task, не предполагать autoload. |
| BTA-05.4 | Gemini CLI compatibility | `GEMINI.md`, `.agents/skills`, adapter | Blocked | `gemini -p` exit 55 `UNSUPPORTED_CLIENT` | Исправить авторизацию/клиент штатно, затем `/trust`, `/skills list`; защиту не обходить. |
| BTA-05.5 | Generic Markdown compatibility | `docs/adapters/generic/README.md` | Implemented, Not Tested | Явная инструкция чтения есть | Нет конкретной реализации generic agent; проверить на выбранном клиенте. |
| BTA-06/07 | Core architecture и домены | `core/`, `domains/`, `manifests/domains.json` | Partially Confirmed | 48 записей, 13 taxonomy domains, CLI route | Глубина доменов неодинакова; расширять только по заданиям и rubric. |
| BTA-08.1 | Полезные Skills | 13 `SKILL.md` | Partially Confirmed | Все имеют 4 раздела; выборочные Codex trace | Практическая эффективность всех 13 не испытана; per-Skill task run. |
| BTA-08.2 | Локальная KB с provenance | 14 knowledge records | Partially Confirmed | Поля schema и локальные файлы | Полная ручная проверка источников/устаревания отсутствует; review по записи. |
| BTA-09 | Каталог MCP/API/CLI/plugins, без ложной установки | `tools/`, registry, ecosystem admission | Partially Confirmed | 16 tool records; tool `catalog_only`; отсутствующие сканеры видны как not_installed | Реальные permissions/auth каждого инструмента не проверены; inventory по среде. |
| BTA-10 | Secret scan, инъекции, безопасные действия | `policies/`, `tests/validate.py`, `security_audit.py` | Partially Confirmed | Regex и тесты; scan `incomplete` из-за 3 отсутствующих scanner | Нет независимого полного скана; установить проверенные binaries отдельно и повторить. |
| BTA-11 | Universal workflow | `workflows/*.md` | Implemented, Not Tested | 2 файла с trigger/steps/completion | Нет отдельных error-path end-to-end тестов; выполнить шесть задач с trace. |
| BTA-13 | Schema, IDs, paths, deps, links | `tests/validate.py`, `schemas/` | Confirmed | `--require-schema`: 48 записей, 0 issues | Структура не доказывает полезность; semantic tests отдельно. |
| BTA-14 | 10 benchmark families, agent discovery, token usage | `evaluation/`, archived runs | Partially Confirmed | 10 family rows и usage CLI, primary 10/10 в трёх вариантах | После patch benchmark не повторён, качество частично регрессирует. |
| BTA-16/18/20 | Документация, статус и отчёты | root docs, `docs/implementation/` | Partially Confirmed | Обязательные документы есть; этот аудит добавляет актуальный срез | Проверять согласованность чисел после каждого запуска. |
| BTA-19 | Release 1.0 DoD | `docs/implementation/RELEASE_AUDIT_2026-11-28.md` | Not Implemented | Отрицательная экономия и неполная совместимость | До релиза нужны парная экономия без quality loss и подтверждённые quick-start claims. |
| AUD-WEB | Полезные сайты именно под задачу | `core/research/search.py`, route | Partially Confirmed | Живые GitHub/Crossref metadata запросы | Нет page validation/official ranking; F-04/F-05. |
