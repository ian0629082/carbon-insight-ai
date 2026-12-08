from __future__ import annotations

import pandas as pd

from .units import normalize_unit

REQUIRED_COLUMNS = ["record_id", "date", "company", "site", "department", "activity_type", "quantity", "unit"]


def validate_records(records: pd.DataFrame, rules: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    data = records.copy()
    issues: list[dict] = []
    missing = [col for col in REQUIRED_COLUMNS if col not in data.columns]
    if missing:
        return data, pd.DataFrame(
            [
                {
                    "row": None,
                    "record_id": None,
                    "severity": "error",
                    "field": ", ".join(missing),
                    "message": "缺少必要欄位",
                }
            ]
        )

    data["unit"] = data["unit"].map(normalize_unit)
    parsed_dates = pd.to_datetime(data["date"], errors="coerce")
    quantities = pd.to_numeric(data["quantity"], errors="coerce")
    rule_map = rules.set_index("activity_type")["default_unit"].to_dict()

    for index, row in data.iterrows():
        row_no = index + 2
        record_id = row["record_id"]
        for col in ["record_id", "company", "site", "department", "activity_type", "unit"]:
            if pd.isna(row[col]) or str(row[col]).strip() == "":
                issues.append(
                    {"row": row_no, "record_id": record_id, "severity": "error", "field": col, "message": "不可空白"}
                )
        if pd.isna(parsed_dates.loc[index]):
            issues.append(
                {"row": row_no, "record_id": record_id, "severity": "error", "field": "date", "message": "日期格式無效"}
            )
        if pd.isna(quantities.loc[index]) or quantities.loc[index] <= 0:
            issues.append(
                {
                    "row": row_no,
                    "record_id": record_id,
                    "severity": "error",
                    "field": "quantity",
                    "message": "必須是大於 0 的數字",
                }
            )
        expected = rule_map.get(row["activity_type"])
        if expected is None:
            issues.append(
                {
                    "row": row_no,
                    "record_id": record_id,
                    "severity": "error",
                    "field": "activity_type",
                    "message": "不支援的活動類型",
                }
            )
        elif row["unit"] != expected:
            issues.append(
                {
                    "row": row_no,
                    "record_id": record_id,
                    "severity": "error",
                    "field": "unit",
                    "message": f"{row['activity_type']} 應使用 {expected}",
                }
            )
    duplicates = data["record_id"].duplicated(keep=False)
    for index in data.index[duplicates]:
        issues.append(
            {
                "row": index + 2,
                "record_id": data.at[index, "record_id"],
                "severity": "error",
                "field": "record_id",
                "message": "record_id 不可重複",
            }
        )
    data["date"] = parsed_dates
    data["quantity"] = quantities
    return data, pd.DataFrame(issues, columns=["row", "record_id", "severity", "field", "message"])
