# Carbon Insight：AI 碳排盤查系統（單據抽取＋法規 RAG）

把企業的電費單、加油發票與用量表，轉成**每個數字都能追溯來源**的溫室氣體排放量（Scope 1／Scope 2）。LLM 從帳單抽取用量、經人工確認後才寫入；法規問答以 RAG 檢索環境部指引與 GHG Protocol，回答附頁碼與原文，每則引文都逐字核對確實出自文件，文件沒寫的就回答查無依據。

**線上展示**：<https://carbon-insight-phi.vercel.app>　｜　**API 文件**：<https://carbon-insight-api.onrender.com/docs>

> 後端使用 Render 免費方案，閒置後第一次開啟需要約 1 分鐘喚醒。
> 排放係數依環境部與經濟部公告值換算（見 `data/factor_inputs.json`），但計算結果仍不代表正式盤查、查驗或申報結果；請勿上傳真實企業資料。

| 單據抽取：左邊原始單據，右邊抽取結果與單據原文依據 | 法規問答：回答附出處頁碼，原文經逐字核對 |
|---|---|
| ![單據審核頁](docs/images/extraction-review.png) | ![法規問答頁](docs/images/qa-answer.png) |

## 解決什麼問題

企業做溫室氣體盤查，難的往往不是乘法，而是乘法前後的三件事：

1. **資料散在單據上。** 用量印在每個月的電費單、瓦斯費帳單、加油發票上，靠人工一張張抄進表格；抄錯一位數，後面每個數字都跟著錯，而且沒人發現。
2. **數字要說得出來源。** 查驗時被問的不是「算出多少」，而是「這個數字怎麼來的」：哪張單據、哪個係數、哪一年的公告。任何一環對不上，就無法通過查證。
3. **規定很難查。** 緊急發電機算固定燃燒還是移動燃燒、電力係數用哪一年的，答案分散在上百頁的指引、公告與問答集裡。

## 解法

| 問題 | 做法 | 關鍵設計 |
|---|---|---|
| 資料散在單據上 | **AI 讀單據，人確認**：上傳 PDF 或手機照片，LLM 讀出用量、期間、金額，每個欄位附信心分數與單據原文 | 模型的自評信心不直接採信；用明細加總、度數相減等規則對帳，對不上的欄位標出來，人工確認後才寫入（[ADR-005](docs/adr/005-structured-extraction-review.md)） |
| 數字要說得出來源 | **先檢查再寫入，全程可追溯**：每筆排放量都能展開成「活動量 × 係數 = 排放量」，並列出係數出處與來源批次 | 係數由公告的 kg/TJ 與熱值以程式換算，不交給 LLM；同一組「活動類型＋單位＋年度」只允許一個係數，由資料庫唯一限制保證 |
| 規定很難查 | **有出處的法規問答**：以環境部指引、公告係數與 GHG Protocol 為知識庫，回答附頁碼與原文 | 後端逐字核對每一則引用，核對不過就刪除；找不到依據就回答「查無依據」，不讓模型補完（[ADR-007](docs/adr/007-rag-citations-not-numbers.md)） |

貫穿三者的原則：**AI 只負責「讀」與「找」，不負責產生數字。** 計算用的數值只來自公告資料與人工確認過的單據，所以 AI 出錯時，錯誤會停在「需要確認」的欄位上，而不是悄悄進入排放量。

## 功能

