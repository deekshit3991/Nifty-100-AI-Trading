import { useEffect, useId, useMemo, useRef, useState } from "react";
import { day, num, when } from "./api";

export type Bar = { ts: string; session_date: string; open: string; high: string; low: string; close: string; volume: number };
export type EventKind = "action" | "result" | "filing";
export type ChartEvent = { date: string; kind: EventKind; text: string; note?: string };
export type OpenInterest = { date: string; oi: number; spot: string | null };
export type Step = { start: string; eps: number | null };
export type Average = { date: string; a20: number | null; a50: number | null; a200: number | null };
export type Zone = { low: number; high: number; times: number; last: string; mine?: boolean };

/** One drawn slot: a bar, or a week or month of them. */
type Slot = { from: string; to: string; ts: string; o: number; h: number; l: number; c: number; v: number; n: number };
type Shown = { style: "Line" | "Candles"; volume: boolean; pe: boolean; oi: boolean; averages: boolean; zones: boolean };

const L = 8, PRICE = 330, VOLUME = 74, PE = 84, OI = 84, GAP = 22, AXIS = 26, CHIPS = 20;
const LETTER: Record<EventKind, string> = { action: "A", result: "R", filing: "F" };
export const EVENT_NAMES: Record<EventKind, string> = { action: "Corporate actions", result: "Results published", filing: "Other filings" };

const AVERAGES = [["a20", "20-day average"], ["a50", "50-day average"], ["a200", "200-day average"]] as const;
const ZONE_DAYS = 365;  // the levels come from the last 250 sessions, so they are not drawn over older prices

export const signed = (v: number) => `${v > 0 ? "+" : ""}${num(v, 1)}%`;

function ticks(lo: number, hi: number, count = 4) {
  const raw = (hi - lo) / count || 1, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((x) => x >= raw)!;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v);
  return out;
}

const week = (d: string) => { const t = new Date(`${d}T00:00:00Z`); t.setUTCDate(t.getUTCDate() - ((t.getUTCDay() + 6) % 7)); return t.toISOString().slice(0, 10); };

function group(bars: Bar[], key: (b: Bar) => string): Slot[] {
  const out: (Slot & { key: string })[] = [];
  for (const b of bars) {
    const o = Number(b.open), h = Number(b.high), l = Number(b.low), c = Number(b.close), k = key(b), last = out[out.length - 1];
    if (last?.key === k) Object.assign(last, { to: b.session_date, h: Math.max(last.h, h), l: Math.min(last.l, l), c, v: last.v + b.volume, n: last.n + 1 });
    else out.push({ key: k, from: b.session_date, to: b.session_date, ts: b.ts, o, h, l, c, v: b.volume, n: 1 });
  }
  return out;
}

export const compact = (v: number) => (v >= 1e7 ? `${num(v / 1e7, 1)} cr` : v >= 1e5 ? `${num(v / 1e5, 1)} lakh` : num(v, 0));

