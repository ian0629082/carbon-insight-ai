import type { Metadata } from "next";
import { Suspense } from "react";

import { ErrorNote, Loading, PageTitle } from "@/components/page-states";
import { ApiError, api } from "@/lib/api";
import { formatNumber } from "@/lib/format";

export const metadata: Metadata = { title: "排放係數" };

export default function FactorsPage() {
  return (
    <div className="space-y-8">
      <PageTitle lead="計算時依活動類型、單位與活動年度選用係數；同一組合只允許一個係數，避免重複計算。燃料係數由環境部公告的 kg/TJ 係數乘上年度低位熱值與溫暖化潛勢換算，外購電力採經濟部能源署公告的產業電力排碳係數；出處欄列出每個輸入值。">
        排放係數
      </PageTitle>
      <Suspense fallback={<Loading label="正在讀取排放係數…" />}>
        <Factors />
      </Suspense>
    </div>
  );
}

async function Factors() {
  let factors;
  try {
    factors = await api.factors();
  } catch (error) {
    return <ErrorNote message={error instanceof ApiError ? error.message : "無法讀取排放係數。"} />;
  }
  return (
    <div className="overflow-x-auto rounded-md border border-rule bg-sheet">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-rule text-ink-soft">
          <tr>
            <th className="px-4 py-2 font-medium">代碼</th>
            <th className="px-4 py-2 font-medium">活動類型</th>
            <th className="px-4 py-2 font-medium">適用年度</th>
            <th className="px-4 py-2 text-right font-medium">係數</th>
            <th className="px-4 py-2 font-medium">出處</th>
          </tr>
        </thead>
        <tbody>
          {factors.map((f) => (
            <tr key={f.factor_id} className="border-b border-rule-soft last:border-0">
              <td className="num px-4 py-2.5">{f.factor_id}</td>
              <td className="px-4 py-2.5">{f.activity_type}</td>
              <td className="num px-4 py-2.5">{f.valid_year}</td>
              <td className="num px-4 py-2.5 text-right whitespace-nowrap">
                {formatNumber(f.factor_value)} <span className="text-ink-soft">{f.factor_unit}</span>
              </td>
              <td className="max-w-2xl px-4 py-2.5 text-ink-soft">
                {f.source}（{f.version}）
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
