"""Knowledge-base ingest: page labels, chunking and loading. No network, no real PDFs:
page text is built by hand so each rule is tested on its own."""

import json

import pytest
from sqlalchemy import func, select

from app.db import SessionLocal
from app.llm import FakeEmbeddingClient
from app.models import EMBEDDING_DIMENSIONS, KnowledgeChunk, KnowledgeDocument
from app.rag import ingest as ingest_module
from app.rag.chunking import CHUNKING_VERSION, ChunkingConfig, chunk_pages, heading_level
from app.rag.ingest import IngestError, Source, file_sha256, ingest_source, load_sources
from app.rag.pdf_text import PageText, build_pages, clean_line

# --- page labels and page furniture ---------------------------------------------------


def guideline_page(label: str, body: list[str]) -> tuple[None, list[str]]:
    """A page laid out like the inventory guideline: running title, printed label, body."""
    return None, ["溫室氣體排放量盤查作業指引", label, *body]


def test_printed_label_is_read_from_the_page_and_removed():
    pages = build_pages([guideline_page("2-7", ["內容甲"]), guideline_page("2-8", ["內容乙"])])
    assert [(p.pdf_page, p.label, p.label_source) for p in pages] == [(1, "2-7", "text"), (2, "2-8", "text")]
    assert "2-7" not in pages[0].text


@pytest.mark.parametrize("label", ["VI", "附錄-4", "目錄-1", "12"])
def test_other_label_shapes_are_recognised(label):
    spaced = label.replace("-", " -")  # the PDF prints "附錄 -4"
    (page,) = build_pages([(None, ["標題", spaced, "內容"])])
    assert page.label == label


def test_a_page_without_a_label_falls_back_to_its_index():
    (page,) = build_pages([(None, ["溫室氣體排放量", "盤查作業指引", "113年版"])])
    assert (page.label, page.label_source) == ("1", "index")


def test_a_declared_offset_wins_over_pdf_labels_that_repeat_the_index():
    raw = [("8", ["STANDARD", "6", "正文"]), ("9", ["正文"])]
    pages = build_pages([(None, ["封面"])] * 7 + raw, label_offset=-2)
    assert [p.label for p in pages[7:]] == ["6", "7"]
    assert pages[7].lines == ["STANDARD", "正文"]  # the printed "6" is removed
    assert pages[0].label == "1" and pages[0].label_source == "index"  # before page 1 of the print


def test_meaningful_pdf_labels_are_used():
    (page,) = build_pages([("iii", ["前言"])])
    assert (page.label, page.label_source) == ("iii", "pdf")


def test_running_headers_are_removed_and_kept_as_header():
    raw = [guideline_page(f"2-{i}", [f"第 {i} 頁內容"]) for i in range(1, 5)]
    pages = build_pages(raw)
    assert all(p.header == "溫室氣體排放量盤查作業指引" for p in pages)
    assert all(p.lines == [f"第 {i} 頁內容"] for i, p in enumerate(pages, start=1))


def test_table_of_contents_leaders_are_dropped():
    (page,) = build_pages([(None, ["目錄", "緒論 .................................. I", "正文"])])
    assert page.lines == ["目錄", "正文"]


def test_clean_line_removes_pdf_hyphen_marks_and_extra_spaces():
    assert clean_line("limita￾tions   of  the　inventory ") == "limitations of the inventory"


# --- chunking -------------------------------------------------------------------------

SMALL = ChunkingConfig(max_chars=60, overlap_chars=25, min_chars=20)


def page(number: int, lines: list[str], label: str | None = None, header: str | None = None) -> PageText:
    return PageText(pdf_page=number, label=label or str(number), lines=lines, header=header)


