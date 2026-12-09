"""Classification suggestions for extracted bills. No network: fake model and embeddings."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from knowledge_fixtures import GENERATOR, PASSAGES, VEHICLES, create_knowledge_base, passage_number
from sqlalchemy import func, select

from app.db import SessionLocal
from app.llm import FakeLLMClient, LLMResponseError
from app.main import app
from app.models import ActivityRule, ClassificationSuggestion, Extraction, SourceDocument, utcnow
from app.routers.extractions import get_llm_client
from app.routers.qa import get_embedder
from app.services.classification import NothingToClassify, compare_with_rule, subject_of

client = TestClient(app)


def make_extraction(
    activity="柴油", unit="L", document_type="fuel_receipt", status="succeeded", reviewed=None, period_end="2025-06-30"
) -> int:
    with SessionLocal() as session:
        document = SourceDocument(
            filename="receipt.png",
            media_type="image/png",
            size_bytes=3,
            sha256="1" * 64,
            content=b"png",
            expires_at=utcnow() + timedelta(days=7),
        )
        fields = {"activity_type": {"value": activity}, "unit": {"value": unit}, "period_end": {"value": period_end}}
        job = Extraction(
            document=document,
            status=status,
            origin="model",
            document_type=document_type,
            result={"fields": fields} if status == "succeeded" else None,
            reviewed_values=reviewed,
        )
        session.add(job)
        session.commit()
        return job.id


def diesel_answer(request):
    vehicles, generator = passage_number(request, VEHICLES), passage_number(request, GENERATOR)
    return {
        "status": "answered",
        "category": "移動燃燒",
        "scope": "Scope 1",
        "depends_on_use": True,
        "alternatives": [{"category": "固定燃燒", "scope": "Scope 1", "condition": "柴油用於緊急發電機"}],
        "explanation": f"加油收據多為車輛用油，屬移動燃燒 [{vehicles}]；用於發電機則為固定燃燒 [{generator}]。",
        "citations": [
            {"passage": vehicles, "quote": "使用化石燃料之運輸設備，例如：貨車"},
            {"passage": generator, "quote": "例如：鍋爐、加熱爐、緊急發電機"},
        ],
    }


@pytest.fixture
def setup():
    embedder = create_knowledge_base([*PASSAGES, ("二、排放源鑑別", "2-4", VEHICLES)])
    holder = {}

    def install(answer):
        holder["llm"] = FakeLLMClient(lambda request: answer(request) if callable(answer) else answer, model="m")
        app.dependency_overrides[get_llm_client] = lambda: holder["llm"]
        app.dependency_overrides[get_embedder] = lambda: embedder
        return holder["llm"]

    yield install
    app.dependency_overrides.pop(get_llm_client, None)
    app.dependency_overrides.pop(get_embedder, None)


def classification(extraction_id: int):
    return client.get(f"/api/v1/extractions/{extraction_id}/classification")


# --- comparing with the system's rule ------------------------------------------------------


def rule(scope, category):
    return ActivityRule(activity_type="x", scope=scope, category=category, default_unit="L")


def result(scope, category, alternatives=(), status="answered"):
    return {"status": status, "scope": scope, "category": category, "alternatives": list(alternatives)}


@pytest.mark.parametrize(
    "the_rule, the_result, expected",
    [
        (rule("Scope 1", "移動燃燒"), result("Scope 1", "移動燃燒"), "matches"),
        # The rules table names purchased electricity by its scope name.
        (rule("Scope 2", "能源間接排放"), result("Scope 2", "外購電力"), "matches"),
        (
            rule("Scope 1", "固定燃燒"),
            result("Scope 1", "移動燃燒", [{"scope": "Scope 1", "category": "固定燃燒", "condition": "發電機"}]),
            "alternative",
        ),
        (rule("Scope 1", "固定燃燒"), result("Scope 2", "外購電力"), "differs"),
        (rule("Scope 1", "固定燃燒"), result(None, None, status="not_found"), "unknown"),
        (None, result("Scope 1", "固定燃燒"), "unknown"),
    ],
)
def test_compare_with_rule(the_rule, the_result, expected):
    assert compare_with_rule(the_result, the_rule) == expected


def test_reviewed_values_are_classified_over_the_models():
    extraction_id = make_extraction(activity="柴油", reviewed={"activity_type": "汽油", "unit": "L"})
    with SessionLocal() as session:
        assert subject_of(session.get(Extraction, extraction_id)).activity_type == "汽油"


def test_an_extraction_without_activity_type_cannot_be_classified():
    extraction_id = make_extraction(activity=None)
    with SessionLocal() as session, pytest.raises(NothingToClassify):
        subject_of(session.get(Extraction, extraction_id))


# --- API -----------------------------------------------------------------------------------


def test_suggestion_is_cited_and_compared_with_the_rule(setup):
    setup(diesel_answer)
    body = classification(make_extraction()).json()

    assert (body["status"], body["scope"], body["category"]) == ("answered", "Scope 1", "移動燃燒")
    assert body["depends_on_use"] is True
    assert body["alternatives"][0]["category"] == "固定燃燒"
    assert {c["page_label"] for c in body["citations"]} == {"2-3", "2-4"}
    # Seeded rules: diesel is Scope 1 mobile combustion, so the suggestion agrees.
    assert body["current_rule"] == {"scope": "Scope 1", "category": "移動燃燒"}
    assert body["rule_status"] == "matches"
    assert body["factor_year"] == 2025
    assert body["current_factor"]["valid_year"] == 2025
    assert body["current_factor"]["is_demo"] is False  # official factors, see data/factor_inputs.json
    assert body["origin"] == "model"


def test_the_factor_is_the_one_for_the_bills_year(setup):
    """Seeded factors are for 2025 only. The calculation does not fall back to another
    year, so neither does the factor shown next to the suggestion."""
    setup(diesel_answer)
    later = classification(make_extraction(period_end="2026-01-31")).json()
    assert later["factor_year"] == 2026 and later["current_factor"] is None

    undated = classification(make_extraction(period_end=None)).json()
    assert undated["factor_year"] is None and undated["current_factor"] is None

    # A reviewed date wins over the model's.
    reviewed = make_extraction(
        period_end="2026-01-31", reviewed={"activity_type": "柴油", "unit": "L", "period_end": "2025-12-31"}
    )
    body = classification(reviewed).json()
    assert body["factor_year"] == 2025 and body["current_factor"]["valid_year"] == 2025


def test_the_same_kind_of_bill_reuses_the_suggestion(setup):
    llm = setup(diesel_answer)
    classification(make_extraction())
    second = classification(make_extraction()).json()
    assert second["origin"] == "reused"
    assert second["llm"]["input_tokens"] is None  # nothing was spent on this request
    assert len(llm.requests) == 1

    classification(make_extraction(document_type="fuel_statement"))  # another kind of bill
    assert len(llm.requests) == 2
    with SessionLocal() as session:
        assert session.scalar(select(func.count()).select_from(ClassificationSuggestion)) == 2


def test_a_suggestion_without_verified_citations_is_not_offered(setup):
    setup(
        {
            "status": "answered",
            "category": "固定燃燒",
            "scope": "Scope 1",
            "depends_on_use": False,
            "alternatives": [],
            "explanation": "柴油一律為固定燃燒 [1]。",
            "citations": [{"passage": 1, "quote": "柴油一律為固定燃燒"}],
        }
    )
    body = classification(make_extraction()).json()
    assert (body["status"], body["scope"], body["category"]) == ("not_found", None, None)
    assert body["citations"] == []
    assert body["verification"] == {"dropped_citations": 1, "downgraded": True}
    assert body["rule_status"] == "unknown"


def test_without_a_model_only_stored_suggestions_are_served(setup):
    setup(diesel_answer)
    classification(make_extraction())
    app.dependency_overrides[get_llm_client] = lambda: None
    assert classification(make_extraction()).json()["origin"] == "reused"
    assert classification(make_extraction(activity="天然氣", unit="m3")).status_code == 503


def test_errors_are_reported(setup):
    setup(lambda request: LLMResponseError("bad", "{"))
    assert classification(make_extraction()).status_code == 502
    assert classification(make_extraction(activity=None)).status_code == 409
    assert classification(999_999).status_code == 404


def test_an_empty_knowledge_base_is_reported():
    app.dependency_overrides[get_llm_client] = lambda: FakeLLMClient({}, model="m")
    try:
        response = classification(make_extraction())
    finally:
        app.dependency_overrides.pop(get_llm_client, None)
    assert response.status_code == 503
