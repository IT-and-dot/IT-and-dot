import re
from decimal import Decimal

from ..services.numeric_constraints import SCALAR_NUMBER, UNIT_GROUPS

# Match explicit parameter names and a small set of scope labels. Other wording
# remains available as source text without a guessed parameter or object.
PARAMETER = re.compile(
    r"(?P<parameter>давление|температура|зазор|диаметр|длина|ширина|высота|толщина|масса|влажность)"
    r"(?:\s+(?P<scope>на\s+входе|на\s+выходе|между\s+[а-яё-]+\s+и\s+[а-яё-]+))?"
    r"(?:\s+(?:долж(?:ен|на|но)\s+(?:быть|составлять)|установлен[ао]?))?"
    r"\s*(?:[:=—–]\s*|\t+\s*|\s+)(?P<quantity>\S.*)", re.I,
)
ALIASES = {alias.lower(): canonical for canonical, aliases in UNIT_GROUPS.items() for alias in aliases}
UNIT = "|".join(re.escape(alias) for alias in sorted(ALIASES, key=len, reverse=True))
NUMBER = SCALAR_NUMBER.pattern
QUANTITY = re.compile(
    rf"(?:от\s+(?P<lower>{NUMBER})(?:\s*(?P<left_unit>{UNIT}))?\s+до\s+(?P<upper>{NUMBER})"
    rf"|(?P<limit>не\s+(?:более|менее)|≥|≤)?\s*(?P<point>{NUMBER})"
    rf"(?:\s*±\s*(?P<tolerance>{NUMBER}))?)\s*(?P<unit>{UNIT})\.?",
    re.I,
)
CONDITION = re.compile(r"(?:,\s*|\s+)(?P<condition>(?:при|если|кроме|за\s+исключением)\s+\S.*)", re.I)
LEADING_CONDITION = re.compile(r"^(?P<condition>(?:при|если|кроме|за\s+исключением)\s+[^,]+),\s*", re.I)
RELATED_CONDITION = re.compile(
    r"^Это требование (?:действует|применяется) (?:только )?((?:при|если|кроме|за исключением)\s+.+)$", re.I,
)


def conditions_for(quote: str, following: str) -> tuple[str, str | None]:
    leading = LEADING_CONDITION.match(quote)
    clause = quote[leading.end():] if leading else quote
    trailing = CONDITION.search(clause)
    if trailing:
        clause = clause[:trailing.start()]
    conditions = [match["condition"] for match in (leading, trailing) if match]
    if related := RELATED_CONDITION.fullmatch(following.rstrip(".!?")):
        conditions.append(related[1])
    return clause.strip(), "; ".join(conditions) if conditions else None


def extract_quantity(clause: str) -> tuple[str, str, str, int | str | dict] | None:
    parameter = PARAMETER.fullmatch(clause)
    if parameter is None:
        return None
    quantity = QUANTITY.fullmatch(parameter["quantity"].rstrip("!?"))
    if quantity is None:
        return None
    unit = ALIASES[quantity["unit"].lower()]
    if quantity["left_unit"] and ALIASES[quantity["left_unit"].lower()] != unit:
        return None

    def number(group: str) -> Decimal:
        return Decimal(quantity[group].replace(",", "."))

    if quantity["lower"] is not None:
        lower, upper = number("lower"), number("upper")
    else:
        point = number("point")
        limit = " ".join((quantity["limit"] or "").lower().split())
        if quantity["tolerance"] is not None:
            tolerance = number("tolerance")
            if tolerance < 0 or limit:
                return None
            lower, upper = point - tolerance, point + tolerance
        elif limit in {"не более", "≤"}:
            lower, upper = None, point
        elif limit:
            lower, upper = point, None
        else:
            value = int(point) if point == point.to_integral_value() else quantity["point"].replace(",", ".")
            return parameter["scope"] or "без уточнения", parameter["parameter"], unit, value
    if lower is not None and upper is not None and lower > upper:
        return None
    return parameter["scope"] or "без уточнения", parameter["parameter"], unit, {
        "type": "closed_interval", "lower": None if lower is None else str(lower),
        "upper": None if upper is None else str(upper),
    }
