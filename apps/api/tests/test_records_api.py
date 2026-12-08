from fastapi.testclient import TestClient

from app.config import DATA_DIR
from app.db import SessionLocal
from app.main import app
from app.seed import seed_reference_data

client = TestClient(app)


def import_csv(content: bytes, name: str = "data.csv"):
    return client.post("/api/v1/imports", files={"file": (name, content, "text/csv")})


def sample() -> bytes:
    return (DATA_DIR / "sample_valid.csv").read_bytes()


def test_import_stores_valid_rows_as_one_batch():
    response = import_csv(sample(), "sample_valid.csv")
    assert response.status_code == 201
    body = response.json()
    batch = body["batch"]
    assert batch["filename"] == "sample_valid.csv"
    assert batch["imported_rows"] == batch["source_rows"] > 0
    assert batch["invalid_rows"] == 0 and batch["duplicate_rows"] == 0
    assert client.get("/api/v1/imports").json()[0]["id"] == batch["id"]


def test_reimporting_same_file_skips_duplicates_without_overwriting():
    first = import_csv(sample()).json()["batch"]
    second = import_csv(sample()).json()
    assert second["batch"]["imported_rows"] == 0
    assert second["batch"]["duplicate_rows"] == first["imported_rows"]
    assert len(second["duplicates"]) == first["imported_rows"]
    total = sum(c["record_count"] for c in client.get("/api/v1/companies").json())
    assert total == first["imported_rows"]


def test_rows_with_errors_are_not_stored():
    body = import_csv((DATA_DIR / "manual_test_with_errors.csv").read_bytes()).json()
    batch = body["batch"]
    assert batch["invalid_rows"] > 0
    assert batch["imported_rows"] + batch["invalid_rows"] + batch["duplicate_rows"] == batch["source_rows"]


def test_file_level_error_creates_no_batch():
    body = import_csv("record_id,quantity\nA1,1\n".encode()).json()
    assert body["file_error"] is True and body["batch"] is None
    assert client.get("/api/v1/imports").json() == []


def test_same_record_id_in_different_companies_is_allowed():
    # Within one file record_id must be unique (v1 validator rule), so use two files.
    header = "record_id,date,company,site,department,activity_type,quantity,unit\n"
    first = import_csv((header + "A1,2025-01-01,甲公司,台北,行政,外購電力,100,kWh\n").encode()).json()["batch"]
    second = import_csv((header + "A1,2025-01-01,乙公司,台中,生產,外購電力,200,kWh\n").encode()).json()["batch"]
    assert first["imported_rows"] == second["imported_rows"] == 1
    companies = client.get("/api/v1/companies").json()
    assert [c["record_count"] for c in companies] == [1, 1]


def test_company_emissions_match_stateless_calculation():
    import_csv(sample())
    company = client.get("/api/v1/companies").json()[0]
    stored = client.get(f"/api/v1/companies/{company['id']}/emissions").json()
    preview = client.post("/api/v1/calculations", files={"file": ("s.csv", sample(), "text/csv")}).json()
    assert round(stored["kpis"]["total_tco2e"], 5) == round(preview["kpis"]["total_tco2e"], 5) == 161.37595
    assert stored["yearly"] and stored["anomalies"]
    # Traceability: every calculated row points to the batch it was imported from.
    assert all(row["import_batch_id"] for row in stored["results"])


def test_unknown_company_returns_404():
    assert client.get("/api/v1/companies/999999/emissions").status_code == 404


def test_seed_is_idempotent():
    with SessionLocal() as session:
        first = seed_reference_data(session)
        second = seed_reference_data(session)
    assert first == second
    factors = client.get("/api/v1/emission-factors").json()
    assert len(factors) == first["emission_factors"]
