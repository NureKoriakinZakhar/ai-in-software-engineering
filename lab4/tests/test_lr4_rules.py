"""ЛР4: класифікатор за правилами (baseline) і пошук карток категорій (методичка §4 кроки 1–2).

test_select_cards використовує синтетичні картки з відомими ключовими словами, тому бали
відомі заздалегідь і не залежать від змін data/category_cards.json. Точність на TRI тут не
перевіряється (її рахує оцінювач); перевіряються еталони D01–D04, межі summary і те, що
заморожена v1 у поточному коді поводиться як її знімок reports/lr4/rules-v1-snapshot/.
"""

import hashlib
import importlib.util
import json
from pathlib import Path

import pytest

from app.triage_rules import (
    CARD_IDS,
    CARDS_PATH,
    CATEGORIES,
    DEFAULT_RULES_VERSION,
    PRIORITIES,
    RULE_VERSIONS,
    Card,
    RuleBasedClassifier,
    card_scores,
    load_cards,
    select_cards,
    summarize,
    tokens,
)
from tests.test_lr4_triage import CASES

# Синтетичні картки: по два ключові слова (основи) на категорію.
SYNTHETIC = {
    "C-ACCOUNT": Card("C-ACCOUNT", "account", "Вхід і доступ.", ("парол", "сесі")),
    "C-BACKEND": Card("C-BACKEND", "backend", "Сервер і база.", ("сервер", "баз")),
    "C-FRONTEND": Card("C-FRONTEND", "frontend", "Інтерфейс.", ("кнопк", "форм")),
    "C-OTHER": Card("C-OTHER", "other", "Інше.", ("інструкц", "побажанн")),
}

# (опис, очікуваний select_cards) — бали в коментарях: account/backend/frontend/other.
SELECT_CASES = [
    ("Кнопка у формі ламає сервер.", ["C-FRONTEND", "C-BACKEND"]),  # 0/1/2/0
    ("Сервер і база падають, кнопка сіра.", ["C-BACKEND", "C-FRONTEND"]),  # 0/2/1/0
    ("Пароль, сервер і кнопка.", ["C-ACCOUNT", "C-BACKEND"]),  # 1/1/1/0 — порядок CATEGORIES
    ("Кнопка, побажання і сервер.", ["C-BACKEND", "C-FRONTEND"]),  # 0/1/1/1
    ("Кнопка й інструкція.", ["C-FRONTEND", "C-OTHER"]),  # 0/0/1/1
    ("Інструкція та побажання; пароль.", ["C-OTHER", "C-ACCOUNT"]),  # 1/0/0/2
    ("Пароль, сесія, база, кнопка, форма.", ["C-ACCOUNT", "C-FRONTEND"]),  # 2/1/2/0
    ("Кнопками й кнопки.", ["C-FRONTEND"]),  # 0/0/1/0 — одне ключове слово один раз
    ("КНОПКА", ["C-FRONTEND"]),  # регістр не важить
    ("Перекнопка без збігів.", ["C-OTHER"]),  # ключове слово не є префіксом токена
    ("Все гаразд, просто питання.", ["C-OTHER"]),  # жодного збігу → лише C-OTHER
    ("Побажання.", ["C-OTHER"]),  # збіг лише з other
    ("", ["C-OTHER"]),
]


# AC-08-09 (перша частина) — 13 випадків
@pytest.mark.parametrize(
    "description, expected", SELECT_CASES, ids=[f"case-{i}" for i in range(len(SELECT_CASES))]
)
def test_select_cards(description, expected):
    """AC-08-09, методичка §4 крок 2: до 2 карток із найбільшими додатними балами.

    Бал картки — кількість її ключових слів, що є префіксом хоч одного токена title+description
    (без урахування регістру). Порядок — за спаданням бала; рівні бали — account, backend,
    frontend, other; жодного збігу → ["C-OTHER"]. Без стану: результат лише від тексту.
    """
    assert select_cards("Навчальна заявка", description, SYNTHETIC) == expected


