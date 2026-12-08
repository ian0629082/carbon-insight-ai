"""Knowledge-base Q&A: citation checks, the pipeline and the API. No network: the model
and embeddings are fakes, and the knowledge base is three hand-written passages."""

import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import config
from app.db import SessionLocal
from app.llm import FakeEmbeddingClient, FakeLLMClient, LLMResponseError, StructuredRequest
from app.main import app
from app.models import EMBEDDING_DIMENSIONS, KnowledgeChunk, KnowledgeDocument, QALog
from app.rag.qa import NOT_FOUND_UNVERIFIED, answer_question, quote_in_passage, verify
from app.rag.retrieval import Passage
from app.routers.extractions import get_llm_client
from app.routers.qa import get_embedder
from app.services.qa import question_key

client = TestClient(app)

GENERATOR = "固定燃燒排放源：藉由燃燒化石燃料產生熱或蒸汽之固定式設備，例如：鍋爐、加熱爐、緊急發電機，屬於直接排放。"
DEADLINE = "事業於每年 4 月 30 日前完成盤查登錄，並將排放量清冊及盤查報告書上傳資訊平台。"
ELECTRICITY = "購買或使用公用售電業電力者，依盤查及查驗時經濟部最新公告之電力排碳係數。"
PASSAGES = [
    ("二、排放源鑑別", "2-3", GENERATOR),
    ("一、資訊平台登錄步驟", "3-9", DEADLINE),
    ("三、排放量計算", "2-14", ELECTRICITY),
]


@pytest.fixture
def knowledge_base():
    embedder = FakeEmbeddingClient(EMBEDDING_DIMENSIONS)
    with SessionLocal() as session:
        document = KnowledgeDocument(
            source_id="moenv-inventory-guideline-113",
            title="溫室氣體排放量盤查作業指引113年版",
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
            for i, (section, label, text) in enumerate(PASSAGES)
        ]
        session.add(document)
        session.commit()
    return embedder


def passage_number(request: StructuredRequest, text: str) -> int:
    """The [n] the pipeline gave the passage containing `text` in the answer prompt."""
    for number, body in re.findall(r"\[(\d+)\] 《[^》]+》第 \S+ 頁\n(.+?)(?=\n\n\[\d+\] |\Z)", request.user_text, re.S):
        if text in body:
            return int(number)
    raise AssertionError(f"passage not retrieved: {text}")


def fake_model(answer=None, queries=("緊急發電機 固定燃燒排放源 直接排放", "emergency generator diesel scope 1")):
    """Rewrites to fixed queries; answers with `answer(request)`."""

    def respond(request: StructuredRequest):
        if request.task == "qa_rewrite":
            return {"queries": list(queries)}
        return answer(request) if callable(answer) else answer

    return FakeLLMClient(respond, model="fake-qa-model")


def generator_answer(request):
    n = passage_number(request, GENERATOR)
    return {
        "status": "answered",
        "answer": f"緊急發電機使用柴油屬於固定燃燒排放源，是直接排放（即 Scope 1）[{n}]。",
        "citations": [{"passage": n, "quote": "例如：鍋爐、加熱爐、緊急發電機，屬於直接排放"}],
        "missing": None,
    }


NOT_FOUND = {"status": "not_found", "answer": "知識庫中找不到碳費費率的依據。", "citations": [], "missing": None}


# --- quote checks ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "quote, expected",
    [
        ("每年 4 月 30 日前完成盤查登錄", True),
        ("每年4月30日前\n完成盤查登錄", True),  # line breaks and spacing ignored
        ("每年 ４ 月 ３０ 日前", True),  # full-width digits
        ("事業於每年 4 月 30 日前……上傳資訊平台", True),  # ellipsis joins two real parts
        ("每年 5 月 31 日前完成盤查登錄", False),  # a changed date is not the passage
        ("", False),
    ],
)
def test_quote_must_appear_in_the_passage(quote, expected):
    assert quote_in_passage(quote, DEADLINE) is expected


def make_passages() -> list[Passage]:
    return [
        Passage(i, "doc", "指引", "https://example.invalid", section, 10 + i, 10 + i, label, label, text, 0.9 - i / 10)
        for i, (section, label, text) in enumerate(PASSAGES, start=1)
    ]


def test_verified_citations_are_kept():
    data = {
        "status": "answered",
        "answer": "應於每年 4 月 30 日前完成 [2]。",
        "citations": [{"passage": 2, "quote": "每年 4 月 30 日前完成盤查登錄"}],
        "missing": "不該出現",
    }
    status, answer, citations, missing, check = verify(data, make_passages())
    assert status == "answered"
    assert answer == "應於每年 4 月 30 日前完成 [2]。"
    assert [(c.marker, c.passage.page_label) for c in citations] == [(2, "3-9")]
    assert missing is None  # only a partial answer has a "missing" part
    assert check.dropped_citations == 0 and not check.downgraded


