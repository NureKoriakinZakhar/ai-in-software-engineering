# ЛР01. Архітектура «Сервісу студентських звернень»

Бізнес-контракт: [requirements.md](requirements.md). Стек: Python 3.11+, FastAPI, Pydantic, SQLite, pytest. Архітектура є проєктом для ЛР2, не описом уже реалізованого застосунку.

## 1. Компоненти та відповідальність

Три основні компоненти: API boundary, Application Service, SQLite Storage. Усередині API boundary показано маршрутизатори та схеми; AI Stub є майбутнім адаптером порту. Така деталізація зберігає три основні відповідальності, визначені методичкою.

```mermaid
flowchart LR
  Client["Студент / співробітник: HTTP, Swagger"]
  subgraph API["Component 1: API boundary"]
    Routers["API Routers: 10 маршрутів"]
    Schemas["Pydantic Schemas: типи, trim, межі, extra forbid"]
  end
  Service["Component 2: Service Layer / Business Rules Validator"]
  Storage["Component 3: SQLite Database Storage"]
  Stub["AI Recommender Stub: порт ЛР4, без мережі"]
  Client --> Routers
  Routers --> Schemas
  Schemas --> Routers
  Routers --> Service
  Service --> Storage
  Storage --> Service
  Service -. "окремий майбутній use case рекомендації" .-> Stub
  Service --> Routers
  Routers --> Client
```

Routers: приймають path/query/body, викликають service, повертають коди з контракту, переводять RequestValidationError у єдину структуру 422. Не містять бізнес-переходів. Schemas: strict типи, нормалізація (trim), довжина, enum, дата, заборона зайвих полів та форма резолюції; PATCH зберігає набір явно переданих ключів. Service: пошук, AND-фільтрація, підтвердження, merged candidate, комплектність, 3×3 переходи, блокування заявника поза OPEN (D-11), типізований результат і його часові межі (D-12), ідемпотентність. Storage: FK, сортування, транзакції, відновлення даних із файлу; жодних мережевих залежностей. Stub: окремий об’єкт для точки розширення, ніколи не викликається основними CRUD-командами.

План структури ЛР2: app/main.py (composition root); app/api.py (маршрути); app/schemas.py (вхід/вихід); app/models.py (доменні value objects); app/service.py (use cases); app/database.py (SQLite та транзакції); app/repository.py (CRUD storage); app/ai_port.py (RecommendationProvider і stub); tests/conftest.py (тимчасова БД). Цей перелік не створює реалізації в ЛР1.

(ЛР4) Фактичний стан плану: у ЛР2 і ЛР3 app/ai_port.py не створювався — точка розширення лишалася тільки в документах, а NFR-04 у ЛР3 перевірявся блокуванням мережі. Модуль створено в ЛР4, причому з іншим портом, ніж планувалося: TextProvider.generate(prompt) → str замість RecommendationProvider.recommend(snapshot) → AIRecommendation (requirements.md D-14, §6 нижче). Разом із ним у ЛР4 додано app/triage.py, app/triage_rules.py, data/category_cards.json і scripts/evaluate_triage.py.

## 2. ER-модель

П’ять персистентних сутностей: Staff, Request, ServiceDetails, Comment, Resolution. CertificateDetails/CorrectionDetails — варіанти value object ServiceDetails; CertificateResult/CorrectionResult — варіанти value object результату Resolution. AIRecommendation — DTO майбутнього адаптера, у ЛР1 не зберігається. (ЛР4) Його замінено DTO Suggestion і TriageResponse (requirements.md §6.7), які також не зберігаються.

```mermaid
erDiagram
  STAFF |o--o{ REQUEST : "assignee_id (nullable)"
  STAFF |o--o{ REQUEST : "type_confirmed_by (nullable)"
  STAFF ||--o{ COMMENT : "author_id"
  STAFF ||--o{ RESOLUTION : "resolved_by"
  REQUEST ||--o| SERVICE_DETAILS : "має реквізити"
  REQUEST ||--o{ COMMENT : "має коментарі"
  REQUEST ||--o| RESOLUTION : "має результат"
  STAFF {
    int id PK
    string name
  }
  REQUEST {
    int id PK
    string student_id
    string full_name
    string title
    string description
    string urgency
    string status
    int assignee_id FK
    string request_type
    int type_confirmed_by FK
    datetime type_confirmed_at
    datetime created_at
  }
  SERVICE_DETAILS {
    int request_id PK,FK
    string kind
    string payload_json
  }
  COMMENT {
    int id PK
    int request_id FK
    int author_id FK
    string text
    datetime created_at
  }
  RESOLUTION {
    int request_id PK,FK
    string resolution_code
    string result_details_json
    string rejection_reason
    int resolved_by FK
    datetime resolved_at
  }
```

