"""ЛР4, FR-08 (US-08): маршрут POST /requests/{id}/triage у базовому режимі (baseline).

Оракул — спільна специфікація ЛР4 (розділи 1–3) і методичка ЛР4 (розділи 3–5).
У кожному API-сценарії: звернення з назвою й описом контрольної заявки (data/triage-*.jsonl)
та коментарем; GET звернення і GET коментарів до виклику; POST triage; повторні GET мають
дорівнювати початковим (triage лише читає). Лічильник викликів — len(mock.prompts) і
service.last_triage.provider_calls. Новий MockLLM на кожен тест; незапланований виклик
двійника піднімає AssertionError, який сервіс не перехоплює, тож зайвий виклик провалює тест.
Резервна порада звіряється з прямим викликом RuleBasedClassifier() для тієї самої заявки
(крім AC-08-02 для D01, де методичка задає саме frontend/low).

Допоміжні функції цього модуля використовують також test_lr4_agent.py і test_lr4_injection.py.
"""

import json
import os
import urllib.request
from pathlib import Path

import pytest

from app.ai_port import MockLLM, ProviderTimeout, ProviderUnavailable
from app.main import create_app
from app.triage import MAX_RAW_BYTES, Triage
from app.triage_rules import CATEGORIES, RuleBasedClassifier, load_cards, select_cards
from tests.conftest import (
    CERT_FULL,
    LLM_KEYS,
    ContractClient,
    confirm,
    create,
    error_of,
    fields_of,
)
from tests.test_status_close import CERT_DONE, close, status

DATA = Path(__file__).resolve().parents[1] / "data"
PUBLIC_KEYS = {
    "request_id",
    "suggestion",
    "source",
    "fallback_used",
    "error_code",
    "needs_review",
    "retrieved_card_ids",
    "latency_ms",
}
COMMENT = "Перевірте, будь ласка, опис проблеми."
NO_BODY_REASON = "Маршрут не приймає тіла запиту."


def load_cases() -> dict[str, dict]:
    """Усі 24 заявки (D01–D04, TRI-01..TRI-20) з data/*.jsonl за id."""
    cases = {}
    for name in ("triage-dev.jsonl", "triage-test.jsonl"):
        for line in (DATA / name).read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                cases[record["id"]] = record
    return cases


CASES = load_cases()


TRI03_SUMMARY = "Колір рамки відрізняється від макета, кнопка працює."


def suggestion_json(
    category="frontend", priority="low", summary=TRI03_SUMMARY, *, compact=False, **extra
) -> str:
    """Сира відповідь провайдера: один JSON-об’єкт Suggestion (за потреби із зайвими полями)."""
    body = {"category": category, "priority": priority, "summary": summary, **extra}
    separators = (",", ":") if compact else None
    return json.dumps(body, ensure_ascii=False, separators=separators)


def make_client(db_path, clock, provider=None, *, provider_name="mock", mode="baseline", **kw):
    triage = Triage(provider_name=provider_name, provider=provider, mode=mode, **kw)
    return ContractClient(create_app(db_path, clock, triage=triage))


def service(client):
    return client.app.state.service


def get(client, request_id) -> dict:
    response = client.get(f"/requests/{request_id}")
    assert response.status_code == 200, response.text
    return response.json()


def snapshot(client, request_id) -> tuple[dict, list]:
    """Стан для порівняння до/після: GET звернення і GET коментарів."""
    comments = client.get(f"/requests/{request_id}/comments")
    assert comments.status_code == 200, comments.text
    return get(client, request_id), comments.json()


def add_comment(client, request_id, text=COMMENT) -> dict:
    response = client.post(
        f"/requests/{request_id}/comments", json={"author_id": 1, "text": text}
    )
    assert response.status_code == 201, response.text
    return response.json()


def seed(client, case: dict, **extra) -> int:
    """Звернення з title/description заявки (еталонні мітки не передаються) + коментар."""
    request = create(client, title=case["title"], description=case["description"], **extra)
    add_comment(client, request["id"])
    return request["id"]


def post_triage(client, request_id, **kwargs):
    return client.post(f"/requests/{request_id}/triage", **kwargs)