def test_a_fabricated_quote_is_dropped_with_its_marker():
    data = {
        "status": "answered",
        "answer": "應於 4 月 30 日前完成 [2]，並於 5 月 31 日前繳費 [3]。",
        "citations": [
            {"passage": 2, "quote": "每年 4 月 30 日前完成盤查登錄"},
            {"passage": 3, "quote": "應於 5 月 31 日前繳納碳費"},  # not in passage 3
            {"passage": 9, "quote": "任何文字"},  # no such passage
        ],
        "missing": None,
    }
    _, answer, citations, _, check = verify(data, make_passages())
    assert [c.marker for c in citations] == [2]
    assert answer == "應於 4 月 30 日前完成 [2]，並於 5 月 31 日前繳費。"
    assert check.dropped_citations == 2


def test_an_answer_without_any_verified_citation_becomes_not_found():
    data = {
        "status": "answered",
        "answer": "碳費每公噸 300 元 [1]。",
        "citations": [{"passage": 1, "quote": "碳費每公噸 300 元"}],
        "missing": None,
    }
    status, answer, citations, _, check = verify(data, make_passages())
    assert (status, answer, citations) == ("not_found", NOT_FOUND_UNVERIFIED, [])
    assert check.downgraded and check.dropped_citations == 1


def test_partial_answers_keep_what_is_missing():
    data = {
        "status": "partial",
        "answer": "外購電力應採用經濟部最新公告的電力排碳係數 [3]。",
        "citations": [{"passage": 3, "quote": "依盤查及查驗時經濟部最新公告之電力排碳係數"}],
        "missing": "知識庫沒有各年度電力排碳係數的數值。",
    }
    status, _, _, missing, _ = verify(data, make_passages())
    assert status == "partial"
    assert missing == "知識庫沒有各年度電力排碳係數的數值。"


def test_not_found_answers_carry_no_citations():
    data = {**NOT_FOUND, "citations": [{"passage": 1, "quote": "緊急發電機"}]}
    status, _, citations, _, _ = verify(data, make_passages())
    assert status == "not_found" and citations == []


def test_marker_groups_keep_only_verified_numbers():
    data = {
        "status": "answered",
        "answer": "兩者都要盤查 [1, 3]。",
        "citations": [{"passage": 1, "quote": "緊急發電機"}, {"passage": 3, "quote": "不存在的句子"}],
        "missing": None,
    }
    _, answer, _, _, _ = verify(data, make_passages())
    assert answer == "兩者都要盤查 [1]。"


def test_equivalent_questions_share_a_key():
    assert (
        question_key("碳費 一噸 多少錢？") == question_key("碳費 一噸 多少錢?") == question_key("  碳費 一噸 多少錢 ")
    )
    assert question_key("碳費一噸多少錢") != question_key("碳費一公斤多少錢")


# --- pipeline ----------------------------------------------------------------------------


def test_pipeline_rewrites_retrieves_and_cites(knowledge_base):
    llm = fake_model(generator_answer)
    with SessionLocal() as session:
        result = answer_question(session, "工廠的發電機用柴油算 Scope 1 嗎？", llm, knowledge_base)

    assert result.status == "answered"
    assert result.queries == ["緊急發電機 固定燃燒排放源 直接排放", "emergency generator diesel scope 1"]
    # The question and both rewrites were embedded and searched.
    assert knowledge_base.calls[-1] == ["工廠的發電機用柴油算 Scope 1 嗎？", *result.queries]
    (citation,) = result.citations
    assert citation.passage.page_label == "2-3"
    assert citation.passage.document_title == "溫室氣體排放量盤查作業指引113年版"
    assert result.related == []
    assert [r.task for r in llm.requests] == ["qa_rewrite", "qa_answer"]


def test_not_found_lists_the_closest_passages(knowledge_base):
    with SessionLocal() as session:
        result = answer_question(session, "碳費一噸多少錢？", fake_model(NOT_FOUND), knowledge_base)
    assert result.status == "not_found"
    assert len(result.related) == 3
    assert result.related[0].score >= result.related[-1].score


def test_rewrite_can_be_turned_off(knowledge_base):
    llm = fake_model(NOT_FOUND)
    with SessionLocal() as session:
        result = answer_question(session, "盤查登錄期限？", llm, knowledge_base, rewrite=False)
    assert result.queries == []
    assert [r.task for r in llm.requests] == ["qa_answer"]