ServiceDetails.kind відповідає одному із двох типів і може існувати до підтвердження request_type. payload_json зберігає лише поля відповідного value object, включаючи null для відсутніх даних. API повертає два іменовані nullable об’єкти, storage — один рядок із kind. Очищення об’єкта видаляє рядок; зміна типу замінює його в тій самій транзакції. Зв’язки STAFF → REQUEST мають кратність «нуль або один» з боку STAFF: assignee_id дорівнює null, доки виконавця не призначено або після зняття призначення (FR-05, AC-05-02); type_confirmed_by і type_confirmed_at дорівнюють null до підтвердження типу людиною (D-01). Зв’язки STAFF → COMMENT (author_id) і STAFF → RESOLUTION (resolved_by) обов’язкові, оскільки ці поля не допускають null.

## 3. Збереження та транзакції

Робочий шлях за замовчуванням data/student_requests.sqlite3, перевизначення через APP_DB_PATH. Директорія створюється при локальному запуску ЛР2; робоча БД та її WAL/SHM не включаються в Git. Кожен тест отримує окремий шлях у tmp_path. На кожному з’єднанні PRAGMA foreign_keys=ON. Staff 1/2 сідуються ідемпотентно. ID звернень/коментарів — INTEGER PRIMARY KEY AUTOINCREMENT. Час генерує UTC clock, для тестів він підміняється контрольованим clock.

Зміни відкривають BEGIN IMMEDIATE, перечитують поточний стан, повторно перевіряють допустимість операції для цього стану та весь кандидат, записують і виконують commit; помилка — rollback. Одночасне закриття та PATCH серіалізуються транзакцією, щоб не зберегти редагування після CLOSED. Зміна статусу та вставка Resolution виконуються в одній транзакції. Перевірки після merge належать service; CHECK/FK та унікальний request_id резолюції — захист storage, який не замінює доменну перевірку.

Сортування requests/comments: ORDER BY created_at ASC, id ASC. Час зберігається в одному UTC-форматі сталої точності, щоб лексикографічний порядок відповідав часовому. Не вводяться лічильник версії, Redis, черги чи distributed lock: масштаб — локальна навчальна БД.

## 4. ADR-01 — SQLite та локальне файлове збереження

**Статус:** прийнято у проєктній специфікації 10.10.2026; перевірка реалізації у ЛР2/ЛР3.

**Контекст:** потрібні persistence після перезапуску, транзакційний PATCH, два співробітники та невелика кількість синтетичних звернень. Стек замовника — FastAPI і SQLite.

**Варіанти:** пам’ять процесу (просто, але втрачає дані); JSON-файл (зберігає дані, проте складні FK, атомарні зв’язки та одночасні записи); SQLite (транзакції, FK, SQL без окремого сервера); PostgreSQL (надлишкові налаштування для локального обсягу).

**Рішення:** SQLite у локальному файлі, доступ лише через repository, service керує однією транзакцією на команду. JSON value objects у ServiceDetails/Resolution проходять Pydantic і бізнес-перевірку перед збереженням.

**Причина:** узгоджений стек, мінімальний запуск, підтримка збереження та атомарності.

**Наслідки:** один writer одночасно, придатність для навчального обсягу, відсутність серверної інфраструктури; правила вкладених JSON не забезпечуються лише SQL. APP_DB_PATH відділяє тести; файли БД не комітяться. Перевірки: AC-03-04, AC-07-04, NFR-01, NFR-03.

## 5. ADR-02 — ізольований ШІ та Human-in-the-loop

**Статус:** прийнято як точку розширення ЛР4, інтеграція моделі відкладена.

**Контекст:** рекомендація типу, urgency і summary має допомагати людині. Погоджені вимоги передбачають перевірку комплектності; доступність зовнішнього LLM не може визначати працездатність ядра.

**Варіанти:** синхронний виклик LLM у POST /requests (затримка та зовнішня залежність кожного створення); автоматичний запис типу/статусу з LLM (порушує людське підтвердження); ізольований RecommendationProvider із явним людським рішенням (ядро працює без моделі).

**Рішення:** порт recommend(request_snapshot) → AIRecommendation; реалізація stub у ЛР2 не викликає мережу та повертає ознаку недоступності рекомендації внутрішньому use case. У ЛР4 адаптер повертає валідовану рекомендацію або контрольовану помилку. Snapshot доступний лише для читання; provider не отримує repository або методів зміни. Поточні 10 маршрутів не викликають provider. Після людського підтвердження типу окремий use case ЛР4 передає адаптеру snapshot, підтверджений тип, каталог його обов’язкових полів і детермінований missing_fields; адаптер формує completeness_hint. Результат не підміняє перевірку service. Співробітник приймає чи змінює рекомендацію через звичайний PATCH із підтвердженням типу; gate комплектності — детермінована функція service.

**Причина:** зберігає Human-in-the-loop, відтворюваність тестів і автономність.

