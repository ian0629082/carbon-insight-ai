"""Response models: they define the API contract and the generated OpenAPI docs."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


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


# --- Bill extraction (phase 2) ----------------------------------------------------------

ExtractionStatus = Literal["queued", "running", "succeeded", "failed"]


class ExtractedField(BaseModel):
    value: str | int | float | None
    confidence: float = Field(description="檢查後的信心分數（0–1），人工確認以此為準")
    model_confidence: float = Field(description="模型自評的信心分數，保留做校準分析")
    evidence: str | None = Field(description="模型依據的單據原文")
    issues: list[str] = Field(description="規則檢查或對帳發現的問題")
    needs_review: bool


class CrossCheckLine(BaseModel):
    description: str | None
    quantity: float | None
    unit_price: float | None
    amount: float | None


class CrossCheckOut(BaseModel):
    line_items: list[CrossCheckLine]
    meter_previous: float | None
    meter_current: float | None
    meter_multiplier: float | None


class LlmCallOut(BaseModel):
    provider: str
    model: str
    prompt_version: str
    fingerprint: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None


ExtractionOrigin = Literal["model", "sample", "reused"]


class ExtractionSummary(BaseModel):
    id: int
    status: ExtractionStatus
    origin: ExtractionOrigin = Field(
        description="結果來源：model 呼叫模型；sample 內建範例的預先記錄結果；reused 沿用同一檔案先前的結果"
    )
    filename: str
    media_type: str
    page_count: int | None
    document_type: str | None
    needs_review: bool | None
    review_fields: list[str]
    reviewed: bool = Field(description="是否已人工確認並寫入活動資料")
    error_code: str | None
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None


class ExtractionSample(BaseModel):
    key: str
    title: str
    description: str
    filename: str
    media_type: str


class ExtractionQuota(BaseModel):
    limit: int = Field(description="每日可呼叫模型的次數（台灣時間，所有訪客共用）")
    used: int
    remaining: int
    resets_at: datetime
    model_available: bool = Field(description="是否已設定模型；未設定時只能使用範例單據")


class ExtractionDetail(ExtractionSummary):
    printed_unit: str | None
    fields: dict[str, ExtractedField] | None
    cross_check: CrossCheckOut | None
    llm: LlmCallOut | None
    raw_output: str | None = Field(description="模型原始輸出，作為稽核依據")
    document_available: bool = Field(description="原始檔案是否仍在保存期限內")
    document_expires_at: datetime
    review: ExtractionReview | None = Field(description="人工確認結果；尚未確認時為 null")


class ExtractionValues(BaseModel):
    """The fields as the reviewer confirms them (null when the bill does not show it)."""

    activity_type: str | None = None
    quantity: float | None = None
    unit: str | None = None
    period_start: str | None = None
    period_end: str | None = None
    issue_date: str | None = None
    total_amount: float | None = None
    document_number: str | None = None
    vendor_name: str | None = None
    customer_name: str | None = None
    site_address: str | None = None


class ExtractionConfirm(BaseModel):
    values: ExtractionValues
    company: str = Field(min_length=1, max_length=200)
    site: str = Field(min_length=1, max_length=200)
    department: str = Field(min_length=1, max_length=200)
    record_id: str | None = Field(
        default=None, max_length=100, description="活動資料編號；未填時用單據號碼，再不然用 BILL-{抽取編號}"
    )


class Correction(BaseModel):
    field: str
    extracted: str | int | float | None
    corrected: str | int | float | None


class ExtractionReview(BaseModel):
    reviewed_at: datetime
    corrections: list[Correction]
    activity_record_id: int | None = Field(description="寫入的活動資料；資料被刪除後為 null")
    record_id: str | None
    company_id: int | None
    import_batch_id: int | None


ExtractionDetail.model_rebuild()
