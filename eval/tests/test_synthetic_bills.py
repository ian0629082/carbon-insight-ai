import csv
import json
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from eval.synthetic_bills import fonts
from eval.synthetic_bills.generator import Options, generate, plan
from eval.synthetic_bills.schema import EXTRACTION_FIELDS

REPO_ROOT = Path(__file__).resolve().parents[2]
CANONICAL_UNITS = {"kWh", "L"}


def _activity_units() -> dict[str, str]:
    with (REPO_ROOT / "data" / "activity_rules.csv").open(encoding="utf-8") as fh:
        return {row["activity_type"]: row["default_unit"] for row in csv.DictReader(fh)}


@pytest.fixture(scope="module")
def bills():
    return plan(60, seed=7)


def test_same_seed_gives_same_ground_truth():
    assert [b.to_json() for b in plan(20, 3)] == [b.to_json() for b in plan(20, 3)]
    assert [b.to_json() for b in plan(20, 3)] != [b.to_json() for b in plan(20, 4)]


def test_set_is_balanced_across_types_and_layouts(bills):
    kinds = Counter((b.meta.bill_type, b.meta.layout) for b in bills)
    assert len(kinds) == 6
    assert set(kinds.values()) == {10}


def test_fields_match_activity_rules(bills):
    units = _activity_units()
    for bill in bills:
        f = bill.fields
        assert set(EXTRACTION_FIELDS) == set(vars(f))
        assert units[f.activity_type] == f.unit, bill.bill_id
        assert f.quantity > 0 and f.total_amount > 0


def test_dates_are_ordered_and_in_factor_year(bills):
    for bill in bills:
        start, end, issue = (
            date.fromisoformat(d) for d in (bill.fields.period_start, bill.fields.period_end, bill.fields.issue_date)
        )
        assert start <= end <= issue, bill.bill_id
        assert start.year == end.year == 2025


def test_utility_bills_add_up(bills):
    for bill in (b for b in bills if b.meta.bill_type in ("electricity", "gas")):
        f, m = bill.fields, bill.meta
        assert sum(item.amount for item in m.line_items) == f.total_amount
        assert m.line_items[0].quantity == f.quantity
        assert Decimal(str(m.meter_current)) - Decimal(str(m.meter_previous)) == Decimal(str(f.quantity))
        assert len(m.usage_history) == 5


def test_fuel_statements_add_up(bills):
    for bill in (b for b in bills if b.meta.layout == "statement"):
        f, m = bill.fields, bill.meta
        assert 3 <= len(m.fills) <= 8
        assert sum(Decimal(str(x.liters)) for x in m.fills) == Decimal(str(f.quantity))
        assert sum(x.amount for x in m.fills) == f.total_amount
        assert all(f.period_start <= x.date <= f.period_end for x in m.fills)
        assert f.document_number.startswith(f"ST{f.period_start[:4]}{f.period_start[5:7]}")


def test_fuel_receipts_are_single_day_without_site_address(bills):
    for bill in (b for b in bills if b.meta.layout == "receipt"):
        f, m = bill.fields, bill.meta
        assert f.period_start == f.period_end == f.issue_date
        assert f.site_address is None
        assert m.line_items[0].amount == f.total_amount


def test_unit_alias_is_flagged(bills):
    for bill in bills:
        printed = bill.meta.printed_unit
        canonical = printed in CANONICAL_UNITS or (bill.meta.bill_type == "gas" and printed == "m³")
        assert ("unit_alias" in bill.meta.perturbations) is (not canonical), bill.bill_id
    # Gas billed in 度 is the deliberate ambiguity: 度 normally means kWh.
    assert any(b.meta.bill_type == "gas" and b.meta.printed_unit == "度" for b in bills)


needs_font = pytest.mark.skipif(fonts.body_font_path() is None, reason="no CJK font installed")


@needs_font
def test_generate_writes_documents_and_ground_truth(tmp_path):
    bills = generate(tmp_path, Options(count=6, seed=11, level=1.0))
    lines = (tmp_path / "ground_truth.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 6
    for bill, line in zip(bills, lines, strict=True):
        record = json.loads(line)
        assert record["file"] == bill.file
        path = tmp_path / bill.file
        assert path.stat().st_size > 10_000
        head = path.read_bytes()[:4]
        assert head in (b"%PDF", b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xdb")
        assert {"handwriting", "rotation", "blur"} <= set(record["meta"]["perturbations"])

    # Rendering must not change the scored fields.
    assert [b.fields for b in bills] == [b.fields for b in plan(6, 11)]
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["seed"] == 11 and manifest["synthetic"] is True


@needs_font
def test_regenerating_removes_stale_documents(tmp_path):
    stale = tmp_path / "bill-001.pdf"
    stale.write_bytes(b"old")
    other = tmp_path / "notes.txt"
    other.write_text("keep", encoding="utf-8")
    bills = generate(tmp_path, Options(count=1, seed=1, level=0))
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted(
        [bills[0].file, "ground_truth.jsonl", "manifest.json", "notes.txt"]
    )
