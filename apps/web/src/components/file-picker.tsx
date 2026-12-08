"use client";

import { useId } from "react";

export type Sample = { file: string; label: string };

/** A CSV file input plus one-click sample files (served from /public/samples). */
export function FilePicker({
  file,
  onChange,
  samples,
  disabled,
}: {
  file: File | null;
  onChange: (file: File | null) => void;
  samples: Sample[];
  disabled?: boolean;
}) {
  const id = useId();

  async function loadSample(sample: Sample) {
    const response = await fetch(`/samples/${sample.file}`);
    const blob = await response.blob();
    onChange(new File([blob], sample.file, { type: "text/csv" }));
  }

  return (
    <div className="space-y-3">
      <label
        htmlFor={id}
        className="flex cursor-pointer flex-col gap-1 rounded-md border border-dashed border-rule bg-sheet px-5 py-6 hover:border-ink-soft has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-focus"
      >
        <span className="font-medium">{file ? file.name : "選擇 CSV 檔案"}</span>
        <span className="text-sm text-ink-soft">
          {file
            ? `${(file.size / 1024).toFixed(1)} KB，點擊可換一個檔案`
            : "欄位需包含 record_id、date、company、site、department、activity_type、quantity、unit"}
        </span>
        <input
          id={id}
          type="file"
          accept=".csv,text/csv"
          className="sr-only"
          disabled={disabled}
          onChange={(event) => onChange(event.target.files?.[0] ?? null)}
        />
      </label>
      <p className="text-sm text-ink-soft">
        沒有資料？試試範例：
        {samples.map((sample, index) => (
          <span key={sample.file}>
            {index > 0 && "、"}
            <button
              type="button"
              disabled={disabled}
              onClick={() => loadSample(sample)}
              className="text-ink underline decoration-rule underline-offset-4 hover:decoration-ink"
            >
              {sample.label}
            </button>
          </span>
        ))}
      </p>
    </div>
  );
}
