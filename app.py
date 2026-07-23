from __future__ import annotations

from pathlib import Path
import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

from src.ai_summary import generate_summary
from src.analytics import build_kpis, detect_monthly_anomalies, target_progress, yearly_comparison
from src.calculator import calculate_emissions, validate_emission_factors
from src.data_quality import quality_metrics
from src.deid_ui import render_deidentification_page
from src.database import (
    initialize_database, list_companies, load_emission_factors, load_records,
    load_targets, save_records, sync_emission_factors, upsert_emission_factor,
    upsert_target,
)
from src.validator import validate_records

BASE_DIR = Path(__file__).parent
DATA_DIR = BASE_DIR / "data"
DATABASE_PATH = DATA_DIR / "carbon_insight.db"
load_dotenv(BASE_DIR / ".env")
st.set_page_config(page_title="Carbon Insight AI", page_icon="🌱", layout="wide")

@st.cache_data
def load_reference_data():
    return pd.read_csv(DATA_DIR / "emission_factors.csv"), pd.read_csv(DATA_DIR / "activity_rules.csv")

def csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8-sig")

reference_factors, rules = load_reference_data()
st.title("🌱 Carbon Insight AI")
st.caption("中小企業 Scope 1、Scope 2 碳排資料分析與決策輔助｜第二版")
st.warning("展示用系統：係數為示範資料，計算結果不代表正式盤查、查驗或申報結果。請依適用年度與官方公告更新係數。", icon="⚠️")

st.warning("Demo 僅供展示，請勿上傳真實敏感企業資料。", icon="⚠️")

with st.sidebar:
    page = st.radio("功能頁面", ["碳排管理", "去識別匯出"])
    if page == "去識別匯出":
        st.caption("此頁僅在記憶體中處理原始 CSV，不會使用 SQLite。")
    st.divider()
    st.header("資料來源")
    uploaded = st.file_uploader("上傳活動數據 CSV", type="csv")
    sample = st.selectbox("或使用範例資料", ["sample_valid.csv", "sample_with_errors.csv"])
    st.download_button("下載 CSV 欄位範本", data="record_id,date,company,site,department,activity_type,quantity,unit\n", file_name="carbon_activity_template.csv", mime="text/csv")
    st.divider()
    st.caption("支援活動：外購電力、汽油、柴油、天然氣")
    st.caption("資料規格：record_id, date, company, site, department, activity_type, quantity, unit")

if page == "去識別匯出":
    render_deidentification_page(reference_factors, rules)
    st.stop()

initialize_database(DATABASE_PATH)
if load_emission_factors(DATABASE_PATH).empty:
    sync_emission_factors(DATABASE_PATH, reference_factors)
factors = load_emission_factors(DATABASE_PATH)
usable_factors, factor_issues = validate_emission_factors(factors)

try:
    records = pd.read_csv(uploaded) if uploaded else pd.read_csv(DATA_DIR / sample)
except Exception as exc:
    st.error(f"無法讀取 CSV：{exc}")
    st.stop()

clean, issues = validate_records(records, rules)
quality = quality_metrics(records, issues)
tab_overview, tab_quality, tab_results, tab_factors, tab_database, tab_analysis, tab_report = st.tabs(
    ["總覽", "資料品質", "計算明細", "係數管理", "資料庫", "進階分析", "報告匯出"]
)

with tab_quality:
    cols = st.columns(4)
    cols[0].metric("總筆數", quality["total_records"])
    cols[1].metric("可計算筆數", quality["valid_records"])
    cols[2].metric("錯誤筆數", quality["error_records"])
    cols[3].metric("資料品質", f"{quality['quality_rate']:.1f}%")
    if issues.empty:
        st.success("資料檢核通過，可以進行排放計算。")
    else:
        st.error("請先修正下列錯誤；系統只會計算無錯誤的資料列。")
        st.dataframe(issues, use_container_width=True, hide_index=True)
        st.download_button("下載錯誤清單", csv_bytes(issues), "validation_errors.csv", "text/csv")

    if not factor_issues.empty:
        st.error("排放係數設定有錯誤，受影響的活動資料不會納入計算。")
        st.dataframe(factor_issues, use_container_width=True, hide_index=True)

# A missing input column is a file-level error: do not attempt downstream calculation.
if not issues.empty and issues["row"].isna().any():
    st.error("上傳檔案欄位不完整，請下載範本補齊後再上傳。")
    st.stop()

