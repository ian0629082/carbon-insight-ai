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


# --- Phase 3: knowledge-base Q&A -------------------------------------------------------

QAStatus = Literal["answered", "partial", "not_found"]


class QARequest(BaseModel):
    question: str = Field(min_length=2, max_length=300, description="使用者的問題")


class QAPassageRef(BaseModel):
    chunk_id: int
    source_id: str
    document_title: str
    url: str
    section_title: str | None
    page_label: str = Field(description="文件上印的頁碼，例如 2-7；跨頁時為 2-7～2-8")
    pdf_page_start: int = Field(description="PDF 檔案中的頁序（從 1 開始），用於開啟原檔")
    pdf_page_end: int


class QACitation(QAPassageRef):
    marker: int = Field(description="回答中的 [n] 編號")
    quote: str = Field(description="已核對確實出現在段落中的原文")


class QARelatedPassage(QAPassageRef):
    excerpt: str
    score: float = Field(description="與問題的相似度（cosine，0–1）")


class QAVerification(BaseModel):
    dropped_citations: int = Field(description="無法在原文中核對而被移除的引用數")
    downgraded: bool = Field(description="模型宣稱有答案，但沒有任何引用通過核對，因此改為查無依據")


class QALlmCall(BaseModel):
    provider: str | None
    model: str | None
    prompt_version: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None


class QAResponse(BaseModel):
    id: int
    question: str
    status: QAStatus = Field(
        description="answered 有完整依據；partial 只有部分依據（見 missing）；not_found 知識庫中查無依據（見 related）"
    )
    answer: str
    citations: list[QACitation]
    missing: str | None = Field(description="partial 時，找不到依據的部分")
    related: list[QARelatedPassage] = Field(description="not_found 時，相似度最高的段落，僅供參考")
    queries: list[str] = Field(description="檢索時使用的改寫查詢")
    verification: QAVerification
    origin: Literal["model", "sample", "reused"] = Field(
        description="model 本次呼叫模型；sample 範例問題的預錄回答；reused 沿用相同問題先前的回答"
    )
    knowledge_version: str
    llm: QALlmCall
    created_at: datetime


class KnowledgeDocumentOut(BaseModel):
    source_id: str
    title: str
    publisher: str
    url: str
    language: str
    page_count: int
    chunk_count: int
    ingested_at: datetime


class QAScope(BaseModel):
    documents: list[KnowledgeDocumentOut] = Field(description="知識庫目前涵蓋的文件")
    knowledge_version: str | None
    limit: int = Field(description="每日可由模型回答的問題數（台灣時間，所有訪客共用）")
    used: int
    remaining: int
    resets_at: datetime
    model_available: bool
    examples: list[str] = Field(description="有預錄回答的範例問題：不需要模型，也不計入每日次數")


# --- Phase 3: classification suggestion for extractions --------------------------------


class ClassificationAlternative(BaseModel):
    category: str
    scope: str
    condition: str = Field(description="適用這個分類的情況，例如「柴油用於發電機」")


class ClassificationRule(BaseModel):
    scope: str
    category: str


class ClassificationFactor(BaseModel):
    factor_code: str
    factor_value: float
    factor_unit: str
    valid_year: int
    source: str
    version: str
    is_demo: bool = Field(description="來源標示為示範係數，尚未依正式公告更新")


class ClassificationOut(BaseModel):
    activity_type: str
    unit: str | None
    document_type: str | None
    status: QAStatus = Field(description="answered 有依據；partial 只有部分依據；not_found 知識庫中無法判斷")
    category: str | None = Field(description="建議的排放源類別，例如固定燃燒、移動燃燒、外購電力")
    scope: str | None = Field(description="建議的範疇：Scope 1 或 Scope 2")
    depends_on_use: bool = Field(description="分類取決於用途（例如柴油用於發電機或車輛），單據本身無法確定")
    alternatives: list[ClassificationAlternative]
    explanation: str
    citations: list[QACitation]
    verification: QAVerification
    current_rule: ClassificationRule | None = Field(description="系統目前對這個活動類型使用的分類")
    rule_status: Literal["matches", "alternative", "differs", "unknown"] = Field(
        description="系統分類與建議的關係：一致、屬於另一種用途、不一致、無法比較"
    )
    factor_year: int | None = Field(description="依單據計費迄日判斷的係數年度；無法判斷時為 null")
    current_factor: ClassificationFactor | None = Field(
        description="計算時會使用的係數：活動類型、單位與 factor_year 皆相符；沒有時為 null，計算會列為缺少係數"
    )
    origin: Literal["model", "reused"]
    knowledge_version: str
    llm: QALlmCall
    created_at: datetime
