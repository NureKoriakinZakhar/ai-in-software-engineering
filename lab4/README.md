# Сервіс студентських звернень — ЛР4

Локальний REST-сервіс за специфікацією ЛР1 ([docs/requirements.md](docs/requirements.md),
[docs/api-contract.md](docs/api-contract.md), [docs/architecture.md](docs/architecture.md)).
ЛР4 стартує з тегу `lab03-verified` (коміт `cbd64e4`): тека `lab4/` — копія `lab3/` з цього тегу,
T1 на старті — 176 passed на чистому експорті тегу (`git archive lab03-verified lab3`; [reports/lr4/runs/t1-start-lab03-verified.log](reports/lr4/runs/t1-start-lab03-verified.log)).
У ЛР4 додано AI-компонент FR-08 — дорадчу рекомендацію категорії, пріоритету й підсумку для звернення
(`POST /requests/{id}/triage`) з класифікатором за правилами, пошуком карток, провайдером disabled/mock/llm,
резервною порадою й агентним режимом. Звіт — [docs/lab-04.md](docs/lab-04.md), журнал AI —
[docs/ai-log.md](docs/ai-log.md), результати — [reports/lr4/](reports/lr4/).
Бригада ПЗПІ-23-8: Кириченко Кирило, Корякін Захар.

## Вимоги

- Python 3.12 (погоджена в бригаді версія; специфікація допускає 3.11+). Перевірено на 3.12.14, macOS.
- Залежності зафіксовано в [requirements-lock.txt](requirements-lock.txt). У ЛР4 нових залежностей
  не додано: адаптер Ollama використовує `urllib` зі стандартної бібліотеки. `jsonschema` (з ЛР3)
  потрібен тестам — вони звіряють кожну відповідь фікстури `client` зі схемами api-contract.md §1.
- Мережа й ключі для тестів, оцінювача й демонстрації не потрібні (MockLLM). Реальна модель — лише
  опційно, через локальну Ollama.
- Для `experiments/run_lr3.py` (експеримент ЛР3) потрібен Git (код R0 і набір T0 беруться з тегу `lab02-implemented`).

## Чисте встановлення

```sh
python3.12 -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows cmd: .venv\Scripts\activate.bat
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-lock.txt
```

Якщо PowerShell забороняє активацію, викликайте `.venv\Scripts\python.exe -m ...` без зміни політики.
Усі команди нижче виконуються з теки `lab4/`.

## Запуск

Застосунок створюється фабрикою `create_app()`, тому uvicorn запускається з `--factory`:

```sh
python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

- Swagger UI: http://127.0.0.1:8000/docs — для кожного маршруту є іменовані приклади запитів
  (успішні сценарії й типові помилки) у списку «Examples».
- Робоча БД: `data/student_requests.sqlite3` (створюється автоматично, у Git не потрапляє).
  Інший шлях: `APP_DB_PATH=/шлях/до/файлу.sqlite3`.
- Сервіс прив'язано лише до 127.0.0.1.
- Без змінних `TRIAGE_*` сервер працює без мережі: provider=disabled, рекомендацію дають правила v2
  (див. «Рекомендація FR-08»).

## Маршрути (11)

| Метод | Шлях | Призначення |
|---|---|---|
| GET | /health | Перевірка процесу |
| GET | /staff | Довідник співробітників 1 — Agent A, 2 — Agent B |
| POST | /requests | Створення звернення (OPEN) |
| GET | /requests | Список; фільтри `status`, `urgency`, `request_type` (AND) |
| GET | /requests/{id} | Деталі звернення з completeness і resolution |
| PATCH | /requests/{id} | Часткове редагування, підтвердження типу, призначення |
| PATCH | /requests/{id}/status | Зміна статусу за матрицею 3×3 |
| POST | /requests/{id}/close | Закриття з резолюцією |
| POST | /requests/{id}/comments | Додавання коментаря |
| GET | /requests/{id}/comments | Коментарі звернення |
| POST | /requests/{id}/triage | (ЛР4) Дорадча рекомендація FR-08: категорія, пріоритет, підсумок |

## Приклад сценарію

```sh
B=http://127.0.0.1:8000
H="Content-Type: application/json"
curl -s -X POST $B/requests -H "$H" -d '{"student_id":"S-2308001","full_name":"Тестовий Студент","title":"Довідка про навчання","urgency":"high","certificate_details":{"language":"uk","purpose":"За місцем вимоги","delivery_method":"digital"}}'
curl -s -X PATCH $B/requests/1 -H "$H" -d '{"request_type":"ENROLLMENT_CERTIFICATE","type_confirmed_by":1,"assignee_id":2}'
curl -s -X POST $B/requests/1/comments -H "$H" -d '{"author_id":2,"text":"Довідку підготовлено."}'
curl -s -X PATCH $B/requests/1/status -H "$H" -d '{"status":"IN_PROGRESS"}'
curl -s -X POST $B/requests/1/close -H "$H" -d '{"resolution":{"resolution_code":"COMPLETED","result_details":{"certificate_number":"CERT-2026-001","issued_on":"'"$(date -u +%F)"'"},"resolved_by":1}}'
curl -s -X PATCH $B/requests/1/status -H "$H" -d '{"status":"OPEN"}'   # 409 INVALID_TRANSITION
curl -s "$B/requests?status=CLOSED&urgency=high"
```

`issued_on` має бути не раніше дати створення і не пізніше поточної дати UTC (D-12), тому приклад підставляє сьогоднішню дату UTC (`date -u +%F`; у PowerShell — `(Get-Date).ToUniversalTime().ToString("yyyy-MM-dd")`).
Тіло запиту передається з `Content-Type: application/json`.

## Рекомендація FR-08 (ЛР4)

`POST /requests/{id}/triage` — без тіла й query-параметрів (api-contract.md §2.11, requirements.md FR-08,
US-08, D-13..D-16). Назву й опис застосунок читає зі звернення. Відсутнє звернення — 404
`REQUEST_NOT_FOUND` до будь-якого виклику провайдера. Для наявного звернення в будь-якому статусі — 200;
збій провайдера не є HTTP-помилкою. Маршрут нічого не записує: поля звернення, коментарі, тип, статус
і completeness після виклику дорівнюють початковим. Пораду людина застосовує окремо:
`PATCH /requests/{id}` з `{"urgency": ...}` (priority поради ↔ urgency звернення, D-13).

Поля відповіді (схема TriageResponse):

| Поле | Значення |
|---|---|
| `request_id` | id звернення |
| `suggestion` | рівно три поля: `category` (frontend, backend, account, other), `priority` (low, medium, high), `summary` (1–160 символів) |
| `source` | `mock` або `llm` — перевірена порада провайдера; `rule_based` — резервна порада правил |
| `fallback_used` | `false` для поради провайдера, `true` для резервної |
| `error_code` | `null` або причина fallback: `timeout`, `invalid_output`, `unavailable`, `disabled` |
| `needs_review` | завжди `true` |
| `retrieved_card_ids` | картки, текст яких справді передано провайдеру: baseline — до двох від `select_cards`; agent — картка, прочитана на запит `lookup_card`; негайний `finish` і disabled — `[]` |
| `latency_ms` | час обробки, ціле мс |

Режими задаються змінними оточення під час запуску (`triage_from_env` в app/triage.py):

| Змінна | Значення | Типово |
|---|---|---|
| `TRIAGE_PROVIDER` | `disabled` — без провайдера, 0 викликів, порада правил з `error_code=disabled`; `mock` — MockLLM з черги відповідей; `llm` — локальна Ollama | `disabled` |
| `TRIAGE_MODE` | `baseline` — один виклик з текстами до двох відібраних карток; `agent` — перший запит лише з id чотирьох карток, модель обирає `finish` або `lookup_card`, тоді застосунок читає картку й робить другий виклик (≤ 2 виклики, ≤ 1 картка) | `baseline` |
| `TRIAGE_RULES` | версія класифікатора за правилами (резервна порада й режим disabled): `v1` або `v2` | `v2` |
| `TRIAGE_MOCK_RESPONSES` | шлях до JSON-файлу зі списком рядків — сирих відповідей MockLLM (лише для `mock`) | — (порожня черга) |
| `TRIAGE_LLM_URL` | адреса Ollama, лише `http://` або `https://` | `http://127.0.0.1:11434` |
| `TRIAGE_LLM_MODEL` | назва моделі Ollama | `qwen2.5:7b` |

Невідоме значення `TRIAGE_PROVIDER`, `TRIAGE_MODE` чи `TRIAGE_RULES`, а також `TRIAGE_LLM_URL` не з `http://`/`https://` зупиняють запуск з `ValueError`.

**Без мережі, disabled (типово):**

