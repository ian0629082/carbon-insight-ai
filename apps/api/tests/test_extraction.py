"""Bill extraction pipeline, run against FakeLLMClient (no network)."""

import io

import pandas as pd
import pytest
from PIL import Image

from app import config
from app.core.validator import validate_records
from app.extraction import (
    OUTPUT_SCHEMA,
    PROMPT_VERSION,
    DocumentError,
    extract_bill,
    interpret,
    prepare_document,
)
from app.extraction.documents import MAX_PAGES, MAX_SIDE
from app.extraction.pipeline import normalize_printed_unit
from app.extraction.prompt import ACTIVITY_UNITS, FIELD_NAMES
from app.llm import FakeLLMClient

RULES = pd.read_csv(config.DATA_DIR / "activity_rules.csv")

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


# --- prompt and schema ------------------------------------------------------------------


def test_activity_units_match_reference_rules():
    assert ACTIVITY_UNITS == dict(zip(RULES["activity_type"], RULES["default_unit"], strict=True))


def _walk_objects(schema):
    if schema.get("type") == "object":
        yield schema
        for child in schema["properties"].values():
            yield from _walk_objects(child)
    elif schema.get("type") == "array":
        yield from _walk_objects(schema["items"])


def test_output_schema_meets_strict_mode_rules():
    objects = list(_walk_objects(OUTPUT_SCHEMA))
    # root, fields, one per field, cross_check, line item
    assert len(objects) == 4 + len(FIELD_NAMES)
    for obj in objects:
        assert obj["additionalProperties"] is False
        assert sorted(obj["required"]) == sorted(obj["properties"])


# --- documents --------------------------------------------------------------------------


def test_small_image_is_passed_through_unchanged():
    data = image_bytes(fmt="JPEG")
    doc = prepare_document(data)
    assert doc.media_type == "image/jpeg"
    assert doc.pages[0].data == data and doc.pages[0].media_type == "image/jpeg"


def test_large_image_is_downscaled():
    doc = prepare_document(image_bytes(size=(3000, 4200)))
    page = Image.open(io.BytesIO(doc.pages[0].data))
    assert max(page.size) == MAX_SIDE and doc.pages[0].media_type == "image/png"


def test_phone_photo_rotation_is_applied():
    exif = Image.Exif()
    exif[0x0112] = 6  # rotate 90° clockwise when displayed
    doc = prepare_document(image_bytes(size=(800, 600), fmt="JPEG", exif=exif))
    assert Image.open(io.BytesIO(doc.pages[0].data)).size == (600, 800)


def test_pdf_pages_are_rendered_to_png():
    doc = prepare_document(pdf_bytes(pages=2))
    assert doc.media_type == "application/pdf" and len(doc.pages) == 2
    assert all(p.media_type == "image/png" and p.data.startswith(b"\x89PNG") for p in doc.pages)


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (b"", "空"),
        (b"PK\x03\x04 a zip file", "不支援"),
        (b"%PDF-1.7 broken", "PDF"),
        (b"\x89PNG\r\n\x1a\n truncated", "圖片"),
        (pdf_bytes(pages=MAX_PAGES + 1), "超過"),
    ],
)
def test_unusable_documents_are_rejected(data, message):
    with pytest.raises(DocumentError, match=message):
        prepare_document(data)


# --- interpretation and checks ----------------------------------------------------------


def test_clean_answer_needs_no_review():
    result = interpret(answer(), RULES)
    assert result.values() == GOOD
    assert not result.needs_review and result.review_fields == []


def test_low_model_confidence_is_flagged():
    result = interpret(answer(confidence=0.6), RULES)
    assert set(result.review_fields) == set(FIELD_NAMES)
    assert result.fields["quantity"].model_confidence == 0.6


@pytest.mark.parametrize(
    ("printed", "activity", "expected"),
    [("度", "外購電力", "kWh"), ("度", "天然氣", "m3"), ("千瓦小時", "外購電力", "kWh"), ("公升", "柴油", "L")],
)
def test_printed_unit_is_read_in_context(printed, activity, expected):
    assert normalize_printed_unit(printed, activity) == expected


def test_gas_billed_in_degrees_must_not_become_kwh():
    result = interpret(answer("gas_bill", "度", activity_type="天然氣", unit="kWh"), RULES)
    issues = result.fields["unit"].issues
    assert "天然氣 應使用 m3" in issues and "單據單位「度」應換算為 m3" in issues
    assert result.fields["unit"].confidence <= 0.3


def test_dates_are_checked():
    result = interpret(answer(period_start="114-06-01", period_end="2025-05-31", issue_date="2025-05-01"), RULES)
    assert result.fields["period_start"].issues == ["日期需為 YYYY-MM-DD"]
    assert result.fields["issue_date"].issues == ["出帳日早於計費期間結束"]
    ordered = interpret(answer(period_start="2025-07-01"), RULES)
    assert "起日晚於迄日" in ordered.fields["period_end"].issues


def test_activity_must_match_document_type_and_rules():
    assert interpret(answer("fuel_receipt"), RULES).fields["activity_type"].issues == ["與單據類型 fuel_receipt 不符"]
    assert "不支援的活動類型" in interpret(answer(activity_type="煤炭"), RULES).fields["activity_type"].issues


