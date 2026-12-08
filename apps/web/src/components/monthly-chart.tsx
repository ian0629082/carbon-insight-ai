"use client";

import { useMemo, useState } from "react";

import type { components } from "@/lib/api-types";
import { formatTonnes, SCOPE_COLOR } from "@/lib/format";

type Result = components["schemas"]["EmissionResult"];
const SCOPES = ["Scope 1", "Scope 2"] as const;

type Month = { month: string; values: Record<string, number>; total: number };

function byMonth(results: Result[]): Month[] {
  const map = new Map<string, Month>();
  for (const row of results) {
    const month = row.date.slice(0, 7);
    const entry = map.get(month) ?? { month, values: {}, total: 0 };
    entry.values[row.scope] = (entry.values[row.scope] ?? 0) + row.emissions_tco2e;
    entry.total += row.emissions_tco2e;
    map.set(month, entry);
  }
  return [...map.values()].sort((a, b) => a.month.localeCompare(b.month));
}

function niceMax(value: number) {
  if (value <= 0) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 2.5, 5, 10].find((s) => s * magnitude >= value / 4)! * magnitude;
  return Math.ceil(value / step) * step;
}

/** Monthly emissions stacked by scope, with a hover/focus tooltip and a table view. */
export function MonthlyChart({ results }: { results: Result[] }) {
  const months = useMemo(() => byMonth(results), [results]);
  const [active, setActive] = useState<number | null>(null);
  const [asTable, setAsTable] = useState(false);

  const max = niceMax(Math.max(...months.map((m) => m.total), 0));
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => t * max);
  const W = 720;
  const H = 260;
  const pad = { top: 12, right: 8, bottom: 28, left: 52 };
  const plotW = W - pad.left - pad.right;
  const plotH = H - pad.top - pad.bottom;
  const slot = plotW / Math.max(months.length, 1);
  const barW = Math.min(36, slot * 0.5);
  const y = (v: number) => pad.top + plotH - (v / max) * plotH;

  return (
    <figure className="rounded-md border border-rule bg-sheet p-5">
      <figcaption className="mb-4 flex flex-wrap items-baseline justify-between gap-3">
        <span className="font-medium">每月排放量（tCO2e）</span>
        <span className="flex items-center gap-5 text-sm text-ink-soft">
          {SCOPES.map((scope) => (
            <span key={scope} className="inline-flex items-center gap-1.5">
              <span aria-hidden className="size-2.5 rounded-sm" style={{ background: SCOPE_COLOR[scope] }} />
              {scope === "Scope 1" ? "Scope 1 直接排放" : "Scope 2 外購電力"}
            </span>
          ))}
          <button
            type="button"
            onClick={() => setAsTable(!asTable)}
            className="underline decoration-rule underline-offset-4 hover:text-ink"
          >
            {asTable ? "以圖表檢視" : "以表格檢視"}
          </button>
        </span>
      </figcaption>

      {asTable ? (
        <table className="w-full text-left text-sm">
          <thead className="border-b border-rule text-ink-soft">
            <tr>
              <th className="py-2 font-medium">月份</th>
              {SCOPES.map((s) => (
                <th key={s} className="py-2 text-right font-medium">
                  {s}
                </th>
              ))}
              <th className="py-2 text-right font-medium">合計</th>
            </tr>
          </thead>
          <tbody>
            {months.map((m) => (
              <tr key={m.month} className="border-b border-rule-soft last:border-0">
                <td className="num py-2">{m.month}</td>
                {SCOPES.map((s) => (
                  <td key={s} className="num py-2 text-right">
                    {formatTonnes(m.values[s] ?? 0)}
                  </td>
                ))}
                <td className="num py-2 text-right font-medium">{formatTonnes(m.total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="relative">
          <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label="每月排放量長條圖">
            {ticks.map((t) => (
              <g key={t}>
                <line x1={pad.left} x2={W - pad.right} y1={y(t)} y2={y(t)} stroke="var(--color-rule-soft)" />
                <text x={pad.left - 8} y={y(t) + 4} textAnchor="end" fontSize="11" fill="var(--color-ink-soft)">
                  {formatTonnes(t).replace(/\.00$/, "")}
                </text>
              </g>
            ))}
            {months.map((m, i) => {
              const cx = pad.left + slot * i + slot / 2;
              let base = 0;
              const present = SCOPES.filter((s) => (m.values[s] ?? 0) > 0);
              return (
                <g
                  key={m.month}
                  tabIndex={0}
                  role="button"
                  aria-label={`${m.month}：合計 ${formatTonnes(m.total)} tCO2e`}
                  onMouseEnter={() => setActive(i)}
                  onMouseLeave={() => setActive(null)}
                  onFocus={() => setActive(i)}
                  onBlur={() => setActive(null)}
                  className="outline-none"
                >
                  {/* Hit target wider than the bar. */}
                  <rect x={cx - slot / 2} y={pad.top} width={slot} height={plotH} fill="transparent" />
                  {active === i && (
                    <rect
                      x={cx - slot / 2 + 4}
                      y={pad.top}
                      width={slot - 8}
                      height={plotH}
                      fill="var(--color-paper)"
                    />
                  )}
                  {present.map((scope, k) => {
                    const v = m.values[scope] ?? 0;
                    const top = y(base + v);
                    const bottom = y(base);
                    base += v;
                    const isTop = k === present.length - 1;
                    const gap = k > 0 ? 2 : 0; // 2px surface gap between stacked segments
                    const h = Math.max(bottom - top - gap, 0);
                    const r = isTop ? Math.min(4, h) : 0;
                    return (
                      <path
                        key={scope}
                        d={roundedTop(cx - barW / 2, top, barW, h, r)}
                        fill={SCOPE_COLOR[scope]}
                      />
                    );
                  })}
                  <text x={cx} y={H - 8} textAnchor="middle" fontSize="11" fill="var(--color-ink-soft)">
                    {m.month.slice(2).replace("-", "/")}
                  </text>
                </g>
              );
            })}
            <line
              x1={pad.left}
              x2={W - pad.right}
              y1={y(0)}
              y2={y(0)}
              stroke="var(--color-ink-soft)"
              strokeWidth="1"
            />
          </svg>
          {active !== null && months[active] && (
            <Tooltip month={months[active]} leftPercent={((pad.left + slot * active + slot / 2) / W) * 100} />
          )}
        </div>
      )}
    </figure>
  );
}

function roundedTop(x: number, y: number, w: number, h: number, r: number) {
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
}

function Tooltip({ month, leftPercent }: { month: Month; leftPercent: number }) {
  const flip = leftPercent > 65;
  return (
    <div
      role="status"
      className="pointer-events-none absolute top-2 min-w-44 rounded-md border border-rule bg-sheet px-3 py-2 text-sm shadow-sm"
      style={flip ? { right: `${100 - leftPercent + 3}%` } : { left: `${leftPercent + 3}%` }}
    >
      <p className="num font-medium">{month.month}</p>
      {SCOPES.map((s) => (
        <p key={s} className="num flex justify-between gap-4">
          <span className="inline-flex items-center gap-1.5 text-ink-soft">
            <span aria-hidden className="size-2 rounded-sm" style={{ background: SCOPE_COLOR[s] }} />
            {s}
          </span>
          {formatTonnes(month.values[s] ?? 0)}
        </p>
      ))}
      <p className="num mt-1 flex justify-between gap-4 border-t border-rule-soft pt-1">
        <span className="text-ink-soft">合計</span>
        {formatTonnes(month.total)}
      </p>
    </div>
  );
}
