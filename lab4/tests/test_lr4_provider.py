"""ЛР4: адаптер OllamaProvider, build_provider і triage_from_env (специфікація §1).

Мережі немає: urllib.request.urlopen підмінено функцією, що записує запит і повертає задану
відповідь або піднімає задану помилку (у conftest діє блокування вихідних з’єднань, NFR-04).
Реальна модель у ЛР4 не запускається — якість її відповідей N/A.
"""

import io
import json
import socket
import urllib.error
import urllib.request

import pytest

from app import ai_port
from app.ai_port import (
    MockLLM,
    OllamaProvider,
    ProviderTimeout,
    ProviderUnavailable,
    build_provider,
)
from app.triage import Suggestion, first_action, triage_from_env
from app.triage_rules import DEFAULT_RULES_VERSION
from tests.test_lr4_triage import (
    CASES,
    assert_fallback,
    assert_success,
    make_client,
    seed,
    selected_for,
    service,
    suggestion_json,
    triage_unchanged,
)

VALID = suggestion_json()
TRI03 = CASES["TRI-03"]


class FakeResponse(io.BytesIO):
    def __init__(self, body: bytes, status: int = 200):
        super().__init__(body)
        self.status = status

    def getcode(self) -> int:
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


class FakeUrlopen:
    """Замінник urlopen: записує (Request, timeout); повертає відповідь або піднімає виняток."""

    def __init__(self, result):
        self.result = result
        self.calls: list[tuple] = []

    def __call__(self, request, timeout=None, **kwargs):
        self.calls.append((request, timeout))
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result

    def payload(self, index: int = 0) -> dict:
        return json.loads(self.calls[index][0].data.decode("utf-8"))


def ollama_body(response=VALID, **extra) -> bytes:
    return json.dumps({"model": "qwen2.5:7b", "response": response, "done": True, **extra}).encode()


@pytest.fixture
def fake_urlopen(monkeypatch):
    def install(result) -> FakeUrlopen:
        fake = FakeUrlopen(result)
        monkeypatch.setattr(urllib.request, "urlopen", fake)
        monkeypatch.setattr(ai_port, "urlopen", fake, raising=False)
        return fake

    return install


def test_ollama_success_payload(fake_urlopen):
    """Методичка §4 крок 3: POST {url}/api/generate зі stream=false і format=JSON Schema.

    Повертається поле response з JSON-тіла; модель qwen2.5:7b, temperature 0, тайм-аут 8 с;
    один виклик urlopen.
    """
    fake = fake_urlopen(FakeResponse(ollama_body()))
    schema = Suggestion.model_json_schema()

    assert OllamaProvider().generate("Запит", schema=schema) == VALID

    assert len(fake.calls) == 1
    request, timeout = fake.calls[0]
    assert request.full_url == "http://127.0.0.1:11434/api/generate"
    assert request.get_method() == "POST"
    assert timeout == 8
    payload = fake.payload()
    assert payload["model"] == "qwen2.5:7b"
    assert payload["prompt"] == "Запит"
    assert payload["stream"] is False
    assert payload["format"] == schema
    assert payload["options"] == {"temperature": 0}
    assert OllamaProvider.accepts_schema is True


def test_ollama_custom_and_without_schema(fake_urlopen):
    """Специфікація §1: url/model/timeout з конструктора; без schema format="json"."""
    fake = fake_urlopen(FakeResponse(ollama_body()))

    OllamaProvider(url="http://127.0.0.1:9999/", model="llama3.2:3b", timeout=2.5).generate("Q")

    request, timeout = fake.calls[0]
    assert request.full_url == "http://127.0.0.1:9999/api/generate"
    assert timeout == 2.5
    assert fake.payload()["model"] == "llama3.2:3b"
    assert fake.payload()["format"] == "json"


@pytest.mark.parametrize(
    "error, expected",
    [
        (socket.timeout("timed out"), ProviderTimeout),
        (TimeoutError(), ProviderTimeout),
        (urllib.error.URLError(reason=TimeoutError()), ProviderTimeout),
        (urllib.error.URLError(reason=socket.timeout("timed out")), ProviderTimeout),
        (urllib.error.URLError("refused"), ProviderUnavailable),
        (urllib.error.URLError(ConnectionRefusedError(61, "Connection refused")),
         ProviderUnavailable),
        (ConnectionRefusedError(), ProviderUnavailable),
        (ConnectionResetError(), ProviderUnavailable),
        (urllib.error.HTTPError("http://127.0.0.1:11434/api/generate", 500, "Server Error",
                                None, io.BytesIO(b"{}")), ProviderUnavailable),
        (urllib.error.HTTPError("http://127.0.0.1:11434/api/generate", 404, "Not Found",
                                None, io.BytesIO(b"{}")), ProviderUnavailable),
    ],
    ids=[
        "socket-timeout",
        "TimeoutError",
        "URLError-timeout",
        "URLError-socket-timeout",
        "URLError-refused",
        "URLError-ConnectionRefused",
        "ConnectionRefusedError",
        "ConnectionResetError",
        "HTTP-500",
        "HTTP-404",
    ],
)
def test_ollama_errors(fake_urlopen, error, expected):
    """Специфікація §1: тайм-аут → ProviderTimeout (TimeoutError), інші мережеві помилки й
    HTTP ≠ 200 → ProviderUnavailable (ConnectionError); рівно 1 спроба, без повторів."""
    fake = fake_urlopen(error)

    with pytest.raises(expected):
        OllamaProvider().generate("Запит", schema=Suggestion.model_json_schema())

    assert len(fake.calls) == 1
    assert issubclass(ProviderTimeout, TimeoutError)
    assert issubclass(ProviderUnavailable, ConnectionError)