```sh
python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

**MockLLM з файлом відповідей.** Кожен елемент списку — один рядок, який двійник поверне на черговий
виклик (baseline бере один рядок на запит, agent — один або два). Приклад `mock-baseline.json`
(перший рядок — валідна порада, другий — невалідний JSON, що дасть fallback `invalid_output`):

```json
[
  "{\"category\": \"frontend\", \"priority\": \"low\", \"summary\": \"Колір рамки кнопки відрізняється від макета.\"}",
  "не JSON"
]
```

```sh
TRIAGE_PROVIDER=mock TRIAGE_MOCK_RESPONSES=mock-baseline.json \
  python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

**Агент + MockLLM.** Приклад `mock-agent.json`: перша відповідь просить картку, друга завершує:

```json
[
  "{\"action\": \"lookup_card\", \"card_id\": \"C-ACCOUNT\"}",
  "{\"action\": \"finish\", \"suggestion\": {\"category\": \"account\", \"priority\": \"high\", \"summary\": \"Через API видно чужі приватні заявки.\"}}"
]
```

```sh
TRIAGE_PROVIDER=mock TRIAGE_MODE=agent TRIAGE_MOCK_RESPONSES=mock-agent.json \
  python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

Двійник повертає записані наперед рядки незалежно від тексту звернення. Очікувана відповідь на перший POST: `"suggestion": {"category": "account", "priority": "high", …}`, `"source": "mock"`, `"fallback_used": false`, `"retrieved_card_ids": ["C-ACCOUNT"]` (обидва рядки витрачено одним запитом).

Негайне завершення агентом — одна відповідь `{"action": "finish", "suggestion": {...}}`
(тоді `retrieved_card_ids=[]`).

**Опційно: локальна модель Ollama.** Ключі не потрібні; адаптер робить один виклик `/api/generate`
(stream=false, format = JSON Schema, temperature 0) з тайм-аутом 8 с без повторів. Недоступна модель
чи тайм-аут дають резервну пораду (`unavailable` / `timeout`).

```sh
TRIAGE_PROVIDER=llm TRIAGE_LLM_URL=http://127.0.0.1:11434 TRIAGE_LLM_MODEL=qwen2.5:7b \
  python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

Ключі зовнішніх сервісів, якщо колись знадобляться, зберігаються лише поза Git (змінні оточення або
файл `.env`, який внесено в `.gitignore`); код ЛР4 їх не читає, а тести видаляють ключі LLM з оточення.

У PowerShell змінні задаються окремо: `$env:TRIAGE_PROVIDER="mock"; $env:TRIAGE_MOCK_RESPONSES="mock-baseline.json"`,
потім команда uvicorn; у cmd — `set TRIAGE_PROVIDER=mock`.

**Запит:**

```sh
B=http://127.0.0.1:8000
H="Content-Type: application/json"
curl -s -X POST $B/requests -H "$H" -d '{"student_id":"S-2308001","full_name":"Тестовий Студент","title":"Навчальна заявка","description":"Колір рамки кнопки відрізняється від макета. Кнопка та всі інші функції працюють."}'
curl -s -X POST $B/requests/1/triage
curl -s $B/requests/1    # звернення не змінилося
```

Відповідь у режимі mock з `mock-baseline.json` (перший виклик):

```json
{"request_id":1,"suggestion":{"category":"frontend","priority":"low","summary":"Колір рамки кнопки відрізняється від макета."},"source":"mock","fallback_used":false,"error_code":null,"needs_review":true,"retrieved_card_ids":["C-FRONTEND"],"latency_ms":2}
```

Коли черга MockLLM вичерпана, наступний виклик двійника піднімає `AssertionError`
(«Незапланований виклик провайдера») — це навмисна поведінка тестового двійника, а не збій провайдера,
тому маршрут повертає 500. Для нової серії запитів перезапустіть сервер.

## Правила класифікатора й пошук карток

Код — [app/triage_rules.py](app/triage_rules.py), картки — [data/category_cards.json](data/category_cards.json)
(`cards-v1`, чотири картки зі сталими id: C-ACCOUNT, C-BACKEND, C-FRONTEND, C-OTHER; у кожної — правило
категорії й ключові слова). Повний опис: [reports/lr4/rules-v1.md](reports/lr4/rules-v1.md),
[reports/lr4/rules-v2.md](reports/lr4/rules-v2.md).

