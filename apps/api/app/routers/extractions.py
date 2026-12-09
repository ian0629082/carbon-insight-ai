from __future__ import annotations

import hashlib
from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, undefer

from app import config
from app.db import SessionLocal, get_db
from app.extraction import DocumentError, build_request, prepare_document
from app.extraction.samples import load_samples, sample_by_key, sample_by_sha256
from app.llm import LLMClient, LLMUnavailable, create_llm_client
from app.models import Extraction, SourceDocument, utcnow
from app.schemas import ExtractionConfirm, ExtractionDetail, ExtractionQuota, ExtractionSample, ExtractionSummary
from app.services.extractions import (
    ReviewConflict,
    ReviewInvalid,
    confirm_extraction,
    create_extraction,
    daily_quota,
    find_reusable,
    replay_client,
    run_extraction,
)

router = APIRouter(prefix="/api/v1", tags=["extractions"])
DB = Annotated[Session, Depends(get_db)]


def get_llm_client() -> LLMClient | None:
    """The configured model, or None when it is not configured.

    Not an error by itself: sample bills and re-uploaded files are answered without it.
    """
    try:
        return create_llm_client()
    except LLMUnavailable:
        return None


def _model_unavailable() -> HTTPException:
    try:
        create_llm_client()
        reason = "模型無法使用"
    except LLMUnavailable as exc:
        reason = str(exc)
    return HTTPException(status_code=503, detail=f"單據抽取功能尚未啟用：{reason}。可以先試用範例單據。")


def _summary(job: Extraction) -> dict:
    result = job.result or {}
    return {
        "id": job.id,
        "status": job.status,
        "origin": job.origin,
        "filename": job.document.filename,
        "media_type": job.document.media_type,
        "page_count": job.page_count,
        "document_type": job.document_type,
        "needs_review": job.needs_review,
        "review_fields": result.get("review_fields", []),
        "reviewed": job.reviewed_at is not None,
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
    review = None
    if job.reviewed_at is not None:
        record = job.activity_record
        review = {
            "reviewed_at": job.reviewed_at,
            "corrections": job.corrections or [],
            "activity_record_id": job.activity_record_id,
            "record_id": record.record_id if record else None,
            "company_id": record.company_id if record else None,
            "import_batch_id": record.import_batch_id if record else None,
        }
    return ExtractionDetail(
        **_summary(job),
        review=review,
        printed_unit=job.printed_unit,
        fields=result.get("fields"),
        cross_check=result.get("cross_check"),
        llm=llm,
        raw_output=job.raw_output,
        document_available=job.document.available(),
        document_expires_at=job.document.expires_at,
    )


def _get(db: Session, extraction_id: int) -> Extraction:
    job = db.scalar(select(Extraction).options(joinedload(Extraction.document)).where(Extraction.id == extraction_id))
    if job is None:
        raise HTTPException(status_code=404, detail="找不到這筆抽取紀錄")
    return job


MODEL = Annotated[LLMClient | None, Depends(get_llm_client)]


@router.post(
    "/extractions",
    response_model=ExtractionSummary,
    status_code=202,
    responses={429: {"description": "今日的模型呼叫次數已用完"}, 503: {"description": "未設定模型"}},
)
def create(file: UploadFile, background: BackgroundTasks, db: DB, client: MODEL) -> dict:
    """Upload a bill (PDF, PNG, JPEG or WebP) and start extracting it in the background.

    Returns at once with status `queued`; poll `GET /extractions/{id}` until the status
    is `succeeded` or `failed`. A built-in sample file, or a file whose identical request
    was answered before, is answered from that recording: no model call and no use of
    the daily limit. Anything else needs the model (503 if not configured) and a call
    left today (429 otherwise).
    """
    data = file.file.read(config.MAX_DOCUMENT_BYTES + 1)
    if len(data) > config.MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail=f"檔案超過 {config.MAX_DOCUMENT_BYTES // 1024 // 1024} MB 上限")
    filename = file.filename or "upload"

    sample = sample_by_sha256(hashlib.sha256(data).hexdigest())
    if sample is not None:
        return _start(db, background, filename, data, sample.client(), origin="sample")

    try:
        document = prepare_document(data)
    except DocumentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if client is None:
        raise _model_unavailable()

    earlier = find_reusable(db, build_request(document).fingerprint(client.model))
    if earlier is not None:
        return _start(db, background, filename, data, replay_client(earlier), origin="reused", document=document)

    quota = daily_quota(db)
    if quota.remaining == 0:
        retry_after = max(int((quota.resets_at - utcnow()).total_seconds()), 1)
        raise HTTPException(
            status_code=429,
            detail=f"今天的抽取次數（{quota.limit} 次）已用完，請明天再試，或先試用範例單據",
            headers={"Retry-After": str(retry_after)},
        )
    return _start(db, background, filename, data, client, origin="model", document=document)


