"""Database tables.

Changes from the v1 SQLite schema:
- `import_batches` replaces `import_logs`: one row per upload (v1 wrote one row per
  company with whole-file counts), and every activity record points to the batch it
  came from, so each number can be traced back to its source file.
- `activity_rules` moves from CSV into the database next to `emission_factors`.
- Surrogate integer keys everywhere; v1's `factor_id` becomes `factor_code`.
- Reduction targets are not migrated yet (out of scope for phase 1).

Phase 2 adds `source_documents` (uploaded bills) and `extractions` (one LLM extraction
run per upload: job status, model, prompt version, raw output and checked fields).

Phase 3 adds `knowledge_documents` (source files of the RAG knowledge base),
`knowledge_chunks` (text passages with their page numbers and embedding vectors, searched
with pgvector), `qa_logs` (every question and its answer) and
`classification_suggestions` (cited category/scope per kind of bill). See docs/phase3-plan.md.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, deferred, mapped_column, relationship

from app import config
from app.db import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class Company(Base):
    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Site(Base):
    __tablename__ = "sites"
    __table_args__ = (UniqueConstraint("company_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("company_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    source_rows: Mapped[int] = mapped_column(Integer)
    imported_rows: Mapped[int] = mapped_column(Integer)
    invalid_rows: Mapped[int] = mapped_column(Integer)
    duplicate_rows: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ActivityRecord(Base):
    __tablename__ = "activity_records"
    __table_args__ = (
        UniqueConstraint("company_id", "record_id"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[str] = mapped_column(String(100))
    activity_date: Mapped[date] = mapped_column(Date, index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), index=True)
    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id"))
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    activity_type: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[float] = mapped_column(Float)
    unit: Mapped[str] = mapped_column(String(20))
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    company: Mapped[Company] = relationship()
    site: Mapped[Site] = relationship()
    department: Mapped[Department] = relationship()


class ActivityRule(Base):
    __tablename__ = "activity_rules"

    activity_type: Mapped[str] = mapped_column(String(100), primary_key=True)
    scope: Mapped[str] = mapped_column(String(20))
    category: Mapped[str] = mapped_column(String(100))
    default_unit: Mapped[str] = mapped_column(String(20))


class EmissionFactor(Base):
    __tablename__ = "emission_factors"
    __table_args__ = (
        # Same rule v1 enforced in code: one factor per (type, unit, year), so emissions can't double count.
        UniqueConstraint("activity_type", "unit", "valid_year"),
        CheckConstraint("factor_value > 0", name="factor_value_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    factor_code: Mapped[str] = mapped_column(String(50), unique=True)
    activity_type: Mapped[str] = mapped_column(String(100))
    unit: Mapped[str] = mapped_column(String(20))
    factor_value: Mapped[float] = mapped_column(Float)
    factor_unit: Mapped[str] = mapped_column(String(50))
    valid_year: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(500))
    version: Mapped[str] = mapped_column(String(50))


EXTRACTION_STATUSES = ("queued", "running", "succeeded", "failed")


class SourceDocument(Base):
    """An uploaded bill. The file lives in the database (the demo host has no persistent
    disk) and is cleared after `expires_at`; the row and its extractions stay as the record."""

    __tablename__ = "source_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(50))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    # deferred: listing documents must not load every file into memory.
    content: Mapped[bytes | None] = deferred(mapped_column(LargeBinary))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    def available(self, now: datetime | None = None) -> bool:
        """Whether the file may still be served: not purged and not past `expires_at`.
        Purging runs only at certain moments, so expiry alone must already hide the file."""
        expires_at = self.expires_at
        if expires_at.tzinfo is None:  # SQLite (the test database) drops the time zone; values are UTC
            expires_at = expires_at.replace(tzinfo=UTC)
        return self.purged_at is None and expires_at > (now or utcnow())


class Extraction(Base):
    """One extraction run: background-job state plus everything needed to audit the result."""

    __tablename__ = "extractions"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status_valid"),
        CheckConstraint("origin IN ('model', 'sample', 'reused')", name="origin_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("source_documents.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    # Where the answer came from: a model call (counts against the daily limit), a built-in
    # sample's recorded answer, or the earlier answer to an identical upload.
    origin: Mapped[str] = mapped_column(String(10), default="model", server_default="model", index=True)
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))

    # Audit trail of the model call.
    provider: Mapped[str | None] = mapped_column(String(50))
    model: Mapped[str | None] = mapped_column(String(100))
    prompt_version: Mapped[str | None] = mapped_column(String(50))
    fingerprint: Mapped[str | None] = mapped_column(String(64), index=True)
    raw_output: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)

    # Checked result (see app.extraction): per-field value/confidence/issues and cross-check numbers.
    page_count: Mapped[int | None] = mapped_column(Integer)
    document_type: Mapped[str | None] = mapped_column(String(30))
    printed_unit: Mapped[str | None] = mapped_column(String(30))
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    needs_review: Mapped[bool | None] = mapped_column(Boolean)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Human review: the confirmed values, what was changed from the model output, and the
    # activity record they became. Together with the fields above this is the audit trail.
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_values: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    corrections: Mapped[list[dict[str, Any]] | None] = mapped_column(JSON)
    activity_record_id: Mapped[int | None] = mapped_column(
        ForeignKey("activity_records.id", ondelete="SET NULL"), index=True
    )

    document: Mapped[SourceDocument] = relationship()
    activity_record: Mapped[ActivityRecord | None] = relationship()


# Length of the vectors stored in knowledge_chunks.embedding (see app.config).
EMBEDDING_DIMENSIONS = config.EMBEDDING_DIMENSIONS

# pgvector on PostgreSQL; a JSON list on SQLite, so the schema and plain reads and writes
# still work in local tests. Similarity search itself needs PostgreSQL.
EmbeddingType = Vector(EMBEDDING_DIMENSIONS).with_variant(JSON(), "sqlite")


class KnowledgeDocument(Base):
    """One source file of the RAG knowledge base, as listed in data/knowledge/sources.json.

    `sha256` pins the exact file that was ingested; `embedding_model` and
    `chunking_version` record how, so a re-ingest can tell which documents are stale.
    """

    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[str] = mapped_column(String(100), unique=True)
    title: Mapped[str] = mapped_column(String(300))
    publisher: Mapped[str] = mapped_column(String(100))
    url: Mapped[str] = mapped_column(String(1000))
    sha256: Mapped[str] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(10))
    page_count: Mapped[int] = mapped_column(Integer)
    embedding_model: Mapped[str] = mapped_column(String(100))
    chunking_version: Mapped[str] = mapped_column(String(50))
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    chunks: Mapped[list[KnowledgeChunk]] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )


class KnowledgeChunk(Base):
    """A passage of a knowledge document: the unit that is retrieved and cited.

    Two page numbers are kept because they differ: `pdf_page_*` is the 1-based position
    in the PDF (to open the file at the right place), `page_label_*` is what is printed
    on the page (e.g. "2-3" in the inventory guideline) and is shown in citations.
    """

    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        UniqueConstraint("document_id", "chunk_index"),
        CheckConstraint("pdf_page_start >= 1 AND pdf_page_end >= pdf_page_start", name="page_range_valid"),
        # Approximate nearest-neighbour index for cosine distance (the `<=>` operator).
        Index(
            "ix_knowledge_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)  # order within the document
    pdf_page_start: Mapped[int] = mapped_column(Integer)
    pdf_page_end: Mapped[int] = mapped_column(Integer)
    page_label_start: Mapped[str] = mapped_column(String(20))
    page_label_end: Mapped[str] = mapped_column(String(20))
    section_title: Mapped[str | None] = mapped_column(String(300))
    text: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(EmbeddingType)

    document: Mapped[KnowledgeDocument] = relationship(back_populates="chunks")


QA_STATUSES = ("answered", "partial", "not_found", "failed")


class QALog(Base):
    """One question asked on the Q&A page, and what it was answered with.

    Serves three purposes: the audit trail of every answer (model, prompt version and
    knowledge-base version), the daily limit (model answers asked today), and reuse
    (the same question against the same knowledge base and prompt is answered from
    here at no cost). Questions the system could not answer are kept too: they show
    what the knowledge base is missing.
    """

    __tablename__ = "qa_logs"
    __table_args__ = (
        CheckConstraint("status IN ('answered', 'partial', 'not_found', 'failed')", name="status_valid"),
        CheckConstraint("origin IN ('model', 'sample', 'reused')", name="origin_valid"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    question: Mapped[str] = mapped_column(Text)
    # SHA-256 of the normalized question; with the two versions below, the reuse key.
    question_key: Mapped[str] = mapped_column(String(64), index=True)
    knowledge_version: Mapped[str] = mapped_column(String(16))
    prompt_version: Mapped[str] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(20), index=True)
    # model: answered now; sample: a recorded example answer; reused: an earlier model answer.
    origin: Mapped[str] = mapped_column(String(10), index=True)
    error_code: Mapped[str | None] = mapped_column(String(50))
    error_message: Mapped[str | None] = mapped_column(String(500))
    # The answer as returned by the API (answer, citations, related passages, queries…).
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    provider: Mapped[str | None] = mapped_column(String(50))
    model: Mapped[str | None] = mapped_column(String(100))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class ClassificationSuggestion(Base):
    """A cited suggestion of emission source category and scope for one kind of bill.

    It depends only on the activity type, unit and document type, not on the bill
    itself, so one row serves every bill of that kind until the knowledge base or the
    prompt changes; there are only a few dozen combinations, which keeps the cost bounded.
    """

    __tablename__ = "classification_suggestions"
    __table_args__ = (CheckConstraint("status IN ('answered', 'partial', 'not_found')", name="status_valid"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    activity_type: Mapped[str] = mapped_column(String(100), index=True)
    unit: Mapped[str | None] = mapped_column(String(20))
    document_type: Mapped[str | None] = mapped_column(String(30))
    knowledge_version: Mapped[str] = mapped_column(String(16))
    prompt_version: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20))
    result: Mapped[dict[str, Any]] = mapped_column(JSON)
    provider: Mapped[str | None] = mapped_column(String(50))
    model: Mapped[str | None] = mapped_column(String(100))
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
