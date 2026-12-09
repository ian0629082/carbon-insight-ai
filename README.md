# Carbon Insight

把企業的用電、燃料等活動資料，轉成**每個數字都能追溯來源**的溫室氣體排放量（Scope 1／Scope 2）。

**線上展示**：<https://carbon-insight-phi.vercel.app>　｜　**API 文件**：<https://carbon-insight-api.onrender.com/docs>

> 後端使用 Render 免費方案，閒置後第一次開啟需要約 1 分鐘喚醒。
> 排放係數依環境部與經濟部公告值換算（見 `data/factor_inputs.json`），但計算結果仍不代表正式盤查、查驗或申報結果；請勿上傳真實企業資料。

## 解決什麼問題

碳盤查最常被質疑的不是「算出多少」，而是「這個數字怎麼來的」。一筆排放量背後有活動數據、單位、適用年度的係數、係數出處和原始檔案，任何一環對不上，就無法通過查證。

Carbon Insight 的做法：

- **先檢查再寫入**：逐列檢查必填欄位、日期、數量、單位與重複編號，錯誤列會被排除並說明原因，試算確認後才寫入資料庫。
- **全程可追溯**：每筆排放量都能展開成「活動量 × 係數 = 排放量」，並列出係數代碼、出處與來源匯入批次。
- **係數不重複**：同一組「活動類型＋單位＋年度」只允許一個係數，由資料庫唯一限制保證，避免重複計算。
- **去識別匯出**：把含姓名、電話、帳單號碼的資料轉成可交給外部顧問的 CSV，並驗證去識別前後排放總量一致。

## 功能

| 頁面 | 內容 |
|---|---|
| 首頁 | 依訪客手上有的東西（發票或帳單、整理好的用量表、什麼都沒有、法規問題）帶到對應的功能 |
| 匯入資料 | 上傳 CSV → 檢查並試算 → 寫入資料庫；每次上傳是一個批次。附可下載的範本與欄位說明，Excel 另存的一般 CSV（Big5）或 CSV UTF-8 都能讀 |
| 排放儀表板 | 依年度、據點篩選；KPI、Scope 占比、每月堆疊圖（可切換表格檢視）、排放來源趨勢線、異常月份（z-score）、年度比較、逐筆計算來源 |
| 匯入紀錄 | 每個批次的原始筆數、匯入筆數、驗證錯誤與重複略過筆數 |
| 排放係數 | 目前使用的係數、適用年度與出處 |
| 去識別匯出 | 移除個資欄位、代碼化組織資訊、日期泛化、帳單號碼加鹽雜湊，可選擇保留自由文字欄位 |
| 單據抽取 | 上傳帳單 PDF／照片 → LLM 抽取用量、期間、金額等欄位並附信心分數 → 對照原始單據逐欄確認修正 → 寫入活動資料；附 3 張可直接試用的範例單據 |
| 分類建議 | 抽取結果的審核頁依知識庫建議排放源類別與範疇，附原文引用，並標示與系統目前分類是否一致、是否取決於用途 |
| 法規問答 | 以自然語言詢問盤查規定；回答只根據環境部指引、公告係數與 GHG Protocol，每個說法附出處頁碼與逐字核對過的原文，文件沒寫到的就回答查無依據；範例問題使用預錄回答 |

## 架構

```text
瀏覽器 ──▶ Next.js（Vercel）──X-API-Key──▶ FastAPI（Render，Docker）──▶ PostgreSQL（Neon）
           Server Components                 Pydantic schema            SQLAlchemy 2
           Server Actions                    OpenAPI 文件               Alembic migration
```

- 瀏覽器不直接呼叫 API；由 Next.js 伺服器帶著共用金鑰呼叫，金鑰不會送到前端。
- 前端型別由 API 的 OpenAPI 文件自動產生（`openapi-typescript`），CI 會檢查兩邊是否一致。

| 層 | 技術 |
|---|---|
| 前端 | Next.js 16（App Router）、TypeScript、Tailwind CSS v4、自製 SVG 圖表 |
| 後端 | FastAPI、Pydantic、SQLAlchemy 2、Alembic、pandas |
| 資料庫 | PostgreSQL 16＋pgvector（知識庫的向量檢索） |
| 基礎設施 | Docker、Docker Compose、GitHub Actions、Vercel、Render、Neon |

