import { useMemo, useRef, useState } from "react";
import { day, num, when } from "./api";

export type Bar = { ts: string; session_date: string; open: string; high: string; low: string; close: string; volume: number };

const W = 960, H = 300, L = 8, R = 64, T = 12, B = 26;

function ticks(lo: number, hi: number) {
  const raw = (hi - lo) / 4 || 1, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((x) => x >= raw)!;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v);
  return out;
}

export function PriceChart({ bars, intraday }: { bars: Bar[]; intraday: boolean }) {
  const [at, setAt] = useState<number | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  const m = useMemo(() => {
    const c = bars.map((b) => Number(b.close));
    const lo = Math.min(...c), hi = Math.max(...c), pad = (hi - lo) * 0.05 || 1;
    const x = (i: number) => L + (i / Math.max(1, c.length - 1)) * (W - L - R);
    const y = (v: number) => T + (1 - (v - lo + pad) / (hi - lo + 2 * pad)) * (H - T - B);
    return { c, x, y, yt: ticks(lo - pad, hi + pad), path: c.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("") };
  }, [bars]);
  const last = bars.length - 1;
  const move = (clientX: number) => {
    const box = svg.current!.getBoundingClientRect();
    const px = ((clientX - box.left) / box.width) * W;
    setAt(Math.max(0, Math.min(last, Math.round(((px - L) / (W - L - R)) * last))));
  };
  const label = (b: Bar) => (intraday ? when(b.ts) : day(b.session_date));
  const marks = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * last)).filter((v, i, a) => a.indexOf(v) === i);
  const b = at == null ? null : bars[Math.min(at, last)];
  const i = at == null ? 0 : Math.min(at, last);
  return (
    <div className="chart">
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} role="img" tabIndex={0}
        aria-label={`Closing price from ${label(bars[0])} to ${label(bars[last])}. Use the arrow keys to read values.`}
        onPointerMove={(e) => move(e.clientX)} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
        onKeyDown={(e) => {
          const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
          if (d) { e.preventDefault(); setAt((v) => Math.max(0, Math.min(last, (v ?? last) + d))); }
        }}>
        {m.yt.map((v) => <g key={v}><line className="grid" x1={L} x2={W - R} y1={m.y(v)} y2={m.y(v)} /><text x={W - R + 8} y={m.y(v) + 4}>{num(v)}</text></g>)}
        {marks.map((k, n) => <text key={k} x={m.x(k)} y={H - 6} textAnchor={n === 0 ? "start" : n === marks.length - 1 ? "end" : "middle"}>{label(bars[k])}</text>)}
        <path className="line" d={m.path} />
        {b && <><line className="cross" x1={m.x(i)} x2={m.x(i)} y1={T} y2={H - B} /><circle className="point" cx={m.x(i)} cy={m.y(m.c[i])} r={5} /></>}
      </svg>
      {b && (
        <div className="tip" style={i > last / 2 ? { left: 12 } : { right: 72 }}>
          <strong>₹{num(b.close)}</strong> <span>{label(b)}</span>
          <div>Open {num(b.open)} · High {num(b.high)} · Low {num(b.low)}</div><div>Volume {num(b.volume, 0)}</div>
        </div>
      )}
    </div>
  );
}
