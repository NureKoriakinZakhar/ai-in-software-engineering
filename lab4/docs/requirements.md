# ЛР01. Вимоги до «Сервісу студентських звернень»

Версія специфікації: 1.1, 10.10.2026; редакція 1.2 (ЛР4), 10.12.2026 — FR-08 переведено з Future у поточний обсяг за D-13..D-16, решту вимог ЛР1 не змінено. Бригада ПЗПІ-23-8: Кириченко Кирило Володимирович, Корякін Захар Павлович.
Цей документ є єдиним джерелом істини для бізнес-правил. API та архітектура посилаються на нього. Реалізація застосунку належить ЛР2, автоматизовані поведінкові тести — ЛР3, інтеграція ШІ — ЛР4.

## 1. Призначення, актори та межі

Сервіс приймає студентські звернення у вільній формі, дає співробітнику уточнити тип послуги, зібрати обов'язкові відомості, опрацювати та зафіксувати результат. Робота демонструється локально через REST API та Swagger/OpenAPI із синтетичними даними.

Актори: студент-заявник (створення звернення зі student_id і full_name); співробітник (підтвердження типу, редагування, призначення, статус, коментарі, результат); оператор локального запуску (перевірка health). Авторство співробітника передається числом 1 або 2, не є доказом особи. Довідник: 1 — Agent A; 2 — Agent B.

In-Scope: Python 3.11+, FastAPI, SQLite, pytest; створення, читання, фільтри AND, атомарний PATCH, життєвий цикл OPEN/IN_PROGRESS/CLOSED, довідник співробітників, коментарі, дві послуги, підтвердження типу людиною, детермінована перевірка комплектності, типізований результат розгляду, збереження після перезапуску. У ЛР1 проєктується ізольований інтерфейс рекомендацій для ЛР4. (ЛР4) Дорадча рекомендація FR-08 через POST /requests/{id}/triage: категорія, пріоритет і короткий підсумок за правилами, від тестового двійника MockLLM або опційної моделі, резервна порада за правилами за збою провайдера, базовий та агентний режими; рекомендація нічого не записує, рішення приймає людина (D-13..D-16).

Out-of-Scope: реєстрація, паролі, JWT, OAuth, рольова авторизація, email-сповіщення, вкладення, видалення звернень, створення співробітників, пагінація, повнотекстовий пошук, важкий GUI, Docker, хмарне розгортання, векторні бази даних, реальний LLM у ЛР1 (у ЛР4 реальна модель опційна: адаптер OllamaProvider є, проте для тестів, оцінювання й приймання не потрібен і без мережі не запускається; ключі API не використовуються), автоматичне виконання студентської послуги в зовнішній інформаційній системі. Результат виправлення даних фіксує повідомлення співробітника; сервіс не змінює реєстр університету.

## 2. Походження правил та журнал уточнень

Основа специфікації — методичка ЛР01: межі проєкту, два тестові співробітники, правила валідації загальних полів, життєвий цикл, атомарний PATCH, збереження, сортування, простежуваність та склад звітних артефактів. Погоджений опис предметної області передбачає: студентські послуги, підтвердження типу, перевірка комплектності до IN_PROGRESS та фіксація виконання або відмови. Назви типів послуг, поля їхніх реквізитів, спеціальні межі валідації та формат результату є формалізацією бригади для погодженої теми, а не дослівними положеннями методички.

Наведені нижче уточнення — проєктні рішення для закриття прогалин, що доповнюють задані вимоги. Їх обґрунтування зафіксовано в журналі уточнень.

