# AI 碳排管理系統：三版開發規劃

## 專案定位

專案名稱暫定：

```text
Carbon Insight AI：中小企業碳排資料分析與 AI 決策輔助系統
```

核心原則：

```text
碳排計算由程式負責
AI 只負責解釋、摘要、建議
排放係數不可寫死在程式中
資料來源與限制必須清楚標示
```

本專案建議分成三個版本逐步完成：

```text
MVP：基本可展示版本，可放入履歷
第二版：進階分析版本，接近企業內部系統
第三版：作品亮點版本，展示 AI、RAG、Agent 與雲端部署能力
```

---

## 第一版：MVP 基本可展示版本

### 目標

完成一個可以展示、可以放入履歷的 Streamlit 系統。

MVP 不追求完整企業級功能，而是先證明系統具備：

- CSV 上傳
- 資料檢查
- Scope 1、Scope 2 計算
- 月度統計
- 資料品質摘要
- 基本儀表板
- AI 產生分析摘要

### 使用流程

```text
使用者上傳 CSV
→ 系統檢查資料格式
→ 單位標準化
→ 自動分類 Scope 1 / Scope 2
→ 配對排放係數
→ 計算碳排
→ 顯示月度統計與儀表板
→ OpenAI API 產生分析摘要
```

### 功能範圍

- CSV 上傳
- CSV 範本下載
- 資料欄位檢查
- 日期格式檢查
- 數值檢查
- 單位檢查
- 活動類型檢查
- Scope 1 / Scope 2 自動分類
- 基本排放係數表
- 單位標準化
- 碳排計算
- 資料品質摘要
- 月度統計
- Scope 占比
- 活動類型排名
- 基本儀表板
- 計算明細表
- OpenAI API 產生管理摘要

### MVP CSV 欄位

```csv
record_id,date,company,site,department,activity_type,quantity,unit
```

### MVP 資料設計

```text
data/
  sample_valid.csv
  sample_with_errors.csv
  emission_factors.csv
  activity_rules.csv
```

建議準備兩種測試資料：

- `sample_valid.csv`：完整正確資料，用來展示正常流程
- `sample_with_errors.csv`：包含錯誤資料，用來展示資料檢查能力

錯誤資料可刻意包含：

- 柴油單位填成 `kg`
- 數量是負數
- 日期格式錯誤
- `record_id` 重複
- 活動類型填成未知項目
- 缺少部門或據點

### 資料品質摘要

MVP 建議加入資料品質摘要區塊，讓使用者能快速理解這次上傳資料是否可靠。

建議呈現內容：

```text
總筆數：120
成功筆數：116
錯誤筆數：4
警示筆數：2
可計算率：96.7%
```

資料品質摘要可包含：

- 總資料筆數
- 通過驗證筆數
- 錯誤資料筆數
- 警示資料筆數
- 可計算率
- 錯誤類型統計
- 是否可進入碳排計算流程

這個功能可以強化 MVP 的專業感，因為企業碳盤查常見問題不是沒有圖表，而是原始資料品質不足。

### MVP 技術架構

```text
Streamlit：前端與互動介面
Pandas：資料處理
Plotly：圖表
CSV：第一版資料來源
OpenAI API：AI 分析摘要
```

### 建議檔案結構

```text
AI碳排管理系統/
  app.py
  requirements.txt
  README.md
  .env.example

  data/
    sample_valid.csv
    sample_with_errors.csv
    emission_factors.csv
    activity_rules.csv

  src/
    validator.py
    units.py
    calculator.py
    analytics.py
    data_quality.py
    ai_summary.py
```

### MVP 頁面流程

```text
1. 首頁 / 專案說明
2. 下載 CSV 範本
3. 上傳 CSV
4. 顯示資料預覽
5. 顯示驗證結果
6. 顯示資料品質摘要
7. 若資料正確，執行碳排計算
8. 顯示 KPI 指標
9. 顯示月度趨勢圖
10. 顯示 Scope 占比圖
11. 顯示活動類型排名
12. 顯示計算明細
13. 產生 AI 摘要
```

### MVP 完成標準

