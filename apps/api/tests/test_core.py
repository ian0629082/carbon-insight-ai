import pandas as pd

from app.config import DATA_DIR
from app.core.analytics import detect_monthly_anomalies, target_progress, yearly_comparison
from app.core.calculator import calculate_emissions, validate_emission_factors
from app.core.validator import validate_records


def rules():
    return pd.DataFrame(
        [{"activity_type": "外購電力", "scope": "Scope 2", "category": "能源間接排放", "default_unit": "kWh"}]
    )


def test_valid_record_is_calculated():
    records = pd.DataFrame(
        [
            {
                "record_id": "A1",
                "date": "2025-01-01",
                "company": "C",
                "site": "S",
                "department": "D",
                "activity_type": "外購電力",
                "quantity": 100,
                "unit": "kWh",
            }
        ]
    )
    clean, issues = validate_records(records, rules())
    assert issues.empty
    factors = pd.DataFrame(
        [
            {
                "factor_id": "EF1",
                "activity_type": "外購電力",
                "unit": "kWh",
                "factor_value": 0.5,
                "factor_unit": "kgCO2e/kWh",
                "valid_year": 2025,
                "source": "test",
                "version": "v1",
            }
        ]
    )
    result, unmatched = calculate_emissions(clean, factors, rules())
    assert unmatched.empty
    assert result.loc[0, "emissions_tco2e"] == 0.05


def test_duplicate_record_is_invalid():
    records = pd.DataFrame(
        [
            {
                "record_id": "A1",
                "date": "2025-01-01",
                "company": "C",
                "site": "S",
                "department": "D",
                "activity_type": "外購電力",
                "quantity": 1,
                "unit": "kWh",
            }
        ]
        * 2
    )
    _, issues = validate_records(records, rules())
    assert (issues["field"] == "record_id").sum() == 2


def test_missing_required_columns_is_a_file_level_error():
    records = pd.DataFrame([{"record_id": "A1", "quantity": 1, "unit": "kWh"}])
    _, issues = validate_records(records, rules())
    assert len(issues) == 1
    assert pd.isna(issues.loc[0, "row"])
    assert "date" in issues.loc[0, "field"]


def test_missing_factor_is_returned_as_unmatched():
    records = pd.DataFrame(
        [
            {
                "record_id": "A1",
                "date": "2024-01-01",
                "company": "C",
                "site": "S",
                "department": "D",
                "activity_type": "外購電力",
                "quantity": 100,
                "unit": "kWh",
            }
        ]
    )
    factors = pd.DataFrame(
        [
            {
                "factor_id": "EF1",
                "activity_type": "外購電力",
                "unit": "kWh",
                "factor_value": 0.5,
                "factor_unit": "kgCO2e/kWh",
                "valid_year": 2025,
                "source": "test",
                "version": "v1",
            }
        ]
    )
    clean, issues = validate_records(records, rules())
    result, unmatched = calculate_emissions(clean, factors, rules())
    assert issues.empty
    assert unmatched["record_id"].tolist() == ["A1"]
    assert result["emissions_tco2e"].isna().all()


def test_duplicate_factor_is_excluded_to_prevent_double_counting():
    factors = pd.DataFrame(
        [
            {
                "factor_id": "EF1",
                "activity_type": "外購電力",
                "unit": "kWh",
                "factor_value": 0.5,
                "factor_unit": "kgCO2e/kWh",
                "valid_year": 2025,
                "source": "test",
                "version": "v1",
            },
            {
                "factor_id": "EF2",
                "activity_type": "外購電力",
                "unit": "kWh",
                "factor_value": 0.6,
                "factor_unit": "kgCO2e/kWh",
                "valid_year": 2025,
                "source": "test",
                "version": "v2",
            },
        ]
    )
    usable, issues = validate_emission_factors(factors)
    assert usable.empty
    assert len(issues) == 2


def test_yearly_comparison_and_anomaly_detection():
    results = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2025-01-01", "2025-02-01", "2025-03-01"]),
            "month": ["2024-01", "2025-01", "2025-02", "2025-03"],
            "emissions_tco2e": [10.0, 10.0, 10.0, 100.0],
        }
    )
    comparison = yearly_comparison(results)
    anomalies = detect_monthly_anomalies(results, threshold=1.0)
    assert comparison["emissions_tco2e"].tolist() == [10.0, 120.0]
    assert anomalies.loc[anomalies["month"] == "2025-03", "is_anomaly"].item()


def test_target_progress_uses_baseline_and_target_years():
    results = pd.DataFrame(
        {
            "date": pd.to_datetime(["2024-01-01", "2025-01-01"]),
            "emissions_tco2e": [100.0, 90.0],
        }
    )
    progress = target_progress(
        results, pd.Series({"baseline_year": 2024, "target_year": 2025, "reduction_percent": 10.0})
    )
    assert progress == {"baseline_tco2e": 100.0, "current_tco2e": 90.0, "target_tco2e": 90.0, "achieved": True}


def test_sample_total_is_traceable():
    rules_data = pd.read_csv(DATA_DIR / "activity_rules.csv")
    factors = pd.read_csv(DATA_DIR / "emission_factors.csv")
    records = pd.read_csv(DATA_DIR / "sample_valid.csv")
    clean, issues = validate_records(records, rules_data)
    results, unmatched = calculate_emissions(clean, factors, rules_data)
    assert issues.empty and unmatched.empty
    assert round(results["emissions_tco2e"].sum(), 5) == 154.48741