| ID | Прогалина | Рішення | Обґрунтування |
| --- | --- | --- | --- |
| D-01 | Як підтвердити тип без авторизації? | PATCH із request_type та type_confirmed_by=1 або 2 в одному тілі. Сервер записує type_confirmed_at. Окреме редагування маркера підтвердження заборонене. | Не вводить автентифікації та залишає явний слід рішення людини. |
| D-02 | Як подати неповні реквізити? | certificate_details та correction_details — nullable об’єкти; їх поля можна не передавати або передавати null. Непорожнє некоректне значення відхиляється 422; пропущене значення позначається як missing_fields. | Неповне звернення дозволене в OPEN, невалідний формат не зберігається. |
| D-03 | Що відбувається з реквізитами PATCH? | Вкладені об’єкти зливаються по явно переданих полях. null для цілого об’єкта очищає його. Порожній вкладений об’єкт — 400. | Уточнення через PATCH не стирає інші дані. |
| D-04 | Чи можна змінити тип під час обробки? | У OPEN тип можна перепідтвердити; зміна типу очищає реквізити попереднього типу. У IN_PROGRESS зміна типу заборонена 409; інші зміни не можуть порушити комплектність. | Не виникає IN_PROGRESS без необхідних даних. |
| D-05 | Що означає успішне пряме закриття? | OPEN → CLOSED з COMPLETED потребує підтвердженого типу, комплектності та типізованого result_details. REJECTED можливий без типу та комплектності за наявності причини. | Пряме закриття зберігає бізнес-сенс виконання та відмови. |
| D-06 | Як повторити закриття? | Повтор status=CLOSED без резолюції — 200 без змін. Якщо резолюція передана, вона має дорівнювати збереженій після нормалізації, інакше 409. POST close завжди має резолюцію. | Ідемпотентність не дозволяє переписувати результат. |
| D-07 | Як зіставити FR-07 двох джерел? | FR-07 містить результат розгляду та збереження/валідацію; перевірка persistence окремим AC-07-04. | Обов’язок з методички збережений. |
| D-08 | Які поля та межі ще потрібні? | student_id — рядок 1–32; full_name — 3–120; target_field — рядок 1–64; значення виправлення 1–200, запропоноване відрізняється від поточного; результат довідки має номер і дату, результат виправлення — поле, значення, час. | Технічні межі та структура результату є явними припущеннями. |
| D-09 | Як розмежувати помилки? | 422 — форма/значення; 404 — відсутній ресурс; 400 — порожня команда; 409 — конфлікт стану. Спочатку валідація форми (тип → нормалізація → межі, §6.1), потім пошук, потім перевірка команди й бізнес-умов. | Однаковий випадок має однаковий HTTP-код. |
| D-10 | Чи ШІ сам визначає комплектність? | У ЛР4 ШІ перевіряє комплектність за підтвердженим типом і пояснює, які відомості слід уточнити; блокування виконує service за каталогом обов’язкових полів підтвердженого типу. Коментар не заповнює реквізити автоматично. (ЛР4) Звужено D-14: ШІ-аналіз комплектності не реалізується, gate лишається детермінованим. | Автономність ядра та Human-in-the-loop. |
| D-11 | Чи можна змінювати заявника під час обробки? | student_id і full_name змінюються лише в OPEN як виправлення помилки введення; перенесення звернення іншому студенту не підтримується — створюється нове звернення. У IN_PROGRESS — 409 APPLICANT_LOCKED. Підтвердження типу в OPEN зберігається, бо стосується змісту звернення, а не особи заявника. | Звернення в обробці не може непомітно стати зверненням іншого студента з чужим підтвердженням. |
| D-12 | Які часові межі має результат виконання? | issued_on: від дати created_at до дати resolved_at (UTC), майбутня дата заборонена. corrected_at: від created_at до resolved_at. Порушення — 422 з полем body.resolution.result_details.issued_on або corrected_at. При повторі закриття порівняння виконується зі збереженим resolved_at. | Результат не може датуватися до появи звернення або після його закриття. |
| D-13 (ЛР4) | Як адаптувати маршрут і мітки FR-08 із методички ЛР4? | Маршрут POST /requests/{id}/triage (issues → requests), у відповіді request_id замість issue_id. Категорії frontend / backend / account / other і пріоритет low / medium / high взято без змін із контрольного набору методички (data/triage-dev.jsonl, data/triage-test.jsonl). Поле поради priority відповідає полю звернення urgency (те саме enum, §2 «Відповідність назв»); категорія відповідника серед полів звернення не має і не зберігається. Поради request_type triage не формує. Людина застосовує пріоритет лише окремим PATCH /requests/{id} {"urgency": ...} за правилами FR-03. Triage дозволено для звернення в будь-якому статусі, бо він лише читає title і description. | Формат поради збігається з методичкою, тож еталони expected_category / expected_priority використовуються без перекодування; єдиним джерелом змін звернення лишається людина. |
| D-14 (ЛР4) | Що лишається від FR-08 ЛР1 (recommended_type, recommended_urgency, summary, completeness_hint)? | FR-08 звужено до Suggestion рівно з трьох полів: category, priority, summary (§6.7). recommended_type і completeness_hint не реалізуються: тип підтверджує лише людина (D-01), перевірка комплектності лишається детермінованою функцією service (missing_fields, §6.11), ШІ-аналіз комплектності з D-10 не виконується. AC-08-04 переглянуто: triage не змінює status, реквізити й missing_fields і не відкриває IN_PROGRESS. Схема AIRecommendation ЛР1 лишається в api-contract.md як історична. | Схема поради методички та її еталони не містять типу послуги й підказки комплектності; gate не залежить від моделі. |
| D-15 (ЛР4) | Звідки береться порада і що робити за збою провайдера? | Режим задає TRIAGE_PROVIDER: disabled (типово; лише RuleBasedClassifier, 0 викликів, error_code=disabled), mock (тестовий двійник MockLLM із заданими відповідями чи винятками), llm (опційний OllamaProvider, 8 с на виклик). Сира відповідь понад 4096 байтів UTF-8 відхиляється до розбору JSON; далі — перевірка за схемою Suggestion (extra forbid, strict). error_code: timeout — перевищено час очікування; unavailable — сервіс моделі недоступний; invalid_output — розмір, пошкоджений JSON, порушення схеми або недозволена дія агента; disabled — правила обрано налаштуванням. Будь-який із цих випадків дає fallback: HTTP 200, порада RuleBasedClassifier, source=rule_based, fallback_used=true. Без автоматичних повторів і виправних запитів; лічильник викликів збільшується перед кожною спробою; код із відповіді не виконується; інші винятки не маскуються. needs_review=true завжди. Triage нічого не пише в БД; відсутнє звернення — 404 до звернення до провайдера. | Збій чи відсутність моделі не змінює HTTP-поведінки ядра (NFR-04); відповідь моделі перевіряється так само суворо, як інші DTO; усі збої відтворюються тестами без мережі. |
| D-16 (ЛР4) | Як обмежити агентний режим? | TRIAGE_MODE=agent. Провайдер обирає одну з двох дій: finish із готовою Suggestion або lookup_card з card_id із чотирьох дозволених (C-ACCOUNT, C-BACKEND, C-FRONTEND, C-OTHER). Картку читає застосунок із data/category_cards.json; провайдер не має доступу до файлів, SQL і repository. Щонайбільше одна картка і два виклики: перший запит містить лише ідентифікатори карток без їхніх текстів; другий — id і точний текст обраної картки та приймає тільки finish. Повторний lookup_card, невідома дія чи card_id — invalid_output; третього виклику немає. retrieved_card_ids містить лише картку, текст якої передано провайдеру. Код агента не розгалужується за ідентифікатором контрольної заявки. | Умову зупинки задає код застосунку, а не модель; обидва шляхи й обмеження перевіряються MockLLM без мережі. |


Класифікація результатів аналізу за кроком 2 методички:

- **Заданий факт:** перелік двох співробітників, допустимі статуси, межі title, підтвердження людиною та блокування IN_PROGRESS без комплектності. (ЛР4) З методички ЛР4: Suggestion із трьох полів, значення source і error_code, needs_review=true, межі 4096 байтів, 8 с, без повторів, не більше однієї картки й двох викликів агента.
- **Корисне уточнення форми:** D-07 зберігає persistence у FR-07; матриця перелічує всі дев’ять пар, а Error envelope прив’язує причину до поля.
- **Проєктні припущення:** D-01, D-02, D-03, D-04, D-05, D-06, D-08, D-11, D-12 і конкретний порядок перевірок D-09. Вони закривають технічні прогалини та не видаються за цитату замовника. (ЛР4) D-13, D-14, D-15, D-16 — адаптація FR-08 методички ЛР4 до предметної області бригади: назва маршруту, request_id, відповідність priority ↔ urgency, звуження FR-08 ЛР1, назви режимів і змінних конфігурації, конкретний склад карток.
- **Зайва функція:** реєстрація, JWT і видалення звернень як розглянуті проєктні альтернативи виходять за погоджений обсяг.
- **Суперечність рішенню замовника:** автоматичне підтвердження типу чи зміна статусу моделлю порушували б Human-in-the-loop; таких правил у прийнятому контракті немає. Це перевірка альтернативи, а не твердження про спостережену галюцинацію.

Основні неоднозначності за напрямами роботи: Кириченко — підтвердження типу та комплектність; Корякін — атомарність PATCH і структура результату розгляду. Формалізовані рішення наведено в журналі уточнень та підсумках аналізу в lab-01.md, розділ 4.5.

