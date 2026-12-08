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


class EmissionResult(BaseModel):
    """One calculated record with everything needed to trace the number:
    quantity × factor = emissions, the factor's source, and the import batch."""

    record_id: str | int
    date: str
    company: str
    site: str
    department: str
    activity_type: str
    quantity: float
    unit: str
    scope: str
    category: str
    factor_id: str
    factor_value: float
    factor_unit: str
    source: str
    version: str | int
    emissions_tco2e: float
    import_batch_id: int | None = None


class UnmatchedRecord(BaseModel):
    record_id: str | int
    date: str | None
    activity_type: str
    unit: str
    year: float | None


class CalculationResponse(BaseModel):
    quality: QualityMetrics
    issues: list[ValidationIssue]
    file_error: bool
    kpis: Kpis | None
    monthly: list[MonthlyEmission]
    by_activity: list[ActivityEmission]
    unmatched: list[UnmatchedRecord]
    results: list[EmissionResult]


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


class SiteOut(BaseModel):
    id: int
    name: str


class DashboardFilters(BaseModel):
    years: list[int]
    sites: list[SiteOut]
    year: int | None
    site_id: int | None


class CompanyEmissionsResponse(BaseModel):
    company: CompanyOut
    filters: DashboardFilters
    kpis: Kpis | None
    monthly: list[MonthlyEmission]
    by_activity: list[ActivityEmission]
    yearly: list[YearlyEmission]
    anomalies: list[MonthlyAnomaly]
    unmatched: list[UnmatchedRecord]
    results: list[EmissionResult]


class DeidentifyResponse(BaseModel):
    csv: str
    preview: list[dict[str, Any]]
    removed_columns: list[str]
    transformed_columns: dict[str, str]
    detected_pii: list[str]
    detected_bill: list[str]
    detected_free_text: list[str]
    retained_free_text: list[str]
    free_text_risks: dict[str, int]
    original_total_tco2e: float | None
    deidentified_total_tco2e: float | None
    validation_issue_count: int
