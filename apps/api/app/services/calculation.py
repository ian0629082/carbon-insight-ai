"""Orchestrates the v1 domain functions into one calculation run.

Kept separate from the HTTP layer so it can be unit-tested and reused
(e.g. later by the document-extraction pipeline).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

import pandas as pd

from app.config import DATA_DIR
from app.core.analytics import build_kpis
from app.core.calculator import calculate_emissions, validate_emission_factors
from app.core.data_quality import quality_metrics
from app.core.validator import validate_records

RESULT_COLUMNS = [
    "record_id", "date", "company", "site", "department", "activity_type", "quantity", "unit",
    "scope", "category", "factor_id", "factor_value", "factor_unit", "source", "version",
    "emissions_tco2e",
]


@lru_cache
def load_reference_data() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Return (rules, usable_factors, factor_issues) from the bundled CSV files."""
    rules = pd.read_csv(DATA_DIR / "activity_rules.csv")
    factors, factor_issues = validate_emission_factors(pd.read_csv(DATA_DIR / "emission_factors.csv"))
    return rules, factors, factor_issues


def _records(frame: pd.DataFrame) -> list[dict]:
    """DataFrame -> JSON-safe list of dicts (NaN -> null, timestamps -> ISO dates)."""
    if frame.empty:
        return []
    return json.loads(frame.to_json(orient="records", date_format="iso", force_ascii=False))


@dataclass
class CalculationRun:
    quality: dict
    issues: list[dict]
    file_error: bool
    kpis: dict | None
    monthly: list[dict]
    by_activity: list[dict]
    unmatched: list[dict]
    results: list[dict]


def run_calculation(records: pd.DataFrame) -> CalculationRun:
    rules, factors, _ = load_reference_data()
    clean, issues = validate_records(records, rules)
    quality = quality_metrics(records, issues)

    # A file-level error (missing columns) has row == null: nothing can be calculated.
    file_error = bool(not issues.empty and issues["row"].isna().any())
    if file_error:
        return CalculationRun(quality, _records(issues), True, None, [], [], [], [])

    # Same rule as v1: rows with any validation error are excluded, the rest are calculated.
    invalid_rows = set(issues["row"].dropna().astype(int) - 2) if not issues.empty else set()
    valid = clean.loc[~clean.index.isin(invalid_rows)]
    if valid.empty:
        return CalculationRun(quality, _records(issues), False, None, [], [], [], [])

    results, unmatched = calculate_emissions(valid, factors, rules)
    matched = results.dropna(subset=["emissions_tco2e"])

    kpis = None
    monthly: list[dict] = []
    by_activity: list[dict] = []
    if not matched.empty:
        raw = build_kpis(matched)
        kpis = {
            "total_tco2e": float(raw["total"]),
            "scope1_tco2e": float(raw["scope1"]),
            "scope2_tco2e": float(raw["scope2"]),
            "largest_source": str(raw["largest_source"]),
            "largest_share_percent": float(raw["largest_share"]),
        }
        monthly = _records(matched.groupby("month", as_index=False)["emissions_tco2e"].sum().sort_values("month"))
        by_activity = _records(
            matched.groupby(["activity_type", "scope"], as_index=False)["emissions_tco2e"].sum()
            .sort_values("emissions_tco2e", ascending=False)
        )

    unmatched_cols = [c for c in ["record_id", "date", "activity_type", "unit", "year"] if c in unmatched]
    return CalculationRun(
        quality={k: (float(v) if isinstance(v, float) else int(v)) for k, v in quality.items()},
        issues=_records(issues),
        file_error=False,
        kpis=kpis,
        monthly=monthly,
        by_activity=by_activity,
        unmatched=_records(unmatched[unmatched_cols]),
        results=_records(matched[[c for c in RESULT_COLUMNS if c in matched]]),
    )
