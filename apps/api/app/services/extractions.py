"""Extraction jobs: store the upload, run the pipeline in the background, keep the record.

The upload request only validates and stores the file, then returns 202 with a queued
job; `run_extraction` does the slow model call afterwards in its own DB session.
FastAPI BackgroundTasks run in the API process, so a restart can interrupt a job:
`fail_interrupted_jobs` marks those as failed at startup instead of leaving them
"running" forever. (A separate worker queue is not worth it at demo scale.)
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

import pandas as pd
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app import config
from app.extraction import DocumentError, ExtractionResult, PreparedDocument, extract_bill, prepare_document
from app.extraction.prompt import FIELD_NAMES
from app.llm import LLMClient, LLMResponseError, LLMUnavailable, ReplayClient
from app.models import ActivityRecord, Company, Extraction, SourceDocument, utcnow
from app.repositories import load_rules
from app.services.calculation import validate
from app.services.imports import import_records

logger = logging.getLogger(__name__)


def purge_expired_documents(db: Session) -> int:
    """Clears file contents past their retention date. Rows and extractions are kept."""
    now = utcnow()
    result = db.execute(
        update(SourceDocument)
        .where(SourceDocument.expires_at <= now, SourceDocument.purged_at.is_(None))
        .values(content=None, purged_at=now)
    )
    return result.rowcount or 0


def create_extraction(
    db: Session,
    filename: str,
    data: bytes,
    *,
    origin: str = "model",
    document: PreparedDocument | None = None,
) -> Extraction:
    """Validates and stores an upload and queues its extraction.

    Raises DocumentError for files that cannot become page images, so the client gets
    an immediate 422 instead of a job that fails later. Pass `document` when the caller
    has already prepared it.
    """
    document = document or prepare_document(data)
    purge_expired_documents(db)
    now = utcnow()
    source = SourceDocument(
        filename=filename[:255],
        media_type=document.media_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        content=data,
        created_at=now,
        expires_at=now + timedelta(days=config.DOCUMENT_RETENTION_DAYS),
    )
    extraction = Extraction(
        document=source, status="queued", origin=origin, page_count=len(document.pages), created_at=now
    )
    db.add_all([source, extraction])
    db.commit()
    return extraction


def result_to_json(result: ExtractionResult) -> dict[str, Any]:
    return {
        "fields": {name: {**asdict(f), "needs_review": f.needs_review} for name, f in result.fields.items()},
        "review_fields": result.review_fields,
        "cross_check": asdict(result.cross_check),
    }


def _fail(job: Extraction, code: str, message: str) -> None:
    job.status = "failed"
    job.error_code = code
    job.error_message = message[:500]


def run_extraction(extraction_id: int, client: LLMClient, session_factory: Callable[[], Session]) -> None:
    """Background task. Never raises: every outcome is written to the job row."""
    with session_factory() as db:
        job = db.get(Extraction, extraction_id)
        if job is None or job.status != "queued":
            return
        job.status = "running"
        job.started_at = utcnow()
        db.commit()

        try:
            content = job.document.content
            if content is None:
                raise DocumentError("原始檔案已超過保存期限並刪除")
            result = extract_bill(content, client, load_rules(db))
        except DocumentError as exc:
            _fail(job, "document_error", str(exc))
        except LLMUnavailable as exc:
            _fail(job, "llm_unavailable", str(exc))
        except LLMResponseError as exc:
            _fail(job, "llm_bad_response", str(exc))
            job.raw_output = exc.raw_text
        except Exception:  # a background job must record the failure, not crash
            logger.exception("extraction %s failed", extraction_id)
            _fail(job, "internal_error", "抽取時發生未預期的錯誤")
        else:
            llm = result.llm
            job.status = "succeeded"
            job.provider, job.model, job.prompt_version = llm.provider, llm.model, llm.prompt_version
            job.fingerprint, job.raw_output = llm.fingerprint, llm.raw_text
            job.input_tokens, job.output_tokens = llm.usage.input_tokens, llm.usage.output_tokens
            job.latency_ms = llm.latency_ms
            job.page_count = result.page_count
            job.document_type, job.printed_unit = result.document_type, result.printed_unit
            job.result = result_to_json(result)
            job.needs_review = result.needs_review
        job.finished_at = utcnow()
        db.commit()


# --- Reuse and daily limit ------------------------------------------------------------

# Taiwan has no daylight saving time, so a fixed offset is exact (and needs no tz database).
TAIPEI = timezone(timedelta(hours=8), "Asia/Taipei")


def find_reusable(db: Session, fingerprint: str) -> Extraction | None:
    """The latest successful model answer to an identical request (same model, prompt and pages)."""
    return db.scalar(
        select(Extraction)
        .where(
            Extraction.fingerprint == fingerprint,
            Extraction.origin == "model",
            Extraction.status == "succeeded",
            Extraction.raw_output.is_not(None),
        )
        .order_by(Extraction.id.desc())
        .limit(1)
    )


def replay_client(job: Extraction) -> ReplayClient:
    return ReplayClient(job.raw_output, provider=job.provider, model=job.model, prompt_version=job.prompt_version)


@dataclass(frozen=True)
class Quota:
    limit: int
    used: int
    resets_at: datetime

    @property
    def remaining(self) -> int:
        return max(self.limit - self.used, 0)


def daily_quota(db: Session, now: datetime | None = None) -> Quota:
    """Model calls started today (Taiwan time), failed ones included: they were paid for too."""
    local = (now or utcnow()).astimezone(TAIPEI)
    day_start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    used = db.scalar(
        select(func.count())
        .select_from(Extraction)
        .where(Extraction.origin == "model", Extraction.created_at >= day_start.astimezone(UTC))
    )
    return Quota(config.DAILY_EXTRACTION_LIMIT, used or 0, (day_start + timedelta(days=1)).astimezone(UTC))


def fail_interrupted_jobs(db: Session) -> int:
    """Called at startup: jobs still queued or running belonged to a previous process."""
    jobs = db.scalars(select(Extraction).where(Extraction.status.in_(("queued", "running")))).all()
    for job in jobs:
        _fail(job, "interrupted", "服務重新啟動，抽取中斷，請重新上傳")
        job.finished_at = utcnow()
    db.commit()
    return len(jobs)


# --- Human review -------------------------------------------------------------------------

DATE_FIELDS = ("period_start", "period_end", "issue_date")


class ReviewConflict(Exception):
    """The extraction cannot be confirmed in its current state (HTTP 409)."""


class ReviewInvalid(Exception):
    """The confirmed values do not pass validation (HTTP 422)."""

    def __init__(self, issues: list[str]):
        super().__init__("；".join(issues))
        self.issues = issues


def _clean(value: Any) -> Any:
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def _same(a: Any, b: Any) -> bool:
    numbers = (int, float)
    if isinstance(a, numbers) and isinstance(b, numbers) and not isinstance(a, bool) and not isinstance(b, bool):
        return float(a) == float(b)
    return a == b


def _check_dates(values: dict[str, Any]) -> list[str]:
    issues = []
    parsed = {}
    for name in DATE_FIELDS:
        if values[name] is None:
            continue
        try:
            parsed[name] = pd.Timestamp(values[name]).date()
            if parsed[name].isoformat() != values[name]:
                raise ValueError
        except ValueError:
            issues.append(f"{name}：日期需為 YYYY-MM-DD")
    if "period_start" in parsed and "period_end" in parsed and parsed["period_start"] > parsed["period_end"]:
        issues.append("period_start：起日晚於迄日")
    return issues


def confirm_extraction(
    db: Session,
    job: Extraction,
    *,
    values: dict[str, Any],
    company: str,
    site: str,
    department: str,
    record_id: str | None = None,
) -> Extraction:
    """Turns a reviewed extraction into an activity record, in one transaction.

    `values` are the fields as the reviewer left them. The differences from the model
    output are stored as corrections, so every number keeps both versions.
    """
    if job.status != "succeeded":
        raise ReviewConflict("只有抽取成功的紀錄可以確認")
    if job.reviewed_at is not None:
        raise ReviewConflict("這筆抽取已經確認過，不能重複寫入")

    values = {name: _clean(values.get(name)) for name in FIELD_NAMES}
    company, site, department = company.strip(), site.strip(), department.strip()
    record_id = _clean(record_id) or values["document_number"] or f"BILL-{job.id}"

    issues = _check_dates(values)
    row = {
        "record_id": record_id,
        "date": values["period_end"],
        "company": company,
        "site": site,
        "department": department,
        "activity_type": values["activity_type"],
        "quantity": values["quantity"],
        "unit": values["unit"],
    }
    validated = validate(pd.DataFrame([row]), load_rules(db))
    issues += [f"{issue['field']}：{issue['message']}" for issue in validated.issues.to_dict("records")]
    if issues:
        raise ReviewInvalid(issues)

    existing = db.scalar(
        select(ActivityRecord.id)
        .join(Company, Company.id == ActivityRecord.company_id)
        .where(Company.name == company, ActivityRecord.record_id == record_id)
    )
    if existing is not None:
        raise ReviewConflict(f"{company} 已有紀錄編號 {record_id}，請改用其他編號")

    filename = f"單據 #{job.id}：{job.document.filename}"[:255]
    import_records(db, validated, filename, commit=False)
    record = db.scalar(
        select(ActivityRecord)
        .join(Company, Company.id == ActivityRecord.company_id)
        .where(Company.name == company, ActivityRecord.record_id == record_id)
    )

    extracted = {name: field["value"] for name, field in (job.result or {}).get("fields", {}).items()}
    job.corrections = [
        {"field": name, "extracted": extracted.get(name), "corrected": values[name]}
        for name in FIELD_NAMES
        if not _same(extracted.get(name), values[name])
    ]
    job.reviewed_values = values
    job.reviewed_at = utcnow()
    job.activity_record = record
    db.commit()
    return job
