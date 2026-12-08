import type { components } from "@/lib/api-types";
import { formatPercent, formatTonnes, SCOPE_COLOR } from "@/lib/format";

import { Sparkline } from "./sparkline";

type Kpis = components["schemas"]["Kpis"];
type Activity = components["schemas"]["ActivityEmission"];
type Result = components["schemas"]["EmissionResult"];

/** Monthly totals per activity type, on one shared month axis (missing months are 0). */
function monthlyByActivity(results: Result[]) {
  const months = [...new Set(results.map((r) => r.date.slice(0, 7)))].sort();
  const series = new Map<string, number[]>();
  for (const r of results) {
    const values = series.get(r.activity_type) ?? months.map(() => 0);
    values[months.indexOf(r.date.slice(0, 7))] += r.emissions_tco2e;
    series.set(r.activity_type, values);
  }
  return { months, series };
}

/** Total emissions, the Scope 1/2 split, and the ranking of emission sources. */
export function EmissionSummary({
  kpis,
  byActivity,
  results,
}: {
  kpis: Kpis;
  byActivity: Activity[];
  results: Result[];
}) {
  const total = kpis.total_tco2e || 1;
  const { months, series } = monthlyByActivity(results);
  const scopes = [
    { scope: "Scope 1", label: "Scope 1 直接排放", value: kpis.scope1_tco2e },
    { scope: "Scope 2", label: "Scope 2 外購電力", value: kpis.scope2_tco2e },
  ];

  return (
    <section aria-label="排放總覽" className="grid gap-8 lg:grid-cols-[1fr_1fr]">
      <div>
        <p className="text-ink-soft">總排放量</p>
        <p className="num text-[clamp(2.5rem,6vw,3.75rem)] leading-none font-semibold tracking-tight">
          {formatTonnes(kpis.total_tco2e)}
          <span className="ml-2 text-lg font-normal text-ink-soft">tCO2e</span>
        </p>
        <div className="mt-6 flex h-3 gap-0.5" aria-hidden>
          {scopes.map((s) => (
            <div
              key={s.scope}
              className="first:rounded-l-sm last:rounded-r-sm"
              style={{ width: `${(s.value / total) * 100}%`, background: SCOPE_COLOR[s.scope] }}
            />
          ))}
        </div>
        <dl className="mt-3 flex flex-wrap gap-x-8 gap-y-1 text-sm">
          {scopes.map((s) => (
            <div key={s.scope} className="flex items-center gap-2">
              <span aria-hidden className="size-2.5 rounded-sm" style={{ background: SCOPE_COLOR[s.scope] }} />
              <dt className="text-ink-soft">{s.label}</dt>
              <dd className="num">
                {formatTonnes(s.value)}（{formatPercent((s.value / total) * 100)}）
              </dd>
            </div>
          ))}
        </dl>
      </div>

      <div>
        <p className="mb-3 text-ink-soft">排放來源與每月趨勢</p>
        <ul className="divide-y divide-rule-soft">
          {byActivity.map((a) => {
            const share = (a.emissions_tco2e / total) * 100;
            return (
              <li
                key={a.activity_type}
                className="grid grid-cols-[minmax(4rem,1fr)_auto_auto_3.5rem] items-center gap-x-4 py-2 text-sm"
              >
                <span>{a.activity_type}</span>
                <Sparkline
                  values={series.get(a.activity_type) ?? []}
                  months={months}
                  color={SCOPE_COLOR[a.scope]}
                  label={a.activity_type}
                />
                <span className="num text-right">{formatTonnes(a.emissions_tco2e)}</span>
                <span className="num text-right text-ink-soft">{formatPercent(share)}</span>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
