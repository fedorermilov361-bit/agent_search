# agent_search — свой «Exa» 

Быстрый старт (из этой папки):

    python agent_search.py "запрос"                       # обычный поиск
    python agent_search.py "запрос" --n 30 --type fast    # быстро: 2 самых быстрых движка, без переранжирования
    python agent_search.py "acme" --category company      # категории: github, pdf, tweet, people, company, "research paper", news, ...
    python agent_search.py "rust async" --domain github.com --after 2025-01-01 --text 800 --rerank llm
    python agent_search.py --describe "описание страницы" # поиск по описанию (нужна LLM)
    python agent_search.py --answer "курс биткоина"       # быстрый ответ
    python agent_search.py --research "вопрос" --effort deep
    python agent_search.py --collection "AI-стартапы" --criteria "основан после 2022" --criteria "открытый код"
    python agent_search.py --monitor-add "новости про Rust" --every 12
    python agent_search.py --canary                       # живы ли парсеры поисковиков
    python agent_search.py --crawl-status                 # очередь краулера, вечные источники, найденные темы
    python agent_search.py --evergreen                    # опросить вечные источники сейчас (новости, HN, Википедия, GitHub Trending, arXiv)
    python agent_search.py --discover                     # поиск новых тем по вашим запросам + горизонт хостов + карты сайтов
    python agent_search.py --serve                        # REST-сервер + краулер (фон)
    python agent_search.py --mcp                          # MCP для вашего агента