| 頁面 | 內容 |
|---|---|
| 首頁 | 依訪客手上有的東西（發票或帳單、整理好的用量表、什麼都沒有、法規問題）帶到對應的功能 |
| 單據抽取 | 上傳電費單、瓦斯費帳單、加油發票（PDF 或照片）→ LLM 抽取欄位並附信心分數 → 對照原始單據逐欄確認修正 → 寫入活動資料；附 3 張可直接試用的範例單據 |
| 分類建議 | 抽取結果的審核頁依知識庫建議排放源類別與範疇，附原文引用，並標示與系統目前分類是否一致、是否取決於用途 |
| 法規問答 | 以自然語言詢問盤查規定；回答附出處頁碼與原文，每則引文都逐字核對確實出自文件（回答文字本身不逐句驗證），文件沒寫到的就回答查無依據；範例問題使用預錄回答 |
| 匯入資料 | 上傳 CSV → 檢查並試算 → 寫入資料庫；附可下載的範本與欄位說明，Excel 另存的一般 CSV（Big5）或 CSV UTF-8 都能讀 |
| 排放儀表板 | 依年度、據點篩選；KPI、Scope 占比、每月堆疊圖（可切換表格檢視）、排放來源趨勢線、異常月份（z-score）、年度比較、逐筆計算來源 |
| 匯入紀錄 | 每個批次的原始筆數、匯入筆數、驗證錯誤與重複略過筆數 |
| 排放係數 | 目前使用的係數、適用年度與出處 |
| 去識別匯出 | 移除個資欄位、代碼化組織資訊、日期泛化、帳單號碼加鹽雜湊，並驗證去識別前後排放總量一致 |

## 架構

```mermaid
flowchart LR
    B[瀏覽器] --> W["Next.js（Vercel）<br/>Server Components / Actions"]
    W -- "X-API-Key" --> A["FastAPI（Render，Docker）"]
    A --> DB[("PostgreSQL＋pgvector（Neon）")]
    A -- "單據抽取、問答、embedding" --> O["OpenAI API"]

    subgraph inside ["API 內部"]
        direction TB
        X["單據抽取<br/>背景工作 → 規則檢查與對帳 → 人工確認"]
        R["RAG<br/>改寫查詢 → 向量檢索（RRF 合併）→ 回答 → 逐字核對引用"]
        C["計算<br/>驗證 → 套用公告係數 → 可追溯的排放量"]
    end
    A --- X & R & C
```

- 瀏覽器不直接呼叫 API；由 Next.js 伺服器帶著共用金鑰呼叫，金鑰不會送到前端。
- 前端型別由 API 的 OpenAPI 文件自動產生（`openapi-typescript`），CI 會檢查兩邊是否一致。
- 應用程式只依賴自己定義的 `LLMClient` 介面，測試與 CI 使用假模型，不需金鑰、不花錢（[ADR-006](docs/adr/006-llm-client-demo-cost.md)）。
- 向量檢索直接用 PostgreSQL 的 pgvector，不另外架設向量資料庫（[ADR-003](docs/adr/003-postgresql-pgvector.md)）。

| 層 | 技術 |
|---|---|
| 前端 | Next.js 16（App Router）、TypeScript、Tailwind CSS v4、自製 SVG 圖表 |
| 後端 | FastAPI、Pydantic、SQLAlchemy 2、Alembic、pandas |
| AI | OpenAI Responses API（Structured Outputs、影像輸入）、`text-embedding-3-small` |
| 資料庫 | PostgreSQL 16＋pgvector（HNSW 索引） |
| 基礎設施 | Docker、Docker Compose、GitHub Actions、Vercel、Render、Neon |

### 資料模型

```text
計算與追溯
  Company ─┬─ Site ── Department
           └─ ActivityRecord ──▶ ImportBatch（來源檔案；CSV 與確認後的單據都走這裡）
  EmissionFactor（activity_type + unit + valid_year 唯一）
  ActivityRule（活動類型 → Scope、預設單位）

單據抽取
  SourceDocument（上傳的原檔；7 天後只清除檔案內容）── Extraction（模型、prompt 版本、原始輸出、人工修正；長期保留）──▶ ActivityRecord

知識庫與問答
  KnowledgeDocument ── KnowledgeChunk（頁碼、章節、embedding vector(1536)）
  QALog（每次問答的回答、引用、模型與知識庫版本）
  ClassificationSuggestion（依活動類型快取的分類建議）
```

## 評估結果

兩個 AI 功能都有獨立的評估集與腳本，每次修改 prompt 或檢索方式都重跑，用數字決定是否採用。

