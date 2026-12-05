import re
from dataclasses import dataclass
from decimal import Decimal

SCALAR_NUMBER = re.compile(r"[+-]?(?:0|[1-9][0-9]*)(?:[.,][0-9]+)?")
UNIT_GROUPS = {
    "мм": ("мм", "миллиметр", "миллиметра", "миллиметров"),
    "см": ("см", "сантиметр", "сантиметра", "сантиметров"),
    "м": ("м", "метр", "метра", "метров"),
    "па": ("па", "паскаль", "паскаля", "паскалей"),
    "кпа": ("кпа",),
    "мпа": ("мпа",),
    "бар": ("бар", "бара", "баров"),
    "°C": ("°c", "°с"),
    "%": ("%",),
    "грамм": ("г", "грамм", "грамма", "граммов"),
    "кг": ("кг", "килограмм", "килограмма", "килограммов"),
}
FACTORS = {
    "мм": ("length", Decimal("0.001")),
    "см": ("length", Decimal("0.01")),
    "м": ("length", Decimal(1)),
    "па": ("pressure", Decimal(1)),
    "кпа": ("pressure", Decimal(1000)),
    "мпа": ("pressure", Decimal(1000000)),
    "бар": ("pressure", Decimal(100000)),
    "грамм": ("mass", Decimal("0.001")),
    "кг": ("mass", Decimal(1)),
}


def scalar(value: object, *, allow_string: bool = True) -> Decimal | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = Decimal(str(value))
    elif allow_string and isinstance(value, str) and SCALAR_NUMBER.fullmatch(value.strip()):
        number = Decimal(value.strip().replace(",", "."))
    else:
        return None
    return number if number.is_finite() else None


@dataclass(frozen=True)
class Interval:
    lower: Decimal | None
    upper: Decimal | None

    def scaled(self, factor: Decimal) -> "Interval":
        return Interval(
            None if self.lower is None else self.lower * factor,
            None if self.upper is None else self.upper * factor,
        )

    def disjoint(self, other: "Interval") -> bool:
        return ((self.upper is not None and other.lower is not None and self.upper < other.lower)
                or (other.upper is not None and self.lower is not None and other.upper < self.lower))

    def label(self) -> str:
        def number(value: Decimal) -> str:
            return f"{value:f}".replace(".", ",")

        if self.lower is None:
            return f"≤ {number(self.upper)}"
        if self.upper is None:
            return f"≥ {number(self.lower)}"
        if self.lower == self.upper:
            return number(self.lower)
        return f"{number(self.lower)}–{number(self.upper)}"


def stored_interval(value: object) -> Interval | None:
    if not isinstance(value, dict) or set(value) != {"type", "lower", "upper"}:
        return None
    if value["type"] != "closed_interval":
        return None
    lower, upper = scalar(value["lower"]), scalar(value["upper"])
    if (value["lower"] is not None and lower is None) or (value["upper"] is not None and upper is None):
        return None
    if lower is None and upper is None or lower is not None and upper is not None and lower > upper:
        return None
    return Interval(lower, upper)