invalid_rows = set(issues["row"].dropna().astype(int) - 2) if not issues.empty else set()
valid_records = clean.loc[~clean.index.isin(invalid_rows)].copy()
results, unmatched = calculate_emissions(valid_records, usable_factors, rules) if not valid_records.empty else (pd.DataFrame(), pd.DataFrame())

if not unmatched.empty:
    st.error("部分資料找不到適用排放係數，已排除計算。請確認年度、活動類型與單位。")
    unmatched_columns = ["record_id", "date", "company", "site", "department", "activity_type", "quantity", "unit", "year"]
    unmatched_display = unmatched[[column for column in unmatched_columns if column in unmatched]].copy()
    st.dataframe(unmatched_display, use_container_width=True, hide_index=True)
    st.download_button("下載未配對係數資料", csv_bytes(unmatched_display), "unmatched_emission_factors.csv", "text/csv")
    results = results.dropna(subset=["factor_id"])

with tab_database:
    st.subheader("多公司資料庫")
    if valid_records.empty:
        st.info("沒有可儲存的有效資料。請先修正資料品質錯誤。")
    else:
        if st.button("將本次有效資料儲存至 SQLite", type="primary"):
            outcome = save_records(DATABASE_PATH, valid_records, uploaded.name if uploaded else sample)
            st.success(f"已儲存 {outcome['imported']} 筆；略過既有 record_id {outcome['rejected']} 筆。")

    companies = list_companies(DATABASE_PATH)
    if companies.empty:
        st.caption("尚未有已儲存的公司資料。")
        stored_records = pd.DataFrame()
    else:
        company_names = dict(zip(companies["name"], companies["company_id"]))
        selected_company = st.selectbox("選擇公司", list(company_names), key="database_company")
        stored_records = load_records(DATABASE_PATH, int(company_names[selected_company]))
        st.caption(f"已儲存 {len(stored_records)} 筆活動資料")
        st.dataframe(stored_records, use_container_width=True, hide_index=True)

with tab_overview:
    if results.empty:
        st.info("尚無可計算資料。請到「資料品質」修正錯誤或載入有效範例。")
    else:
        kpis = build_kpis(results)
        a, b, c, d = st.columns(4)
        a.metric("總排放量", f"{kpis['total']:.2f} tCO2e")
        b.metric("Scope 1", f"{kpis['scope1']:.2f} tCO2e")
        c.metric("Scope 2", f"{kpis['scope2']:.2f} tCO2e")
        d.metric("最大來源", kpis["largest_source"], f"{kpis['largest_share']:.1f}%")
        by_month = results.groupby("month", as_index=False)["emissions_tco2e"].sum()
        by_activity = results.groupby(["activity_type", "scope"], as_index=False)["emissions_tco2e"].sum()
        left, right = st.columns(2)
        left.plotly_chart(px.line(by_month, x="month", y="emissions_tco2e", markers=True, title="每月排放趨勢"), use_container_width=True)
        right.plotly_chart(px.pie(by_activity, values="emissions_tco2e", names="activity_type", title="依活動類型的排放占比"), use_container_width=True)
        st.subheader("AI 摘要與建議")
        summary, provider = generate_summary(kpis, results)
        st.caption(f"摘要模式：{provider}（AI 僅解釋計算結果，不執行計算）")
        st.write(summary)

with tab_results:
    if not results.empty:
        columns = ["record_id", "date", "company", "site", "department", "activity_type", "quantity", "unit", "scope", "factor_id", "factor_value", "factor_unit", "valid_year", "source", "version", "emissions_kgco2e", "emissions_tco2e"]
        display = results[[col for col in columns if col in results]].copy()
        st.dataframe(display, use_container_width=True, hide_index=True)
        st.download_button("下載計算結果 CSV", csv_bytes(display), "calculation_results.csv", "text/csv")
    else:
        st.info("沒有可顯示的計算結果。")