### 單據抽取

用 50 張合成帳單（電費、瓦斯、加油單據各兩種版面，含旋轉、模糊、手寫備註、JPEG 雜訊、民國日期、「度」等單位別名）跑完整抽取流程，逐欄和標準答案比對。完整報告：[eval/results/extraction/gpt-6-luna/report.md](eval/results/extraction/gpt-6-luna/report.md)。

| 指標（gpt-6-luna，prompt `bill-extraction/v1`） | 結果 |
|---|---|
| 算排放量需要的欄位全對（活動類型、用量、單位、計費迄日） | **50／50 張** |
| 總金額、計費期間、出帳日 | 50／50 張全對 |
| 全部 11 個欄位的準確率 | 96.7% |
| 讀錯但沒被標成需要確認的欄位 | 13 個，全部是名稱、地址、單據號碼 |
| 費用／延遲 | 每張約 US$0.0009；p50 約 6.4 秒 |

- **數字靠對帳把關，文字欄位目前沒有。** 用量、金額這類數字可以用明細加總、度數相減互相驗證；客戶名稱、地址在單據上只出現一次，沒有東西可以對照。
- **模型會把少見的字「修正」成常見詞**，例如「公用事業」讀成「公用專業」、「三段」讀成「二段」，而且自評信心常在 0.95 以上。所以抽取流程不直接採信模型的信心分數，而是用規則檢查往下修。

### 法規問答

39 題：18 題取自環境部盤查登錄問答集的真實問題（問答集本身不放進知識庫，避免檢索直接找到官方答案），21 題補充題涵蓋英文與跨語言提問；其中 9 題（23%）是知識庫答不了的題目，用來測拒答。標準答案以「文件＋PDF 頁碼」標註，換切塊方式後評估集仍然有效；分層抽出三分之一（13 題）人工複核，修正了 3 題的頁碼。完整報告：[eval/results/rag/gpt-6-luna/report.md](eval/results/rag/gpt-6-luna/report.md)。

| 指標（gpt-6-luna，30 題可答／9 題不可答） | 第一版 | 合併改 RRF | ＋改寫不寫文件名 | 人工抽查修正標準答案後（目前） |
|---|---|---|---|---|
| Recall@3（前 3 段有標準答案頁） | 53% | 70% | 70% | 73% |
| Recall@6（交給模型的 6 段） | 67% | 77% | 77% | 77% |
| 引用正確率（通過核對的引用落在標準答案頁） | 55% | 57% | 52% | 58% |
| 拒答率（不可答題回答「查無依據」） | 89% | 78% | 89% | 89% |
| 錯誤拒答率（可答題回答「查無依據」） | 7% | 0% | 0% | 0% |

- **多查詢合併改為 RRF。** 原本每段取各查詢中的最高相似度，結果一句中文改寫的查詢就能佔滿 6 個位置，英文問題反而找不到英文原文。改成依排名融合（reciprocal rank fusion）後 Recall@6 從 67% 升到 77%，錯誤拒答歸零。
- **改寫查詢不寫文件名稱。** 第一版有 57／79 句改寫查詢帶入「依環境部《盤查作業指引》」這類字樣，找到的常是目錄、參考文獻。改版後泛用段落退出前幾名；Recall 持平，其他指標的變動在 1～2 題以內，視為雜訊。
- **評估題數少，一題就是 3 個百分點。** 上表只有 RRF 那一欄的差距夠大，其他變動不足以下結論。
- **人工抽查修正的是標準答案，不是系統。** 最後一欄的回答與前一欄完全相同（取自快取），數字變動來自頁碼修正：例如 s05 的答案句在指引第 26 頁，原本漏標，模型引用了卻被算成錯誤。
- **查詢改寫整體沒有勝過直接用原始問題檢索**（Recall@6 77% 對 80%，差 1 題），但錯的題目不同；改寫保留，因為它是跨語言檢索的唯一途徑。仍未命中的題目多半是特定字詞（「小數位數」「汽電共生」），下一步可評估加入 `pg_trgm` 關鍵字檢索。