# --- API ---------------------------------------------------------------------------------


@pytest.fixture
def use_model(knowledge_base):
    models = {}

    def install(answer):
        models["llm"] = fake_model(answer)
        app.dependency_overrides[get_llm_client] = lambda: models["llm"]
        app.dependency_overrides[get_embedder] = lambda: knowledge_base
        return models["llm"]

    yield install
    app.dependency_overrides.pop(get_llm_client, None)
    app.dependency_overrides.pop(get_embedder, None)


def ask(question: str):
    return client.post("/api/v1/qa", json={"question": question})


def test_api_answers_with_verified_citations(use_model):
    use_model(generator_answer)
    response = ask("緊急發電機用柴油算 Scope 1 嗎？")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["origin"] == "model"
    (citation,) = body["citations"]
    assert citation["page_label"] == "2-3"
    assert citation["quote"] == "例如：鍋爐、加熱爐、緊急發電機，屬於直接排放"
    assert body["verification"] == {"dropped_citations": 0, "downgraded": False}
    assert body["llm"]["model"] == "fake-qa-model"

    with SessionLocal() as session:
        log = session.get(QALog, body["id"])
        assert (log.status, log.origin, log.knowledge_version) == ("answered", "model", body["knowledge_version"])


def test_api_not_found_answer_shows_related_passages(use_model):
    use_model(NOT_FOUND)
    body = ask("碳費一噸多少錢？").json()
    assert body["status"] == "not_found"
    assert body["citations"] == []
    assert len(body["related"]) == 3
    assert {"excerpt", "score", "page_label"} <= set(body["related"][0])


def test_a_repeated_question_is_answered_from_the_log(use_model, monkeypatch):
    llm = use_model(generator_answer)
    first = ask("緊急發電機用柴油算 Scope 1 嗎？").json()
    monkeypatch.setattr(config, "DAILY_QA_LIMIT", 1)  # used up by the first question
    second = ask("緊急發電機用柴油算 Scope 1 嗎?").json()  # half-width question mark

    assert second["origin"] == "reused"
    assert second["answer"] == first["answer"] and second["citations"] == first["citations"]
    assert len(llm.requests) == 2  # rewrite + answer, once


def test_daily_limit_blocks_new_questions(use_model, monkeypatch):
    use_model(NOT_FOUND)
    monkeypatch.setattr(config, "DAILY_QA_LIMIT", 0)
    response = ask("全新的問題？")
    assert response.status_code == 429
    assert "Retry-After" in response.headers


def test_without_a_model_only_earlier_answers_are_available(use_model):
    use_model(generator_answer)
    ask("緊急發電機用柴油算 Scope 1 嗎？")
    app.dependency_overrides[get_llm_client] = lambda: None

    assert ask("緊急發電機用柴油算 Scope 1 嗎？").json()["origin"] == "reused"
    assert ask("另一個問題？").status_code == 503


def test_an_unusable_model_answer_is_logged_and_counted(use_model):
    use_model(lambda request: LLMResponseError("bad json", "{"))
    assert ask("盤查登錄期限？").status_code == 502
    with SessionLocal() as session:
        log = session.scalar(select(QALog))
        assert (log.status, log.origin, log.error_code) == ("failed", "model", "llm_bad_response")
    assert client.get("/api/v1/qa/scope").json()["used"] == 1


def test_an_empty_knowledge_base_is_reported():
    app.dependency_overrides[get_llm_client] = lambda: fake_model(NOT_FOUND)
    app.dependency_overrides[get_embedder] = lambda: FakeEmbeddingClient(EMBEDDING_DIMENSIONS)
    try:
        response = ask("盤查登錄期限？")
    finally:
        app.dependency_overrides.pop(get_llm_client, None)
        app.dependency_overrides.pop(get_embedder, None)
    assert response.status_code == 503
    assert "知識庫尚未建立" in response.json()["detail"]


def test_scope_lists_documents_and_quota(use_model):
    use_model(NOT_FOUND)
    body = client.get("/api/v1/qa/scope").json()
    (document,) = body["documents"]
    assert document["title"] == "溫室氣體排放量盤查作業指引113年版"
    assert document["chunk_count"] == 3
    assert body["limit"] == config.DAILY_QA_LIMIT and body["remaining"] == config.DAILY_QA_LIMIT
    assert body["model_available"] is True


@pytest.mark.parametrize("question", ["", "問", "長" * 301])
def test_question_length_is_validated(question):
    assert ask(question).status_code == 422


def test_questions_are_logged_even_when_not_found(use_model):
    use_model(NOT_FOUND)
    ask("碳費一噸多少錢？")
    with SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(QALog).where(QALog.status == "not_found")) == 1
