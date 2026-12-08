"""Classification suggestion for an extracted bill: emission source category and scope,
with cited evidence from the knowledge base.

Why only the classification, not the factor value: the official factors are published
per unit of energy (kg/TJ) and need a heating value to become kg per litre or m³,
which the knowledge base does not hold. So the value used in calculations still comes
from the emission_factors table, and the suggestion tells the reviewer whether the
system's rule for this activity type agrees with the cited guidance, and when it
depends on how the fuel was used (diesel in a generator is stationary combustion, in a
truck mobile combustion; a bill rarely says which).

The answer is checked like a Q&A answer: a suggestion without any verified citation is
reported as not_found, never shown as if it were backed by the documents.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session

from app.llm import EmbeddingClient, LLMClient, StructuredRequest, StructuredResponse

from .prompt import format_passages
from .qa import Citation, check_citations, remove_markers
from .retrieval import Passage, search

PROMPT_VERSION = "classification/v1"
TOP_K = 6
PER_QUERY_K = 8

SCOPES = ["Scope 1", "Scope 2"]
CATEGORIES = ["固定燃燒", "移動燃燒", "製程", "逸散", "外購電力", "外購蒸汽"]

# What the bill tells about where the activity happened; helps the model pick between
# alternatives (a fuel receipt from a petrol station usually means a vehicle).
DOCUMENT_CONTEXT = {
    "electricity_bill": "單據是電力公司的電費帳單",
    "gas_bill": "單據是天然氣公司的瓦斯帳單",
    "fuel_receipt": "單據是加油站的加油收據",
    "fuel_statement": "單據是油品公司的月結對帳單",
}

INSTRUCTIONS = """\
你是台灣溫室氣體盤查的分類助理。根據使用者訊息中編號的參考段落，判斷這項活動資料的排放源類別與範疇。
只能根據參考段落判斷，不得使用段落以外的知識。

- category：固定燃燒、移動燃燒、製程、逸散、外購電力、外購蒸汽之一；無法判斷時為 null。
- scope：Scope 1（直接排放）或 Scope 2（能源間接排放）；無法判斷時為 null。
- 若分類取決於用途（例如柴油用於發電機或用於車輛），選出依單據情境最可能的一種，
  depends_on_use 設為 true，並在 alternatives 列出其他可能的分類與適用條件。
- status：answered（段落足以判斷）、partial（只能判斷一部分，例如只知範疇不知類別）、
  not_found（段落無法判斷）。
- explanation：用台灣繁體中文兩三句說明判斷依據，句末標註段落編號，例如 [2]。
- citations：每個用到的段落編號與逐字複製的原文（不超過 80 字，不可改寫）。"""

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "status": {"type": "string", "enum": ["answered", "partial", "not_found"]},
        "category": {"type": ["string", "null"], "enum": [*CATEGORIES, None]},
        "scope": {"type": ["string", "null"], "enum": [*SCOPES, None]},
        "depends_on_use": {"type": "boolean"},
        "alternatives": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "category": {"type": "string", "enum": CATEGORIES},
                    "scope": {"type": "string", "enum": SCOPES},
                    "condition": {"type": "string", "description": "適用這個分類的情況"},
                },
                "required": ["category", "scope", "condition"],
                "additionalProperties": False,
            },
        },
        "explanation": {"type": "string"},
        "citations": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"passage": {"type": "integer"}, "quote": {"type": "string"}},
                "required": ["passage", "quote"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["status", "category", "scope", "depends_on_use", "alternatives", "explanation", "citations"],
    "additionalProperties": False,
}


@dataclass
class Suggestion:
    status: str  # answered / partial / not_found
    category: str | None
    scope: str | None
    depends_on_use: bool
    alternatives: list[dict[str, str]]
    explanation: str
    citations: list[Citation]
    dropped_citations: int = 0
    downgraded: bool = False
    calls: list[StructuredResponse] = field(default_factory=list)


def describe(activity_type: str, unit: str | None, document_type: str | None) -> str:
    context = DOCUMENT_CONTEXT.get(document_type or "", "")
    unit_text = f"（單位 {unit}）" if unit else ""
    return f"活動資料：{activity_type}{unit_text}。{context + '。' if context else ''}"


def queries_for(activity_type: str, document_type: str | None) -> list[str]:
    """Search wording: the guideline's terms for categories and scopes, plus the activity."""
    base = describe(activity_type, None, document_type)
    return [
        f"{base}屬於哪一類排放源？直接排放或能源間接排放？",
        f"{activity_type} 固定燃燒排放源 移動燃燒排放源 直接排放 能源間接排放 外購電力",
        f"{activity_type} emissions scope 1 stationary combustion mobile combustion scope 2 purchased electricity",
    ]


def suggest(
    session: Session,
    activity_type: str,
    unit: str | None,
    document_type: str | None,
    llm: LLMClient,
    embedder: EmbeddingClient,
) -> Suggestion:
    passages: list[Passage] = search(
        session, embedder.embed(queries_for(activity_type, document_type)).vectors, TOP_K, PER_QUERY_K
    )
    numbered = [(i, p.document_title, p.page_label, p.text) for i, p in enumerate(passages, start=1)]
    response = llm.generate_structured(
        StructuredRequest(
            task="classification",
            prompt_version=PROMPT_VERSION,
            instructions=INSTRUCTIONS,
            user_text=f"{describe(activity_type, unit, document_type)}\n\n參考段落：\n\n{format_passages(numbered)}",
            schema_name="classification",
            schema=SCHEMA,
            max_output_tokens=2500,  # a cap, not a target: reasoning models spend part of it before answering
        )
    )
    data = response.data
    citations, dropped = check_citations(data.get("citations"), passages)
    status = data.get("status") if data.get("status") in ("answered", "partial", "not_found") else "not_found"
    suggestion = Suggestion(
        status=status,
        category=data.get("category") if data.get("category") in CATEGORIES else None,
        scope=data.get("scope") if data.get("scope") in SCOPES else None,
        depends_on_use=bool(data.get("depends_on_use")),
        alternatives=[
            {"category": a["category"], "scope": a["scope"], "condition": str(a.get("condition", ""))}
            for a in data.get("alternatives") or []
            if a.get("category") in CATEGORIES and a.get("scope") in SCOPES
        ],
        explanation=remove_markers(str(data.get("explanation") or ""), {c.marker for c in citations}),
        citations=citations,
        dropped_citations=dropped,
        calls=[response],
    )
    if suggestion.status != "not_found" and not citations:
        # A classification nobody can trace to the documents is not offered as one.
        suggestion.status, suggestion.category, suggestion.scope = "not_found", None, None
        suggestion.depends_on_use, suggestion.alternatives = False, []
        suggestion.explanation = "模型的判斷無法對應到知識庫的原文，因此不提供分類建議。"
        suggestion.downgraded = True
    if suggestion.status == "not_found":
        suggestion.citations = []
    return suggestion