詳細的設計取捨見 [ADR-008](docs/adr/008-retrieval-and-evaluation.md)。

```powershell
python -m eval.extraction_eval    # 單據抽取；回答會快取，重跑不再計費
```

```powershell
python -m eval.rag_eval           # 法規問答；需要已匯入知識庫的 PostgreSQL，--only s01,a09 可只跑指定題
```

## 限制

- **評估用的是合成單據。** 版面、字型與干擾由產生器做出，不代表真實帳單的表現；真實單據的版面更多樣，尚未評估。
- **法規問答的標準答案只有部分經人工複核。** 由 Claude 對照原文標註，39 題中 13 題經人工抽查確認（`reviewed_by_human: true`）；其餘題目仍可能把可接受的其他頁面判為未命中。
- **引用核對的是引文，不是回答。** 後端確認每則引文逐字出自檢索到的段落，核對不過的引用會移除，一則都不剩時降級為查無依據；但只要有一則引用通過，回答的其他文字就會保留，即使其中某些說法沒有引文支持。引文是否足以支持回答，目前只靠評估集的引用正確率間接衡量；下一步是把回答拆成主張，逐一評估是否有引文支持（[ADR-007](docs/adr/007-rag-citations-not-numbers.md)）。
- **知識庫只有三份文件**：盤查作業指引 113 年版、113 年公告排放係數、GHG Protocol Corporate Standard。超出範圍的問題會回答查無依據。
- **排放係數只涵蓋 2025 年**（114 年度熱值與電力排碳係數）；其他年度的資料會列為「缺少係數」。車用汽油的 CH4、N2O 因單據無法得知車輛排氣控制技術，採保守選項。
- **沒有使用者帳號與權限**（[ADR-004](docs/adr/004-no-auth-multitenancy.md)），展示站的資料所有訪客共用。
- **只有原始檔案有保存期限。** 上傳的檔案 7 天後刪除，但抽取出的欄位（客戶名稱、地址、單據號碼等）、模型原始輸出與人工修正會留作稽核紀錄，沒有到期刪除。因此展示站只適合範例或去識別化的單據；若要處理真實帳單，需要另訂這些資料的保存期限，或在原檔到期時一併遮蔽個資欄位。
- **展示站有每日上限**：單據抽取每天 20 次、法規問答每天 30 題，所有訪客共用；範例單據、範例問題與重複的請求使用已記錄的回答，不計次數。這是軟性上限：同時送出的請求可能都通過檢查而略為超過，費用的硬性上限由 OpenAI 後台的每月支出上限負責（[ADR-006](docs/adr/006-llm-client-demo-cost.md)）。

## 演進歷程

| 版本 | 內容 |
|---|---|
| v1（Streamlit） | 快速驗證計算、資料驗證與去識別邏輯；AI 只是把 5 個 KPI 送進 LLM 產生摘要。保留於 tag [`v1-streamlit`](../../tree/v1-streamlit) |
| v2 第 1 階段 | 核心邏輯搬到 FastAPI，改用 PostgreSQL 保存可追溯的匯入資料，以 Next.js 重做介面並部署上線（[ADR-001](docs/adr/001-split-frontend-backend.md)、[ADR-002](docs/adr/002-fastapi-nextjs.md)） |
| v2 第 2 階段 | 以 LLM 從帳單 PDF／照片抽取活動資料，附信心分數、對帳與人工確認，並以 50 張合成帳單評估 |
| v2 第 3 階段 | 從公告資料換算正式排放係數；RAG 分類建議與法規問答，附逐字核對的引用與 39 題檢索評估 |
| v2 第 4 階段 | README、ADR 與畫面截圖等文件整理 |

