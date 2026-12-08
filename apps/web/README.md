# Carbon Insight — Web

Next.js（App Router、TypeScript、Tailwind CSS）前端。

## 架構重點

- **瀏覽器不直接呼叫 API**：讀取資料用 Server Components，上傳 CSV 用 Server Actions，都在 Next.js 伺服器端呼叫 FastAPI。API 網址（`API_URL`）只存在伺服器，不需要 CORS。
- **型別與後端同步**：`src/lib/api-types.ts` 由後端的 `apps/api/openapi.json` 產生（`npm run gen:api`），CI 會檢查兩者是否一致。
- **Cache Components**：資料抓取預設為動態，用 `<Suspense>` 串流；頁面外框先預渲染。

## 本機開發

```powershell
docker compose up -d db api      # 在 repo 根目錄啟動資料庫與 API
npm install
npm run dev                      # http://localhost:3000
```

## 常用指令

| 指令 | 用途 |
|---|---|
| `npm run gen:api` | 從 `../api/openapi.json` 重新產生 API 型別 |
| `npm run typecheck` | 產生路由型別並執行 `tsc` |
| `npm run lint` | ESLint |
| `npm run build` | 正式建置（standalone 輸出，供 Docker 使用） |
