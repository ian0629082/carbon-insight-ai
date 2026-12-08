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
from dataclasses import asdict
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import config
from app.extraction import DocumentError, ExtractionResult, extract_bill, prepare_document
from app.llm import LLMClient, LLMResponseError, LLMUnavailable
from app.models import Extraction, SourceDocument, utcnow
from app.repositories import load_rules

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


def create_extraction(db: Session, filename: str, data: bytes) -> Extraction:
    """Validates and stores an upload and queues its extraction.

    Raises DocumentError for files that cannot become page images, so the client gets
    an immediate 422 instead of a job that fails later.
    """
    document = prepare_document(data)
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
    extraction = Extraction(document=source, status="queued", page_count=len(document.pages), created_at=now)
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


def fail_interrupted_jobs(db: Session) -> int:
    """Called at startup: jobs still queued or running belonged to a previous process."""
    jobs = db.scalars(select(Extraction).where(Extraction.status.in_(("queued", "running")))).all()
    for job in jobs:
        _fail(job, "interrupted", "服務重新啟動，抽取中斷，請重新上傳")
        job.finished_at = utcnow()
    db.commit()
    return len(jobs)
