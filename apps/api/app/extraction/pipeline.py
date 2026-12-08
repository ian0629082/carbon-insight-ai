"""Bill extraction: document -> vision LLM -> checked fields with confidence.

Self-reported confidence from a model is not calibrated, so it is only the starting
point. Deterministic checks (date format, period order, unit vs. activity type,
document type vs. activity type) and cross-checks between numbers on the bill
(see reconcile.py) lower a field's confidence and attach the reason.
Any field below REVIEW_THRESHOLD or with an issue is flagged for human review.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

from app.core.units import normalize_unit
from app.llm import LLMClient, StructuredRequest, StructuredResponse

from .documents import PreparedDocument, prepare_document
from .prompt import ACTIVITY_UNITS, FIELD_NAMES, INSTRUCTIONS, OUTPUT_SCHEMA, PROMPT_VERSION, SCHEMA_NAME, USER_TEXT
from .reconcile import CrossCheck, parse_cross_check, reconcile

REVIEW_THRESHOLD = 0.8
REQUIRED_FOR_CALCULATION = ("activity_type", "quantity", "unit", "period_end")
DATE_FIELDS = ("period_start", "period_end", "issue_date")
NUMBER_FIELDS = ("quantity", "total_amount")
DOCUMENT_ACTIVITIES = {
    "electricity_bill": {"外購電力"},
    "gas_bill": {"天然氣"},
    "fuel_receipt": {"柴油", "汽油"},
    "fuel_statement": {"柴油", "汽油"},
}
# On Taiwanese bills 度 is kWh for electricity but m³ for gas.
DEGREE_UNIT = {"外購電力": "kWh", "天然氣": "m3"}
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass
class FieldResult:
    value: Any
    confidence: float  # after checks; this is what the review screen uses
    model_confidence: float  # as reported by the model, kept for calibration analysis
    evidence: str | None = None
    issues: list[str] = field(default_factory=list)

    @property
    def needs_review(self) -> bool:
        return self.confidence < REVIEW_THRESHOLD or bool(self.issues)

    def flag(self, issue: str, cap: float) -> None:
        self.issues.append(issue)
        self.confidence = min(self.confidence, cap)


@dataclass
class ExtractionResult:
    document_type: str
    printed_unit: str | None
    fields: dict[str, FieldResult]
    cross_check: CrossCheck = field(default_factory=CrossCheck)  # numbers used only for reconciliation
    source_media_type: str = ""
    page_count: int = 0
    llm: StructuredResponse | None = None  # set by extract_bill; None for interpret() alone

    @property
    def review_fields(self) -> list[str]:
        return [name for name, f in self.fields.items() if f.needs_review]

    @property
    def needs_review(self) -> bool:
        return self.document_type == "other" or bool(self.review_fields)

    def values(self) -> dict[str, Any]:
        return {name: f.value for name, f in self.fields.items()}

    def to_activity_row(self, *, record_id: str, company: str, site: str, department: str) -> dict[str, Any]:
        """Row in the CSV import format, for the existing validator and calculator.

        The activity date is the end of the billing period: the period's consumption is
        attributed to the month in which it closes.
        """
        values = self.values()
        missing = [name for name in REQUIRED_FOR_CALCULATION if values[name] is None]
        if missing:
            raise ValueError(f"缺少計算必要欄位：{', '.join(missing)}")
        return {
            "record_id": record_id,
            "date": values["period_end"],
            "company": company,
            "site": site,
            "department": department,
            "activity_type": values["activity_type"],
            "quantity": values["quantity"],
            "unit": values["unit"],
        }


def _rule_units(rules: pd.DataFrame | Mapping[str, str] | None) -> dict[str, str]:
    if rules is None:
        return dict(ACTIVITY_UNITS)
    if isinstance(rules, pd.DataFrame):
        return dict(zip(rules["activity_type"], rules["default_unit"], strict=True))
    return dict(rules)


def _confidence(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return min(max(number, 0.0), 1.0) if number == number else 0.0  # NaN -> 0


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _field(raw: Any) -> FieldResult:
    raw = raw if isinstance(raw, dict) else {}
    conf = _confidence(raw.get("confidence"))
    evidence = _clean(raw.get("evidence"))
    return FieldResult(_clean(raw.get("value")), conf, conf, evidence if isinstance(evidence, str) else None)


def normalize_printed_unit(printed: str | None, activity: str | None) -> str | None:
    """Maps the unit text on the bill to a standard unit, using the activity to resolve 度."""
    if not printed:
        return None
    text = printed.strip()
    if text == "度":
        return DEGREE_UNIT.get(activity or "")
    return normalize_unit(text)


def interpret(output: dict[str, Any], rules: pd.DataFrame | Mapping[str, str] | None = None) -> ExtractionResult:
    """Applies the checks to a raw model output. Pure function: no I/O, easy to test."""
    units = _rule_units(rules)
    document_type = output.get("document_type") or "other"
    printed_unit = _clean(output.get("printed_unit"))
    raw_fields = output.get("fields") or {}
    fields = {name: _field(raw_fields.get(name)) for name in FIELD_NAMES}

    for name in NUMBER_FIELDS:
        f = fields[name]
        if f.value is None:
            continue
        if isinstance(f.value, bool) or not isinstance(f.value, int | float):
            f.flag("必須是數字", 0.0)
        elif name == "quantity" and f.value <= 0:
            f.flag("用量必須大於 0", 0.0)
        elif name == "total_amount" and f.value < 0:
            f.flag("金額不可為負數", 0.0)

    parsed: dict[str, date] = {}
    for name in DATE_FIELDS:
        f = fields[name]
        if f.value is None:
            continue
        try:
            if not (isinstance(f.value, str) and ISO_DATE.match(f.value)):
                raise ValueError
            parsed[name] = date.fromisoformat(f.value)
        except ValueError:
            f.flag("日期需為 YYYY-MM-DD", 0.0)
    if "period_start" in parsed and "period_end" in parsed and parsed["period_start"] > parsed["period_end"]:
        fields["period_start"].flag("起日晚於迄日", 0.3)
        fields["period_end"].flag("起日晚於迄日", 0.3)
    if "period_end" in parsed and "issue_date" in parsed and parsed["issue_date"] < parsed["period_end"]:
        fields["issue_date"].flag("出帳日早於計費期間結束", 0.5)

    activity = fields["activity_type"].value
    if activity is not None and activity not in units:
        fields["activity_type"].flag("不支援的活動類型", 0.0)
    allowed = DOCUMENT_ACTIVITIES.get(document_type)
    if activity is not None and allowed is not None and activity not in allowed:
        fields["activity_type"].flag(f"與單據類型 {document_type} 不符", 0.3)

    unit = fields["unit"]
    expected = units.get(activity or "")
    if unit.value is not None and expected is not None and unit.value != expected:
        unit.flag(f"{activity} 應使用 {expected}", 0.3)
    from_printed = normalize_printed_unit(printed_unit, activity)
    if unit.value is not None and from_printed in set(units.values()) and from_printed != unit.value:
        unit.flag(f"單據單位「{printed_unit}」應換算為 {from_printed}", 0.3)

    cross_check = parse_cross_check(output.get("cross_check"))
    if document_type != "other":
        reconcile(fields, document_type, cross_check)

    if document_type == "other":
        for f in fields.values():
            f.confidence = min(f.confidence, 0.0)
    else:
        for name in REQUIRED_FOR_CALCULATION:
            if fields[name].value is None:
                fields[name].flag("計算必要欄位，單據上找不到", 0.0)

    return ExtractionResult(document_type, printed_unit, fields, cross_check)


def build_request(document: PreparedDocument) -> StructuredRequest:
    return StructuredRequest(
        task="bill_extraction",
        prompt_version=PROMPT_VERSION,
        instructions=INSTRUCTIONS,
        user_text=USER_TEXT,
        schema_name=SCHEMA_NAME,
        schema=OUTPUT_SCHEMA,
        images=document.pages,
        max_output_tokens=2000,
    )


def extract_bill(
    data: bytes, client: LLMClient, rules: pd.DataFrame | Mapping[str, str] | None = None
) -> ExtractionResult:
    """Runs the whole pipeline on one uploaded file.

    Raises DocumentError for unusable files and LLMError subclasses for model failures.
    """
    document = prepare_document(data)
    response = client.generate_structured(build_request(document))
    result = interpret(response.data, rules)
    result.source_media_type = document.media_type
    result.page_count = len(document.pages)
    result.llm = response
    return result