def _start(db: Session, background: BackgroundTasks, filename: str, data: bytes, client: LLMClient, **kwargs) -> dict:
    try:
        job = create_extraction(db, filename, data, **kwargs)
    except DocumentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    background.add_task(run_extraction, job.id, client, SessionLocal)
    return _summary(job)


@router.get("/extractions/samples", response_model=list[ExtractionSample])
def list_samples() -> list[dict]:
    """Built-in synthetic bills whose model answers were recorded in advance."""
    return [
        {
            "key": s.key,
            "title": s.title,
            "description": s.description,
            "filename": s.file,
            "media_type": s.media_type,
        }
        for s in load_samples()
    ]


@router.post("/extractions/samples/{key}", response_model=ExtractionSummary, status_code=202)
def start_sample(key: str, background: BackgroundTasks, db: DB) -> dict:
    """Run the extraction on a built-in sample: the recorded answer goes through the same
    checks as a live one. Works without a model configured and does not use the daily limit."""
    sample = sample_by_key(key)
    if sample is None:
        raise HTTPException(status_code=404, detail="找不到這份範例單據")
    return _start(db, background, sample.file, sample.read(), sample.client(), origin="sample")


@router.get("/extractions/quota", response_model=ExtractionQuota)
def get_quota(db: DB, client: MODEL) -> dict:
    """How many uploads that need the model are left today."""
    quota = daily_quota(db)
    return {
        "limit": quota.limit,
        "used": quota.used,
        "remaining": quota.remaining,
        "resets_at": quota.resets_at,
        "model_available": client is not None,
    }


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
    if document is None or document.content is None or not document.available():
        if document is not None and document.purged_at is None:
            # Expired but not yet purged: clear it now rather than wait for the next purge.
            document.content, document.purged_at = None, utcnow()
            db.commit()
        raise HTTPException(status_code=410, detail="原始檔案已超過保存期限並刪除")
    disposition = f"inline; filename*=UTF-8''{quote(document.filename)}"
    return Response(document.content, media_type=document.media_type, headers={"Content-Disposition": disposition})


@router.post("/extractions/{extraction_id}/confirm", response_model=ExtractionDetail)
def confirm(extraction_id: int, body: ExtractionConfirm, db: DB) -> ExtractionDetail:
    """Confirm the reviewed fields and store them as one activity record.

    Differences between the submitted values and the model output are kept as
    corrections. 409 if the job did not succeed, was already confirmed, or the record
    id already exists for the company; 422 if the values fail validation.
    """
    job = _get(db, extraction_id)
    try:
        confirm_extraction(
            db,
            job,
            values=body.values.model_dump(),
            company=body.company,
            site=body.site,
            department=body.department,
            record_id=body.record_id,
        )
    except ReviewConflict as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ReviewInvalid as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.expire_all()  # answer with what was stored, exactly as a later GET would
    return _detail(_get(db, extraction_id))
