"""Demo cost controls: built-in samples, reuse of earlier answers, and the daily limit."""

import hashlib
import json
from datetime import UTC, datetime

import pytest
from bill_fixtures import answer, image_bytes, pdf_bytes
from fastapi.testclient import TestClient

from app import config
from app.db import SessionLocal
from app.extraction import PROMPT_VERSION, interpret
from app.extraction.samples import load_samples, sample_by_key
from app.llm import FakeLLMClient, LLMResponseError, ReplayClient
from app.main import app
from app.models import Extraction
from app.routers.extractions import get_llm_client
from app.services.extractions import create_extraction, daily_quota, run_extraction

client = TestClient(app)
EXPECTED_DOCUMENT_TYPES = {"electricity": "electricity_bill", "gas": "gas_bill", "fuel": "fuel_statement"}


@pytest.fixture
def model():
    fake = FakeLLMClient(answer())
    app.dependency_overrides[get_llm_client] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_llm_client, None)


@pytest.fixture
def no_model():
    app.dependency_overrides[get_llm_client] = lambda: None
    yield
    app.dependency_overrides.pop(get_llm_client, None)


def upload(content: bytes, name: str = "bill.pdf"):
    return client.post("/api/v1/extractions", files={"file": (name, content, "application/octet-stream")})


def detail(job_id: int) -> dict:
    return client.get(f"/api/v1/extractions/{job_id}").json()


# --- Samples ------------------------------------------------------------------------------


def test_sample_recordings_match_their_files_and_the_current_prompt():
    """Guards against stale recordings: a prompt change must come with re-recorded samples."""
    samples = load_samples()
    assert {s.key for s in samples} == set(EXPECTED_DOCUMENT_TYPES)
    for sample in samples:
        assert hashlib.sha256(sample.read()).hexdigest() == sample.sha256
        assert sample.response["prompt_version"] == PROMPT_VERSION
        result = interpret(json.loads(sample.response["raw_text"]))
        assert result.document_type == EXPECTED_DOCUMENT_TYPES[sample.key]


def test_samples_are_listed():
    listed = client.get("/api/v1/extractions/samples").json()
    assert [s["key"] for s in listed] == [s.key for s in load_samples()]
    assert {s["media_type"] for s in listed} == {"application/pdf", "image/png", "image/jpeg"}


def test_a_sample_runs_without_a_model_and_without_using_the_limit(no_model):
    response = client.post("/api/v1/extractions/samples/electricity")
    assert response.status_code == 202 and response.json()["origin"] == "sample"

    job = detail(response.json()["id"])
    assert job["status"] == "succeeded" and job["origin"] == "sample"
    assert job["document_type"] == "electricity_bill"
    assert job["fields"]["unit"]["value"] == "kWh"  # printed as 度 on the bill
    assert job["llm"]["model"] == sample_by_key("electricity").response["model"]
    assert job["llm"]["input_tokens"] == 0 and job["llm"]["latency_ms"] == 0
    assert client.get(f"/api/v1/extractions/{job['id']}/document").content == sample_by_key("electricity").read()
    assert client.get("/api/v1/extractions/quota").json()["used"] == 0


def test_uploading_a_sample_file_by_hand_uses_the_recording(model):
    sample = sample_by_key("gas")
    response = upload(sample.read(), "我的瓦斯單.png")
    assert response.status_code == 202 and response.json()["origin"] == "sample"
    assert detail(response.json()["id"])["document_type"] == "gas_bill"
    assert model.requests == []


def test_unknown_sample_is_404():
    assert client.post("/api/v1/extractions/samples/water").status_code == 404


def test_a_recording_for_another_prompt_version_is_not_used():
    with SessionLocal() as db:
        job_id = create_extraction(db, "bill.pdf", pdf_bytes(), origin="sample").id
    stale = ReplayClient(json.dumps(answer()), provider="openai", model="m", prompt_version="bill-extraction/v0")
    run_extraction(job_id, stale, SessionLocal)
    job = detail(job_id)
    assert job["status"] == "failed" and job["error_code"] == "llm_unavailable"
    assert "bill-extraction/v0" in job["error_message"]


# --- Reuse --------------------------------------------------------------------------------


def test_the_same_file_uploaded_again_reuses_the_earlier_answer(model):
    first = upload(pdf_bytes()).json()
    second = upload(pdf_bytes(), "again.pdf").json()

    assert first["origin"] == "model" and second["origin"] == "reused"
    assert len(model.requests) == 1
    a, b = detail(first["id"]), detail(second["id"])
    assert b["status"] == "succeeded" and b["fields"] == a["fields"]
    assert b["raw_output"] == a["raw_output"] and b["llm"]["input_tokens"] == 0
    assert client.get("/api/v1/extractions/quota").json()["used"] == 1


def test_failed_answers_are_not_reused(model):
    model.responder = LLMResponseError("truncated")
    upload(pdf_bytes())
    model.responder = answer()
    again = upload(pdf_bytes()).json()
    assert again["origin"] == "model" and len(model.requests) == 2
    assert detail(again["id"])["status"] == "succeeded"


def test_a_different_model_does_not_reuse_answers(model):
    upload(pdf_bytes())
    model.model = "another-model"
    assert upload(pdf_bytes()).json()["origin"] == "model"
    assert len(model.requests) == 2


# --- Daily limit --------------------------------------------------------------------------


def test_the_daily_limit_stops_model_calls_only(model, monkeypatch):
    monkeypatch.setattr(config, "DAILY_EXTRACTION_LIMIT", 1)
    assert upload(pdf_bytes()).status_code == 202

    refused = upload(image_bytes(), "new.png")
    assert refused.status_code == 429 and "1 次" in refused.json()["detail"]
    assert 0 < int(refused.headers["Retry-After"]) <= 24 * 3600
    assert len(model.requests) == 1

    # Answers that need no model call still work.
    assert upload(pdf_bytes()).json()["origin"] == "reused"
    assert client.post("/api/v1/extractions/samples/fuel").status_code == 202

    quota = client.get("/api/v1/extractions/quota").json()
    assert quota == {**quota, "limit": 1, "used": 1, "remaining": 0, "model_available": True}


def test_a_limit_of_zero_turns_off_model_uploads(model, monkeypatch):
    monkeypatch.setattr(config, "DAILY_EXTRACTION_LIMIT", 0)
    assert upload(pdf_bytes()).status_code == 429
    assert model.requests == []


def test_without_a_model_uploads_are_refused_but_the_quota_says_why(no_model):
    response = upload(pdf_bytes())
    assert response.status_code == 503 and "範例單據" in response.json()["detail"]
    assert client.get("/api/v1/extractions/quota").json()["model_available"] is False


def test_the_day_follows_taiwan_time():
    with SessionLocal() as db:
        for created in ("2026-12-08T15:59:00", "2026-12-08T16:01:00", "2026-12-08T16:20:00"):
            job = create_extraction(db, "bill.pdf", pdf_bytes())
            job.created_at = datetime.fromisoformat(created).replace(tzinfo=UTC)
        sample = create_extraction(db, "s.pdf", pdf_bytes(), origin="sample")
        sample.created_at = datetime(2026, 12, 8, 16, 30, tzinfo=UTC)
        db.commit()

        # 00:30 on 9 December in Taiwan: only the jobs after 16:00 UTC are today's, samples never count.
        quota = daily_quota(db, now=datetime(2026, 12, 8, 16, 30, tzinfo=UTC))
        assert quota.used == 2
        assert quota.resets_at == datetime(2026, 12, 9, 16, 0, tzinfo=UTC)
        assert db.query(Extraction).count() == 4
