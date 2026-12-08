import type { components } from "@/lib/api-types";
import { formatPercent, formatTonnes, SCOPE_COLOR } from "@/lib/format";

type Kpis = components["schemas"]["Kpis"];
type Activity = components["schemas"]["ActivityEmission"];

/** Total emissions, the Scope 1/2 split, and the ranking of emission sources. */
export function EmissionSummary({ kpis, byActivity }: { kpis: Kpis; byActivity: Activity[] }) {
  const total = kpis.total_tco2e || 1;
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
        <p className="mb-3 text-ink-soft">排放來源</p>
        <ul className="space-y-2.5">
          {byActivity.map((a) => {
            const share = (a.emissions_tco2e / total) * 100;
            return (
              <li key={a.activity_type} className="grid grid-cols-[6rem_1fr_auto] items-center gap-3 text-sm">
                <span>{a.activity_type}</span>
                <span className="h-2 rounded-r-sm bg-rule-soft">
                  <span
                    className="block h-full rounded-r-sm"
                    style={{ width: `${share}%`, background: SCOPE_COLOR[a.scope] }}
                  />
                </span>
                <span className="num w-36 text-right">
                  {formatTonnes(a.emissions_tco2e)}
                  <span className="text-ink-soft">（{formatPercent(share)}）</span>
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </section>
  );
}
