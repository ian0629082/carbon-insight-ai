"""Example questions answered from recordings: no model, no daily limit, only while current."""

import json

import pytest
from fastapi.testclient import TestClient
from knowledge_fixtures import create_knowledge_base

from app import config
from app.db import SessionLocal
from app.main import app
from app.models import QALog
from app.rag.qa import PROMPT_VERSION
from app.rag.retrieval import knowledge_documents, knowledge_version
from app.rag.samples import load_recordings
from app.routers.extractions import get_llm_client
from app.routers.qa import get_embedder
from app.schemas import QAResponse

client = TestClient(app)
EXAMPLE = "緊急發電機用的柴油屬於直接排放還是間接排放？"


def recorded_result(status="answered"):
    return {
        "status": status,
        "answer": "緊急發電機使用的柴油屬於直接排放 [1]。",
        "citations": [
            {
                "marker": 1,
                "chunk_id": 999,
                "source_id": "moenv-inventory-guideline-113",
                "document_title": "溫室氣體排放量盤查作業指引113年版",
                "url": "https://example.invalid/guideline.pdf",
                "section_title": "二、排放源鑑別",
                "page_label": "2-3",
                "pdf_page_start": 11,
                "pdf_page_end": 11,
                "quote": "緊急發電機，屬於直接排放",
            }
        ],
        "missing": None,
        "related": [],
        "queries": ["緊急發電機 柴油 直接排放"],
        "verification": {"dropped_citations": 0, "downgraded": False},
    }


@pytest.fixture
def recordings(tmp_path, monkeypatch):
    """Writes data/samples/qa/answers.json under a temporary data dir; returns a writer."""
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)

    def write(knowledge_version, prompt_version=PROMPT_VERSION, questions=(EXAMPLE,)):
        path = tmp_path / "samples" / "qa" / "answers.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        answers = [
            {
                "question": q,
                "provider": "openai",
                "model": "recorded-model",
                "input_tokens": 1200,
                "output_tokens": 80,
                "latency_ms": 9000,
                "result": recorded_result(),
            }
            for q in questions
        ]
        data = {
            "knowledge_version": knowledge_version,
            "prompt_version": prompt_version,
            "recorded_at": "2026-12-08T00:00:00+00:00",
            "answers": answers,
        }
        path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    return write


@pytest.fixture
def no_model():
    create_knowledge_base()
    app.dependency_overrides[get_llm_client] = lambda: None
    app.dependency_overrides[get_embedder] = lambda: None
    yield
    app.dependency_overrides.pop(get_llm_client, None)
    app.dependency_overrides.pop(get_embedder, None)


def current_knowledge_version() -> str:
    with SessionLocal() as session:
        return knowledge_version(knowledge_documents(session))


def test_an_example_is_answered_without_a_model_or_the_daily_limit(no_model, recordings, monkeypatch):
    recordings(current_knowledge_version())
    monkeypatch.setattr(config, "DAILY_QA_LIMIT", 0)
    response = client.post("/api/v1/qa", json={"question": EXAMPLE.replace("？", "?")})  # same key
    assert response.status_code == 200
    body = response.json()
    assert body["origin"] == "sample"
    assert body["status"] == "answered"
    assert body["citations"][0]["quote"] == "緊急發電機，屬於直接排放"
    assert body["llm"]["model"] == "recorded-model"
    with SessionLocal() as session:
        (log,) = session.query(QALog).all()
        assert log.origin == "sample"  # logged like any other answer, outside the quota
    assert client.get("/api/v1/qa/scope").json()["used"] == 0


def test_the_scope_lists_the_examples_that_can_be_served(no_model, recordings):
    recordings(current_knowledge_version(), questions=(EXAMPLE, "外購電力的排放要怎麼計算？"))
    assert client.get("/api/v1/qa/scope").json()["examples"] == [EXAMPLE, "外購電力的排放要怎麼計算？"]


@pytest.mark.parametrize(
    "versions",
    [
        {"knowledge_version": "another-index"},  # documents added or re-chunked since recording
        {"prompt_version": "qa-rewrite/v0+qa-answer/v0"},  # instructions changed since recording
    ],
)
def test_an_out_of_date_recording_is_not_served(no_model, recordings, versions):
    recordings(**{"knowledge_version": current_knowledge_version(), **versions})
    assert client.get("/api/v1/qa/scope").json()["examples"] == []
    assert client.post("/api/v1/qa", json={"question": EXAMPLE}).status_code == 503  # no model to fall back on


def test_without_recordings_there_are_no_examples(no_model, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    assert client.get("/api/v1/qa/scope").json()["examples"] == []


# --- The recordings shipped in data/samples/qa ----------------------------------------------


def test_shipped_recordings_match_the_current_prompt():
    recordings = load_recordings()
    assert recordings is not None, "data/samples/qa/answers.json is missing"
    assert recordings.prompt_version == PROMPT_VERSION, "re-record: python -m scripts.record_qa_samples"
    assert len({a.key for a in recordings.answers}) == len(recordings.answers) >= 3


def test_shipped_recordings_are_valid_responses_and_cover_a_refusal():
    recordings = load_recordings()
    for answer in recordings.answers:
        QAResponse(
            id=1,
            question=answer.question,
            **answer.result,
            origin="sample",
            knowledge_version=recordings.knowledge_version,
            llm={
                "provider": answer.provider,
                "model": answer.model,
                "prompt_version": recordings.prompt_version,
                "input_tokens": answer.input_tokens,
                "output_tokens": answer.output_tokens,
                "latency_ms": answer.latency_ms,
            },
            created_at="2026-12-08T00:00:00Z",
        )
        if answer.status != "not_found":
            assert answer.result["citations"], f"no citation: {answer.question}"
    # The demo should show that the system says so when the documents do not answer.
    assert "not_found" in {a.status for a in recordings.answers}


def test_the_api_image_ships_the_recordings():
    dockerfile = (config.REPO_ROOT / "apps" / "api" / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY data/samples/qa/ /srv/data/samples/qa/" in dockerfile
