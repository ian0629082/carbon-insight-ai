from __future__ import annotations

import pandas as pd
import streamlit as st

from .calculator import calculate_emissions
from .deidentification import classify_columns, deidentify_records, scan_text_risks
from .validator import validate_records


def _csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8-sig")


def _comparison(original: pd.DataFrame, deidentified: pd.DataFrame, factors: pd.DataFrame, rules: pd.DataFrame) -> dict[str, object]:
    original_results, original_unmatched = calculate_emissions(original, factors, rules)
    deid_results, deid_unmatched = calculate_emissions(deidentified, factors, rules)
    original_total = float(original_results["emissions_tco2e"].sum(min_count=1) or 0)
    deid_total = float(deid_results["emissions_tco2e"].sum(min_count=1) or 0)
    difference = deid_total - original_total
    return {
        "original_total": original_total,
        "deidentified_total": deid_total,
        "difference": difference,
        "consistent": abs(difference) < 1e-10 and len(original_unmatched) == len(deid_unmatched),
        "original_unmatched": len(original_unmatched),
        "deidentified_unmatched": len(deid_unmatched),
    }


def render_deidentification_page(reference_factors: pd.DataFrame, rules: pd.DataFrame) -> None:
    st.title("去識別 CSV 匯出")
    st.caption("原始 CSV 僅在此裝置的記憶體中處理；此頁不會讀取或寫入 SQLite。")
    st.info("此功能僅適用於企業在自己的電腦本機執行。若日後部署到雲端，原始 CSV 仍會先傳送至伺服器，不能宣稱雲端版本不接觸原始資料。")
    uploaded = st.file_uploader("上傳原始活動資料 CSV", type="csv", key="deidentification_upload")
    if uploaded is None:
        st.stop()
    try:
        raw = pd.read_csv(uploaded)
    except Exception as exc:
        st.error(f"無法讀取 CSV：{exc}")
        st.stop()

    classified = classify_columns(raw)
    st.subheader("自由文字欄位")
    selected = st.multiselect(
        "預設不保留；若內容已確認不含個人或企業敏感資訊，可自行選擇保留：",
        classified["free_text"],
        default=[],
    )
    risks = scan_text_risks(raw, selected)
    if risks:
        st.warning("下列已選欄位含有疑似 Email 或電話格式的內容，請取消保留或先自行清理：" + "、".join(f"{name}（{count} 筆）" for name, count in risks.items()))

    clean, issues = validate_records(raw, rules)
    if not issues.empty:
        st.error("CSV 含有無法計算的資料，請先修正後再匯出；去識別後才能驗證碳排結果一致。")
        st.dataframe(issues, use_container_width=True, hide_index=True)
        st.stop()

    deidentified, report = deidentify_records(clean, selected)
    comparison = _comparison(clean, deidentified, reference_factors, rules)

    st.subheader("處理報告")
    left, right = st.columns(2)
    left.metric("原始筆數", len(clean))
    right.metric("匯出筆數", len(deidentified))
    st.write("已移除欄位：", "、".join(report["removed_columns"]) or "無")
    st.write("保留欄位：", "、".join(report["retained_columns"]) or "無")
    st.dataframe(pd.DataFrame([{"欄位": key, "處理方式": value} for key, value in report["transformed_columns"].items()]), use_container_width=True, hide_index=True)
    if report["user_retained_free_text"]:
        st.warning("由使用者確認後保留的自由文字欄位：" + "、".join(report["user_retained_free_text"]))

    st.subheader("碳排結果一致性")
    a, b, c = st.columns(3)
    a.metric("原始資料", f"{comparison['original_total']:.6f} tCO2e")
    b.metric("去識別資料", f"{comparison['deidentified_total']:.6f} tCO2e")
    c.metric("差異", f"{comparison['difference']:.12f} tCO2e")
    if comparison["consistent"]:
        st.success("碳排計算結果一致。")
    else:
        st.warning("碳排結果未能完全一致，請確認未匹配的排放係數與原始資料格式。")
    st.caption(f"未匹配排放係數：原始 {comparison['original_unmatched']} 筆；去識別後 {comparison['deidentified_unmatched']} 筆。")
    st.download_button("下載去識別 CSV", _csv_bytes(deidentified), "deidentified_activity_data.csv", "text/csv", type="primary")
    st.download_button("下載處理報告", _csv_bytes(pd.DataFrame([{
        "removed_columns": ", ".join(report["removed_columns"]),
        "retained_columns": ", ".join(report["retained_columns"]),
        "user_retained_free_text": ", ".join(report["user_retained_free_text"]),
        "original_tco2e": comparison["original_total"],
        "deidentified_tco2e": comparison["deidentified_total"],
        "difference_tco2e": comparison["difference"],
        "consistent": comparison["consistent"],
    }])), "deidentification_report.csv", "text/csv")
    st.dataframe(deidentified, use_container_width=True, hide_index=True)
