from __future__ import annotations

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, undefer

from app import config
from app.db import SessionLocal, get_db
from app.extraction import DocumentError
from app.llm import LLMClient, LLMUnavailable, create_llm_client
from app.models import Extraction, SourceDocument
from app.schemas import ExtractionDetail, ExtractionSummary
from app.services.extractions import create_extraction, run_extraction

router = APIRouter(prefix="/api/v1", tags=["extractions"])
DB = Annotated[Session, Depends(get_db)]


def get_llm_client() -> LLMClient:
    """Fails fast with 503 when the model is not configured, before anything is stored."""
    try:
        return create_llm_client()
    except LLMUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"單據抽取功能尚未啟用：{exc}") from exc


def _summary(job: Extraction) -> dict:
    result = job.result or {}
    return {
        "id": job.id,
        "status": job.status,
        "filename": job.document.filename,
        "media_type": job.document.media_type,
        "page_count": job.page_count,
        "document_type": job.document_type,
        "needs_review": job.needs_review,
        "review_fields": result.get("review_fields", []),
        "error_code": job.error_code,
        "error_message": job.error_message,
        "created_at": job.created_at,
        "finished_at": job.finished_at,
    }


def _detail(job: Extraction) -> ExtractionDetail:
    result = job.result or {}
    llm = None
    if job.status == "succeeded":
        llm = {
            "provider": job.provider,
            "model": job.model,
            "prompt_version": job.prompt_version,
            "fingerprint": job.fingerprint,
            "input_tokens": job.input_tokens,
            "output_tokens": job.output_tokens,
            "latency_ms": job.latency_ms,
        }
    return ExtractionDetail(
        **_summary(job),
        printed_unit=job.printed_unit,
        fields=result.get("fields"),
        cross_check=result.get("cross_check"),
        llm=llm,
        raw_output=job.raw_output,
        document_available=job.document.purged_at is None,
        document_expires_at=job.document.expires_at,
    )


def _get(db: Session, extraction_id: int) -> Extraction:
    job = db.scalar(select(Extraction).options(joinedload(Extraction.document)).where(Extraction.id == extraction_id))
    if job is None:
        raise HTTPException(status_code=404, detail="找不到這筆抽取紀錄")
    return job


@router.post("/extractions", response_model=ExtractionSummary, status_code=202)
def create(
    file: UploadFile,
    background: BackgroundTasks,
    db: DB,
    client: Annotated[LLMClient, Depends(get_llm_client)],
) -> dict:
    """Upload a bill (PDF, PNG, JPEG or WebP) and start extracting it in the background.

    Returns at once with status `queued`; poll `GET /extractions/{id}` until the status
    is `succeeded` or `failed`.
    """
    data = file.file.read(config.MAX_DOCUMENT_BYTES + 1)
    if len(data) > config.MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail=f"檔案超過 {config.MAX_DOCUMENT_BYTES // 1024 // 1024} MB 上限")
    try:
        job = create_extraction(db, file.filename or "upload", data)
    except DocumentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    background.add_task(run_extraction, job.id, client, SessionLocal)
    return _summary(job)


@router.get("/extractions", response_model=list[ExtractionSummary])
def list_extractions(db: DB, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> list[dict]:
    jobs = db.scalars(
        select(Extraction)
        .options(joinedload(Extraction.document))
        .order_by(Extraction.created_at.desc(), Extraction.id.desc())
        .limit(limit)
    )
    return [_summary(job) for job in jobs]


@router.get("/extractions/{extraction_id}", response_model=ExtractionDetail)
def get_extraction(extraction_id: int, db: DB) -> ExtractionDetail:
    """Job status and, once finished, every field with its confidence, evidence and issues."""
    return _detail(_get(db, extraction_id))


@router.get(
    "/extractions/{extraction_id}/document",
    response_class=Response,
    responses={200: {"content": {"application/pdf": {}, "image/png": {}, "image/jpeg": {}, "image/webp": {}}}},
)
def get_document(extraction_id: int, db: DB) -> Response:
    """The original upload, for showing next to the extracted fields during review."""
    job = _get(db, extraction_id)
    document = db.scalar(
        select(SourceDocument).options(undefer(SourceDocument.content)).where(SourceDocument.id == job.document_id)
    )
    if document is None or document.content is None:
        raise HTTPException(status_code=410, detail="原始檔案已超過保存期限並刪除")
    disposition = f"inline; filename*=UTF-8''{quote(document.filename)}"
    return Response(document.content, media_type=document.media_type, headers={"Content-Disposition": disposition})