with tab_factors:
    st.subheader("排放係數版本管理")
    with st.form("factor_form", clear_on_submit=True):
        left, right = st.columns(2)
        factor_id = left.text_input("係數 ID")
        activity_type = left.selectbox("活動類型", rules["activity_type"].tolist())
        unit = left.text_input("單位", value=rules.set_index("activity_type").loc[activity_type, "default_unit"])
        factor_value = right.number_input("係數值（kgCO2e／單位）", min_value=0.000001, format="%.6f")
        valid_year = right.number_input("適用年度", min_value=1900, max_value=2200, value=2025, step=1)
        source = right.text_input("資料來源")
        version = right.text_input("版本")
        if st.form_submit_button("新增或更新係數"):
            if not factor_id or not source or not version:
                st.error("係數 ID、資料來源與版本不可空白。")
            else:
                upsert_emission_factor(DATABASE_PATH, {"factor_id": factor_id, "activity_type": activity_type, "unit": unit, "factor_value": factor_value, "factor_unit": f"kgCO2e/{unit}", "valid_year": int(valid_year), "source": source, "version": version})
                st.success("係數已儲存；重新整理頁面後會套用到計算。")
    st.subheader("目前載入的排放係數")
    st.dataframe(factors, use_container_width=True, hide_index=True)
    if not factor_issues.empty:
        st.caption("有錯誤或重複的係數列已自動排除，避免重複計算。")
    st.subheader("計算與使用限制")
    st.markdown("- 僅涵蓋 Scope 1 與 Scope 2 的四種活動。\n- 每筆結果會保留係數 ID、年度、來源與版本以供追溯。\n- 請由具資格人員依最新官方公告、組織邊界與盤查方法學確認後使用。")

with tab_analysis:
    st.subheader("年度比較、異常值與減碳目標")
    if companies.empty:
        st.info("請先在「資料庫」儲存至少一筆有效資料。")
    else:
        analysis_company = st.selectbox("分析公司", list(company_names), key="analysis_company")
        analysis_company_id = int(company_names[analysis_company])
        analysis_records = load_records(DATABASE_PATH, analysis_company_id)
        analysis_results, analysis_unmatched = calculate_emissions(analysis_records, usable_factors, rules) if not analysis_records.empty else (pd.DataFrame(), pd.DataFrame())
        analysis_results = analysis_results.dropna(subset=["factor_id"])
        if analysis_results.empty:
            st.warning("此公司尚無可配對係數的資料。")
        else:
            annual = yearly_comparison(analysis_results)
            st.dataframe(annual, use_container_width=True, hide_index=True)
            st.plotly_chart(px.bar(annual, x="year", y="emissions_tco2e", title="年度排放比較"), use_container_width=True)
            anomalies = detect_monthly_anomalies(analysis_results)
            st.subheader("月度異常偵測（z-score）")
            st.dataframe(anomalies, use_container_width=True, hide_index=True)
            with st.form("target_form"):
                years = sorted(pd.to_datetime(analysis_results["date"]).dt.year.unique().tolist())
                baseline_year = st.selectbox("基準年度", years)
                target_year = st.number_input("目標年度", min_value=min(years), max_value=2200, value=max(years), step=1)
                reduction_percent = st.number_input("減碳目標（%）", min_value=0.1, max_value=100.0, value=5.0, step=0.1)
                if st.form_submit_button("儲存減碳目標"):
                    upsert_target(DATABASE_PATH, analysis_company_id, int(target_year), int(baseline_year), float(reduction_percent))
                    st.success("減碳目標已儲存。")
            targets = load_targets(DATABASE_PATH, analysis_company_id)
            if not targets.empty:
                st.subheader("目標達成狀態")
                target_rows = []
                for _, target in targets.iterrows():
                    progress = target_progress(analysis_results, target)
                    target_rows.append({**target.to_dict(), **progress})
                st.dataframe(pd.DataFrame(target_rows), use_container_width=True, hide_index=True)

with tab_report:
    st.subheader("管理報告匯出")
    if results.empty:
        st.info("目前沒有可匯出的計算結果。")
    else:
        kpis = build_kpis(results)
        report = f"""<!doctype html><html lang='zh-Hant'><meta charset='utf-8'><title>Carbon Insight AI 報告</title>
        <body><h1>Carbon Insight AI 管理報告</h1><p>總排放量：{kpis['total']:.2f} tCO2e</p>
        <p>Scope 1：{kpis['scope1']:.2f} tCO2e｜Scope 2：{kpis['scope2']:.2f} tCO2e</p>
        <p>最大來源：{kpis['largest_source']}（{kpis['largest_share']:.1f}%）</p>
        <h2>計算明細</h2>{display.to_html(index=False)}</body></html>"""
        st.download_button("下載 HTML 管理報告", report.encode("utf-8"), "carbon_management_report.html", "text/html")
