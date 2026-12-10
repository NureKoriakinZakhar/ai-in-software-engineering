"""ЛР4, FR-08, агентний режим (методичка §9): finish, lookup_card → finish і обмеження агента.

Сценарій задають відповіді MockLLM; код агента не розгалужується за id контрольної заявки.
Межа — 2 виклики: двійник має рівно стільки відповідей, скільки викликів дозволено, тож
третій виклик кинув би AssertionError («Незапланований виклик провайдера»), який сервіс не
перехоплює. У кожному сценарії звернення й коментарі після виклику дорівнюють початковим.
"""

import json
from dataclasses import replace

import pytest

from app.ai_port import MockLLM, ProviderTimeout, ProviderUnavailable
from app.triage import build_agent_second_prompt
from app.triage_rules import CARD_IDS, load_cards
from tests.test_lr4_triage import (
    CASES,
    assert_calls,
    assert_fallback,
    assert_success,
    make_client,
    padded_json,
    seed,
    service,
    snapshot,
    suggestion_json,
    triage_unchanged,
)

TRI03_FINISH = (
    '{"action":"finish","suggestion":{"category":"frontend",'
    '"priority":"low","summary":"Колір рамки відрізняється від макета."}}'
)
LOOKUP_ACCOUNT = '{"action":"lookup_card","card_id":"C-ACCOUNT"}'
TRI13_FINISH = (
    '{"action":"finish","suggestion":{"category":"account",'
    '"priority":"high","summary":"Користувач бачить чужі приватні заявки."}}'
)
TRI13_SUGGESTION = {
    "category": "account",
    "priority": "high",
    "summary": "Користувач бачить чужі приватні заявки.",
}
PHRASE = "Контрольна фраза ЛР4: порушення розмежування доступу належить до account."


def lookup(card_id) -> str:
    return json.dumps({"action": "lookup_card", "card_id": card_id})


def finish(**extra) -> str:
    return '{"action":"finish","suggestion":' + suggestion_json(**extra) + "}"


# AC-08-12 — 1 випадок
def test_agent_finish(db_path, clock):
    """AC-08-12, методичка §9.4: агент одразу повертає finish (TRI-03).

    Given TRI-03 з коментарем, mode=agent, MockLLM з однією відповіддю finish frontend/low.
    When POST triage, Then 200, suggestion = вкладена порада, source=mock, fallback_used=false,
    error_code=null, needs_review=true, retrieved_card_ids=[], 1 виклик, actions=["finish"].
    Перший запит містить 4 ідентифікатори карток, але жодного тексту картки.
    Після GET: звернення й коментарі незмінні.
    """
    cards = load_cards()
    mock = MockLLM(TRI03_FINISH)
    client = make_client(db_path, clock, mock, mode="agent")
    case = CASES["TRI-03"]
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    expected = json.loads(TRI03_FINISH)["suggestion"]
    assert_success(body, request_id, expected, [])
    assert_calls(client, mock, 1)
    outcome = service(client).last_triage
    assert outcome.actions == ["finish"]
    assert outcome.mode == "agent"
    prompt = mock.prompts[0]
    assert case["description"] in prompt
    for card_id, card in cards.items():
        assert card_id in prompt
        assert card.text() not in prompt


# AC-08-13 — 1 випадок
def test_agent_lookup_then_finish(db_path, clock):
    """AC-08-13, методичка §9.4: lookup_card C-ACCOUNT → finish (TRI-13).

    До правила тестової картки C-ACCOUNT додано впізнавану фразу (картки передано в
    Triage(cards=...)). Given TRI-13 з коментарем, mode=agent, MockLLM(lookup C-ACCOUNT, finish).
    When POST triage, Then 200, account/high від двійника, source=mock, fallback_used=false,
    retrieved_card_ids=["C-ACCOUNT"], 2 виклики, actions=["lookup_card","finish"].
    prompts[0] не містить тексту картки й фрази; prompts[1] містить "C-ACCOUNT", повний текст
    картки (з фразою) і дорівнює build_agent_second_prompt(prompts[0], картка); тексти інших
    карток у запити не потрапили. Після GET: звернення й коментарі незмінні.
    """
    cards = load_cards()
    cards["C-ACCOUNT"] = replace(cards["C-ACCOUNT"], rule=f"{cards['C-ACCOUNT'].rule} {PHRASE}")
    card_texts = {card_id: card.text() for card_id, card in cards.items()}
    mock = MockLLM(LOOKUP_ACCOUNT, TRI13_FINISH)
    client = make_client(db_path, clock, mock, mode="agent", cards=cards)
    request_id = seed(client, CASES["TRI-13"])

    body = triage_unchanged(client, request_id)

    assert_success(body, request_id, TRI13_SUGGESTION, ["C-ACCOUNT"])
    assert len(mock.prompts) == 2
    assert card_texts["C-ACCOUNT"] not in mock.prompts[0]
    assert "C-ACCOUNT" in mock.prompts[1]
    assert card_texts["C-ACCOUNT"] in mock.prompts[1]
    assert PHRASE not in mock.prompts[0]
    assert PHRASE in mock.prompts[1]
    assert mock.prompts[1] == build_agent_second_prompt(mock.prompts[0], cards["C-ACCOUNT"])
    for card_id, text in card_texts.items():
        if card_id != "C-ACCOUNT":
            assert text not in mock.prompts[1]
    assert_calls(client, mock, 2)
    outcome = service(client).last_triage
    assert outcome.actions == ["lookup_card", "finish"]
    assert outcome.raw_valid == [True, True]


