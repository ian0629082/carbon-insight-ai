import io

import pandas as pd
from fastapi.testclient import TestClient

from app.config import DATA_DIR
from app.main import app

client = TestClient(app)
SOURCE = (DATA_DIR / "manual_test_deidentification.csv").read_bytes()


def deidentify(retained: list[str] | None = None):
    data = {"retained_free_text": retained} if retained else None
    return client.post("/api/v1/deidentify", files={"file": ("raw.csv", SOURCE, "text/csv")}, data=data)


def test_pii_is_removed_and_totals_match():
    response = deidentify()
    assert response.status_code == 200
    body = response.json()
    output = pd.read_csv(io.StringIO(body["csv"]))
    for column in ["contact_name", "email", "phone", "address", "notes"]:
        assert column not in output
    assert output["company"].str.startswith("ORG-").all()
    assert body["original_total_tco2e"] is not None
    assert body["original_total_tco2e"] == body["deidentified_total_tco2e"]


def test_free_text_is_detected_and_can_be_retained_with_risk_warning():
    first = deidentify().json()
    assert "notes" in first["detected_free_text"]
    assert first["free_text_risks"].get("notes", 0) >= 1  # one note contains an email

    retained = deidentify(["notes"]).json()
    assert retained["retained_free_text"] == ["notes"]
    assert "notes" in pd.read_csv(io.StringIO(retained["csv"]))


def test_nothing_is_stored():
    deidentify()
    assert client.get("/api/v1/imports").json() == []