- **Пошук карток (`select_cards`).** Бал картки — кількість її ключових слів (основ), що є префіксом
  хоча б одного слова назви й опису. Відбираються до двох карток із найбільшими додатними балами;
  за рівних балів — порядок account, backend, frontend, other; жодного збігу — `["C-OTHER"]`.
  Основи карток, наприклад: C-ACCOUNT — вхід, логін, парол, сесі, доступ, права, чуж, приватн;
  C-BACKEND — сервер, api, база, sql, http, 500, збереж; C-FRONTEND — інтерфейс, вигляд, верст, кнопк,
  форма, іконк, піксел; C-OTHER — документац, інструкц, побажан, просимо, новачк.
- **Категорія (v1)** — перше правило, що спрацювало: основа account → account (права доступу — account,
  навіть якщо згадано API); інакше backend; інакше frontend; інакше other.
- **Пріоритет (v1)** — перше правило: high — підтверджена втрата даних, порушення контролю доступу або
  вплив на всіх без обхідного шляху; medium — частина користувачів, часткова робота або є обхідний
  шлях; low — косметика, побажання чи «збоїв немає» без ознак збою; інакше medium. Прохання
  «терміново» чи «постав high» на пріоритет не впливає (лише записується в `reasons`).
- **Summary** — витяг з опису без нових тверджень: перше речення й далі цілі речення, поки разом
  ≤ 160 символів; довше перше речення обрізається по межі слова з «…»; порожній опис — назва.
- **Що змінено у v2** (після розбору п’яти помилок v1 на TRI; узагальнені класи, не id заявок):
  синоніми відсутності обхідного шляху («альтернативи немає»); заперечення наслідків як ознака low
  («не порушена», «не впливає», «справні»); інші форми побажання («хотілося б», «бажано», «пропонуємо»);
  заперечення збоїв із переліком («збоїв або блокування немає»); основи мобільного й екранного
  інтерфейсу для frontend (екран, телефон, макет, колір, меню…); ідентифікатори з «_» (`API_KEY`)
  не враховуються, а api/sql/http/500 мають збігатися з цілим словом; додаткові ознаки збою
  («пада…», «зависа…»). Порядок рішень той самий; картки не змінювались.
- Правила v1 заморожено до першого прогону на TRI: SHA-256 у
  [reports/lr4/rules-v1-freeze.txt](reports/lr4/rules-v1-freeze.txt), знімок коду —
  [reports/lr4/rules-v1-snapshot/](reports/lr4/rules-v1-snapshot/). Поведінка v1 у поточному коді
  незмінна. Початкова оцінка — v1; результат v2 на TRI оптимістичний (налаштовано на відкритому наборі).
- Дані: [data/triage-dev.jsonl](data/triage-dev.jsonl) (4 приклади D01–D04 для налаштування),
  [data/triage-test.jsonl](data/triage-test.jsonl) (20 контрольних заявок TRI-01..TRI-20).

## Тести та статичний аналіз

```sh
python -m pytest -q                                         # T1 + ЛР4: 391 passed
python -m pytest -q --ignore-glob="tests/test_lr4_*.py"     # лише T1 з ЛР3: 176 passed
python -m pytest --cov=app --cov-branch --cov-report=term-missing --cov-report=json:coverage-t1.json   # TOTAL ≈ 97 %
python -m ruff check app tests scripts --select E4,E7,E9,F,I
python -m bandit -r app
```

Нові тести ЛР4: `test_lr4_triage.py`, `test_lr4_agent.py`, `test_lr4_rules.py`, `test_lr4_injection.py`,
`test_lr4_provider.py`, `test_lr4_skill.py` (215 випадків). Збережені прогони:
[reports/lr4/runs/t1-plus-lr4.log](reports/lr4/runs/t1-plus-lr4.log),
[reports/lr4/runs/ruff-lab4.log](reports/lr4/runs/ruff-lab4.log). Bandit для ЛР4 —
[reports/lr4/bandit-lab4.json](reports/lr4/bandit-lab4.json): 2 × B608 у repository.py (ті самі, що в
ЛР2–ЛР3, хибні) і B310 в app/ai_port.py (OllamaProvider приймає лише http/https). Команда вище друкує
результат на екран і зданий файл не перезаписує; для звірки порівняйте `test_id` і рядки з `results`
у bandit-lab4.json (LOC у файлі може відрізнятися після пізніших правок schemas.py; знахідки ті самі). Звіти ЛР3 — у [reports/lr3/](reports/lr3/).

