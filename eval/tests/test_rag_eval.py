"""Scoring for the knowledge-base Q&A evaluation: no database, no model."""

from app.rag.qa import Citation, QAResult, Verification
from app.rag.retrieval import Passage

from eval.rag_eval import (
    DEFAULT_QUESTIONS,
    first_hit_rank,
    load_questions,
    on_expected_page,
    outcome,
    passage_hits,
    recall_at,
    render_report,
    score_question,
    summarize,
)

GUIDE = "moenv-inventory-guideline-113"
EXPECTED = [{"source_id": GUIDE, "pages": [17, 22]}]


def passage(source_id=GUIDE, start=17, end=None, chunk_id=1) -> Passage:
    return Passage(
        chunk_id=chunk_id,
        source_id=source_id,
        document_title="指引",
        url="https://example.test/guide.pdf",
        section_title=None,
        pdf_page_start=start,
        pdf_page_end=end or start,
        page_label_start=str(start),
        page_label_end=str(end or start),
        text="……",
        score=0.5,
    )


def result(status="answered", passages=(), citations=()) -> QAResult:
    return QAResult(
        status=status,
        answer="答案 [1]",
        citations=list(citations),
        missing=None,
        related=[],
        queries=["改寫"],
        verification=Verification(),
        passages=list(passages),
    )


def test_pages_match_by_document_and_range():
    assert on_expected_page(GUIDE, 16, 17, EXPECTED)  # a passage spanning into page 17
    assert not on_expected_page(GUIDE, 18, 21, EXPECTED)  # between the expected pages
    assert not on_expected_page("ghg-protocol-corporate-2004", 17, 17, EXPECTED)  # same page, other document


def test_recall_and_rank():
    hits = passage_hits([passage(start=5), passage(start=40), passage(start=22)], EXPECTED)
    assert hits == [False, False, True]
    assert (recall_at(hits, 1), recall_at(hits, 3)) == (False, True)
    assert first_hit_rank(hits) == 3
    assert first_hit_rank([False]) is None


def test_outcomes():
    assert outcome(True, "answered") == "answered"
    assert outcome(True, "partial") == "partial"
    assert outcome(True, "not_found") == "false_refusal"
    assert outcome(False, "not_found") == "correct_refusal"
    assert outcome(False, "partial") == "overanswered"


def test_question_is_scored_on_passages_citations_and_baseline():
    item = {"id": "a01", "question": "緊急發電機？", "language": "zh", "origin": "augmented", "answerable": True}
    item["expected"] = EXPECTED
    hit, miss = passage(start=17), passage(start=90, chunk_id=2)
    qa = result(passages=[miss, hit], citations=[Citation(1, hit, "緊急發電機"), Citation(2, miss, "其他")])
    score = score_question(item, qa, baseline=[miss])
    assert score.recall == {"@1": False, "@3": True, "@6": True}
    assert score.first_hit_rank == 2
    assert score.baseline_recall is False
    assert [c.on_expected_page for c in score.citations] == [True, False]
    assert score.retrieved == [f"{GUIDE} p90", f"{GUIDE} p17"]


def test_summary_separates_refusals_and_groups():
    answerable = {"language": "zh", "origin": "seed", "answerable": True, "expected": EXPECTED}
    unanswerable = {"language": "en", "origin": "augmented", "answerable": False, "expected": []}
    hit = passage(start=22)
    scores = [
        score_question(
            {**answerable, "id": "s1", "question": "q"},
            result(passages=[hit], citations=[Citation(1, hit, "x")]),
            [hit],
        ),
        score_question(
            {**answerable, "id": "s2", "question": "q"}, result("not_found", passages=[passage(start=3)]), []
        ),
        score_question(
            {**unanswerable, "id": "u1", "question": "q", "reviewed_by_human": True}, result("not_found"), None
        ),
        score_question({**unanswerable, "id": "u2", "question": "q"}, result("answered"), None),
    ]
    summary = summarize(scores, model="gpt-6-luna", embedding_model="text-embedding-3-small")
    m = summary["groups"]["all"]
    assert (m["answerable"], m["unanswerable"]) == (2, 2)
    assert m["recall"]["@6"] == 0.5 and m["baseline_recall"] == 0.5
    assert m["false_refusal_rate"] == 0.5 and m["refusal_rate"] == 0.5
    assert m["citation_precision"] == 1.0
    assert summary["groups"]["seed"]["answerable"] == 2 and summary["groups"]["en"]["unanswerable"] == 2
    report = render_report(summary, scores)
    assert "u2（overanswered）" in report and "s2（false_refusal）" in report
    assert m["reviewed_by_human"] == 1 and "其中 1／4 題經人工複核" in report


def test_question_set_is_well_formed():
    items = load_questions(DEFAULT_QUESTIONS)
    ids = [item["id"] for item in items]
    assert len(ids) == len(set(ids))
    sources = {"moenv-inventory-guideline-113", "moenv-factors-113-pdf", "ghg-protocol-corporate-2004"}
    for item in items:
        assert item["origin"] in ("seed", "augmented") and item["language"] in ("zh", "en")
        assert bool(item["expected"]) == item["answerable"], item["id"]
        assert all(e["source_id"] in sources and e["pages"] for e in item["expected"]), item["id"]
        assert (item["seed_source"] is not None) == (item["origin"] == "seed"), item["id"]
    unanswerable = sum(not item["answerable"] for item in items)
    assert unanswerable / len(items) >= 0.2  # the plan's floor for refusal testing
    assert sum(item["origin"] == "seed" for item in items) >= 10