v1 的 AI 只是把 KPI 送進 LLM 產生摘要，碰不到 AI 工程真正困難的部分。v2 把 AI 放在最需要它、也最容易出錯的地方（讀單據、查法規），並花同樣多的力氣處理「AI 出錯時怎麼辦」：規則對帳、人工確認、引用核對、評估集。

## 開發方式

本專案以 Claude Code 協作開發：架構與範圍決策、程式審查與測試驗證由我負責。具體做法：

- **先寫計畫與 ADR，再寫程式。** 每個階段先列出範圍、風險與待決定事項（例如 [docs/phase3-plan.md](docs/phase3-plan.md)），重要取捨寫成 ADR，事後也能說明為什麼這樣做。
- **每一步都要有測試與評估數字。** API 測試同時在 SQLite 與 PostgreSQL 上跑；AI 功能的改動以評估集前後比較，數字沒有變好就不採用。
- **AI 產出的程式一樣要經過審查。** 每次提交前跑 lint、型別檢查與完整測試，並在瀏覽器實際操作驗證。

## 設計決策

重要決策都記錄成 ADR，放在 [docs/adr](docs/adr)：

- [ADR-001 從 Streamlit 改為前後端分離](docs/adr/001-split-frontend-backend.md)
- [ADR-002 選擇 FastAPI＋Next.js](docs/adr/002-fastapi-nextjs.md)
- [ADR-003 改用 PostgreSQL，以 pgvector 取代獨立向量資料庫](docs/adr/003-postgresql-pgvector.md)
- [ADR-004 不做註冊登入與多租戶](docs/adr/004-no-auth-multitenancy.md)
- [ADR-005 單據抽取採用 Structured Outputs＋信心分數＋人工確認](docs/adr/005-structured-extraction-review.md)
- [ADR-006 `LLMClient` 抽象層與 demo 快取、次數限制](docs/adr/006-llm-client-demo-cost.md)
- [ADR-007 RAG 只提供分類與依據，係數數值查表；引用必須逐字核對](docs/adr/007-rag-citations-not-numbers.md)
- [ADR-008 檢索策略以評估數字決定；評估以「文件＋頁碼」標註](docs/adr/008-retrieval-and-evaluation.md)

## 本機開發

### 一鍵啟動（Docker）

```powershell
docker compose up --build
```

- 前端：<http://localhost:3000>
- API 文件：<http://localhost:8000/docs>

API 容器啟動時會自動執行 migration 並載入排放係數。法規問答需要另外匯入知識庫（見 [docs/deploy.md](docs/deploy.md) 的「知識庫」一節）。

### 分開啟動

```powershell
docker compose up -d db
cd apps/api
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
alembic upgrade head; python -m app.seed
uvicorn app.main:app --reload
```

```powershell
cd apps/web
npm install
npm run dev
```

環境變數範例見 `apps/api/.env.example`。

### 測試與檢查

```powershell
cd apps/api; python -m pytest -q; ruff check .; ruff format --check .
```

```powershell
cd apps/web; npm run typecheck; npm run lint
```

測試預設使用暫存 SQLite；設定 `TEST_DATABASE_URL` 即可改在 PostgreSQL 上執行（CI 採用此方式）。

### 重新產生資料

```powershell
python -m scripts.build_emission_factors    # 修改 data/factor_inputs.json 後重新產生排放係數
```

```powershell
python -m scripts.record_qa_samples         # 改 prompt 或知識庫後，重錄法規問答的範例回答
```

## CI／CD

每次 push 會在 GitHub Actions 執行：

- **API**：ruff、Alembic 升級／降級與 schema 漂移檢查、在 PostgreSQL 上跑 pytest、OpenAPI 文件漂移檢查
- **Web**：前端型別與 OpenAPI 一致性、型別檢查、lint、build
- **Eval**：合成帳單產生器與評估腳本的測試（以假模型執行，不呼叫 OpenAI）
- **Images**：建置 API 與 Web 的 Docker 映像檔

通過後由 Vercel 與 Render 自動部署。部署細節見 [docs/deploy.md](docs/deploy.md)。
