"""Orchestrates the v1 domain functions into one calculation run.

Kept separate from the HTTP layer so it can be unit-tested and reused
(e.g. later by the document-extraction pipeline). Reference data (rules and
factors) is passed in, so callers decide whether it comes from the database or a file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import pandas as pd

from app.core.analytics import build_kpis, detect_monthly_anomalies, yearly_comparison
from app.core.calculator import calculate_emissions, validate_emission_factors
from app.core.data_quality import quality_metrics
from app.core.validator import validate_records

RESULT_COLUMNS = [
    "record_id",
    "date",
    "company",
    "site",
    "department",
    "activity_type",
    "quantity",
    "unit",
    "scope",
    "category",
    "factor_id",
    "factor_value",
    "factor_unit",
    "source",
    "version",
    "emissions_tco2e",
    "import_batch_id",
]


def to_records(frame: pd.DataFrame) -> list[dict]:
    """DataFrame -> JSON-safe list of dicts (NaN -> null, timestamps -> ISO dates)."""
    if frame.empty:
        return []
    return json.loads(frame.to_json(orient="records", date_format="iso", force_ascii=False))


@dataclass
class EmissionSummary:
    kpis: dict | None = None
    monthly: list[dict] = field(default_factory=list)
    by_activity: list[dict] = field(default_factory=list)
    unmatched: list[dict] = field(default_factory=list)
    results: list[dict] = field(default_factory=list)


@dataclass
class ValidatedRecords:
    clean: pd.DataFrame
    valid: pd.DataFrame
    issues: pd.DataFrame
    quality: dict
    file_error: bool


def validate(records: pd.DataFrame, rules: pd.DataFrame) -> ValidatedRecords:
    clean, issues = validate_records(records, rules)
    quality = quality_metrics(records, issues)
    quality = {k: (float(v) if isinstance(v, float) else int(v)) for k, v in quality.items()}
    # A file-level error (missing columns) has row == null: nothing can be used.
    file_error = bool(not issues.empty and issues["row"].isna().any())
    if file_error:
        return ValidatedRecords(clean, clean.iloc[0:0], issues, quality, True)
    # Same rule as v1: rows with any validation error are excluded, the rest are kept.
    invalid_rows = set(issues["row"].dropna().astype(int) - 2) if not issues.empty else set()
    valid = clean.loc[~clean.index.isin(invalid_rows)].copy()
    return ValidatedRecords(clean, valid, issues, quality, False)


def summarize(records: pd.DataFrame, rules: pd.DataFrame, factors: pd.DataFrame) -> EmissionSummary:
    """Calculate emissions for already-validated records and build dashboard aggregates."""
    if records.empty:
        return EmissionSummary()
    usable_factors, _ = validate_emission_factors(factors)
    results, unmatched = calculate_emissions(records, usable_factors, rules)
    matched = results.dropna(subset=["emissions_tco2e"])
    unmatched_cols = [c for c in ["record_id", "date", "activity_type", "unit", "year"] if c in unmatched]
    summary = EmissionSummary(
        unmatched=to_records(unmatched[unmatched_cols]),
        results=to_records(matched[[c for c in RESULT_COLUMNS if c in matched]]),
    )
    if matched.empty:
        return summary
    raw = build_kpis(matched)
    summary.kpis = {
        "total_tco2e": float(raw["total"]),
        "scope1_tco2e": float(raw["scope1"]),
        "scope2_tco2e": float(raw["scope2"]),
        "largest_source": str(raw["largest_source"]),
        "largest_share_percent": float(raw["largest_share"]),
    }
    summary.monthly = to_records(matched.groupby("month", as_index=False)["emissions_tco2e"].sum().sort_values("month"))
    summary.by_activity = to_records(
        matched.groupby(["activity_type", "scope"], as_index=False)["emissions_tco2e"]
        .sum()
        .sort_values("emissions_tco2e", ascending=False)
    )
    return summary


def trends(records: pd.DataFrame, rules: pd.DataFrame, factors: pd.DataFrame) -> tuple[list[dict], list[dict]]:
    """Yearly comparison and monthly anomaly flags (v1 analytics)."""
    if records.empty:
        return [], []
    usable_factors, _ = validate_emission_factors(factors)
    results, _ = calculate_emissions(records, usable_factors, rules)
    matched = results.dropna(subset=["emissions_tco2e"])
    if matched.empty:
        return [], []
    yearly = yearly_comparison(matched)
    anomalies = detect_monthly_anomalies(matched)
    return to_records(yearly), to_records(anomalies)
