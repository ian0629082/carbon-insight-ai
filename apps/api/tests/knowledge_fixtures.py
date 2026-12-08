"""A tiny hand-written knowledge base for RAG tests, embedded with the offline fake."""

import re

from app.db import SessionLocal
from app.llm import FakeEmbeddingClient, StructuredRequest
from app.models import EMBEDDING_DIMENSIONS, KnowledgeChunk, KnowledgeDocument

GENERATOR = "固定燃燒排放源：藉由燃燒化石燃料產生熱或蒸汽之固定式設備，例如：鍋爐、加熱爐、緊急發電機，屬於直接排放。"
VEHICLES = "移動燃燒排放源：使用化石燃料之運輸設備，例如：貨車、公務用汽機車、堆高機等，屬於直接排放。"
DEADLINE = "事業於每年 4 月 30 日前完成盤查登錄，並將排放量清冊及盤查報告書上傳資訊平台。"
ELECTRICITY = "購買或使用公用售電業電力者，依盤查及查驗時經濟部最新公告之電力排碳係數。"
PASSAGES = [
    ("二、排放源鑑別", "2-3", GENERATOR),
    ("一、資訊平台登錄步驟", "3-9", DEADLINE),
    ("三、排放量計算", "2-14", ELECTRICITY),
]
GUIDELINE_TITLE = "溫室氣體排放量盤查作業指引113年版"


def create_knowledge_base(passages=PASSAGES) -> FakeEmbeddingClient:
    """Stores the passages as one document; returns the embedder their vectors came from."""
    embedder = FakeEmbeddingClient(EMBEDDING_DIMENSIONS)
    with SessionLocal() as session:
        document = KnowledgeDocument(
            source_id="moenv-inventory-guideline-113",
            title=GUIDELINE_TITLE,
            publisher="環境部",
            url="https://example.invalid/guideline.pdf",
            sha256="0" * 64,
            language="zh",
            page_count=138,
            embedding_model=embedder.model,
            chunking_version="test",
        )
        document.chunks = [
            KnowledgeChunk(
                chunk_index=i,
                pdf_page_start=10 + i,
                pdf_page_end=10 + i,
                page_label_start=label,
                page_label_end=label,
                section_title=section,
                text=text,
                embedding=embedder.vector(text),
            )
            for i, (section, label, text) in enumerate(passages)
        ]
        session.add(document)
        session.commit()
    return embedder


def passage_number(request: StructuredRequest, text: str) -> int:
    """The [n] the pipeline gave the passage containing `text` in a prompt."""
    for number, body in re.findall(r"\[(\d+)\] 《[^》]+》第 \S+ 頁\n(.+?)(?=\n\n\[\d+\] |\Z)", request.user_text, re.S):
        if text in body:
            return int(number)
    raise AssertionError(f"passage not retrieved: {text}")