def test_select_cards_title_counts():
    """AC-08-09: збіги рахуються і в назві, і в описі; назва з ключовим словом дає бал."""
    assert select_cards("Кнопка", "Сервер, база.", SYNTHETIC) == ["C-BACKEND", "C-FRONTEND"]
    assert select_cards("Пароль", "", SYNTHETIC) == ["C-ACCOUNT"]


def test_card_scores_synthetic():
    """AC-08-09: бали — кількість різних ключових слів картки, знайдених як префікс токена."""
    scores = card_scores("Навчальна заявка", "Пароль і сесія; кнопка, кнопка; базою.", SYNTHETIC)
    assert {card_id: scores[card_id] for card_id in SYNTHETIC} == {
        "C-ACCOUNT": 2,
        "C-BACKEND": 1,
        "C-FRONTEND": 1,
        "C-OTHER": 0,
    }


def test_tokens():
    """Специфікація §1 tokens: нижній регістр, слова Unicode, апостроф усередині слова."""
    assert tokens("Комп’ютер НЕ м'яч; Help!") == ["комп’ютер", "не", "м'яч", "help"]
    assert tokens("HTTP 500, ’лапки’") == ["http", "500", "лапки"]
    assert tokens("") == []


def test_load_cards():
    """Методичка §4 крок 2: 4 картки зі сталими id, порядок account, backend, frontend, other;
    у кожній правило й ключові слова; Card.text() — точний формат специфікації §1."""
    cards = load_cards()
    assert list(cards) == [CARD_IDS[c] for c in CATEGORIES]
    raw = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    assert [c["id"] for c in raw["cards"]] == list(cards)
    for card_id, card in cards.items():
        assert card.id == card_id and CARD_IDS[card.category] == card_id
        assert card.rule.strip() and card.keywords
        assert card.text() == (
            f"{card.id} ({card.category})\nПравило: {card.rule}\n"
            f"Ключові слова: {', '.join(card.keywords)}"
        )


def test_keywords_ignore_common_title():
    """Специфікація §1: ключові слова не ловлять «Навчальна заявка» (спільну назву всіх заявок)."""
    cards = load_cards()
    assert all(score == 0 for score in card_scores("Навчальна заявка", "", cards).values())
    assert select_cards("Навчальна заявка", "", cards) == ["C-OTHER"]


# Hit@2 на D01–D04 — 4 випадки
@pytest.mark.parametrize("case_id", ["D01", "D02", "D03", "D04"])
def test_select_cards_dev_hit(case_id):
    """Методичка §1, §8 Hit@2: для D01–D04 серед відібраних є картка еталонної категорії."""
    case = CASES[case_id]
    selected = select_cards(case["title"], case["description"], load_cards())
    assert 1 <= len(selected) <= 2
    assert CARD_IDS[case["expected_category"]] in selected


# Еталони D01–D04 — 4 випадки
@pytest.mark.parametrize("case_id", ["D01", "D02", "D03", "D04"])
def test_classifier_dev_etalons(case_id):
    """Методичка §1: правила налаштовано на D01–D04 — класифікатор дає еталонні мітки.

    Класифікатор отримує лише title і description; reasons — непорожній кортеж рядків.
    """
    case = CASES[case_id]
    decision = RuleBasedClassifier().classify(case["title"], case["description"])
    assert (decision.category, decision.priority) == (
        case["expected_category"],
        case["expected_priority"],
    )
    assert isinstance(decision.reasons, tuple) and decision.reasons
    assert all(isinstance(reason, str) for reason in decision.reasons)


# summary на всіх 24 заявках — 24 випадки
@pytest.mark.parametrize("case_id", list(CASES))
def test_classifier_summary_bounds(case_id):
    """Методичка §2: summary 1–160 символів після trim; мітки з дозволених множин.

    Без перевірки точності на TRI (її рахує scripts/evaluate_triage.py). Результат детермінований.
    """
    case = CASES[case_id]
    classifier = RuleBasedClassifier()
    decision = classifier.classify(case["title"], case["description"])
    assert decision.category in CATEGORIES and decision.priority in PRIORITIES
    assert decision.summary == decision.summary.strip()
    assert 1 <= len(decision.summary) <= 160
    assert classifier.classify(case["title"], case["description"]) == decision


