"use client";

import Link from "next/link";
import { useState, useTransition } from "react";

import { EmissionSummary } from "@/components/emission-summary";
import { FilePicker } from "@/components/file-picker";
import { IssuesTable } from "@/components/issues-table";
import { MonthlyChart } from "@/components/monthly-chart";
import { TraceTable } from "@/components/trace-table";
import type { components } from "@/lib/api-types";
import { formatPercent } from "@/lib/format";

import { importCsv, previewCsv } from "../actions";

type Preview = components["schemas"]["CalculationResponse"];
type Imported = components["schemas"]["ImportResponse"];

const SAMPLES = [
  { file: "sample_valid.csv", label: "正確資料" },
  { file: "manual_test_with_errors.csv", label: "含錯誤的資料" },
];

export function ImportWorkbench() {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [imported, setImported] = useState<Imported | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function choose(next: File | null) {
    setFile(next);
    setPreview(null);
    setImported(null);
    setError(null);
  }

  function form() {
    const data = new FormData();
    if (file) data.set("file", file);
    return data;
  }

  function check() {
    startTransition(async () => {
      const result = await previewCsv(form());
      setError(result.ok ? null : result.error);
      setPreview(result.ok ? result.data : null);
    });
  }

  function save() {
    startTransition(async () => {
      const result = await importCsv(form());
      setError(result.ok ? null : result.error);
      setImported(result.ok ? result.data : null);
    });
  }

  const usable = preview ? preview.quality.valid_records : 0;

  return (
    <div className="space-y-12">
      <Step n={1} title="選擇檔案">
        <FilePicker file={file} onChange={choose} samples={SAMPLES} disabled={pending} />
      </Step>

      <Step n={2} title="檢查並試算" muted={!file}>
        <p className="text-ink-soft">試算不會儲存任何資料。有錯誤的列會被排除，其餘照常計算。</p>
        <button
          type="button"
          onClick={check}
          disabled={!file || pending}
          className="rounded-md bg-ink px-5 py-2.5 font-medium text-sheet hover:bg-ink/90 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {pending && !preview ? "檢查中…" : "檢查並試算"}
        </button>
        {error && (
          <p role="alert" className="rounded-md bg-error-bg px-4 py-3 text-error">
            {error}
          </p>
        )}
        {preview && <PreviewResult preview={preview} />}
      </Step>

      <Step n={3} title="寫入資料庫" muted={!preview || usable === 0}>
        {imported?.batch ? (
          <div role="status" className="space-y-2 rounded-md bg-ok-bg px-5 py-4">
            <p className="font-medium text-ok">
              已匯入 {imported.batch.imported_rows} 筆，批次 #{imported.batch.id}
            </p>
            <p className="text-sm">
              {imported.batch.invalid_rows > 0 && `${imported.batch.invalid_rows} 筆因驗證錯誤未匯入。`}
              {imported.batch.duplicate_rows > 0 &&
                `${imported.batch.duplicate_rows} 筆紀錄編號已存在，已略過：${imported.duplicates.join("、")}。`}
            </p>
            <Link href="/companies" className="inline-block font-medium underline underline-offset-4">
              查看排放儀表板
            </Link>
          </div>
        ) : (
          <>
            <p className="text-ink-soft">
              {preview && usable > 0
                ? `將寫入 ${usable} 筆通過檢查的資料。同一公司已存在的紀錄編號會略過，不會覆蓋。`
                : "完成檢查且至少有一筆資料通過後即可寫入。"}
            </p>
            <button
              type="button"
              onClick={save}
              disabled={!preview || usable === 0 || pending}
              className="rounded-md border border-ink px-5 py-2.5 font-medium hover:bg-ink hover:text-sheet disabled:cursor-not-allowed disabled:opacity-40"
            >
              {pending && preview ? "寫入中…" : `寫入 ${usable} 筆資料`}
            </button>
          </>
        )}
      </Step>
    </div>
  );
}

function Step({ n, title, muted, children }: { n: number; title: string; muted?: boolean; children: React.ReactNode }) {
  return (
    <section className={`grid gap-4 md:grid-cols-[2.5rem_1fr] ${muted ? "opacity-60" : ""}`}>
      <span aria-hidden className="num text-2xl leading-none font-semibold text-ink-soft">
        {n}
      </span>
      <div className="space-y-4">
        <h2 className="text-lg font-semibold">{title}</h2>
        {children}
      </div>
    </section>
  );
}

function PreviewResult({ preview }: { preview: Preview }) {
  const { quality, issues } = preview;
  if (preview.file_error) {
    return (
      <div className="space-y-3">
        <p role="alert" className="rounded-md bg-error-bg px-4 py-3 text-error">
          檔案缺少必要欄位，無法計算。請補上欄位後重新選擇檔案。
        </p>
        <IssuesTable issues={issues} />
      </div>
    );
  }
  return (
    <div className="space-y-8">
      <p className="num">
        共 {quality.total_records} 筆，
        <span className="text-ok">{quality.valid_records} 筆可計算</span>
        {quality.error_records > 0 && <span className="text-error">，{quality.error_records} 筆有錯誤</span>}
        <span className="text-ink-soft">（資料品質 {formatPercent(quality.quality_rate)}）</span>
      </p>
      {issues.length > 0 && <IssuesTable issues={issues} />}
      {preview.unmatched.length > 0 && (
        <p className="rounded-md bg-warn-bg px-4 py-3 text-warn">
          {preview.unmatched.length} 筆找不到對應年度的排放係數，未計入排放量：
          {preview.unmatched.map((u) => String(u.record_id)).join("、")}
        </p>
      )}
      {preview.kpis && (
        <>
          <EmissionSummary kpis={preview.kpis} byActivity={preview.by_activity} results={preview.results} />
          <MonthlyChart results={preview.results} />
          <TraceTable results={preview.results} />
        </>
      )}
    </div>
  );
}
