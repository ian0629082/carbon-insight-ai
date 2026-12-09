# ADR-002：選擇 FastAPI＋Next.js

- 狀態：已採用
- 日期：2026-12

## 背景

決定前後端分離後（ADR-001），要選後端與前端框架。條件：

- v1 的核心邏輯是 Python＋pandas，後續 AI 功能（OpenAI SDK、embedding、評估腳本）也以 Python 生態最完整。
- 想練習業界常用的前端技術：React／Next.js 與 TypeScript。
- 開發時間有限（每週約 10 小時），框架要能少寫樣板程式碼。

## 決策

**後端：FastAPI**

- 以 Pydantic 定義請求與回應 schema，同時得到驗證、序列化與 OpenAPI 文件。
- 可直接重用 v1 的 Python 邏輯。
- 原生支援背景任務與 async，適合第 2 階段的抽取任務。
- 未選 Django：內建 ORM、admin、模板等功能本專案用不到；未選 Flask：schema 與文件要自己組裝。

**前端：Next.js（App Router）＋TypeScript**

- Server Components 與 Server Actions 讓 API 金鑰只留在伺服器端（見 `docs/deploy.md`），瀏覽器不必直接呼叫後端。
- 以 `openapi-typescript` 從後端的 OpenAPI 文件產生型別，前後端欄位變動時編譯期就會發現。
- 未選 Vite＋React SPA：需要另外處理金鑰保護與伺服器端資料讀取。

## 影響

- 兩種語言的工具鏈（ruff／pytest 與 eslint／tsc）都要在 CI 維護。
- 後端回應格式一改，必須重新匯出 `openapi.json` 並產生前端型別；CI 會在忘記時失敗。
