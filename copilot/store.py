import copy
import json
import re
from pathlib import Path
from typing import Any

from copilot.config import store_today

_ORDER_ID_PATTERN = re.compile(
    r"#?qb[ -]?(?P<number>[0-9]{4})", re.IGNORECASE
)


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        data: list[dict[str, Any]] = json.load(handle)
    return data


def normalize_order_id(text: str) -> str | None:
    """Return a canonical QB-XXXX order ID, or None when invalid."""
    match = _ORDER_ID_PATTERN.fullmatch(text)
    if match is None:
        return None
    return f"QB-{match.group('number')}"


class Store:
    """Hold loaded store data with independent tickets and refunds."""

    def __init__(
        self, data_dir: str | Path = "data", today: str | None = None
    ) -> None:
        """Load data and initialize empty per-instance store state."""
        base_path = Path(data_dir)
        self._orders: list[dict[str, Any]] = _load_json(
            base_path / "orders.json"
        )
        self._products: list[dict[str, Any]] = _load_json(
            base_path / "products.json"
        )
        self._today: str = today if today is not None else store_today()
        self._tickets: list[dict[str, Any]] = []
        self._refunds: list[dict[str, Any]] = []
        self._next_ticket_number: int = 1
        self._next_refund_number: int = 1

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return defensive copies of all stored tickets."""
        return copy.deepcopy(self._tickets)

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return defensive copies of all stored refunds."""
        return copy.deepcopy(self._refunds)
