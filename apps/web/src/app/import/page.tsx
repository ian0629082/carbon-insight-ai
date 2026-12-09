import type { Metadata } from "next";
import Link from "next/link";

import { PageTitle } from "@/components/page-states";

import { ImportWorkbench } from "./import-workbench";

export const metadata: Metadata = { title: "匯入資料" };

/** Matches public/samples/activity_template.csv, which the API test suite checks. */
const EXAMPLE_ROWS = [
  ["A001", "2025-01-31", "我的公司", "台北辦公室", "行政部", "外購電力", "12500", "kWh"],
  ["A002", "2025-01-31", "我的公司", "台北辦公室", "總務部", "汽油", "85", "L"],
  ["A003", "2025-01-31", "我的公司", "台中工廠", "製造部", "柴油", "320", "L"],
];

const COLUMNS: [name: string, meaning: string][] = [
  ["record_id", "每一列的編號，自己取，不可重複，例如 A001"],
  ["date", "用量所屬的日期，例如帳單的計費迄日；2025-01-31 或 2025/1/31 都可以"],
  ["company", "公司名稱"],
  ["site", "據點，例如台北辦公室、台中工廠"],
  ["department", "部門"],
  ["activity_type", "外購電力、汽油、柴油、天然氣其中之一"],
  ["quantity", "用量，只填數字，不要加千分位逗號"],
  ["unit", "外購電力用 kWh（或「度」），汽油、柴油用 L（或「公升」），天然氣用 m3（或「立方公尺」）"],
];

export default function ImportPage() {
  return (
    <div className="space-y-10">
      <PageTitle
        lead={
          <>
            已經把每月用了多少度電、加了多少公升油整理成表格時，用這裡一次匯入多筆。系統會逐列檢查、依公告係數算出排放量，確認後才寫入。手上只有帳單或發票的話，請改用
            <Link href="/extractions" className="mx-1 font-medium text-ink underline underline-offset-4">
              單據抽取
            </Link>
            。
          </>
        }
      >
        匯入活動資料
      </PageTitle>
      <Guide />
      <ImportWorkbench />
    </div>
  );
}

function Guide() {
  return (
    <section className="max-w-3xl space-y-4 rounded-md border border-rule bg-sheet px-5 py-5">
      <div className="space-y-1">
        <h2 className="text-lg font-semibold">要準備什麼</h2>
        <p className="text-ink-soft">
          一個 CSV 檔，每一列是一筆用量。用 Excel 編輯後「另存新檔」選 CSV 即可，一般 CSV 或 CSV UTF-8
          都能讀。長得像這樣：
        </p>
      </div>
      <div className="overflow-x-auto rounded-md border border-rule-soft">
        <table className="w-full text-left text-sm">
          <thead className="border-b border-rule-soft text-ink-soft">
            <tr>
              {COLUMNS.map(([name]) => (
                <th key={name} className="px-3 py-1.5 font-mono text-xs font-medium">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {EXAMPLE_ROWS.map((row) => (
              <tr key={row[0]} className="border-b border-rule-soft last:border-0">
                {row.map((cell, i) => (
                  <td key={i} className="num px-3 py-1.5 whitespace-nowrap">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <a
        href="/samples/activity_template.csv"
        download="活動資料範本.csv"
        className="inline-block rounded-md border border-ink px-4 py-2 text-sm font-medium hover:bg-ink hover:text-sheet"
      >
        下載範本（可直接用 Excel 開啟）
      </a>
      <details className="text-sm">
        <summary className="cursor-pointer font-medium">每個欄位要填什麼</summary>
        <dl className="mt-3 grid gap-x-4 gap-y-1.5 sm:grid-cols-[9rem_1fr]">
          {COLUMNS.map(([name, meaning]) => (
            <div key={name} className="contents">
              <dt className="font-mono text-xs leading-6">{name}</dt>
              <dd className="text-ink-soft">{meaning}</dd>
            </div>
          ))}
        </dl>
      </details>
    </section>
  );
}
