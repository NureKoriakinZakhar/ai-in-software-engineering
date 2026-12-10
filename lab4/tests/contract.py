"""Перевірка відповідей за JSON Schema з docs/api-contract.md §1 (api-contract §6, ЛР3).

Схеми не копіюються: каталог $defs збирається з підрозділів §1 під час імпорту, тож тест
завжди звіряє відповідь із чинним контрактом. Формати date і date-time перевіряються
(вступ контракту: «перевіряються, а не лише документуються»).
"""

import json
import re
from datetime import date, datetime
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

CONTRACT = Path(__file__).resolve().parents[1] / "docs" / "api-contract.md"

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
_DATE_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})")

FORMATS = FormatChecker(formats=())


@FORMATS.checks("date", raises=ValueError)
def _is_date(value) -> bool:
    if not isinstance(value, str):
        return True
    return bool(_DATE.fullmatch(value)) and date.fromisoformat(value) is not None


@FORMATS.checks("date-time", raises=ValueError)
def _is_date_time(value) -> bool:
    if not isinstance(value, str):
        return True
    return bool(_DATE_TIME.fullmatch(value)) and datetime.fromisoformat(value) is not None


@cache
def catalog() -> dict:
    text = CONTRACT.read_text(encoding="utf-8")
    section = text[text.index("## 1. Каталог JSON-схем") : text.index("## 2. Контракти")]
    blocks = re.findall(r"^### (\w+)\n\n```json\n(.*?)\n```", section, re.M | re.S)
    return {name: json.loads(body) for name, body in blocks}


@cache
def validator(name: str) -> Draft202012Validator:
    defs = catalog()
    if name not in defs:
        raise KeyError(f"Схеми {name} немає в api-contract.md §1")
    root = {"$defs": defs, "$ref": f"#/$defs/{name}"}
    return Draft202012Validator(root, format_checker=FORMATS)


def violations(name: str, instance) -> list[str]:
    errors = sorted(validator(name).iter_errors(instance), key=lambda e: list(e.path))
    return [f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors]


# Маршрут → схема успішної відповіді (api-contract §2). Помилки 400/404/409/422 — Error.
_ID = r"/requests/[^/]+"
ROUTES = (
    ("GET", re.compile(r"/health"), 200, "Health"),
    ("GET", re.compile(r"/staff"), 200, "StaffList"),
    ("POST", re.compile(r"/requests"), 201, "Request"),
    ("GET", re.compile(r"/requests"), 200, "RequestList"),
    ("GET", re.compile(_ID), 200, "Request"),
    ("PATCH", re.compile(_ID), 200, "Request"),
    ("PATCH", re.compile(_ID + r"/status"), 200, "Request"),
    ("POST", re.compile(_ID + r"/close"), 200, "Request"),
    ("POST", re.compile(_ID + r"/comments"), 201, "Comment"),
    ("GET", re.compile(_ID + r"/comments"), 200, "CommentList"),
    ("POST", re.compile(_ID + r"/triage"), 200, "TriageResponse"),
)
ERROR_CODES = {400, 404, 409, 422}


def schema_for(method: str, path: str, status: int) -> str:
    for route_method, pattern, success, name in ROUTES:
        if route_method == method and pattern.fullmatch(path):
            if status == success:
                return name
            if status in ERROR_CODES:
                return "Error"
            raise AssertionError(f"{method} {path}: код {status} не передбачений контрактом")
    raise AssertionError(f"{method} {path}: маршрут відсутній у контракті")


def check_response(response) -> None:
    """Відповідь відповідає схемі свого маршруту й коду; інакше AssertionError зі списком порушень."""
    request = response.request
    name = schema_for(request.method, request.url.path, response.status_code)
    problems = violations(name, response.json())
    assert not problems, (
        f"{request.method} {request.url.path} → {response.status_code} не відповідає "
        f"схемі {name}: {problems}"
    )
