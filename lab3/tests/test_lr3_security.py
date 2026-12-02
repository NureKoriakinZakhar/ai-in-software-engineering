"""ЛР3, перевірки безпеки (методичка, розділ 5) — власні сценарії бригади.

Тест показує, як застосунок обробив конкретні допустимі значення. Спосіб передавання
параметрів у SQL перевірено окремо оглядом repository.py (docs/lab-03.md, розділ 6).
"""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import repository
from app.main import create_app
from tests.conftest import MINIMAL

# Допустимі назви 3–120 символів із метасимволами SQL і лапками.
SQL_TEXTS = [
    "O'Brien",
    "abc' || 'def",
    "x'); DROP TABLE requests; --",
    "Лапки \"подвійні\" та ’типографські’",
    "100% _шаблон_ \\ зворотна риска",
]


@pytest.mark.parametrize(
    "text", SQL_TEXTS, ids=["apostrophe", "concat", "second-statement", "quotes", "like-wildcards"]
)
def test_sql_metacharacters_roundtrip(client, text):
    """FR-01, FR-03, FR-06, FR-07: значення з метасимволами SQL зберігаються без змін.

    POST title → 201; GET і список повертають точний текст. Той самий текст у description
    (PATCH, оновлення) і в коментарі (окрема вставка) також читається байт у байт.
    Після всіх операцій таблиця requests на місці: друге звернення створюється, список має 2 записи.
    """
    created = client.post("/requests", json={**MINIMAL, "title": text})
    assert created.status_code == 201, created.text
    request_id = created.json()["id"]
    assert created.json()["title"] == text
    assert client.get(f"/requests/{request_id}").json()["title"] == text
    assert [r["title"] for r in client.get("/requests").json()] == [text]

    patched = client.patch(f"/requests/{request_id}", json={"description": text})
    assert patched.status_code == 200
    assert client.get(f"/requests/{request_id}").json()["description"] == text

    comment = client.post(
        f"/requests/{request_id}/comments", json={"author_id": 1, "text": text}
    )
    assert comment.status_code == 201
    listed = client.get(f"/requests/{request_id}/comments").json()
    assert [c["text"] for c in listed] == [text]

    assert client.post("/requests", json=MINIMAL).status_code == 201
    assert len(client.get("/requests").json()) == 2


def test_internal_error_hides_traceback(db_path, clock, monkeypatch):
    """§9 і методичка §5 «Секрети й логи»: API не віддає traceback, SQL чи шляхи.

    Збій сховища імітується заміною repository.fetch_staff. Відповідь 500 не містить
    стеку викликів, тексту винятку чи назви класу помилки.
    """
    secret = "SELECT secret FROM staff -- /home/student/.env"

    def broken(conn):
        raise sqlite3.OperationalError(secret)

    app = create_app(db_path, clock)
    monkeypatch.setattr(repository, "fetch_staff", broken)
    response = TestClient(app, raise_server_exceptions=False).get("/staff")
    assert response.status_code == 500
    for leaked in ("Traceback", 'File "', "OperationalError", secret, str(db_path)):
        assert leaked not in response.text