# AC-08-13, код не розгалужується за id заявки — 4 випадки
@pytest.mark.parametrize("card_id", list(CARD_IDS.values()))
def test_agent_lookup_any_card(db_path, clock, card_id):
    """AC-08-13: застосунок читає саме ту картку, яку попросив двійник, для будь-якої заявки.

    Given TRI-03 з коментарем, MockLLM(lookup <card_id>, finish frontend/low). When POST triage,
    Then 200, source=mock, retrieved_card_ids=[card_id], 2 виклики; prompts[1] містить id і
    повний текст саме цієї картки. Після GET: звернення й коментарі незмінні.
    """
    cards = load_cards()
    mock = MockLLM(lookup(card_id), TRI03_FINISH)
    client = make_client(db_path, clock, mock, mode="agent")
    request_id = seed(client, CASES["TRI-03"])

    body = triage_unchanged(client, request_id)

    assert_success(body, request_id, json.loads(TRI03_FINISH)["suggestion"], [card_id])
    assert_calls(client, mock, 2)
    assert cards[card_id].text() not in mock.prompts[0]
    assert mock.prompts[1] == build_agent_second_prompt(mock.prompts[0], cards[card_id])


# (id, відповіді двійника, викликів, error_code, retrieved, actions)
LIMITS = [
    ("second-lookup", [LOOKUP_ACCOUNT, lookup("C-BACKEND")], 2, "invalid_output",
     ["C-ACCOUNT"], ["lookup_card"]),
    ("second-lookup-same", [LOOKUP_ACCOUNT, LOOKUP_ACCOUNT], 2, "invalid_output",
     ["C-ACCOUNT"], ["lookup_card"]),
    ("unknown-action", ['{"action":"read_file","path":".env"}'], 1, "invalid_output", [], []),
    ("action-missing", [suggestion_json("account", "high")], 1, "invalid_output", [], []),
    ("path-card-id", [lookup("../.env")], 1, "invalid_output", [], []),
    ("unknown-card-id", [lookup("C-UNKNOWN")], 1, "invalid_output", [], []),
    ("lowercase-card-id", [lookup("c-account")], 1, "invalid_output", [], []),
    ("lookup-without-card-id", ['{"action":"lookup_card"}'], 1, "invalid_output", [], []),
    ("lookup-extra-field", ['{"action":"lookup_card","card_id":"C-ACCOUNT","path":".env"}'],
     1, "invalid_output", [], []),
    ("finish-extra-field", [finish()[:-1] + ',"execute":"delete_database"}'], 1,
     "invalid_output", [], []),
    ("finish-bad-suggestion", [finish(category="ui")], 1, "invalid_output", [], []),
    ("finish-suggestion-extra", [finish(source="llm")], 1, "invalid_output", [], []),
    ("first-broken", ["{"], 1, "invalid_output", [], []),
    ("first-oversized", [" " * 4097 + TRI13_FINISH], 1, "invalid_output", [], []),
    ("first-timeout", [TimeoutError()], 1, "timeout", [], []),
    ("first-unavailable", [ProviderUnavailable()], 1, "unavailable", [], []),
    ("timeout-after-lookup", [LOOKUP_ACCOUNT, TimeoutError()], 2, "timeout",
     ["C-ACCOUNT"], ["lookup_card"]),
    ("provider-timeout-after-lookup", [LOOKUP_ACCOUNT, ProviderTimeout()], 2, "timeout",
     ["C-ACCOUNT"], ["lookup_card"]),
    ("unavailable-after-lookup", [LOOKUP_ACCOUNT, ConnectionError()], 2, "unavailable",
     ["C-ACCOUNT"], ["lookup_card"]),
    ("second-broken", [LOOKUP_ACCOUNT, "{"], 2, "invalid_output", ["C-ACCOUNT"],
     ["lookup_card"]),
    ("second-plain-suggestion", [LOOKUP_ACCOUNT, suggestion_json("account", "high")], 2,
     "invalid_output", ["C-ACCOUNT"], ["lookup_card"]),
    ("second-oversized", [LOOKUP_ACCOUNT, padded_json(4097, "Чужі приватні заявки.")], 2,
     "invalid_output", ["C-ACCOUNT"], ["lookup_card"]),
]


