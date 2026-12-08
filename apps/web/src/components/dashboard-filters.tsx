"use client";

import { useRouter } from "next/navigation";
import { useId, useTransition } from "react";

import type { components } from "@/lib/api-types";

type Filters = components["schemas"]["DashboardFilters"];

/**
 * Year and site selectors. The selection lives in the URL (?year=&site=), so a
 * filtered view can be bookmarked or shared, and the server renders it directly.
 */
export function DashboardFilters({ companyId, filters }: { companyId: number; filters: Filters }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const yearId = useId();
  const siteId = useId();

  function go(next: { year?: number | null; site?: number | null }) {
    const year = next.year === undefined ? filters.year : next.year;
    const site = next.site === undefined ? filters.site_id : next.site;
    const query = new URLSearchParams();
    if (year) query.set("year", String(year));
    if (site) query.set("site", String(site));
    const qs = query.size ? `?${query}` : "";
    startTransition(() => router.push(`/companies/${companyId}${qs}`, { scroll: false }));
  }

  const select =
    "rounded-md border border-rule bg-sheet py-1.5 pr-8 pl-3 text-[15px] hover:border-ink-soft disabled:opacity-60";

  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-3" aria-busy={pending}>
      <label htmlFor={yearId} className="flex items-center gap-2">
        <span className="text-ink-soft">年度</span>
        <select
          id={yearId}
          className={select}
          value={filters.year ?? ""}
          disabled={pending}
          onChange={(e) => go({ year: e.target.value ? Number(e.target.value) : null })}
        >
          <option value="">全部年度</option>
          {filters.years.map((y) => (
            <option key={y} value={y}>
              {y}
            </option>
          ))}
        </select>
      </label>
      <label htmlFor={siteId} className="flex items-center gap-2">
        <span className="text-ink-soft">據點</span>
        <select
          id={siteId}
          className={select}
          value={filters.site_id ?? ""}
          disabled={pending}
          onChange={(e) => go({ site: e.target.value ? Number(e.target.value) : null })}
        >
          <option value="">全部據點</option>
          {filters.sites.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </select>
      </label>
      {(filters.year || filters.site_id) && (
        <button
          type="button"
          onClick={() => go({ year: null, site: null })}
          disabled={pending}
          className="text-ink-soft underline decoration-rule underline-offset-4 hover:text-ink"
        >
          清除篩選
        </button>
      )}
      {pending && (
        <span role="status" className="text-sm text-ink-soft">
          更新中…
        </span>
      )}
    </div>
  );
}
