# 知識庫來源

第 3 階段 RAG 使用的原始文件。清單與 SHA-256 檢查碼記錄在 [sources.json](sources.json)，原檔放在 `files/`，**不提交到 repo**（見下方授權說明）。

```bash
cd apps/api
python -m scripts.download_knowledge          # 下載缺少的檔案並核對檢查碼
python -m scripts.download_knowledge --pin    # 發布者更新檔案後，重新記錄檢查碼
```

檢查碼不符代表發布者換了檔案：先重新匯入並重跑 RAG 評估，確認結果再執行 `--pin`。

匯入向量資料庫（`role` 為 `knowledge` 的 PDF；問答集不匯入）：

```bash
python -m scripts.ingest_knowledge --preview out/   # 只切塊並輸出 JSONL，不呼叫模型、不寫資料庫
python -m scripts.ingest_knowledge                  # 切塊、embedding、寫入 DATABASE_URL
```

2026-12-08 首次匯入：3 份文件共 403 段（係數公告 70、盤查指引 111、GHG Protocol 222），約 21 萬 tokens，`text-embedding-3-small` 費用約 0.004 美元。

## 文件清單（2026-12-08 下載）

| id | 文件 | 發布者 | 用途 | 頁數 |
|---|---|---|---|---|
| `moenv-factors-113-ods` | 113年2月5日公告溫室氣體排放係數（ODS） | 環境部 | 係數數值的唯一來源 | — |
| `moenv-factors-113-pdf` | 同上（PDF） | 環境部 | 係數的出處頁碼 | 41 |
| `moenv-inventory-guideline-113` | 溫室氣體排放量盤查作業指引113年版 | 環境部 | 分類、Scope 判斷、法規問答 | 138 |
| `ghg-protocol-corporate-2004` | GHG Protocol Corporate Standard, Revised Edition | WRI／WBCSD | 英文補充、Scope 定義 | 116 |
| `moenv-faq-verified-sources` | 盤查登錄作業問答集（應盤查登錄及查驗之排放源） | 環境部 | **評估題目來源，不放進知識庫** | 12 |
| `moenv-faq-registered-sources` | 盤查登錄作業問答集（應盤查登錄之排放源） | 環境部 | **評估題目來源，不放進知識庫** | 11 |

環境部文件取自[事業溫室氣體排放量資訊平台下載專區](https://ghgregistry.moenv.gov.tw/epa_ghg/Downloads/FileDownloads.aspx?Type_ID=1)。

## 為什麼不提交原檔

- GHG Protocol 由 WRI／WBCSD 擁有著作權，不在公開 repo 重新散布。
- 環境部文件可隨時重新下載；只提交網址與檢查碼，repo 保持精簡，也能確定評估用的是哪一版檔案。

## 匯入時要注意

- 所有 PDF 都有文字層，不需要 OCR。
- **盤查作業指引的頁碼是「章-頁」格式**（例如 `2-3`），與 PDF 的實際頁序不同。引用時要同時保存 PDF 頁序（用於定位）與印刷頁碼（顯示給使用者）。
- **排放係數公告的 PDF 是「公告／說明」雙欄排版**，直接抽文字會把兩欄交錯。數值改從 ODS 匯入，PDF 只用來標示出處。
- 外購電力係數不在這些文件中：依公告，應採用經濟部最新公告的電力排碳係數（114 年度公用售電業為 0.467 kgCO2e／度，尚待以能源署原始公告核對）。
- GHG Protocol 第三版正在修訂；README 要註明使用 2004 年版。
