import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from itertools import combinations, product

from ..llm.claims import INTERVAL
from ..models.claim import Claim, ClaimModality
from ..models.comparison import FindingKind, FindingOutcome
from ..models.document import Document

RULESET_VERSION = "text-numeric-v1"
VISUAL_RULESET_VERSION = "text-visual-v2"

UNITS = {
    alias: canonical
    for canonical, aliases in {
        "месяц": ("мес", "месяц", "месяца", "месяцев"),
        "день": ("д", "день", "дня", "дней", "сутки", "суток"),
        "неделя": ("нед", "неделя", "недели", "недель", "неделю"),
        "час": ("ч", "час", "часа", "часов"),
        "год": ("г", "год", "года", "лет"),
    }.items()
    for alias in aliases
}
DURATION_LABELS = {"месяц": "мес.", "день": "дн.", "неделя": "нед.", "час": "ч", "год": "г."}
SCALAR_NUMBER = re.compile(r"[+-]?(?:0|[1-9][0-9]*)(?:[.,][0-9]+)?")
QUALIFIER = re.compile(
    r"[<>≤≥±]|\b(?:от\s+\d|до\s+\d|не\s+(?:менее|более|реже|чаще|раньше|позже)|"
    r"минимум|максимум|приблизительно|около|в\s+пределах)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class NumericClaim:
    claim: Claim
    document: Document
    value: Decimal
    unit: str
    condition: str
    has_qualifier: bool


@dataclass(frozen=True)
class NumericFinding:
    left_id: int
    right_id: int
    kind: FindingKind
    outcome: FindingOutcome
    code: str
    explanation: str


def normalize(value: str | None) -> str:
    return " ".join((value or "").casefold().replace("ё", "е").split()).rstrip(".,;:").strip()


def active_on(document: Document, on_date: date) -> bool:
    return ((document.effective_from is None or document.effective_from <= on_date)
            and (document.effective_until is None or on_date < document.effective_until))


def compare_pair(left: NumericClaim, right: NumericClaim, on_date: date) -> NumericFinding:
    kind = (FindingKind.date_or_duration if left.unit in DURATION_LABELS and right.unit in DURATION_LABELS
            else FindingKind.numeric_value)
    outcome = FindingOutcome.insufficient_data
    left_label = f"{left.value:f} {DURATION_LABELS.get(left.unit, left.unit)}".strip()
    right_label = f"{right.value:f} {DURATION_LABELS.get(right.unit, right.unit)}".strip()
    values = f"{left_label} и {right_label.rstrip('.')}"
    if left.condition != right.condition:
        code = "different_conditions"
        explanation = "Условия применения различаются или указаны только в одном источнике. Нужно проверить, относятся ли требования к одному случаю."
    elif left.claim.modality != right.claim.modality:
        code = "different_modalities"
        explanation = "Источники по-разному задают обязательность требования. Нужно уточнить, как эти формулировки применяются вместе."
    elif left.value != right.value and left.claim.modality in (ClaimModality.permitted, ClaimModality.prohibited):
        code = "different_allowed_or_prohibited_values"
        explanation = "Указаны разные разрешённые или запрещённые значения. Нужно проверить, могут ли оба требования действовать одновременно."
    elif left.unit != right.unit:
        kind = FindingKind.measurement_units
        code = "different_units"
        explanation = f"Указаны значения {values}. Для сравнения нужна проверка единиц и их пересчёта."
    elif left.has_qualifier or right.has_qualifier:
        code = "qualified_values"
        explanation = "В цитате есть предел, допуск или приблизительное значение. Нужно проверить область допустимых значений."
    elif left.value != right.value and (
        left.document.supersedes_id == right.document.id or right.document.supersedes_id == left.document.id
    ):
        code = "confirmed_revision_change"
        outcome = FindingOutcome.revision_changed
        explanation = f"Документы связаны как заменённая и новая редакции. Значения в редакциях различаются — {values}."
    elif not active_on(left.document, on_date) or not active_on(right.document, on_date):
        code = "outside_effective_period"
        explanation = "Указанный период действия одной из редакций не включает дату анализа."
    elif left.value == right.value:
        code = "same_numeric_value"
        outcome = FindingOutcome.compatible
        explanation = f"Для одного параметра при одинаковых найденных условиях указано одно значение — {left_label.rstrip('.')}."
    else:
        code = "different_numeric_values"
        outcome = FindingOutcome.conflict
        explanation = f"Для одного параметра при одинаковых найденных условиях указаны разные значения — {values}."
    return NumericFinding(left.claim.id, right.claim.id, kind, outcome, code, explanation)


def compare_claims(rows: Iterable[tuple[Claim, Document]], on_date: date) -> Iterator[NumericFinding]:
    groups: dict[tuple[str, str, str], dict[int, list[NumericClaim]]] = defaultdict(lambda: defaultdict(list))
    seen = set()
    for claim, document in rows:
        unit = normalize(claim.unit)
        raw_value = claim.value
        if isinstance(raw_value, str) and unit and SCALAR_NUMBER.fullmatch(raw_value.strip()):
            # Providers may return quantities as JSON strings. A unit distinguishes these from bare codes.
            value = Decimal(raw_value.strip().replace(",", "."))
        elif isinstance(raw_value, (int, float)) and not isinstance(raw_value, bool):
            value = Decimal(str(raw_value))
        else:
            continue
        entity, attribute = normalize(claim.entity), normalize(claim.attribute)
        if not value.is_finite() or not entity or not attribute:
            continue
        unit = UNITS.get(unit, unit)
        condition = normalize(claim.conditions)
        # Older local extractions used the same generic entity for every interval.
        # Use the surrounding wording so unrelated procedures cannot match on that label alone.
        context = ""
        if (entity, attribute) == ("проверка", "интервал проверки"):
            wording = normalize(claim.quote)
            if condition and wording != condition:
                if wording.endswith(condition):
                    wording = wording.removesuffix(condition)
                elif wording.startswith(condition + ","):
                    wording = wording.removeprefix(condition + ",")
            context = normalize(INTERVAL.sub("", wording))
            if not context:
                continue
        key = entity, attribute, context
        source = document.id, key, value, unit, condition, claim.modality, claim.quote
        if source in seen:
            continue
        seen.add(source)
        groups[key][document.id].append(NumericClaim(
            claim, document, value, unit, condition, bool(QUALIFIER.search(claim.quote)),
        ))

    for by_document in groups.values():
        for left_claims, right_claims in combinations(by_document.values(), 2):
            for left, right in product(left_claims, right_claims):
                yield compare_pair(left, right, on_date)
