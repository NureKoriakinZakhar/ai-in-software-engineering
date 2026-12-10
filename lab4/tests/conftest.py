import hashlib
import ipaddress
import socket
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.contract import check_response

START = datetime(2026, 10, 10, 10, 0, 0, tzinfo=UTC)

# NFR-03: робоча БД, яку тести не мають відкривати чи змінювати.
WORKING_DB = Path(__file__).resolve().parents[1] / "data" / "student_requests.sqlite3"
_TEST_DB_PATHS: set[Path] = set()

# NFR-04: змінні оточення з ключами LLM, яких не має бути під час тестів.
LLM_KEYS = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "LLM_API_KEY")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class NetworkBlocked(RuntimeError):
    """Вихідне з’єднання заборонене в тестах (NFR-04)."""


class FakeClock:
    def __init__(self, start: datetime = START, step: int = 1):
        self.now = start
        self.step = timedelta(seconds=step)
        self.frozen = False

    def __call__(self) -> datetime:
        current = self.now
        if not self.frozen:
            self.now += self.step
        return current


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


def _sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


@pytest.fixture(scope="session", autouse=True)
def working_db_untouched():
    """NFR-03: 0 змінених байтів робочої БД після всього набору (SHA-256 до/після)."""
    before = _sha256(WORKING_DB)
    yield
    assert _sha256(WORKING_DB) == before, "NFR-03: тести змінили робочу БД"


@pytest.fixture
def db_path(tmp_path):
    """NFR-03: окремий тимчасовий файл SQLite для кожного тесту, не робочий файл."""
    path = (tmp_path / "test.sqlite3").resolve()
    assert path != WORKING_DB.resolve()
    assert path not in _TEST_DB_PATHS, "NFR-03: шлях тестової БД використано повторно"
    _TEST_DB_PATHS.add(path)
    return path


def _is_local(address) -> bool:
    host = address[0] if isinstance(address, tuple) else address
    if isinstance(host, bytes):
        host = host.decode()
    if not isinstance(host, str) or host in LOCAL_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """NFR-04: без ключа LLM і з блокуванням усіх вихідних з’єднань; 0 зовнішніх викликів.

    Мережевий адаптер замінено функцією, що кидає NetworkBlocked. Loopback і AF_UNIX
    дозволені: їх використовує цикл подій усередині процесу, це не зовнішній виклик.
    """
    for key in LLM_KEYS:
        monkeypatch.delenv(key, raising=False)
    attempts: list = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_getaddrinfo = socket.getaddrinfo

    def guard(address) -> None:
        if not _is_local(address):
            attempts.append(address)
            raise NetworkBlocked(f"Вихідне з’єднання заборонене: {address!r}")

    def connect(self, address):
        if self.family != getattr(socket, "AF_UNIX", None):
            guard(address)
        return real_connect(self, address)

    def connect_ex(self, address):
        if self.family != getattr(socket, "AF_UNIX", None):
            guard(address)
        return real_connect_ex(self, address)

    def getaddrinfo(host, *args, **kwargs):
        guard((host,))
        return real_getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    yield attempts
    assert attempts == [], f"NFR-04: спроби зовнішніх з’єднань: {attempts}"


class ContractClient(TestClient):
    """TestClient, що звіряє кожну відповідь зі схемою api-contract.md §1 (api-contract §6)."""

    def request(self, method, url, *args, **kwargs):
        response = super().request(method, url, *args, **kwargs)
        check_response(response)
        return response


@pytest.fixture
def client(db_path, clock) -> TestClient:
    return ContractClient(create_app(db_path, clock))


MINIMAL = {"student_id": "S-2308001", "full_name": "Тестовий Студент", "title": "Довідка"}
CERT_FULL = {"language": "uk", "purpose": "За місцем вимоги", "delivery_method": "digital"}
CORR_FULL = {"target_field": "full_name", "current_value": "A", "proposed_value": "B"}


def create(client, **extra) -> dict:
    response = client.post("/requests", json={**MINIMAL, **extra})
    assert response.status_code == 201, response.text
    return response.json()


def confirm(client, request_id: int, request_type: str, by: int = 1, **extra) -> dict:
    body = {"request_type": request_type, "type_confirmed_by": by, **extra}
    response = client.patch(f"/requests/{request_id}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def certificate_ready(client) -> dict:
    request = create(client, certificate_details=CERT_FULL)
    return confirm(client, request["id"], "ENROLLMENT_CERTIFICATE")


def correction_ready(client) -> dict:
    request = create(client, correction_details=CORR_FULL)
    return confirm(client, request["id"], "STUDENT_DATA_CORRECTION")


def reject(client, request_id: int, by: int = 1) -> dict:
    resolution = {
        "resolution_code": "REJECTED",
        "rejection_reason": "Послуга не надається.",
        "resolved_by": by,
    }
    response = client.post(f"/requests/{request_id}/close", json={"resolution": resolution})
    assert response.status_code == 200, response.text
    return response.json()


def error_of(response) -> dict:
    return response.json()["error"]


def fields_of(response) -> list[str]:
    return [d["field"] for d in error_of(response)["details"]]
