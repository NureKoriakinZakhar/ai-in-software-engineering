"""ЛР4: точка розширення ADR-02 — порт текстового провайдера та його адаптери.

Провайдер отримує лише готовий текст запиту й повертає текст відповіді. Він не має доступу до
файлів, SQL, repository чи методів зміни звернень; ключі API не читаються й не потрібні.
"""

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from collections import deque
from typing import Protocol

DEFAULT_LLM_URL = "http://127.0.0.1:11434"
DEFAULT_LLM_MODEL = "qwen2.5:7b"
DEFAULT_LLM_TIMEOUT = 8.0
PROVIDER_NAMES = ("disabled", "mock", "llm")


class TextProvider(Protocol):
    def generate(self, prompt: str) -> str: ...


class ProviderTimeout(TimeoutError):
    """Провайдер не відповів вчасно → error_code "timeout"."""


class ProviderUnavailable(ConnectionError):
    """Сервіс моделі недоступний або відповів не 200 → error_code "unavailable"."""


class MockLLM:
    """Тестовий двійник (методичка §4): черга відповідей, журнал запитів, виняток піднімається."""

    def __init__(self, *responses):
        self.responses = deque(responses)
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.responses:
            raise AssertionError("Незапланований виклик провайдера")
        response = self.responses.popleft()
        if isinstance(response, Exception):
            raise response
        return response


class OllamaProvider:
    """Опційний адаптер локальної Ollama (/api/generate, stream=false, format=JSON Schema).

    Один виклик — одна спроба: автоматичних повторів немає; тайм-аут 8 с на виклик.
    """

    accepts_schema = True

    def __init__(
        self,
        url: str = DEFAULT_LLM_URL,
        model: str = DEFAULT_LLM_MODEL,
        timeout: float = DEFAULT_LLM_TIMEOUT,
    ):
        # ЛР4 (Bandit B310): лише http(s); file:// та інші схеми urllib відхиляються одразу.
        if urllib.parse.urlsplit(url).scheme not in ("http", "https"):
            raise ValueError("TRIAGE_LLM_URL має починатися з http:// або https://")
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def generate(self, prompt: str, schema: dict | None = None) -> str:
        payload = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
            "format": schema if schema is not None else "json",
            "options": {"temperature": 0},
        }
        request = urllib.request.Request(
            f"{self.url}/api/generate",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            response = urllib.request.urlopen(request, timeout=self.timeout)
            try:
                status = getattr(response, "status", None)
                if status is None and hasattr(response, "getcode"):
                    status = response.getcode()
                body = response.read()
            finally:
                if hasattr(response, "close"):
                    response.close()
        except urllib.error.HTTPError as exc:
            raise ProviderUnavailable(f"Сервіс моделі відповів HTTP {exc.code}.") from exc
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise ProviderTimeout("Сервіс моделі не відповів вчасно.") from exc
            raise ProviderUnavailable("Сервіс моделі недоступний.") from exc
        except TimeoutError as exc:
            raise ProviderTimeout("Сервіс моделі не відповів вчасно.") from exc
        except (ConnectionError, http.client.HTTPException) as exc:
            raise ProviderUnavailable("Сервіс моделі недоступний.") from exc
        if status is not None and status != 200:
            raise ProviderUnavailable(f"Сервіс моделі відповів HTTP {status}.")
        text = body.decode("utf-8", errors="replace") if isinstance(body, bytes) else str(body)
        try:
            parsed = json.loads(text)
        except ValueError:
            return text
        if isinstance(parsed, dict) and isinstance(parsed.get("response"), str):
            return parsed["response"]
        return text


def build_provider(
    name: str,
    *,
    mock_responses: list | None = None,
    llm_url: str | None = None,
    llm_model: str | None = None,
) -> TextProvider | None:
    """disabled → None; mock → MockLLM; llm → OllamaProvider; інше → ValueError."""
    if name == "disabled":
        return None
    if name == "mock":
        return MockLLM(*(mock_responses or []))
    if name == "llm":
        return OllamaProvider(url=llm_url or DEFAULT_LLM_URL, model=llm_model or DEFAULT_LLM_MODEL)
    raise ValueError(f"Невідомий провайдер: {name!r}; допустимі {', '.join(PROVIDER_NAMES)}.")
