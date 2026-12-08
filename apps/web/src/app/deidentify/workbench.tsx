"use client";

import { useState, useTransition } from "react";

import { FilePicker } from "@/components/file-picker";
import type { components } from "@/lib/api-types";
import { formatTonnes } from "@/lib/format";

import { deidentifyCsv } from "../actions";

type Result = components["schemas"]["DeidentifyResponse"];

const SAMPLES = [{ file: "manual_test_deidentification.csv", label: "含個資的活動資料" }];

export function DeidentifyWorkbench() {
  const [file, setFile] = useState<File | null>(null);
  const [retained, setRetained] = useState<string[]>([]);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function choose(next: File | null) {
    setFile(next);
    setRetained([]);
    setResult(null);
    setError(null);
  }

  function run(keep: string[]) {
    const form = new FormData();
    if (file) form.set("file", file);
    for (const column of keep) form.append("retained_free_text", column);
    startTransition(async () => {
      const response = await deidentifyCsv(form);
      setError(response.ok ? null : response.error);
      setResult(response.ok ? response.data : null);
    });
  }

  function toggle(column: string) {
    const next = retained.includes(column) ? retained.filter((c) => c !== column) : [...retained, column];
    setRetained(next);
    run(next);
  }

  function download() {
    if (!result) return;
    // BOM so Excel opens the Chinese text correctly.
    const blob = new Blob(["﻿", result.csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "deidentified_activity_data.csv";
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-10">
      <div className="max-w-2xl space-y-4">
        <FilePicker file={file} onChange={choose} samples={SAMPLES} disabled={pending} />
        <button
          type="button"
          onClick={() => run(retained)}
          disabled={!file || pending}
          className="rounded-md bg-ink px-5 py-2.5 font-medium text-sheet hover:bg-ink/90 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {pending ? "處理中…" : "產生去識別檔案"}
        </button>
        {error && (
          <p role="alert" className="rounded-md bg-error-bg px-4 py-3 text-error">
            {error}
          </p>
        )}
      </div>

      {result && (
        <div className="space-y-10">
          <TotalsCheck result={result} />

          <section className="grid gap-8 md:grid-cols-2">
            <div className="space-y-3">
              <h2 className="text-lg font-semibold">已處理的欄位</h2>
              <dl className="space-y-2 text-sm">
                {result.removed_columns.map((c) => (
                  <Row key={c} column={c} action="已移除" />
                ))}
                {Object.entries(result.transformed_columns).map(([c, how]) => (
                  <Row key={c} column={c} action={how} />
                ))}
              </dl>
            </div>

            <div className="space-y-3">
              <h2 className="text-lg font-semibold">自由文字欄位</h2>
              {result.detected_free_text.length === 0 ? (
                <p className="text-ink-soft">沒有偵測到備註、說明之類的自由文字欄位。</p>
              ) : (
                <>
                  <p className="text-sm text-ink-soft">
                    自由文字可能夾帶個資，預設會移除。若確定內容安全，可以勾選保留。
                  </p>
                  <fieldset className="space-y-2" disabled={pending}>
                    <legend className="sr-only">選擇要保留的自由文字欄位</legend>
                    {result.detected_free_text.map((column) => {
                      const risk = result.free_text_risks[column] ?? 0;
                      return (
                        <label key={column} className="flex items-start gap-3 text-sm">
                          <input
                            type="checkbox"
                            checked={retained.includes(column)}
                            onChange={() => toggle(column)}
                            className="mt-1 size-4 accent-ink"
                          />
                          <span>
                            保留 <code className="font-medium">{column}</code>
                            {risk > 0 && (
                              <span className="mt-0.5 block text-warn">
                                有 {risk} 筆內容疑似包含 Email 或電話號碼
                              </span>
                            )}
                          </span>
                        </label>
                      );
                    })}
                  </fieldset>
                </>
              )}
            </div>
          </section>

          <section className="space-y-3">
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <h2 className="text-lg font-semibold">預覽（前 {result.preview.length} 筆）</h2>
              <button
                type="button"
                onClick={download}
                className="rounded-md bg-ink px-5 py-2.5 font-medium text-sheet hover:bg-ink/90"
              >
                下載去識別 CSV
              </button>
            </div>
            <Preview rows={result.preview} />
          </section>
        </div>
      )}
    </div>
  );
}

function Row({ column, action }: { column: string; action: string }) {
  return (
    <div className="grid grid-cols-[10rem_1fr] gap-3 border-b border-rule-soft pb-2">
      <dt>
        <code>{column}</code>
      </dt>
      <dd className="text-ink-soft">{action}</dd>
    </div>
  );
}

function TotalsCheck({ result }: { result: Result }) {
  const { original_total_tco2e: before, deidentified_total_tco2e: after } = result;
  if (before == null || after == null) {
    return (
      <p className="rounded-md bg-warn-bg px-4 py-3 text-warn">
        無法比對排放總量：資料有驗證錯誤或缺少對應係數（{result.validation_issue_count} 個問題）。
      </p>
    );
  }
  const same = Math.abs(before - after) < 1e-9;
  return (
    <p role="status" className={`num rounded-md px-4 py-3 ${same ? "bg-ok-bg text-ok" : "bg-error-bg text-error"}`}>
      {same
        ? `排放總量一致：去識別前後都是 ${formatTonnes(before)} tCO2e，檔案仍可用於計算。`
        : `排放總量不一致：去識別前 ${formatTonnes(before)}，去識別後 ${formatTonnes(after)} tCO2e。`}
    </p>
  );
}

function Preview({ rows }: { rows: Result["preview"] }) {
  const columns = rows.length ? Object.keys(rows[0]) : [];
  return (
    <div className="overflow-x-auto rounded-md border border-rule bg-sheet">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-rule text-ink-soft">
          <tr>
            {columns.map((c) => (
              <th key={c} className="px-3 py-2 font-medium whitespace-nowrap">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-b border-rule-soft last:border-0">
              {columns.map((c) => (
                <td key={c} className="num max-w-56 truncate px-3 py-2 whitespace-nowrap" title={String(row[c] ?? "")}>
                  {String(row[c] ?? "")}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
