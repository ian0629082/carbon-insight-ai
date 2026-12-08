import type { components } from "./api-types";

type Schemas = components["schemas"];
export type ExtractedField = Schemas["ExtractedField"];
export type ExtractionValues = Schemas["ExtractionValues"];
export type FieldName = keyof ExtractionValues;
export type ExtractionStatus = Schemas["ExtractionSummary"]["status"];

/** Review order: what the calculation needs first, then what identifies the bill. */
export const FIELDS: { name: FieldName; label: string; kind: "text" | "number" | "date" | "activity" | "unit" }[] = [
  { name: "activity_type", label: "活動類型", kind: "activity" },
  { name: "quantity", label: "用量", kind: "number" },
  { name: "unit", label: "單位", kind: "unit" },
  { name: "period_start", label: "計費起日", kind: "date" },
  { name: "period_end", label: "計費迄日", kind: "date" },
  { name: "issue_date", label: "出帳日期", kind: "date" },
  { name: "total_amount", label: "總金額（元）", kind: "number" },
  { name: "document_number", label: "單據號碼", kind: "text" },
  { name: "vendor_name", label: "開立單位", kind: "text" },
  { name: "customer_name", label: "用戶名稱", kind: "text" },
  { name: "site_address", label: "用電／用氣地址", kind: "text" },
];

export const FIELD_LABEL = Object.fromEntries(FIELDS.map((f) => [f.name, f.label])) as Record<string, string>;

export const ACTIVITY_TYPES = ["外購電力", "天然氣", "柴油", "汽油"] as const;
export const UNITS = ["kWh", "m3", "L"] as const;

export type ExtractionOrigin = Schemas["ExtractionSummary"]["origin"];

export const ORIGIN_LABEL: Record<ExtractionOrigin, string> = {
  model: "即時呼叫模型",
  sample: "範例的預先記錄回答",
  reused: "沿用先前的回答",
};

/** Shown when the answer did not come from a model call made for this upload. */
export const ORIGIN_NOTE: Record<ExtractionOrigin, string | null> = {
  model: null,
  sample: "範例單據：使用預先記錄的模型回答，沒有即時呼叫模型；欄位檢查與對帳照常執行。",
  reused: "這個檔案先前抽取過，沿用當時的模型回答，沒有再次呼叫模型；欄位檢查與對帳照常重新執行。",
};

export const DOCUMENT_TYPE_LABEL: Record<string, string> = {
  electricity_bill: "電費單",
  gas_bill: "天然氣帳單",
  fuel_receipt: "加油發票",
  fuel_statement: "加油月結對帳單",
  other: "無法辨識的單據",
};

export const STATUS_LABEL: Record<ExtractionStatus, string> = {
  queued: "排隊中",
  running: "抽取中",
  succeeded: "抽取完成",
  failed: "抽取失敗",
};

export const isPending = (status: ExtractionStatus) => status === "queued" || status === "running";