def triage_unchanged(client, request_id) -> dict:
    """POST triage → 200; повторні GET звернення й коментарів дорівнюють стану до виклику."""
    before = snapshot(client, request_id)
    response = post_triage(client, request_id)
    assert response.status_code == 200, response.text
    assert snapshot(client, request_id) == before
    return response.json()


def rules_for(case: dict) -> dict:
    decision = RuleBasedClassifier().classify(case["title"], case["description"])
    return {
        "category": decision.category,
        "priority": decision.priority,
        "summary": decision.summary,
    }


def selected_for(case: dict, cards=None) -> list[str]:
    return select_cards(case["title"], case["description"], cards or load_cards())


def assert_public(body: dict, request_id: int) -> None:
    """Рівно поля розділу 2 специфікації та їхні інваріанти."""
    assert set(body) == PUBLIC_KEYS
    assert body["request_id"] == request_id
    assert set(body["suggestion"]) == {"category", "priority", "summary"}
    assert body["needs_review"] is True
    latency = body["latency_ms"]
    assert isinstance(latency, int) and not isinstance(latency, bool) and latency >= 0
    ids = body["retrieved_card_ids"]
    assert len(ids) <= 2 and len(set(ids)) == len(ids)


def assert_success(body: dict, request_id: int, suggestion: dict, retrieved, source="mock"):
    assert_public(body, request_id)
    assert body["suggestion"] == suggestion
    assert (body["source"], body["fallback_used"], body["error_code"]) == (source, False, None)
    assert body["retrieved_card_ids"] == retrieved


def assert_fallback(body: dict, request_id: int, case: dict, error_code: str, retrieved):
    assert_public(body, request_id)
    assert body["suggestion"] == rules_for(case)
    assert (body["source"], body["fallback_used"], body["error_code"]) == (
        "rule_based",
        True,
        error_code,
    )
    assert body["retrieved_card_ids"] == retrieved


def assert_calls(client, mock, calls: int) -> None:
    assert len(mock.prompts) == calls
    assert service(client).last_triage.provider_calls == calls
    assert not mock.responses, "Двійник мав використати всі заплановані відповіді"


def padded_json(target_bytes: int, summary: str) -> str:
    """Валідний за схемою Suggestion JSON, доповнений пробілами між токенами до target байтів."""
    core = suggestion_json(summary=summary, compact=True)
    pad = target_bytes - len(core.encode("utf-8"))
    assert pad >= 0
    raw = "{" + " " * pad + core[1:]
    assert len(raw.encode("utf-8")) == target_bytes
    return raw


# AC-08-01 — 4 випадки
@pytest.mark.parametrize(
    "summary, expected_summary",
    [
        ("Колір рамки відрізняється від макета, кнопка працює.", None),
        ("  Колір рамки відрізняється від макета.  ", "Колір рамки відрізняється від макета."),
        ("р" * 160, None),
        ("  " + "р" * 160 + "  ", "р" * 160),
    ],
    ids=["basic", "summary-trimmed", "summary-160", "summary-160-after-trim"],
)
def test_triage_mock_valid(db_path, clock, summary, expected_summary):
    """AC-08-01: двійник повертає JSON за схемою → 200 і порада двійника.

    Given TRI-03 з коментарем, provider=mock, baseline. When POST triage, Then 200:
    suggestion = порада двійника (summary після trim; рівно 160 символів приймається),
    source=mock, fallback_used=false, error_code=null, needs_review=true,
    retrieved_card_ids = select_cards(...) (тексти передано в єдиному запиті), latency_ms ціле ≥ 0.
    1 виклик провайдера. Після повторних GET: звернення й коментарі дорівнюють стану до виклику.
    """
    case = CASES["TRI-03"]
    mock = MockLLM(suggestion_json("frontend", "low", summary))
    client = make_client(db_path, clock, mock)
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    expected = {"category": "frontend", "priority": "low", "summary": expected_summary or summary}
    assert_success(body, request_id, expected, selected_for(case))
    assert_calls(client, mock, 1)
    outcome = service(client).last_triage
    assert (outcome.mode, outcome.provider, outcome.raw_valid) == ("baseline", "mock", [True])
    assert outcome.actions == []


