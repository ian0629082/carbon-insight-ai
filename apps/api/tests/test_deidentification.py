import pandas as pd

from app.core.calculator import calculate_emissions
from app.core.deidentification import classify_columns, deidentify_records, scan_text_risks
from app.core.validator import validate_records


def rules():
    return pd.DataFrame(
        [{"activity_type": "electricity", "scope": "Scope 2", "category": "energy", "default_unit": "kWh"}]
    )


def factors():
    return pd.DataFrame(
        [
            {
                "factor_id": "EF-2025",
                "activity_type": "electricity",
                "unit": "kWh",
                "factor_value": 0.5,
                "factor_unit": "kgCO2e/kWh",
                "valid_year": 2025,
                "source": "test",
                "version": "v1",
            }
        ]
    )


def records():
    return pd.DataFrame(
        [
            {
                "record_id": "internal-1",
                "date": "2025-01-15",
                "company": "Acme",
                "site": "Taipei",
                "department": "Ops",
                "activity_type": "electricity",
                "quantity": 100,
                "unit": "kWh",
                "contact_name": "Ada",
                "email": "ada@example.com",
                "invoice_number": "INV-001",
                "notes": "meter checked",
            },
            {
                "record_id": "internal-2",
                "date": "2025-01-29",
                "company": "Acme",
                "site": "Taichung",
                "department": "Ops",
                "activity_type": "electricity",
                "quantity": 200,
                "unit": "kWh",
                "contact_name": "Ben",
                "email": "ben@example.com",
                "invoice_number": "INV-001",
                "notes": "meter checked",
            },
        ]
    )


def test_deidentification_removes_pii_and_preserves_calculation():
    clean, issues = validate_records(records(), rules())
    assert issues.empty
    deidentified, report = deidentify_records(clean)

    assert "contact_name" not in deidentified
    assert "email" not in deidentified
    assert "notes" not in deidentified
    assert deidentified["record_id"].tolist() == ["REC-000001", "REC-000002"]
    assert deidentified["company"].tolist() == ["ORG-001", "ORG-001"]
    assert deidentified["site"].tolist() == ["SITE-001", "SITE-002"]
    assert deidentified["department"].tolist() == ["DEPT-001", "DEPT-001"]
    assert deidentified["date"].tolist() == ["2025-01", "2025-01"]
    assert deidentified["invoice_number"].nunique() == 1
    assert deidentified["invoice_number"].str.len().eq(64).all()
    assert set(report["removed_columns"]) == {"contact_name", "email", "notes"}

    original_result, _ = calculate_emissions(clean, factors(), rules())
    deidentified_result, _ = calculate_emissions(deidentified, factors(), rules())
    assert original_result["emissions_tco2e"].sum() == deidentified_result["emissions_tco2e"].sum()


def test_bill_hash_uses_new_random_salt_per_export():
    clean, _ = validate_records(records(), rules())
    first, _ = deidentify_records(clean)
    second, _ = deidentify_records(clean)
    assert first.loc[0, "invoice_number"] != second.loc[0, "invoice_number"]


def test_user_can_retain_free_text_but_risks_are_visible():
    data = records()
    deidentified, report = deidentify_records(data, retained_free_text=["notes"])
    assert deidentified["notes"].tolist() == ["meter checked", "meter checked"]
    assert report["user_retained_free_text"] == ["notes"]
    data["notes"] = "contact ada@example.com at 0912-345-678"
    assert scan_text_risks(data, ["notes"]) == {"notes": 2}


def test_classifier_does_not_treat_required_company_dimension_as_pii():
    classified = classify_columns(records())
    assert "company" not in classified["pii"]
    assert "invoice_number" in classified["bill"]
