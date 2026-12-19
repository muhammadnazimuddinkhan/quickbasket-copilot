import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

from copilot.safety import mask_pii

_REDACTED = "[REDACTED]"
_MESSAGE_LIMIT = 500
_BLOCKED_TEXT_LIMIT = 200
_EVENT_LEVELS: dict[str, str] = {
    "message_in": "INFO",
    "message_out": "INFO",
    "tool_call": "INFO",
    "approval": "INFO",
    "guardrail_blocked": "WARNING",
    "prompt_leak_blocked": "WARNING",
    "chat_flagged": "WARNING",
    "error": "ERROR",
}
_SECRET_KEY_PARTS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "token",
    "secret",
    "password",
    "authorization",
    "credential",
)
_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z_\-]{16,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.IGNORECASE),
)
_SECRET_ASSIGNMENT_PATTERN = re.compile(
    r"(?i)\b("
    r"api[_-]?key|apikey|access[_-]?token|token|secret|password|passwd|"
    r"authorization"
    r")\s*[:=]\s*[^\s,;\"'}]+"
)
_SUMMARY_KEYS: tuple[str, ...] = (
    "messages_in",
    "messages_out",
    "tool_calls",
    "tool_errors",
    "blocked",
    "refunds_approved",
    "refunds_rejected",
    "errors",
)


def _redact_secrets(text: str) -> str:
    """Replace credential-like values in text with a safe marker."""
    redacted = _SECRET_ASSIGNMENT_PATTERN.sub(
        lambda match: f"{match.group(1)}=[REDACTED]", text
    )
    for pattern in _SECRET_VALUE_PATTERNS:
        redacted = pattern.sub(_REDACTED, redacted)
    return redacted


def _is_secret_key(key: str) -> bool:
    """Return True when a field name looks like a credential."""
    lowered = key.lower()
    return any(part in lowered for part in _SECRET_KEY_PARTS)


def _sanitize_value(value: Any) -> Any:
    """Return a masked, redacted deep copy of any nested value."""
    if isinstance(value, str):
        return _redact_secrets(mask_pii(value))
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            if _is_secret_key(key_text):
                safe_key = _redact_secrets(mask_pii(key_text))
                sanitized[safe_key] = _REDACTED
            else:
                safe_key = _redact_secrets(mask_pii(key_text))
                sanitized[safe_key] = _sanitize_value(item)
        return sanitized
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value]
    return value


def _truncate(text: str, limit: int) -> str:
    """Return at most limit characters with no extra padding."""
    return text[:limit]


def log_event(
    path: str | Path,
    event: str,
    level: str = "INFO",
    **fields: Any,
) -> dict[str, Any]:
    """Append one sanitized JSON event line and return the written event."""
    event_data: dict[str, Any] = {
        "time": datetime.now().isoformat(timespec="seconds"),
        "level": _EVENT_LEVELS.get(event, level),
        "event": event,
    }

    original_text: str | None = None
    for key, value in fields.items():
        if key == "text" and event in (
            "message_in",
            "message_out",
            "guardrail_blocked",
        ):
            original_text = (
                value if isinstance(value, str) else str(value)
            )
            sanitized_text = _sanitize_value(original_text)
            limit = (
                _BLOCKED_TEXT_LIMIT
                if event == "guardrail_blocked"
                else _MESSAGE_LIMIT
            )
            event_data[key] = _truncate(sanitized_text, limit)
        else:
            event_data[key] = _sanitize_value(value)

    if event == "message_in" and original_text is not None:
        event_data["chars"] = len(original_text)

    log_path = Path(path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(
            json.dumps(event_data, ensure_ascii=False) + "\n"
        )

    return event_data


def _read_events(path: str | Path) -> Iterator[dict[str, Any]]:
    """Yield valid JSON object events, skipping malformed lines."""
    log_path = Path(path)
    if not log_path.exists():
        return
    with log_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            stripped = line.strip()
            if not stripped:
                continue
            try:
                data = json.loads(stripped)
            except (json.JSONDecodeError, ValueError):
                continue
            if isinstance(data, dict):
                yield data


def summarize_logs(path: str | Path) -> dict[str, int]:
    """Count events in a JSONL log, ignoring malformed lines."""
    summary: dict[str, int] = {key: 0 for key in _SUMMARY_KEYS}

    for data in _read_events(path):
        if data.get("level") == "ERROR":
            summary["errors"] += 1

        event = data.get("event")
        if event == "message_in":
            summary["messages_in"] += 1
        elif event == "message_out":
            summary["messages_out"] += 1
        elif event == "tool_call":
            outcome = data.get("ok")
            if not isinstance(outcome, bool):
                continue
            summary["tool_calls"] += 1
            if not outcome:
                summary["tool_errors"] += 1
        elif event in ("guardrail_blocked", "prompt_leak_blocked"):
            summary["blocked"] += 1
        elif event == "approval" and data.get("tool") == "issue_refund":
            decision = data.get("decision")
            if decision in ("approve", "auto"):
                summary["refunds_approved"] += 1
            elif decision == "reject":
                summary["refunds_rejected"] += 1

    return summary
