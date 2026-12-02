"""ЛР3, власні сценарії (Кириченко): повна матриця 3 × 3 і атомарність PATCH на етапі 4.

Оракул — requirements.md §7 (матриця) і §8 (атомарний PATCH). Після кожної команди стан
перечитується GET; для відхилених команд звернення має повністю збігатися зі станом до запиту.
"""

import pytest

from tests.conftest import CORR_FULL, certificate_ready, create, error_of, fields_of
from tests.test_status_close import CERT_DONE, close, status


def get(client, request_id) -> dict:
    response = client.get(f"/requests/{request_id}")
    assert response.status_code == 200, response.text
    return response.json()


def in_state(client, source: str) -> dict:
    """Підтверджене комплектне звернення ENROLLMENT_CERTIFICATE у стані source."""
    request = certificate_ready(client)
    if source == "IN_PROGRESS":
        assert status(client, request["id"], "IN_PROGRESS").status_code == 200
    elif source == "CLOSED":
        assert close(client, request["id"], CERT_DONE).status_code == 200
    return get(client, request["id"])


# (поточний, запитуваний, HTTP, код помилки або None, AC) — requirements.md §7.
MATRIX = [
    ("OPEN", "OPEN", 200, None, "AC-04-09"),
    ("OPEN", "IN_PROGRESS", 200, None, "AC-04-01"),
    ("OPEN", "CLOSED", 200, None, "AC-07-01"),
    ("IN_PROGRESS", "OPEN", 409, "INVALID_TRANSITION", "AC-04-04"),
    ("IN_PROGRESS", "IN_PROGRESS", 200, None, "AC-04-04"),
    ("IN_PROGRESS", "CLOSED", 200, None, "AC-07-06"),
    ("CLOSED", "OPEN", 409, "INVALID_TRANSITION", "AC-04-03"),
    ("CLOSED", "IN_PROGRESS", 409, "INVALID_TRANSITION", "AC-04-09"),
    ("CLOSED", "CLOSED", 200, None, "AC-04-03"),
]


@pytest.mark.parametrize(
    "source, target, code, error, ac", MATRIX, ids=[f"{s}->{t}" for s, t, *_ in MATRIX]
)
def test_transition_matrix_full(client, source, target, code, error, ac):
    """Усі 9 пар статусів через PATCH /requests/{id}/status і повторний GET.

    Реальний перехід у CLOSED передає resolution; повтор CLOSED — без неї (D-06).
    Заборонена стрілка й ідемпотентний повтор не змінюють жодного поля.
    """
    before = in_state(client, source)
    extra = {"resolution": CERT_DONE} if target == "CLOSED" and source != "CLOSED" else {}

    response = status(client, before["id"], target, **extra)

    assert response.status_code == code, (ac, response.text)
    after = get(client, before["id"])
    if error is not None:
        assert error_of(response)["code"] == error
        assert fields_of(response) == ["request.status"]
        assert after == before
    elif source == target:
        assert response.json() == before
        assert after == before
    else:
        assert after["status"] == target
        assert response.json() == after
        unchanged = {k: v for k, v in before.items() if k not in ("status", "resolution")}
        assert {k: after[k] for k in unchanged} == unchanged
        assert (after["resolution"] is not None) == (target == "CLOSED")


@pytest.mark.parametrize(
    "setup, body, code, field",
    [
        (
            "open-correction",
            {"urgency": "high", "title": "Нова назва", "correction_details": {"current_value": "B"}},
            422,
            "body.correction_details.current_value",
        ),
        (
            "in-progress-certificate",
            {"urgency": "high", "certificate_details": {"purpose": None}},
            409,
            "request.certificate_details.purpose",
        ),
    ],
    ids=["open-equal-correction-values", "in-progress-clears-required"],
)
def test_patch_atomic_state_dependent(client, setup, body, code, field):
    """FR-03, FR-04, §8: кандидат перевіряється повністю до запису й на етапі 4.

    Коректні urgency/title разом із порушенням, яке видно лише після merge зі збереженим
    станом (AC-03-08: current_value == proposed_value; AC-03-06: очищення purpose в IN_PROGRESS),
    не зберігаються: повторний GET повертає звернення без жодної зміни.
    """
    if setup == "open-correction":
        request = create(client, correction_details=CORR_FULL)
    else:
        request = certificate_ready(client)
        assert status(client, request["id"], "IN_PROGRESS").status_code == 200
    before = get(client, request["id"])
    assert before["urgency"] == "medium"

    response = client.patch(f"/requests/{request['id']}", json=body)

    assert response.status_code == code, response.text
    assert fields_of(response) == [field]
    assert get(client, request["id"]) == before


def test_matrix_covers_all_pairs():
    """Матриця параметризації містить рівно 9 різних пар (requirements.md §7)."""
    states = ("OPEN", "IN_PROGRESS", "CLOSED")
    assert {(s, t) for s, t, *_ in MATRIX} == {(s, t) for s in states for t in states}