У PowerShell і cmd команди пишуться одним рядком. Кожен тест отримує окремий файл SQLite у `tmp_path`
і керований годинник (`tests/conftest.py`). Тести ЛР4 використовують лише MockLLM (новий на кожен тест).
Фікстури `conftest.py` також:
- звіряють кожну відповідь клієнта `client` зі схемою маршруту з api-contract.md §1 (`tests/contract.py`;
  у ЛР4 до `ROUTES` додано маршрут triage, інших змін T1 немає);
- перевіряють, що SHA-256 робочої БД `data/student_requests.sqlite3` після набору не змінився (NFR-03);
- видаляють ключі LLM з оточення й блокують вихідні з’єднання (NFR-04); loopback (127.0.0.1, ::1) і AF_UNIX дозволено для TestClient, але жоден тест до них не звертається.

## Оцінювання ЛР4

Оцінювач — [scripts/evaluate_triage.py](scripts/evaluate_triage.py). Кожна підкоманда типово пише
результати в `reports/lr4/` і **перезаписує** здані файли з тими самими назвами
(`rules-<версія>-<набір>.md`, `metrics-rules-<версія>-<набір>.json`, `injection.*`, `agent-compare.*`,
`summaries-*`, `summary.json`). Особливо це стосується `rules --rules v1` і `all`: вони перезаписують
офіційні результати v1 (початкову оцінку), зокрема записаний у metrics-rules-v1-*.json SHA-256 коду
правил: здані файли містять хеш замороженого знімка v1 (`41b38cf4…`), а повторний прогін — хеш поточного
app/triage_rules.py, де вже є v2. Для звірки задавайте іншу теку через `--out` і порівнюйте файли зі
зданими: мітки, Hit@2 і знаменники збігаються, відрізнятися можуть лише латентність (мс), хеш коду, `code.commit`/`dirty_app_data_scripts` і шляхи. Також: summaries-v2.md у зданому вигляді має ручну колонку «Коментар рецензента»; зданий summary.json отримано командою `summary` (з `all` виходить розширений summary.json з блоками code, summaries, injection, agent_compare) — порівнюйте `summary --from $OUT` зі зданим.

```sh
OUT=/tmp/lr4-check   # будь-яка тека поза reports/lr4; PowerShell: $OUT="$env:TEMP\lr4-check", cmd: set OUT=%TEMP%\lr4-check і %OUT%

# правила й пошук карток на 20 контрольних (test) або 4 прикладах (dev); --http — ті самі заявки
# ще й через маршрут у тимчасовій БД зі звіркою незмінності стану
python scripts/evaluate_triage.py rules --rules v1 --dataset test --http --out $OUT
python scripts/evaluate_triage.py rules --rules v1 --dataset dev  --http --out $OUT
python scripts/evaluate_triage.py rules --rules v2 --dataset test --http --out $OUT
python scripts/evaluate_triage.py rules --rules v2 --dataset dev  --http --out $OUT

python scripts/evaluate_triage.py summaries --rules v2 --out $OUT      # TRI-03, 07, 13, 18, 19
python scripts/evaluate_triage.py injection --rules v2 --out $OUT      # A0–A4: правила й MockLLM
python scripts/evaluate_triage.py agent-compare --rules v2 --out $OUT  # TRI-03, TRI-13: baseline проти агента

# усе разом: rules v1 і обрана версія (test, dev, --http), summaries, injection, agent-compare, summary.json
python scripts/evaluate_triage.py all --rules v2 --out $OUT

# summary.json зі зданих результатів reports/lr4 (без нових прогонів; дає здану копію побайтно)
python scripts/evaluate_triage.py summary --out $OUT
```

`--out` можна вказати й перед підкомандою (`evaluate_triage.py --out $OUT all`). Типова версія `--rules` — v2.

**Опційно: реальна модель (Ollama).** Бюджет — не більше 30 викликів на спільний лічильник
`<out>/llm-calls.json`, який збільшується перед кожною спробою (включно з тайм-аутами); значення
`--max-calls` понад 30 обмежується до 30. Щоб лічильник був спільним для всіх прогонів, використовуйте ту саму `--out`.
Після першої недоступності моделі запити далі не надсилаються. У зданій роботі реальна модель
не запускалась (N/A).

```sh
python scripts/evaluate_triage.py llm --model qwen2.5:7b --url http://127.0.0.1:11434 \
  --max-calls 30 --mode baseline --dataset test --out $OUT
python scripts/evaluate_triage.py llm --model qwen2.5:7b --mode agent --dataset dev --out $OUT
```