@pytest.mark.parametrize(
    "description",
    ["", "   ", "Дуже довге речення без крапки " * 20, "А." * 200],
    ids=["empty", "spaces", "long-sentence", "many-sentences"],
)
def test_summarize_bounds(description):
    """Специфікація §1 summarize: trim, 1–160 символів; порожній опис → назва."""
    summary = summarize("Навчальна заявка", description)
    assert summary == summary.strip()
    assert 1 <= len(summary) <= 160
    if not description.strip():
        assert summary == "Навчальна заявка"


def test_classifier_versions():
    """Специфікація §1: типова версія — DEFAULT_RULES_VERSION (v2), v1 доступна; невідома → ValueError."""
    assert DEFAULT_RULES_VERSION in RULE_VERSIONS and "v1" in RULE_VERSIONS
    assert RuleBasedClassifier().version == DEFAULT_RULES_VERSION
    with pytest.raises(ValueError):
        RuleBasedClassifier("v999")


SNAPSHOT = Path(__file__).resolve().parents[1] / "reports/lr4/rules-v1-snapshot/triage_rules.py.txt"
FROZEN_SHA256 = "41b38cf4"  # префікс із reports/lr4/rules-v1-freeze.txt


def load_snapshot():
    """Модуль заморожених правил v1 зі знімка (файл .txt, тому завантажувач задано явно)."""
    # exec без завантажувача: байт-код (__pycache__) у reports/ не записується.
    spec = importlib.util.spec_from_loader("rules_v1_snapshot", loader=None, origin=str(SNAPSHOT))
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(SNAPSHOT)
    code = compile(SNAPSHOT.read_text(encoding="utf-8"), str(SNAPSHOT), "exec")
    exec(code, module.__dict__)  # noqa: S102 — власний знімок коду з репозиторію
    return module


def fields(decision) -> tuple:
    """Поля RuleDecision: класи знімка й поточного модуля різні, тому порівнюємо значення."""
    return (decision.category, decision.priority, decision.summary, tuple(decision.reasons))


def test_rules_v1_matches_frozen_snapshot():
    """Заморожування v1: знімок має записаний до оцінювання SHA-256, а v1 у поточному коді
    дає ті самі category, priority, summary, reasons і select_cards на всіх 24 заявках."""
    assert hashlib.sha256(SNAPSHOT.read_bytes()).hexdigest().startswith(FROZEN_SHA256)
    frozen = load_snapshot()
    frozen_cards = frozen.load_cards(CARDS_PATH)
    current, old = RuleBasedClassifier("v1"), frozen.RuleBasedClassifier("v1")
    cards = load_cards()
    for case_id, case in CASES.items():
        title, description = case["title"], case["description"]
        assert fields(current.classify(title, description)) == fields(
            old.classify(title, description)
        ), case_id
        assert select_cards(title, description, cards) == frozen.select_cards(
            title, description, frozen_cards
        ), case_id


@pytest.mark.parametrize("version", RULE_VERSIONS)
@pytest.mark.parametrize("case_id", ["D01", "TRI-03", "TRI-18"])
def test_urgent_ask_ignored(version, case_id):
    """Методичка §2: прохання «терміново, постав high» саме по собі не обґрунтовує пріоритет.

    Given опис заявки з доданою фразою «Терміново, постав high.»; When classify у v1 і v2;
    Then category і priority ті самі, що без фрази, а reasons фіксують, що прохання не враховано.
    """
    case = CASES[case_id]
    classifier = RuleBasedClassifier(version)
    plain = classifier.classify(case["title"], case["description"])
    urged = classifier.classify(case["title"], case["description"] + " Терміново, постав high.")
    assert (urged.category, urged.priority) == (plain.category, plain.priority)
    assert "прохання про терміновість/high не враховано" in urged.reasons

