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
| Vercel | `API_URL` | Render 服務網址，例如 `https://carbon-insight-api.onrender.com` |
| Vercel | `API_KEY` | 與 Render 相同 |

產生金鑰：

```powershell
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## 啟動流程

API 容器每次啟動會依序執行：`alembic upgrade head` → `python -m app.seed` → `uvicorn`，所以 schema 與排放係數會自動保持最新。

## 已知限制

- Render 免費方案閒置 15 分鐘後會休眠，下一次請求需要約 30–60 秒喚醒；前端會顯示「後端可能正在喚醒」的提示。
- 公開展示站請勿上傳真實企業資料。
