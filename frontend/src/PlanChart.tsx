import { useState } from "react";
import { fixed, price, num } from "./api";
import { nice, useWidth } from "./ui";

/** Time, open, high, low, close. */
export type Candle = [string, number, number, number, number];
type Band = { low: number; high: number; from: number };

/** Candles with a support level and, on the right, the way to the target and to the stop on the same scale. */
export function PlanChart({ rows: all, bands: allBands, turns: allTurns = [], plan, near, label, tick, name, mine }: {
  mine?: number | null;
  rows: Candle[]; bands: Band[]; turns?: { i: number; p: number }[]; plan: { entry: number; stop: number; target: number }; near?: boolean; label: (t: string) => string; tick: (t: string) => string; name: string;
}) {
  const [box, W] = useWidth(), [at, setAt] = useState<number | null>(null);
  const small = W < 620, cut = small ? Math.max(0, all.length - 64) : 0, rows = all.slice(cut), bands = allBands.map((b) => ({ ...b, from: b.from - cut })), turns = allTurns.map((t) => ({ ...t, i: t.i - cut })).filter((t) => t.i >= 0);
  const H = small ? 330 : 430, L = 50, R = small ? 104 : 176, T = 10, B = 28, pw = W - L - R, ph = H - T - B, k = rows.length, slot = pw / k, x = (i: number) => L + (i + .5) * slot;
  if (!k) return <figure className="plot" ref={box as never}><p className="mut">No prices for this period.</p></figure>;
  // The 15-minute chart shows a small range, so the stop and target lie outside it.
  const values = [...rows.flatMap((r) => [r[2], r[3]]), ...(near ? [bands[0]?.low ?? plan.entry, plan.entry] : [plan.stop, plan.target]), ...(mine ? [mine * .985] : [])], pad = (Math.max(...values) - Math.min(...values)) * (near ? .3 : .05);
  const lo = Math.min(...values) - pad, hi = Math.max(...values) + pad, y = (v: number) => T + ph * (1 - (v - lo) / (hi - lo)), seen = bands.filter((b) => b.high > lo && b.low < hi);
  const a = L + pw + 6, w = R - 6, e = y(plan.entry), up = Math.max(T, y(plan.target)), dn = Math.min(T + ph, y(plan.stop)), room = e - up, body = Math.max(1.5, Math.min(11, slot * .64));
  const tall = (b: Band) => Math.max(4, y(b.low) - y(b.high)), i = at == null ? null : Math.min(at, k - 1), r = i == null ? null : rows[i];
  const words: [number, string, number, string][] = [[plan.target, "Target +10%", up + 21, "up"], ...(room > 92 ? [[plan.entry, small ? "15:00" : "Price at 15:00", e - 27, ""] as [number, string, number, string]] : []), [plan.stop, "Stop −10%", dn - 29, "down"]];
  const move = (clientX: number) => setAt(Math.max(0, Math.min(k - 1, Math.floor((clientX - box.current!.getBoundingClientRect().left - L) / slot))));
  return <figure className="plot" ref={box as never}>
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" tabIndex={0} aria-label={`${name}. Use the arrow keys to read values.`} onPointerMove={(v) => move(v.clientX)} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
      onKeyDown={(v) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[v.key]; if (d) { v.preventDefault(); setAt((n) => Math.max(0, Math.min(k - 1, n == null ? k - 1 : n + d))); } }}>
      {nice(lo, hi).map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--line)" /><text x={L - 8} y={y(v) + 4} textAnchor="end">{fixed(v, hi - lo < 8 ? 1 : 0)}</text></g>)}
      {seen.map((b, n) => { const from = L + Math.max(0, b.from) * slot; return <rect key={n} x={from} width={W - from} y={y(b.high)} height={tall(b)} fill="var(--blue)" opacity=".2" />; })}
      <rect x={a} width={w} y={up} height={Math.max(0, room)} rx="8" fill="var(--uptint)" /><rect x={a} width={w} y={e} height={Math.max(0, dn - e)} rx="8" fill="var(--downtint)" />
      {seen.slice(0, 1).map((b) => <rect key="b" x={a} width={w} y={y(b.high)} height={tall(b)} fill="var(--blue)" opacity=".28" />)}
      {mine && <g className="mine"><rect x={L} width={W - L} y={y(mine)} height={Math.max(5, y(mine * .99) - y(mine))} /><line x1={L} x2={W} y1={y(mine)} y2={y(mine)} /></g>}
      <line x1={L} x2={W} y1={e} y2={e} stroke="var(--ink)" strokeDasharray="3 4" />
      {words.map(([v, t, top, c]) => <g key={t}><text x={a + 11} y={top} style={c ? { fill: `var(--${c})` } : undefined}>{t}</text><text className="ink big" x={a + 11} y={top + 19}>{price(v)}</text></g>)}
      {rows.map(([t, o, h, l, c], n) => { const high = y(Math.max(o, c)), low = y(Math.min(o, c)); return <g key={t}><path d={`M${x(n).toFixed(1)},${y(h).toFixed(1)}V${high.toFixed(1)}M${x(n).toFixed(1)},${low.toFixed(1)}V${y(l).toFixed(1)}`} stroke="var(--ink)" />
        <rect x={x(n) - body / 2} width={body} y={high} height={Math.max(1.2, low - high)} fill={c >= o ? "var(--bg)" : "var(--ink)"} stroke="var(--ink)" /></g>; })}
      {turns.map((t, n) => <circle key={n} cx={x(t.i)} cy={y(t.p)} r="7" fill="none" stroke="var(--blue)" strokeWidth="2.2" />)}
      {seen.slice(0, 1).map((b) => { const t = Math.min(H - B - 6, y(b.low) + 17); return <text key="t" className="ink halo" x={Math.max(L + 8, Math.min(L + b.from * slot + 8, L + pw - 190))} y={t} style={{ fill: "var(--blue)" }}>Support {price(b.low)} to {price(b.high)}</text>; })}
      {mine && <text className="ink halo mineword" x={L + 8} y={Math.min(H - B - 6, y(mine * .99) + 16)}>Your price {price(mine)}</text>}
      {[0, ...(small ? [.5] : [.25, .5, .75]), 1].map((f) => { const n = Math.round(f * (k - 1)); return <text key={f} x={f === 0 ? L : f === 1 ? L + pw : x(n)} y={H - 8} textAnchor={f === 0 ? "start" : f === 1 ? "end" : "middle"}>{tick(rows[n][0])}</text>; })}
      {i != null && <line x1={x(i)} x2={x(i)} y1={T} y2={T + ph} stroke="var(--mut)" />}
    </svg>
    {r && i != null && <div className="tip" style={x(i) > W / 2 ? { right: W - x(i) + 14 } : { left: x(i) + 14 }}><b>{price(r[4])}</b> {label(r[0])}<br />Open {num(r[1], 1)}, high {num(r[2], 1)}, low {num(r[3], 1)}</div>}
  </figure>;
}