export function PriceChart({ bars, intraday, money, show, events, steps, openInterest, averages, zones }: { bars: Bar[]; intraday: boolean; money: boolean; show: Shown; events: ChartEvent[]; steps: Step[]; openInterest: OpenInterest[]; averages: Average[]; zones: Zone[] }) {
  const [at, setAt] = useState<number | null>(null);
  const [W, setW] = useState(960);
  const box = useRef<HTMLDivElement>(null), svg = useRef<SVGSVGElement>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setW(Math.max(300, Math.round(e.contentRect.width))));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);
  // The names of the averages stand between the plot and the scale. A narrow screen has no room for them.
  const named = show.averages && averages.length > 0 && W > 560, R = named ? 118 : 68, T = W - 60;
  const clip = useId(), plot = W - L - R, candles = show.style === "Candles";

  // Candles need room. When a day would be too thin to read, draw weeks, then months.
  const { slots, unit } = useMemo(() => {
    const single = group(bars, (b) => b.ts);
    if (!candles || intraday || plot / single.length >= 3) return { slots: single, unit: "" };
    const weeks = group(bars, (b) => week(b.session_date));
    return plot / weeks.length >= 3 ? { slots: weeks, unit: "week" } : { slots: group(bars, (b) => b.session_date.slice(0, 7)), unit: "month" };
  }, [bars, candles, intraday, plot]);

  const last = slots.length - 1, slot = plot / slots.length;
  const hasVolume = show.volume && slots.some((s) => s.v > 0);
  const pe = useMemo(() => {
    let k = -1;
    return slots.map((s) => {
      while (k + 1 < steps.length && steps[k + 1].start <= s.to) k++;
      const eps = k >= 0 ? steps[k].eps : null;
      return eps && eps > 0 ? s.c / eps : null;
    });
  }, [slots, steps]);
  const hasPe = show.pe && pe.some((v) => v != null);
  const oi = useMemo(() => {
    const at = new Map(openInterest.map((r) => [r.date, r.oi])), days = openInterest.map((r) => r.date);
    // A week or month shows its last known day.
    return slots.map((s) => at.get(s.to) ?? (s.n > 1 ? at.get(days.filter((d) => d <= s.to && d >= s.from).pop() ?? "") : undefined) ?? null);
  }, [slots, openInterest]);
  const hasOi = show.oi && oi.some((v) => v != null);

  const marked = useMemo(() => {
    const out = new Map<number, ChartEvent[]>();
    for (const e of events) {
      if (e.date < slots[0].from || e.date > slots[last].to) continue;
      const i = slots.findIndex((s) => s.to >= e.date);  // a weekend event lands on the next session
      const here = out.get(i) ?? [];
      // The two halves of one set of results can be published days apart yet fall on the same session or candle.
      const twin = e.kind === "result" ? here.findIndex((o) => o.kind === "result" && o.text === e.text) : -1;
      out.set(i, twin < 0 ? [...here, e] : here.map((o, k) => (k === twin ? { ...o, note: undefined } : o)));
    }
    return [...out].sort((a, b) => a[0] - b[0]);
  }, [events, slots, last]);

  const lines = useMemo(() => {
    if (!show.averages || !averages.length) return [];
    const by = new Map(averages.map((r) => [r.date, r]));
    return AVERAGES.map(([key, name]) => ({ key, name, values: slots.map((s) => by.get(s.to)?.[key] ?? null) })).filter((a) => a.values.some((v) => v != null));
  }, [slots, averages, show.averages]);
  const top = marked.length ? CHIPS : 6;
  const volumeTop = top + PRICE + GAP, peTop = volumeTop + (hasVolume ? VOLUME + GAP : 0);
  const oiTop = peTop + (hasPe ? PE + GAP : 0), bottom = oiTop + (hasOi ? OI + GAP : 0) - GAP + 4, H = bottom + AXIS;
  const x = (i: number) => L + (i + 0.5) * slot;
  const m = useMemo(() => {
    const lo = Math.min(...slots.map((s) => (candles ? s.l : s.c))), hi = Math.max(...slots.map((s) => (candles ? s.h : s.c)));
    // Averages widen the scale a little. One that is far away is cut off at the edge instead of flattening the price.
    const drawn = lines.flatMap((a) => a.values.filter((v): v is number => v != null)), room = (hi - lo) * 0.3;
    const from = Math.max(lo - room, Math.min(lo, ...drawn)), to = Math.min(hi + room, Math.max(hi, ...drawn)), pad = (to - from) * 0.05 || 1;
    return { lo: from - pad, hi: to + pad, ticks: ticks(from - pad, to + pad, 5), volume: Math.max(1, ...slots.map((s) => s.v)) };
  }, [slots, candles, lines]);
  const y = (v: number) => top + (1 - (v - m.lo) / (m.hi - m.lo)) * PRICE;
  const vh = (v: number) => (v / m.volume) * VOLUME;

  const known = pe.filter((v): v is number => v != null).sort((a, b) => a - b);
  const mid = known[Math.floor(known.length / 2)];
  // One freak quarter should not flatten the rest of the line.
  const peLo = known[0] * 0.95, peHi = Math.min(known[known.length - 1], mid * 4) * 1.05;
  const py = (v: number) => peTop + (1 - (Math.min(v, peHi) - peLo) / (peHi - peLo || 1)) * PE;

  const held = oi.filter((v): v is number => v != null), oiLo = Math.min(...held), oiHi = Math.max(...held);
  const oy = (v: number) => oiTop + 4 + (1 - (v - oiLo) / (oiHi - oiLo || 1)) * (OI - 8);

  const line = (values: (number | null)[], f: (v: number) => number) => values.map((v, i) =>
    v == null ? "" : `${i && values[i - 1] != null ? "L" : "M"}${x(i).toFixed(1)},${f(v).toFixed(1)}`).join("");

  const move = (clientX: number) => {
    const px = clientX - svg.current!.getBoundingClientRect().left;
    setAt(Math.max(0, Math.min(last, Math.floor((px - L) / slot))));
  };
  const recent = new Date(Date.parse(slots[last].to) - ZONE_DAYS * 864e5).toISOString().slice(0, 10), zoneLeft = L + Math.max(0, slots.findIndex((s) => s.to >= recent)) * slot;
  let zoneEnd = -99;
  const shownZones = show.zones ? zones.filter((z) => z.high > m.lo && z.low < m.hi).map((z) => {
    const a = Math.max(top, y(z.high)), h = Math.max(4, Math.min(top + PRICE, y(z.low)) - a), free = Math.abs(a - zoneEnd) > 15;  // no two labels on top of each other
    if (free) zoneEnd = a;
    return { ...z, a, h, free };
  }) : [];
  // Each name sits at the right end of its line, moved apart where they would overlap.
  const names = !named ? [] : lines.map((a) => ({ ...a, end: a.values.filter((v) => v != null).at(-1)! })).filter((a) => a.end > m.lo && a.end < m.hi).map((a) => ({ key: a.key, name: a.name.replace(" average", ""), y: y(a.end) + 4 })).sort((a, b) => a.y - b.y);
  names.forEach((n, k) => { if (k) n.y = Math.max(n.y, names[k - 1].y + 14); });
  const label = (s: Slot) => (intraday ? when(s.ts) : s.n > 1 ? `${day(s.from)} to ${day(s.to)}` : day(s.to));
  const axis = [0, 0.25, 0.5, 0.75, 1].map((f) => Math.round(f * last)).filter((v, i, a) => a.indexOf(v) === i).filter((_, i, a) => W > 560 || i === 0 || i === a.length - 1);
  const i = at == null ? null : Math.min(at, last), s = i == null ? null : slots[i];
  const before = i ? slots[i - 1].c : null, here = i == null ? [] : marked.find(([k]) => k === i)?.[1] ?? [];
  const body = Math.max(1, Math.min(14, slot * 0.66));
  let chipEnd = -99;

  return (
    <div className="chart" ref={box}>
      <svg ref={svg} width={W} height={H} role="img" tabIndex={0}
        aria-label={`${candles ? "Price candles" : "Closing price"} from ${label(slots[0])} to ${label(slots[last])}. Use the arrow keys to read values.`}
        onPointerMove={(e) => move(e.clientX)} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
        onKeyDown={(e) => {
          const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
          if (d) { e.preventDefault(); setAt((v) => Math.max(0, Math.min(last, (v ?? last) + d))); }
        }}>
        {m.ticks.map((v) => <g key={v}><line className="grid" x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text x={T} y={y(v) + 4}>{num(v)}</text></g>)}
        <clipPath id={clip}><rect x={L} y={top} width={plot} height={PRICE} /></clipPath>
        {shownZones.map((z) => <rect key={z.low} className={z.mine ? "zone mine" : "zone"} x={zoneLeft} width={W - R - zoneLeft} y={z.a} height={z.h} />)}
        {marked.map(([k, list]) => {
          const showChip = x(k) - chipEnd > 18;
          if (showChip) chipEnd = x(k);
          const kind = list[0].kind;
          return <g key={k} className={`event ${kind}`}><line x1={x(k)} x2={x(k)} y1={showChip ? 17 : top} y2={bottom} />
            {showChip && <><circle cx={x(k)} cy={9} r={8} /><text x={x(k)} y={13} textAnchor="middle">{list.length > 1 ? list.length : LETTER[kind]}</text></>}</g>;
        })}
        {candles ? slots.map((c, k) => {
          const up = c.c >= c.o, a = y(Math.max(c.o, c.c)), z = y(Math.min(c.o, c.c));
          return <g key={c.ts} className={up ? "up" : "down"}>
            <line x1={x(k)} x2={x(k)} y1={y(c.h)} y2={a} /><line x1={x(k)} x2={x(k)} y1={z} y2={y(c.l)} />
            <rect className={body >= 4 ? "body" : "body solid"} x={x(k) - body / 2} width={body} y={a} height={Math.max(1, z - a)} /></g>;
        }) : <><path className="area" d={`${line(slots.map((c) => c.c), y)}L${x(last)},${top + PRICE}L${x(0)},${top + PRICE}Z`} /><path className="line" d={line(slots.map((c) => c.c), y)} /></>}
        <g clipPath={`url(#${clip})`}>{lines.map((a) => <path key={a.key} className={`average ${a.key}`} d={line(a.values, y)} />)}</g>
        {shownZones.filter((z) => z.free).map((z) => <text key={z.low} className="label" x={zoneLeft + 4} y={z.a - 4}>{z.mine ? "Your price, watched from" : "Support"} {num(z.low, z.low >= 1000 ? 0 : 1)} to {num(z.high, z.high >= 1000 ? 0 : 1)}</text>)}
        {names.map((n) => <text key={n.key} className="ink" x={W - R + 5} y={n.y}>{n.name}</text>)}
        {hasVolume && <g className="volume"><text className="label" x={L} y={volumeTop - 6}>Volume</text>
          <text x={T} y={volumeTop + 8}>{compact(m.volume)}</text><line className="axis" x1={L} x2={W - R} y1={volumeTop + VOLUME} y2={volumeTop + VOLUME} />
          {slots.map((c, k) => <rect key={c.ts} className={k === i ? "on" : ""} x={x(k) - Math.max(0.5, Math.min(14, slot * 0.7) / 2)} width={Math.max(1, Math.min(14, slot * 0.7))} y={volumeTop + VOLUME - vh(c.v)} height={vh(c.v)} />)}</g>}
        {hasPe && <g><text className="label" x={L} y={peTop - 6}>P/E on the last four quarters (dashed: middle value in this view)</text>
          <line className="mid" x1={L} x2={W - R} y1={py(mid)} y2={py(mid)} /><text x={T} y={py(mid) + 4}>{num(mid, 1)}</text>
          <path className="line thin" d={line(pe, py)} /></g>}
        {hasOi && <g><text className="label" x={L} y={oiTop - 6}>Futures open interest, all months (not from zero)</text>
          <text x={T} y={oy(oiHi) + 6}>{compact(oiHi)}</text><text x={T} y={oy(oiLo) + 2}>{compact(oiLo)}</text>
          <path className="line thin" d={line(oi, oy)} /></g>}
        {axis.map((k, n) => <text key={k} x={n === 0 ? L : n === axis.length - 1 ? W - R : x(k)} y={H - 6} textAnchor={n === 0 ? "start" : n === axis.length - 1 ? "end" : "middle"}>{intraday ? when(slots[k].ts) : day(slots[k].to)}</text>)}
        {s && i != null && <><line className="cross" x1={x(i)} x2={x(i)} y1={top} y2={bottom} />
          {!candles && <circle className="point" cx={x(i)} cy={y(s.c)} r={5} />}
          {hasPe && pe[i] != null && <circle className="point" cx={x(i)} cy={py(pe[i]!)} r={4} />}
          {hasOi && oi[i] != null && <circle className="point" cx={x(i)} cy={oy(oi[i]!)} r={4} />}</>}
      </svg>
      {s && i != null && (
        <div className="tip" style={i > last / 2 ? { left: 12 } : { right: R + 8 }}>
          <div><strong>{money ? "₹" : ""}{num(s.c)}</strong>{before != null && <span className={s.c >= before ? "up" : "down"}> {s.c >= before ? "▲" : "▼"} {num(Math.abs(s.c / before - 1) * 100)}%</span>}</div>
          <div>{label(s)}</div>
          <div>Open {num(s.o)}, high {num(s.h)}, low {num(s.l)}</div>
          {lines.map((a) => a.values[i] != null && <div key={a.key}>{a.name} {num(a.values[i], 1)}</div>)}
          {s.v > 0 && <div>Volume {num(s.v, 0)}</div>}
          {pe[i] != null && <div>P/E {num(pe[i], 1)}</div>}
          {oi[i] != null && <div>Open interest {compact(oi[i]!)}{i > 0 && !!oi[i - 1] && ` (${signed((oi[i]! / oi[i - 1]! - 1) * 100)})`}</div>}
          {here.slice(0, 5).map((e, k) => <div key={k} className="what"><i className={`mark ${e.kind}`} />{e.text}{e.note && `, ${e.note}`}</div>)}
          {here.length > 5 && <div>and {here.length - 5} more</div>}
        </div>
      )}
      {lines.length > 0 && !named && <p className="mut s">Averages: 20-day dotted, 50-day dashed, 200-day solid.</p>}
      {unit && <p className="mut s">Each candle is one {unit}, because single days would be too thin at this range.</p>}
    </div>
  );
}
