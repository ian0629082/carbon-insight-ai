from __future__ import annotations

from functools import cache
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.llm import CachedEmbeddingClient, EmbeddingClient, LLMClient, LLMUnavailable, create_embedding_client
from app.models import KnowledgeChunk, QALog, utcnow
from app.rag.qa import PROMPT_VERSION
from app.rag.retrieval import knowledge_documents, knowledge_version
from app.rag.samples import usable_recordings
from app.routers.extractions import get_llm_client
from app.schemas import QARequest, QAResponse, QAScope
from app.services.qa import (
    KnowledgeBaseMissing,
    QAFailed,
    QALimitReached,
    QAUnavailable,
    ask,
    daily_qa_quota,
)

router = APIRouter(prefix="/api/v1", tags=["qa"])
DB = Annotated[Session, Depends(get_db)]
MODEL = Annotated[LLMClient | None, Depends(get_llm_client)]


@cache
def _shared_embedder() -> EmbeddingClient:
    # One in-memory cache per process: repeated demo questions skip the embedding call.
    return CachedEmbeddingClient(create_embedding_client())


def get_embedder() -> EmbeddingClient | None:
    try:
        return _shared_embedder()
    except LLMUnavailable:
        return None


EMBEDDER = Annotated[EmbeddingClient | None, Depends(get_embedder)]


def _response(log: QALog) -> QAResponse:
    result = log.result or {}
    return QAResponse(
        id=log.id,
        question=log.question,
        status=result["status"],
        answer=result["answer"],
        citations=result["citations"],
        missing=result.get("missing"),
        related=result.get("related", []),
        queries=result.get("queries", []),
        verification=result["verification"],
        origin=log.origin,
        knowledge_version=log.knowledge_version,
        llm={
            "provider": log.provider,
            "model": log.model,
            "prompt_version": log.prompt_version,
            "input_tokens": log.input_tokens,
            "output_tokens": log.output_tokens,
            "latency_ms": log.latency_ms,
        },
        created_at=log.created_at,
    )


@router.post(
    "/qa",
    response_model=QAResponse,
    responses={
        429: {"description": "今日的問答次數已用完"},
        502: {"description": "模型回應無法使用"},
        503: {"description": "未設定模型，或知識庫尚未建立"},
    },
)
def ask_question(body: QARequest, db: DB, llm: MODEL, embedder: EMBEDDER) -> QAResponse:
    """Answer a question from the knowledge base, with verified citations.

    `status` tells how much of the answer is backed by the documents:
    `answered` (fully), `partial` (see `missing`) or `not_found` (nothing in the
    knowledge base answers it; `related` lists the closest passages for reference).
    Every citation's quote has been checked against the passage text.

    Two kinds of question are answered without the model and without using the daily
    limit: an example question with a recorded answer (`origin: sample`, listed in
    `GET /qa/scope`), and a question asked before against the same knowledge base and
    prompt (`origin: reused`).
    """
    try:
        log = ask(db, body.question, llm, embedder)
    except KnowledgeBaseMissing as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except QAUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"問答功能目前無法使用：{exc}") from exc
    except QALimitReached as exc:
        retry_after = max(int((exc.quota.resets_at - utcnow()).total_seconds()), 1)
        raise HTTPException(
            status_code=429, detail=f"{exc}，請明天再試", headers={"Retry-After": str(retry_after)}
        ) from exc
    except QAFailed as exc:
        raise HTTPException(status_code=502, detail="模型的回應無法使用，請稍後再試") from exc
    return _response(log)


@router.get("/qa/scope", response_model=QAScope)
def get_scope(db: DB, llm: MODEL, embedder: EMBEDDER) -> dict:
    """What the knowledge base covers, and how many model answers are left today.

    Shown on the Q&A page so users know what can be asked before asking it.
    """
    documents = knowledge_documents(db)
    counts = dict(
        db.execute(select(KnowledgeChunk.document_id, func.count()).group_by(KnowledgeChunk.document_id)).all()
    )
    quota = daily_qa_quota(db)
    kb_version = knowledge_version(documents) if documents else None
    examples = usable_recordings(kb_version, PROMPT_VERSION) if kb_version else ()
    return {
        "documents": [
            {
                "source_id": d.source_id,
                "title": d.title,
                "publisher": d.publisher,
                "url": d.url,
                "language": d.language,
                "page_count": d.page_count,
                "chunk_count": counts.get(d.id, 0),
                "ingested_at": d.ingested_at,
            }
            for d in documents
        ],
        "knowledge_version": kb_version,
        "limit": quota.limit,
        "used": quota.used,
        "remaining": quota.remaining,
        "resets_at": quota.resets_at,
        "model_available": llm is not None and embedder is not None,
        "examples": [a.question for a in examples],
    }
