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
    body = import_csv(b"record_id,quantity\nA1,1\n").json()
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
    assert round(stored["kpis"]["total_tco2e"], 5) == round(preview["kpis"]["total_tco2e"], 5) == 154.48741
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


def test_dashboard_filters_by_year_and_site():
    # The demo factors cover 2025 only, so the 2024 record is "unmatched": it still
    # counts as available data for the year filter but has no emissions.
    header = "record_id,date,company,site,department,activity_type,quantity,unit\n"
    rows = (
        "A1,2024-03-01,甲公司,台北,行政,外購電力,1000,kWh\n"
        "A2,2025-03-01,甲公司,台北,行政,外購電力,2000,kWh\n"
        "A3,2025-04-01,甲公司,台中,生產,外購電力,4000,kWh\n"
    )
    import_csv((header + rows).encode())
    company = client.get("/api/v1/companies").json()[0]
    url = f"/api/v1/companies/{company['id']}/emissions"

    everything = client.get(url).json()
    assert everything["filters"]["years"] == [2024, 2025]
    assert [s["name"] for s in everything["filters"]["sites"]] == ["台中", "台北"]
    assert {r["record_id"] for r in everything["results"]} == {"A2", "A3"}
    assert [u["record_id"] for u in everything["unmatched"]] == ["A1"]

    only_2024 = client.get(url, params={"year": 2024}).json()
    assert only_2024["filters"]["year"] == 2024
    assert only_2024["results"] == [] and only_2024["kpis"] is None
    assert [u["record_id"] for u in only_2024["unmatched"]] == ["A1"]

    taipei = next(s for s in everything["filters"]["sites"] if s["name"] == "台北")
    taipei_2025 = client.get(url, params={"year": 2025, "site_id": taipei["id"]}).json()
    assert [r["record_id"] for r in taipei_2025["results"]] == ["A2"]
    assert taipei_2025["kpis"]["total_tco2e"] < everything["kpis"]["total_tco2e"]

    assert client.get(url, params={"site_id": 999999}).status_code == 404
