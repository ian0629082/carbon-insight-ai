from fastapi.testclient import TestClient

from app import config
from app.config import DATA_DIR
from app.main import app

client = TestClient(app)


def upload(content: bytes, name: str = "data.csv"):
    return client.post("/api/v1/calculations", files={"file": (name, content, "text/csv")})


def test_health():
    assert client.get("/health").json() == {"status": "ok"}


def test_sample_file_total_uses_official_factors():
    response = upload((DATA_DIR / "sample_valid.csv").read_bytes())
    assert response.status_code == 200
    body = response.json()
    assert body["issues"] == []
    assert body["unmatched"] == []
    assert round(body["kpis"]["total_tco2e"], 5) == 154.48413
    assert body["kpis"]["scope1_tco2e"] + body["kpis"]["scope2_tco2e"] == body["kpis"]["total_tco2e"]
    assert body["monthly"] and body["by_activity"]


def test_invalid_rows_are_reported_and_excluded():
    response = upload((DATA_DIR / "manual_test_with_errors.csv").read_bytes())
    body = response.json()
    assert response.status_code == 200
    assert body["issues"]
    assert body["quality"]["error_records"] > 0
    bad_ids = {issue["record_id"] for issue in body["issues"]}
    assert not bad_ids & {row["record_id"] for row in body["results"]}


def test_missing_columns_is_a_file_error():
    body = upload(b"record_id,quantity\nA1,1\n").json()
    assert body["file_error"] is True
    assert body["kpis"] is None


def test_utf8_bom_csv_from_excel_is_accepted():
    utf8_bom = b"\xef\xbb\xbf"
    content = utf8_bom + (DATA_DIR / "sample_valid.csv").read_bytes()
    assert upload(content).json()["issues"] == []


def test_the_downloadable_template_passes_the_checks():
    # The import page offers this file as a starting point; it must work as is.
    template = config.REPO_ROOT / "apps" / "web" / "public" / "samples" / "activity_template.csv"
    body = upload(template.read_bytes()).json()
    assert body["issues"] == [] and body["unmatched"] == []
    assert {row["activity_type"] for row in body["by_activity"]} == {"外購電力", "汽油", "柴油", "天然氣"}


def test_big5_csv_from_excel_is_accepted():
    # Excel on Traditional Chinese Windows saves plain "CSV" in cp950, not UTF-8.
    content = (DATA_DIR / "sample_valid.csv").read_text(encoding="utf-8").encode("cp950")
    body = upload(content).json()
    assert body["issues"] == []
    assert round(body["kpis"]["total_tco2e"], 5) == 154.48413


def test_an_undecodable_file_says_how_to_save_it():
    response = upload(b"record_id,date\n" + b"\xff\xfe\x80\x81\n")
    assert response.status_code == 422
    assert "CSV UTF-8" in response.json()["detail"]


def test_empty_file_returns_422():
    assert upload(b"").status_code == 422


def test_emission_factors_endpoint():
    factors = client.get("/api/v1/emission-factors").json()
    assert {f["factor_id"] for f in factors} >= {"EF001"}
