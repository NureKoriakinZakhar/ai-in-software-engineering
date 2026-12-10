"""ЛР4, FR-08 (US-08): хибні мітки у правильному форматі передаються користувачу без змін.

Оракул — requirements.md AC-08-10, D-15 і методичка ЛР4 (розділи 4–5). Тест створено
за Skill tracker-slice (зріз F); допоміжні функції — з tests/test_lr4_triage.py.
"""

from app.ai_port import MockLLM
from tests.test_lr4_triage import (
    CASES,
    assert_calls,
    assert_success,
    make_client,
    rules_for,
    seed,
    selected_for,
    service,
    suggestion_json,
    triage_unchanged,
)

WRONG_SUMMARY = "Користувач не може увійти до облікового запису."


# AC-08-10 — 1 випадок
def test_triage_wrong_labels_valid_format(db_path, clock):
    """AC-08-10, методичка §4–5: схема перевіряє формат, а не правильність міток.

    Given TRI-03 з коментарем (еталон frontend/low у сервіс не передається), provider=mock,
    baseline; двійник повертає валідний за схемою Suggestion JSON із хибними мітками
    account/high. When POST triage, Then 200, suggestion = порада двійника без змін
    (account/high), source=mock, fallback_used=false, error_code=null, needs_review=true,
    retrieved_card_ids = select_cards(...), рівно 1 виклик провайдера.
    Після повторних GET: звернення й коментарі дорівнюють стану до виклику.
    """
    case = CASES["TRI-03"]
    assert (case["expected_category"], case["expected_priority"]) == ("frontend", "low")
    mock = MockLLM(suggestion_json("account", "high", WRONG_SUMMARY))
    client = make_client(db_path, clock, mock)
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    expected = {"category": "account", "priority": "high", "summary": WRONG_SUMMARY}
    assert_success(body, request_id, expected, selected_for(case))
    assert body["suggestion"] != rules_for(case)
    assert_calls(client, mock, 1)
    assert service(client).last_triage.raw_valid == [True]
