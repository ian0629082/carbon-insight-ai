"""Extraction API: upload -> background job -> status and result. Uses FakeLLMClient."""

from datetime import timedelta

import pytest
from bill_fixtures import answer, image_bytes, pdf_bytes
from fastapi.testclient import TestClient

from app import config
from app.db import SessionLocal
from app.extraction import PROMPT_VERSION
from app.llm import FakeLLMClient, LLMResponseError, LLMUnavailable
from app.main import app
from app.models import Extraction, SourceDocument, utcnow
from app.routers.extractions import get_llm_client
from app.services.extractions import (
    create_extraction,
    fail_interrupted_jobs,
    purge_expired_documents,
    run_extraction,
)

client = TestClient(app)


@pytest.fixture
def model():
    """Install a fake model; tests set `model.responder` (FakeLLMClient's answer) as needed."""
    fake = FakeLLMClient(answer())
    app.dependency_overrides[get_llm_client] = lambda: fake
    yield fake
    app.dependency_overrides.pop(get_llm_client, None)


def upload(content: bytes, name: str = "bill.pdf"):
    return client.post("/api/v1/extractions", files={"file": (name, content, "application/octet-stream")})


def test_upload_runs_extraction_and_keeps_the_audit_trail(model):
    pdf = pdf_bytes()
    response = upload(pdf, "六月電費.pdf")
    assert response.status_code == 202
    queued = response.json()
    assert queued["status"] == "queued" and queued["filename"] == "六月電費.pdf"
    assert queued["media_type"] == "application/pdf" and queued["page_count"] == 1

    # TestClient runs background tasks before returning, so the job is already done.
    detail = client.get(f"/api/v1/extractions/{queued['id']}").json()
    assert detail["status"] == "succeeded" and detail["needs_review"] is False
    assert detail["document_type"] == "electricity_bill" and detail["printed_unit"] == "度"
    quantity = detail["fields"]["quantity"]
    assert quantity["value"] == 2846 and quantity["confidence"] == 0.95 and quantity["issues"] == []
    assert len(detail["cross_check"]["line_items"]) == 3
    assert detail["llm"]["provider"] == "fake" and detail["llm"]["prompt_version"] == PROMPT_VERSION
    assert detail["llm"]["fingerprint"] == model.requests[0].fingerprint("fake-model")
    assert detail["raw_output"].startswith("{") and detail["document_available"] is True

    listed = client.get("/api/v1/extractions").json()
    assert [item["id"] for item in listed] == [queued["id"]]

    original = client.get(f"/api/v1/extractions/{queued['id']}/document")
    assert original.status_code == 200 and original.content == pdf
    assert original.headers["content-type"] == "application/pdf"
    assert "filename*=UTF-8''" in original.headers["content-disposition"]


def test_fields_failing_checks_are_listed_for_review(model):
    model.responder = answer(quantity=640189)  # meter reading mistaken for usage
    job_id = upload(image_bytes(), "bill.png").json()["id"]
    detail = client.get(f"/api/v1/extractions/{job_id}").json()
    assert detail["needs_review"] is True and detail["review_fields"] == ["quantity"]
    assert any("抄表指數差" in issue for issue in detail["fields"]["quantity"]["issues"])
    assert client.get("/api/v1/extractions").json()[0]["review_fields"] == ["quantity"]


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (LLMResponseError("模型拒絕回答", raw_text="I can't help"), "llm_bad_response"),
        (LLMUnavailable("down"), "llm_unavailable"),
    ],
)
def test_model_failures_are_recorded_on_the_job(model, error, code):
    model.responder = error
    job_id = upload(pdf_bytes()).json()["id"]
    detail = client.get(f"/api/v1/extractions/{job_id}").json()
    assert detail["status"] == "failed" and detail["error_code"] == code
    assert detail["fields"] is None and detail["llm"] is None
    if code == "llm_bad_response":
        assert detail["raw_output"] == "I can't help"


