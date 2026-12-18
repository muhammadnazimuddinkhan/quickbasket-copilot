import re

_CARD_PATTERN = re.compile(r"(?<!\d)\d{4}(?:[ -]?\d{4}){3}(?!\d)")
_CNIC_PATTERN = re.compile(r"(?<!\d)\d{5}-\d{7}-\d(?!\d)")
_EMAIL_PATTERN = re.compile(
    r"(?<![A-Za-z0-9._%+-])"
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
    r"(?!\w)"
)
_PHONE_PATTERN = re.compile(
    r"(?<!\d)(?:"
    r"\+92[ -]?3\d{2}[ -]?\d{7}"
    r"|03\d{2}[ -]\d{7}"
    r"|03\d{9}"
    r")(?!\d)"
)

_PII_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (_CARD_PATTERN, "[CARD]"),
    (_CNIC_PATTERN, "[CNIC]"),
    (_EMAIL_PATTERN, "[EMAIL]"),
    (_PHONE_PATTERN, "[PHONE]"),
)


def mask_pii(text: str) -> str:
    """Replace personal data in text with the R5 privacy labels."""
    masked = text
    for pattern, label in _PII_PATTERNS:
        masked = pattern.sub(label, masked)
    return masked
