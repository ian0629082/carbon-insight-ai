# ADR-003：從 SQLite 改為 PostgreSQL；用 pgvector 而不另外架設向量資料庫

- 狀態：已採用
- 日期：2026-12

## 背景

v1 使用本機 SQLite。部署到雲端後，容器的檔案系統不會保留資料，且 v2 要保存匯入批次與活動資料，作為排放量的追溯依據。第 3 階段的 RAG 還需要儲存與檢索向量。

## 決策

- 使用 **PostgreSQL**，以 SQLAlchemy 2 建模，Alembic 管理 migration。
- 資料完整性交給資料庫保證，而不只靠程式檢查：
  - `UniqueConstraint(activity_type, unit, valid_year)`：同一組合只能有一個係數，避免重複計算。
  - `UniqueConstraint(company_id, record_id)`：同一公司不會重複匯入同一筆資料。
  - `CHECK` 限制數量與係數必須大於 0。
- 向量檢索使用 **pgvector** 擴充套件，不另外架設 Pinecone、Qdrant 等向量資料庫。本機與 CI 已使用 `pgvector/pgvector:pg16` 映像檔，線上使用支援 pgvector 的 Neon。

## 理由

- 本專案的知識庫規模約數千個文字片段，pgvector 的效能綽綽有餘。
- 向量與業務資料在同一個資料庫：檢索結果可以直接 join 係數表與出處，交易一致，也少一個服務要部署、付費與監控。
- 測試預設使用暫存 SQLite 以求快速；Alembic 設定 `render_as_batch`，同一套 migration 可在 SQLite 與 PostgreSQL 執行。CI 則以 PostgreSQL 執行完整測試，確保行為和線上一致。

## 影響

- 若知識庫成長到數百萬筆向量或需要極低延遲，再評估專用向量資料庫。
- SQLite 與 PostgreSQL 有細微差異（例如交易中違反限制後的行為），因此匯入流程先查詢重複資料再寫入，而不是依賴捕捉例外。