@pytest.mark.parametrize(
    "line, level",
    [
        ("第貳篇、事業盤查登錄作業流程", 1),
        ("附錄一、溫暖化潛勢", 1),
        ("CHAPTER 3 Setting Organizational Boundaries 23", 1),
        ("Appendix D Industry Sectors and Scopes", 1),
        ("三、排放量計算", 2),
        ("⚫ 排放係數", None),  # bullet topics are not boundaries
        ("一、事業應於每年四月底前完成前一年度之盤查登錄作業並上傳至資訊平台，逾期者依法處分。", None),
        ("Appendix B). It is not the purpose of this chapter to", None),
    ],
)
def test_heading_detection(line, level):
    assert heading_level(line) == level


def test_headings_start_new_chunks_and_set_the_section():
    pages = [
        page(1, ["第貳篇、事業盤查登錄作業流程", "一、邊界設定", "事業應以營運控制權法設定組織邊界。"]),
        page(2, ["二、排放源鑑別", "應鑑別邊界內所有直接排放與能源間接排放之排放源。"]),
    ]
    chunks = chunk_pages(pages, "zh", SMALL)
    assert [c.section_title for c in chunks] == [
        "第貳篇 事業盤查登錄作業流程 > 一、邊界設定",
        "第貳篇 事業盤查登錄作業流程 > 二、排放源鑑別",
    ]
    assert chunks[1].text.startswith("二、排放源鑑別")
    assert (chunks[1].pdf_page_start, chunks[1].page_label_start) == (2, "2")


def test_long_sections_are_split_with_overlap():
    lines = [f"第{i}句：這是一段用來測試切塊長度的文字。" for i in range(1, 9)]
    chunks = chunk_pages([page(1, lines[:4]), page(2, lines[4:])], "zh", SMALL)
    assert len(chunks) >= 3
    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert previous.text.splitlines()[-1] == current.text.splitlines()[0]  # repeated line
    assert chunks[0].pdf_page_start == 1 and chunks[-1].pdf_page_end == 2
    assert all(len(c.text) <= SMALL.max_chars + 30 for c in chunks)


def test_a_short_section_is_carried_into_the_next_chunk():
    lines = ["一、緣起", "短句。", "二、什麼是溫室氣體？", "溫室氣體是指會吸收和釋放紅外線輻射並存在大氣中的氣體。"]
    chunks = chunk_pages([page(1, lines)], "zh", SMALL)
    assert len(chunks) == 1
    assert chunks[0].text.startswith("一、緣起")
    assert chunks[0].section_title == "二、什麼是溫室氣體？"


def test_a_part_title_in_the_running_header_sets_the_section():
    pages = [page(1, ["本頁延續上一頁的說明內容，" * 3], header="第貳篇 事業盤查登錄作業流程")]
    (chunk,) = chunk_pages(pages, "zh")
    assert chunk.section_title == "第貳篇 事業盤查登錄作業流程"


def test_embedding_text_names_the_document_and_section():
    (chunk,) = chunk_pages([page(1, ["三、排放量計算", "排放量等於活動數據乘以排放係數，" * 4])], "zh")
    assert chunk.embedding_text("盤查作業指引").splitlines()[:2] == ["盤查作業指引", "三、排放量計算"]


def test_unknown_language_is_rejected():
    with pytest.raises(ValueError):
        chunk_pages([page(1, ["text"])], "fr")


# --- loading into the database --------------------------------------------------------

PAGES = [
    page(1, ["一、邊界設定", "事業應以營運控制權法設定組織邊界，並說明納入之設施。" * 6], label="2-2"),
    page(2, ["二、排放源鑑別", "緊急發電機使用柴油屬於固定燃燒排放源，應納入直接排放。" * 6], label="2-3"),
]


@pytest.fixture
def source_file(tmp_path, monkeypatch):
    path = tmp_path / "guideline.pdf"
    path.write_bytes(b"%PDF-1.7 fake guideline")
    calls = []

    def fake_extract(file_path, label_offset=None):
        calls.append((file_path, label_offset))
        return [PageText(p.pdf_page, p.label, list(p.lines), p.header) for p in PAGES]

    monkeypatch.setattr(ingest_module, "extract_pages", fake_extract)
    source = Source(
        id="test-guideline",
        title="測試指引",
        publisher="測試",
        role="knowledge",
        language="zh",
        url="https://example.invalid/guideline.pdf",
        filename="guideline.pdf",
        sha256=file_sha256(path),
    )
    return source, path, calls


