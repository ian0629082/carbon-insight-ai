"""Response models: they define the API contract and the generated OpenAPI docs."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ValidationIssue(BaseModel):
    row: int | None
    record_id: Any | None
    severity: str
    field: str
    message: str


class QualityMetrics(BaseModel):
    total_records: int
    valid_records: int
    error_records: int
    quality_rate: float


class Kpis(BaseModel):
    total_tco2e: float
    scope1_tco2e: float
    scope2_tco2e: float
    largest_source: str
    largest_share_percent: float


class MonthlyEmission(BaseModel):
    month: str
    emissions_tco2e: float


class ActivityEmission(BaseModel):
    activity_type: str
    scope: str
    emissions_tco2e: float


class CalculationResponse(BaseModel):
    quality: QualityMetrics
    issues: list[ValidationIssue]
    file_error: bool
    kpis: Kpis | None
    monthly: list[MonthlyEmission]
    by_activity: list[ActivityEmission]
    unmatched: list[dict[str, Any]]
    results: list[dict[str, Any]]


class EmissionFactor(BaseModel):
    factor_id: str
    activity_type: str
    unit: str
    factor_value: float
    factor_unit: str
    valid_year: int
    source: str
    version: str
