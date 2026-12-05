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


def normalize(value: str | None) -> str:
    return " ".join((value or "").casefold().replace("ё", "е").split()).rstrip(".,;:").strip()