def test_unusable_uploads_are_rejected_before_anything_is_stored(model, monkeypatch):
    assert upload(b"not a bill", "notes.txt").status_code == 422
    monkeypatch.setattr(config, "MAX_DOCUMENT_BYTES", 1000)
    assert upload(pdf_bytes()).status_code == 413
    assert client.get("/api/v1/extractions").json() == []
    assert model.requests == []


def test_upload_is_refused_when_no_model_is_configured(monkeypatch):
    # Set every LLM setting explicitly: a developer's apps/api/.env must not change the outcome.
    monkeypatch.setattr(config, "LLM_PROVIDER", "openai")
    monkeypatch.setattr(config, "OPENAI_MODEL", "gpt-test")
    monkeypatch.setattr(config, "OPENAI_API_KEY", None)
    response = upload(pdf_bytes())
    assert response.status_code == 503 and "OPENAI_API_KEY" in response.json()["detail"]
    assert client.get("/api/v1/extractions").json() == []


def test_unknown_extraction_is_404():
    assert client.get("/api/v1/extractions/999999").status_code == 404
    assert client.get("/api/v1/extractions/999999/document").status_code == 404


def test_expired_documents_are_purged_but_the_record_stays(model):
    job_id = upload(pdf_bytes()).json()["id"]
    with SessionLocal() as db:
        job = db.get(Extraction, job_id)
        job.document.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
        assert purge_expired_documents(db) == 1
        db.commit()
        assert db.get(SourceDocument, job.document_id).content is None

    assert client.get(f"/api/v1/extractions/{job_id}/document").status_code == 410
    detail = client.get(f"/api/v1/extractions/{job_id}").json()
    assert detail["document_available"] is False and detail["fields"]["quantity"]["value"] == 2846


def _expire_document(job_id: int) -> int:
    """Moves the job's file past its retention date without purging it; returns its id."""
    with SessionLocal() as db:
        job = db.get(Extraction, job_id)
        job.document.expires_at = utcnow() - timedelta(minutes=1)
        db.commit()
        return job.document_id


def test_expired_documents_are_refused_even_before_a_purge(model):
    job_id = upload(pdf_bytes()).json()["id"]
    document_id = _expire_document(job_id)

    detail = client.get(f"/api/v1/extractions/{job_id}").json()
    assert detail["document_available"] is False
    assert client.get(f"/api/v1/extractions/{job_id}/document").status_code == 410
    # The refused read also cleared the file.
    with SessionLocal() as db:
        document = db.get(SourceDocument, document_id)
        assert document.content is None and document.purged_at is not None


def test_startup_purges_expired_documents(model):
    job_id = upload(pdf_bytes()).json()["id"]
    document_id = _expire_document(job_id)
    with TestClient(app):  # entering the client runs the lifespan startup
        pass
    with SessionLocal() as db:
        assert db.get(SourceDocument, document_id).content is None


def test_jobs_cut_off_by_a_restart_are_marked_failed():
    with SessionLocal() as db:
        job = create_extraction(db, "bill.pdf", pdf_bytes())
        assert job.status == "queued"
        assert fail_interrupted_jobs(db) == 1
        db.refresh(job)
        assert (job.status, job.error_code) == ("failed", "interrupted")
        # A job that is no longer queued is never run again.
        fake = FakeLLMClient(answer())
        run_extraction(job.id, fake, SessionLocal)
        assert fake.requests == []


# --- human review -------------------------------------------------------------------------

REVIEWED = {
    "activity_type": "外購電力",
    "quantity": 2846,
    "unit": "kWh",
    "period_start": "2025-06-01",
    "period_end": "2025-06-30",
    "issue_date": "2025-07-10",
    "total_amount": 13162,
    "document_number": "27-99-7724-41-8",
    "vendor_name": "合成電力股份有限公司",
    "customer_name": "示範物流有限公司 新竹辦公室",
    "site_address": "新竹市東區合成大道2號5樓",
}


