import { formatTonnes } from "@/lib/format";

/**
 * A word-sized trend line. Every sparkline in a list shares the same months on the
 * x-axis, so their shapes can be compared; each is scaled to its own maximum because
 * the job here is "which way is this source moving", not magnitude (the bar next to
 * it shows that). The final point is marked so the reader knows where "now" is.
 */
export function Sparkline({
  values,
  months,
  color,
  label,
}: {
  values: number[];
  months: string[];
  color: string;
  label: string;
}) {
  const W = 80;
  const H = 22;
  const pad = 3;
  const max = Math.max(...values, 0) || 1;
  const x = (i: number) => (values.length > 1 ? pad + (i / (values.length - 1)) * (W - pad * 2) : W / 2);
  const y = (v: number) => H - pad - (v / max) * (H - pad * 2);
  const points = values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  const last = values.length - 1;
  const description = values.map((v, i) => `${months[i]} ${formatTonnes(v)}`).join("、");

  return (
    <svg
      viewBox={`0 0 ${W} ${H}`}
      width={W}
      height={H}
      role="img"
      aria-label={`${label}每月趨勢：${description}`}
      className="shrink-0 overflow-visible"
    >
      <title>{`${label}：${description}`}</title>
      {values.length > 1 && (
        <polyline
          points={points}
          fill="none"
          stroke={color}
          strokeWidth="2"
          strokeLinejoin="round"
          strokeLinecap="round"
        />
      )}
      {last >= 0 && (
        <circle cx={x(last)} cy={y(values[last])} r="2.5" fill={color} stroke="var(--color-sheet)" strokeWidth="1" />
      )}
    </svg>
  );
}