def test_ollama_returned_non_200(fake_urlopen):
    """Специфікація §1: повернута (не піднята) відповідь зі статусом ≠ 200 → ProviderUnavailable."""
    fake = fake_urlopen(FakeResponse(ollama_body(), status=503))

    with pytest.raises(ProviderUnavailable):
        OllamaProvider().generate("Запит")

    assert len(fake.calls) == 1


@pytest.mark.parametrize(
    "body",
    [
        json.dumps({"model": "qwen2.5:7b", "done": True}).encode(),
        json.dumps({"response": 5}).encode(),
        b"not json at all",
        json.dumps(["response"]).encode(),
    ],
    ids=["no-response", "response-not-str", "not-json", "json-array"],
)
def test_ollama_raw_body(fake_urlopen, body):
    """Специфікація §1: тіло без рядка response або не JSON → сире тіло як текст
    (далі спільний валідатор дасть invalid_output)."""
    fake_urlopen(FakeResponse(body))

    assert OllamaProvider().generate("Запит") == body.decode("utf-8")


def test_build_provider():
    """Специфікація §1 build_provider: disabled → None; mock → MockLLM із чергою;
    llm → OllamaProvider з url/model; інше → ValueError."""
    assert build_provider("disabled") is None
    mock = build_provider("mock", mock_responses=[VALID, "{"])
    assert isinstance(mock, MockLLM) and list(mock.responses) == [VALID, "{"]
    empty = build_provider("mock")
    assert isinstance(empty, MockLLM) and list(empty.responses) == []
    llm = build_provider("llm", llm_url="http://127.0.0.1:1234", llm_model="m")
    assert isinstance(llm, OllamaProvider)
    assert (llm.url, llm.model) == ("http://127.0.0.1:1234", "m")
    default = build_provider("llm")
    assert (default.url, default.model, default.timeout) == (
        "http://127.0.0.1:11434",
        "qwen2.5:7b",
        8.0,
    )
    for name in ("openai", "", "Mock", "rule_based"):
        with pytest.raises(ValueError):
            build_provider(name)


def test_triage_from_env_defaults():
    """Специфікація §1 triage_from_env: типово provider=disabled, mode=baseline,
    правила DEFAULT_RULES_VERSION (після покращення — v2)."""
    outcome = triage_from_env({}).run(TRI03["title"], TRI03["description"])

    assert (outcome.provider, outcome.mode, outcome.rules_version) == (
        "disabled",
        "baseline",
        DEFAULT_RULES_VERSION,
    )
    assert (outcome.source, outcome.error_code, outcome.provider_calls) == (
        "rule_based",
        "disabled",
        0,
    )
    assert outcome.request_id is None


@pytest.mark.parametrize(
    "env",
    [
        {"TRIAGE_PROVIDER": "openai"},
        {"TRIAGE_MODE": "auto"},
        {"TRIAGE_MODE": "Agent"},
        {"TRIAGE_RULES": "v999"},
    ],
    ids=["provider-openai", "mode-auto", "mode-case", "rules-unknown"],
)
def test_triage_from_env_unknown(env):
    """Специфікація §1: невідоме значення змінної оточення → ValueError, а не типове."""
    with pytest.raises(ValueError):
        triage_from_env(env)


@pytest.mark.parametrize("mode", ["baseline", "agent"])
def test_triage_from_env_mock_file(tmp_path, mode):
    """Специфікація §1: TRIAGE_MOCK_RESPONSES — JSON-файл зі списком рядків-відповідей двійника."""
    responses = [VALID] if mode == "baseline" else [
        '{"action":"lookup_card","card_id":"C-FRONTEND"}',
        '{"action":"finish","suggestion":' + VALID + "}",
    ]
    path = tmp_path / "mock.json"
    path.write_text(json.dumps(responses, ensure_ascii=False), encoding="utf-8")
    env = {"TRIAGE_PROVIDER": "mock", "TRIAGE_MODE": mode, "TRIAGE_MOCK_RESPONSES": str(path)}

    outcome = triage_from_env(env).run(TRI03["title"], TRI03["description"])

    assert (outcome.provider, outcome.mode, outcome.source) == ("mock", mode, "mock")
    assert outcome.suggestion == json.loads(VALID)
    assert outcome.provider_calls == len(responses)
    assert outcome.raw_responses == responses