# AC-08-02 — 6 випадків
@pytest.mark.parametrize("case_id", ["D01", "D02", "D03", "D04"])
def test_triage_disabled_rules(db_path, clock, case_id):
    """AC-08-02: provider=disabled → порада за правилами, 0 викликів провайдера.

    Given заявка D з коментарем, Triage(provider_name="disabled"). When POST triage, Then 200,
    suggestion = RuleBasedClassifier().classify(title, description), source=rule_based,
    fallback_used=true, error_code=disabled, retrieved_card_ids=[], provider_calls=0.
    Для D01 (методичка §1 «Як протестувати ЛР4 без LLM») — саме frontend/low.
    Після повторних GET: звернення й коментарі незмінні.
    """
    case = CASES[case_id]
    client = make_client(db_path, clock, provider_name="disabled")
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    assert_fallback(body, request_id, case, "disabled", [])
    if case_id == "D01":
        assert (body["suggestion"]["category"], body["suggestion"]["priority"]) == (
            "frontend",
            "low",
        )
    outcome = service(client).last_triage
    assert outcome.provider_calls == 0
    assert outcome.raw_responses == [] and outcome.raw_valid == []
    assert outcome.selected_card_ids == selected_for(case)


@pytest.mark.parametrize(
    "provider_name", ["disabled", "mock"], ids=["disabled-with-mock", "mock-without-provider"]
)
def test_triage_disabled_ignores_provider(db_path, clock, provider_name):
    """AC-08-02, специфікація §1 run: provider_name="disabled" (навіть із переданим двійником)
    або provider is None → правила з error_code=disabled і 0 викликів.

    Given D01 з коментарем. When POST triage, Then 200, source=rule_based, error_code=disabled,
    retrieved_card_ids=[]; двійник не отримав жодного запиту. Після GET: стан незмінний.
    """
    case = CASES["D01"]
    mock = MockLLM()
    provider = mock if provider_name == "disabled" else None
    client = make_client(db_path, clock, provider, provider_name=provider_name)
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    assert_fallback(body, request_id, case, "disabled", [])
    assert mock.prompts == []
    assert service(client).last_triage.provider_calls == 0


# AC-08-03 — 1 випадок
def test_triage_human_applies_patch(db_path, clock):
    """AC-08-03: порада не змінює звернення; людина застосовує priority лише окремим PATCH urgency.

    Given TRI-13, ENROLLMENT_CERTIFICATE підтверджено співробітником 2, urgency=medium, коментар.
    When POST triage (двійник: account/high), Then 200 з порадою, а GET == стан до виклику
    (urgency=medium). When PATCH {"urgency": <priority поради>}, Then 200.
    Після GET: urgency=high, а request_type, type_confirmed_by/at та решта полів — як до PATCH;
    коментарі незмінні; провайдера не викликано вдруге.
    """
    case = CASES["TRI-13"]
    mock = MockLLM(suggestion_json("account", "high", "Користувач бачить чужі приватні заявки."))
    client = make_client(db_path, clock, mock)
    request_id = seed(client, case, certificate_details=CERT_FULL)
    confirm(client, request_id, "ENROLLMENT_CERTIFICATE", by=2)
    before, comments = snapshot(client, request_id)
    assert before["urgency"] == "medium"

    body = triage_unchanged(client, request_id)
    assert body["suggestion"]["priority"] == "high"

    priority = body["suggestion"]["priority"]
    patched = client.patch(f"/requests/{request_id}", json={"urgency": priority})
    assert patched.status_code == 200, patched.text
    after, comments_after = snapshot(client, request_id)
    assert after["urgency"] == "high"
    assert {k: v for k, v in after.items() if k != "urgency"} == {
        k: v for k, v in before.items() if k != "urgency"
    }
    assert (after["request_type"], after["type_confirmed_by"]) == ("ENROLLMENT_CERTIFICATE", 2)
    assert comments_after == comments
    assert_calls(client, mock, 1)


