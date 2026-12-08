"""Cross-checks between numbers printed on the same bill.

A bill is internally redundant: line items add up to the total, quantity × unit price
gives the amount, and the meter reading difference equals the billed quantity. When
the extracted values do not reconcile, at least one of them was misread, so the
fields involved get a lower confidence and a reason.

Checks only lower confidence. Values that reconcile are not trusted more, because a
model can misread consistently (e.g. copy the same wrong number twice).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

# Caps applied to a field that fails a check: below REVIEW_THRESHOLD, so it is reviewed.
TOTAL_MISMATCH_CAP = 0.5
QUANTITY_MISMATCH_CAP = 0.4


@dataclass(frozen=True)
class LineItem:
    description: str | None
    quantity: float | None
    unit_price: float | None
    amount: float | None


@dataclass(frozen=True)
class CrossCheck:
    line_items: tuple[LineItem, ...] = ()
    meter_previous: float | None = None
    meter_current: float | None = None
    meter_multiplier: float | None = None


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value) if value == value else None  # NaN -> None


def parse_cross_check(raw: Any) -> CrossCheck:
    """Tolerant parser: malformed entries are skipped instead of failing the extraction."""
    if not isinstance(raw, Mapping):
        return CrossCheck()
    items = []
    for item in raw.get("line_items") or []:
        if not isinstance(item, Mapping):
            continue
        description = item.get("description")
        items.append(
            LineItem(
                description=description.strip() or None if isinstance(description, str) else None,
                quantity=_number(item.get("quantity")),
                unit_price=_number(item.get("unit_price")),
                amount=_number(item.get("amount")),
            )
        )
    return CrossCheck(
        line_items=tuple(items),
        meter_previous=_number(raw.get("meter_previous")),
        meter_current=_number(raw.get("meter_current")),
        meter_multiplier=_number(raw.get("meter_multiplier")),
    )


def _close(a: float, b: float, *, absolute: float, relative: float) -> bool:
    return abs(a - b) <= max(absolute, relative * max(abs(a), abs(b)))


def _fmt(value: float) -> str:
    return f"{value:,.2f}".rstrip("0").rstrip(".")


def reconcile(fields: Mapping[str, Any], document_type: str, check: CrossCheck) -> None:
    """Flags `quantity` and `total_amount` in place (objects with `.value` and `.flag()`)."""
    quantity = fields["quantity"]
    total = fields["total_amount"]
    q = _number(quantity.value) if not quantity.issues else None
    t = _number(total.value) if not total.issues else None
    items = check.line_items

    # 1. Line item amounts add up to the total (allow 1 NT$ rounding per line).
    amounts = [i.amount for i in items if i.amount is not None]
    if t is not None and amounts and len(amounts) == len(items):
        subtotal = sum(amounts)
        if not _close(subtotal, t, absolute=max(1.0, len(amounts)), relative=0.0):
            total.flag(f"明細金額加總 {_fmt(subtotal)} 與總額 {_fmt(t)} 不符", TOTAL_MISMATCH_CAP)

    # 2. Quantity × unit price = amount on every line that prints all three.
    for item in items:
        if item.quantity is None or item.unit_price is None or item.amount is None:
            continue
        expected = item.quantity * item.unit_price
        if not _close(expected, item.amount, absolute=1.0, relative=0.01):
            label = item.description or "明細"
            target = quantity if q is not None and _close(item.quantity, q, absolute=0.01, relative=0) else total
            formula = f"{_fmt(item.quantity)} × {_fmt(item.unit_price)}"
            target.flag(f"{label}：{formula} 與金額 {_fmt(item.amount)} 不符", TOTAL_MISMATCH_CAP)

    # 3. The billed quantity appears in the line items.
    quantities = [i.quantity for i in items if i.quantity is not None]
    if q is not None and quantities:
        if document_type == "fuel_statement":
            summed = sum(quantities)
            if not _close(summed, q, absolute=0.01, relative=0.001):
                quantity.flag(f"明細用量加總 {_fmt(summed)} 與用量 {_fmt(q)} 不符", QUANTITY_MISMATCH_CAP)
        elif not any(_close(x, q, absolute=0.01, relative=0.001) for x in quantities):
            quantity.flag(f"用量與明細中的用量 {_fmt(quantities[0])} 不符", QUANTITY_MISMATCH_CAP)

    # 4. Meter readings: (current - previous) × multiplier = quantity.
    if q is not None and check.meter_previous is not None and check.meter_current is not None:
        multiplier = check.meter_multiplier or 1.0
        used = (check.meter_current - check.meter_previous) * multiplier
        if used > 0 and not _close(used, q, absolute=0.5, relative=0.001):
            quantity.flag(f"抄表指數差 {_fmt(used)} 與用量 {_fmt(q)} 不符", QUANTITY_MISMATCH_CAP)
