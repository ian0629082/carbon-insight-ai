"use client";

import Link from "next/link";
import { Fragment, useState } from "react";

import type { components } from "@/lib/api-types";
import { formatDate, formatNumber, formatTonnes, SCOPE_COLOR } from "@/lib/format";

type Result = components["schemas"]["EmissionResult"];

/**
 * The traceability view: every emission figure can be opened to show how it was
 * produced (quantity × factor), where the factor comes from, and which upload
 * the activity record arrived in.
 */
export function TraceTable({ results }: { results: Result[] }) {
  const [open, setOpen] = useState<string | null>(null);

  return (
    <div className="overflow-x-auto rounded-md border border-rule bg-sheet">
      <table className="w-full text-left text-sm">
        <caption className="sr-only">各筆活動資料的排放量與計算來源</caption>
        <thead className="border-b border-rule text-ink-soft">
          <tr>
            <th className="px-4 py-2 font-medium">日期</th>
            <th className="px-4 py-2 font-medium">據點／部門</th>
            <th className="px-4 py-2 font-medium">活動</th>
            <th className="px-4 py-2 text-right font-medium">排放量 tCO2e</th>
            <th className="px-4 py-2">
              <span className="sr-only">計算來源</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {results.map((row) => {
            const key = `${row.import_batch_id ?? "preview"}-${row.record_id}`;
            const isOpen = open === key;
            const panelId = `trace-${key}`;
            return (
              <Fragment key={key}>
                <tr className={`border-b border-rule-soft ${isOpen ? "bg-paper" : ""}`}>
                  <td className="num px-4 py-2.5 whitespace-nowrap">{formatDate(row.date)}</td>
                  <td className="px-4 py-2.5 whitespace-nowrap">
                    {row.site}
                    <span className="text-ink-soft">／{row.department}</span>
                  </td>
                  <td className="px-4 py-2.5 whitespace-nowrap">
                    <span className="inline-flex items-center gap-2">
                      <span
                        aria-hidden
                        className="size-2.5 rounded-full"
                        style={{ background: SCOPE_COLOR[row.scope] }}
                      />
                      {row.activity_type}
                      <span className="text-ink-soft">{row.scope}</span>
                    </span>
                  </td>
                  <td className="num px-4 py-2.5 text-right font-medium">{formatTonnes(row.emissions_tco2e)}</td>
                  <td className="px-4 py-2.5 text-right">
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      aria-controls={panelId}
                      onClick={() => setOpen(isOpen ? null : key)}
                      className="whitespace-nowrap text-ink-soft underline decoration-rule underline-offset-4 hover:text-ink"
                    >
                      {isOpen ? "收合" : "計算來源"}
                    </button>
                  </td>
                </tr>
                {isOpen && (
                  <tr id={panelId} className="border-b border-rule bg-paper">
                    <td colSpan={5} className="px-4 pt-1 pb-5">
                      <Trace row={row} />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function Trace({ row }: { row: Result }) {
  const kg = row.quantity * row.factor_value;
  return (
    <div className="space-y-4">
      <p className="num flex flex-wrap items-baseline gap-x-3 gap-y-1 text-[clamp(1.05rem,2.2vw,1.4rem)] leading-snug">
        <Term value={formatNumber(row.quantity)} unit={row.unit} note="活動數據" />
        <span className="text-ink-soft">×</span>
        <Term value={formatNumber(row.factor_value)} unit={row.factor_unit} note={`係數 ${row.factor_id}`} />
        <span className="text-ink-soft">=</span>
        <Term value={formatNumber(kg)} unit="kgCO2e" note="÷ 1,000" />
        <span className="text-ink-soft">=</span>
        <Term value={formatTonnes(row.emissions_tco2e)} unit="tCO2e" note={row.scope} strong />
      </p>
      <dl className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-3">
        <div>
          <dt className="text-ink-soft">活動資料</dt>
          <dd>
            紀錄 {String(row.record_id)}，{row.company}
          </dd>
        </div>
        <div>
          <dt className="text-ink-soft">係數出處</dt>
          <dd>
            {row.source}（{String(row.version)}）
          </dd>
        </div>
        <div>
          <dt className="text-ink-soft">來源檔案</dt>
          <dd>
            {row.import_batch_id ? (
              <Link href={`/imports#batch-${row.import_batch_id}`} className="underline underline-offset-4">
                匯入批次 #{row.import_batch_id}
              </Link>
            ) : (
              "試算中，尚未匯入"
            )}
          </dd>
        </div>
      </dl>
    </div>
  );
}

function Term({ value, unit, note, strong }: { value: string; unit: string; note: string; strong?: boolean }) {
  return (
    <span className="inline-flex flex-col">
      <span className={strong ? "font-semibold" : ""}>
        {value} <span className="text-[0.7em] text-ink-soft">{unit}</span>
      </span>
      <span className="text-xs text-ink-soft">{note}</span>
    </span>
  );
}
