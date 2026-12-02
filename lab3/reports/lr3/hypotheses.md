# Власні гіпотези до звернення до AI (крок 7)

Записано до передавання невдалого тесту агенту. Джерело симптому — прогони матриці
(reports/lr3/runs/m1-t0.log, m1-t1.log, m3-t1.log) і контрольні запити (control-mutants.txt).

## M1 — повторне відкриття CLOSED (діагностує Корякін, перевіряє Кириченко)

- **Симптом:** для CLOSED-звернення PATCH /requests/{id}/status {"status":"OPEN"} повертає 200
  замість 409 INVALID_TRANSITION; повторний GET показує status=OPEN, а resolution лишається
  непорожньою (відповідь порушує інваріант R-04 схеми Request).
- **Порушений критерій:** FR-04, AC-04-03, requirements.md §7 (рядок CLOSED → OPEN: 409, повернення заборонене).
- **Тест:** tests/test_status_close.py::test_closed_cannot_reopen (T10) — у T0 падає на `assert 200 == 409`,
  у T1 раніше — на перевірці схеми відповіді PATCH status.
- **Гіпотеза:** у `RequestService.change_status` (app/service.py) з’явилася гілка, яка обробляє
  пару CLOSED → OPEN до загальної гілки INVALID_TRANSITION і записує status=OPEN. Решта матриці
  працює (CLOSED → IN_PROGRESS дає 409), отже зламана лише одна пара, а не вся умова `source == CLOSED`.
- **Очікуване мінімальне виправлення:** прибрати цю гілку; патч лише в service.py, тест не змінювати.

## M3 — збереження назви з апострофом (діагностує Кириченко, перевіряє Корякін)

- **Симптом:** POST /requests із title="Save button" — 201, із title="O'Brien" — 500
  (у тесті — `sqlite3.OperationalError: near "Brien": syntax error`); title="abc' || 'def" — 201,
  але GET повертає "abcdef".
- **Порушений критерій:** FR-01, FR-07 (збереження без спотворення), AC-01-02; вимога зв’язування
  значень драйвером (методичка §5, джерело [3]).
- **Тест:** tests/test_lr3_ai.py::test_title_exact_roundtrip; також
  tests/test_lr3_security.py::test_sql_metacharacters_roundtrip[apostrophe|concat|second-statement].
- **Гіпотеза:** значення title потрапляє в текст SQL INSERT (app/repository.py, insert_request), а не
  передається параметром `?`: апостроф закриває рядковий літерал, `||` виконується як конкатенація SQL.
  UPDATE (PATCH description) і вставка коментаря працюють, отже дефект лише в одному місці вставки звернення.
- **Очікуване мінімальне виправлення:** повернути `?` для title і передати значення в params; f-рядок
  лишається тільки для назв колонок із білого списку REQUEST_COLUMNS.
