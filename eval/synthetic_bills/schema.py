"""Ground-truth structure for synthetic bills.

`fields` holds what the extraction pipeline must read off the bill (the scoring target).
`meta` describes how the bill was drawn (layout, printed unit, perturbations, distractor
numbers) so evaluation results can be broken down by difficulty.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Literal

BillType = Literal["electricity", "gas", "fuel"]

# Fields scored by the extraction evaluation, in report order.
EXTRACTION_FIELDS = (
    "activity_type",
    "quantity",
    "unit",
    "period_start",
    "period_end",
    "issue_date",
    "total_amount",
    "document_number",
    "vendor_name",
    "customer_name",
    "site_address",
)


@dataclass(frozen=True)
class LineItem:
    description: str
    quantity: float | None
    unit: str | None
    unit_price: float | None
    amount: int


@dataclass(frozen=True)
class FuelFill:
    """One refuelling on a monthly fuel statement."""

    date: str
    plate: str
    liters: float
    unit_price: float
    amount: int


@dataclass(frozen=True)
class BillFields:
    activity_type: str  # matches data/activity_rules.csv: 外購電力 / 天然氣 / 柴油 / 汽油
    quantity: float
    unit: str  # normalized unit: kWh / m3 / L
    period_start: str  # ISO date
    period_end: str  # ISO date (equal to period_start for a single fuel receipt)
    issue_date: str  # ISO date
    total_amount: int  # NT$, tax included
    document_number: str  # 電號 / 用戶編號 / 發票號碼 / 對帳單號
    vendor_name: str
    customer_name: str
    site_address: str | None  # None when the document does not print it (fuel receipts)


@dataclass
class BillMeta:
    bill_type: BillType
    layout: str
    printed_unit: str  # unit text as it appears on the bill
    date_style: Literal["iso", "slash", "roc"]
    line_items: list[LineItem]
    fills: list[FuelFill] = field(default_factory=list)
    # Numbers printed on the bill that are NOT the answer (history, meter readings…).
    meter_previous: float | None = None
    meter_current: float | None = None
    usage_history: list[float] = field(default_factory=list)
    perturbations: list[str] = field(default_factory=list)
    handwritten_note: str | None = None


@dataclass
class Bill:
    bill_id: str
    fields: BillFields
    meta: BillMeta
    file: str | None = None  # relative path of the rendered document

    def to_json(self) -> dict:
        return {"bill_id": self.bill_id, "file": self.file, "fields": asdict(self.fields), "meta": asdict(self.meta)}
