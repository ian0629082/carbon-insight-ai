from __future__ import annotations

import pandas as pd


def quality_metrics(records: pd.DataFrame, issues: pd.DataFrame) -> dict:
    total = len(records)
    error_rows = issues["row"].dropna().nunique() if not issues.empty else 0
    return {
        "total_records": total,
        "valid_records": max(total - error_rows, 0),
        "error_records": error_rows,
        "quality_rate": (max(total - error_rows, 0) / total * 100) if total else 0,
    }
