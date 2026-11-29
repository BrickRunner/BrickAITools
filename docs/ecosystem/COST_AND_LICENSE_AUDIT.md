# Аудит стоимости и лицензий

## Дополнение: дизайн-интеграция (2026-11-29)

Авторские `interface-design` и `interface-design-standards` распространяются под лицензией BrickAITools MIT и не требуют сервиса. [UI Craft](https://github.com/educlopez/ui-craft/blob/main/LICENSE), [Hallmark](https://github.com/Nutlope/hallmark/blob/main/LICENSE), [SmoothUI](https://github.com/educlopez/smoothui/blob/main/LICENSE) и [бесплатный репозиторий Bencho](https://github.com/cabralorenzo/bencho/blob/main/LICENSE) имеют MIT-лицензии на указанный код. UI Craft заявляет [полностью бесплатный локальный режим](https://ui-craft.smoothui.dev/pricing.md); его сканер не устанавливается автоматически. Hallmark содержит необязательную ветку Together AI и ссылки на фотографии с отдельными лицензиями — они исключены. Bencho [Pro и MCP платные](https://bencho.dev/pricing); доступны только элементы открытого репозитория. [Hero Guide](https://wow.sverh.ai/hero-guide/) доступен для чтения, но права на копирование не подтверждены; статус `requires_verification`, автоматической рекомендации нет. Использование собственного CPU, диска и сетевого трафика остаётся затратой. Детали: [`DESIGN_INTEGRATION_REPORT.md`](../design/DESIGN_INTEGRATION_REPORT.md).

## Дополнение: ub-mode (2026-11-29)

Официальный [`ub-mode`](https://github.com/unclebob/ub-mode) на commit `3da62bf3fcfd2034de41f30d920d2739e566171f` содержит MIT LICENSE с Copyright 2026 Robert C. Martin. Адаптация в `.agents/skills/ub-mode/` сохраняет текст лицензии и атрибуцию. Локальный Skill не требует аккаунта, карты, API-ключа, сервера или сетевого инференса; затраты модели зависят от выбранного агентом провайдера. Упомянутые в upstream измерители отдельно не устанавливались; их эксплуатационные требования и пороги описаны в [`ADR 0006`](../adr/0006-ub-mode.md).

## Дополнение: проверка безопасности (2026-11-28)

Необязательные локальные CLI: [Gitleaks](https://github.com/gitleaks/gitleaks) — MIT; [Semgrep Community Edition](https://github.com/semgrep/semgrep) — LGPL-2.1, используются только авторские MIT правила; [OSV-Scanner](https://github.com/google/osv-scanner) — Apache-2.0. Для локальных операций не требуются карта, ключ, регистрация и платный API; собственные CPU, диск и загрузка базы OSV являются эксплуатационными затратами. Онлайн OSV включается отдельно и может отправлять сведения о зависимостях. Лицензии сканируемых зависимостей эти три проверки автоматически не разрешают. Подробности — `docs/security/SECURITY_INTEGRATION_REPORT.md`.

## Контроль после реализации (2026-11-28)

`core/ecosystem.py` допускает только `free_local`, `free_public_api` или доказанный `free_tier` с `card_required=false`, `mandatory_paid_dependency=false`, датой, безопасностью `reviewed/verified` и ссылками на доказательства для внешнего ресурса. Новые записи реестра содержат стоимость ПО, собственного запуска, хранения, трафика и инференса, регистрацию, ключ, карту, лимит и источник. Локальные старые записи нормализуются без платной зависимости; четыре внешних/новых записи проверены схемой. Публичные GitHub и Crossref доступны без ключа, но ограничены частотой. Пакеты pypdf/Trafilatura установлены только во временный тестовый venv; Playwright MCP — только во временный npm-каталог. Обязательной платной или облачной зависимости у ядра нет.

Проверено 2026-11-28. В реестре `manifests/resources.json` 33 существующих материала с меткой MIT, но она описывает материалы BrickAITools, а не права на внешнее ПО, модели и сайты. Приём нового ресурса требует отдельной проверки артефакта и всех обязательных зависимостей.

| Ресурс | ПО / локальный запуск | Ключ, регистрация, карта | Лимиты и скрытая стоимость | Лицензия и решение |
|---|---|---|---|---|
| SQLite FTS5 | Без платы; существующий Python `sqlite3` при наличии FTS5 | Нет | Диск/CPU; проверить сборку | Public domain; допустить прототип |
| GitHub Search REST | Публичный доступ без оплаты | Для публичного поиска нет; code search требует аккаунт/токен; карта для GitHub Free не обязательна | 10 запросов/мин без входа, 30 с входом, code 10; 403/429, сеть; платные GitHub функции исключены | Не распространяется как ПО; допустить только ограниченный публичный режим |
| Crossref REST | Публичный доступ без оплаты | Нет; email даёт polite pool, не обязателен | Заголовки лимитов; списки 1 запрос/с публично по объявлению 2026; сеть; полный текст не гарантирован | Метаданные имеют собственные условия; допустить источник, хранить provenance |
| pypdf / Trafilatura | Бесплатные локальные библиотеки | Нет | CPU/диск; для HTML есть сеть и права сайтов; OCR отдельно | BSD-3-Clause / Apache-2.0; допустить целевые пилоты |
| Playwright MCP | Бесплатный локальный сервер | Нет | Node/браузер, скачивание браузера, диск/CPU/сеть; сайты могут требовать платный доступ | Apache-2.0; пилот без автоматического доступа к аккаунтам |
| GitHub MCP | Бесплатный локальный сервер | GitHub PAT и аккаунт нужны для типичного режима, карта нет | GitHub API лимиты, передача данных GitHub, полномочия PAT | MIT; не в ядро |
| Filesystem MCP | Бесплатный локальный сервер | Нет | Node >=24, filesystem permissions, риск записи/удаления | Смешанный переход MIT/Apache-2.0; не включать автоматически |
| Ollama / llama.cpp | Бесплатное локальное ПО | Нет для локального режима | Модели имеют отдельные условия; RAM, хранилище, электричество | MIT для ПО; P2 только с проверенными весами |
| SearXNG | Бесплатное ПО на своём хосте | Нет для собственного инстанса | Сервер/трафик, upstream лимиты/капчи/ToS | AGPL-3.0; не заявлять бесплатный неограниченный веб-поиск |
| Promptfoo | Бесплатный CLI | Для локального провайдера нет | Многие примеры используют платный API, его исключить | MIT; P2 |

Источники: [GitHub Search](https://docs.github.com/en/rest/search/search), [GitHub billing](https://docs.github.com/en/billing/get-started/how-billing-works), [Crossref access](https://www.crossref.org/documentation/retrieve-metadata/rest-api/access-and-authentication), [Crossref rate update](https://community.crossref.org/t/refining-rest-api-limits-for-improved-stability-and-reliability/16137), [SQLite](https://sqlite.org/copyright.html), [Playwright MCP package](https://github.com/microsoft/playwright-mcp/blob/main/package.json), [MCP servers license](https://github.com/modelcontextprotocol/servers/blob/main/LICENSE). Ссылки на лицензии остальных проектов — в каталоге.

**Проверка перед установкой:** точная версия/commit; лицензии самого пакета и обязательных зависимостей; стоимость хранения, трафика и инференса; регистрация/карта; права; бесплатные лимиты; способ полного локального запуска. Нет доказательства — статус `requires_verification`, без рекомендации. Использование собственных машин не требует внешнего платежа, но не является нулевой экономической стоимостью.
