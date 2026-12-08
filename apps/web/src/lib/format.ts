const tonnes = new Intl.NumberFormat("zh-TW", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const plain = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 3 });
const percent = new Intl.NumberFormat("zh-TW", { maximumFractionDigits: 1 });

export const formatTonnes = (value: number) => tonnes.format(value);
export const formatNumber = (value: number) => plain.format(value);
export const formatPercent = (value: number) => `${percent.format(value)}%`;

export function formatDate(iso: string) {
  return iso.slice(0, 10);
}

export function formatDateTime(iso: string) {
  return new Intl.DateTimeFormat("zh-TW", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Taipei" }).format(
    new Date(iso),
  );
}

/** Scope colours carry meaning: fuel (Scope 1) and grid electricity (Scope 2). */
export const SCOPE_COLOR: Record<string, string> = {
  "Scope 1": "var(--color-scope1)",
  "Scope 2": "var(--color-scope2)",
};
