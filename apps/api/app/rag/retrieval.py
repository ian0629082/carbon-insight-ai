"""Vector search over knowledge_chunks.

Several query vectors can be searched at once (the question plus its rewrites). Their
rankings are merged by reciprocal rank fusion: a passage scores sum(1 / (RRF_K + rank))
over the queries that found it. Merging by raw similarity instead let one rewrite fill
every slot (a Chinese rewrite of an English question outscoring the question itself);
on the evaluation set (eval/rag_eval.py) RRF lifted Recall@6 from 67% to 80%.

PostgreSQL uses pgvector's cosine distance (served by the HNSW index). SQLite, used in
local tests, has no vector type, so there the similarity is computed in Python over all
rows; fine for a test-sized table, never used in production.
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.models import KnowledgeChunk, KnowledgeDocument


@dataclass(frozen=True)
class Passage:
    chunk_id: int
    source_id: str
    document_title: str
    url: str
    section_title: str | None
    pdf_page_start: int
    pdf_page_end: int
    page_label_start: str
    page_label_end: str
    text: str
    score: float  # cosine similarity, 1 = same direction

    @property
    def page_label(self) -> str:
        if self.page_label_start == self.page_label_end:
            return self.page_label_start
        return f"{self.page_label_start}～{self.page_label_end}"


def _passage(chunk: KnowledgeChunk, score: float) -> Passage:
    document = chunk.document
    return Passage(
        chunk_id=chunk.id,
        source_id=document.source_id,
        document_title=document.title,
        url=document.url,
        section_title=chunk.section_title,
        pdf_page_start=chunk.pdf_page_start,
        pdf_page_end=chunk.pdf_page_end,
        page_label_start=chunk.page_label_start,
        page_label_end=chunk.page_label_end,
        text=chunk.text,
        score=score,
    )


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def _search_one(session: Session, vector: list[float], limit: int) -> list[tuple[KnowledgeChunk, float]]:
    if session.get_bind().dialect.name == "postgresql":
        distance = KnowledgeChunk.embedding.cosine_distance(vector)
        rows = session.execute(
            select(KnowledgeChunk, distance.label("distance"))
            .options(joinedload(KnowledgeChunk.document))
            .order_by(distance)
            .limit(limit)
        ).all()
        return [(chunk, 1.0 - float(dist)) for chunk, dist in rows]
    chunks = session.scalars(select(KnowledgeChunk).options(joinedload(KnowledgeChunk.document))).all()
    scored = sorted(((c, _cosine(vector, c.embedding)) for c in chunks), key=lambda item: item[1], reverse=True)
    return scored[:limit]


RRF_K = 60  # the usual constant; damps the gap between rank 1 and rank 2


def search(session: Session, vectors: Sequence[list[float]], limit: int, per_query: int | None = None) -> list[Passage]:
    """The `limit` best passages for `vectors`, fused by reciprocal rank, best first.

    Each passage's `score` is still its best cosine similarity over the queries, for
    display; the order comes from the fused rank.
    """
    fused: dict[int, float] = {}
    best: dict[int, tuple[KnowledgeChunk, float]] = {}
    for vector in vectors:
        for rank, (chunk, score) in enumerate(_search_one(session, vector, per_query or limit), start=1):
            fused[chunk.id] = fused.get(chunk.id, 0.0) + 1.0 / (RRF_K + rank)
            if chunk.id not in best or score > best[chunk.id][1]:
                best[chunk.id] = (chunk, score)
    # Ties go to the passage an earlier query found: vectors[0] is the question as asked,
    # and the rewrites come after it (sorted() is stable; dicts keep insertion order).
    order = sorted(fused, key=fused.__getitem__, reverse=True)[:limit]
    return [_passage(*best[chunk_id]) for chunk_id in order]


def knowledge_documents(session: Session) -> list[KnowledgeDocument]:
    return list(session.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.id)))


def knowledge_version(documents: Sequence[KnowledgeDocument]) -> str:
    """Identifies what the index contains: which files, chunked and embedded how.

    Stored with every answer, and part of the reuse key: an answer given before a
    document was added or re-chunked is not served again from the log.
    """
    parts = sorted(f"{d.source_id}:{d.sha256}:{d.chunking_version}:{d.embedding_model}" for d in documents)
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]
