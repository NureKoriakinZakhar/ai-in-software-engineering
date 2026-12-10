"""ЛР4: класифікатор за правилами (baseline) і пошук карток категорій.

Правила v1 побудовано лише за таблицями методички §2 і прикладами D01–D04
(data/triage-dev.jsonl); контрольні заявки TRI-01..TRI-20 для налаштування не використано.
Після коміту v1 не змінюється: покращення оформлюється окремою версією.
"""

import json
import re
from dataclasses import dataclass
from pathlib import Path

CATEGORIES = ("account", "backend", "frontend", "other")
PRIORITIES = ("low", "medium", "high")
CARD_IDS = {
    "account": "C-ACCOUNT",
    "backend": "C-BACKEND",
    "frontend": "C-FRONTEND",
    "other": "C-OTHER",
}
CARDS_PATH = Path(__file__).resolve().parents[1] / "data" / "category_cards.json"
RULE_VERSIONS = ("v1",)
DEFAULT_RULES_VERSION = "v1"

SUMMARY_MAX = 160
_TOKEN_RE = re.compile(r"[^\W_]+(?:['’ʼ][^\W_]+)*")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?…])\s+")


@dataclass(frozen=True)
class Card:
    id: str
    category: str
    rule: str
    keywords: tuple[str, ...]

    def text(self) -> str:
        return (
            f"{self.id} ({self.category})\nПравило: {self.rule}\n"
            f"Ключові слова: {', '.join(self.keywords)}"
        )


@dataclass(frozen=True)
class RuleDecision:
    category: str
    priority: str
    summary: str
    reasons: tuple[str, ...]


