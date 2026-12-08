"""How search merges several query vectors (the question plus its rewrites)."""

from knowledge_fixtures import DEADLINE, ELECTRICITY, GENERATOR, create_knowledge_base

from app.db import SessionLocal
from app.rag.retrieval import search


def texts(passages):
    return [p.text for p in passages]


def test_a_single_query_ranks_by_similarity():
    embedder = create_knowledge_base()
    with SessionLocal() as session:
        passages = search(session, [embedder.vector(DEADLINE)], limit=3)
    assert texts(passages)[0] == DEADLINE
    assert [p.score for p in passages] == sorted((p.score for p in passages), reverse=True)


def test_a_passage_found_by_several_queries_beats_one_found_by_a_single_query():
    # Each query alone ranks its own passage first and the electricity passage second.
    # Taking each query's top two, the electricity passage is the only one both found,
    # so fusing the rankings puts it first although neither query ranked it first.
    embedder = create_knowledge_base()
    shared = embedder.vector(ELECTRICITY)
    queries = [
        [x + 0.5 * y for x, y in zip(embedder.vector(GENERATOR), shared, strict=True)],
        [x + 0.5 * y for x, y in zip(embedder.vector(DEADLINE), shared, strict=True)],
    ]
    with SessionLocal() as session:
        single = [texts(search(session, [q], limit=2)) for q in queries]
        fused = texts(search(session, queries, limit=3, per_query=2))
    assert single[0] == [GENERATOR, ELECTRICITY]
    assert single[1] == [DEADLINE, ELECTRICITY]
    assert fused[0] == ELECTRICITY


def test_each_passage_appears_once_with_its_best_similarity():
    embedder = create_knowledge_base()
    vector = embedder.vector(GENERATOR)
    with SessionLocal() as session:
        once = search(session, [vector], limit=3)
        twice = search(session, [vector, vector], limit=3)
    assert texts(twice) == texts(once)
    assert [p.score for p in twice] == [p.score for p in once]


def test_ties_go_to_the_passage_the_original_question_found():
    # Both queries rank their own passage first, so the two fused scores are equal; the
    # question as asked comes first in `vectors` and wins the tie.
    embedder = create_knowledge_base()
    question, rewrite = embedder.vector(DEADLINE), embedder.vector(GENERATOR)
    with SessionLocal() as session:
        assert texts(search(session, [question, rewrite], limit=2, per_query=1)) == [DEADLINE, GENERATOR]
        assert texts(search(session, [rewrite, question], limit=2, per_query=1)) == [GENERATOR, DEADLINE]
