# 合成帳單產生器

為第 2 階段「單據智慧抽取」產生評估資料：電費單、天然氣帳單、加油單據的圖片／PDF，並同時輸出每張帳單的 ground truth。

所有內容都是虛構的：供應商、客戶、地址與號碼都不對應真實機構，頁尾印有「合成測試資料 SYNTHETIC」。

## 使用方式

在 repo 根目錄執行：

```powershell
pip install -r eval/requirements.txt
python -m eval.synthetic_bills                  # 預設 50 張、seed 42，輸出到 eval/synthetic_bills/output/
python -m eval.synthetic_bills --count 12 --seed 7 --level 0.5 --out tmp/bills --overwrite
```

| 參數 | 說明 |
|---|---|
| `--count` | 張數，三種帳單、六種版型輪流分配，維持平均 |
| `--seed` | 隨機種子；同一個 seed 產生的 ground truth 完全相同 |
| `--level` | 每種影像干擾（手寫、旋轉、模糊）出現的機率，0 為全部乾淨 |
| `--overwrite` | 覆寫既有輸出；會刪除舊的 `bill-*.png/jpg/pdf` |

輸出資料夾（已列入 `.gitignore`，可隨時重新產生）：

```text
output/
  bill-001.pdf  bill-002.png  bill-003.jpg …
  ground_truth.jsonl   # 每行一張帳單
  manifest.json        # seed、張數、使用的字型
```

### 字型

需要能顯示繁體中文的字型。會依序尋找微軟正黑體、Noto Sans CJK、蘋方；手寫註記優先使用標楷體類字型。可以用 `SYNTH_BILL_FONT`、`SYNTH_BILL_HAND_FONT` 指定字型檔。Ubuntu 可安裝 `fonts-noto-cjk`。

**圖片會因字型不同而略有差異，但 ground truth 只由 seed 決定，與字型無關。**

## Ground truth 格式

```json
{
  "bill_id": "bill-001",
  "file": "bill-001.pdf",
  "fields": {
    "activity_type": "外購電力", "quantity": 2846.0, "unit": "kWh",
    "period_start": "2025-06-01", "period_end": "2025-06-30", "issue_date": "2025-07-10",
    "total_amount": 13162, "document_number": "27-99-7724-41-8",
    "vendor_name": "…", "customer_name": "…", "site_address": "…"
  },
  "meta": {
    "bill_type": "electricity", "layout": "standard", "printed_unit": "度", "date_style": "iso",
    "line_items": [...], "fills": [...], "meter_previous": 637343.0, "meter_current": 640189.0,
    "usage_history": [...], "perturbations": ["unit_alias", "rotation", "blur"], "handwritten_note": null
  }
}
```

- `fields` 是抽取要評分的欄位（`schema.EXTRACTION_FIELDS`）。`activity_type` 與 `unit` 對應 `data/activity_rules.csv`，可直接接到既有的驗證與計算流程。
- `meta` 記錄帳單怎麼畫出來的，用來把準確率依干擾類型拆開分析。
- 加油發票不會印出客戶地址，因此 `site_address` 為 `null`：模型應該回答「沒有」，而不是拿加油站站址充數。

## 涵蓋的困難情境

| 類型 | 內容 | `perturbations` 標記 |
|---|---|---|
| 版面變化 | 電費／天然氣各有標準版與精簡版；油單有單張發票與月結對帳單 | `meta.layout` |
| 單位差異 | `度`、`千瓦小時`、`立方公尺`、`公升`、`Liter`；**天然氣帳單的「度」是 m³，不是 kWh** | `unit_alias` |
| 日期格式 | `2025-06-01`、`2025/06/01`、民國年 `114年06月01日` | `roc_date` |
| 干擾數字 | 上期／本期電表指數、近六期用量圖、基本費與營業稅、繳費期限、發票期別 | （所有版型都有） |
| 彙總 | 月結對帳單要把多筆加油加總，而不是取其中一筆 | `meta.layout = statement` |
| 手寫註記 | 「已核對」「請款 #123」等，位於下方空白處，不會改寫或遮住答案 | `handwriting` |
| 旋轉 | ±2–9 度，模擬手機拍攝 | `rotation` |
| 模糊 | 高斯模糊 | `blur` |
| 壓縮雜訊 | JPEG 品質低於 60 | `jpeg_artifacts` |

## 限制

- 版型由程式繪製，比真實帳單整齊，沒有摺痕、陰影、透視變形或蓋章。
- 只涵蓋四種活動類型與 2025 年（示範係數只有 2025 年）。
- 評估結果只能代表合成資料上的表現，README 會明確標示。

## 測試

```powershell
python -m pytest eval -q
ruff check eval; ruff format --check eval
```

測試檢查：同一個 seed 結果一致、類型平均分配、金額與用量能對帳（明細加總＝總額、電表指數差＝用量、月結明細加總＝總量）、日期順序、單位與 `activity_rules.csv` 一致，以及檔案確實產生。