def test_triage_from_env_mock_without_file():
    """Специфікація §1: mock без TRIAGE_MOCK_RESPONSES має порожню чергу — виклик двійника
    піднімає AssertionError, який сервіс не перехоплює (не маскується fallback)."""
    triage = triage_from_env({"TRIAGE_PROVIDER": "mock"})

    with pytest.raises(AssertionError):
        triage.run(TRI03["title"], TRI03["description"])


def test_triage_from_env_llm(fake_urlopen):
    """Специфікація §1: TRIAGE_PROVIDER=llm з TRIAGE_LLM_URL/MODEL → OllamaProvider; source=llm."""
    fake = fake_urlopen(FakeResponse(ollama_body()))
    env = {
        "TRIAGE_PROVIDER": "llm",
        "TRIAGE_LLM_URL": "http://127.0.0.1:5555",
        "TRIAGE_LLM_MODEL": "test-model",
    }

    outcome = triage_from_env(env).run(TRI03["title"], TRI03["description"])

    assert (outcome.provider, outcome.source, outcome.fallback_used) == ("llm", "llm", False)
    assert fake.calls[0][0].full_url == "http://127.0.0.1:5555/api/generate"
    assert fake.payload()["model"] == "test-model"
    assert fake.payload()["format"] == Suggestion.model_json_schema()


def test_create_app_default_triage_disabled(db_path, clock, monkeypatch):
    """Специфікація §1 «Підключення»: create_app без triage → triage_from_env() → disabled."""
    from app.main import create_app
    from tests.conftest import ContractClient

    for name in ("TRIAGE_PROVIDER", "TRIAGE_MODE", "TRIAGE_RULES", "TRIAGE_MOCK_RESPONSES"):
        monkeypatch.delenv(name, raising=False)
    client = ContractClient(create_app(db_path, clock))
    request_id = seed(client, TRI03)

    body = triage_unchanged(client, request_id)

    assert_fallback(body, request_id, TRI03, "disabled", [])


@pytest.mark.parametrize(
    "error, code",
    [
        (socket.timeout("timed out"), "timeout"),
        (urllib.error.URLError(reason=TimeoutError()), "timeout"),
        (urllib.error.URLError("refused"), "unavailable"),
    ],
    ids=["socket-timeout", "URLError-timeout", "URLError-refused"],
)
def test_route_with_ollama_failure(db_path, clock, fake_urlopen, error, code):
    """AC-08-07 через реальний адаптер: OllamaProvider з підмінним urlopen.

    Given TRI-03 з коментарем, Triage(provider_name="llm", provider=OllamaProvider()).
    When POST triage, Then 200, правила, source=rule_based, error_code=timeout/unavailable,
    retrieved = відібрані картки, 1 спроба urlopen. Після GET: звернення й коментарі незмінні.
    """
    fake = fake_urlopen(error)
    client = make_client(db_path, clock, OllamaProvider(), provider_name="llm")
    request_id = seed(client, TRI03)

    body = triage_unchanged(client, request_id)

    assert_fallback(body, request_id, TRI03, code, selected_for(TRI03))
    assert len(fake.calls) == 1
    assert service(client).last_triage.provider_calls == 1


@pytest.mark.parametrize("mode", ["baseline", "agent"])
def test_route_with_ollama_success(db_path, clock, fake_urlopen, mode):
    """Методичка §4 крок 3: успішна відповідь адаптера → source=llm; schema у format:
    baseline — Suggestion.model_json_schema(), агент (крок 1) — first_action.json_schema().

    Given TRI-03 з коментарем. When POST triage, Then 200, порада моделі, fallback_used=false.
    Після GET: звернення й коментарі незмінні.
    """
    raw = VALID if mode == "baseline" else '{"action":"finish","suggestion":' + VALID + "}"
    fake = fake_urlopen(FakeResponse(ollama_body(raw)))
    client = make_client(db_path, clock, OllamaProvider(), provider_name="llm", mode=mode,
                         model="qwen2.5:7b")
    request_id = seed(client, TRI03)

    body = triage_unchanged(client, request_id)

    retrieved = selected_for(TRI03) if mode == "baseline" else []
    assert_success(body, request_id, json.loads(VALID), retrieved, source="llm")
    assert len(fake.calls) == 1
    schema = Suggestion.model_json_schema() if mode == "baseline" else first_action.json_schema()
    assert fake.payload()["format"] == schema


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://127.0.0.1", "127.0.0.1:11434"])
def test_ollama_rejects_non_http_scheme(url):
    """Bandit B310 (ЛР4): адаптер приймає лише http(s); інші схеми — ValueError до будь-якого виклику."""
    with pytest.raises(ValueError):
        OllamaProvider(url=url)
