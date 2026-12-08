"""Draws the content of one bill from a seeded RNG.

Everything here is fictional: vendor names, people, addresses and numbers are made up
and must not resemble a real utility or fuel retailer. Amounts are internally
consistent (line items add up to the total) so a model cannot be "right" by accident
from a wrong number.
"""

from __future__ import annotations

import calendar
import random
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from .schema import Bill, BillFields, BillMeta, BillType, FuelFill, LineItem

YEAR = 2025  # demo emission factors only cover 2025

CUSTOMERS = [
    "永續示範股份有限公司",
    "綠能範例科技股份有限公司",
    "合成製造股份有限公司",
    "示範物流有限公司",
]

SITES = [
    ("台北總部", "台北市信義區示範路100號"),
    ("台中廠", "台中市西屯區工業範例路8號"),
    ("高雄倉儲中心", "高雄市前鎮區測試街12號"),
    ("桃園研發中心", "桃園市龜山區範例路三段66號"),
    ("新竹辦公室", "新竹市東區合成大道2號5樓"),
]

VENDORS: dict[str, list[str]] = {
    "electricity": ["合成電力股份有限公司", "示範能源公用事業"],
    "gas": ["示範天然氣股份有限公司", "範例瓦斯有限公司"],
    "fuel": ["範例石油 光明加油站", "示範能源 中山加油站", "合成油品 港區站"],
}

# Unit text printed on the bill -> normalized unit. "度" means kWh on an electricity
# bill but m³ on a gas bill, which is a real ambiguity on Taiwanese bills.
PRINTED_UNITS: dict[str, list[tuple[str, str]]] = {
    "electricity": [("kWh", "kWh"), ("度", "kWh"), ("千瓦小時", "kWh")],
    "gas": [("m³", "m3"), ("立方公尺", "m3"), ("度", "m3")],
    "fuel": [("L", "L"), ("公升", "L"), ("Liter", "L")],
}

LAYOUTS: dict[str, list[str]] = {
    "electricity": ["standard", "compact"],
    "gas": ["standard", "compact"],
    "fuel": ["receipt", "statement"],
}

TAX_RATE = Decimal("0.05")


def _round(value: Decimal, places: str = "1") -> Decimal:
    return value.quantize(Decimal(places), rounding=ROUND_HALF_UP)


def _add_months(day: date, months: int) -> date:
    month = day.month - 1 + months
    year = day.year + month // 12
    month = month % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _billing_period(rng: random.Random) -> tuple[date, date]:
    months = rng.choice([1, 1, 2])  # high-voltage users are billed monthly, small users bimonthly
    start = date(YEAR, rng.randint(1, 13 - months), 1)
    end = _add_months(start, months) - timedelta(days=1)
    return start, end


def _document_number(rng: random.Random, bill_type: BillType, layout: str, period_start: date) -> str:
    if bill_type == "electricity":
        bounds = ((10, 99), (10, 99), (1000, 9999), (10, 99), (0, 9))
        parts = (rng.randint(lo, hi) for lo, hi in bounds)
        return "-".join(str(p) for p in parts)
    if bill_type == "gas":
        return f"G{rng.randint(100000, 999999)}{rng.randint(10, 99)}"
    if layout == "receipt":
        letters = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2))
        return f"{letters}-{rng.randint(10000000, 99999999)}"
    return f"ST{period_start.year}{period_start.month:02d}-{rng.randint(1000, 9999)}"


def _utility_bill(rng: random.Random, bill_type: BillType) -> tuple[Decimal, list[LineItem], dict]:
    if bill_type == "electricity":
        quantity = Decimal(rng.choice([rng.randint(800, 9_000), rng.randint(9_000, 160_000)]))
        rate = _round(Decimal(rng.uniform(2.6, 5.2)), "0.01")
        basic = Decimal(rng.choice([0, 75, 236, 1_350]))
        names = ("流動電費", "基本電費")
    else:
        quantity = _round(Decimal(rng.choice([rng.uniform(30, 800), rng.uniform(800, 9_000)])), "0.1")
        rate = _round(Decimal(rng.uniform(13.5, 19.8)), "0.01")
        basic = Decimal(rng.choice([0, 70, 150]))
        names = ("燃氣費", "基本費")

    energy = _round(quantity * rate)
    tax = _round((energy + basic) * TAX_RATE)
    items = [LineItem(names[0], float(quantity), None, float(rate), int(energy))]
    if basic:
        items.append(LineItem(names[1], None, None, None, int(basic)))
    items.append(LineItem("營業稅", None, None, None, int(tax)))

    previous = Decimal(rng.randint(10_000, 900_000))
    history = [float(_round(quantity * Decimal(rng.uniform(0.7, 1.3)), "0.1")) for _ in range(5)]
    extra = {"meter_previous": float(previous), "meter_current": float(previous + quantity), "usage_history": history}
    return quantity, items, extra


