import re

_ORDER_ID_PATTERN = re.compile(
    r"#?qb[ -]?(?P<number>[0-9]{4})", re.IGNORECASE
)


def normalize_order_id(text: str) -> str | None:
    """Return a canonical QB-XXXX order ID, or None when invalid."""
    match = _ORDER_ID_PATTERN.fullmatch(text)
    if match is None:
        return None
    return f"QB-{match.group('number')}"