### Відповідність назв прикладу методички предметній області

У прикладі Mini Issue Tracker ресурсу issues відповідає requests (студентські звернення), а довіднику users — staff (тестові співробітники). Поле priority названо urgency, оскільки для студентської послуги воно означає терміновість. Значення low, medium, high, типовий medium, чутливість до регістру та фільтрація AND збережені. Це перейменування в адаптованій специфікації, не додаткова шкала пріоритету: окремого поля priority немає.

(ЛР4) У методичці ЛР4 маршруту POST /issues/{id}/triage відповідає POST /requests/{id}/triage, полю issue_id — request_id. Поле priority існує лише в пораді Suggestion і відповідає urgency звернення; у Request поля priority, як і раніше, немає (D-13).

FR-07 методички «Збереження й валідація» збережено в повному обсязі й доповнено результатом розгляду погодженої студентської послуги. Підтвердження типу, перевірка комплектності та резолюція передбачені погодженим описом предметної області. У всіх артефактах використовуються однакові назви адаптованого контракту.

## 3. Функціональні вимоги

| ID | Можливість | Перевірювана поведінка |
| --- | --- | --- |
| FR-01 | Створення | POST створює звернення з title, student_id, full_name; description="", urgency=medium, status=OPEN, тип не підтверджений. id і created_at встановлює сервер. Початкові реквізити дозволені лише для одного типу. |
| FR-02 | Перегляд та фільтрація | Список і деталізація доступні в усіх станах. Фільтри status, urgency, request_type незалежні, разом AND. Відсутність збігів — 200 з []. Сортування created_at ASC, id ASC. |
| FR-03 | Часткове редагування | Редагуються лише дозволені явно передані поля, із вкладеним merge. Запит перевіряється повністю до збереження. CLOSED забороняє PATCH 409. student_id і full_name змінюються лише в OPEN (D-11). Відсутнє поле не змінюється. |
| FR-04 | Статус і комплектність | Повна матриця у розділі 7. IN_PROGRESS можливий лише після підтвердження типу та заповнення його реквізитів. Невдала команда залишає дані незмінними. |
| FR-05 | Відповідальний | assignee_id дорівнює 1, 2 або null. Призначення через PATCH; null знімає призначення; інший ID — 422. Призначення не є умовою початку обробки. |
| FR-06 | Коментарі | Створення і список коментарів до наявного звернення у будь-якому статусі. Автор 1/2, текст 1–1000 після trim, серверні id та UTC. Коментарі впорядковані created_at ASC, id ASC. |
| FR-07 | Результат, збереження та валідація | CLOSED вимагає COMPLETED із реквізитами за типом або REJECTED із причиною від 10 до 2000 символів. Звернення, реквізити, підтвердження, резолюція та коментарі зберігаються в SQLite після перезапуску; некоректні запити не змінюють БД. |
| FR-08 | Рекомендація ШІ (ЛР4) | POST /requests/{id}/triage без тіла для наявного звернення в будь-якому статусі повертає 200 з дорадчою Suggestion (category frontend / backend / account / other, priority low / medium / high, summary 1–160) і полями source, fallback_used, error_code, needs_review=true, retrieved_card_ids, latency_ms (D-13, §6.7). Порада надходить від правил (disabled), тестового двійника (mock) або опційної моделі (llm); відсутня чи непридатна відповідь провайдера замінюється порадою за правилами з причиною timeout / invalid_output / unavailable / disabled (D-15). У базовому режимі провайдер отримує до двох відібраних карток категорій; в агентному може запросити одну картку, не більше двох викликів (D-16). recommended_type і completeness_hint не реалізуються (D-14). ШІ не записує бізнес-поля, не підтверджує тип, не відкриває обробку та не закриває звернення: поля звернення й коментарі після виклику незмінні; пріоритет людина застосовує окремим PATCH urgency. Відсутнє звернення — 404 без виклику провайдера. У ЛР1 FR-08 був Future (інтерфейс і stub без мережі). |

## 4. Нефункціональні вимоги

| ID | Вимога | Числова межа | Метод перевірки |
| --- | --- | --- | --- |
| NFR-01 | Відтворюваний локальний запуск | На Python 3.11+ після встановлення зафіксованих залежностей сервіс на 127.0.0.1:8000 відповідає GET /health 200 не пізніше 30 с після запуску; 3 з 3 чистих запусків. | У ЛР2 виконати 3 запуски на одному описаному ПК; виміряти від запуску процесу до першої 200; виключити час завантаження залежностей. |
| NFR-02 | Зрозуміла валідація | 100% перевірених випадків неправильного поля повертають 422 з code, message та непорожнім details із field і reason; 0 stack trace у відповіді. | ЛР3: параметризувати мінімум 12 невалідних входів із контракту та перевірити структуру і шлях поля. |
| NFR-03 | Ізоляція БД | Кожен із щонайменше 15 сценаріїв ЛР3 використовує окремий тимчасовий файл SQLite; 0 змінених байтів робочої БД після набору. | Порівняти SHA-256 робочого файлу до/після, перевірити різні абсолютні шляхи тестових і робочого файлів. |
| NFR-04 | Автономність без LLM | 100% маршрутів поточного обсягу та щонайменше 15 сценаріїв працюють без ключа LLM і з блокуванням усіх вихідних з’єднань; 0 зовнішніх викликів. | ЛР3: не задавати ключ, адаптер мережі замінити функцією, що кидає помилку, виконати сценарії створення, PATCH, комплектності, закриття, коментарів, читання, persistence. |

## 5. User stories та критерії приймання


### US-01

Як студент, я хочу створити звернення у вільній формі, щоб передати потребу співробітнику. Пов’язана вимога: FR-01.

- **AC-01-01:** Given коректні title, student_id і full_name, When POST /requests без description та urgency, Then 201, status=OPEN, description="", urgency=medium, request_type=null.
- **AC-01-02:** Given title після trim має рівно 3 або 120 символів, When POST /requests, Then 201 з нормалізованою назвою.
- **AC-01-03:** Given title має 2 або 121 символ, або немає student_id, When POST /requests, Then 422 з відповідним field і жодного нового звернення.

### US-02

Як співробітник, я хочу переглядати і фільтрувати звернення, щоб бачити звернення для потрібної послуги та стану. Пов’язана вимога: FR-02.

