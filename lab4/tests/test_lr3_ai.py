"""ЛР3: додаткові тести для прогалин набору T0.

Для кожного випадку вказано критерій приймання (AC/FR/§) і очікуваний стан після повторного GET.
Усього 8 випадків після параметризації.

Походження: первинна відповідь AI — reports/lr3/t-ai-draft.txt (Claude Opus 5.5, режим чату).
Рев’ю (docs/ai-log.md, запис AI-17):
- імпорт `from conftest` спричиняв ModuleNotFoundError під час збирання — замінено на tests.conftest;
- дублікати CERT_DONE, status, close, closed_request замінено імпортом із test_status_close.py;
- test_rejected_resolution_exclusive_fields, test_certificate_issued_on_invalid: перевірку
  «field in fields» посилено до точного списку полів (змістовна правка);
- решту чотирьох тестів прийнято без змістовних правок.
"""

from datetime import UTC, datetime, timedelta

import pytest

from tests.conftest import (
    MINIMAL,
    certificate_ready,
    confirm,
    create,
    error_of,
    fields_of,
)
from tests.test_status_close import CERT_DONE, close, closed_request, status

CERT = "ENROLLMENT_CERTIFICATE"


def patch(client, request_id, body):
    return client.patch(f"/requests/{request_id}", json=body)


def get(client, request_id) -> dict:
    response = client.get(f"/requests/{request_id}")
    assert response.status_code == 200, response.text
    return response.json()


def parse_utc(value: str) -> datetime:
    """§6.1: час UTC RFC3339 із Z."""
    assert value.endswith("Z"), value
    return datetime.fromisoformat(value.removesuffix("Z") + "+00:00")


# 1. AC-01-02 / FR-07 — 1 випадок
def test_title_exact_roundtrip(client):
    """AC-01-02, FR-07: допустима назва зберігається точно, без екранування чи заміни символів.

    When POST /requests з title="O'Brien" (прямий апостроф U+0027) та контрольною "Save button",
    Then 201 і title у відповіді дорівнює надісланому.
    Після GET /requests/{повернений id}: title == надісланий текст байт у байт.
    Обидві назви перевіряються в одному випадку, а результат збирається у словник,
    щоб diff при падінні показав обидві.
    """
    titles = ["O'Brien", "Save button"]
    observed = {}
    for title in titles:
        response = client.post("/requests", json={**MINIMAL, "title": title})
        if response.status_code != 201:
            observed[title] = (response.status_code, None, None)
            continue
        created = response.json()
        observed[title] = (201, created["title"], get(client, created["id"])["title"])
    assert observed == {title: (201, title, title) for title in titles}


# 2. FR-03, §8 «Змішані дані», AC-05-03, FR-05 — 1 випадок
def test_patch_valid_urgency_with_unknown_assignee_is_atomic(client):
    """FR-03 (запит перевіряється повністю до збереження), §8 «Змішані дані», AC-05-03.

    Given OPEN, urgency=medium, assignee_id=1.
    When PATCH {"urgency": "high", "assignee_id": 999} (додатний id, якого немає в довіднику staff),
    Then 422 VALIDATION_ERROR, details == [body.assignee_id] (§6.2: строго 1 або 2, етап 3 §6.1, не 404).
    Після GET: звернення ідентичне стану до PATCH — urgency=medium, assignee_id=1, status=OPEN.
    """
    request = create(client)
    assert patch(client, request["id"], {"assignee_id": 1}).status_code == 200
    before = get(client, request["id"])
    assert (before["status"], before["urgency"], before["assignee_id"]) == ("OPEN", "medium", 1)

    response = patch(client, request["id"], {"urgency": "high", "assignee_id": 999})

    assert response.status_code == 422, response.text
    assert error_of(response)["code"] == "VALIDATION_ERROR"
    assert fields_of(response) == ["body.assignee_id"]
    assert get(client, request["id"]) == before


# 3. AC-04-08 з керованим годинником — 1 випадок
def test_confirmation_repeat_controlled_clock(client, clock):
    """AC-04-08, §8 (повтор підтвердження), §6.2 type_confirmed_at.

    Годинник заморожений; час переводиться явно, тому оракул — точні моменти, а не «>».
    Given OPEN ENROLLMENT_CERTIFICATE, підтверджений співробітником 1 о T1.
    When повтор тієї самої пари о T1+5 хв, Then 200 і type_confirmed_at == T1 (не T1+5 хв).
    When підтвердження type_confirmed_by=2 о T2, Then 200, type_confirmed_by=2, type_confirmed_at == T2.
    Після GET: request_type=ENROLLMENT_CERTIFICATE, type_confirmed_by=2, type_confirmed_at == T2.
    """
    clock.frozen = True
    t1 = datetime(2026, 10, 10, 10, 0, 0, tzinfo=UTC)
    clock.now = t1
    request = certificate_ready(client)
    assert request["type_confirmed_by"] == 1
    assert parse_utc(request["type_confirmed_at"]) == t1

    clock.now = t1 + timedelta(minutes=5)
    same = confirm(client, request["id"], CERT, by=1)
    assert same["type_confirmed_by"] == 1
    assert same["type_confirmed_at"] == request["type_confirmed_at"]
    after_same = get(client, request["id"])
    assert (after_same["type_confirmed_by"], after_same["type_confirmed_at"]) == (
        1,
        request["type_confirmed_at"],
    )

    t2 = t1 + timedelta(minutes=10)
    clock.now = t2
    other = confirm(client, request["id"], CERT, by=2)
    assert other["type_confirmed_by"] == 2
    assert parse_utc(other["type_confirmed_at"]) == t2

    final = get(client, request["id"])
    assert final["status"] == "OPEN"
    assert final["request_type"] == CERT
    assert final["type_confirmed_by"] == 2
    assert parse_utc(final["type_confirmed_at"]) == t2