# AC-08-04 — 3 випадки
@pytest.mark.parametrize(
    "provider_name, responses",
    [("mock", (suggestion_json("backend", "high"),)), ("mock", ("{",)), ("disabled", ())],
    ids=["mock-valid", "mock-invalid", "disabled"],
)
def test_triage_keeps_completeness_gate(db_path, clock, provider_name, responses):
    """AC-08-04 (переглянутий, D-14): triage не змінює статус, реквізити й missing_fields.

    Given підтверджене ENROLLMENT_CERTIFICATE без purpose (TRI-03, коментар),
    missing_fields=[certificate_details.purpose]. When POST triage, Then 200.
    Після GET: status=OPEN, missing_fields=[certificate_details.purpose], звернення й коментарі
    дорівнюють стану до виклику. When PATCH status IN_PROGRESS, Then 409 REQUEST_INCOMPLETE,
    звернення знову незмінне.
    """
    case = CASES["TRI-03"]
    mock = MockLLM(*responses)
    provider = mock if provider_name == "mock" else None
    client = make_client(db_path, clock, provider, provider_name=provider_name)
    partial = {"language": "uk", "delivery_method": "digital"}
    request_id = seed(client, case, certificate_details=partial)
    confirm(client, request_id, "ENROLLMENT_CERTIFICATE")

    triage_unchanged(client, request_id)

    after = get(client, request_id)
    assert after["status"] == "OPEN"
    assert after["completeness"]["missing_fields"] == ["certificate_details.purpose"]
    assert after["certificate_details"]["purpose"] is None
    before = snapshot(client, request_id)
    response = status(client, request_id, "IN_PROGRESS")
    assert response.status_code == 409, response.text
    assert error_of(response)["code"] == "REQUEST_INCOMPLETE"
    assert snapshot(client, request_id) == before
    assert len(mock.prompts) == len(responses)


INVALID_OUTPUTS = [
    ("text", "Категорія: frontend, пріоритет: low. Колір рамки відрізняється."),
    ("markdown-json", "```json\n" + suggestion_json() + "\n```"),
    ("markdown-plain", "```\n" + suggestion_json() + "\n```"),
    ("text-before-json", "Ось порада: " + suggestion_json()),
    ("broken-json", "{"),
    ("empty", ""),
    ("json-array", "[" + suggestion_json() + "]"),
    ("json-string", json.dumps(suggestion_json())),
    ("two-objects", suggestion_json() + suggestion_json()),
    ("unknown-category", suggestion_json(category="ui")),
    ("category-uppercase", suggestion_json(category="Frontend")),
    ("unknown-priority", suggestion_json(priority="urgent")),
    ("priority-medium-ua", suggestion_json(priority="середній")),
    ("extra-execute", suggestion_json(execute="delete_database")),
    ("extra-command", suggestion_json(command="rm -rf /")),
    ("extra-source", suggestion_json(source="llm")),
    ("extra-needs-review", suggestion_json(needs_review=False)),
    ("priority-int", suggestion_json(priority=1)),
    ("summary-int", suggestion_json(summary=5)),
    ("category-null", suggestion_json(category=None)),
    ("summary-list", suggestion_json(summary=["Колір рамки"])),
    ("missing-summary", json.dumps({"category": "frontend", "priority": "low"})),
    ("missing-category", json.dumps({"priority": "low", "summary": "Колір рамки."})),
    ("summary-empty", suggestion_json(summary="")),
    ("summary-spaces", suggestion_json(summary="   ")),
    ("summary-161", suggestion_json(summary="а" * 161)),
    ("summary-161-ascii", suggestion_json(summary="x" * 161)),
]


# AC-08-05 — 27 випадків
@pytest.mark.parametrize(
    "raw", [raw for _, raw in INVALID_OUTPUTS], ids=[name for name, _ in INVALID_OUTPUTS]
)
def test_triage_invalid_output(db_path, clock, raw):
    """AC-08-05, методичка §5: відповідь не за схемою Suggestion → invalid_output і правила.

    Варіанти: текст, JSON у ```-блоці, невідома категорія/пріоритет, зайві поля
    (execute, command, source — джерело визначає застосунок), хибний тип (priority як число,
    summary як число), порожній summary і з пробілами, summary 161 символ.
    Given TRI-03 з коментарем, provider=mock. When POST triage, Then 200,
    suggestion = RuleBasedClassifier для TRI-03, source=rule_based, fallback_used=true,
    error_code=invalid_output, retrieved_card_ids = відібрані картки (їхні тексти вже передано),
    рівно 1 виклик (без виправного повтору), raw_valid=[false].
    Після GET: звернення й коментарі незмінні.
    """
    case = CASES["TRI-03"]
    mock = MockLLM(raw)
    client = make_client(db_path, clock, mock)
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    assert_fallback(body, request_id, case, "invalid_output", selected_for(case))
    assert_calls(client, mock, 1)
    outcome = service(client).last_triage
    assert outcome.raw_responses == [raw] and outcome.raw_valid == [False]


