Застосуй Skill tracker-slice до зрізу F (рекомендація FR-08, POST /requests/{id}/triage).

Задача: напиши ОДИН новий файл tests/test_lr4_skill.py з тестом
test_triage_wrong_labels_valid_format для критерію AC-08-10 (docs/requirements.md, US-08).

Сценарій (методичка ЛР4 §4–5): звернення з назвою й описом заявки TRI-03 з data/triage-test.jsonl
(«Колір рамки кнопки відрізняється від макета. Кнопка та всі інші функції працюють.», еталон
frontend/low) і коментарем. provider=mock: MockLLM повертає правильно оформлений JSON із ХИБНИМИ
мітками account/high. Очікування: HTTP 200, source=mock, fallback_used=false, error_code=null,
needs_review=true, мітки account/high передано користувачу без змін, рівно один виклик провайдера;
повторні GET звернення й GET коментарів збігаються зі станом до виклику.

Обмеження: дозволено лише додати цей новий файл; не змінюй app/, docs/, наявні тести й conftest.py.
Використай наявні хелпери (tests/conftest.py, tests/test_lr4_triage.py), якщо вони підходять.
План підтверджую заздалегідь. Запусти перевірки з кроку 7 Skill.
