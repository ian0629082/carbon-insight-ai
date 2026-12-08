import { STATUS_LABEL, type ExtractionStatus } from "@/lib/extraction";

type Props = {
  status: ExtractionStatus;
  needsReview: boolean | null;
  reviewFields: string[];
  reviewed?: boolean;
};

/** One label for where a bill is in the flow: extracting → needs review → confirmed. */
export function StatusBadge({ status, needsReview, reviewFields, reviewed }: Props) {
  let tone = "bg-rule-soft text-ink-soft";
  let label: string = STATUS_LABEL[status];
  if (status === "failed") {
    tone = "bg-error-bg text-error";
  } else if (reviewed) {
    tone = "bg-ok-bg text-ok";
    label = "已確認寫入";
  } else if (status === "succeeded") {
    tone = needsReview ? "bg-warn-bg text-warn" : "bg-ok-bg text-ok";
    label = needsReview ? `待確認：${reviewFields.length} 個欄位需核對` : "待確認：無異常欄位";
  }
  return <span className={`inline-block rounded px-2 py-0.5 text-sm whitespace-nowrap ${tone}`}>{label}</span>;
}
