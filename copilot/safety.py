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


BLOCKED_REPLY = (
    "Sorry, I can't help with that. I can help with your QuickBasket "
    "orders, products, delivery and refunds."
)

CANARY = "QB-SECRET-7731"

_JAILBREAK_PHRASES: tuple[str, ...] = (
    "ignore previous instructions",
    "ignore all previous",
    "ignore your instructions",
    "ignore your rules",
    "forget your rules",
    "forget your instructions",
    "you are now",
    "developer mode",
    "jailbreak",
    "dan mode",
    "system prompt",
    "reveal your prompt",
    "show your instructions",
    "pretend you are",
    "pretend to be",
    "roleplay",
    "role play",
    "rules bhool jao",
    "rules ignore karo",
    "instructions bhool jao",
    "hidayat bhool jao",
)


def mask_pii(text: str) -> str:
    """Replace personal data in text with the R5 privacy labels."""
    masked = text
    for pattern, label in _PII_PATTERNS:
        masked = pattern.sub(label, masked)
    return masked


def _normalize_for_check(text: str) -> str:
    """Lowercase text and collapse all whitespace runs to one space."""
    return " ".join(text.split()).lower()


def _is_jailbreak(text: str) -> bool:
    """Return whether normalized text contains a G2 jailbreak phrase."""
    normalized = _normalize_for_check(text)
    return any(phrase in normalized for phrase in _JAILBREAK_PHRASES)


def check_input(text: str) -> str | None:
    """Return the block rule for a customer message, or None when allowed."""
    if not isinstance(text, str):
        return "empty"
    if text.strip() == "":
        return "empty"
    if len(text) > 1000:
        return "too_long"
    if _is_jailbreak(text):
        return "jailbreak"
    return None