### 資料模型

```text
Company ─┬─ Site ── Department
         └─ ActivityRecord ──▶ ImportBatch（來源檔案）
EmissionFactor（activity_type + unit + valid_year 唯一）
ActivityRule（活動類型 → Scope、預設單位）
```

## 單據抽取評估

用 50 張合成帳單（電費、瓦斯、加油單據各兩種版面，含旋轉、模糊、手寫備註、JPEG 雜訊、民國日期、「度」等單位別名）跑完整抽取流程，逐欄和標準答案比對。完整報告：[eval/results/extraction/gpt-6-luna/report.md](eval/results/extraction/gpt-6-luna/report.md)。

| 指標（gpt-6-luna，prompt `bill-extraction/v1`） | 結果 |
|---|---|
| 算排放量需要的欄位全對（活動類型、用量、單位、計費迄日） | **50／50 張** |
| 總金額、計費期間、出帳日 | 50／50 張全對 |
| 全部 11 個欄位的準確率 | 96.7% |
| 讀錯但沒被標成需要確認的欄位 | 13 個，全部是名稱、地址、單據號碼 |
| 費用／延遲 | 每張約 US$0.0009；p50 約 6.4 秒 |

觀察：

- **數字靠對帳把關，文字欄位目前沒有。** 用量、金額這類數字可以用明細加總、度數相減互相驗證；客戶名稱、地址在單據上只出現一次，沒有東西可以對照。
- **模型會把少見的字「修正」成常見詞**，例如「公用事業」讀成「公用專業」、「三段」讀成「二段」，而且自評信心常在 0.95 以上。所以抽取流程不直接採信模型的信心分數，而是用規則檢查往下修。
- 這是合成資料的結果：版面、字型與干擾由產生器做出，不代表真實帳單的表現。

```powershell
python -m eval.synthetic_bills --count 50 --seed 42   # 產生合成帳單（輸出不提交）
```

```powershell
python -m eval.extraction_eval                         # 使用 apps/api/.env 的 OPENAI_MODEL；回答會快取，重跑不再計費
```

## 法規問答評估

39 題：18 題取自環境部盤查登錄問答集的真實問題（問答集本身不放進知識庫，避免檢索直接找到官方答案），21 題補充題涵蓋英文與跨語言提問；其中 9 題（23%）是知識庫答不了的題目，用來測拒答。標準答案以「文件＋PDF 頁碼」標註，換切塊方式後評估集仍然有效；目前由 Claude 對照原文標記，尚未人工複核。完整報告：[eval/results/rag/gpt-6-luna/report.md](eval/results/rag/gpt-6-luna/report.md)。

| 指標（gpt-6-luna，30 題可答／9 題不可答） | 第一版 | 合併改 RRF | ＋改寫不寫文件名（目前） |
|---|---|---|---|
| Recall@3（前 3 段有標準答案頁） | 53% | 70% | 70% |
| Recall@6（交給模型的 6 段） | 67% | 77% | 77% |
| 引用正確率（通過核對的引用落在標準答案頁） | 55% | 57% | 52% |
| 拒答率（不可答題回答「查無依據」） | 89% | 78% | 89% |
| 錯誤拒答率（可答題回答「查無依據」） | 7% | 0% | 0% |

每次修改都重跑評估，用數字決定是否採用：

- **多查詢合併改為 RRF。** 原本每段取各查詢中的最高相似度，結果一句中文改寫的查詢就能佔滿 6 個位置，英文問題反而找不到英文原文（a09、a11 因此被錯誤拒答）。改成依排名融合（reciprocal rank fusion）後 Recall@6 從 67% 升到 77%，錯誤拒答歸零。
- **改寫查詢不寫文件名稱。** 第一版有 57／79 句改寫查詢帶入「依環境部《盤查作業指引》」這類字樣，而每段文字的向量本來就含文件標題，結果找到的常是目錄、參考文獻（p57-58 出現在 15 題的結果裡）。改版後 0 句帶文件名，泛用段落退出前幾名；Recall 持平，引用正確率與拒答率的變動在 1～2 題以內，視為雜訊。
- **評估題數少，一題就是 3 個百分點。** 上表的差距只有 RRF 那一欄夠大，其他變動不足以下結論。

