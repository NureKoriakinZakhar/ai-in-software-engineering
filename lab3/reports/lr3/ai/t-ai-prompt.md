Ти допомагаєш бригаді в ЛР3 «Тестування, діагностика та виправлення дефектів». Проєкт — локальний REST-сервіс «Сервіс студентських звернень» (FastAPI + SQLite), адаптований Mini Issue Tracker: issues → requests, users → staff, priority → urgency. Реалізації сервісу ти не бачиш — лише вимоги, контракт, фікстури й наявні тести.

ЗАВДАННЯ. Напиши ОДИН новий файл pytest `tests/test_lr3_ai.py` для прогалин наявного набору T0 — загалом ДО ВОСЬМИ нових тестових випадків (рахуються варіанти після параметризації). Дозволено лише додавання нового файлу; conftest.py і наявні тести не змінюй. Використовуй наші фікстури (client, clock) і допоміжні функції з tests/conftest.py. Для кожного випадку в docstring або коментарі вкажи критерій приймання (AC) і очікувані дані після повторного GET. Якщо правильне за контрактом очікування може суперечити поведінці сервісу або ти не впевнений в оракулі, опиши розбіжність окремо після коду.

Прогалини, які ми виявили, зіставивши T0 з AC:
1. AC-01-02 / FR-07: точне збереження допустимої назви з прямим апострофом (O'Brien) і звичайної назви (Save button): POST 201, GET за поверненим id відтворює точний текст. T0 перевіряє лише межі довжини назви з літер «Д».
2. FR-03, §8 «Змішані дані», AC-05-03: OPEN з urgency=medium і assignee_id=1; один PATCH з urgency=high та assignee_id=999 (додатний id, якого немає в довіднику). T0 перевіряє лише title+assignee_id=8 без попереднього призначення.
3. AC-04-08: T0 (test_confirmation_repeat) порівнює час через «>», покладаючись на те, що FakeClock додає 1 с на кожен виклик. Потрібен оракул із керованим годинником: заморожений clock і явне переведення clock.now.
4. AC-07-05 / §4 контракту: рівний повтор закриття через другий вхід — PATCH /requests/{id}/status зі status=CLOSED і тією самою resolution (T0 перевіряє рівний повтор лише через POST close).
5. AC-07-03 / §6.11: взаємовиключні поля резолюції — REJECTED без rejection_reason та REJECTED із непорожнім result_details.
6. §6.8 CertificateResult / D-12: issued_on не рядок (число 20261010) або неіснуюча дата (2026-02-30) — 422 з field=body.resolution.result_details.issued_on, звернення не змінене.

=== Вимоги (docs/requirements.md) ===
| FR-01 | Створення | POST створює звернення з title, student_id, full_name; description="", urgency=medium, status=OPEN, тип не підтверджений. id і created_at встановлює сервер. Початкові реквізити дозволені лише для одного типу. |
| FR-03 | Часткове редагування | Редагуються лише дозволені явно передані поля, із вкладеним merge. Запит перевіряється повністю до збереження. CLOSED забороняє PATCH 409. student_id і full_name змінюються лише в OPEN (D-11). Відсутнє поле не змінюється. |
| FR-05 | Відповідальний | assignee_id дорівнює 1, 2 або null. Призначення через PATCH; null знімає призначення; інший ID — 422. Призначення не є умовою початку обробки. |
| FR-07 | Результат, збереження та валідація | CLOSED вимагає COMPLETED із реквізитами за типом або REJECTED із причиною від 10 до 2000 символів. Звернення, реквізити, підтвердження, резолюція та коментарі зберігаються в SQLite після перезапуску; некоректні запити не змінюють БД. |

- **AC-01-02:** Given title після trim має рівно 3 або 120 символів, When POST /requests, Then 201 з нормалізованою назвою.
- **AC-03-04:** Given OPEN, When PATCH із коректним title та urgency="HIGH", Then 422 і title не змінений.
- **AC-04-08:** Given OPEN, тип ENROLLMENT_CERTIFICATE підтверджений співробітником 1, When PATCH тієї самої пари, Then 200 і type_confirmed_at незмінний; When PATCH ENROLLMENT_CERTIFICATE з type_confirmed_by=2, Then 200, type_confirmed_by=2 і новий type_confirmed_at.
- **AC-05-03:** Given OPEN, When PATCH assignee_id=3 або true, Then 422 і призначення незмінне.
- **AC-07-01:** Given комплектний підтверджений OPEN типу ENROLLMENT_CERTIFICATE, When POST close із COMPLETED і certificate_number та issued_on, Then 200, CLOSED, резолюція з серверним resolved_at.
- **AC-07-03:** Given OPEN, When POST close із COMPLETED без result_details або REJECTED із причиною 9 символів, Then 422 і звернення не змінене.
- **AC-07-05:** Given CLOSED із резолюцією, When POST close із рівною резолюцією, Then 200 без зміни resolved_at; із іншою коректною резолюцією — 409 RESOLUTION_CONFLICT.

| D-06 | Як повторити закриття? | Повтор status=CLOSED без резолюції — 200 без змін. Якщо резолюція передана, вона має дорівнювати збереженій після нормалізації, інакше 409. POST close завжди має резолюцію. | Ідемпотентність не дозволяє переписувати результат. |
| D-09 | Як розмежувати помилки? | 422 — форма/значення; 404 — відсутній ресурс; 400 — порожня команда; 409 — конфлікт стану. Спочатку валідація форми (тип → нормалізація → межі, §6.1), потім пошук, потім перевірка команди й бізнес-умов. | Однаковий випадок має однаковий HTTP-код. |
| D-12 | Які часові межі має результат виконання? | issued_on: від дати created_at до дати resolved_at (UTC), майбутня дата заборонена. corrected_at: від created_at до resolved_at. Порушення — 422 з полем body.resolution.result_details.issued_on або corrected_at. При повторі закриття порівняння виконується зі збереженим resolved_at. | Результат не може датуватися до появи звернення або після його закриття. |

§6.1: JSON UTF-8; enum case-sensitive. Рядкові поля з позначкою trim у таблицях §6 нормалізуються видаленням крайніх Unicode-пробілів; довжина вимірюється кількістю Unicode-кодів після нормалізації. description зберігається без trim, довжина до 2000. Єдиний порядок обробки вхідних даних для POST, PATCH, зміни статусу, закриття та коментарів: (1) перевірка синтаксису JSON, дозволених полів і типу кожного значення, включно з null для non-null полів; (2) нормалізація — trim полів, позначених «trim» у таблицях §6, та приведення часу до UTC; enum-значення та description не нормалізуються; (3) перевірка довжини, enum, форматів і допустимих ID на нормалізованих значеннях; порушення етапів 1–3 — 422; (4) перевірка бізнес-правил (404, 400, 409), а також 422 для значень, які можна перевірити лише відносно збереженого стану: рівність current_value і proposed_value після merge та часові межі D-12. Наприклад, title зі 120 символів і двома крайніми пробілами після trim має 120 символів і приймається. Не допускається автоматичне приведення чисел/boolean до рядків або рядків/boolean до integer. Дати ISO 8601 YYYY-MM-DD; час UTC RFC3339 із Z. Синтаксично неправильний JSON — 422 із field=body. Невідомі поля на будь-якому рівні — 422.

§6.2 (фрагмент):
| title | string | User | POST | — | ні | trim; 3–120 | PATCH до CLOSED |
| assignee_id | integer | User | ні | null | так | строго 1 або 2; FK staff | PATCH до CLOSED |
| type_confirmed_at | datetime | System | якщо тип підтверджений | null | так | UTC; сервер встановлює після підтвердження | ні |

### 6.8 CertificateResult

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| certificate_number | string | User | COMPLETED довідка | — | ні | trim; 1–64 | ні |
| issued_on | date | User | COMPLETED довідка | — | ні | існуюча календарна дата ISO 8601; від дати created_at до дати resolved_at (UTC), не в майбутньому (D-12) | ні |


§6.11 (фрагмент): REJECTED дозволяє закрити неповне звернення; його completeness може залишитися false. COMPLETED допускається лише для підтвердженого комплектного типу. result_details для довідки має certificate_number та issued_on; для виправлення — target_field, previous_value, corrected_value, corrected_at. Невідповідний різновид result_details або інші реквізити виправлення — 409 RESULT_MISMATCH. Форма кожного різновиду перевіряється 422 до бізнес-порівняння. У REJECTED result_details відсутній/null; у COMPLETED rejection_reason відсутній/null. Одночасне непорожнє значення взаємовиключних полів — 422. Часові межі результату (D-12): issued_on — від дати created_at до дати resolved_at за UTC; corrected_at — від created_at до resolved_at; порушення — 422 з field=body.resolution.result_details.issued_on або corrected_at, статус і резолюція не змінюються.

## 8. Специфікація PATCH

Дозволені поля: student_id, full_name, title, description, urgency, assignee_id, request_type, type_confirmed_by, certificate_details, correction_details. Заборонені поля: id, status, created_at, type_confirmed_at, resolution, completeness, comments. Статус та результат змінюються окремою командою.

| Граничний випадок | Приклад | Результат |
| --- | --- | --- |
| Поле відсутнє | {"title":"Довідка"} | 200; title змінено, решта незмінна. |
| null для non-null | {"description":null} | 422; жодних змін. Також title, urgency, student_id, full_name та confirmation input не приймають null. |
| Зняття призначення | {"assignee_id":null} | 200; assignee_id=null, решта незмінна. |
| Порожнє тіло | {} або certificate_details={} | 400 EMPTY_PATCH для наявного незакритого звернення. Нуль байтів замість JSON — 422. |
| Невідоме/заборонене поле | {"status":"CLOSED"} або {"foo":1} | 422 VALIDATION_ERROR; жодних змін. |
| Змішані дані | {"title":"Нова назва","assignee_id":8} | 422; title і assignee_id не змінюються. |

Порядок виконання відповідає §6.1: перевірити синтаксис JSON, дозволені поля й типи значень; нормалізувати значення; перевірити межі, enum, формати та ID на нормалізованих значеннях (порушення — 422); знайти звернення або 404; для CLOSED повернути 409 REQUEST_CLOSED; перевірити непорожність команди або 400; розпочати транзакцію та перечитати стан, повторно перевірити CLOSED і всі залежні від стану умови; побудувати кандидат із копії та вже нормалізованих значень, виконати вкладений merge та очищення старого типу; перевірити сумісність типу/деталей, нерівність значень виправлення та інваріант IN_PROGRESS; записати всі зміни одним commit. При будь-якому порушенні rollback.

request_type та type_confirmed_by повинні бути передані разом; одне без іншого — 422. Це перевіряється при валідації форми. Повтор підтвердження того самого типу тим самим співробітником не змінює type_confirmed_at; інший підтверджувач того самого типу в OPEN встановлює новий час. У IN_PROGRESS повтор однакової пари допустимий без змін, інший тип або підтверджувач — 409 TYPE_LOCKED. student_id і full_name змінюються лише в OPEN як виправлення помилки введення; у IN_PROGRESS — 409 APPLICANT_LOCKED (D-11).

В IN_PROGRESS обов’язкові дані можна виправляти лише зі збереженням комплектності. Очищення об’єкта або обов’язкового поля — 409 REQUEST_INCOMPLETE. В OPEN очищення дозволене. Коментар із даними не замінює PATCH: співробітник переносить уточнення в структуровані поля вручну.


§9: Єдина форма помилки: {"error":{"code":"CODE","message":"Людинозрозуміле пояснення","details":[{"field":"body.title","reason":"Причина"}]}}. details може бути [] для 404; для валідації та браку реквізитів він непорожній. Поля мають префікс body, path, query або request для збереженого стану. Стек викликів та вхідні персональні значення не повертаються.

=== Контракт API (docs/api-contract.md) ===
## 4. Узгодженість двох способів закриття

PATCH status із status=CLOSED та повною resolution і POST close із повною resolution є двома входами одного use case. Нормативні повні схеми та конкретні тіла наведені вище. При повторі закриття порівнюються всі нормалізовані користувацькі поля резолюції; відсутні nullable поля нормалізуються до null; resolved_at у вхідних даних заборонений. Рівний повтор не змінює жодних значень або часу.


Маршрути: POST /requests (201), GET /requests/{id}, PATCH /requests/{id}, PATCH /requests/{id}/status (тіло {"status": ..., "resolution": ...}), POST /requests/{id}/close (тіло {"resolution": ...}), POST/GET /requests/{id}/comments. Помилки: {"error": {"code", "message", "details": [{"field", "reason"}]}}.

=== tests/conftest.py (повністю) ===
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

START = datetime(2026, 10, 10, 10, 0, 0, tzinfo=UTC)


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


@pytest.fixture
def db_path(tmp_path):
    return tmp_path / "test.sqlite3"


@pytest.fixture
def client(db_path, clock) -> TestClient:
    return TestClient(create_app(db_path, clock))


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

=== Пов’язані наявні тести T0 ===
# tests/test_requests.py
@pytest.mark.parametrize("length, expected", [(2, 422), (3, 201), (120, 201), (121, 422)])
def test_create_title_boundaries(client, length, expected):
    title = "Д" * length
    response = client.post("/requests", json={**MINIMAL, "title": f"  {title} "})
    assert response.status_code == expected
    if expected == 201:
        assert response.json()["title"] == title
    else:
        assert fields_of(response) == ["body.title"]

# tests/test_patch.py (helpers patch/get як у файлі)
def patch(client, request_id, body):
    return client.patch(f"/requests/{request_id}", json=body)

def get(client, request_id):
    return client.get(f"/requests/{request_id}").json()

@pytest.mark.parametrize(
    "body, field",
    [
        ({"title": "Нова назва", "urgency": "HIGH"}, "body.urgency"),
        ({"title": "Нова назва", "assignee_id": 8}, "body.assignee_id"),
    ],
)
def test_patch_atomic(client, body, field):
    request = create(client)
    response = patch(client, request["id"], body)
    assert response.status_code == 422
    assert fields_of(response) == [field]
    assert get(client, request["id"]) == request

@pytest.mark.parametrize("value", [3, True, "1", 0, 1.0])
def test_assign_invalid(client, value):
    request = create(client)
    patch(client, request["id"], {"assignee_id": 1})
    response = patch(client, request["id"], {"assignee_id": value})
    assert response.status_code == 422
    assert fields_of(response) == ["body.assignee_id"]
    assert get(client, request["id"])["assignee_id"] == 1

def test_confirmation_repeat(client):
    request = certificate_ready(client)
    same = confirm(client, request["id"], CERT, by=1)
    assert same["type_confirmed_at"] == request["type_confirmed_at"]
    other = confirm(client, request["id"], CERT, by=2)
    assert other["type_confirmed_by"] == 2
    assert other["type_confirmed_at"] > request["type_confirmed_at"]

# tests/test_status_close.py — допоміжні дані та функції
CERT_DONE = {
    "resolution_code": "COMPLETED",
    "result_details": {"certificate_number": "CERT-2026-001", "issued_on": "2026-10-10"},
    "resolved_by": 1,
}
REJECT = {
    "resolution_code": "REJECTED",
    "rejection_reason": "Заявлена послуга не надається.",
    "resolved_by": 2,
}


def corr_done(**override) -> dict:
    result = {
        "target_field": "full_name",
        "previous_value": "A",
        "corrected_value": "B",
        "corrected_at": "2026-10-10T10:00:00Z",
    }
    result.update(override)
    return {"resolution_code": "COMPLETED", "result_details": result, "resolved_by": 1}


def status(client, request_id, value, **extra):
    return client.patch(f"/requests/{request_id}/status", json={"status": value, **extra})


def close(client, request_id, resolution):
    return client.post(f"/requests/{request_id}/close", json={"resolution": resolution})


def closed_request(client) -> dict:
    request = certificate_ready(client)
    assert close(client, request["id"], CERT_DONE).status_code == 200
    return client.get(f"/requests/{request['id']}").json()



def test_close_idempotence(client):
    closed = closed_request(client)
    repeat = close(client, closed["id"], {**CERT_DONE, "rejection_reason": None})
    assert repeat.status_code == 200
    assert repeat.json()["resolution"]["resolved_at"] == closed["resolution"]["resolved_at"]
    other = {
        **CERT_DONE,
        "result_details": {"certificate_number": "CERT-2", "issued_on": "2026-10-10"},
    }
    for response in (
        close(client, closed["id"], other),
        status(client, closed["id"], "CLOSED", resolution=other),
    ):
        assert response.status_code == 409
        assert error_of(response)["code"] == "RESOLUTION_CONFLICT"
    assert client.get(f"/requests/{closed['id']}").json() == closed

@pytest.mark.parametrize(
    "resolution, field",
    [
        ({"resolution_code": "COMPLETED", "resolved_by": 1}, "body.resolution.result_details"),
        ({**REJECT, "rejection_reason": "123456789"}, "body.resolution.rejection_reason"),
        ({**REJECT, "rejection_reason": "  Коротко  "}, "body.resolution.rejection_reason"),
        (
            {**CERT_DONE, "rejection_reason": "Причина відмови тут"},
            "body.resolution.rejection_reason",
        ),
        ({**CERT_DONE, "resolved_by": 3}, "body.resolution.resolved_by"),
        ({**CERT_DONE, "resolved_at": "2026-10-10T10:00:00Z"}, "body.resolution.resolved_at"),
    ],
)
def test_resolution_invalid(client, resolution, field):
    request = certificate_ready(client)
    response = close(client, request["id"], resolution)
    assert response.status_code == 422
    assert field in fields_of(response)
    assert client.get(f"/requests/{request['id']}").json() == request

Відповідь: спершу повний код файлу tests/test_lr3_ai.py одним блоком, потім таблиця «тест → AC → очікування після GET», потім окремо можливі розбіжності з поведінкою сервісу.