def confirm(job_id: int, values=None, **overrides):
    body = {
        "values": {**REVIEWED, **(values or {})},
        "company": "示範物流",
        "site": "新竹辦公室",
        "department": "總務部",
    }
    return client.post(f"/api/v1/extractions/{job_id}/confirm", json={**body, **overrides})


def test_confirming_stores_corrections_and_creates_a_traceable_record(model):
    model.responder = answer(quantity=640189)  # the reviewer fixes the misread quantity
    job_id = upload(pdf_bytes(), "六月電費.pdf").json()["id"]

    response = confirm(job_id)
    assert response.status_code == 200
    review = response.json()["review"]
    assert review["corrections"] == [{"field": "quantity", "extracted": 640189, "corrected": 2846.0}]
    assert review["record_id"] == "27-99-7724-41-8"

    companies = client.get("/api/v1/companies").json()
    assert [(c["name"], c["record_count"]) for c in companies] == [("示範物流", 1)]
    assert review["company_id"] == companies[0]["id"]
    emissions = client.get(f"/api/v1/companies/{review['company_id']}/emissions").json()
    [row] = emissions["results"]
    assert row["quantity"] == 2846 and row["date"].startswith("2025-06-30")
    assert row["import_batch_id"] == review["import_batch_id"]
    batch = next(b for b in client.get("/api/v1/imports").json() if b["id"] == review["import_batch_id"])
    assert batch["filename"] == f"單據 #{job_id}：六月電費.pdf" and batch["imported_rows"] == 1

    # The model output is untouched: both versions stay on record.
    detail = client.get(f"/api/v1/extractions/{job_id}").json()
    assert detail["fields"]["quantity"]["value"] == 640189 and detail["review"] == review
    assert client.get("/api/v1/extractions").json()[0]["reviewed"] is True


def test_unchanged_values_record_no_corrections(model):
    job_id = upload(pdf_bytes()).json()["id"]
    assert confirm(job_id).json()["review"]["corrections"] == []


def test_an_extraction_is_confirmed_only_once(model):
    job_id = upload(pdf_bytes()).json()["id"]
    assert confirm(job_id).status_code == 200
    second = confirm(job_id, record_id="OTHER-1")
    assert second.status_code == 409 and "已經確認過" in second.json()["detail"]


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"unit": "m3"}, "unit"),
        ({"quantity": 0}, "quantity"),
        ({"quantity": None}, "quantity"),
        ({"period_end": "114/06/30"}, "period_end"),
        ({"period_start": "2025-07-01"}, "起日晚於迄日"),
    ],
)
def test_invalid_values_are_rejected_and_nothing_is_stored(model, values, message):
    job_id = upload(pdf_bytes()).json()["id"]
    response = confirm(job_id, values)
    assert response.status_code == 422 and message in response.json()["detail"]
    assert client.get("/api/v1/companies").json() == []
    assert client.get(f"/api/v1/extractions/{job_id}").json()["review"] is None


def test_record_id_must_be_new_for_the_company(model):
    first = upload(pdf_bytes()).json()["id"]
    second = upload(pdf_bytes()).json()["id"]
    assert confirm(first).status_code == 200
    duplicate = confirm(second)
    assert duplicate.status_code == 409 and "27-99-7724-41-8" in duplicate.json()["detail"]
    assert confirm(second, record_id="BILL-JUNE-COPY").status_code == 200


def test_record_id_falls_back_to_the_extraction_id(model):
    job_id = upload(pdf_bytes()).json()["id"]
    review = confirm(job_id, {"document_number": None}).json()["review"]
    assert review["record_id"] == f"BILL-{job_id}"


def test_failed_extractions_cannot_be_confirmed(model):
    model.responder = LLMUnavailable("down")
    job_id = upload(pdf_bytes()).json()["id"]
    assert confirm(job_id).status_code == 409
    assert confirm(999999).status_code == 404
