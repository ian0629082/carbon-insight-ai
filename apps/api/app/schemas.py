"""Response models: they define the API contract and the generated OpenAPI docs."""

from __future__ import annotations

from datetime import datetime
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


class ImportBatchOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    filename: str
    source_rows: int
    imported_rows: int
    invalid_rows: int
    duplicate_rows: int
    created_at: datetime


class ImportResponse(BaseModel):
    batch: ImportBatchOut | None
    duplicates: list[str]
    quality: QualityMetrics
    issues: list[ValidationIssue]
    file_error: bool


class CompanyOut(BaseModel):
    model_config = {"from_attributes": True}

    id: int
    name: str
    record_count: int


class YearlyEmission(BaseModel):
    year: int
    emissions_tco2e: float
    change_tco2e: float | None
    change_percent: float | None


class MonthlyAnomaly(BaseModel):
    month: str
    emissions_tco2e: float
    z_score: float | None
    is_anomaly: bool
    reason: str


class CompanyEmissionsResponse(BaseModel):
    company: CompanyOut
    kpis: Kpis | None
    monthly: list[MonthlyEmission]
    by_activity: list[ActivityEmission]
    yearly: list[YearlyEmission]
    anomalies: list[MonthlyAnomaly]
    unmatched: list[dict[str, Any]]
    results: list[dict[str, Any]]
