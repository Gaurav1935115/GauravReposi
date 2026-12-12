"use client";

import { useMemo, useRef, useState } from "react";
import { chartLines } from "@/lib/googleAds";
import { fmtWeb, type BrandWeb, type WebUnit } from "@/lib/website";

const METRICS = [["sessions", "Sessions"], ["users", "Users"], ["transactions", "Purchases"], ["revenue", "Revenue"]] as const;
type Metric = (typeof METRICS)[number][0];
type TrendData = Pick<BrandWeb, "daily" | "previous_daily" | "start" | "end" | "previous_start" | "previous_end" | "currency">;

/** Daily GA4 sessions, users, purchases or revenue, with the previous period dotted and a tooltip at the pointer. */
const W = 720;
const H = 140;

export function WebTrend({ b, what = "GA4" }: { b: TrendData; what?: string }) {
  const [metric, setMetric] = useState<Metric>("sessions");
  const [hover, setHover] = useState<{ i: number; left: number; top: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);
  const unit: WebUnit = metric === "revenue" ? "money" : "count";
  const cur = useMemo(() => b.daily.map((d) => d[metric]), [b.daily, metric]);
  const prev = useMemo(() => b.previous_daily.map((d) => d[metric]), [b.previous_daily, metric]);
  const { current, previous, max, step } = useMemo(() => chartLines(cur, prev, W, H), [cur, prev]);
  const hasPrev = previous.length > 0;
  const f = (v: number | null | undefined) => fmtWeb(v, unit, b.currency);

  function onMove(e: React.MouseEvent<SVGSVGElement>) {
    const svg = e.currentTarget.getBoundingClientRect();
    const outer = box.current?.getBoundingClientRect();
    if (!outer) return;
    const i = Math.max(0, Math.min(b.daily.length - 1, Math.round(((e.clientX - svg.left) / svg.width) * (b.daily.length - 1))));
    const x = e.clientX - outer.left;
    // Keep the tooltip beside the pointer, flipping to the left near the right edge.
    setHover({ i, left: x > outer.width - 230 ? x - 224 : x + 14, top: e.clientY - outer.top + 14 });
  }

  const hx = hover === null ? null : hover.i * step;
  const c = hover ? cur[hover.i] : null;
  const p = hover ? prev[hover.i] : null;
  return (
    <div ref={box} className="relative rounded-lg border border-slate-200 bg-white p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
        {METRICS.map(([m, label]) => (
          <button key={m} type="button" onClick={() => setMetric(m)}
            className={`rounded border px-2 py-0.5 ${metric === m ? "border-slate-800 bg-slate-800 text-white" : "border-slate-300 hover:bg-slate-100"}`}>
            {label}
          </button>
        ))}
        <span className="ml-auto flex items-center gap-3 text-xs text-slate-600">
          <span className="flex items-center gap-1"><svg width="22" height="6" aria-hidden><line x1="0" x2="22" y1="3" y2="3" className="stroke-blue-600" strokeWidth="2" /></svg>{b.start} to {b.end}</span>
          {hasPrev && (
            <span className="flex items-center gap-1"><svg width="22" height="6" aria-hidden><line x1="0" x2="22" y1="3" y2="3" className="stroke-slate-500" strokeWidth="2" strokeDasharray="4 3" /></svg>{b.previous_start} to {b.previous_end}</span>
          )}
        </span>
      </div>
      {current.length === 0 ? (
        <p className="py-8 text-center text-sm text-slate-500">No daily data in this period.</p>
      ) : (
        <div className="flex gap-2">
          <div className="flex w-16 flex-col justify-between text-right text-[11px] text-slate-500" style={{ height: H }}>
            <span>{f(max)}</span><span>0</span>
          </div>
          <svg viewBox={`-4 -4 ${W + 8} ${H + 8}`} preserveAspectRatio="none" className="h-36 w-full cursor-crosshair" role="img"
            aria-label={`${what} ${metric} per day, this period and the previous one`} onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
            <line x1={0} x2={W} y1={H} y2={H} className="stroke-slate-200" vectorEffect="non-scaling-stroke" />
            {previous.map((seg, i) => (
              <polyline key={`p${i}`} points={seg.map((pt) => `${pt.x},${pt.y}`).join(" ")} fill="none" className="stroke-slate-500"
                strokeWidth="2" strokeDasharray="5 4" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            ))}
            {current.map((seg, i) => (
              <polyline key={`c${i}`} points={seg.map((pt) => `${pt.x},${pt.y}`).join(" ")} fill="none" className="stroke-blue-600"
                strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            ))}
            {hx !== null && <line x1={hx} x2={hx} y1={0} y2={H} className="stroke-slate-400" vectorEffect="non-scaling-stroke" />}
          </svg>
        </div>
      )}
      {hover && hx !== null && (
        <div role="tooltip" className="pointer-events-none absolute z-10 min-w-48 rounded-md border border-slate-200 bg-white px-3 py-2 text-xs shadow-lg"
          style={{ left: hover.left, top: hover.top }}>
          <p className="flex items-center justify-between gap-3">
            <span className="flex items-center gap-1.5"><span className="inline-block h-0.5 w-4 bg-blue-600" />{b.daily[hover.i]?.date}</span>
            <span className="font-semibold">{f(c)}</span>
          </p>
          {hasPrev && (
            <p className="mt-1 flex items-center justify-between gap-3 text-slate-600">
              <span className="flex items-center gap-1.5"><span className="inline-block w-4 border-t-2 border-dashed border-slate-500" />{b.previous_daily[hover.i]?.date}</span>
              <span className="font-semibold">{f(p)}</span>
            </p>
          )}
          {hasPrev && c !== null && p !== null && p !== 0 && (
            <p className="mt-1 border-t border-slate-100 pt-1 text-slate-500">{(((c - p) / p) * 100).toFixed(1)}% vs previous</p>
          )}
        </div>
      )}
      <div className="mt-1 flex justify-between pl-[4.5rem] text-[11px] text-slate-500"><span>{b.start}</span><span>{b.end}</span></div>
    </div>
  );
}

