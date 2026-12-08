"use client";

import { useRouter } from "next/navigation";
import { useId, useState, useTransition } from "react";

import type { ExtractionDetail } from "@/lib/api";
import {
  ACTIVITY_TYPES,
  FIELDS,
  UNITS,
  type ExtractedField,
  type ExtractionValues,
  type FieldName,
} from "@/lib/extraction";

import { confirmBill } from "../actions";

const percent = (value: number) => `${Math.round(value * 100)}%`;
const toText = (value: ExtractedField["value"] | undefined) => (value === null || value === undefined ? "" : String(value));

type Props = { extraction: ExtractionDetail; companies: string[] };

export function ReviewForm({ extraction, companies }: Props) {
  const router = useRouter();
  const fields = extraction.fields ?? {};
  const flagged = FIELDS.filter((f) => fields[f.name]?.needs_review).map((f) => f.name);

  const [values, setValues] = useState<Record<FieldName, string>>(
    () => Object.fromEntries(FIELDS.map((f) => [f.name, toText(fields[f.name]?.value)])) as Record<FieldName, string>,
  );
  const [checked, setChecked] = useState<Set<FieldName>>(new Set());
  const [company, setCompany] = useState("");
  const [site, setSite] = useState("");
  const [department, setDepartment] = useState("");
  const [recordId, setRecordId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  const remaining = flagged.filter((name) => !checked.has(name));
  const ready = remaining.length === 0 && company.trim() && site.trim() && department.trim();

  function edit(name: FieldName, value: string) {
    setValues((prev) => ({ ...prev, [name]: value }));
    setChecked((prev) => new Set(prev).add(name)); // editing a field counts as checking it
  }

  function toggle(name: FieldName) {
    setChecked((prev) => {
      const next = new Set(prev);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  }

  function parsed(): ExtractionValues | string {
    const out: Record<string, string | number | null> = {};
    for (const field of FIELDS) {
      const text = values[field.name].trim();
      if (!text) {
        out[field.name] = null;
      } else if (field.kind === "number") {
        const number = Number(text.replaceAll(",", ""));
        if (!Number.isFinite(number)) return `「${field.label}」必須是數字`;
        out[field.name] = number;
      } else {
        out[field.name] = text;
      }
    }
    return out as ExtractionValues;
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    const result = parsed();
    if (typeof result === "string") {
      setError(result);
      return;
    }
    startTransition(async () => {
      const response = await confirmBill(extraction.id, {
        values: result,
        company,
        site,
        department,
        record_id: recordId.trim() || null,
      });
      if (response.ok) {
        router.refresh();
      } else {
        setError(response.error);
      }
    });
  }

  return (
    <form onSubmit={submit} className="space-y-8">
      {extraction.document_type === "other" ? (
        <p className="rounded-md bg-warn-bg px-4 py-3 text-warn">
          AI 判斷這不是支援的單據（電費單、天然氣帳單、加油單據），所以沒有填入任何欄位。請確認上傳的檔案；若確實是帳單，可以對照原始檔案手動填寫。
        </p>
      ) : flagged.length > 0 ? (
        <p className="rounded-md bg-warn-bg px-4 py-3 text-warn">
          {flagged.length} 個欄位信心偏低或對帳不符，請對照左側原始單據逐一核對。修改欄位或勾選「已核對」後才能寫入。
        </p>
      ) : (
        <p className="rounded-md bg-ok-bg px-4 py-3 text-ok">所有欄位都通過檢查，仍請快速對照原始單據後再寫入。</p>
      )}

      <fieldset className="space-y-3">
        <legend className="mb-2 font-semibold">抽取結果</legend>
        {FIELDS.map((field) => (
          <FieldRow
            key={field.name}
            field={field}
            result={fields[field.name]}
            value={values[field.name]}
            checked={checked.has(field.name)}
            onChange={(value) => edit(field.name, value)}
            onToggle={() => toggle(field.name)}
          />
        ))}
      </fieldset>

      <fieldset className="space-y-3">
        <legend className="mb-2 font-semibold">寫入到</legend>
        <p className="text-sm text-ink-soft">單據上的用戶名稱不一定等於盤查用的公司與據點名稱，請自行指定。</p>
        <datalist id="company-options">
          {companies.map((name) => (
            <option key={name} value={name} />
          ))}
        </datalist>
        <div className="grid gap-3 sm:grid-cols-3">
          <TextInput label="公司" value={company} onChange={setCompany} list="company-options" required />
          <TextInput label="據點" value={site} onChange={setSite} required />
          <TextInput label="部門" value={department} onChange={setDepartment} required />
        </div>
        <TextInput
          label="活動資料編號（選填）"
          value={recordId}
          onChange={setRecordId}
          placeholder={values.document_number || `BILL-${extraction.id}`}
        />
      </fieldset>

      {error && (
        <p role="alert" className="rounded-md bg-error-bg px-4 py-3 text-error">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-4">
        <button
          type="submit"
          disabled={!ready || pending}
          className="rounded-md bg-ink px-5 py-2.5 font-medium text-sheet hover:bg-ink/90 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {pending ? "寫入中…" : "確認並寫入活動資料"}
        </button>
        {remaining.length > 0 && (
          <span className="text-sm text-warn">還有 {remaining.length} 個欄位待核對</span>
        )}
      </div>
    </form>
  );
}

function FieldRow({
  field,
  result,
  value,
  checked,
  onChange,
  onToggle,
}: {
  field: (typeof FIELDS)[number];
  result: ExtractedField | undefined;
  value: string;
  checked: boolean;
  onChange: (value: string) => void;
  onToggle: () => void;
}) {
  const id = `field-${field.name}`;
  const flagged = Boolean(result?.needs_review);
  const original = toText(result?.value);
  const edited = value.trim() !== original;

  return (
    <div
      className={`rounded-md border px-4 py-3 ${
        flagged && !checked ? "border-warn/50 bg-warn-bg" : "border-rule bg-sheet"
      }`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <label htmlFor={id} className="font-medium">
          {field.label}
        </label>
        {result && (
          <span className={`num text-sm ${flagged ? "text-warn" : "text-ink-soft"}`}>
            信心 {percent(result.confidence)}
            {result.confidence !== result.model_confidence && `（模型自評 ${percent(result.model_confidence)}）`}
          </span>
        )}
      </div>
      <div className="mt-2">
        <Input id={id} kind={field.kind} value={value} onChange={onChange} />
      </div>
      {result?.issues.map((issue) => (
        <p key={issue} className="mt-1.5 text-sm text-warn">
          ⚠ {issue}
        </p>
      ))}
      <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-sm text-ink-soft">
        <span>
          {result?.evidence ? `單據原文：「${result.evidence}」` : result?.value === null ? "模型判斷單據上沒有這個欄位" : ""}
          {edited && <span className="ml-2 text-ink">（已修改，原值：{original || "空白"}）</span>}
        </span>
        {flagged && (
          <label className="flex items-center gap-1.5 text-ink">
            <input type="checkbox" checked={checked} onChange={onToggle} className="size-4 accent-ink" />
            已核對
          </label>
        )}
      </div>
    </div>
  );
}

function Input({
  id,
  kind,
  value,
  onChange,
}: {
  id: string;
  kind: (typeof FIELDS)[number]["kind"];
  value: string;
  onChange: (value: string) => void;
}) {
  const className = "w-full rounded border border-rule bg-sheet px-3 py-1.5";
  if (kind === "activity" || kind === "unit") {
    const options: readonly string[] = kind === "activity" ? ACTIVITY_TYPES : UNITS;
    // Keep an unexpected model value visible so the reviewer sees what was read.
    const all = value && !options.includes(value) ? [...options, value] : options;
    return (
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)} className={className}>
        <option value="">（無）</option>
        {all.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    );
  }
  return (
    <input
      id={id}
      type={kind === "date" ? "date" : "text"}
      inputMode={kind === "number" ? "decimal" : undefined}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      className={`${className} ${kind === "number" ? "num" : ""}`}
    />
  );
}

function TextInput({
  label,
  value,
  onChange,
  ...rest
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  list?: string;
  required?: boolean;
  placeholder?: string;
}) {
  const id = useId();
  return (
    <div className="space-y-1">
      <label htmlFor={id} className="block text-sm text-ink-soft">
        {label}
      </label>
      <input
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full rounded border border-rule bg-sheet px-3 py-1.5"
        {...rest}
      />
    </div>
  );
}