# 4. AC-07-05 / §4 контракту / D-06 — 1 випадок
def test_status_closed_equal_repeat(client):
    """AC-07-05, контракт §4, D-06: рівний повтор закриття через PATCH /status.

    Given CLOSED із резолюцією CERT_DONE (закрито через POST close).
    When PATCH /requests/{id}/status {"status": "CLOSED", "resolution": <та сама>},
    Then 200, status=CLOSED, resolution (включно з resolved_at) не змінена.
    Годинник не заморожений: якби сервіс переписав resolved_at, нове значення відрізнялося б.
    Після GET: звернення повністю дорівнює стану до повтору.
    """
    closed = closed_request(client)

    response = status(client, closed["id"], "CLOSED", resolution=dict(CERT_DONE))

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "CLOSED"
    assert response.json()["resolution"] == closed["resolution"]
    assert get(client, closed["id"]) == closed


# 5. AC-07-03 / §6.11, взаємовиключні поля — 2 випадки
@pytest.mark.parametrize(
    "resolution, field",
    [
        (
            {"resolution_code": "REJECTED", "resolved_by": 2},
            "body.resolution.rejection_reason",
        ),
        (
            {
                "resolution_code": "REJECTED",
                "rejection_reason": "Заявлена послуга не надається.",
                "result_details": {"certificate_number": "CERT-2026-001", "issued_on": "2026-10-10"},
                "resolved_by": 2,
            },
            "body.resolution.result_details",
        ),
    ],
    ids=["rejected-without-reason", "rejected-with-result-details"],
)
def test_rejected_resolution_exclusive_fields(client, resolution, field):
    """AC-07-03, FR-07, §6.11: REJECTED вимагає rejection_reason 10–2000 символів;
    у REJECTED result_details має бути відсутній або null; одночасно непорожні
    взаємовиключні поля дають 422.

    Given комплектний підтверджений OPEN (без порушення його можна було б закрити як REJECTED).
    When POST close з некоректною резолюцією, Then 422 VALIDATION_ERROR з відповідним field.
    Після GET: звернення ідентичне стану до запиту (OPEN, resolution відсутня/null).
    """
    request = certificate_ready(client)

    response = close(client, request["id"], resolution)

    assert response.status_code == 422, response.text
    assert error_of(response)["code"] == "VALIDATION_ERROR"
    # ЛР3, рев’ю: було `field in fields_of(...)`; точний список не пропускає зайвих полів.
    assert fields_of(response) == [field]
    assert get(client, request["id"]) == request


# 6. §6.8 CertificateResult / D-12 — 2 випадки
@pytest.mark.parametrize(
    "issued_on",
    [20261010, "2026-02-30"],
    ids=["integer-not-string", "nonexistent-date"],
)
def test_certificate_issued_on_invalid(client, clock, issued_on):
    """§6.8 (issued_on — існуюча календарна дата ISO 8601), §6.1 (без приведення типів), D-12.

    Вікно D-12 навмисно задане як [2026-02-28, 2026-03-01]: рядок "2026-02-30" лексикографічно
    потрапляє всередину, тож відхилити його може лише справжня календарна перевірка,
    а не порівняння рядків із межами.
    When POST close COMPLETED з issued_on=20261010 (число) або "2026-02-30",
    Then 422 VALIDATION_ERROR з field=body.resolution.result_details.issued_on.
    Після GET: звернення ідентичне стану до запиту (OPEN, без резолюції).
    Контроль оракула: після цього те саме тіло з issued_on="2026-03-01" закриває звернення (200),
    тобто 422 спричинило саме issued_on.
    """
    clock.now = datetime(2026, 2, 28, 23, 0, 0, tzinfo=UTC)
    request = certificate_ready(client)
    clock.now = datetime(2026, 3, 1, 9, 0, 0, tzinfo=UTC)
    bad = {
        **CERT_DONE,
        "result_details": {"certificate_number": "CERT-2026-001", "issued_on": issued_on},
    }

    response = close(client, request["id"], bad)

    assert response.status_code == 422, response.text
    assert error_of(response)["code"] == "VALIDATION_ERROR"
    # ЛР3, рев’ю: було `... in fields_of(...)`; помилка має стосуватися лише issued_on.
    assert fields_of(response) == ["body.resolution.result_details.issued_on"]
    assert get(client, request["id"]) == request

    good = {
        **CERT_DONE,
        "result_details": {"certificate_number": "CERT-2026-001", "issued_on": "2026-03-01"},
    }
    assert close(client, request["id"], good).status_code == 200