def _fuel_receipt(rng: random.Random) -> tuple[Decimal, list[LineItem], Decimal]:
    liters = _round(Decimal(rng.uniform(18, 220)), "0.01")
    price = _round(Decimal(rng.uniform(26.5, 33.5)), "0.1")
    amount = _round(liters * price)
    return liters, [LineItem("", float(liters), None, float(price), int(amount))], amount


def _fuel_statement(rng: random.Random, start: date, end: date) -> tuple[Decimal, list[FuelFill]]:
    plates = [f"{rng.choice(['RAA', 'KBC', 'ATF', 'BXM'])}-{rng.randint(1000, 9999)}" for _ in range(2)]
    days = sorted(rng.sample(range((end - start).days + 1), rng.randint(3, 8)))
    fills = []
    for offset in days:
        liters = _round(Decimal(rng.uniform(25, 180)), "0.01")
        price = _round(Decimal(rng.uniform(26.5, 33.5)), "0.1")
        fills.append(
            FuelFill(
                date=(start + timedelta(days=offset)).isoformat(),
                plate=rng.choice(plates),
                liters=float(liters),
                unit_price=float(price),
                amount=int(_round(liters * price)),
            )
        )
    total = sum((Decimal(str(f.liters)) for f in fills), Decimal(0))
    return total, fills


def sample_bill(rng: random.Random, bill_id: str, bill_type: BillType, layout: str | None = None) -> Bill:
    layout = layout or rng.choice(LAYOUTS[bill_type])
    printed_unit, unit = rng.choice(PRINTED_UNITS[bill_type])
    date_style = rng.choice(["iso", "slash", "roc"])
    site_name, address = rng.choice(SITES)
    customer = f"{rng.choice(CUSTOMERS)} {site_name}"
    vendor = rng.choice(VENDORS[bill_type])
    fills: list[FuelFill] = []
    extra: dict = {}

    if bill_type in ("electricity", "gas"):
        activity = "外購電力" if bill_type == "electricity" else "天然氣"
        start, end = _billing_period(rng)
        issue = end + timedelta(days=rng.randint(3, 12))
        quantity, items, extra = _utility_bill(rng, bill_type)
        total = sum(item.amount for item in items)
    else:
        activity = rng.choice(["柴油", "汽油"])
        if layout == "receipt":
            start = end = issue = date(YEAR, 1, 1) + timedelta(days=rng.randint(0, 364))
            quantity, items, amount = _fuel_receipt(rng)
            items = [LineItem(activity, items[0].quantity, unit, items[0].unit_price, items[0].amount)]
            total = int(amount)
        else:
            month = rng.randint(1, 12)
            start = date(YEAR, month, 1)
            end = date(YEAR, month, calendar.monthrange(YEAR, month)[1])
            issue = end + timedelta(days=rng.randint(2, 8))
            quantity, fills = _fuel_statement(rng, start, end)
            total = sum(f.amount for f in fills)
            items = []

    fields = BillFields(
        activity_type=activity,
        quantity=float(quantity),
        unit=unit,
        period_start=start.isoformat(),
        period_end=end.isoformat(),
        issue_date=issue.isoformat(),
        total_amount=int(total),
        document_number=_document_number(rng, bill_type, layout, start),
        vendor_name=vendor,
        customer_name=customer,
        site_address=None if layout == "receipt" else address,
    )
    meta = BillMeta(
        bill_type=bill_type,
        layout=layout,
        printed_unit=printed_unit,
        date_style=date_style,
        line_items=items,
        fills=fills,
        **extra,
    )
    if printed_unit not in ("kWh", "L") and not (bill_type == "gas" and printed_unit == "m³"):
        meta.perturbations.append("unit_alias")
    if date_style == "roc":
        meta.perturbations.append("roc_date")
    return Bill(bill_id=bill_id, fields=fields, meta=meta)
