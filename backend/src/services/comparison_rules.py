import re
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from itertools import combinations, product

from ..llm.claims import INTERVAL
from ..models.claim import Claim, ClaimModality
from ..models.comparison import FindingKind, FindingOutcome
from ..models.document import Document
from .numeric_constraints import FACTORS, UNIT_GROUPS, Interval, scalar, stored_interval

RULESET_VERSION = "text-numeric-v1"
VISUAL_RULESET_VERSION = "text-visual-v2"
CONSTRAINT_RULESET_VERSION = "text-visual-v3"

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
PHYSICAL_UNITS = {alias: name for name, aliases in UNIT_GROUPS.items() for alias in aliases}
QUALIFIER = re.compile(
    r"[<>≤≥±]|\b(?:от\s+\d|до\s+\d|не\s+(?:менее|более|реже|чаще|раньше|позже)|"
    r"минимум|максимум|приблизительно|около|в\s+пределах)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class NumericClaim:
    claim: Claim
    document: Document
    value: Interval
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


def compare_pair(
    left: NumericClaim, right: NumericClaim, on_date: date, *, extended: bool = False,
) -> NumericFinding:
    kind = (FindingKind.date_or_duration if left.unit in DURATION_LABELS and right.unit in DURATION_LABELS
            else FindingKind.numeric_value)
    outcome = FindingOutcome.insufficient_data
    left_label = f"{left.value.label()} {DURATION_LABELS.get(left.unit, left.unit)}".strip()
    right_label = f"{right.value.label()} {DURATION_LABELS.get(right.unit, right.unit)}".strip()
    values = f"{left_label} и {right_label.rstrip('.')}"
    a, b = left.value, right.value
    comparable_units = left.unit == right.unit
    if extended and not comparable_units and left.unit in FACTORS and right.unit in FACTORS:
        left_dimension, left_factor = FACTORS[left.unit]
        right_dimension, right_factor = FACTORS[right.unit]
        comparable_units = left_dimension == right_dimension
        if comparable_units:
            a, b = a.scaled(left_factor), b.scaled(right_factor)
    bounded = any(value.lower != value.upper for value in (a, b))
    if left.condition != right.condition:
        code = "different_conditions"
        explanation = "Условия применения различаются или указаны только в одном источнике. Нужно проверить, относятся ли требования к одному случаю."
    elif left.claim.modality != right.claim.modality:
        code = "different_modalities"
        explanation = "Источники по-разному задают обязательность требования. Нужно уточнить, как эти формулировки применяются вместе."
    elif a != b and left.claim.modality in (ClaimModality.permitted, ClaimModality.prohibited):
        code = "different_allowed_or_prohibited_values"
        explanation = "Указаны разные разрешённые или запрещённые значения. Нужно проверить, могут ли оба требования действовать одновременно."
    elif not comparable_units:
        kind = FindingKind.measurement_units
        code = "different_units"
        explanation = f"Указаны значения {values}. Для сравнения нужна проверка единиц и их пересчёта."
    elif left.has_qualifier or right.has_qualifier:
        code = "qualified_values"
        explanation = "В цитате есть предел, допуск или приблизительное значение. Нужно проверить область допустимых значений."
    elif a != b and (
        left.document.supersedes_id == right.document.id or right.document.supersedes_id == left.document.id
    ):
        code = "confirmed_revision_change"
        outcome = FindingOutcome.revision_changed
        explanation = f"Документы связаны как заменённая и новая редакции. Значения в редакциях различаются — {values}."
    elif not active_on(left.document, on_date) or not active_on(right.document, on_date):
        code = "outside_effective_period"
        explanation = "Указанный период действия одной из редакций не включает дату анализа."
    elif a == b:
        code = "same_numeric_value"
        outcome = FindingOutcome.compatible
        if bounded or left.unit != right.unit:
            explanation = f"Требования эквивалентны при одинаковых найденных условиях: {values}."
        else:
            explanation = f"Для одного параметра при одинаковых найденных условиях указано одно значение — {left_label.rstrip('.')}."
    elif bounded:
        if a.disjoint(b):
            code = "disjoint_numeric_intervals"
            outcome = FindingOutcome.conflict
            explanation = f"Допустимые значения для одного параметра не пересекаются: {values}."
        else:
            code = "overlapping_numeric_intervals"
            explanation = f"Допустимые значения пересекаются, но границы различаются: {values}. Нужна проверка экспертом."
    else:
        code = "different_numeric_values"
        outcome = FindingOutcome.conflict
        explanation = f"Для одного параметра при одинаковых найденных условиях указаны разные значения — {values}."
    return NumericFinding(left.claim.id, right.claim.id, kind, outcome, code, explanation)


def compare_claims(
    rows: Iterable[tuple[Claim, Document]], on_date: date, *, extended: bool = False,
) -> Iterator[NumericFinding]:
    groups: dict[tuple[str, str, str], dict[int, list[NumericClaim]]] = defaultdict(lambda: defaultdict(list))
    seen = set()
    for claim, document in rows:
        unit = normalize(claim.unit)
        explicit_interval = stored_interval(claim.value) if extended else None
        if explicit_interval is None:
            # Numeric strings require a unit so that bare codes are not treated as quantities.
            number = scalar(claim.value, allow_string=bool(unit))
            if number is None:
                continue
            value = Interval(number, number)
        else:
            value = explicit_interval
        entity, attribute = normalize(claim.entity), normalize(claim.attribute)
        if not entity or not attribute:
            continue
        unit = UNITS.get(unit, unit)
        if extended:
            unit = PHYSICAL_UNITS.get(unit, unit)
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
            claim, document, value, unit, condition, explicit_interval is None and bool(QUALIFIER.search(claim.quote)),
        ))

    for by_document in groups.values():
        for left_claims, right_claims in combinations(by_document.values(), 2):
            for left, right in product(left_claims, right_claims):
                yield compare_pair(left, right, on_date, extended=extended)