LLM: по умолчанию Cloudflare Workers AI (модель — `@cf/openai/gpt-oss-20b`; ключ и account id берутся из
переменных окружения `CLOUDFLARE_API_KEY` и `CLOUDFLARE_ACCOUNT_ID`, задать другую модель: `LLM_MODEL=@cf/...`,
отключить: `SEARCH_NO_DEFAULT_LLM=1`).
Для своего агента: `from agent_search_client import connect` (см. docstring в agent_search_client.py).
Тесты: `python test_agent_search.py` (все сценарии на подставных данных, без интернета).(привет и снова я создатель этого как и обещал редактирую:"Если у вас нет ключа Cloudflare, вы можете использовать любую OpenAI-совместимую модель (например, локальную Ollama). Для этого задайте переменные LLM_BASE_URL и LLM_MODEL. )


## Автономный режим (без запросов и без людей)

    python agent_search.py --daemon

Краулер сам: опрашивает вечные источники (новости, Hacker News, Википедия, GitHub Trending, arXiv), придумывает темы
(случайные статьи Википедии, широкие стартовые темы, частые фразы из своих же страниц; реальные запросы тоже используются, если они есть),
ищет по ним сайты, читает карты сайтов, добавляет «горизонт» хостов по графу ссылок, перепроверяет страницы по их собственному интервалу.
Когда очередь почти пуста, темы ищутся чаще (раз в ≤5 минут) и вдвое больше. Состояние: `python agent_search.py --crawl-status`.

Автозапуск при старте компьютера:
- Linux (systemd): `ExecStart=/usr/bin/python3 /путь/agent_search.py --daemon`, `Restart=always`, `WorkingDirectory=/путь`.
- Windows: `schtasks /Create /TN agent_search /SC ONLOGON /TR "python C:\путь\agent_search.py --daemon"`.

Нагрузка на поисковики: по умолчанию 3 темы за проход (`SEARCH_DISCOVER_QUERIES`) раз в 30 минут (`SEARCH_DISCOVER_MINUTES`), а при пустой очереди вдвое
больше раз в 5 минут — до нескольких сотен запросов в сутки с вашего IP. Если поисковики начинают блокировать, уменьшите эти числа или `SEARCH_DISCOVER=0`.

## Краулер как настоящий поисковый бот

Бот представляется `Mozilla/5.0 (compatible; AgentSearchBot/1.0; +ВАШ_URL)` (задайте `SEARCH_BOT_URL`, лучше — адрес `GET /bot` вашего сервера,
и `SEARCH_BOT_CONTACT` — почта для жалоб, уходит заголовком `From`). Проверка: `python agent_search.py --bot-info`, `python agent_search.py --robots https://сайт/страница`.

Что делает как Googlebot: robots.txt по RFC 9309 (группы, самый длинный шаблон, `*` и `$`, Crawl-delay; при недоступном robots.txt — последняя удачная копия),
`<meta name=robots|agentsearchbot>` и `X-Robots-Tag` (noindex, nofollow, none, unavailable_after; директивы для чужих ботов игнорируются), замедление при 429/5xx/медленных
ответах (`Retry-After` и секунды, и датой), 404 удаляет страницу только со второй проверки, 410 и soft-404 тоже учтены, ловушки краулера (бесконечные календари,
повторяющиеся сегменты, id сессий, лавина параметров) отсекаются, якорный текст входящих ссылок участвует в ранжировании, важные страницы перепроверяются чаще.

## Типы поиска, как у Exa (v22)

`type`: `auto` (по умолчанию) · `neural` · `keyword` · `fast` · **`instant`** (только свой индекс, без сети) · **`lite`** (2 быстрых движка + индекс, ≤10 результатов, содержимое только из базы; параметры, которым нужна LLM, отклоняются ошибкой) · **`deep`** (заданные `additional_queries` + перефразировки LLM → общий поиск → LLM-ранжирование → содержимое и сводный `output`) · **`deep-reasoning`** (то же + один «дозапрос»: LLM смотрит на найденное и предлагает недостающие запросы).
Без LLM `deep` честно работает по заданным запросам и пишет об этом в `notices`.

**Сводный `output`** (при `output_schema`): значения полей собираются со страниц в одно значение с `confidence` (0–1), `level` (high — ≥2 разных сайта согласны; одиночный источник выше 0.6 не получает), цитатами и `conflicts` (другие значения с их цитатами).

**`contents.context`** (`True` | токены | `{max_tokens}`): один блок текста под бюджет — лучшие фрагменты разных страниц, без дубликатов (MMR), ≤3 абзацев с источника, плюс `context_sources`.

**`language`**: `auto` (мягко — язык запроса определяется по письменности/служебным словам, подходящие результаты поднимаются, неподходящие опускаются) · код (`ru`, `en` — жёсткий фильтр, результаты с неизвестным языком остаются) · `any`.
Прочее: `moderation` (грубый фильтр взрослого контента по адресу и заголовку — не классификатор), `user_location` (ISO-2 → регион выдачи, если `region` не задан), `warnings` (что проигнорировано) и `notices` (что полезно знать модели) в ответе.

**Публикации**: `category="publication"` (= `research paper`) подключает OpenAlex и Crossref (бесплатно, без ключа; `SEARCH_BOT_CONTACT` попадает в `mailto` — «вежливый пул»).
**Карточки сущностей**: для `category="company"` / `"people"` у первых 5 результатов поле `entity` — из JSON-LD страницы и (для компаний) Wikidata, только если сайт в Wikidata совпал с сайтом результата. Для людей — только имя, должность, место работы, сайт, ссылки (адрес, почта, телефон не берутся; профили LinkedIn и т.п. не скачиваются). Отключить: `SEARCH_ENTITIES=0`.

## Агентный режим

`effort="ultra"` — до 8 раундов, больше запросов и страниц за раунд; `time_budget_s` (60–10800 с; для ultra по умолчанию 1200). Фоновую задачу можно **мягко остановить**: `job_status(job_id, stop=true)` / `POST /jobs/{id}/stop` / `client.stop(id)` — итог строится из уже собранного, `partial: true`. `cancel` остаётся жёсткой отменой без результата.

CLI: `--language ru`, `--location DE`, `--context 4000`, `--additional "запрос"`, `--type deep`.

## Лицензия

Проект распространяется по лицензии [Apache License 2.0](LICENSE).

Copyright 2026 ermilov fedor

----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
 
