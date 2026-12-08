from __future__ import annotations

import pandas as pd


def build_kpis(results: pd.DataFrame) -> dict:
    total = results["emissions_tco2e"].sum()
    grouped = (
        results.groupby("activity_type", as_index=False)["emissions_tco2e"]
        .sum()
        .sort_values("emissions_tco2e", ascending=False)
    )
    largest = grouped.iloc[0] if not grouped.empty else None
    return {
        "total": total,
        "scope1": results.loc[results.scope == "Scope 1", "emissions_tco2e"].sum(),
        "scope2": results.loc[results.scope == "Scope 2", "emissions_tco2e"].sum(),
        "largest_source": largest["activity_type"] if largest is not None else "—",
        "largest_share": (largest["emissions_tco2e"] / total * 100) if largest is not None and total else 0,
    }


def make_demo_summary(kpis: dict, results: pd.DataFrame) -> str:
    monthly = results.groupby("month")["emissions_tco2e"].sum().sort_index()
    trend = "資料期間不足，尚無月比趨勢。"
    if len(monthly) >= 2:
        change = (monthly.iloc[-1] / monthly.iloc[-2] - 1) * 100 if monthly.iloc[-2] else 0
        trend = f"最近月份較前一月{'增加' if change >= 0 else '減少'} {abs(change):.1f}%。"
    return (
        f"本次資料共計 {kpis['total']:.2f} tCO2e；"
        f"最大排放來源為「{kpis['largest_source']}」，占 {kpis['largest_share']:.1f}%。"
        f"{trend} 建議優先檢視最大來源的用量、設備效率與節能措施。"
    )


def yearly_comparison(results: pd.DataFrame) -> pd.DataFrame:
    data = results.copy()
    data["year"] = pd.to_datetime(data["date"]).dt.year
    grouped = data.groupby("year", as_index=False)["emissions_tco2e"].sum().sort_values("year")
    grouped["change_tco2e"] = grouped["emissions_tco2e"].diff()
    grouped["change_percent"] = grouped["emissions_tco2e"].pct_change() * 100
    return grouped


def detect_monthly_anomalies(results: pd.DataFrame, threshold: float = 2.0) -> pd.DataFrame:
    """Flag monthly totals whose z-score is at least ``threshold``."""
    monthly = results.groupby("month", as_index=False)["emissions_tco2e"].sum().sort_values("month")
    if len(monthly) < 3:
        return monthly.assign(z_score=float("nan"), is_anomaly=False, reason="資料月份不足，無法判定異常")
    std = monthly["emissions_tco2e"].std(ddof=0)
    if not std:
        return monthly.assign(z_score=0.0, is_anomaly=False, reason="每月排放量相同，無異常值")
    mean = monthly["emissions_tco2e"].mean()
    monthly["z_score"] = (monthly["emissions_tco2e"] - mean) / std
    monthly["is_anomaly"] = monthly["z_score"].abs() >= threshold
    monthly["reason"] = monthly["is_anomaly"].map({True: "排放量顯著高於或低於其他月份", False: "正常範圍"})
    return monthly


def target_progress(results: pd.DataFrame, target: pd.Series) -> dict[str, float | bool]:
    data = results.copy()
    data["year"] = pd.to_datetime(data["date"]).dt.year
    baseline = data.loc[data["year"] == int(target["baseline_year"]), "emissions_tco2e"].sum()
    current = data.loc[data["year"] == int(target["target_year"]), "emissions_tco2e"].sum()
    desired = baseline * (1 - float(target["reduction_percent"]) / 100)
    return {
        "baseline_tco2e": baseline,
        "current_tco2e": current,
        "target_tco2e": desired,
        "achieved": current <= desired if baseline else False,
    }
