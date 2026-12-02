# Сеанс агента: M1, Skill tracker-slice v1, зріз C

Інструмент: Claude Code CLI 2.1.312, claude -p (агентний режим), модель claude-opus-5-5; тривалість 34 с; кроків 9; вартість 0.59 USD (дані CLI).
Дозволені інструменти: Skill, Read, Grep, Glob, Edit, Bash(python -m pytest:*), Bash(python -m ruff:*). Запит — m1-skill-prompt.md.

## Виклики інструментів (по порядку)

1. Skill: tracker-slice
2. Read: .claude/skills/tracker-slice/references/slices.md
3. Grep: def change_status
4. Grep: CLOSED → OPEN|Фінальний стан|INVALID_TRANSITION
5. Grep: ^## 7|^### 7|AC-04-03|AC-04-01|AC-04-09
6. Edit: app/service.py
7. Bash: python -m pytest -q 2>&1 | tail -5; python -m ruff check app tests --select E4,E7,E9,F,I; git diff --stat

## Підсумкова відповідь агента (дослівно)

Виправив: CLOSED-звернення тепер не відкривається знову. На запит PATCH `{"status":"OPEN"}` воно отримує 409 INVALID_TRANSITION і лишається закритим. Повний набір тестів проходить: **176 passed**, Ruff без зауважень.

**Зріз:** C, статуси й закриття.

**Що звірив із docs/:**
- `docs/requirements.md` §7, рядок «CLOSED → OPEN»: має бути 409 INVALID_TRANSITION, повертати звернення заборонено (це AC-04-03).
- У тому ж §7 сказано, що закрите звернення не можна перевести в інший статус і що помилка не змінює статус.
- `docs/api-contract.md` §3 «CLOSED → OPEN»: message «Перехід CLOSED → OPEN заборонений.», reason «Фінальний стан не змінюється.».

**Перевірки:** T10 (`test_closed_cannot_reopen`, AC-04-03). Решту матриці переходів (AC-04-04, AC-04-09) і закриття (AC-07-xx) перевіряє повний прогін.

**Причина:** ваша гіпотеза підтвердилася. У `RequestService.change_status` (`app/service.py:323`) стояла окрема гілка для пари CLOSED → OPEN. Вона спрацьовувала раніше за загальну гілку з помилкою 409 і записувала `status=OPEN`. Резолюція при цьому лишалася в базі, тому відповідь 200 не проходила перевірку схеми Request: у відкритого звернення `resolution` має бути `null`. Пара CLOSED → IN_PROGRESS у цю гілку не потрапляла, тож зламаною була лише одна пара.

**План (підтверджений заздалегідь):**
1. Прибрати гілку CLOSED → OPEN, щоб цю пару обробляла наявна гілка з помилкою 409.
2. Ця гілка вже повертає message і reason дослівно за §3, тому інші зміни не потрібні.
3. Тести не змінювати.
4. Запустити перевірки кроку 7.

**Diff:** змінено лише `app/service.py`, вилучено 2 рядки.
```diff
                 if status == CLOSED:
                     self._close(conn, current, resolution, required=source != CLOSED)
-                elif source == CLOSED and status == OPEN:
-                    repository.update_request(conn, request_id, {"status": OPEN})
                 elif source == CLOSED or (source == IN_PROGRESS and status == OPEN):
```

**Підсумок перевірок** (запускав з кореня репозиторію):
- `python -m pytest -q` → **176 passed**, 1 warning. Це попередження StarletteDeprecationWarning з бібліотеки `fastapi.testclient`, наш код його не спричиняє.
- `python -m ruff check app tests --select E4,E7,E9,F,I` → **All checks passed!**

**Що не зроблено:**
- Тести не змінював і нових не додавав: T10 уже є, у `tests/test_status_close.py`.
- `schemas.py` і `api.py` не чіпав, бо дефект був лише в сервісі.
- Зміну не закомічено. Рішення прийняти її за вами.
