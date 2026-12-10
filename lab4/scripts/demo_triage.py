"""Офлайн-демонстрація FR-08 для захисту ЛР4 (без мережі, тимчасова БД, TestClient).

Запуск із теки lab4/:

    python scripts/demo_triage.py                 # обидва режими
    python scripts/demo_triage.py --mode baseline # TRI-03: mock валідна, «{», тайм-аут, disabled
    python scripts/demo_triage.py --mode agent    # TRI-03 finish; TRI-13 lookup_card → finish

Для кожного сценарію: створити звернення з коментарем, прочитати звернення й коментарі,
POST /requests/{id}/triage, прочитати повторно й порівняти зі станом до виклику.
"""

import argparse
import json
import sys
import tempfile
import warnings
from pathlib import Path

LAB = Path(__file__).resolve().parents[1]
if str(LAB) not in sys.path:
    sys.path.insert(0, str(LAB))
# Попередження сторонньої бібліотеки про httpx у TestClient не стосується результатів прогону.
warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient`")

from fastapi.testclient import TestClient  # noqa: E402

from app.ai_port import MockLLM, ProviderTimeout  # noqa: E402
from app.main import create_app  # noqa: E402
from app.triage import Triage  # noqa: E402
from app.triage_rules import DEFAULT_RULES_VERSION, RuleBasedClassifier, load_cards  # noqa: E402

DATA = LAB / "data" / "triage-test.jsonl"
STUDENT = {"student_id": "S-2308001", "full_name": "Тестовий Студент"}
COMMENT = {"author_id": 1, "text": "Коментар до перевірки незмінності."}


def suggestion(category: str, priority: str, summary: str) -> str:
    body = {"category": category, "priority": priority, "summary": summary}
    return json.dumps(body, ensure_ascii=False)


def finish(category: str, priority: str, summary: str) -> str:
    inner = {"category": category, "priority": priority, "summary": summary}
    return json.dumps({"action": "finish", "suggestion": inner}, ensure_ascii=False)


BASELINE = [
    ("mock: правильна відповідь", "mock",
     [suggestion("frontend", "low", "Колір рамки кнопки відрізняється від макета.")]),
    ("mock: хибні мітки account/high у правильному форматі", "mock",
     [suggestion("account", "high", "Колір рамки кнопки відрізняється від макета.")]),
    ("mock: невалідний JSON «{»", "mock", ["{"]),
    ("mock: тайм-аут провайдера", "mock", [ProviderTimeout("Перевищено час очікування")]),
    ("provider=disabled: правила", "disabled", None),
]
AGENT = [
    ("агент: finish одразу", "TRI-03",
     [finish("frontend", "low", "Колір рамки відрізняється від макета.")]),
    ("агент: lookup_card C-ACCOUNT → finish", "TRI-13",
     [json.dumps({"action": "lookup_card", "card_id": "C-ACCOUNT"}),
      finish("account", "high", "Користувач бачить чужі приватні заявки.")]),
]


def load_item(item_id: str) -> dict:
    for line in DATA.read_text(encoding="utf-8").splitlines():
        if line and json.loads(line)["id"] == item_id:
            return json.loads(line)
    raise SystemExit(f"Заявку {item_id} не знайдено в {DATA.name}")


def dump(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)


def show(title: str, item: dict, triage: Triage, mock: MockLLM | None) -> bool:
    """Один сценарій у власній тимчасовій БД; повертає «стан незмінний»."""
    print(f"\n=== {title} ({item['id']}) ===")
    with tempfile.TemporaryDirectory(prefix="lr4-demo-") as tmp:
        app = create_app(Path(tmp) / "demo.sqlite3", triage=triage)
        with TestClient(app) as client:
            body = {**STUDENT, "title": item["title"], "description": item["description"]}
            request_id = client.post("/requests", json=body).json()["id"]
            client.post(f"/requests/{request_id}/comments", json=COMMENT)
            before = (client.get(f"/requests/{request_id}").json(),
                      client.get(f"/requests/{request_id}/comments").json())
            response = client.post(f"/requests/{request_id}/triage")
            print(f"POST /requests/{request_id}/triage → {response.status_code}")
            print(dump(response.json()))
            outcome = getattr(app.state.service, "last_triage", None)
            if outcome is not None:
                print(f"provider_calls={outcome.provider_calls}, actions={outcome.actions}, "
                      f"raw_valid={outcome.raw_valid}")
            if mock is not None:
                print(f"запитів до двійника: {len(mock.prompts)}")
            after = (client.get(f"/requests/{request_id}").json(),
                     client.get(f"/requests/{request_id}/comments").json())
    unchanged = before == after
    print(f"стан незмінний: {'так' if unchanged else 'ні'}")
    return unchanged


def run_baseline(rules: str) -> list[bool]:
    item = load_item("TRI-03")
    results = []
    for title, provider_name, responses in BASELINE:
        mock = MockLLM(*responses) if responses is not None else None
        triage = Triage(provider_name=provider_name, provider=mock, cards=load_cards(),
                        classifier=RuleBasedClassifier(rules))
        results.append(show(title, item, triage, mock))
    return results


def run_agent(rules: str) -> list[bool]:
    cards = load_cards()
    results = []
    for title, item_id, responses in AGENT:
        mock = MockLLM(*responses)
        triage = Triage(provider_name="mock", provider=mock, mode="agent", cards=cards,
                        classifier=RuleBasedClassifier(rules))
        results.append(show(title, load_item(item_id), triage, mock))
        if len(mock.prompts) == 2:
            card = cards["C-ACCOUNT"]
            first = card.text() in mock.prompts[0]
            second = card.id in mock.prompts[1] and card.text() in mock.prompts[1]
            print(f"перший запит містить текст картки: {'так' if first else 'ні'}; "
                  f"другий містить id і повний текст: {'так' if second else 'ні'}")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="Офлайн-демонстрація POST /requests/{id}/triage.")
    parser.add_argument("--mode", choices=("baseline", "agent", "both"), default="both")
    parser.add_argument("--rules", default=DEFAULT_RULES_VERSION, help="версія правил")
    args = parser.parse_args()
    results = []
    if args.mode in ("baseline", "both"):
        results += run_baseline(args.rules)
    if args.mode in ("agent", "both"):
        results += run_agent(args.rules)
    print(f"\nУсі сценарії: стан незмінний — {sum(results)}/{len(results)}. "
          "MockLLM — синтетично; якість самостійних рішень моделі: N/A.")


if __name__ == "__main__":
    main()
