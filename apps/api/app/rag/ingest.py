"""Loads the knowledge base into knowledge_documents / knowledge_chunks.

One document at a time, each in its own transaction: extract pages, chunk, embed, then
replace the document's rows. A document is skipped when the stored copy came from the
same file (SHA-256), embedding model and chunking version, so re-running is cheap and
only changed inputs are redone.

The file's hash must match the one pinned in sources.json: ingesting a file nobody has
checked would silently change what the answers cite.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm import EmbeddingClient
from app.models import KnowledgeChunk, KnowledgeDocument

from .chunking import CHUNKING_VERSION, Chunk, chunk_pages
from .pdf_text import extract_pages

# Only these roles are searchable; "eval-seed" files supply evaluation questions and
# must stay out of the index, or the evaluation would find its own answer key.
INDEXED_ROLES = frozenset({"knowledge"})


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    publisher: str
    role: str
    language: str
    url: str
    filename: str
    sha256: str | None
    page_label_offset: int | None = None

    @property
    def indexed(self) -> bool:
        return self.role in INDEXED_ROLES and self.filename.lower().endswith(".pdf")


def load_sources(manifest: Path) -> list[Source]:
    fields = Source.__dataclass_fields__
    return [
        Source(**{k: v for k, v in item.items() if k in fields}) for item in json.loads(manifest.read_text("utf-8"))
    ]


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


class IngestError(Exception):
    pass


@dataclass(frozen=True)
class IngestResult:
    source_id: str
    status: str  # "ingested" or "unchanged"
    pages: int = 0
    chunks: int = 0
    embedded: int = 0  # vectors fetched from the provider
    cached: int = 0  # vectors reused from the embedding cache
    input_tokens: int = 0


def build_chunks(source: Source, path: Path) -> tuple[int, list[Chunk]]:
    pages = extract_pages(path, source.page_label_offset)
    return len(pages), chunk_pages(pages, source.language)


def ingest_source(
    session: Session, source: Source, path: Path, embedder: EmbeddingClient, *, force: bool = False
) -> IngestResult:
    if not source.indexed:
        raise IngestError(f"{source.id} is not a searchable document (role {source.role})")
    if not source.sha256:
        raise IngestError(f"{source.id} has no pinned sha256; run scripts.download_knowledge --pin first")
    actual = file_sha256(path)
    if actual != source.sha256:
        raise IngestError(f"{source.id}: file hash {actual[:12]}... does not match the pinned {source.sha256[:12]}...")

    existing = session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.source_id == source.id))
    if (
        not force
        and existing is not None
        and existing.sha256 == actual
        and existing.embedding_model == embedder.model
        and existing.chunking_version == CHUNKING_VERSION
    ):
        return IngestResult(source.id, "unchanged", existing.page_count, len(existing.chunks))

    page_count, chunks = build_chunks(source, path)
    if not chunks:
        raise IngestError(f"{source.id}: no text found")
    response = embedder.embed([chunk.embedding_text(source.title) for chunk in chunks])

    if existing is not None:
        session.delete(existing)
        session.flush()
    document = KnowledgeDocument(
        source_id=source.id,
        title=source.title,
        publisher=source.publisher,
        url=source.url,
        sha256=actual,
        language=source.language,
        page_count=page_count,
        embedding_model=embedder.model,
        chunking_version=CHUNKING_VERSION,
    )
    document.chunks = [
        KnowledgeChunk(
            chunk_index=chunk.index,
            pdf_page_start=chunk.pdf_page_start,
            pdf_page_end=chunk.pdf_page_end,
            page_label_start=chunk.page_label_start,
            page_label_end=chunk.page_label_end,
            section_title=chunk.section_title[:300] if chunk.section_title else None,
            text=chunk.text,
            embedding=vector,
        )
        for chunk, vector in zip(chunks, response.vectors, strict=True)
    ]
    session.add(document)
    session.commit()
    return IngestResult(
        source.id,
        "ingested",
        page_count,
        len(chunks),
        embedded=len(chunks) - response.cached,
        cached=response.cached,
        input_tokens=response.input_tokens,
    )