**Наслідки:** рекомендація сама не змінює тип, urgency, статус, реквізити чи резолюцію; неповне звернення лишається OPEN. Формат відповіді LLM перевіряється так само суворо, як інші DTO. Протокол публічного отримання рекомендації і стратегія timeout будуть узгоджені в ЛР4. AC-08-01..04, NFR-04 перевіряють ізоляцію. Відсутність LLM не змінює статус-коди поточного контракту.

## 6. ЛР4: компонент рекомендації

Реалізація FR-08 (requirements.md D-13..D-16, api-contract.md §2.11). Компонент додано поруч із ядром ЛР2–ЛР3 і не змінює поведінку 10 маршрутів ЛР1: новий маршрут лише читає звернення через service і нічого не записує.

Модулі та відповідальність:

- app/ai_port.py — порт TextProvider.generate(prompt) → str; тестовий двійник MockLLM (черга відповідей або винятків, список отриманих prompts); опційний OllamaProvider (POST /api/generate, stream=false, format із JSON Schema, temperature 0, 8 с на виклик, без повторів); винятки ProviderTimeout і ProviderUnavailable; build_provider для режимів disabled / mock / llm. Провайдер не має доступу до файлів, SQL, repository і ключів.
- app/triage_rules.py — картки Card і load_cards, токенізація, бали карток card_scores, добір select_cards (до двох карток із найбільшими додатними балами, рівні бали — порядок account, backend, frontend, other, без збігів — C-OTHER), summarize і RuleBasedClassifier з версіями правил.
- app/triage.py — схеми Suggestion, ReadCard, Finish, first_action; запити build_baseline_prompt, build_agent_first_prompt, build_agent_second_prompt; Triage.run із перевіркою розміру (4096 байтів UTF-8) до розбору JSON, fallback і TriageOutcome; triage_from_env читає TRIAGE_PROVIDER, TRIAGE_MODE, TRIAGE_RULES, TRIAGE_MOCK_RESPONSES, TRIAGE_LLM_URL і TRIAGE_LLM_MODEL.
- data/category_cards.json — чотири картки C-ACCOUNT, C-BACKEND, C-FRONTEND, C-OTHER: правило категорії й ключові слова.
- scripts/evaluate_triage.py — оцінювач на 20 контрольних заявках: точність категорії, пріоритету й обох міток, Hit@2, частки валідних відповідей і fallback, затримка; один рядок JSONL на приклад у reports/lr4/.
- Підключення: app/api.py (маршрут POST /requests/{id}/triage, NoBody, query_guard), app/service.py (RequestService.triage_request), app/main.py (create_app(..., triage=...)).

```mermaid
flowchart LR
  Client["Співробітник: POST /requests/{id}/triage"]
  subgraph API["API boundary"]
    Route["api.py: маршрут triage, без тіла і query"]
    Out["schemas.py: TriageOut"]
  end
  Service["RequestService.triage_request: _load або 404, без запису"]
  Storage["SQLite: читання title і description"]
  Triage["triage.py: Triage.run, baseline або agent"]
  Check["triage.py: розмір ≤ 4096 байтів, Suggestion / first_action / Finish"]
  Rules["triage_rules.py: RuleBasedClassifier"]
  Select["triage_rules.py: select_cards, до 2 карток"]
  Cards[("data/category_cards.json")]
  Port["ai_port.py: TextProvider.generate"]
  Mock["MockLLM: відповіді задає тест"]
  Ollama["OllamaProvider: опційно, 8 с, без повторів"]
  Client --> Route
  Route --> Service
  Service --> Storage
  Service -->|"title, description, request_id"| Triage
  Triage --> Select
  Select --> Cards
  Triage -->|"prompt з даними заявки і текстами карток"| Port
  Port -.-> Mock
  Port -.-> Ollama
  Port -->|"сирий текст або виняток"| Check
  Check -->|"валідна порада"| Triage
  Check -->|"fallback: timeout, invalid_output, unavailable"| Rules
  Triage -->|"provider=disabled"| Rules
  Rules --> Triage
  Triage -->|"TriageOutcome.public()"| Service
  Service --> Out
  Out --> Client
```

Межа довіри: провайдер отримує лише назву й опис звернення, позначені як дані, правила категорій і пріоритету та тексти карток, які застосунок сам вирішив передати. Відповідь провайдера — недовірений текст: застосунок не виконує з неї код, не застосовує її поля до звернення й приймає лише поля Suggestion. source, fallback_used, error_code, needs_review, retrieved_card_ids і latency_ms заповнює застосунок.

### 6.1. Схема рішень агента

