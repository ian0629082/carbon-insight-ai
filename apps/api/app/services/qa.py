"""Q&A requests: serve a recorded example or reuse an earlier answer, enforce the daily
limit, run the pipeline, log it.

The response body is built once from the pipeline result and stored in `qa_logs.result`,
so a reused answer is byte-for-byte what was shown the first time, with its citations.
"""

from __future__ import annotations

import hashlib
import logging
import re
import unicodedata
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import config
from app.llm import EmbeddingClient, LLMClient, LLMResponseError, LLMUnavailable
from app.models import QALog, utcnow
from app.rag.qa import PROMPT_VERSION, QAResult, answer_question
from app.rag.retrieval import Passage, knowledge_documents, knowledge_version
from app.rag.samples import recorded_answer
from app.services.extractions import TAIPEI, Quota

logger = logging.getLogger(__name__)

EXCERPT_CHARS = 200  # how much of a related passage is shown under a "not_found" answer


class KnowledgeBaseMissing(Exception):
    """No document has been ingested (HTTP 503)."""


class QAUnavailable(Exception):
    """The question needs the model, and it is not configured or cannot be reached (HTTP 503)."""


class QALimitReached(Exception):
    """Today's model answers are used up (HTTP 429)."""

    def __init__(self, quota: Quota):
        super().__init__(f"今天的問答次數（{quota.limit} 次）已用完")
        self.quota = quota


class QAFailed(Exception):
    """The model answered with something unusable (HTTP 502). The attempt is logged."""


def question_key(question: str) -> str:
    """Same key for questions that differ only in spacing, width or a trailing question mark."""
    text = unicodedata.normalize("NFKC", question).strip()
    text = re.sub(r"\s+", " ", text).rstrip("?？ ")
    return hashlib.sha256(text.lower().encode("utf-8")).hexdigest()


def daily_qa_quota(db: Session, now: datetime | None = None) -> Quota:
    """Model answers started today (Taiwan time), failed ones included: they were paid for."""
    local = (now or utcnow()).astimezone(TAIPEI)
    day_start = local.replace(hour=0, minute=0, second=0, microsecond=0)
    used = db.scalar(
        select(func.count())
        .select_from(QALog)
        .where(QALog.origin == "model", QALog.created_at >= day_start.astimezone(UTC))
    )
    return Quota(config.DAILY_QA_LIMIT, used or 0, (day_start + timedelta(days=1)).astimezone(UTC))


def _passage_out(passage: Passage) -> dict[str, Any]:
    return {
        "chunk_id": passage.chunk_id,
        "source_id": passage.source_id,
        "document_title": passage.document_title,
        "url": passage.url,
        "section_title": passage.section_title,
        "page_label": passage.page_label,
        "pdf_page_start": passage.pdf_page_start,
        "pdf_page_end": passage.pdf_page_end,
    }


def result_to_json(result: QAResult) -> dict[str, Any]:
    return {
        "status": result.status,
        "answer": result.answer,
        "citations": [{"marker": c.marker, **_passage_out(c.passage), "quote": c.quote} for c in result.citations],
        "missing": result.missing,
        "related": [
            {**_passage_out(p), "excerpt": p.text[:EXCERPT_CHARS], "score": round(p.score, 4)} for p in result.related
        ],
        "queries": result.queries,
        "verification": {
            "dropped_citations": result.verification.dropped_citations,
            "downgraded": result.verification.downgraded,
        },
    }


def find_reusable(db: Session, key: str, kb_version: str, model: str | None) -> QALog | None:
    """The latest model answer to the same question, knowledge base and prompt.

    With a model configured, only its own answers are reused; without one, any earlier
    answer is better than none.
    """
    query = select(QALog).where(
        QALog.question_key == key,
        QALog.knowledge_version == kb_version,
        QALog.prompt_version == PROMPT_VERSION,
        QALog.origin == "model",
        QALog.status != "failed",
        QALog.result.is_not(None),
    )
    if model is not None:
        query = query.where(QALog.model == model)
    return db.scalar(query.order_by(QALog.id.desc()).limit(1))


def ask(db: Session, question: str, llm: LLMClient | None, embedder: EmbeddingClient | None) -> QALog:
    question = question.strip()
    documents = knowledge_documents(db)
    if not documents:
        raise KnowledgeBaseMissing("知識庫尚未建立，請先執行 python -m scripts.ingest_knowledge")
    kb_version = knowledge_version(documents)
    key = question_key(question)

    recorded = recorded_answer(key, kb_version, PROMPT_VERSION)
    if recorded is not None:
        log = QALog(
            question=question,
            question_key=key,
            knowledge_version=kb_version,
            prompt_version=PROMPT_VERSION,
            status=recorded.status,
            origin="sample",
            result=recorded.result,
            provider=recorded.provider,
            model=recorded.model,
            input_tokens=recorded.input_tokens,
            output_tokens=recorded.output_tokens,
            latency_ms=recorded.latency_ms,
        )
        db.add(log)
        db.commit()
        return log

    earlier = find_reusable(db, key, kb_version, llm.model if llm else None)
    if earlier is not None:
        log = QALog(
            question=question,
            question_key=key,
            knowledge_version=kb_version,
            prompt_version=PROMPT_VERSION,
            status=earlier.status,
            origin="reused",
            result=earlier.result,
            provider=earlier.provider,
            model=earlier.model,
        )
        db.add(log)
        db.commit()
        return log

    if llm is None or embedder is None:
        raise QAUnavailable("問答功能尚未設定模型")
    quota = daily_qa_quota(db)
    if quota.remaining == 0:
        raise QALimitReached(quota)

    log = QALog(
        question=question,
        question_key=key,
        knowledge_version=kb_version,
        prompt_version=PROMPT_VERSION,
        status="failed",
        origin="model",
        provider=llm.provider,
        model=llm.model,
    )
    try:
        result = answer_question(db, question, llm, embedder)
    except (LLMUnavailable, LLMResponseError) as exc:
        db.rollback()
        log.error_code = "llm_unavailable" if isinstance(exc, LLMUnavailable) else "llm_bad_response"
        log.error_message = str(exc)[:500]
        db.add(log)
        db.commit()
        if isinstance(exc, LLMUnavailable):
            raise QAUnavailable(str(exc)) from exc
        raise QAFailed(str(exc)) from exc

    log.status = result.status
    log.result = result_to_json(result)
    log.input_tokens, log.output_tokens, log.latency_ms = result.input_tokens, result.output_tokens, result.latency_ms
    if result.calls:
        log.model = result.calls[-1].model  # as reported by the provider
    db.add(log)
    db.commit()
    return log
