import copy
import json
import re
from datetime import date
from pathlib import Path
from typing import Any

from copilot.config import store_today
from copilot.safety import mask_pii

_ORDER_ID_PATTERN = re.compile(
    r"#?qb[ -]?(?P<number>[0-9]{4})", re.IGNORECASE
)
_ALLOWED_REFUND_REASONS: frozenset[str] = frozenset(
    {
        "damaged",
        "wrong_item",
        "missing",
        "expired",
        "not_working",
        "changed_mind",
    }
)
_REFUND_REASONS_BY_CATEGORY: dict[str, frozenset[str]] = {
    "fresh": frozenset({"damaged", "wrong_item", "missing", "expired"}),
    "grocery": frozenset(
        {
            "damaged",
            "wrong_item",
            "missing",
            "expired",
            "changed_mind",
        }
    ),
    "household": frozenset(
        {"damaged", "wrong_item", "missing", "changed_mind"}
    ),
    "electronics": frozenset(
        {"damaged", "wrong_item", "missing", "not_working"}
    ),
}
_FRESH_REFUND_MAX_DAYS = 1
_OTHER_REFUND_MAX_DAYS = 7
_TICKET_CATEGORIES: frozenset[str] = frozenset(
    {
        "order_status",
        "refund",
        "delivery_problem",
        "product_question",
        "complaint",
        "other",
    }
)
_TICKET_PRIORITIES: frozenset[str] = frozenset(
    {"low", "normal", "high", "urgent"}
)
_TICKET_SUMMARY_MAX_LENGTH = 200


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open("r", encoding="utf-8") as handle:
        data: list[dict[str, Any]] = json.load(handle)
    return data


def _mask_phone(phone: str) -> str:
    """Mask a phone number to the first four and last two digits."""
    digits = re.sub(r"\D", "", phone)
    return f"{digits[:4]}-*****{digits[-2:]}"


def _normalize_reason(reason: str) -> str:
    """Normalize a refund reason to lowercase underscores."""
    return reason.lower().replace(" ", "_").replace("-", "_")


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

    def check_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, object]:
        """Return refund eligibility, amount and message without mutation."""
        decision = self._evaluate_refund(order_id, sku, reason)
        return {
            "eligible": decision["eligible"],
            "amount": decision["amount"],
            "message": decision["message"],
        }

    def _evaluate_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, Any]:
        normalized_order_id = normalize_order_id(order_id)
        normalized_reason = _normalize_reason(reason)
        canonical_sku: str | None = None

        def result(
            eligible: bool, amount: int, message: str
        ) -> dict[str, Any]:
            return {
                "eligible": eligible,
                "amount": amount,
                "message": message,
                "order_id": normalized_order_id,
                "sku": canonical_sku,
                "reason": normalized_reason,
            }

        if normalized_order_id is None:
            return result(False, 0, "Order not found.")
        order = next(
            (
                candidate
                for candidate in self._orders
                if candidate["order_id"] == normalized_order_id
            ),
            None,
        )
        if order is None:
            return result(False, 0, "Order not found.")
        if order["status"] != "delivered":
            return result(False, 0, "Order is not delivered.")
        item = next(
            (
                candidate
                for candidate in order["items"]
                if candidate["sku"].lower() == sku.lower()
            ),
            None,
        )
        if item is None:
            return result(False, 0, "Item is not in this order.")
        canonical_sku = item["sku"]
        if normalized_reason not in _ALLOWED_REFUND_REASONS:
            return result(False, 0, "Refund reason is not allowed.")
        product = next(
            (
                candidate
                for candidate in self._products
                if candidate["sku"] == canonical_sku
            ),
            None,
        )
        if product is None:
            return result(False, 0, "Product not found.")
        allowed_reasons = _REFUND_REASONS_BY_CATEGORY.get(
            product["category"], frozenset()
        )
        if normalized_reason not in allowed_reasons:
            return result(
                False,
                0,
                "Refund reason does not match the product category.",
            )
        already_refunded = any(
            refund["order_id"] == normalized_order_id
            and refund["sku"] == canonical_sku
            for refund in self._refunds
        )
        if already_refunded:
            return result(False, 0, "This item line was already refunded.")
        if order["delivered_on"] is None:
            return result(False, 0, "Order has no delivery date.")
        delivered_on = date.fromisoformat(order["delivered_on"])
        elapsed_days = (
            date.fromisoformat(self._today) - delivered_on
        ).days
        max_days = (
            _FRESH_REFUND_MAX_DAYS
            if product["category"] == "fresh"
            else _OTHER_REFUND_MAX_DAYS
        )
        if elapsed_days < 0 or elapsed_days > max_days:
            return result(
                False,
                0,
                "Refund request is outside the permitted time window.",
            )
        amount = item["qty"] * item["price"]
        return result(True, amount, "Refund is eligible.")

    def issue_refund(
        self, order_id: str, sku: str, reason: str
    ) -> dict[str, object]:
        """Issue a refund for an eligible order item line."""
        decision = self._evaluate_refund(order_id, sku, reason)
        if not decision["eligible"]:
            return {"ok": False, "error": decision["message"]}
        refund_id = f"RF-{self._next_refund_number:04d}"
        self._refunds.append(
            {
                "refund_id": refund_id,
                "order_id": decision["order_id"],
                "sku": decision["sku"],
                "reason": decision["reason"],
                "amount": decision["amount"],
            }
        )
        self._next_refund_number += 1
        return {
            "ok": True,
            "refund_id": refund_id,
            "amount": decision["amount"],
        }

    def create_ticket(
        self,
        summary: str,
        category: str,
        priority: str,
        order_id: str | None = None,
    ) -> dict[str, object]:
        """Create a validated support ticket and return its ticket ID."""
        if not 1 <= len(summary) <= _TICKET_SUMMARY_MAX_LENGTH:
            return {
                "ok": False,
                "error": "Ticket summary must be 1 to 200 characters.",
            }
        if category not in _TICKET_CATEGORIES:
            return {"ok": False, "error": "Invalid ticket category."}
        if priority not in _TICKET_PRIORITIES:
            return {"ok": False, "error": "Invalid ticket priority."}
        normalized_order_id: str | None = None
        if order_id is not None:
            normalized_order_id = normalize_order_id(order_id)
            if normalized_order_id is None or not any(
                order["order_id"] == normalized_order_id
                for order in self._orders
            ):
                return {"ok": False, "error": "Order not found."}
        ticket_id = f"T-{self._next_ticket_number:04d}"
        self._tickets.append(
            {
                "ticket_id": ticket_id,
                "summary": summary,
                "category": category,
                "priority": priority,
                "order_id": normalized_order_id,
            }
        )
        self._next_ticket_number += 1
        return {"ok": True, "ticket_id": ticket_id}

    def list_tickets(self) -> list[dict[str, Any]]:
        """Return defensive copies of all stored tickets."""
        return copy.deepcopy(self._tickets)

    def list_refunds(self) -> list[dict[str, Any]]:
        """Return defensive copies of all stored refunds."""
        return copy.deepcopy(self._refunds)