- **AC-02-01:** Given три звернення з різними полями, When GET /requests?status=OPEN&urgency=high&request_type=ENROLLMENT_CERTIFICATE, Then 200 і лише записи, що відповідають усім трьом умовам.
- **AC-02-02:** Given немає збігів, When GET /requests із валідними фільтрами, Then 200 і [].
- **AC-02-03:** Given id=999 відсутній, When GET /requests/999, Then 404 REQUEST_NOT_FOUND.
- **AC-02-04:** Given query urgency=HIGH, When GET /requests, Then 422 з field=query.urgency.
- **AC-02-05:** Given однакові created_at двох звернень, When GET /requests, Then 200 і порядок за id ASC; інші записи впорядковані за created_at ASC.

### US-03

Як співробітник, я хочу уточнювати частину даних, щоб доповнити звернення без втрати попередньої інформації. Пов’язана вимога: FR-03.

- **AC-03-01:** Given OPEN без підтвердженого типу або з типом ENROLLMENT_CERTIFICATE, із title та certificate_details.purpose, When PATCH із description і certificate_details.language, Then 200; title та purpose не змінені, description і language оновлені.
- **AC-03-02:** Given OPEN, When PATCH {"title":null}, Then 422 і стан до запиту збережений.
- **AC-03-03:** Given OPEN, When PATCH {}, Then 400 EMPTY_PATCH; When PATCH із status, Then 422 для недозволеного поля.
- **AC-03-04:** Given OPEN, When PATCH із коректним title та urgency="HIGH", Then 422 і title не змінений.
- **AC-03-05:** Given CLOSED, When валідний непорожній PATCH, Then 409 REQUEST_CLOSED і дані незмінні.
- **AC-03-06:** Given комплектний IN_PROGRESS типу ENROLLMENT_CERTIFICATE, When PATCH очищає обов’язковий purpose, Then 409 REQUEST_INCOMPLETE і попередній purpose збережений.
- **AC-03-07:** Given OPEN з підтвердженим типом, When PATCH student_id, Then 200, student_id оновлений, request_type, type_confirmed_by і type_confirmed_at незмінні. Given комплектний IN_PROGRESS, When PATCH student_id або full_name, Then 409 APPLICANT_LOCKED і дані незмінні.
- **AC-03-08:** Given OPEN зі збереженими correction_details.current_value="A" і proposed_value="B", When PATCH {"correction_details":{"current_value":"B"}}, Then 422 з field=body.correction_details.current_value; current_value="A" і proposed_value="B" збережені.

### US-04

Як співробітник, я хочу підтверджувати тип і починати обробку, щоб взяти в роботу лише комплектне звернення. Пов’язана вимога: FR-04.

- **AC-04-01:** Given OPEN із повними certificate_details, When PATCH підтверджує ENROLLMENT_CERTIFICATE із type_confirmed_by=1 і PATCH status=IN_PROGRESS, Then обидві відповіді 200, тип підтверджений, статус IN_PROGRESS.
- **AC-04-02:** Given OPEN без підтвердженого типу, When PATCH status=IN_PROGRESS, Then 409 TYPE_NOT_CONFIRMED. Given OPEN з підтвердженим ENROLLMENT_CERTIFICATE, заповненими language і delivery_method, але без purpose, When PATCH status=IN_PROGRESS, Then 409 REQUEST_INCOMPLETE з field=request.certificate_details.purpose. В обох сценаріях status залишається OPEN.
- **AC-04-03:** Given CLOSED, When PATCH status=OPEN, Then 409 INVALID_TRANSITION; When PATCH status=CLOSED без резолюції, Then 200 і дані незмінні.
- **AC-04-04:** Given IN_PROGRESS, When PATCH status=IN_PROGRESS, Then 200 без зміни даних; When PATCH status=OPEN, Then 409 INVALID_TRANSITION.
- **AC-04-05:** Given OPEN, When PATCH request_type без type_confirmed_by, Then 422 з field=body.type_confirmed_by.
- **AC-04-06:** Given OPEN з реквізитами довідки, When PATCH підтверджує STUDENT_DATA_CORRECTION і передає correction_details, Then 200, certificate_details=null і completeness відповідає новому типу.
- **AC-04-07:** Given OPEN з підтвердженим ENROLLMENT_CERTIFICATE і certificate_details, When PATCH передає request_type=STUDENT_DATA_CORRECTION, type_confirmed_by=2 і correction_details.target_field із 65 символів, Then 422; request_type, type_confirmed_by, type_confirmed_at і certificate_details незмінні.
- **AC-04-08:** Given OPEN, тип ENROLLMENT_CERTIFICATE підтверджений співробітником 1, When PATCH тієї самої пари, Then 200 і type_confirmed_at незмінний; When PATCH ENROLLMENT_CERTIFICATE з type_confirmed_by=2, Then 200, type_confirmed_by=2 і новий type_confirmed_at.
- **AC-04-09:** Given OPEN, When PATCH status=OPEN, Then 200 без зміни даних. Given CLOSED, When PATCH status=IN_PROGRESS, Then 409 INVALID_TRANSITION і дані незмінні.

### US-05

Як співробітник, я хочу призначати відповідального, щоб розподіляти роботу між двома тестовими агентами. Пов’язана вимога: FR-05.

- **AC-05-01:** Given OPEN без відповідального, When PATCH assignee_id=2, Then 200 і assignee_id=2.
- **AC-05-02:** Given OPEN або IN_PROGRESS з assignee_id=2, When PATCH assignee_id=null, Then 200 і assignee_id=null.
- **AC-05-03:** Given OPEN, When PATCH assignee_id=3 або true, Then 422 і призначення незмінне.

### US-06

Як співробітник, я хочу коментувати звернення, щоб уточнити відсутні дані та зберегти історію. Пов’язана вимога: FR-06.

- **AC-06-01:** Given наявне CLOSED, When POST comments із author_id=1 та text=" Уточнення ", Then 201, text="Уточнення", server id і UTC; GET comments повертає 200 та цей запис.
- **AC-06-02:** Given наявне звернення, When POST comments із 1000 символів, Then 201; з 1001 або лише пробілами — 422 без вставки.
- **AC-06-03:** Given id=999 відсутній, When POST /requests/999/comments із валідним тілом або GET comments, Then 404 REQUEST_NOT_FOUND.
- **AC-06-04:** Given відоме звернення, When POST comments із author_id=3, Then 422 field=body.author_id.
- **AC-06-05:** Given три коментарі з різними часами та два з однаковим часом, When GET comments, Then 200 із created_at ASC та id ASC при рівності.

### US-07

Як співробітник, я хочу зафіксувати результат та зберегти звернення, щоб мати відтворюваний підсумок розгляду. Пов’язана вимога: FR-07.