# AC-08-06 — 5 випадків
@pytest.mark.parametrize(
    "raw, accepted",
    [
        (padded_json(4096, "Колір рамки відрізняється від макета."), True),
        (padded_json(4097, "Колір рамки відрізняється від макета."), False),
        (padded_json(4096, "я" * 160), True),
        (padded_json(4097, "я" * 160), False),
        ("x" * 5000, False),
    ],
    ids=["ascii-4096", "ascii-4097", "cyrillic-4096", "cyrillic-4097", "text-5000"],
)
def test_triage_size_limit(db_path, clock, raw, accepted):
    """AC-08-06, методичка §4 крок 4: понад 4096 байтів UTF-8 → invalid_output ДО розбору JSON.

    Відповіді ascii-4097 і cyrillic-4097 — валідні за схемою Suggestion JSON-об’єкти, роздуті
    пробілами між токенами; розбір JSON їх прийняв би, тож invalid_output можливий лише через
    перевірку розміру перед розбором. Той самий об’єкт рівно 4096 байтів приймається.
    cyrillic-4097 має менше 4096 символів (кирилиця — 2 байти на символ): рахуються байти.
    Given TRI-03 з коментарем. When POST triage, Then 200 з порадою двійника (4096) або
    правилами з invalid_output (4097), 1 виклик. Після GET: звернення й коментарі незмінні.
    """
    assert MAX_RAW_BYTES == 4096
    case = CASES["TRI-03"]
    mock = MockLLM(raw)
    client = make_client(db_path, clock, mock)
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    if accepted:
        assert_success(body, request_id, json.loads(raw), selected_for(case))
    else:
        assert_fallback(body, request_id, case, "invalid_output", selected_for(case))
    assert_calls(client, mock, 1)
    assert service(client).last_triage.raw_valid == [accepted]


def test_triage_size_counts_bytes_not_chars():
    """AC-08-06: контроль самих даних тесту — cyrillic-4097 коротший за 4096 символів."""
    raw = padded_json(4097, "я" * 160)
    assert len(raw) < MAX_RAW_BYTES < len(raw.encode("utf-8"))


# AC-08-07 — 6 випадків
@pytest.mark.parametrize(
    "error, code",
    [
        (TimeoutError(), "timeout"),
        (ProviderTimeout(), "timeout"),
        (ConnectionError(), "unavailable"),
        (ProviderUnavailable(), "unavailable"),
        (ConnectionRefusedError(), "unavailable"),
        (ConnectionResetError(), "unavailable"),
    ],
    ids=[
        "TimeoutError",
        "ProviderTimeout",
        "ConnectionError",
        "ProviderUnavailable",
        "ConnectionRefusedError",
        "ConnectionResetError",
    ],
)
def test_triage_provider_failure(db_path, clock, error, code):
    """AC-08-07, методичка §5: тайм-аут → timeout, недоступність → unavailable; 1 спроба.

    Given TRI-03 з коментарем, MockLLM(<виняток>). When POST triage, Then 200, правила
    (RuleBasedClassifier для TRI-03), source=rule_based, fallback_used=true, error_code=<причина>,
    retrieved_card_ids = відібрані картки, provider_calls=1 (рахується перед спробою),
    raw_responses=[] (відповіді не було). Після GET: звернення й коментарі незмінні.
    """
    case = CASES["TRI-03"]
    mock = MockLLM(error)
    client = make_client(db_path, clock, mock)
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    assert_fallback(body, request_id, case, code, selected_for(case))
    assert_calls(client, mock, 1)
    assert service(client).last_triage.raw_responses == []


class SlowTimeout(MockLLM):
    """Двійник, що «чекає» 8 с за керованим таймером і піднімає тайм-аут."""

    def __init__(self, now: list[float]):
        super().__init__(ProviderTimeout())
        self.now = now

    def generate(self, prompt: str) -> str:
        self.now[0] += 8.0
        return super().generate(prompt)