觀察與後續：

- **查詢改寫整體沒有勝過直接用原始問題檢索（兩者 Recall@6 都是 77%）**，但兩者錯的題目不同：改寫救回中文口語問法（Scope 1 → 直接排放），卻讓幾題英文題變差。改寫目前保留，因為它是英文問題找到中文指引、中文問題找到英文 GHG Protocol 的唯一途徑。
- **仍未命中的題目多半是特定字詞**，例如「小數位數」「簡易量化」「汽電共生」。語意向量對這類字詞不敏感，下一步可評估加入關鍵字檢索（`pg_trgm`）的混合檢索。
- **拒答失誤的題目都和知識庫有部分重疊。** 例如「分公司是否各自盤查」，知識庫有盤查邊界的規定，但官方答案出自另一份公告的備註；模型依邊界規定作答，屬於「有依據但不完整」，而非捏造。
- 每跑一次約 US$0.03；模型回答會快取，重跑不再計費。

```powershell
python -m eval.rag_eval                                # 需要已匯入知識庫的 PostgreSQL；--only s01,a09 可只跑指定題
```

## 本機開發

### 一鍵啟動（Docker）

```powershell
docker compose up --build
```

- 前端：<http://localhost:3000>
- API 文件：<http://localhost:8000/docs>

API 容器啟動時會自動執行 migration 並載入排放係數。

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

## CI／CD

每次 push 會在 GitHub Actions 執行：

- **API**：ruff、Alembic 升級／降級與 schema 漂移檢查、在 PostgreSQL 上跑 pytest、OpenAPI 文件漂移檢查
- **Web**：前端型別與 OpenAPI 一致性、型別檢查、lint、build
- **Eval**：合成帳單產生器與評估腳本的測試（以假模型執行，不呼叫 OpenAI）
- **Images**：建置 API 與 Web 的 Docker 映像檔

通過後由 Vercel 與 Render 自動部署。部署細節見 [docs/deploy.md](docs/deploy.md)。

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

## 限制

- 沒有使用者帳號與權限，線上展示站的資料所有訪客共用。
- 排放係數只涵蓋 2025 年（114 年度熱值與電力排碳係數）；其他年度的資料會列為「缺少係數」。燃料係數由公告的 kg/TJ 係數乘上年度低位熱值換算，車用汽油的 CH4、N2O 因單據無法得知車輛排氣控制技術，採保守選項；修改輸入後執行 `python -m scripts.build_emission_factors` 重新產生。
- 去識別流程在伺服器端處理，公開展示站不應上傳真實資料。
- 單據抽取在展示站每天最多呼叫模型 20 次（所有訪客共用）；範例單據使用預先記錄的模型回答，不受限制。
- 法規問答每天最多由模型回答 30 題（所有訪客共用）；範例問題與先前問過的相同問題不計次數。回答只涵蓋知識庫的三份文件，內容僅供參考，正式盤查以主管機關公告為準。

## 路線圖

- [x] **第 1 階段**：全端重構並部署上線
- [x] **第 2 階段**：以 LLM 從帳單 PDF／照片抽取活動資料，附信心分數、人工確認與準確率評估
- [x] **第 3 階段**：RAG 係數建議與法規問答，附引用與檢索評估
- [ ] **第 4 階段**：demo 影片與文件打磨

## 演進歷程

v1 以 Streamlit 快速驗證計算、驗證與去識別邏輯（保留於 tag [`v1-streamlit`](../../tree/v1-streamlit)）。v2 把核心邏輯搬到 FastAPI，改用 PostgreSQL 保存可追溯的匯入資料，並以 Next.js 重做介面。原因見 ADR-001。

本專案以 Claude Code 協作開發：架構與範圍決策、程式審查與測試驗證由我負責。
