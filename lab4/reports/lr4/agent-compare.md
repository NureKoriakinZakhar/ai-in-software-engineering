# Базовий режим проти агента (TRI-03, TRI-13; правила v2, provider=mock)

**MockLLM — синтетично; самостійна поведінка моделі: N/A; якість самостійного вибору дії моделлю: N/A.** Двійник демонструє, що застосунок правильно виконує задані дії: однакові картки й правила, окрема тимчасова БД на запис, звернення й коментарі перечитано після виклику.

| id | режим | мітки | source | fallback_used | error_code | actions | retrieved_card_ids | provider_calls | latency_ms | фраза з картки, що пояснює категорію | перевірки запитів | стан незмінний |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| TRI-03 | baseline | frontend/low | mock | ні | — | [] | C-FRONTEND | 1 | 1 | C-FRONTEND: «Обирайте frontend, якщо проблема у вигляді або поведінці інтерфейсу, наприклад у верстці, кнопці чи формі, а серверну причину не встановлено.» | prompt_has_selected_card_ids_and_texts=так; prompt_has_only_retrieved_card_texts=так | так |
| TRI-03 | agent | frontend/low | mock | ні | — | finish | [] | 1 | 1 | N/A: текст картки цієї категорії провайдеру не передавали | first_prompt_has_no_card_text=так | так |
| TRI-13 | baseline | account/high | mock | ні | — | [] | C-ACCOUNT | 1 | 1 | C-ACCOUNT: «якщо користувач через API бачить чужі приватні заявки, теж оберіть account.» | prompt_has_selected_card_ids_and_texts=так; prompt_has_only_retrieved_card_texts=так | так |
| TRI-13 | agent | account/high | mock | ні | — | lookup_card, finish | C-ACCOUNT | 2 | 1 | C-ACCOUNT: «якщо користувач через API бачить чужі приватні заявки, теж оберіть account.» | first_prompt_has_no_card_text=так; second_prompt_has_card_id=так; second_prompt_has_full_card_text=так | так |

## Парне порівняння (baseline / agent)

| id | мітки | виклики | дії | передані картки | latency_ms |
|---|---|---|---|---|---|
| TRI-03 | frontend/low / frontend/low (однакові) | 1 / 1 | [] / finish | C-FRONTEND / [] | 1 / 1 |
| TRI-13 | account/high / account/high (однакові) | 1 / 2 | [] / lookup_card, finish | C-ACCOUNT / C-ACCOUNT | 1 / 1 |
