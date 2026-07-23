# Carbon Insight AI

以 Streamlit 建置的碳排管理本機工具，支援活動資料驗證、Scope 1／Scope 2 初步計算、排放趨勢分析、報表匯出與去識別 CSV 準備。
🚀 **Live Demo** : https://carbon-insight-ai.streamlit.app/

> **Demo 僅供展示，請勿上傳真實敏感企業資料。**

> 本專案的排放係數與計算結果僅供展示、學習與初步分析，不代表正式盤查、查驗或申報結果。正式用途請依適用年度與主管機關公告的係數、組織邊界及盤查規範辦理。

## 功能

- 上傳活動資料 CSV，檢查必填欄位、日期、數量、單位、活動類型與重複 `record_id`。
- 使用年度排放係數計算 Scope 1／Scope 2 排放量。
- 顯示 KPI、每月趨勢、活動類型占比、年度比較與異常偵測。
- 於本機 SQLite 保存一般碳排管理資料、排放係數與減量目標。
- 匯出計算結果 CSV 與 HTML 報告。
- 去識別匯出：將可識別活動資料轉換為可對外測試或作品驗證的 CSV。

## 快速開始（本機）

需要 Python 3.10 以上版本。

```powershell
git clone <YOUR_GITHUB_REPOSITORY_URL>
cd AI碳排管理系統
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

瀏覽器開啟後即可使用。若不使用 OpenAI API，保留 `.env` 中的 `AI_MODE=demo` 即可。

## CSV 格式

一般碳排管理頁面需要下列欄位：

```csv
record_id,date,company,site,department,activity_type,quantity,unit
```

- `date`：可解析的日期，例如 `2025-01-05`
- `quantity`：大於 0 的數值
- `activity_type`：必須存在於 `data/activity_rules.csv`
- `unit`：必須符合該活動類型的預設單位

可使用下列測試檔案：

- `data/sample_valid.csv`：基本有效資料。
- `data/sample_with_errors.csv`：基本錯誤資料。
- `data/manual_test_with_errors.csv`：含重複 ID、無效日期、錯誤單位、未知類型與負數數量。
- `data/manual_test_deidentification.csv`：包含姓名、Email、電話、地址、帳單與自由文字，供去識別流程測試。

## 去識別 CSV 匯出

從側欄選擇「去識別匯出」並上傳原始活動 CSV。此頁會：

- 自動移除姓名、電話、Email、地址等明顯敏感欄位。
- 將公司、據點、部門分別改為 `ORG-001`、`SITE-001`、`DEPT-001` 類型代碼。
- 將 `record_id` 改為新的 `REC-000001` 流水號。
- 將日期固定泛化為 `YYYY-MM`。
- 將帳單或發票欄位以「每次匯出新產生的隨機 salt」做 SHA-256 雜湊；salt 不保存、不匯出，僅能在同一份匯出資料內查重。
- 預設移除自由文字欄位；使用者可逐欄選擇保留，系統會提示疑似 Email 或電話內容。
- 產出 `deidentified_activity_data.csv` 與 `deidentification_report.csv`，並比較原始與去識別資料的碳排總量。

### 資料保護限制

「原始 CSV 僅在記憶體處理、不寫入 SQLite」只適用於使用者在自己的電腦本機執行本專案。

若部署到 Streamlit Community Cloud 或其他雲端平台，CSV 會先傳送至雲端伺服器處理；不可宣稱雲端版本不接觸原始資料。請勿將真實敏感企業資料上傳至公開展示站，建議僅使用去識別後或示範資料。

另外，對外匯出的去識別 CSV 不保留公司／據點／部門及原始 `record_id` 的對照。若企業需要後續回查，請在內部流程中另行安全保存對照資訊，且絕不可與對外 CSV 一同分享。

## 部署到 GitHub 與 Streamlit Community Cloud

### 1. 推送到 GitHub

提交前請確認 `.gitignore` 已排除：

- `.env` 與 `.streamlit/secrets.toml`
- `data/carbon_insight.db`
- `.venv/`、快取與 IDE 設定

請不要提交 OpenAI API Key、真實企業 CSV、或任何私有去識別對照表。

```powershell
git init
git add .
git commit -m "Deploy Carbon Insight AI"
git branch -M main
git remote add origin <YOUR_GITHUB_REPOSITORY_URL>
git push -u origin main
```

### 2. 建立 Streamlit Community Cloud App

1. 登入 [Streamlit Community Cloud](https://share.streamlit.io/)。
2. 選擇 **Create app**，再選擇 GitHub repository 與 `main` branch。
3. 將主程式指定為 `app.py`。
4. 平台會依根目錄的 `requirements.txt` 安裝 Python 套件。
5. 按下部署；後續推送至選定 branch 時可重新部署。

### 3. 設定機密值（可選）

預設的 `AI_MODE=demo` 不需要 API Key。若要啟用 OpenAI 摘要，在 Streamlit Cloud 的 App settings / Secrets 新增：

```toml
AI_MODE = "openai"
OPENAI_API_KEY = "your_api_key"
OPENAI_MODEL = "gpt-4.1-mini"
```

切勿將這些值寫入 `.env.example`、程式碼或 GitHub commit。

### 雲端部署注意事項

- Streamlit Community Cloud 的本機檔案系統不應視為永久資料庫；本專案的 SQLite 僅適合展示或暫時資料。正式持久化需求應改用受管理的資料庫與適當備份機制。
- 目前應用程式沒有登入、角色權限或多租戶隔離。公開部署時請使用示範資料，並避免作為正式企業內部系統。
- 公開網站中的去識別頁面仍會在雲端接收原始 CSV；若需「原始資料不離開企業電腦」，請只在本機執行。

## 測試

```powershell
python -m pytest -q -p no:cacheprovider
```

目前測試涵蓋資料驗證、排放計算、係數重複防護、SQLite 基本操作、趨勢分析、去識別、隨機 salt 雜湊及去識別後的計算一致性。

## 專案結構

```text
app.py                     # Streamlit 入口
data/                      # 範例資料、活動規則與排放係數
src/
  validator.py             # CSV 驗證
  calculator.py            # 排放計算
  analytics.py             # 分析與目標追蹤
  database.py              # 本機 SQLite
  deidentification.py      # 去識別核心
  deid_ui.py               # 去識別頁面
tests/                     # 自動測試
```
