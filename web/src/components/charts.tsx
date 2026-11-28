import { useState } from "react";
import { Link } from "react-router-dom";
import type { SnapshotOut, TrendPoint } from "../api";
import { dateTime, duration, int, money } from "../format";

/**
 * The run timeline: one column per completed run, height = records persisted,
 * split into new / changed / unchanged. Every number comes from the run rows.
 */
export function RunTimeline({ points, activeProgress }: { points: TrendPoint[]; activeProgress?: number | null }) {
  const [hover, setHover] = useState<number | null>(null);
  const H = 132;
  const max = Math.max(1, ...points.map((p) => p.records_valid));
  const focus = hover !== null ? points[hover] : points[points.length - 1];

  return (
    <div>
      <div className="flex items-end gap-[5px] overflow-x-auto pb-1" style={{ height: H + 4 }} onMouseLeave={() => setHover(null)}>
        {points.map((p, i) => {
          const unchanged = Math.max(0, p.records_valid - p.records_inserted - p.records_updated);
          const seg = (n: number) => (n / max) * H;
          const failed = p.status === "failed";
          return (
            <Link
              key={p.run_id}
              to={`/runs/${p.run_id}`}
              onMouseEnter={() => setHover(i)}
              onFocus={() => setHover(i)}
              aria-label={`Run ${p.run_id}, ${p.status}, ${p.records_valid} records`}
              className={`group flex min-w-[18px] max-w-14 flex-1 flex-col-reverse rounded-[3px] ${hover === i ? "opacity-100" : "opacity-85"}`}
              style={{ height: H }}
            >
              {failed || p.records_valid === 0 ? (
                <span className="block h-1 w-full rounded-full bg-bad" />
              ) : (
                <>
                  <span className="block w-full rounded-b-[3px] bg-[#2b4a6b]" style={{ height: seg(unchanged) }} />
                  <span className="block w-full bg-warn" style={{ height: seg(p.records_updated) }} />
                  <span className={`block w-full rounded-t-[3px] bg-cyan ${p.sample ? "opacity-60" : ""}`} style={{ height: Math.max(seg(p.records_inserted), p.records_inserted ? 2 : 0) }} />
                </>
              )}
            </Link>
          );
        })}
        {activeProgress !== undefined && activeProgress !== null && (
          <div className="relative min-w-[18px] max-w-14 flex-1 rounded-[3px] border border-dashed border-cyan/60" style={{ height: H }} aria-label="Run in progress">
            <div className="absolute inset-x-0 bottom-0 rounded-b-[3px] bg-cyan/30" style={{ height: `${activeProgress * 100}%` }} />
          </div>
        )}
      </div>
      <div className="mt-4 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2 text-sm">
        {focus ? (
          <p className="text-muted">
            <span className="font-medium text-ink">Run #{focus.run_id}</span> on {dateTime(focus.started_at)} took {duration(focus.duration_ms)}:{" "}
            {int(focus.records_inserted)} new, {int(focus.records_updated)} changed,{" "}
            {int(Math.max(0, focus.records_valid - focus.records_inserted - focus.records_updated))} unchanged
            {focus.sample ? " (sample run)" : ""}.
          </p>
        ) : (
          <span />
        )}
        <ul className="flex gap-4 text-xs text-muted">
          <li className="flex items-center gap-1.5"><span className="size-2 rounded-sm bg-cyan" /> New</li>
          <li className="flex items-center gap-1.5"><span className="size-2 rounded-sm bg-warn" /> Changed</li>
          <li className="flex items-center gap-1.5"><span className="size-2 rounded-sm bg-[#2b4a6b]" /> Unchanged</li>
        </ul>
      </div>
    </div>
  );
}

/** Step chart of observed price per run. */
export function PriceHistory({ history, currency }: { history: SnapshotOut[]; currency: string }) {
  const W = 640;
  const H = 180;
  const pad = { l: 56, r: 16, t: 14, b: 26 };
  const prices = history.map((h) => Number(h.price));
  const lo = Math.min(...prices);
  const hi = Math.max(...prices);
  const span = hi - lo || Math.max(1, hi * 0.1);
  const yMin = lo - span * 0.25;
  const yMax = hi + span * 0.25;
  const x = (i: number) => pad.l + (history.length === 1 ? (W - pad.l - pad.r) / 2 : (i / (history.length - 1)) * (W - pad.l - pad.r));
  const y = (v: number) => pad.t + (1 - (v - yMin) / (yMax - yMin)) * (H - pad.t - pad.b);

  let d = "";
  history.forEach((h, i) => {
    const px = x(i);
    const py = y(Number(h.price));
    if (i === 0) d += `M${px},${py}`;
    else d += `H${px}V${py}`;
  });
  const ticks = [yMin + (yMax - yMin) * 0.15, (yMin + yMax) / 2, yMax - (yMax - yMin) * 0.15];

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full" role="img" aria-label={`Price history over ${history.length} observations`}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} stroke="#22314b" />
          <text x={pad.l - 8} y={y(t) + 4} textAnchor="end" fontSize="11" fill="#8796b0">
            {money(t, currency)}
          </text>
        </g>
      ))}
      <path d={d} fill="none" stroke="#38c6de" strokeWidth="2" />
      {history.map((h, i) => {
        const changed = h.changed_fields.includes("price");
        return (
          <g key={`${h.run_id}-${i}`}>
            <circle cx={x(i)} cy={y(Number(h.price))} r={changed ? 5 : 3} fill={changed ? "#e3b04f" : "#38c6de"} stroke="#131f33" strokeWidth="2">
              <title>
                Run #{h.run_id}: {money(h.price, currency)}
                {h.previous_price ? ` (was ${money(h.previous_price, currency)})` : ""}
              </title>
            </circle>
            <text x={x(i)} y={H - 6} textAnchor="middle" fontSize="11" fill="#5d6c88">
              #{h.run_id}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

/** Horizontal bars for a set of rates (0..1), used for validation per run. */
export function RateColumns({ items }: { items: { key: string; label: string; rate: number | null; href?: string; muted?: boolean }[] }) {
  const H = 96;
  return (
    <div className="flex items-end gap-[5px] overflow-x-auto" style={{ height: H + 22 }}>
      {items.map((it) => {
        const r = it.rate ?? 0;
        const color = it.rate === null ? "bg-rule" : r >= 0.999 ? "bg-ok" : r >= 0.95 ? "bg-warn" : "bg-bad";
        const bar = (
          <div className="flex w-7 shrink-0 flex-col items-center gap-1" title={`${it.label}: ${it.rate === null ? "no data" : `${(r * 100).toFixed(1)}%`}`}>
            <div className="flex w-full items-end rounded-[3px] bg-rule/50" style={{ height: H }}>
              <div className={`w-full rounded-[3px] ${color} ${it.muted ? "opacity-60" : ""}`} style={{ height: `${Math.max(r * 100, it.rate === null ? 0 : 2)}%` }} />
            </div>
            <span className="text-[11px] text-faint">{it.label}</span>
          </div>
        );
        return it.href ? (
          <Link key={it.key} to={it.href} aria-label={`${it.label}: ${it.rate === null ? "no data" : `${(r * 100).toFixed(1)}%`}`}>
            {bar}
          </Link>
        ) : (
          <div key={it.key}>{bar}</div>
        );
      })}
    </div>
  );
}