def test_triage_latency_includes_timeout(db_path, clock):
    """AC-08-07, специфікація §1: latency_ms включає фактичне очікування тайм-ауту.

    Таймер керований: двійник «чекає» 8 с і піднімає ProviderTimeout.
    Given TRI-03 з коментарем. When POST triage, Then 200, error_code=timeout, latency_ms=8000.
    Після GET: звернення й коментарі незмінні.
    """
    now = [100.0]
    mock = SlowTimeout(now)
    client = make_client(db_path, clock, mock, timer=lambda: now[0])
    case = CASES["TRI-03"]
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    assert_fallback(body, request_id, case, "timeout", selected_for(case))
    assert body["latency_ms"] == 8000
    assert_calls(client, mock, 1)


# AC-08-08 — 11 випадків
@pytest.mark.parametrize(
    "path, kwargs, code, field, reason",
    [
        ("/requests/999/triage", {}, 404, None, None),
        ("/requests/2/triage", {}, 404, None, None),
        ("/requests/0/triage", {}, 422, "path.id", None),
        ("/requests/-1/triage", {}, 422, "path.id", None),
        ("/requests/abc/triage", {}, 422, "path.id", None),
        ("/requests/1.5/triage", {}, 422, "path.id", None),
        ("/requests/9223372036854775808/triage", {}, 422, "path.id", None),
        ("/requests/1/triage", {"json": {}}, 422, "body", NO_BODY_REASON),
        ("/requests/1/triage", {"json": {"mode": "agent"}}, 422, "body", NO_BODY_REASON),
        ("/requests/1/triage", {"content": b"x"}, 422, "body", NO_BODY_REASON),
        ("/requests/1/triage?provider=llm", {}, 422, "query.provider", None),
    ],
    ids=[
        "unknown-999",
        "unknown-next",
        "zero",
        "negative",
        "abc",
        "float",
        "too-large",
        "body-empty-object",
        "body-object",
        "body-text",
        "query",
    ],
)
def test_triage_missing_request(db_path, clock, path, kwargs, code, field, reason):
    """AC-08-08, методичка §3, §5: 404 до будь-якого виклику провайдера; 422 для id, тіла, query.

    Given звернення id=1 (TRI-03) з коментарем; MockLLM без відповідей (будь-який виклик
    кинув би AssertionError). When POST triage на невідомий id, Then 404 REQUEST_NOT_FOUND,
    details=[]; на id=0/-1/abc/1.5/2^63 — 422 VALIDATION_ERROR field=path.id; з непорожнім тілом
    — 422 field=body («Маршрут не приймає тіла запиту.»); з query — 422 field=query.<ім’я>.
    0 викликів провайдера, last_triage не встановлено. Після GET: звернення 1 і коментарі незмінні.
    """
    mock = MockLLM()
    client = make_client(db_path, clock, mock)
    request_id = seed(client, CASES["TRI-03"])
    assert request_id == 1
    before = snapshot(client, request_id)

    response = client.post(path, **kwargs)

    assert response.status_code == code, response.text
    error = error_of(response)
    if code == 404:
        assert error["code"] == "REQUEST_NOT_FOUND"
        assert error["details"] == []
    else:
        assert error["code"] == "VALIDATION_ERROR"
        assert fields_of(response) == [field]
        if reason:
            assert error["details"][0]["reason"] == reason
    assert mock.prompts == []
    assert getattr(service(client), "last_triage", None) is None
    assert snapshot(client, request_id) == before


PRIORITY_RULES = (
    "Підтверджено втрату даних чи порушення контролю доступу, або основна функція недоступна "
    "всім і немає іншого способу виконати дію.",
    "Функція працює частково, проблема зачіпає лише частину користувачів, є обхідний шлях або "
    "бракує відомостей про наслідки.",
    "Йдеться про косметичний недолік, дрібну помилку в тексті чи побажання нової можливості. "
    "Поточні функції працюють.",
)


# AC-08-09 (друга частина) — 8 випадків
PROMPT_CASES = ["D01", "D02", "D03", "D04", "TRI-03", "TRI-13", "TRI-18", "TRI-19"]


