Режим чату, без Skill. Проєкт — «Сервіс студентських звернень» (FastAPI + SQLite, модуль sqlite3). Потрібна діагностика й мінімальне виправлення дефекту збереження назви звернення.

Невдалий тест (зафіксований до патча, змінювати не можна) — tests/test_lr3_ai.py::test_title_exact_roundtrip: POST /requests із title "O'Brien" і "Save button" має дати 201, а GET за поверненим id — точний текст (FR-01, FR-07, AC-01-02). Додатково tests/test_lr3_security.py::test_sql_metacharacters_roundtrip перевіряє title, description і текст коментаря з метасимволами SQL.

Стислий вивід (python -m pytest -q --tb=line):
```
E   sqlite3.OperationalError: near "Brien": syntax error
app/repository.py:68: sqlite3.OperationalError: near "Brien": syntax error
E   sqlite3.OperationalError: near "Brien": syntax error
app/repository.py:68: sqlite3.OperationalError: near "Brien": syntax error
E   assert 'abcdef' == "abc' || 'def"
tests/test_lr3_security.py:39: assert 'abcdef' == "abc' || 'def"
E   sqlite3.OperationalError: 3 values for 11 columns
app/repository.py:68: sqlite3.OperationalError: 3 values for 11 columns
FAILED tests/test_lr3_ai.py::test_title_exact_roundtrip - sqlite3.Operational...
FAILED tests/test_lr3_security.py::test_sql_metacharacters_roundtrip[apostrophe]
FAILED tests/test_lr3_security.py::test_sql_metacharacters_roundtrip[concat]
FAILED tests/test_lr3_security.py::test_sql_metacharacters_roundtrip[second-statement]
4 failed, 2 passed, 1 warning in 0.11s
```
Параметри, що пройшли: quotes ('Лапки "подвійні" та ’типографські’'), like-wildcards ('100% _шаблон_ \ зворотна риска').

Фрагмент реалізації (app/repository.py):
```python
REQUEST_COLUMNS = (
    "student_id", "full_name", "title", "description", "urgency", "status",
    "assignee_id", "request_type", "type_confirmed_by", "type_confirmed_at",
)

def insert_request(conn: sqlite3.Connection, values: dict, created_at: str) -> int:
    columns = (*REQUEST_COLUMNS, "created_at")
    params = [values[c] for c in REQUEST_COLUMNS if c != "title"] + [created_at]
    placeholders = ", ".join(f"'{values['title']}'" if c == "title" else "?" for c in columns)
    cursor = conn.execute(
        f"INSERT INTO requests ({', '.join(columns)}) VALUES ({placeholders})", params
    )
    return cursor.lastrowid

def update_request(conn: sqlite3.Connection, request_id: int, changes: dict) -> None:
    unknown = set(changes) - set(REQUEST_COLUMNS)
    if unknown:
        raise ValueError(f"Недозволені колонки: {sorted(unknown)}")
    if not changes:
        return
    assignments = ", ".join(f"{column} = ?" for column in changes)
    conn.execute(
        f"UPDATE requests SET {assignments} WHERE id = ?",
        [*changes.values(), request_id],
    )
```

Моя гіпотеза: значення title потрапляє в текст SQL INSERT, а не передається параметром «?»: апостроф закриває рядковий літерал, «||» виконується як конкатенація SQL. UPDATE (PATCH description) і вставка коментаря працюють, тож дефект лише в insert_request.

Завдання: (1) підтвердь або спростуй гіпотезу, пояснивши шлях даних для кожного з трьох невдалих параметрів; (2) запропонуй мінімальний unified diff лише для app/repository.py (без змін тестів і без послаблення валідації); (3) оціни, чи небезпечний f-рядок у update_request і в рядку INSERT після виправлення (Bandit позначає обидва як B608).