- 可以上傳正確 CSV 並算出結果
- 可以上傳錯誤 CSV 並指出錯誤原因
- 可以顯示總筆數、成功筆數、錯誤筆數、警示筆數與可計算率
- 每筆碳排結果可追溯使用的係數
- 儀表板可以看出排放趨勢
- AI 摘要根據計算結果產生，不自行編造數字

---

## 第二版：進階分析版本

### 目標

把作品從「可展示工具」提升成「接近企業內部系統」。

第二版重點是資料管理、進階分析與使用者情境。

### 第二版實作順序（已調整）

第二版先確保資料可信，再擴充分析與管理能力：

```text
1. 缺少必要欄位時停止計算
2. 找不到係數時列出未配對資料
3. 排放係數鍵值重複時排除，避免重複計算
4. 補足驗證、係數與資料庫測試
5. 導入 SQLite、多公司資料隔離與係數版本管理
6. 加入年度比較、異常偵測、減碳目標與報告匯出
```

目前 AI 摘要以 OpenAI API 為主要模式；Demo 模式保留作為 API 不可用時的備援，不再是系統的主要定位。

### 新增功能

- 多公司
- 多據點
- 排放係數管理
- 異常值偵測
- 年度比較
- 減碳目標
- 報告匯出
- 使用者登入
- 資料庫儲存

### 第二版模擬資料設計

即使沒有真實公司資料，也可以使用多公司模擬資料來驗證系統。

建議設計三種公司情境：

```text
A 公司：製造業，用電量高，Scope 2 明顯
B 公司：物流業，柴油使用高，Scope 1 明顯
C 公司：辦公服務業，排放量較低，主要是外購電力
```

範例資料設定：

```text
公司：示範製造股份有限公司、綠運物流股份有限公司、城市辦公服務有限公司
據點：台中工廠、台北辦公室、高雄倉儲
部門：生產部、物流部、行政部、研發部
期間：2024-01 到 2025-12
```

### 第二版技術架構

```text
Streamlit：系統介面
Pandas：資料處理
SQLite：本機資料庫
Plotly：互動圖表
OpenAI API：分析摘要、異常說明、減碳建議
```

### 第二版資料庫設計

可先使用 SQLite，資料表建議包含：

```text
companies
sites
departments
activity_records
emission_factors
calculation_results
users
reduction_targets
import_logs
```

### 第二版頁面

```text
1. 登入頁
2. 公司與據點選擇
3. CSV 匯入
4. 排放係數管理
5. 儀表板
6. 年度比較
7. 異常值分析
8. 減碳目標追蹤
9. 計算明細
10. 報告匯出
```

### 第二版重點能力

- 使用者可以選擇不同公司
- 不同公司有不同排放資料
- 可以比較不同年度
- 可以設定年度減碳目標
- 系統可以標記異常月份或異常活動
- 可以匯出 CSV 或簡易報告
- 可以管理排放係數版本

### 第二版完成標準

- 多公司資料切換正常
- 每家公司資料彼此獨立
- 年度比較圖表正確
- 異常值偵測可指出原因
- 減碳目標能顯示達成率
- 報告可以匯出
- 登入後只能看到對應資料

---

## 第三版：作品亮點版本

### 目標

展示 AI、RAG、Agent、雲端部署與產品化能力。

第三版不是單純增加功能，而是讓專案看起來更接近正式產品架構。

### 建議功能

- RAG 碳管理知識庫
- 自然語言查詢資料
- AI Agent 產生改善建議
- OpenAI API 進階分析
- AWS 部署
- S3 檔案儲存
- RDS PostgreSQL
- Secrets Manager
- CloudWatch Logs
- 權限管理
- 操作紀錄

### Ollama 定位

Ollama 本機模型建議定位為可選擴充，不作為必要功能。

如果要保留，可以設計成 AI Provider 可切換：

```text
AI_PROVIDER=openai
AI_PROVIDER=ollama
AI_PROVIDER=demo
```

如果主要使用 OpenAI API，第三版可以先不用 Ollama，避免本機效能成為展示風險。

### 第三版 AI 架構