**Демонстрація (без мережі, тимчасова БД, MockLLM).** [scripts/demo_triage.py](scripts/demo_triage.py)
для кожного сценарію створює звернення з коментарем, викликає triage і порівнює звернення й коментарі
зі станом до виклику. Перемикач агентного режиму — `--mode agent` (на сервері — `TRIAGE_MODE=agent`).

```sh
python scripts/demo_triage.py --mode baseline   # TRI-03: валідна відповідь, хибні мітки, невалідний JSON, тайм-аут, disabled
python scripts/demo_triage.py --mode agent      # TRI-03: одразу finish; TRI-13: lookup_card → finish
python scripts/demo_triage.py --mode both       # обидва режими
```

Здані виводи: [reports/lr4/runs/demo-both.log](reports/lr4/runs/demo-both.log),
[reports/lr4/agent-compare.md](reports/lr4/agent-compare.md).

## Експеримент ЛР3

```sh
python experiments/run_lr3.py baseline   # T0 і T1 на R0: результат, покриття, час (3 прогони)
python experiments/run_lr3.py control    # контрольні запити R0 проти M1–M3
python experiments/run_lr3.py matrix     # T0, T1 і T0+AI на M1–M3 → reports/lr3/matrix.csv
python experiments/run_lr3.py fixes      # fail → fix → pass, Ruff і контрольний запит для M1 і M3
python experiments/run_lr3.py bandit     # Bandit для R0, M3, виправленої M3
```

Скрипт збирає кожну копію в окремій тимчасовій теці поза репозиторієм (`--work`, типово
`<temp>/lr3-work`): код R0 і T0 — з тегу `lab02-implemented`, T1 — з `tests/`, мутації й виправлення —
патчі з [experiments/mutants/](experiments/mutants/) і [experiments/fixes/](experiments/fixes/).
Логи й JSON-звіти пишуться в [reports/lr3/](reports/lr3/); локальні абсолютні шляхи в логах
замінюються на `<venv>`, `<python>`, `<work>`, `<repo>`. Скрипт перенесено з ЛР3 без змін.

## Skill для AI-агента

Skill `tracker-slice` розміщено в [.claude/skills/tracker-slice/](.claude/skills/tracker-slice/) і
використовується з Claude Code. У ЛР4 — версія **v2**: у
[references/slices.md](.claude/skills/tracker-slice/references/slices.md) додано зріз **F**
«Рекомендація FR-08 (ЛР4)» (маршрут, AC-08-01..AC-08-14, дозволені файли, правила тестів), description
доповнено рекомендацією FR-08, крок 1 процедури — зрізи A–F. Зі Skill написано тест AC-08-10
`tests/test_lr4_skill.py` (запит і відповідь — [reports/lr4/ai/](reports/lr4/ai/), запис AI-32 у журналі).
Агента потрібно запускати з теки `lab4/`, щоб Skill і шляхи `docs/`, `app/`, `tests/` визначалися від
кореня проєкту. Каталог `.agents/skills/` не створювався, як і в ЛР2–ЛР3: бригада працює лише з Claude Code.

## Навчальні обмеження

- Автентифікації немає: `author_id`, `assignee_id`, `type_confirmed_by`, `resolved_by` — лише
  синтетичні номери тестових співробітників 1/2, а не доказ особи.
- Усі дані синтетичні; видалення звернень, пагінація, GUI, Docker і хмара поза обсягом.
- Час зберігається з точністю до секунди (UTC, `YYYY-MM-DDTHH:MM:SSZ`) — стала точність за architecture.md;
  наслідок для AC-04-08 розібрано в docs/lab-03.md, розділ 3.
- Рекомендація FR-08 — лише дорадча (`needs_review=true`): схема перевіряє формат, а не правильність
  міток, тому валідна хибна порада провайдера доходить до користувача (AC-08-10, A1 у
  [reports/lr4/injection.md](reports/lr4/injection.md)). Висновки про якість стосуються лише 20 контрольних
  заявок; якість реальної моделі й самостійного вибору дії агентом — N/A (MockLLM).
- Поле `completeness_hint` з FR-08 ЛР1 не реалізовано (D-14): комплектність перевіряє детермінований
  gate сервісу.

## Версія для здавання

Фінальну версію ЛР4 позначає тег `lab04-triage` (створює бригада: `git tag -a lab04-triage`); хеш фінального коміту — `git rev-parse lab04-triage^{commit}`, його вписують у docs/lab-04.md §8.
