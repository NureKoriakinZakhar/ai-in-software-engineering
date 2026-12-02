"""ЛР3, перевірка NFR-02..NFR-04 і самоперевірка валідатора схем (власні сценарії, Корякін).

NFR-02: 12 невалідних входів N-01..N-12 з api-contract.md §5 надсилаються в реальний API.
NFR-03, NFR-04: фікстури working_db_untouched, db_path і offline у conftest.py діють на кожен
тест набору; тут — явні сценарії, що показують, що ці перевірки не порожні.
"""

import hashlib
import re
import socket

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import (
    LLM_KEYS,
    MINIMAL,
    WORKING_DB,
    NetworkBlocked,
    certificate_ready,
    create,
)
from tests.contract import violations
from tests.test_status_close import CERT_DONE, REJECT

# (id, джерело, метод, шлях відносно звернення або None для /requests, тіло, очікуване поле)
INVALID = [
    ("N-01", "AC-01-03", "POST", None, {**MINIMAL, "title": "Аб"}, "body.title"),
    (
        "N-02",
        "AC-01-03",
        "POST",
        None,
        {k: v for k, v in MINIMAL.items() if k != "student_id"},
        "body.student_id",
    ),
    ("N-03", "AC-03-02", "PATCH", "", {"title": None}, "body.title"),
    ("N-04", "AC-03-03", "PATCH", "", {"status": "CLOSED"}, "body.status"),
    ("N-05", "AC-03-04", "PATCH", "", {"title": "Нова назва", "urgency": "HIGH"}, "body.urgency"),
    (
        "N-06",
        "AC-04-05",
        "PATCH",
        "",
        {"request_type": "STUDENT_DATA_CORRECTION"},
        "body.type_confirmed_by",
    ),
    ("N-07", "AC-05-03", "PATCH", "", {"assignee_id": 3}, "body.assignee_id"),
    ("N-08", "AC-06-02", "POST", "/comments", {"author_id": 1, "text": "x" * 1001}, "body.text"),
    ("N-09", "AC-06-04", "POST", "/comments", {"author_id": 3, "text": "Текст"}, "body.author_id"),
    ("N-10", "§2.8", "POST", "/close", {}, "body.resolution"),
    ("N-11", "§2.7", "PATCH", "/status", {"status": "OPEN", "resolution": REJECT}, "body.resolution"),
    (
        "N-12",
        "FR-07",
        "POST",
        "/close",
        {"resolution": {**REJECT, "rejection_reason": "123456789"}},
        "body.resolution.rejection_reason",
    ),
]