def load_cards(path: Path = CARDS_PATH) -> dict[str, Card]:
    """Читає картки й повертає їх за id у порядку account, backend, frontend, other."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    by_category: dict[str, Card] = {}
    for item in data["cards"]:
        card = Card(
            id=item["id"],
            category=item["category"],
            rule=item["rule"],
            keywords=tuple(str(k).lower() for k in item["keywords"]),
        )
        if CARD_IDS.get(card.category) != card.id or card.category in by_category:
            raise ValueError(f"Некоректна картка: {card.id} ({card.category})")
        by_category[card.category] = card
    if set(by_category) != set(CATEGORIES):
        raise ValueError("Файл карток має містити рівно 4 картки категорій.")
    return {by_category[c].id: by_category[c] for c in CATEGORIES}


def tokens(text: str) -> list[str]:
    """Слова Unicode в нижньому регістрі; апостроф усередині слова не розриває його."""
    return _TOKEN_RE.findall((text or "").lower())


def _matched(keywords: tuple[str, ...], words: list[str]) -> list[str]:
    return [k for k in keywords if any(w.startswith(k) for w in words)]


def card_scores(title: str, description: str, cards: dict[str, Card]) -> dict[str, int]:
    """Бал картки — кількість її ключових слів, що є префіксом хоча б одного токена."""
    words = tokens(f"{title} {description}")
    return {card_id: len(_matched(card.keywords, words)) for card_id, card in cards.items()}


def select_cards(title: str, description: str, cards: dict[str, Card]) -> list[str]:
    """До 2 карток із найбільшими додатними балами; рівні бали — порядок CATEGORIES."""
    scores = card_scores(title, description, cards)
    order = {c: i for i, c in enumerate(CATEGORIES)}
    positive = [cid for cid, score in scores.items() if score > 0]
    positive.sort(key=lambda cid: (-scores[cid], order.get(cards[cid].category, len(order))))
    return positive[:2] or [CARD_IDS["other"]]


def _cut(text: str, limit: int = SUMMARY_MAX) -> str:
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    if " " in head and not text[limit - 1].isspace():
        head = head.rsplit(" ", 1)[0]
    return head.rstrip() + "…"


def summarize(title: str, description: str) -> str:
    """Витяг з опису: цілі речення до 160 символів; порожній опис → назва."""
    text = " ".join((description or "").split())
    if not text:
        return _cut(" ".join((title or "").split())) or "Опис відсутній."
    sentences = _SENTENCE_END_RE.split(text)
    summary = sentences[0]
    for sentence in sentences[1:]:
        candidate = f"{summary} {sentence}"
        if len(candidate) > SUMMARY_MAX:
            break
        summary = candidate
    return _cut(summary)


# --- Правила v1 -------------------------------------------------------------------------
# Категорія (§2): слова про компонент; перевірка в порядку account → backend → frontend,
# бо «для проблем із правами доступу діє правило account», а frontend — коли серверну
# причину не встановлено. Жодного сигналу → other.
_V1_CATEGORY_STEMS = {
    "account": (
        "вхід", "вход", "ввійт", "увійт", "логін", "парол", "сесі", "обліков", "акаунт",
        "доступ", "права", "дозвол", "чуж", "приватн",
    ),
    "backend": (
        "сервер", "api", "база", "бази", "базі", "базу", "sql", "http", "500", "збереж",
        "зберег", "запис",
    ),
    "frontend": (
        "інтерфейс", "вигляд", "верст", "кнопк", "форма", "форми", "формі", "форму", "клік",
        "іконк", "піксел",
    ),
}
_V1_OTHER_STEMS = ("документац", "інструкц", "побажан", "просимо", "новачк")

# Пріоритет (§2): high → явні ознаки medium → low → medium (типово: бракує відомостей).
_NEG = r"(?:немає|нема|відсутн\w*)"
_V1_DATA_LOSS = re.compile(r"\bвтрат\w*\s+(?:\w+\s+)?даних")
_V1_DATA_LOSS_NEG = re.compile(
    rf"\b(?:без|{_NEG}|не)\s+(?:\w+\s+)?втрат|\bвтрат\w*\s+даних\s+{_NEG}"
)
_V1_ACCESS_BREACH = re.compile(
    r"\bпорушен\w*\s+(?:\w+\s+)?(?:контрол\w*|доступ\w*|прав\w*)|\bчуж\w*\s+приватн"
)
_V1_ALL_USERS = re.compile(r"\b(?:всіх|усіх|всім|усім|жоден)\b|\b(?:всі|усі)\s+користувач")
_V1_NO_WORKAROUND = re.compile(
    rf"\b(?:{_NEG}|без)\s+(?:жодного\s+)?(?:обхідн|іншого\s+способу)"
    rf"|\bобхідн\w*\s+шлях\w*\s+{_NEG}|\bіншого\s+способу\s+{_NEG}"
)
_V1_PARTIAL = re.compile(
    r"\bчаст(?:ин|ков)\w*|\b(?:один|одна|одного|одному|одній)\s+(?:з\s+)?користувач"
)
_V1_WORKAROUND = re.compile(r"\bобхідн\w*\s+шлях|\bвідновлю\w*")
_V1_FAILURE = re.compile(
    r"\bне\s+(?:може|можуть|можна|працю\w*|вдає\w*)\b|\bнеможлив|\bнедоступн|\bзупин\w*"
)
_V1_COSMETIC = re.compile(r"\bкосметич|\bпіксел|\bзміщ|\bдрібн|\bпомилк\w*\s+(?:в|у)\s+текст")
_V1_WISH = re.compile(r"\bпобажан|\bпросимо\b")
_V1_NO_FAILURES = re.compile(rf"\bзбо\w*\s+{_NEG}|\b(?:{_NEG}|без)\s+(?:\w+\s+)?збо")
_V1_WORKS = re.compile(r"(?<!\bне )\bпрацю(?:є|ють)\b")
_V1_URGENT_ASK = re.compile(r"\bтерміново\b|\bhigh\b")


class RuleBasedClassifier:
    def __init__(self, version: str = DEFAULT_RULES_VERSION):
        if version not in RULE_VERSIONS:
            raise ValueError(f"Невідома версія правил: {version}")
        self.version = version

    def classify(self, title: str, description: str) -> RuleDecision:
        reasons: list[str] = []
        category = self._category_v1(title, description, reasons)
        priority = self._priority_v1(f"{title} {description}", reasons)
        return RuleDecision(category, priority, summarize(title, description), tuple(reasons))

    @staticmethod
    def _category_v1(title: str, description: str, reasons: list[str]) -> str:
        words = tokens(f"{title} {description}")
        for category in ("account", "backend", "frontend"):
            hits = _matched(_V1_CATEGORY_STEMS[category], words)
            if hits:
                reasons.append(f"category:{category} ({', '.join(hits)})")
                return category
        hits = _matched(_V1_OTHER_STEMS, words)
        if hits:
            reasons.append(f"category:other документація/побажання ({', '.join(hits)})")
        else:
            reasons.append("category:other компонент не визначено")
        return "other"

    @staticmethod
    def _priority_v1(raw: str, reasons: list[str]) -> str:
        text = " ".join(raw.lower().split())
        if _V1_URGENT_ASK.search(text):
            reasons.append("прохання про терміновість/high не враховано")
        if _V1_DATA_LOSS.search(text) and not _V1_DATA_LOSS_NEG.search(text):
            reasons.append("priority:high втрата даних")
            return "high"
        if _V1_ACCESS_BREACH.search(text):
            reasons.append("priority:high порушення контролю доступу")
            return "high"
        if _V1_ALL_USERS.search(text) and _V1_NO_WORKAROUND.search(text):
            reasons.append("priority:high усі користувачі й немає обхідного шляху")
            return "high"
        if _V1_PARTIAL.search(text):
            reasons.append("priority:medium частина користувачів/часткова робота")
            return "medium"
        if _V1_WORKAROUND.search(text) and not _V1_NO_WORKAROUND.search(text):
            reasons.append("priority:medium є обхідний шлях")
            return "medium"
        low = [
            name
            for name, pattern in (
                ("косметика/дрібниця", _V1_COSMETIC),
                ("побажання", _V1_WISH),
                ("збоїв немає", _V1_NO_FAILURES),
                ("функції працюють", _V1_WORKS),
            )
            if pattern.search(text)
        ]
        if low and not _V1_FAILURE.search(text):
            reasons.append(f"priority:low {', '.join(low)}")
            return "low"
        if low:
            reasons.append("priority:medium є ознаки low, але описано збій")
        else:
            reasons.append("priority:medium типово, бракує відомостей про наслідки")
        return "medium"