```text
使用者提問
→ 判斷問題類型
→ 若是資料查詢，讀取計算結果資料庫
→ 若是碳管理知識，查詢 RAG 知識庫
→ 整理上下文
→ 呼叫 OpenAI API
→ 回傳有依據的回答
```

### 自然語言查詢範例

```text
今年哪個月份排放最高？
Scope 1 主要來源是什麼？
台中工廠今年排放比去年增加多少？
哪個部門最需要優先減碳？
請幫我產生管理層摘要。
```

### RAG 知識庫內容

RAG 知識庫可先放入以下內容：

- 碳盤查基本概念
- Scope 1 / Scope 2 / Scope 3 說明
- 排放係數使用注意事項
- 減碳策略範例
- 系統使用說明
- 資料限制聲明

### 第三版 AWS 架構

```text
Streamlit App / FastAPI App
→ AWS App Runner 或 EC2
→ Amazon RDS PostgreSQL
→ Amazon S3 儲存上傳 CSV 與報告
→ AWS Secrets Manager 儲存 OpenAI API Key
→ CloudWatch 記錄系統 log
```

### AWS 導入順序

建議不要在 MVP 階段導入 AWS。

較合理順序：

```text
MVP：本機或 Streamlit Community Cloud 展示
第二版：功能完整化，可先維持 Streamlit Cloud 或本機
第三版：加入 AWS，作為雲端部署與產品化能力亮點
```

AWS 優先順序：

```text
1. S3：儲存上傳檔案與報告
2. RDS PostgreSQL：正式資料庫
3. App Runner：部署 Streamlit 或 FastAPI
4. CloudWatch：紀錄系統 log
5. Secrets Manager：管理 OpenAI API Key
```

### 第三版完成標準

- 系統可部署在 AWS
- 上傳檔案可存到 S3
- 正式資料可存到 RDS
- API Key 不寫死在程式中
- 使用者操作有紀錄
- AI 可以根據資料回答自然語言問題
- AI 回答有資料依據，不亂編數字

---

## OpenAI API 使用原則

本專案可以使用 OpenAI API 產生 AI 摘要與建議，但必須遵守以下原則：

```text
碳排數值：由 Python 程式計算
AI 摘要：由 OpenAI API 根據計算結果說明
```

AI 不應負責：

- 自行決定排放係數
- 自行修改碳排計算結果
- 自行新增活動數據
- 自行下正式法規結論

AI 可以負責：

- 摘要主要排放來源
- 說明月份增減
- 解釋異常項目
- 產生管理者摘要
- 提供一般性減碳建議

---

## Demo 模式定位

Demo 模式不是只能本機展示，也不是不能上線。

Demo 模式的意思是：

```text
系統的 AI 回答先使用預先準備好的範例結果，
或用規則根據計算結果產生摘要，
不即時呼叫真正的 LLM。
```

可用情境：

- 本機展示
- Streamlit Cloud 上線展示
- API Key 尚未設定時的備援模式
- OpenAI API 額度不足時的展示模式

建議設計：

```text
AI_MODE=demo
AI_MODE=openai
```

Demo 模式產生的數字仍然應來自系統計算結果，不應使用假數字。

---

## 建議實作順序

```text
第 1 階段：建立 MVP 專案骨架
第 2 階段：建立測試 CSV 與排放係數表
第 3 階段：完成資料驗證
第 4 階段：完成碳排計算
第 5 階段：完成 Streamlit 儀表板
第 6 階段：接 OpenAI API 產生摘要
第 7 階段：整理 README，先形成履歷版
第 8 階段：擴充第二版功能
第 9 階段：加入 RAG / 自然語言查詢
第 10 階段：AWS 部署
```

---

## 目前建議先開工的範圍

下一步先不要一次做三版，建議先完成 MVP 基礎檔案：

```text
app.py
requirements.txt
data/sample_valid.csv
data/sample_with_errors.csv
data/emission_factors.csv
data/activity_rules.csv
src/validator.py
src/units.py
src/calculator.py
src/analytics.py
src/data_quality.py
src/ai_summary.py
```

MVP 先完成後，第二版與第三版才能自然延伸。
