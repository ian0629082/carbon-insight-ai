import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";

import { DashboardFilters } from "@/components/dashboard-filters";
import { EmissionSummary } from "@/components/emission-summary";
import { ErrorNote, Loading } from "@/components/page-states";
import { MonthlyChart } from "@/components/monthly-chart";
import { TraceTable } from "@/components/trace-table";
import { ApiError, api, type CompanyEmissions } from "@/lib/api";
import { formatPercent, formatTonnes } from "@/lib/format";

export const metadata: Metadata = { title: "排放儀表板" };

export default function CompanyPage({ params, searchParams }: PageProps<"/companies/[id]">) {
  return (
    <div className="space-y-10">
      <Link href="/companies" className="text-sm text-ink-soft underline decoration-rule underline-offset-4">
        所有公司
      </Link>
      <Suspense fallback={<Loading label="正在計算排放量…" />}>
        <Dashboard params={params} searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

type Props = PageProps<"/companies/[id]">;

/** `?year=2025&site=3` → filters; anything that is not a positive integer is ignored. */
function positiveInt(value: string | string[] | undefined) {
  const n = Number(Array.isArray(value) ? value[0] : value);
  return Number.isInteger(n) && n > 0 ? n : undefined;
}

async function Dashboard({ params, searchParams }: Pick<Props, "params" | "searchParams">) {
  const id = Number((await params).id);
  if (!Number.isInteger(id)) notFound();
  const query = await searchParams;
  const year = positiveInt(query.year);
  const siteId = positiveInt(query.site);

  let data: CompanyEmissions;
  try {
    data = await api.companyEmissions(id, { year, siteId });
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) notFound();
    return <ErrorNote message={error instanceof ApiError ? error.message : "無法讀取排放資料。"} />;
  }

  const period = data.monthly.length
    ? `${data.monthly[0].month} 至 ${data.monthly[data.monthly.length - 1].month}`
    : "尚無可計算的資料";
  const recordCount = data.results.length + data.unmatched.length;
  const filtered = Boolean(year || siteId);

  return (
    <>
      <header className="space-y-1">
        <h1 className="text-[clamp(1.6rem,3vw,2rem)] leading-tight font-semibold tracking-tight">
          {data.company.name}
        </h1>
        <p className="num text-ink-soft">
          {period}，{recordCount} 筆活動資料
          {filtered && `（全部 ${data.company.record_count} 筆）`}
        </p>
      </header>

      <DashboardFilters companyId={id} filters={data.filters} />

      {data.unmatched.length > 0 && (
        <p className="rounded-md bg-warn-bg px-4 py-3 text-warn">
          {data.unmatched.length} 筆活動資料找不到對應年度的排放係數，未計入總量。
        </p>
      )}

      {data.kpis ? (
        <>
          <EmissionSummary kpis={data.kpis} byActivity={data.by_activity} results={data.results} />
          <MonthlyChart results={data.results} />
          <div className="grid gap-8 lg:grid-cols-2">
            <Anomalies anomalies={data.anomalies} />
            <Yearly yearly={data.yearly} />
          </div>
          <section className="space-y-3">
            <h2 className="text-lg font-semibold">逐筆計算來源</h2>
            <p className="text-ink-soft">展開任一筆，可看到它的計算公式、係數出處和來源檔案。</p>
            <TraceTable results={data.results} />
          </section>
        </>
      ) : (
        <p className="text-ink-soft">
          {filtered ? "這個篩選條件下沒有可計算排放量的資料，試試其他年度或據點。" : "這家公司目前沒有可計算排放量的資料。"}
        </p>
      )}
    </>
  );
}

function Anomalies({ anomalies }: { anomalies: CompanyEmissions["anomalies"] }) {
  const flagged = anomalies.filter((a) => a.is_anomaly);
  const reason = anomalies[0]?.reason;
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">異常月份</h2>
      {anomalies.length < 3 ? (
        <p className="text-ink-soft">{reason ?? "資料月份不足，無法判定異常。"}</p>
      ) : flagged.length === 0 ? (
        <p className="text-ink-soft">沒有月份偏離平均超過 2 個標準差。</p>
      ) : (
        <ul className="space-y-2">
          {flagged.map((a) => (
            <li key={a.month} className="num rounded-md bg-warn-bg px-4 py-2.5 text-warn">
              {a.month}：{formatTonnes(a.emissions_tco2e)} tCO2e（z = {a.z_score?.toFixed(2)}）
            </li>
          ))}
        </ul>
      )}
      <p className="text-sm text-ink-soft">以每月排放量的 z-score 判定，|z| ≥ 2 視為異常。</p>
    </section>
  );
}

function Yearly({ yearly }: { yearly: CompanyEmissions["yearly"] }) {
  return (
    <section className="space-y-3">
      <h2 className="text-lg font-semibold">年度比較</h2>
      <table className="w-full text-left text-sm">
        <thead className="border-b border-rule text-ink-soft">
          <tr>
            <th className="py-2 font-medium">年度</th>
            <th className="py-2 text-right font-medium">排放量 tCO2e</th>
            <th className="py-2 text-right font-medium">較前一年</th>
          </tr>
        </thead>
        <tbody>
          {yearly.map((y) => (
            <tr key={y.year} className="border-b border-rule-soft last:border-0">
              <td className="num py-2">{y.year}</td>
              <td className="num py-2 text-right">{formatTonnes(y.emissions_tco2e)}</td>
              <td className="num py-2 text-right text-ink-soft">
                {y.change_percent == null ? "—" : `${y.change_percent > 0 ? "+" : ""}${formatPercent(y.change_percent)}`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
