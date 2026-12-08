"""In-memory helpers for preparing activity CSV files for external sharing."""

from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Iterable

import pandas as pd

PII_MARKERS = (
    "name",
    "full_name",
    "contact",
    "contact_person",
    "email",
    "e_mail",
    "mail",
    "phone",
    "telephone",
    "tel",
    "mobile",
    "address",
    "addr",
    "姓名",
    "聯絡人",
    "電子郵件",
    "信箱",
    "電話",
    "手機",
    "地址",
)
BILL_MARKERS = ("bill", "invoice", "receipt", "帳單", "發票", "收據")
FREE_TEXT_MARKERS = (
    "note",
    "notes",
    "comment",
    "comments",
    "remark",
    "remarks",
    "memo",
    "description",
    "detail",
    "details",
    "supplier",
    "vendor",
    "備註",
    "說明",
    "描述",
    "內容",
    "供應商",
)


def _normalise_column(column: object) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]+", "_", str(column).strip().casefold()).strip("_")


def _matches(column: object, markers: Iterable[str]) -> bool:
    name = _normalise_column(column)
    return any(marker in name for marker in markers)


def classify_columns(frame: pd.DataFrame) -> dict[str, list[str]]:
    """Classify columns using conservative header-name rules.

    Free-text columns are intentionally separate: users may explicitly retain them.
    """
    columns = list(frame.columns)
    dimensions = {"company", "site", "department", "record_id", "date"}
    bill = [column for column in columns if _matches(column, BILL_MARKERS)]
    pii = [
        column
        for column in columns
        if column not in dimensions and column not in bill and _matches(column, PII_MARKERS)
    ]
    free_text = [
        column
        for column in columns
        if column not in dimensions and column not in bill and column not in pii and _matches(column, FREE_TEXT_MARKERS)
    ]
    return {"pii": pii, "bill": bill, "free_text": free_text}


def _is_present(value: object) -> bool:
    return not pd.isna(value) and str(value).strip() != ""


def _code_values(series: pd.Series, prefix: str) -> pd.Series:
    mapping: dict[str, str] = {}
    for value in series:
        if _is_present(value):
            key = str(value).strip()
            mapping.setdefault(key, f"{prefix}-{len(mapping) + 1:03d}")
    return series.map(lambda value: mapping.get(str(value).strip(), "") if _is_present(value) else "")


def _hash_value(value: object, salt: str) -> str:
    if not _is_present(value):
        return ""
    payload = f"{salt}:{str(value).strip()}".encode()
    return hashlib.sha256(payload).hexdigest()


def deidentify_records(
    frame: pd.DataFrame, retained_free_text: Iterable[str] = ()
) -> tuple[pd.DataFrame, dict[str, object]]:
    """Return a de-identified copy and a transparent processing report.

    The random salt is deliberately scoped to this invocation and is never returned,
    persisted, or included in the generated CSV.
    """
    data = frame.copy()
    retained_free_text = set(retained_free_text)
    classified = classify_columns(data)
    removed = [*classified["pii"], *[c for c in classified["free_text"] if c not in retained_free_text]]
    output = data.drop(columns=removed, errors="ignore").copy()

    transformed: dict[str, str] = {}
    for column, prefix in (("company", "ORG"), ("site", "SITE"), ("department", "DEPT")):
        if column in output:
            output[column] = _code_values(output[column], prefix)
            transformed[column] = f"轉為 {prefix}-001 流水代碼"

    if "record_id" in output:
        width = max(6, len(str(len(output))))
        output["record_id"] = [f"REC-{number:0{width}d}" for number in range(1, len(output) + 1)]
        transformed["record_id"] = "改為新的流水號"

    if "date" in output:
        dates = pd.to_datetime(output["date"], errors="coerce")
        output["date"] = dates.dt.to_period("M").astype("string").fillna("")
        transformed["date"] = "固定泛化為 YYYY-MM"

    salt = secrets.token_hex(32)
    for column in classified["bill"]:
        if column in output:
            output[column] = output[column].map(lambda value: _hash_value(value, salt))
            transformed[column] = "以本次匯出的隨機 salt 進行 SHA-256 雜湊"

    report: dict[str, object] = {
        "removed_columns": removed,
        "retained_columns": list(output.columns),
        "transformed_columns": transformed,
        "user_retained_free_text": [c for c in classified["free_text"] if c in retained_free_text],
        "detected_free_text": classified["free_text"],
    }
    return output, report


def scan_text_risks(frame: pd.DataFrame, columns: Iterable[str]) -> dict[str, int]:
    """Count obvious email/phone-like values in user-retained free-text columns."""
    email = re.compile(r"\b[^\s@]+@[^\s@]+\.[^\s@]+\b")
    phone = re.compile(r"(?<!\d)(?:\+?\d[\d\s().-]{6,}\d)(?!\d)")
    risks: dict[str, int] = {}
    for column in columns:
        if column not in frame:
            continue
        values = frame[column].fillna("").astype(str)
        count = int(values.map(lambda value: bool(email.search(value) or phone.search(value))).sum())
        if count:
            risks[column] = count
    return risks