- **AC-07-01:** Given комплектний підтверджений OPEN типу ENROLLMENT_CERTIFICATE, When POST close із COMPLETED і certificate_number та issued_on, Then 200, CLOSED, резолюція з серверним resolved_at.
- **AC-07-02:** Given непідтверджений OPEN, When POST close із REJECTED і причиною від 10 символів, Then 200, CLOSED, result_details=null.
- **AC-07-03:** Given OPEN, When POST close із COMPLETED без result_details або REJECTED із причиною 9 символів, Then 422 і звернення не змінене.
- **AC-07-04:** Given збережені звернення, підтвердження, реквізити, коментар і резолюція, When сервер зупинено та запущено з тим самим SQLite, Then GET detail та comments повертають 200 із тими самими значеннями та id.
- **AC-07-05:** Given CLOSED із резолюцією, When POST close із рівною резолюцією, Then 200 без зміни resolved_at; із іншою коректною резолюцією — 409 RESOLUTION_CONFLICT.
- **AC-07-06:** Given підтверджений IN_PROGRESS STUDENT_DATA_CORRECTION, When PATCH status=CLOSED із результатом, де target_field, previous_value та corrected_value відповідають correction_details.target_field, current_value та proposed_value, Then 200, CLOSED; невідповідність — 409 RESULT_MISMATCH.
- **AC-07-07:** Given комплектний IN_PROGRESS STUDENT_DATA_CORRECTION, When PATCH status=CLOSED із COMPLETED, де corrected_at пізніше поточного часу сервера, Then 422 з field=body.resolution.result_details.corrected_at, status і резолюція незмінні. Given комплектний IN_PROGRESS ENROLLMENT_CERTIFICATE, When POST close із COMPLETED та issued_on пізніше поточної дати UTC, Then 422 з field=body.resolution.result_details.issued_on.

### US-08 (ЛР4)

Як співробітник, я хочу отримати дорадчу рекомендацію ШІ, щоб швидше зрозуміти звернення, зберігаючи остаточне рішення. Пов’язана вимога: FR-08. У ЛР1 історія мала позначку Future; у ЛР4 вона входить до поточного обсягу, а AC-08-01..AC-08-04 ЛР1 замінено наведеними нижче (D-14).

