"""Classification suggestions for extractions: reuse, compute, compare with the system's rule."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm import EmbeddingClient, LLMClient
from app.models import ActivityRule, ClassificationSuggestion, EmissionFactor, Extraction
from app.rag import classify
from app.rag.retrieval import Passage, knowledge_documents, knowledge_version


class SuggestionUnavailable(Exception):
    """Needs the model and none is configured, or the knowledge base is empty (HTTP 503)."""


class NothingToClassify(Exception):
    """The extraction has no activity type yet (HTTP 409)."""


# The rules table calls purchased electricity "能源間接排放" (the guideline's scope name),
# the suggestion "外購電力" (its source category); both describe the same thing.
_RULE_CATEGORY_ALIASES = {"能源間接排放": {"外購電力", "外購蒸汽"}}


@dataclass(frozen=True)
class Subject:
    activity_type: str
    unit: str | None
    document_type: str | None
    # The year of the billing period's end: the date a confirmed bill is recorded under,
    # and so the year the calculation looks up its factor for. None when not readable.
    year: int | None = None


def _year_of(value: object) -> int | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip()).year
    except ValueError:
        return None


def subject_of(job: Extraction) -> Subject:
    """What to classify: the reviewed values when confirmed, otherwise the model's."""
    if job.reviewed_values:
        values = job.reviewed_values
    else:
        fields = (job.result or {}).get("fields") or {}
        values = {name: (fields.get(name) or {}).get("value") for name in ("activity_type", "unit", "period_end")}
    activity = values.get("activity_type")
    if job.status != "succeeded" or not activity:
        raise NothingToClassify("這張單據尚未辨識出活動類型，無法提供分類建議")
    return Subject(activity, values.get("unit"), job.document_type, _year_of(values.get("period_end")))


def _passage_ref(p: Passage) -> dict[str, Any]:
    return {
        "chunk_id": p.chunk_id,
        "source_id": p.source_id,
        "document_title": p.document_title,
        "url": p.url,
        "section_title": p.section_title,
        "page_label": p.page_label,
        "pdf_page_start": p.pdf_page_start,
        "pdf_page_end": p.pdf_page_end,
    }


def suggestion_to_json(s: classify.Suggestion) -> dict[str, Any]:
    return {
        "status": s.status,
        "category": s.category,
        "scope": s.scope,
        "depends_on_use": s.depends_on_use,
        "alternatives": s.alternatives,
        "explanation": s.explanation,
        "citations": [{"marker": c.marker, **_passage_ref(c.passage), "quote": c.quote} for c in s.citations],
        "verification": {"dropped_citations": s.dropped_citations, "downgraded": s.downgraded},
    }


def get_suggestion(
    db: Session, subject: Subject, llm: LLMClient | None, embedder: EmbeddingClient | None
) -> tuple[ClassificationSuggestion, str]:
    """The stored suggestion for this kind of bill, computing it once if needed.
    Returns the row and its origin ("model" when computed now, "reused" otherwise)."""
    documents = knowledge_documents(db)
    if not documents:
        raise SuggestionUnavailable("知識庫尚未建立")
    kb_version = knowledge_version(documents)
    query = select(ClassificationSuggestion).where(
        ClassificationSuggestion.activity_type == subject.activity_type,
        ClassificationSuggestion.unit.is_(None)
        if subject.unit is None
        else ClassificationSuggestion.unit == subject.unit,
        ClassificationSuggestion.document_type.is_(None)
        if subject.document_type is None
        else ClassificationSuggestion.document_type == subject.document_type,
        ClassificationSuggestion.knowledge_version == kb_version,
        ClassificationSuggestion.prompt_version == classify.PROMPT_VERSION,
    )
    if llm is not None:
        query = query.where(ClassificationSuggestion.model == llm.model)
    stored = db.scalar(query.order_by(ClassificationSuggestion.id.desc()).limit(1))
    if stored is not None:
        return stored, "reused"
    if llm is None or embedder is None:
        raise SuggestionUnavailable("分類建議需要模型，目前尚未設定")

    suggestion = classify.suggest(db, subject.activity_type, subject.unit, subject.document_type, llm, embedder)
    call = suggestion.calls[-1]
    row = ClassificationSuggestion(
        activity_type=subject.activity_type,
        unit=subject.unit,
        document_type=subject.document_type,
        knowledge_version=kb_version,
        prompt_version=classify.PROMPT_VERSION,
        status=suggestion.status,
        result=suggestion_to_json(suggestion),
        provider=call.provider,
        model=call.model,
        input_tokens=call.usage.input_tokens,
        output_tokens=call.usage.output_tokens,
        latency_ms=call.latency_ms,
    )
    db.add(row)
    db.commit()
    return row, "model"


def _same_category(rule_category: str, suggested: str | None) -> bool:
    return suggested is not None and (
        rule_category == suggested or suggested in _RULE_CATEGORY_ALIASES.get(rule_category, set())
    )


def compare_with_rule(result: dict[str, Any], rule: ActivityRule | None) -> str:
    """How the system's rule for this activity type relates to the suggestion:
    matches / alternative (the rule is one of the listed use-dependent options) / differs / unknown."""
    if rule is None or result["status"] == "not_found" or result["scope"] is None:
        return "unknown"
    if rule.scope == result["scope"] and _same_category(rule.category, result["category"]):
        return "matches"
    for option in result["alternatives"]:
        if rule.scope == option["scope"] and _same_category(rule.category, option["category"]):
            return "alternative"
    return "differs"


def current_rule_and_factor(db: Session, subject: Subject) -> tuple[ActivityRule | None, EmissionFactor | None]:
    """The rule for the activity type, and the factor the calculation would use for this bill.

    Matched like the calculator does: same activity type, unit and year, with no fallback
    to another year. A bill without a unit or a readable year gets no factor, as it would
    in the calculation."""
    rule = db.get(ActivityRule, subject.activity_type)
    factor = None
    if subject.unit and subject.year is not None:
        factor = db.scalar(
            select(EmissionFactor).where(
                EmissionFactor.activity_type == subject.activity_type,
                EmissionFactor.unit == subject.unit,
                EmissionFactor.valid_year == subject.year,
            )
        )
    return rule, factor
