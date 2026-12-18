import copy
import json
import re
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii

_ORDER_ID_PATTERN = re.compile(
    r"#?qb[ -]?(?P<number>[0-9]{4})", re.IGNORECASE
)


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        data: list[dict[str, Any]] = json.load(handle)
    return data


def _mask_phone(phone: str) -> str:
    """Mask a phone number to the first four and last two digits."""
    digits = re.sub(r"\D", "", phone)
    return f"{digits[:4]}-*****{digits[-2:]}"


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

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        """Return the formatted order for an order ID, or None."""
        normalized = normalize_order_id(order_id)
        if normalized is None:
            return None
        for order in self._orders:
            if order["order_id"] == normalized:
                return copy.deepcopy(self._format_order(order))
        return None

    def _format_item(self, item: dict[str, Any]) -> dict[str, Any]:
        product = next(
            product
            for product in self._products
            if product["sku"] == item["sku"]
        )
        return {
            "sku": item["sku"],
            "name": product["name"],
            "category": product["category"],
            "qty": item["qty"],
            "price": item["price"],
            "line_total": item["qty"] * item["price"],
        }

    def _format_order(self, order: dict[str, Any]) -> dict[str, Any]:
        return {
            "order_id": order["order_id"],
            "customer_name": order["customer_name"],
            "phone": _mask_phone(order["phone"]),
            "area": order["area"],
            "note": mask_pii(order["note"]),
            "status": order["status"],
            "placed_on": order["placed_on"],
            "delivered_on": order["delivered_on"],
            "items": [
                self._format_item(item) for item in order["items"]
            ],
            "delivery_fee": order["delivery_fee"],
            "total": order["total"],
        }

    def find_products(self, query: str) -> list[dict[str, Any]]:
        """Return up to five products matching query by name or SKU."""
        if not query:
            return []
        needle = query.lower()
        results: list[dict[str, Any]] = []
        for product in self._products:
            if (
                needle in product["name"].lower()
                or needle in product["sku"].lower()
            ):
                results.append(
                    {
                        "sku": product["sku"],
                        "name": product["name"],
                        "category": product["category"],
                        "price": product["price"],
                        "in_stock": product["in_stock"],
                    }
                )
                if len(results) == 5:
                    break
        return copy.deepcopy(results)

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return defensive copies of all stored tickets."""
        return copy.deepcopy(self._tickets)

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return defensive copies of all stored refunds."""
        return copy.deepcopy(self._refunds)