@pytest.mark.parametrize(("value", "issue"), [(0, "用量必須大於 0"), ("2,846", "必須是數字"), (True, "必須是數字")])
def test_quantity_is_checked(value, issue):
    assert interpret(answer(quantity=value), RULES).fields["quantity"].issues == [issue]


def test_missing_calculation_fields_are_flagged_but_optional_ones_are_not():
    result = interpret(answer("fuel_receipt", "L", activity_type="柴油", unit="L", quantity=None, site_address=None))
    assert result.fields["quantity"].issues == ["計算必要欄位，單據上找不到"]
    assert result.fields["site_address"].issues == []
    assert result.review_fields == ["quantity"]


def test_non_bill_is_always_reviewed():
    empty = answer("other", None, **dict.fromkeys(FIELD_NAMES))
    result = interpret(empty, RULES)
    assert result.needs_review and all(f.confidence == 0 for f in result.fields.values())


def test_malformed_field_entries_do_not_crash():
    result = interpret({"document_type": "gas_bill", "fields": {"quantity": "12", "unit": {"confidence": "high"}}})
    assert result.fields["quantity"].value is None
    assert result.fields["unit"].model_confidence == 0.0
    assert result.needs_review


# --- end to end -------------------------------------------------------------------------


# --- cross-checks between numbers on the bill -------------------------------------------------


def test_meter_reading_mistaken_for_quantity_is_caught():
    result = interpret(answer(quantity=640189), RULES)
    issues = result.fields["quantity"].issues
    assert "用量與明細中的用量 2,846 不符" in issues
    assert "抄表指數差 2,846 與用量 640,189 不符" in issues
    assert result.fields["quantity"].confidence <= 0.4


def test_misread_total_is_caught():
    result = interpret(answer(total_amount=13612), RULES)
    assert result.fields["total_amount"].issues == ["明細金額加總 13,162 與總額 13,612 不符"]
    assert result.review_fields == ["total_amount"]


def test_line_that_does_not_multiply_out_is_caught():
    first, *rest = GOOD_CHECK["line_items"]
    check = {**GOOD_CHECK, "line_items": [{**first, "unit_price": 3.39}, *rest]}
    result = interpret(answer(cross_check=check), RULES)
    assert result.fields["quantity"].issues == ["流動電費：2,846 × 3.39 與金額 11,185 不符"]


def test_meter_multiplier_is_applied():
    check = {**GOOD_CHECK, "meter_previous": 63734.3, "meter_current": 64018.9, "meter_multiplier": 10}
    assert interpret(answer(cross_check=check), RULES).fields["quantity"].issues == []


STATEMENT_CHECK = {
    **NO_CHECK,
    "line_items": [
        {"description": "05/01 ATF-7215", "quantity": 92.82, "unit_price": 27.3, "amount": 2534},
        {"description": "05/23 ATF-7215", "quantity": 26.56, "unit_price": 26.9, "amount": 714},
        {"description": "05/30 BXM-3587", "quantity": 167.64, "unit_price": 29.8, "amount": 4996},
    ],
}
STATEMENT = dict(activity_type="柴油", unit="L", quantity=287.02, total_amount=8244)


def test_fuel_statement_total_is_the_sum_of_fills():
    ok = interpret(answer("fuel_statement", "L", cross_check=STATEMENT_CHECK, **STATEMENT), RULES)
    assert ok.fields["quantity"].issues == [] and ok.fields["total_amount"].issues == []

    misread = {**STATEMENT, "quantity": 167.64}
    one_fill = interpret(answer("fuel_statement", "L", cross_check=STATEMENT_CHECK, **misread), RULES)
    assert one_fill.fields["quantity"].issues == ["明細用量加總 287.02 與用量 167.64 不符"]


def test_missing_or_malformed_cross_check_adds_no_issues():
    assert not interpret(answer(cross_check=NO_CHECK), RULES).needs_review
    broken = answer(cross_check={"line_items": ["x", {"amount": "11185"}], "meter_previous": "abc"})
    assert not interpret(broken, RULES).needs_review


def test_field_already_failing_a_basic_check_is_not_reconciled_again():
    result = interpret(answer(quantity=-5), RULES)
    assert result.fields["quantity"].issues == ["用量必須大於 0"]


def test_extract_bill_end_to_end_with_fake_model():
    client = FakeLLMClient(answer())
    result = extract_bill(pdf_bytes(), client, RULES)

    request = client.requests[0]
    assert request.prompt_version == PROMPT_VERSION and request.schema == OUTPUT_SCHEMA
    assert len(request.images) == 1 and request.images[0].media_type == "image/png"
    assert result.source_media_type == "application/pdf" and result.page_count == 1
    assert result.llm.fingerprint == request.fingerprint("fake-model")
    assert not result.needs_review

    row = result.to_activity_row(record_id="BILL-1", company="示範物流", site="新竹辦公室", department="總務部")
    assert row["date"] == "2025-06-30" and row["quantity"] == 2846
    _, issues = validate_records(pd.DataFrame([row]), RULES)
    assert issues.empty


def test_activity_row_needs_calculation_fields():
    result = interpret(answer(quantity=None), RULES)
    with pytest.raises(ValueError, match="quantity"):
        result.to_activity_row(record_id="X", company="c", site="s", department="d")