def _strings(value) -> list[str]:
    """Вільний текст із тіла запиту; значення enum (REJECTED, CLOSED…) законно входять у reason."""
    if isinstance(value, str):
        return [] if re.fullmatch(r"[A-Z_]+", value) else [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    return []


@pytest.mark.parametrize(
    "case, source, method, suffix, body, field", INVALID, ids=[c[0] for c in INVALID]
)
def test_invalid_inputs_structured_422(client, case, source, method, suffix, body, field):
    """NFR-02: 100% перевірених невалідних входів → 422 VALIDATION_ERROR із непорожніми
    message і details, точним шляхом поля, без stack trace і без відлуння вхідних значень.
    Повторне читання підтверджує, що попередні дані збережені (методичка §5).
    """
    request = certificate_ready(client)
    before_list = client.get("/requests").json()
    url = "/requests" if suffix is None else f"/requests/{request['id']}{suffix}"

    response = client.request(method, url, json=body)

    assert response.status_code == 422, (case, response.text)
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert isinstance(error["message"], str) and error["message"].strip()
    assert [d["field"] for d in error["details"]] == [field], (case, source)
    assert all(d["reason"].strip() for d in error["details"])
    for leaked in ("Traceback", 'File "', "pydantic", "sqlite"):
        assert leaked not in response.text
    for value in _strings(body):
        if len(value) >= 5:
            assert value not in response.text, (case, value)
    assert client.get("/requests").json() == before_list
    assert client.get(f"/requests/{request['id']}/comments").json() == []


def test_invalid_input_catalog_matches_contract():
    """Набір NFR-02 — рівно 12 входів N-01..N-12 (api-contract.md §5), мінімум NFR-02."""
    assert [c[0] for c in INVALID] == [f"N-{i:02d}" for i in range(1, 13)]


def _digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def test_scenarios_use_temporary_db_only(db_path, clock):
    """NFR-03: сценарії пишуть лише у тимчасовий файл; SHA-256 робочої БД не змінюється,
    а абсолютні шляхи тестової і робочої БД різні."""
    before = _digest(WORKING_DB)
    client = TestClient(create_app(db_path, clock))
    request = create(client, certificate_details={"purpose": "Для банку"})
    client.patch(
        f"/requests/{request['id']}",
        json={"request_type": "ENROLLMENT_CERTIFICATE", "type_confirmed_by": 1},
    )
    client.post(f"/requests/{request['id']}/comments", json={"author_id": 1, "text": "Текст"})
    assert db_path.exists() and db_path.stat().st_size > 0
    assert db_path.resolve() != WORKING_DB.resolve()
    assert _digest(WORKING_DB) == before


def test_network_guard_blocks_outbound(offline):
    """NFR-04: мережевий адаптер замінено функцією, що кидає помилку; ключів LLM немає."""
    import os

    assert not [key for key in LLM_KEYS if os.environ.get(key)]
    with pytest.raises(NetworkBlocked):
        socket.create_connection(("203.0.113.10", 443), timeout=0.1)
    with pytest.raises(NetworkBlocked):
        socket.getaddrinfo("api.anthropic.com", 443)
    assert len(offline) == 2
    offline.clear()  # спроби були навмисні; підсумкова перевірка фікстури — 0 інших викликів


def test_all_routes_offline(client):
    """NFR-04: 100% маршрутів поточного обсягу працюють без LLM і мережі (10 із 10)."""
    request = certificate_ready(client)
    rid = request["id"]
    calls = [
        client.get("/health"),
        client.get("/staff"),
        client.post("/requests", json=MINIMAL),
        client.get("/requests"),
        client.get(f"/requests/{rid}"),
        client.patch(f"/requests/{rid}", json={"assignee_id": 2}),
        client.patch(f"/requests/{rid}/status", json={"status": "IN_PROGRESS"}),
        client.post(f"/requests/{rid}/comments", json={"author_id": 2, "text": "Уточнення"}),
        client.get(f"/requests/{rid}/comments"),
        client.post(f"/requests/{rid}/close", json={"resolution": CERT_DONE}),
    ]
    assert [c.status_code for c in calls] == [200, 200, 201, 200, 200, 200, 200, 201, 200, 200]


def test_contract_validator_rejects_invariant_violations(client):
    """Самоперевірка api-contract §6: валідатор схем не порожній — реальні відповіді проходять,
    а відповіді з порушеним інваріантом (R-01, R-03, R-04, R-11 з §5) відхиляються."""
    staff = client.get("/staff").json()
    opened = certificate_ready(client)
    started = client.patch(f"/requests/{opened['id']}/status", json={"status": "IN_PROGRESS"})
    started = started.json()
    closed = client.post(f"/requests/{opened['id']}/close", json={"resolution": CERT_DONE}).json()
    assert violations("StaffList", staff) == []
    assert violations("Request", started) == []
    assert violations("Request", closed) == []

    broken = {
        "R-01": ("StaffList", staff[:1]),
        "R-03": ("Request", {**closed, "resolution": None}),
        "R-04": ("Request", {**opened, "resolution": closed["resolution"]}),
        "R-11": (
            "Request",
            {**started, "completeness": {**started["completeness"], "is_complete": False}},
        ),
    }
    for case, (schema, instance) in broken.items():
        assert violations(schema, instance), case
