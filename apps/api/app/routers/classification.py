from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.llm import EmbeddingClient, LLMClient, LLMResponseError, LLMUnavailable
from app.routers.extractions import _get, get_llm_client
from app.routers.qa import get_embedder
from app.schemas import ClassificationOut
from app.services.classification import (
    NothingToClassify,
    SuggestionUnavailable,
    compare_with_rule,
    current_rule_and_factor,
    get_suggestion,
    subject_of,
)

router = APIRouter(prefix="/api/v1", tags=["extractions"])
DB = Annotated[Session, Depends(get_db)]
MODEL = Annotated[LLMClient | None, Depends(get_llm_client)]
EMBEDDER = Annotated[EmbeddingClient | None, Depends(get_embedder)]


@router.get(
    "/extractions/{extraction_id}/classification",
    response_model=ClassificationOut,
    responses={
        409: {"description": "尚未辨識出活動類型"},
        502: {"description": "模型回應無法使用"},
        503: {"description": "未設定模型或知識庫尚未建立"},
    },
)
def get_classification(extraction_id: int, db: DB, llm: MODEL, embedder: EMBEDDER) -> ClassificationOut:
    """Suggested emission source category and scope for this bill, with verified citations,
    next to the classification and factor the system will actually use. The factor is
    looked up for the year of the billing period's end, as the calculation does.

    The suggestion depends only on the activity type, unit and document type, so it is
    computed once per combination (and per knowledge-base and prompt version) and then
    served from storage (`origin: reused`). It is advice for the reviewer: confirming the
    bill does not change the rules or factors.
    """
    job = _get(db, extraction_id)
    try:
        subject = subject_of(job)
        row, origin = get_suggestion(db, subject, llm, embedder)
    except NothingToClassify as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (SuggestionUnavailable, LLMUnavailable) as exc:
        raise HTTPException(status_code=503, detail=f"分類建議目前無法使用：{exc}") from exc
    except LLMResponseError as exc:
        raise HTTPException(status_code=502, detail="模型的回應無法使用，請稍後再試") from exc

    rule, factor = current_rule_and_factor(db, subject)
    result = row.result
    return ClassificationOut(
        activity_type=subject.activity_type,
        unit=subject.unit,
        document_type=subject.document_type,
        **result,
        current_rule={"scope": rule.scope, "category": rule.category} if rule else None,
        rule_status=compare_with_rule(result, rule),
        factor_year=subject.year,
        current_factor=(
            {
                "factor_code": factor.factor_code,
                "factor_value": factor.factor_value,
                "factor_unit": factor.factor_unit,
                "valid_year": factor.valid_year,
                "source": factor.source,
                "version": factor.version,
                "is_demo": "示範" in factor.source,
            }
            if factor
            else None
        ),
        origin=origin,
        knowledge_version=row.knowledge_version,
        llm={
            "provider": row.provider,
            "model": row.model,
            "prompt_version": row.prompt_version,
            "input_tokens": row.input_tokens if origin == "model" else None,
            "output_tokens": row.output_tokens if origin == "model" else None,
            "latency_ms": row.latency_ms if origin == "model" else None,
        },
        created_at=row.created_at,
    )
