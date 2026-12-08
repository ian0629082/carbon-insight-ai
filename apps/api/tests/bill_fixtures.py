"""Shared test data for bill extraction: a model answer for one electricity bill and tiny documents."""

import io

from PIL import Image

from app.extraction.prompt import FIELD_NAMES

GOOD = {
    "activity_type": "外購電力",
    "quantity": 2846,
    "unit": "kWh",
    "period_start": "2025-06-01",
    "period_end": "2025-06-30",
    "issue_date": "2025-07-10",
    "total_amount": 13162,
    "document_number": "27-99-7724-41-8",
    "vendor_name": "合成電力股份有限公司",
    "customer_name": "示範物流有限公司 新竹辦公室",
    "site_address": "新竹市東區合成大道2號5樓",
}


# Printed on the same bill as GOOD: 2,846 × 3.93 = 11,185; + 1,350 + 627 = 13,162; 640,189 − 637,343 = 2,846.
GOOD_CHECK = {
    "line_items": [
        {"description": "流動電費", "quantity": 2846, "unit_price": 3.93, "amount": 11185},
        {"description": "基本電費", "quantity": None, "unit_price": None, "amount": 1350},
        {"description": "營業稅", "quantity": None, "unit_price": None, "amount": 627},
    ],
    "meter_previous": 637343,
    "meter_current": 640189,
    "meter_multiplier": 1,
}
NO_CHECK = {"line_items": [], "meter_previous": None, "meter_current": None, "meter_multiplier": None}


def answer(document_type="electricity_bill", printed_unit="度", confidence=0.95, cross_check=None, **values):
    data = {**GOOD, **values}
    return {
        "document_type": document_type,
        "printed_unit": printed_unit,
        "fields": {
            name: {"value": data[name], "confidence": confidence, "evidence": None if data[name] is None else "…"}
            for name in FIELD_NAMES
        },
        "cross_check": GOOD_CHECK if cross_check is None else cross_check,
    }


def image_bytes(size=(800, 1100), fmt="PNG", exif=None) -> bytes:
    buffer = io.BytesIO()
    image = Image.new("RGB", size, "white")
    if exif is not None:
        image.save(buffer, fmt, exif=exif)
    else:
        image.save(buffer, fmt)
    return buffer.getvalue()


def pdf_bytes(pages=1) -> bytes:
    images = [Image.new("RGB", (620, 877), "white") for _ in range(pages)]
    buffer = io.BytesIO()
    images[0].save(buffer, "PDF", resolution=75, save_all=True, append_images=images[1:])
    return buffer.getvalue()
