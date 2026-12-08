# 部署

```text
瀏覽器 ──▶ Vercel（Next.js）──X-API-Key──▶ Render（FastAPI，Docker）──▶ Neon（PostgreSQL + pgvector）
```

| 服務 | 用途 | 方案 |
|---|---|---|
| Neon | PostgreSQL 資料庫 | Free |
| Render | FastAPI 後端（`apps/api/Dockerfile`，設定在 `render.yaml`） | Free |
| Vercel | Next.js 前端（`apps/web`） | Hobby |

## 安全設計

- 瀏覽器只和 Vercel 溝通；呼叫 API 的是 Next.js 伺服器（Server Components、Server Actions）。
- 兩邊共用一把 `API_KEY`，API 的 `/api/v1/*` 都要求 `X-API-Key` 標頭；`/health` 與 `/docs` 保持公開。
- 金鑰只存在 Render 與 Vercel 的環境變數，不會送到瀏覽器（沒有 `NEXT_PUBLIC_` 前綴）。

## 環境變數

| 位置 | 變數 | 值 |
|---|---|---|
| Render | `DATABASE_URL` | Neon 的連線字串（`postgresql://...?sslmode=require`，程式會自動改用 psycopg 驅動） |
| Render | `API_KEY` | 隨機產生的長字串 |
| Render | `OPENAI_API_KEY` | 單據抽取用的 OpenAI 金鑰（選填；未設定時只能使用範例單據） |
| Render | `OPENAI_MODEL` | 例如 `gpt-6-luna` |
| Render | `DAILY_EXTRACTION_LIMIT` | 每天（台灣時間）最多呼叫模型幾次，所有訪客共用；預設 20，0 表示只開放範例單據 |
| Render | `DAILY_QA_LIMIT` | 法規問答每天最多由模型回答幾題，所有訪客共用；預設 30，0 表示只開放範例問題與先前問過的問題 |
| Vercel | `API_URL` | Render 服務網址，例如 `https://carbon-insight-api.onrender.com` |
| Vercel | `API_KEY` | 與 Render 相同 |

產生金鑰：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## 啟動流程

API 容器每次啟動會依序執行：`alembic upgrade head` → `python -m app.seed` → `uvicorn`，所以 schema 與排放係數會自動保持最新。

## 知識庫

法規問答與分類建議需要先把知識庫匯入正式資料庫（Neon 已支援 pgvector，migration 會啟用 extension）。在本機的 `apps/api` 目錄執行：

```powershell
python -m scripts.download_knowledge
```

```powershell
$env:DATABASE_URL = "<Neon 連線字串>"; python -m scripts.ingest_knowledge
```

embedding 有本機快取，重複匯入只對內容變動的段落計費。範例問題的預錄回答（`data/samples/qa/answers.json`）綁定知識庫版本：正式環境匯入的文件與切塊方式必須和錄製時相同，範例才會直接重播；否則範例會改走一般流程，需要模型並計入次數。

## 已知限制

- Render 免費方案閒置 15 分鐘後會休眠，下一次請求需要約 30–60 秒喚醒；前端會顯示「後端可能正在喚醒」的提示。
- 公開展示站請勿上傳真實企業資料。
- 單據抽取的費用由 `DAILY_EXTRACTION_LIMIT` 控制。範例單據與重新上傳的相同檔案使用已記錄的回答，不呼叫模型也不計次數；另外建議在 OpenAI 後台為金鑰設定每月硬性支出上限。
- 法規問答的費用由 `DAILY_QA_LIMIT` 控制，每題約 US$0.001。範例問題與先前問過的相同問題不呼叫模型也不計次數。