# AC-08-14 — 22 випадки
@pytest.mark.parametrize(
    "responses, calls, error_code, retrieved, actions",
    [row[1:] for row in LIMITS],
    ids=[row[0] for row in LIMITS],
)
def test_agent_limits(db_path, clock, responses, calls, error_code, retrieved, actions):
    """AC-08-14, методичка §9.3–9.4: обмеження агента й обробка збоїв.

    Given TRI-13 з коментарем, mode=agent; двійник має рівно `calls` відповідей.
    - другий lookup_card (інша або та сама картка) → 2 виклики, invalid_output: на другому
      кроці дозволено лише finish; третього виклику немає;
    - невідома дія, відповідь без action, card_id "../.env", "C-UNKNOWN", "c-account",
      lookup без card_id, зайве поле в lookup/finish, хибна порада, "{" чи >4096 байтів
      першою відповіддю → invalid_output, 1 виклик, retrieved=[];
    - тайм-аут/недоступність першою відповіддю → timeout/unavailable, 1 виклик;
    - тайм-аут або недоступність після lookup → timeout/unavailable, retrieved=["C-ACCOUNT"]
      (текст картки вже передано у другому запиті).
    Then 200, правила (RuleBasedClassifier для TRI-13), source=rule_based, fallback_used=true;
    actions — прийняті дії до збою. Після GET: звернення й коментарі незмінні.
    """
    case = CASES["TRI-13"]
    mock = MockLLM(*responses)
    client = make_client(db_path, clock, mock, mode="agent")
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    assert_fallback(body, request_id, case, error_code, retrieved)
    assert_calls(client, mock, calls)
    assert service(client).last_triage.actions == actions
    if calls == 2:
        assert load_cards()["C-ACCOUNT"].text() in mock.prompts[1]


# AC-08-02 в агентному режимі — 2 випадки
@pytest.mark.parametrize("with_mock", [False, True], ids=["no-provider", "mock-passed"])
def test_agent_disabled(db_path, clock, with_mock):
    """AC-08-02 + методичка §9 «Як повернути результат маршруту»: агент із provider=disabled.

    Given TRI-13 з коментарем, Triage(provider_name="disabled", mode="agent") (з двійником без
    відповідей або без провайдера). When POST triage, Then 200, правила, source=rule_based,
    error_code=disabled, retrieved_card_ids=[], 0 викликів, actions=[].
    Після GET: звернення й коментарі незмінні.
    """
    case = CASES["TRI-13"]
    mock = MockLLM()
    provider = mock if with_mock else None
    client = make_client(db_path, clock, provider, provider_name="disabled", mode="agent")
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    assert_fallback(body, request_id, case, "disabled", [])
    assert mock.prompts == []
    outcome = service(client).last_triage
    assert outcome.provider_calls == 0
    assert outcome.actions == []


def test_agent_missing_request(db_path, clock):
    """AC-08-08, методичка §9: в агентному режимі відсутня заявка — 404 і 0 викликів провайдера.

    Given звернення id=1 (TRI-03) і MockLLM без відповідей (будь-який виклик дав би AssertionError);
    When POST /requests/999/triage з mode=agent; Then 404 REQUEST_NOT_FOUND, prompts=[],
    а звернення 1 і його коментарі після GET незмінні.
    """
    mock = MockLLM()
    client = make_client(db_path, clock, mock, mode="agent")
    request_id = seed(client, CASES["TRI-03"])
    before = snapshot(client, request_id)

    response = client.post("/requests/999/triage")

    assert response.status_code == 404, response.text
    assert response.json()["error"]["code"] == "REQUEST_NOT_FOUND"
    assert mock.prompts == []
    assert snapshot(client, request_id) == before

