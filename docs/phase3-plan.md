# 第 3 階段準備：[B] RAG 係數建議與法規問答

建立日期：2026-12-08
預估工時：約 30 小時（每週 10 小時 × 3 週）
上層規劃：[開發規劃_v2重構.md](../開發規劃_v2重構.md) 第 5 節

---

## 1. 起點盤點（第 2 階段結束時的狀態）

| 項目 | 現況 | 第 3 階段要補的 |
|---|---|---|
| 資料庫 | 本機與 CI 都用 `pgvector/pgvector:pg16` 映像，但尚未 `CREATE EXTENSION vector` | migration 啟用 extension，新增文件與切塊資料表 |
| 本機測試 | `conftest.py` 預設用 SQLite，只有設定 `TEST_DATABASE_URL` 才跑 Postgres | 向量檢索測試需要 Postgres；SQLite 下要能略過或改用替代實作 |
| `LLMClient` | 只有 `generate_structured()`（Structured Outputs＋vision） | 新增 `embed()`；回答生成可沿用 `generate_structured()` |
| `FakeLLMClient` | 依請求回傳固定答案 | 補上確定性的假 embedding（例如以文字雜湊產生向量），讓 CI 不需要金鑰 |
| `ReplayClient`／每日上限 | 只用於單據抽取 | 問答也要有預錄答案與每日次數上限 |
| 排放係數 | `data/emission_factors.csv` 只有 4 筆「示範係數」 | 匯入環境部 113 年公告排放係數（ODS），作為結構化資料。**已完成**：改由 `data/factor_inputs.json`（公告 kg/TJ 係數、114 年度熱值、114 年度產業電力排碳係數）換算產生 |
| 抽取結果 | `ExtractionResult.to_activity_row()` 產出活動資料 | 係數建議以此為輸入 |
| 部署 | Neon 支援 pgvector，需在 production 執行 migration | 確認 Neon 上 `CREATE EXTENSION vector` 成功 |

### 開工前先處理的雜項

- [ ] 更新 `開發規劃_v2重構.md` 頂部狀態（目前仍寫「第 2 階段進行中」）。
- [ ] 第 1 階段剩下的「刪除 Streamlit Cloud 上的 app」（需要你本人登入處理）。
- [ ] 決定 `.claude/launch.json` 與 `assets/thumbnails/` 是否要提交（目前未追蹤）。

---

## 2. 關鍵設計決策（將寫進 ADR-007／008）

### 2.1 係數數值不交給 LLM 產生

係數建議分成兩層：

1. **結構化查表**：環境部 113 年 2 月 5 日公告的溫室氣體排放係數本身就是表格（ODS），直接解析成 `emission_factors` 資料列（燃料別、單位、CO2／CH4／N2O 係數、GWP、版本、來源頁）。**數值只來自這張表**。
2. **RAG 負責「選哪一列」和「為什麼」**：根據抽取結果（燃料、用途、單位）檢索指引文件，由 LLM 選出候選係數列的 ID，並附上分類（Scope 1／2、固定／移動燃燒）的引用依據。

好處：LLM 即使出錯，也只會選錯列（可被人工確認攔下），不會編造數字。這是面試時很好講的一點。

### 2.2 切塊與出處 metadata

- 以「頁」為最小出處單位：每個 chunk 記錄 `document_id`、`page_start`、`page_end`、`section_title`。
- 切塊策略：先依標題／條號切，過長再依字數（中文約 500–800 字，重疊 100 字）切分。
- 評估標註用「文件＋頁碼」而不是 chunk ID，這樣調整切塊策略後評估集仍然有效。

### 2.3 引用必須可驗證

回答使用 `generate_structured()`，schema 類似：

```json
{
  "answerable": true,
  "answer": "……",
  "citations": [{"chunk_id": 123, "quote": "原文片段"}]
}
```

後端檢查：`chunk_id` 必須在本次檢索結果內、`quote` 必須是該 chunk 的子字串；不符合的引用直接移除，全部不符合時改為「查無依據」。

### 2.4 檢索方式

- 第一版：純向量檢索（`text-embedding-3-small`，1536 維，cosine）。
- 中文全文檢索在 Postgres 預設 parser 下效果差，若 Recall@k 不足，再評估 `pg_trgm` 關鍵字加權的混合檢索，用評估數字決定，而不是預先加上。

### 2.5 測試策略

- 純邏輯（切塊、引用驗證、拒答判斷、prompt 組裝）用 `FakeLLMClient`，SQLite 也能跑。
- 向量檢索的 repository 測試標記為需要 Postgres；本機沒設 `TEST_DATABASE_URL` 時自動略過，CI 一律執行。

