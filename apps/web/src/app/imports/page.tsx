import type { Metadata } from "next";
import { Suspense } from "react";

import { EmptyNote, ErrorNote, Loading, PageTitle } from "@/components/page-states";
import { ApiError, api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";

export const metadata: Metadata = { title: "匯入紀錄" };

export default function ImportsPage() {
  return (
    <div className="space-y-8">
      <PageTitle lead="每次上傳都是一個批次。每筆活動資料都記得自己來自哪個批次，排放量因此能追溯到原始檔案。">
        匯入紀錄
      </PageTitle>
      <Suspense fallback={<Loading label="正在讀取匯入紀錄…" />}>
        <Batches />
      </Suspense>
    </div>
  );
}

async function Batches() {
  let batches;
  try {
    batches = await api.imports();
  } catch (error) {
    return <ErrorNote message={error instanceof ApiError ? error.message : "無法讀取匯入紀錄。"} />;
  }
  if (batches.length === 0) {
    return (
      <EmptyNote>
        <p>還沒有任何匯入紀錄。</p>
      </EmptyNote>
    );
  }
  return (
    <div className="overflow-x-auto rounded-md border border-rule bg-sheet">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-rule text-ink-soft">
          <tr>
            <th className="px-4 py-2 font-medium">批次</th>
            <th className="px-4 py-2 font-medium">檔案</th>
            <th className="px-4 py-2 font-medium">時間</th>
            <th className="px-4 py-2 text-right font-medium">原始筆數</th>
            <th className="px-4 py-2 text-right font-medium">已匯入</th>
            <th className="px-4 py-2 text-right font-medium">驗證錯誤</th>
            <th className="px-4 py-2 text-right font-medium">重複略過</th>
          </tr>
        </thead>
        <tbody>
          {batches.map((b) => (
            <tr
              key={b.id}
              id={`batch-${b.id}`}
              className="border-b border-rule-soft last:border-0 target:bg-warn-bg"
            >
              <td className="num px-4 py-2.5">#{b.id}</td>
              <td className="px-4 py-2.5">{b.filename}</td>
              <td className="num px-4 py-2.5 whitespace-nowrap text-ink-soft">{formatDateTime(b.created_at)}</td>
              <td className="num px-4 py-2.5 text-right">{b.source_rows}</td>
              <td className="num px-4 py-2.5 text-right font-medium">{b.imported_rows}</td>
              <td className={`num px-4 py-2.5 text-right ${b.invalid_rows ? "text-error" : "text-ink-soft"}`}>
                {b.invalid_rows}
              </td>
              <td className="num px-4 py-2.5 text-right text-ink-soft">{b.duplicate_rows}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