Дію обирає провайдер (у тестах — заздалегідь задана відповідь MockLLM, з реальною моделлю — модель); перевіряє дію, читає картку, формує другий запит, вирішує, чи потрібен ще виклик, і повертає резервну пораду застосунок. Другий запит містить початковий запит (заявка, категорії, правила пріоритету, чотири ідентифікатори карток), ідентифікатор і точний текст обраної картки та вказівку повернути лише finish. Обробка завершується, коли отримано валідний finish, після будь-якого збою (fallback) або після другого виклику — третього виклику немає.

```mermaid
flowchart TD
  Start["Triage.run, TRIAGE_MODE=agent"] --> Mode{"provider=disabled?"}
  Mode -->|"так"| RulesOff["Застосунок: правила, error_code=disabled, 0 викликів"]
  Mode -->|"ні"| Ask1["Застосунок: виклик 1, заявка, правила й 4 id карток без текстів"]
  Ask1 --> Choose1["Провайдер обирає дію: finish або lookup_card"]
  Choose1 -->|"тайм-аут або недоступність"| Fallback["Застосунок: fallback на RuleBasedClassifier, source=rule_based, error_code"]
  Choose1 --> Check1{"Застосунок: до 4096 байтів і валідна first_action?"}
  Check1 -->|"ні: розмір, JSON, невідома дія або card_id"| Fallback
  Check1 -->|"finish"| Finish1["Порада провайдера: 1 виклик, retrieved_card_ids=[]"]
  Check1 -->|"lookup_card"| Read["Застосунок читає картку з data/category_cards.json, retrieved_card_ids=[card_id]"]
  Read --> Ask2["Застосунок: виклик 2, перший запит + id і точний текст картки, дозволено лише finish"]
  Ask2 --> Choose2["Провайдер повертає відповідь"]
  Choose2 -->|"тайм-аут або недоступність"| Fallback
  Choose2 --> Check2{"Застосунок: до 4096 байтів і валідна Finish?"}
  Check2 -->|"ні: повторний lookup_card, схема"| Fallback
  Check2 -->|"так"| Finish2["Порада провайдера: 2 виклики"]
  Finish1 --> Result["HTTP 200, needs_review=true, звернення незмінне; третього виклику немає"]
  Finish2 --> Result
  Fallback --> Result
  RulesOff --> Result
```

Базовий режим відрізняється тим, що порядок дій задано кодом: застосунок сам добирає до двох карток select_cards, передає їхні тексти в єдиному запиті й приймає лише Suggestion; retrieved_card_ids дорівнює відібраним карткам навіть за подальшого збою.

## 7. ADR-03 — агентний режим з одним інструментом і Human-in-the-loop

**Статус:** прийнято в ЛР4 10.12.2026. Уточнює ADR-02: порт і Human-in-the-loop збережено, частину про completeness_hint замінено рішенням D-14.

**Контекст:** FR-08 у ЛР4 вимагає поради з категорією, пріоритетом і підсумком, а поглиблена частина — агента, який сам обирає наступну дію. Обидва режими мають працювати й перевірятися без мережі, не змінювати звернення та коментарі, обмежувати кількість викликів провайдера й не давати провайдеру доступу до файлів, SQL і методів зміни.

**Варіанти:** лише базовий алгоритм — один запит із заздалегідь відібраними картками (простий і передбачуваний, але провайдер не може уточнити правило); вільний агентний цикл із кількома інструментами — читання файлів, SQL, зміна звернення — без жорсткої межі викликів (гнучкий, але порушує ізоляцію, Human-in-the-loop і відтворюваність); агент з одним інструментом читання картки, двома діями й межею у два виклики; автоматичне застосування поради, наприклад PATCH urgency від імені моделі (порушує ADR-02).

**Рішення:** агент з одним інструментом поряд із базовим алгоритмом; перемикач TRIAGE_MODE=baseline|agent, провайдер обирається окремо TRIAGE_PROVIDER. Провайдер лише повертає текст дії finish або lookup_card. Застосунок перевіряє її дискримінованою схемою ReadCard | Finish, сам читає картку зі сталого довідника data/category_cards.json, формує другий запит і на другому кроці приймає лише Finish. Будь-який очікуваний збій — fallback на RuleBasedClassifier з причиною в error_code. needs_review=true; змінити звернення може лише людина окремим PATCH.

**Причина:** найменша агентність, достатня, щоб показати вибір дії й використання прочитаної інформації; умову зупинки задає код, а не модель; кожен шлях детерміновано відтворюється MockLLM.

**Наслідки:** агент не може прочитати дві картки, бо третього виклику не передбачено. Якість самостійного вибору дії моделлю без реального LLM не оцінюється (N/A). З реальним адаптером затримка агента сягає двох тайм-аутів (до 16 с). Вказівка в описі звернення (prompt injection) може змінити мітки, які поверне модель, але не стан звернення: межу задають схема відповіді та відсутність інструментів зміни. Перевірки: AC-08-11, AC-08-12, AC-08-13, AC-08-14, NFR-04.