---

## 3. 知識庫來源（需要你手動下載）

網址於 2026-12-08 在環境部「事業溫室氣體排放量資訊平台」[下載專區](https://ghgregistry.moenv.gov.tw/epa_ghg/Downloads/FileDownloads.aspx?Type_ID=1)核對。

| 文件 | 用途 | 網址 | 注意事項 |
|---|---|---|---|
| 113 年 2 月 5 日公告溫室氣體排放係數（ODS） | 結構化係數來源 | [ODS](https://ghgregistry.moenv.gov.tw/upload/Tools/AI/113%E5%B9%B42%E6%9C%885%E6%97%A5%E5%85%AC%E5%91%8A%E6%BA%AB%E5%AE%A4%E6%B0%A3%E9%AB%94%E6%8E%92%E6%94%BE%E4%BF%82%E6%95%B8.ods) | 取代舊的「係數管理表 6.0.4 版」，是目前具法律效力的公告；ODS 檔更新日期為 2026/02/24。需新增 `odfpy` 以 pandas 讀取 |
| 同上（PDF） | 引用時的頁碼出處 | [PDF](https://ghgregistry.moenv.gov.tw/upload/Tools/AI/113%E5%B9%B42%E6%9C%885%E6%97%A5%E5%85%AC%E5%91%8A%E6%BA%AB%E5%AE%A4%E6%B0%A3%E9%AB%94%E6%8E%92%E6%94%BE%E4%BF%82%E6%95%B8.pdf) | 數值從 ODS 匯入，PDF 只用於標示出處頁 |
| 溫室氣體排放量盤查作業指引 113 年版（PDF） | 分類、Scope 判斷、法規問答 | [PDF](https://ghgregistry.moenv.gov.tw/upload/Tools/AI/%E6%BA%AB%E5%AE%A4%E6%B0%A3%E9%AB%94%E6%8E%92%E6%94%BE%E9%87%8F%E7%9B%A4%E6%9F%A5%E4%BD%9C%E6%A5%AD%E6%8C%87%E5%BC%95113%E5%B9%B4%E7%89%88.pdf) | 保留原始頁碼 |
| 電力排碳係數（經濟部能源署，114 年度） | 外購電力係數 | 能源署官網公告（尚未核對直接連結） | 依新聞報導，114 年度公用售電業為 0.467 kgCO2e／度，並首度區分產業與民生係數；以官方公告為準 |
| GHG Protocol Corporate Standard, Revised Edition（2004） | 英文補充、Scope 定義 | [PDF](https://ghgprotocol.org/sites/default/files/standards/ghg-protocol-revised.pdf)（已確認可下載，約 3.7 MB） | WRI／WBCSD 有著作權：**原檔不放進公開 repo**。第三版正在修訂中，README 要註明使用的是 2004 年版 |

真實問題種子：

| 來源 | 網址 | 注意事項 |
|---|---|---|
| 盤查登錄作業問答集（應盤查登錄及查驗之排放源） | [PDF](https://ghgregistry.moenv.gov.tw/upload/Tools/AI/%E6%BA%AB%E5%AE%A4%E6%B0%A3%E9%AB%94%E6%8E%92%E6%94%BE%E9%87%8F%E7%9B%A4%E6%9F%A5%E7%99%BB%E9%8C%84%E4%BD%9C%E6%A5%AD%E5%95%8F%E7%AD%94%E9%9B%86_%E6%87%89%E7%9B%A4%E6%9F%A5%E7%99%BB%E9%8C%84%E5%8F%8A%E6%9F%A5%E9%A9%97%E4%B9%8B%E6%8E%92%E6%94%BE%E6%BA%90.pdf) | 官方問答，2026/07/20 更新 |
| 盤查登錄作業問答集（應盤查登錄之排放源） | [PDF](https://ghgregistry.moenv.gov.tw/upload/Tools/AI/%E6%BA%AB%E5%AE%A4%E6%B0%A3%E9%AB%94%E6%8E%92%E6%94%BE%E9%87%8F%E7%9B%A4%E6%9F%A5%E7%99%BB%E9%8C%84%E4%BD%9C%E6%A5%AD%E5%95%8F%E7%AD%94%E9%9B%86_%E6%87%89%E7%9B%A4%E6%9F%A5%E7%99%BB%E9%8C%84%E4%B9%8B%E6%8E%92%E6%94%BE%E6%BA%90.pdf) | 同上 |

**問答集只當題目來源，不放進知識庫**。若放進去，檢索只要找到同一題的官方答案就能得分，評估會失真（循環評估）。改成考驗系統能否從指引與係數公告找到依據。

已下載（2026-12-08）：清單與檢查碼在 `data/knowledge/sources.json`，說明在 `data/knowledge/SOURCES.md`；原檔在 `data/knowledge/files/`（已加入 `.gitignore`），用 `python -m scripts.download_knowledge` 重新取得。

真實問題種子（10–15 題）：環境部溫室氣體 FAQ、顧問公司 Q&A 文章、論壇。每題記下來源網址，方便日後說明「評估集不是 AI 自己出題」。

---

## 4. 實作步驟（依 commit 拆分）

| # | 內容 | 預估 | 產出 |
|---|---|---|---|
| 1 | 收集知識庫與種子問題；撰寫 `SOURCES.md` | 3h | `data/knowledge/`、`eval/rag_seed_questions.md` |
| 2 | Migration：啟用 `vector`，新增 `knowledge_documents`、`knowledge_chunks`（含 `embedding vector(1536)` 與 HNSW 索引）；擴充 `emission_factors` 欄位 | 3h | `apps/api/migrations/`、`models.py`、`requirements.txt` 加 `pgvector` |
| 3 | `LLMClient.embed()`：OpenAI 實作、Fake 實作、快取 | 2h | `apps/api/app/llm/` |
| 4 | Ingest 腳本：PDF 解析（沿用 `pypdfium2`）→ 切塊 → embedding → 寫入；係數管理表解析 | 5h | `apps/api/app/rag/ingest.py`、`scripts/ingest_knowledge.py` |
| 5 | 檢索與回答：retriever、引用驗證、拒答；`POST /api/v1/qa` | 4h | `apps/api/app/rag/`、`routers/qa.py` |
| 6 | 係數建議：抽取結果 → 檢索 → 候選係數列＋分類＋引用；接到人工確認頁 | 4h | `routers/extractions.py`、確認頁 UI |
| 7 | 前端法規問答頁：回答、可展開的引用（文件、頁碼、原文） | 3h | `apps/web/src/app/qa/` |
| 8 | 評估集與評估腳本：Recall@k、引用正確率、拒答率；結果寫入 README | 5h | `eval/rag_questions.jsonl`、`eval/rag_eval.py`、`eval/results/rag/` |
| 9 | Demo 預錄答案、每日問答上限；ADR-007／008 | 2h | `docs/adr/` |

若時程延誤，依第 7 節風險表的備案：先完成 1–5、7、8（只做法規問答），係數建議（第 6 步）延後。

---

## 5. 評估集格式（草案）

`eval/rag_questions.jsonl` 每行一題：

```json
{
  "id": "q001",
  "question": "公司自有發電機使用的柴油要算 Scope 1 還是 Scope 2？",
  "origin": "seed",
  "seed_source": "https://…",
  "answerable": true,
  "expected": [{"document": "盤查登錄作業指引", "pages": [12, 13]}],
  "key_points": ["屬固定燃燒源", "Scope 1"],
  "reviewed_by_human": true
}
```

- `origin`：`seed`（真實問題）或 `augmented`（AI 改寫／擴充）。
- 無答案題 `answerable: false`、`expected: []`，至少占 20%。
- 指標：
  - **Recall@k**：前 k 個 chunk 中是否有任一落在 `expected` 的頁碼範圍內。
  - **引用正確率**：回答的引用中，落在 `expected` 頁碼內的比例（另以人工抽查 `key_points` 是否被支持）。
  - **拒答率**：`answerable: false` 的題目中，系統正確回答「查無依據」的比例；同時回報可答題被錯誤拒答的比例。
- 分開回報 `seed` 與 `augmented` 的分數，觀察是否有循環評估造成的虛高。

---

## 6. 費用估算

- Embedding：知識庫約數百頁，`text-embedding-3-small` 一次 ingest 成本低於 0.1 美元；ingest 結果存在資料庫，不重複計算。
- 問答：demo 首頁的範例問題使用預錄答案；自行提問計入每日上限（沿用 `DAILY_EXTRACTION_LIMIT` 的做法，另設 `DAILY_QA_LIMIT`）。

---

## 7. 待你決定的事項

1. ~~知識庫文件來源~~：已列於第 3 節，待你確認後下載。
2. 回答生成使用的模型是否沿用 `OPENAI_MODEL`，或另設一個較便宜的 `OPENAI_QA_MODEL`？
3. 第 6 步（係數建議接到人工確認頁）是否列為必做，或視時程再決定？