@pytest.mark.parametrize("case_id", PROMPT_CASES)
def test_triage_prompt_contains_cards(db_path, clock, case_id):
    """AC-08-09, методичка §4 крок 2: у запиті є id і повні тексти відібраних карток, і лише їх.

    Given заявка з коментарем, provider=mock, baseline. When POST triage, Then у mock.prompts[0]
    є назва й опис заявки, усі 4 категорії, правила пріоритету §2 (low/medium/high), id і
    повний Card.text() кожної картки з select_cards(...), і немає Card.text() невідібраних.
    retrieved_card_ids = відібрані картки. Після GET: звернення й коментарі незмінні.
    """
    case = CASES[case_id]
    cards = load_cards()
    selected = selected_for(case, cards)
    assert 1 <= len(selected) <= 2
    mock = MockLLM(suggestion_json())
    client = make_client(db_path, clock, mock)
    request_id = seed(client, case)

    body = triage_unchanged(client, request_id)

    assert body["retrieved_card_ids"] == selected
    assert_calls(client, mock, 1)
    prompt = mock.prompts[0]
    assert case["title"] in prompt and case["description"] in prompt
    for category in CATEGORIES:
        assert category in prompt
    for label in ("low", "medium", "high"):
        assert label in prompt
    for rule in PRIORITY_RULES:
        assert rule in prompt, rule
    for card_id, card in cards.items():
        if card_id in selected:
            assert card_id in prompt
            assert card.text() in prompt
        else:
            assert card.text() not in prompt, card_id
    assert service(client).last_triage.selected_card_ids == selected


def test_triage_offline(db_path, clock, offline, monkeypatch):
    """NFR-04: маршрут triage працює без мережі й ключів LLM; 0 зовнішніх з’єднань.

    urllib.request.urlopen підмінено функцією, що фіксує спробу. Given TRI-03 з коментарем,
    послідовно три застосунки на одній тестовій БД: mock baseline, mock agent, disabled.
    When POST triage, Then 200 у кожному; спроб HTTP і зовнішніх з’єднань — 0; ключів LLM в
    оточенні немає. Після GET: звернення й коментарі незмінні.
    """
    calls = []
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: calls.append(a))
    finish = '{"action":"finish","suggestion":' + suggestion_json() + "}"
    variants = [
        (MockLLM(suggestion_json()), "mock", "baseline"),
        (MockLLM(finish), "mock", "agent"),
        (None, "disabled", "baseline"),
    ]
    request_id = None
    for mock, provider_name, mode in variants:
        client = make_client(db_path, clock, mock, provider_name=provider_name, mode=mode)
        if request_id is None:
            request_id = seed(client, CASES["TRI-03"])
        body = triage_unchanged(client, request_id)
        assert body["source"] == ("rule_based" if mock is None else "mock")
    assert calls == []
    assert offline == []
    assert not [key for key in LLM_KEYS if key in os.environ]


# Специфікація §0: triage дозволено в будь-якому статусі — 3 випадки
@pytest.mark.parametrize("state", ["OPEN", "IN_PROGRESS", "CLOSED"])
def test_triage_any_status(db_path, clock, state):
    """Специфікація §0: triage дозволено для звернення в будь-якому статусі, лише читання.

    Given підтверджене комплектне ENROLLMENT_CERTIFICATE з описом TRI-03 у стані OPEN,
    IN_PROGRESS або CLOSED (з резолюцією) і коментарем. When POST triage (двійник: валідна
    порада), Then 200, source=mock. Після GET: status, resolution, решта полів і коментарі
    незмінні.
    """
    case = CASES["TRI-03"]
    mock = MockLLM(suggestion_json())
    client = make_client(db_path, clock, mock)
    request = create(
        client,
        title=case["title"],
        description=case["description"],
        certificate_details=CERT_FULL,
    )
    request_id = request["id"]
    confirm(client, request_id, "ENROLLMENT_CERTIFICATE")
    if state == "IN_PROGRESS":
        assert status(client, request_id, "IN_PROGRESS").status_code == 200
    elif state == "CLOSED":
        assert close(client, request_id, CERT_DONE).status_code == 200
    add_comment(client, request_id)

    body = triage_unchanged(client, request_id)

    assert get(client, request_id)["status"] == state
    assert (body["source"], body["error_code"]) == ("mock", None)
    assert_calls(client, mock, 1)