def test_ingest_stores_chunks_with_pages_and_vectors(source_file):
    source, path, _ = source_file
    embedder = FakeEmbeddingClient(EMBEDDING_DIMENSIONS)
    with SessionLocal() as session:
        result = ingest_source(session, source, path, embedder)

    assert (result.status, result.pages, result.chunks) == ("ingested", 2, 2)
    with SessionLocal() as session:
        document = session.scalar(select(KnowledgeDocument).where(KnowledgeDocument.source_id == source.id))
        assert document.chunking_version == CHUNKING_VERSION
        assert document.embedding_model == embedder.model
        chunks = sorted(document.chunks, key=lambda c: c.chunk_index)
        assert [c.page_label_start for c in chunks] == ["2-2", "2-3"]
        assert chunks[1].section_title == "二、排放源鑑別"
        assert len(chunks[1].embedding) == EMBEDDING_DIMENSIONS
    # The document title and section are embedded with the passage.
    assert embedder.calls[0][1].startswith("測試指引\n二、排放源鑑別\n")


def test_reingesting_an_unchanged_document_is_skipped(source_file):
    source, path, calls = source_file
    embedder = FakeEmbeddingClient(EMBEDDING_DIMENSIONS)
    with SessionLocal() as session:
        ingest_source(session, source, path, embedder)
        result = ingest_source(session, source, path, embedder)
    assert result.status == "unchanged"
    assert len(calls) == 1 and len(embedder.calls) == 1


def test_a_new_embedding_model_replaces_the_rows(source_file):
    source, path, _ = source_file
    with SessionLocal() as session:
        ingest_source(session, source, path, FakeEmbeddingClient(EMBEDDING_DIMENSIONS, model="model-a"))
        result = ingest_source(session, source, path, FakeEmbeddingClient(EMBEDDING_DIMENSIONS, model="model-b"))
        assert result.status == "ingested"
        assert session.scalar(select(func.count()).select_from(KnowledgeDocument)) == 1
        assert session.scalar(select(func.count()).select_from(KnowledgeChunk)) == 2
        assert session.scalar(select(KnowledgeDocument.embedding_model)) == "model-b"


def test_a_file_that_does_not_match_the_pinned_hash_is_refused(source_file):
    source, path, _ = source_file
    path.write_bytes(b"%PDF-1.7 replaced by the publisher")
    with SessionLocal() as session, pytest.raises(IngestError, match="does not match"):
        ingest_source(session, source, path, FakeEmbeddingClient(EMBEDDING_DIMENSIONS))


def test_evaluation_seed_files_are_never_indexed(source_file):
    source, path, _ = source_file
    seed = Source(**{**source.__dict__, "role": "eval-seed"})
    with SessionLocal() as session, pytest.raises(IngestError, match="not a searchable"):
        ingest_source(session, seed, path, FakeEmbeddingClient(EMBEDDING_DIMENSIONS))


def test_manifest_loading_keeps_known_fields(tmp_path):
    manifest = tmp_path / "sources.json"
    manifest.write_text(
        json.dumps(
            [
                {
                    "id": "ghg",
                    "title": "GHG Protocol",
                    "publisher": "WRI",
                    "role": "knowledge",
                    "language": "en",
                    "page_label_offset": -2,
                    "url": "https://example.invalid",
                    "filename": "ghg.pdf",
                    "sha256": None,
                    "note": "ignored",
                },
                {
                    "id": "faq",
                    "title": "問答集",
                    "publisher": "環境部",
                    "role": "eval-seed",
                    "language": "zh",
                    "url": "https://example.invalid",
                    "filename": "faq.pdf",
                    "sha256": None,
                },
            ]
        ),
        encoding="utf-8",
    )
    ghg, faq = load_sources(manifest)
    assert ghg.page_label_offset == -2 and ghg.indexed
    assert not faq.indexed
