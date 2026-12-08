"""Question answering: rewrite → retrieve → answer → verify citations.

The model's answer is not trusted as is. Every citation must point to a passage that
was actually retrieved, and its quote must appear in that passage (whitespace and
full/half-width forms ignored). Citations that fail are dropped, along with their [n]
markers in the answer. An "answered" or "partial" reply left without any verified
citation is downgraded to "not_found": an answer the system cannot back up is not
shown as one.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.llm import EmbeddingClient, LLMClient, StructuredRequest, StructuredResponse

from .prompt import (
    ANSWER_INSTRUCTIONS,
    ANSWER_PROMPT_VERSION,
    ANSWER_SCHEMA,
    ANSWER_STATUSES,
    PROMPT_VERSION,
    REWRITE_INSTRUCTIONS,
    REWRITE_PROMPT_VERSION,
    REWRITE_SCHEMA,
    format_passages,
)
from .retrieval import Passage, search

TOP_K = 6  # passages given to the answer model
PER_QUERY_K = 8  # candidates per query before merging
RELATED_SHOWN = 3  # passages listed under a "not_found" answer
MAX_QUERIES = 3  # rewrites kept, besides the original question

NOT_FOUND_UNVERIFIED = "模型的回答無法對應到知識庫的原文，為避免提供沒有依據的內容，這題視為查無依據。"


class KnowledgeBaseEmpty(Exception):
    """Nothing has been ingested yet."""


@dataclass(frozen=True)
class Citation:
    marker: int  # the [n] used in the answer
    passage: Passage
    quote: str


@dataclass
class Verification:
    dropped_citations: int = 0  # citations removed because they could not be verified
    downgraded: bool = False  # the model's status was changed to not_found


@dataclass
class QAResult:
    status: str
    answer: str
    citations: list[Citation]
    missing: str | None
    related: list[Passage]  # top passages shown when nothing answers the question
    queries: list[str]
    verification: Verification
    calls: list[StructuredResponse] = field(default_factory=list)
    passages: list[Passage] = field(default_factory=list)  # what the answer model saw, best first

    @property
    def input_tokens(self) -> int:
        return sum(call.usage.input_tokens for call in self.calls)

    @property
    def output_tokens(self) -> int:
        return sum(call.usage.output_tokens for call in self.calls)

    @property
    def latency_ms(self) -> int:
        return sum(call.latency_ms for call in self.calls)


def normalize(text: str) -> str:
    """For comparing a quote with its passage: NFKC folds full-width forms, and all
    whitespace goes, since PDF line breaks fall in the middle of sentences."""
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text))


def quote_in_passage(quote: str, passage_text: str) -> bool:
    """True when every part of the quote (split at an ellipsis) occurs in the passage."""
    haystack = normalize(passage_text)
    parts = [normalize(part) for part in re.split(r"…+|\.{3,}", quote)]
    parts = [part for part in parts if part]
    return bool(parts) and all(part in haystack for part in parts)


def rewrite_queries(question: str, llm: LLMClient) -> tuple[list[str], StructuredResponse]:
    response = llm.generate_structured(
        StructuredRequest(
            task="qa_rewrite",
            prompt_version=REWRITE_PROMPT_VERSION,
            instructions=REWRITE_INSTRUCTIONS,
            user_text=question,
            schema_name="qa_rewrite",
            schema=REWRITE_SCHEMA,
            max_output_tokens=1000,
        )
    )
    queries: list[str] = []
    for query in response.data.get("queries") or []:
        query = str(query).strip()
        if query and query != question and query not in queries:
            queries.append(query)
    return queries[:MAX_QUERIES], response


def _answer_request(question: str, passages: list[Passage]) -> StructuredRequest:
    numbered = [(i, p.document_title, p.page_label, p.text) for i, p in enumerate(passages, start=1)]
    return StructuredRequest(
        task="qa_answer",
        prompt_version=ANSWER_PROMPT_VERSION,
        instructions=ANSWER_INSTRUCTIONS,
        user_text=f"問題：{question}\n\n參考段落：\n\n{format_passages(numbered)}",
        schema_name="qa_answer",
        schema=ANSWER_SCHEMA,
        max_output_tokens=3000,
    )


def remove_markers(answer: str, keep: set[int]) -> str:
    def replace(match: re.Match[str]) -> str:
        numbers = [int(n) for n in re.findall(r"\d+", match.group(0))]
        kept = [n for n in numbers if n in keep]
        return f"[{', '.join(map(str, kept))}]" if kept else ""

    cleaned = re.sub(r"\[\s*\d+(?:\s*[,，、]\s*\d+)*\s*\]", replace, answer)
    return re.sub(r"[ \t]+([。，；：、])", r"\1", cleaned).strip()


def check_citations(items: list[dict] | None, passages: list[Passage]) -> tuple[list[Citation], int]:
    """Keeps the citations whose quote occurs in the cited passage; returns them and how many were dropped."""
    citations: list[Citation] = []
    seen: set[int] = set()
    dropped = 0
    for item in items or []:
        number, quote = item.get("passage"), str(item.get("quote") or "").strip()
        valid = (
            isinstance(number, int)
            and 1 <= number <= len(passages)
            and quote_in_passage(quote, passages[number - 1].text)
        )
        if not valid:
            dropped += 1
        elif number not in seen:
            seen.add(number)
            citations.append(Citation(number, passages[number - 1], quote))
    return citations, dropped


def verify(data: dict, passages: list[Passage]) -> tuple[str, str, list[Citation], str | None, Verification]:
    """Checks the model's answer against the passages it was given."""
    status = data.get("status") if data.get("status") in ANSWER_STATUSES else "not_found"
    answer = str(data.get("answer") or "").strip()
    missing = data.get("missing") or None
    citations, dropped = check_citations(data.get("citations"), passages)
    check = Verification(dropped_citations=dropped)
    seen = {c.marker for c in citations}

    if status == "not_found":
        return status, answer or "知識庫中找不到這個問題的依據。", [], None, check
    if not citations:
        check.downgraded = True
        return "not_found", NOT_FOUND_UNVERIFIED, [], None, check
    return status, remove_markers(answer, seen), citations, missing if status == "partial" else None, check


def answer_question(
    session: Session,
    question: str,
    llm: LLMClient,
    embedder: EmbeddingClient,
    *,
    rewrite: bool = True,
    top_k: int = TOP_K,
) -> QAResult:
    calls: list[StructuredResponse] = []
    queries: list[str] = []
    if rewrite:
        queries, rewrite_call = rewrite_queries(question, llm)
        calls.append(rewrite_call)

    vectors = embedder.embed([question, *queries]).vectors
    passages = search(session, vectors, top_k, PER_QUERY_K)
    if not passages:
        raise KnowledgeBaseEmpty("知識庫尚未建立")

    answer_call = llm.generate_structured(_answer_request(question, passages))
    calls.append(answer_call)
    status, answer, citations, missing, check = verify(answer_call.data, passages)
    return QAResult(
        status=status,
        answer=answer,
        citations=citations,
        missing=missing,
        related=passages[:RELATED_SHOWN] if status == "not_found" else [],
        queries=queries,
        verification=check,
        calls=calls,
        passages=passages,
    )


__all__ = [
    "PROMPT_VERSION",
    "Citation",
    "KnowledgeBaseEmpty",
    "QAResult",
    "Verification",
    "answer_question",
    "normalize",
    "quote_in_passage",
    "verify",
]
