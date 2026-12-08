"""Schema of the RAG knowledge base (phase 3).

Storage works on both databases; similarity search and the HNSW index exist only on
PostgreSQL, so those tests are skipped on the default SQLite run (CI runs them).
"""

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal, engine
from app.models import EMBEDDING_DIMENSIONS, KnowledgeChunk, KnowledgeDocument

postgres_only = pytest.mark.skipif(
    engine.dialect.name != "postgresql", reason="vector search needs PostgreSQL with pgvector"
)


def unit_vector(axis: int) -> list[float]:
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[axis] = 1.0
    return vector


def make_document(**overrides) -> KnowledgeDocument:
    values = {
        "source_id": "moenv-inventory-guideline-113",
        "title": "溫室氣體排放量盤查作業指引113年版",
        "publisher": "環境部",
        "url": "https://example.invalid/guideline.pdf",
        "sha256": "0" * 64,
        "language": "zh",
        "page_count": 138,
        "embedding_model": "text-embedding-3-small",
        "chunking_version": "test",
    }
    values.update(overrides)
    return KnowledgeDocument(**values)


def make_chunk(index: int, embedding: list[float], **overrides) -> KnowledgeChunk:
    values = {
        "chunk_index": index,
        "pdf_page_start": 23,
        "pdf_page_end": 23,
        "page_label_start": "2-3",
        "page_label_end": "2-3",
        "section_title": "2.3 排放源鑑別",
        "text": f"段落 {index}",
        "embedding": embedding,
    }
    values.update(overrides)
    return KnowledgeChunk(**values)


def test_chunks_keep_text_pages_and_embedding():
    with SessionLocal() as session:
        document = make_document()
        document.chunks = [make_chunk(0, unit_vector(0)), make_chunk(1, unit_vector(1))]
        session.add(document)
        session.commit()
        document_id = document.id

    with SessionLocal() as session:
        chunks = session.scalars(
            select(KnowledgeChunk).where(KnowledgeChunk.document_id == document_id).order_by(KnowledgeChunk.chunk_index)
        ).all()
        assert [c.text for c in chunks] == ["段落 0", "段落 1"]
        assert chunks[0].page_label_start == "2-3"
        assert chunks[0].pdf_page_start == 23
        assert list(chunks[1].embedding) == unit_vector(1)


def test_deleting_a_document_deletes_its_chunks():
    with SessionLocal() as session:
        document = make_document()
        document.chunks = [make_chunk(0, unit_vector(0))]
        session.add(document)
        session.commit()
        session.delete(document)
        session.commit()
        assert session.scalar(select(KnowledgeChunk.id)) is None


def test_chunk_index_is_unique_within_a_document():
    with SessionLocal() as session:
        document = make_document()
        document.chunks = [make_chunk(0, unit_vector(0)), make_chunk(0, unit_vector(1))]
        session.add(document)
        with pytest.raises(IntegrityError):
            session.commit()


def test_page_range_must_be_valid():
    with SessionLocal() as session:
        document = make_document()
        document.chunks = [make_chunk(0, unit_vector(0), pdf_page_start=5, pdf_page_end=4)]
        session.add(document)
        with pytest.raises(IntegrityError):
            session.commit()


@postgres_only
def test_nearest_chunks_by_cosine_distance():
    query = [0.0] * EMBEDDING_DIMENSIONS
    query[1], query[2] = 0.9, 0.1  # closest to axis 1, then axis 2, farthest from axis 0
    with SessionLocal() as session:
        document = make_document()
        document.chunks = [make_chunk(i, unit_vector(i)) for i in range(3)]
        session.add(document)
        session.commit()

        nearest = session.scalars(
            select(KnowledgeChunk.chunk_index).order_by(KnowledgeChunk.embedding.cosine_distance(query)).limit(2)
        ).all()
        assert nearest == [1, 2]


@postgres_only
def test_embedding_has_an_hnsw_cosine_index():
    with engine.connect() as conn:
        definition = conn.scalar(
            text("SELECT indexdef FROM pg_indexes WHERE indexname = 'ix_knowledge_chunks_embedding'")
        )
    assert definition is not None
    assert "hnsw" in definition and "vector_cosine_ops" in definition


@postgres_only
def test_embedding_length_is_enforced():
    with SessionLocal() as session:
        document = make_document()
        document.chunks = [make_chunk(0, [1.0, 0.0, 0.0])]
        session.add(document)
        with pytest.raises(Exception, match="1536"):
            session.commit()
