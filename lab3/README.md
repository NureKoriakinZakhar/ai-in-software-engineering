# Сервіс студентських звернень — ЛР3

Локальний REST-сервіс за специфікацією ЛР1 ([docs/requirements.md](docs/requirements.md),
[docs/api-contract.md](docs/api-contract.md), [docs/architecture.md](docs/architecture.md)).
ЛР3 перевіряє реалізацію ЛР2 (тег `lab02-implemented`) розширеними тестами, контрольованими
мутаціями й статичним аналізом; звіт — [docs/lab-03.md](docs/lab-03.md).
Бригада ПЗПІ-23-8: Кириченко Кирило, Корякін Захар.

## Вимоги

- Python 3.12 (погоджена в бригаді версія; специфікація допускає 3.11+). Перевірено на 3.12.14, macOS.
- Залежності зафіксовано в [requirements-lock.txt](requirements-lock.txt). У ЛР3 додано лише
  `jsonschema` (і його залежності): тести звіряють кожну відповідь фікстури `client` зі схемами api-contract.md §1.
- Для `experiments/run_lr3.py` потрібен Git (код R0 і набір T0 беруться з тегу `lab02-implemented`).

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

## Тести та статичний аналіз

```sh
python -m pytest -q
python -m pytest --cov=app --cov-branch --cov-report=term-missing --cov-report=json:coverage-t1.json
python -m ruff check app tests --select E4,E7,E9,F,I
python -m bandit -r app -f json -o bandit-r0.json
```

Звіти, здані в [reports/lr3/](reports/lr3/), команди вище не перезаписують: для звірки порівняйте `totals`
у coverage-t1.json і `results` у bandit-r0.json зі зданими файлами. Покриття T0 (coverage-t0.json) отримується
лише кроком `python experiments/run_lr3.py baseline`, бо T0 береться з тегу `lab02-implemented`.

У PowerShell і cmd команди пишуться одним рядком. Кожен тест отримує окремий файл SQLite у `tmp_path`
і керований годинник (`tests/conftest.py`). Фікстури `conftest.py` також:
- звіряють кожну відповідь клієнта `client` зі схемою маршруту з api-contract.md §1 (`tests/contract.py`);
- перевіряють, що SHA-256 робочої БД `data/student_requests.sqlite3` після набору не змінився (NFR-03);
- видаляють ключі LLM з оточення й блокують вихідні з’єднання (NFR-04).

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
замінюються на `<venv>`, `<python>`, `<work>`, `<repo>`.

## Маршрути (10)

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

## Приклад сценарію

```sh
B=http://127.0.0.1:8000
H="Content-Type: application/json"
curl -s -X POST $B/requests -H "$H" -d '{"student_id":"S-2308001","full_name":"Тестовий Студент","title":"Довідка про навчання","urgency":"high","certificate_details":{"language":"uk","purpose":"За місцем вимоги","delivery_method":"digital"}}'
curl -s -X PATCH $B/requests/1 -H "$H" -d '{"request_type":"ENROLLMENT_CERTIFICATE","type_confirmed_by":1,"assignee_id":2}'
curl -s -X POST $B/requests/1/comments -H "$H" -d '{"author_id":2,"text":"Довідку підготовлено."}'
curl -s -X PATCH $B/requests/1/status -H "$H" -d '{"status":"IN_PROGRESS"}'
curl -s -X POST $B/requests/1/close -H "$H" -d '{"resolution":{"resolution_code":"COMPLETED","result_details":{"certificate_number":"CERT-2026-001","issued_on":"2026-11-17"},"resolved_by":1}}'
curl -s -X PATCH $B/requests/1/status -H "$H" -d '{"status":"OPEN"}'   # 409 INVALID_TRANSITION
curl -s "$B/requests?status=CLOSED&urgency=high"
```

`issued_on` має бути не раніше дати створення і не пізніше поточної дати UTC (D-12).
Тіло запиту передається з `Content-Type: application/json`.

## Skill для AI-агента

Skill `tracker-slice` розміщено в [.claude/skills/tracker-slice/](.claude/skills/tracker-slice/)
(версія v1 без змін із тегу `lab02-implemented`) і використовується з Claude Code. Агента потрібно запускати з теки `lab3/`, щоб Skill
і шляхи `docs/`, `app/`, `tests/` визначалися від кореня проєкту. Каталог `.agents/skills/`
для інших агентів не створювався: бригада працювала лише з Claude Code.

## Навчальні обмеження

- Автентифікації немає: `author_id`, `assignee_id`, `type_confirmed_by`, `resolved_by` — лише
  синтетичні номери тестових співробітників 1/2, а не доказ особи.
- Усі дані синтетичні; видалення звернень, пагінація, GUI, Docker і хмара поза обсягом.
- Час зберігається з точністю до секунди (UTC, `YYYY-MM-DDTHH:MM:SSZ`) — стала точність за architecture.md;
  наслідок для AC-04-08 розібрано в docs/lab-03.md, розділ 3.
