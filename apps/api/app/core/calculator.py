from __future__ import annotations

import pandas as pd

FACTOR_REQUIRED_COLUMNS = [
    "factor_id",
    "activity_type",
    "unit",
    "factor_value",
    "factor_unit",
    "valid_year",
    "source",
    "version",
]
FACTOR_KEY_COLUMNS = ["activity_type", "unit", "valid_year"]


def validate_emission_factors(factors: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return usable factors and a list of configuration errors.

    A factor is uniquely identified by activity type, unit, and applicable year.
    Ambiguous factors are deliberately excluded so they cannot duplicate emissions.
    """
    data = factors.copy()
    issues: list[dict] = []
    missing = [column for column in FACTOR_REQUIRED_COLUMNS if column not in data.columns]
    if missing:
        return data.iloc[0:0], pd.DataFrame(
            [
                {
                    "row": None,
                    "factor_id": None,
                    "severity": "error",
                    "field": ", ".join(missing),
                    "message": "排放係數表缺少必要欄位",
                }
            ]
        )

    data["valid_year"] = pd.to_numeric(data["valid_year"], errors="coerce")
    data["factor_value"] = pd.to_numeric(data["factor_value"], errors="coerce")
    invalid_rows: set[int] = set()

    for index, row in data.iterrows():
        row_no = index + 2
        for column in ["factor_id", "activity_type", "unit", "factor_unit", "source", "version"]:
            if pd.isna(row[column]) or not str(row[column]).strip():
                invalid_rows.add(index)
                issues.append(
                    {
                        "row": row_no,
                        "factor_id": row["factor_id"],
                        "severity": "error",
                        "field": column,
                        "message": "不可空白",
                    }
                )
        if pd.isna(row["valid_year"]) or row["valid_year"] < 1900:
            invalid_rows.add(index)
            issues.append(
                {
                    "row": row_no,
                    "factor_id": row["factor_id"],
                    "severity": "error",
                    "field": "valid_year",
                    "message": "適用年度無效",
                }
            )
        if pd.isna(row["factor_value"]) or row["factor_value"] <= 0:
            invalid_rows.add(index)
            issues.append(
                {
                    "row": row_no,
                    "factor_id": row["factor_id"],
                    "severity": "error",
                    "field": "factor_value",
                    "message": "必須是大於 0 的數字",
                }
            )

    duplicate_keys = data.duplicated(FACTOR_KEY_COLUMNS, keep=False)
    for index in data.index[duplicate_keys]:
        invalid_rows.add(index)
        row = data.loc[index]
        issues.append(
            {
                "row": index + 2,
                "factor_id": row["factor_id"],
                "severity": "error",
                "field": ", ".join(FACTOR_KEY_COLUMNS),
                "message": "相同活動類型、單位與年度的係數不可重複",
            }
        )

    clean = data.loc[~data.index.isin(invalid_rows)].copy()
    return clean, pd.DataFrame(issues, columns=["row", "factor_id", "severity", "field", "message"])


def calculate_emissions(
    records: pd.DataFrame, factors: pd.DataFrame, rules: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    clean, factor_data = records.copy(), factors.copy()
    # Exported de-identified data stores dates as YYYY-MM. Parse it here so
    # the same calculation path can verify the original and exported records.
    clean["date"] = pd.to_datetime(clean["date"], errors="coerce")
    clean["year"] = clean["date"].dt.year
    factor_data["valid_year"] = pd.to_numeric(factor_data["valid_year"])
    result = clean.merge(rules[["activity_type", "scope", "category"]], on="activity_type", how="left")
    result = result.merge(
        factor_data,
        left_on=["activity_type", "unit", "year"],
        right_on=["activity_type", "unit", "valid_year"],
        how="left",
    )
    unmatched = result[result["factor_id"].isna()].copy()
    result["emissions_kgco2e"] = result["quantity"] * result["factor_value"]
    result["emissions_tco2e"] = result["emissions_kgco2e"] / 1000
    result["month"] = result["date"].dt.to_period("M").astype(str)
    return result, unmatched
