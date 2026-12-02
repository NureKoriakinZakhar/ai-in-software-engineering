Застосуй Skill tracker-slice v1 до зрізу C (статуси й закриття). Дефектна копія: CLOSED-звернення знову відкривається.

T10 (tests/test_status_close.py::test_closed_cannot_reopen) очікує для CLOSED на PATCH /requests/{id}/status {"status":"OPEN"} відповідь 409 INVALID_TRANSITION і статус CLOSED у повторному GET. Тест і його очікування зафіксовані до патча — їх не змінюй, як і інші тести.

Фактичний результат (python -m pytest -q --tb=short tests/test_status_close.py::test_closed_cannot_reopen):
```
tests/test_status_close.py:115: in test_closed_cannot_reopen
    response = status(client, closed["id"], "OPEN")
               ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
tests/test_status_close.py:36: in status
    return client.patch(f"/requests/{request_id}/status", json={"status": value, **extra})
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    return self.request(
tests/conftest.py:125: in request
    check_response(response)
tests/contract.py:93: in check_response
    assert not problems, (
           ^^^^^^^^^^^^
E   AssertionError: PATCH /requests/1/status → 200 не відповідає схемі Request: ["resolution: {'resolution_code': 'COMPLETED', 'result_details': {'certificate_number': 'CERT-2026-001', 'issued_on': '2026-10-10'}, 'rejection_reason': None, 'resolved_by': 1, 'resolved_at': '2026-10-10T10:00:02Z'} is not of type 'null'"]
FAILED tests/test_status_close.py::test_closed_cannot_reopen - AssertionError
```
Контрольний запит: PATCH status OPEN → 200, GET → status=OPEN, resolution непорожня.

Моя гіпотеза: у RequestService.change_status (app/service.py) з'явилася гілка, що обробляє пару CLOSED → OPEN до загальної гілки INVALID_TRANSITION і записує status=OPEN; CLOSED → IN_PROGRESS досі дає 409, тож зламана одна пара.

Зістав причину з контрактом (docs/requirements.md §7, docs/api-contract.md §3 «CLOSED → OPEN») і запропонуй мінімальну зміну лише в реалізації файлів зрізу C. План підтверджую заздалегідь. Запусти перевірки з кроку 7 Skill і наведи фактичний підсумок.