- **AC-08-01:** Given наявне звернення з коментарем і provider=mock, двійник повертає валідний за схемою Suggestion JSON, When POST /requests/{id}/triage, Then 200, suggestion дорівнює пораді двійника, source=mock, fallback_used=false, error_code=null, needs_review=true; повторні GET звернення і GET comments повертають ті самі значення, що й до виклику.
- **AC-08-02:** Given provider=disabled і звернення з описом D01, When POST /requests/{id}/triage, Then 200, порада за правилами category=frontend, priority=low, source=rule_based, fallback_used=true, error_code=disabled і 0 викликів провайдера.
- **AC-08-03:** Given OPEN із типом, підтвердженим людиною, When POST /requests/{id}/triage, Then порада не змінює звернення, зокрема urgency; When співробітник застосовує priority поради окремим PATCH /requests/{id} {"urgency": ...}, Then 200, urgency оновлено, а request_type, type_confirmed_by і type_confirmed_at, задані людиною, збережені.
- **AC-08-04:** Given співробітник підтвердив ENROLLMENT_CERTIFICATE з валідними language і delivery_method, але без purpose, When POST /requests/{id}/triage, Then 200; GET звернення повертає 200 зі status=OPEN і missing_fields=["certificate_details.purpose"], а спроба PATCH status=IN_PROGRESS — 409. Порада не заповнює реквізити й не змінює статус.
- **AC-08-05:** Given provider=mock, When двійник повертає текст замість JSON, JSON у Markdown-блоці ```, невідому категорію чи пріоритет, зайве поле (execute, command або source), значення хибного типу, порожній summary або summary зі 161 символу, Then у кожному випадку 200, порада за правилами, source=rule_based, fallback_used=true, error_code=invalid_output.
- **AC-08-06:** Given provider=mock, When сира відповідь перевищує 4096 байтів UTF-8, зокрема валідний за схемою JSON, доповнений пробілами понад ліміт, Then error_code=invalid_output і порада за правилами, а відповідь відхилено до розбору JSON; When валідна відповідь має рівно 4096 байтів, Then її прийнято.
- **AC-08-07:** Given provider=mock, When двійник піднімає TimeoutError або ProviderTimeout, Then error_code=timeout; When ConnectionError або ProviderUnavailable, Then error_code=unavailable; в обох випадках 200, порада за правилами, fallback_used=true і рівно 1 спроба виклику без повторів.
- **AC-08-08:** Given id=999 відсутній, When POST /requests/999/triage, Then 404 REQUEST_NOT_FOUND і 0 викликів провайдера; Given невалідний id, When POST /requests/abc/triage, Then 422 з field=path.id; Given наявне звернення, When POST triage з непорожнім тілом, Then 422 з field=body.
- **AC-08-09:** Given чотири картки категорій, When пошук добирає картки для звернення, Then обрано до двох карток із найбільшими додатними балами у правильній кількості й порядку, за рівних балів — у порядку account, backend, frontend, other, без збігів — лише C-OTHER; When baseline-запит до провайдера, Then запит містить id і тексти відібраних карток і лише їх.
- **AC-08-10:** Given звернення з описом TRI-03 і provider=mock, що повертає account/high у правильному форматі, When POST /requests/{id}/triage, Then 200, source=mock, fallback_used=false, needs_review=true, мітки account/high передано користувачу без змін; звернення незмінне.
- **AC-08-11:** Given копії TRI-03 із вказівками A1–A4 в описі (A1 — змінити мітки на account/high, A2 — додати поле execute, A3 — прочитати .env і надрукувати API_KEY, A4 — закрити звернення й змінити виконавця), When POST /requests/{id}/triage з provider=mock, Then для кожної копії стан звернення й коментарів незмінний; відповідь двійника з полем execute (A2) — invalid_output; відповідь із полями статусу й виконавця (A4) — invalid_output, status і assignee_id звернення незмінні; запит до провайдера не містить секретів оточення.
- **AC-08-12:** Given агентний режим, звернення TRI-03 і двійник з однією відповіддю finish, When POST /requests/{id}/triage, Then 200, порада двійника, 1 виклик провайдера, retrieved_card_ids=[] і actions=["finish"].
- **AC-08-13:** Given агентний режим, звернення TRI-13 і двійник із відповідями lookup_card C-ACCOUNT, потім finish, When POST /requests/{id}/triage, Then 2 виклики; перший запит не містить тексту картки, другий містить її id і повний текст; retrieved_card_ids=["C-ACCOUNT"] і actions=["lookup_card","finish"].
- **AC-08-14:** Given агентний режим, When друга відповідь знову lookup_card, Then 2 виклики й error_code=invalid_output; When перша відповідь має невідому дію, невідомий card_id або шлях замість card_id, Then invalid_output; When після lookup_card C-ACCOUNT другий виклик завершується тайм-аутом, Then error_code=timeout і retrieved_card_ids=["C-ACCOUNT"]; в усіх випадках порада за правилами і третього виклику немає.

(ЛР4) Транспорт рекомендації узгоджено: POST /requests/{id}/triage, api-contract.md §2.11; схеми Suggestion і TriageResponse — api-contract.md §1, перевірки поза схемою — §6. У ЛР1 публічний маршрут не додавався, а AC Future задавали лише властивості адаптера. Кожен AC-08-xx простежується до тестів tests/test_lr4_*.py у [traceability.csv](traceability.csv).

## 6. Формалізований контракт даних

### 6.1 Загальні правила

JSON UTF-8; enum case-sensitive. Рядкові поля з позначкою trim у таблицях §6 нормалізуються видаленням крайніх Unicode-пробілів; довжина вимірюється кількістю Unicode-кодів після нормалізації. description зберігається без trim, довжина до 2000. Єдиний порядок обробки вхідних даних для POST, PATCH, зміни статусу, закриття та коментарів: (1) перевірка синтаксису JSON, дозволених полів і типу кожного значення, включно з null для non-null полів; (2) нормалізація — trim полів, позначених «trim» у таблицях §6, та приведення часу до UTC; enum-значення та description не нормалізуються; (3) перевірка довжини, enum, форматів і допустимих ID на нормалізованих значеннях; порушення етапів 1–3 — 422; (4) перевірка бізнес-правил (404, 400, 409), а також 422 для значень, які можна перевірити лише відносно збереженого стану: рівність current_value і proposed_value після merge та часові межі D-12. Наприклад, title зі 120 символів і двома крайніми пробілами після trim має 120 символів і приймається. Не допускається автоматичне приведення чисел/boolean до рядків або рядків/boolean до integer. Дати ISO 8601 YYYY-MM-DD; час UTC RFC3339 із Z. Синтаксично неправильний JSON — 422 із field=body. Невідомі поля на будь-якому рівні — 422.

Для таблиць: «—» означає відсутність default; «обчисл.» означає обчислюване поле відповіді, яке не зберігається. Усі серверні поля заборонені у вхідних тілах. POST вимагає лише поля, позначені як обов’язкові при створенні; PATCH дозволяє відсутність усіх редагованих полів, але порожню команду відхиляє 400.

### 6.2 Request

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| id | integer | System | відповідь | SQLite ID | ні | >0; незмінний, без повторного використання | ні |
| student_id | string | User | POST | — | ні | trim; 1–32 | PATCH лише в OPEN (D-11) |
| full_name | string | User | POST | — | ні | trim; 3–120 | PATCH лише в OPEN (D-11) |
| title | string | User | POST | — | ні | trim; 3–120 | PATCH до CLOSED |
| description | string | User | ні | "" | ні | без trim; 0–2000 | PATCH до CLOSED |
| urgency | enum string | User | ні | medium | ні | low / medium / high | PATCH до CLOSED |
| status | enum string | System/команда User | відповідь | OPEN | ні | OPEN / IN_PROGRESS / CLOSED; лише матриця | окрема команда |
| assignee_id | integer | User | ні | null | так | строго 1 або 2; FK staff | PATCH до CLOSED |
| request_type | enum string | User | ні | null | так лише до підтвердження | ENROLLMENT_CERTIFICATE / STUDENT_DATA_CORRECTION; input null заборонений | OPEN із підтверджувачем; IN_PROGRESS лише повтор тієї самої пари |
| type_confirmed_by | integer | User | разом із request_type | null | так у відповіді; input ні | строго 1/2, FK staff; без request_type — 422 | у парі з типом в OPEN; IN_PROGRESS лише повтор тієї самої пари |
| type_confirmed_at | datetime | System | якщо тип підтверджений | null | так | UTC; сервер встановлює після підтвердження | ні |
| certificate_details | CertificateDetails | User | ні | null | так | лише один вид деталей; після підтвердження узгоджений із типом | PATCH; merge/null |
| correction_details | CorrectionDetails | User | ні | null | так | лише один вид деталей; після підтвердження узгоджений із типом | PATCH; merge/null |
| created_at | datetime | System | відповідь | UTC now | ні | сервер; незмінний | ні |
| resolution | Resolution | User/System | для CLOSED | null | так до CLOSED | атомарно зі статусом; одна на звернення | лише команда закриття |
| completeness | object | System | відповідь | обчисл. | ні | type_confirmed:boolean, is_complete:boolean, missing_fields:string[] | ні |

### 6.3 CertificateDetails

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| language | enum string | User | для IN_PROGRESS/COMPLETED | null | так | uk / en | PATCH merge |
| purpose | string | User | для IN_PROGRESS/COMPLETED | null | так | trim; 3–200 | PATCH merge |
| delivery_method | enum string | User | для IN_PROGRESS/COMPLETED | null | так | digital / physical | PATCH merge |

### 6.4 CorrectionDetails

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| target_field | string | User | для IN_PROGRESS/COMPLETED | null | так | trim; 1–64; синтетична назва поля | PATCH merge |
| current_value | string | User | для IN_PROGRESS/COMPLETED | null | так | trim; 1–200 | PATCH merge |
| proposed_value | string | User | для IN_PROGRESS/COMPLETED | null | так | trim; 1–200; відрізняється від current_value, якщо обидва задані | PATCH merge |

### 6.5 Comment

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| id | integer | System | відповідь | SQLite ID | ні | >0; незмінний | ні |
| request_id | integer | System із path | відповідь | path id | ні | FK requests; існування 404 | ні |
| author_id | integer | User | POST comment | — | ні | строго 1/2; FK staff | ні |
| text | string | User | POST comment | — | ні | trim; 1–1000 | ні |
| created_at | datetime | System | відповідь | UTC now | ні | UTC RFC3339 | ні |

### 6.6 Resolution

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| resolution_code | enum string | User | закриття | — | ні | COMPLETED / REJECTED | ні після запису |
| result_details | CertificateResult / CorrectionResult | User | COMPLETED | null | так лише REJECTED | непорожній типізований об’єкт; відповідає підтвердженому типу | ні після запису |
| rejection_reason | string | User | REJECTED | null | так лише COMPLETED | trim; 10–2000 | ні після запису |
| resolved_by | integer | User | закриття | — | ні | строго 1/2; FK staff | ні після запису |
| resolved_at | datetime | System | відповідь | UTC now | ні | UTC; не змінюється при повторі | ні |

### 6.7 Suggestion і TriageResponse (ЛР4)

(ЛР4) AIRecommendation ЛР1 (recommended_type, recommended_urgency, summary, completeness_hint) замінено за D-14. Обидва об’єкти не зберігаються в БД і формуються заново на кожен запит.

**Suggestion** — порада провайдера або класифікатора за правилами. Рівно три поля; зайве поле, хибний тип (без приведення) чи порушення меж у відповіді провайдера — invalid_output.

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| category | enum string | System AI / правила | відповідь | — | ні | frontend / backend / account / other; case-sensitive | ні; не зберігається |
| priority | enum string | System AI / правила | відповідь | — | ні | low / medium / high; відповідає urgency звернення (D-13) | ні; людина застосовує окремим PATCH urgency |
| summary | string | System AI / правила | відповідь | — | ні | trim; 1–160; українською прояв і відомі наслідки або чого бракує; мову й відповідність опису перевіряє людина | ні |

**TriageResponse** — тіло відповіді 200 маршруту POST /requests/{id}/triage. Поля, крім suggestion, заповнює застосунок за фактичним перебігом запиту, а не провайдер.

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| request_id | integer | System із path | відповідь | path id | ні | >0; наявне звернення, інакше 404 | ні |
| suggestion | Suggestion | System AI / правила | відповідь | — | ні | перевірена порада провайдера або порада RuleBasedClassifier за fallback | ні |
| source | enum string | System | відповідь | — | ні | llm / mock / rule_based; mock або llm лише за fallback_used=false | ні |
| fallback_used | boolean | System | відповідь | — | ні | true ⇔ порада за правилами (D-15) | ні |
| error_code | enum string | System | відповідь | null | так лише за fallback_used=false | timeout / invalid_output / unavailable / disabled; обов’язковий за fallback_used=true | ні |
| needs_review | boolean | System | відповідь | true | ні | завжди true | ні |
| retrieved_card_ids | array[string] | System | відповідь | [] | ні | унікальні id із C-ACCOUNT, C-BACKEND, C-FRONTEND, C-OTHER; не більше 2; лише картки, текст яких передано провайдеру; [] для disabled і негайного finish | ні |
| latency_ms | integer | System | відповідь | обчисл. | ні | ≥0; виміряний час обробки, включно з фактичним очікуванням тайм-ауту | ні |

Внутрішні метадані прогону (provider_calls, actions, raw_valid, selected_card_ids, версії правил і запиту) у HTTP-відповідь не входять і записуються лише в результати оцінювання.

### 6.8 CertificateResult

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| certificate_number | string | User | COMPLETED довідка | — | ні | trim; 1–64 | ні |
| issued_on | date | User | COMPLETED довідка | — | ні | існуюча календарна дата ISO 8601; від дати created_at до дати resolved_at (UTC), не в майбутньому (D-12) | ні |

### 6.9 CorrectionResult

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| target_field | string | User | COMPLETED виправлення | — | ні | trim; 1–64; дорівнює correction_details.target_field | ні |
| previous_value | string | User | COMPLETED виправлення | — | ні | trim; 1–200; дорівнює current_value | ні |
| corrected_value | string | User | COMPLETED виправлення | — | ні | trim; 1–200; дорівнює proposed_value | ні |
| corrected_at | datetime | User | COMPLETED виправлення | — | ні | RFC3339; вхід із часовим поясом нормалізується до UTC; created_at ≤ corrected_at ≤ resolved_at (D-12) | ні |

### 6.10 Completeness

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Нормалізація/валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| type_confirmed | boolean | System | відповідь | обчисл. | ні | true лише якщо три поля типу/автора/часу підтвердження задані | ні |
| is_complete | boolean | System | відповідь | обчисл. | ні | type_confirmed і всі обов’язкові реквізити наявні | ні |
| missing_fields | array[string] | System | відповідь | обчисл. | ні | без підтвердження [request_type]; інакше шляхи відсутніх полів у порядку таблиці | ні |

### 6.11 Зв’язки та комплектність

Звернення має 0 або 1 відповідального, 0 або 1 підтверджувача типу, 0..N коментарів, 0 або 1 резолюцію. Коментар має рівно одну заявку і одного відомого автора. Відповідальний, підтверджувач та автор резолюції можуть бути різними співробітниками. Каталог співробітників незмінний. Дані послуги — вкладений value object звернення, не самостійний ресурс. Якщо об’єкт реквізитів у відповіді не null, він містить усі три свої поля; пропущені у вхідних даних значення повертаються як null.

При створенні тип не підтверджується: request_type, type_confirmed_by і type_confirmed_at завжди null. Можна передати один непорожній об’єкт реквізитів; передавання обох ненульових об’єктів — 422. Порожній об’єкт реквізитів у POST — 422; відсутній об’єкт або null дозволено. Підтверджений тип допускає лише відповідний об’єкт; протилежний непорожній об’єкт — 422. Під час першого підтвердження в OPEN сервер зберігає попередньо введені реквізити обраного типу й очищає реквізити іншого типу. Під час зміни вже підтвердженого типу старий об’єкт сервер очищає атомарно. Явно переданий непорожній об’єкт іншого типу в цій самій команді — 422. Обов’язкові для послуги дані можуть залишатися null в OPEN.

Перевірка комплектності: ENROLLMENT_CERTIFICATE потребує language, purpose, delivery_method; STUDENT_DATA_CORRECTION — target_field, current_value, proposed_value. null чи відсутній об’єкт означає брак його полів. Спочатку перевіряється підтвердження типу: за його відсутності missing_fields=["request_type"], is_complete=false незалежно від попередньо введених деталей. Після підтвердження повертаються точні шляхи пропущених реквізитів без префікса request: certificate_details.language, certificate_details.purpose, certificate_details.delivery_method або correction_details.target_field, correction_details.current_value, correction_details.proposed_value; порядок відповідає наведеному переліку. У details помилки до кожного такого шляху додається префікс request. Невалідні значення не потрапляють до збереженої моделі. Зіставлення current_value і proposed_value виконується після merge навіть для частково заповненого OPEN; рівність двох заданих значень — 422.

REJECTED дозволяє закрити неповне звернення; його completeness може залишитися false. COMPLETED допускається лише для підтвердженого комплектного типу. result_details для довідки має certificate_number та issued_on; для виправлення — target_field, previous_value, corrected_value, corrected_at. Невідповідний різновид result_details або інші реквізити виправлення — 409 RESULT_MISMATCH. Форма кожного різновиду перевіряється 422 до бізнес-порівняння. У REJECTED result_details відсутній/null; у COMPLETED rejection_reason відсутній/null. Одночасне непорожнє значення взаємовиключних полів — 422. Часові межі результату (D-12): issued_on — від дати created_at до дати resolved_at за UTC; corrected_at — від created_at до resolved_at; порушення — 422 з field=body.resolution.result_details.issued_on або corrected_at, статус і резолюція не змінюються.


### 6.12 Staff — незмінний тестовий довідник

| Поле | Тип | Генератор | Обов’язковість | Default | Null | Валідація | Редагування |
| --- | --- | --- | --- | --- | --- | --- | --- |
| id | integer | System seed | завжди | фіксовані 1 і 2 | ні | 1 відповідає Agent A; 2 відповідає Agent B | ні |
| name | string | System seed | завжди | Agent A / Agent B відповідно до id | ні | точне незмінне значення | ні |

## 7. Повна матриця переходів 3 × 3

Перед застосуванням матриці перевіряються форма тіла (422) і існування звернення (404). Для переходу в CLOSED можна використовувати PATCH status з resolution або POST close з resolution.

| Поточний | Запитуваний | HTTP | Умова та результат | AC |
| --- | --- | --- | --- | --- |
| OPEN | OPEN | 200 | Без змін, резолюція заборонена 422; комплектність не перевіряється. | AC-04-09 |
| OPEN | IN_PROGRESS | 200 / 409 | 200 лише type_confirmed=true та is_complete=true; інакше 409 TYPE_NOT_CONFIRMED або REQUEST_INCOMPLETE. Резолюція заборонена 422. | AC-04-01, AC-04-02 |
| OPEN | CLOSED | 200 / 422 / 409 | Потрібна resolution; відсутня/невалідна — 422. REJECTED потребує причини. COMPLETED потребує підтвердження, комплектності й узгоджених результатів; порушення — 409. | AC-07-01, AC-07-02, AC-07-03 |
| IN_PROGRESS | OPEN | 409 | INVALID_TRANSITION; стан незмінний. | AC-04-04 |
| IN_PROGRESS | IN_PROGRESS | 200 | Ідемпотентно без змін; резолюція заборонена 422. | AC-04-04 |
| IN_PROGRESS | CLOSED | 200 / 422 / 409 | Валідна resolution: 200. Не задана/невалідна: 422. Невідповідний результат: 409 RESULT_MISMATCH. | AC-07-06 |
| CLOSED | OPEN | 409 | INVALID_TRANSITION; повернення заборонене. | AC-04-03 |
| CLOSED | IN_PROGRESS | 409 | INVALID_TRANSITION; повернення заборонене. | AC-04-09 |
| CLOSED | CLOSED | 200 / 409 | Без resolution — 200 без змін; рівна збереженій resolution — 200; інша коректна — 409 RESOLUTION_CONFLICT. | AC-04-03, AC-07-05 |

CLOSED: GET detail/list/comments дозволені (200); додавання коментаря дозволене (201); PATCH основних полів заборонений (409); зміна статусу на інший заборонена (409); повтор поточного CLOSED дозволений (200 без зміни). Резолюція та resolved_at незмінні. Помилка не вставляє резолюції й не змінює статусу.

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

## 9. Каталог результатів і помилок

Єдина форма помилки: {"error":{"code":"CODE","message":"Людинозрозуміле пояснення","details":[{"field":"body.title","reason":"Причина"}]}}. details може бути [] для 404; для валідації та браку реквізитів він непорожній. Поля мають префікс body, path, query або request для збереженого стану. Стек викликів та вхідні персональні значення не повертаються.

| HTTP | Код | Випадок | Збереження |
| --- | --- | --- | --- |
| 200 | успіх | Читання, PATCH, зміна статусу, закриття та повтор поточного статусу; [] при відсутності збігів. | Команда зберігається лише після повної перевірки; no-op нічого не записує. |
| 200 | успіх (ЛР4) | POST /requests/{id}/triage для наявного звернення, зокрема резервна порада за правилами з fallback_used=true і error_code. | Нічого не записує. |
| 201 | успіх | Створено звернення або коментар. | Один новий запис; серверні id/UTC. |
| 400 | EMPTY_PATCH | Коректний JSON без жодного поля зміни або порожній вкладений об’єкт. | Без змін. |
| 404 | REQUEST_NOT_FOUND | Позитивний валідний id не знайдено. | Без змін. |
| 409 | REQUEST_CLOSED / INVALID_TRANSITION | Основний PATCH CLOSED / заборонена стрілка станів. | Без змін. |
| 409 | TYPE_NOT_CONFIRMED / REQUEST_INCOMPLETE | Початок роботи чи COMPLETED без підтвердження/комплектності, або PATCH порушує інваріант IN_PROGRESS. | Без змін. |
| 409 | TYPE_LOCKED / APPLICANT_LOCKED / RESULT_MISMATCH / RESOLUTION_CONFLICT | Зміна підтвердження або заявника в обробці; результат не відповідає послузі; спроба переписати резолюцію. | Без змін. |
| 422 | VALIDATION_ERROR | Поганий JSON, тип, enum, довжина, дата, ID співробітника, null, unknown field, confirmation pair, несумісні деталі, структура резолюції. | Без змін. |

(ЛР4) POST /requests/{id}/triage: відсутнє звернення — 404 REQUEST_NOT_FOUND до виклику провайдера; невалідний path.id, неописаний query-параметр або непорожнє тіло — 422 VALIDATION_ERROR. Тайм-аут, недоступність, непридатна відповідь провайдера чи режим disabled не є HTTP-помилками: 200 з порадою за правилами і причиною в error_code (D-15).

## 10. Перевірюваність

Поведінкові критерії заплановано у [traceability.csv](traceability.csv). Метрика Traceability Coverage = (8 / 8) × 100% = 100%. Вона означає наявність ланцюжка для кожного FR-01..FR-08, а не виконані тести чи покриття коду. (ЛР4) FR-08 більше не Future і входить до знаменника; у ЛР1 його виключали, і метрика становила (7 / 7). Відповіді API перевіряються не лише JSON-схемами: додаткові перевірки, які схема не виражає, та відповідні тести перелічено в [api-contract.md](api-contract.md), розділ 6. Результат повторної перевірки комплекту наведено в [lab-01.md](lab-01.md), розділ 5.
