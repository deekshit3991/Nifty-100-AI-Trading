import { useEffect, useMemo, useRef, useState } from "react";
import { day, num, useApi, when } from "./api";
import { signed } from "./Chart";
import { Badge, Card, Failed, Notice, Segmented, Table, type Tone } from "./ui";

type Regime = "GREEN" | "AMBER" | "RED" | "UNKNOWN";
type Input = { key: string; name: string; weight: number; unit: string; source: string; raw: number | null; score: number | null; as_of: string | null };
type Part = { key: string; name: string; weight: number; score: number | null; inputs: Input[] };
type Day = { date: string; score: string | null; regime: Regime; published_score: string | null; published_regime: Regime | null; published_at: string | null; components: Part[] };
type Point = { date: string; score: string | null; regime: Regime; nifty: number | null };
type Data = { version: string; due: string; current: boolean; day: Day | null; previous: Day | null; history: Point[];
  record: { regime: Regime; sessions: number; average: number; rose: number; worst: number; swing: number }[] };

type Reading = { name: string; now: number; before: number; steps: number; change: number; change_unit: string; low: number; high: number; as_of: string };
type Sector = { symbol: string; name: string; above20: number; move20: number; relative: number; leader: boolean; members: { symbol: string; above20: number }[] };
type Mover = { symbol: string; industry: string; day: number | null; move5: number | null; above20: number | null; above50: number | null };
type Detail = {
  trend: { summary: string; rows: { symbol: string; close: number; averages: { days: number; value: number; distance: number; score: number }[] }[] };
  breadth: { summary: string; industries?: { industry: string; above: number; stocks: number }[]; rows: Mover[] };
  volatility: { summary: string; rows: Reading[] }; sectors: { summary: string; rows: Sector[] }; global: { summary: string; rows: Reading[] };
};

const TONE: Record<Regime, Tone> = { GREEN: "good", AMBER: "warning", RED: "critical", UNKNOWN: "idle" };
const NAME: Record<Regime, string> = { GREEN: "Green", AMBER: "Amber", RED: "Red", UNKNOWN: "Unknown" };
const MEANING: Record<Regime, string> = {
  GREEN: "Strong: most measures of the market are healthy.",
  AMBER: "Mixed: some measures of the market are healthy and others are weak.",
  RED: "Weak: most measures of the market are poor.",
  UNKNOWN: "Some inputs are missing or too old, so there is no score.",
};
const RANGES = { "3M": 63, "6M": 126, "1Y": 252, All: Infinity } as const;
const Label = ({ r }: { r: Regime }) => <Badge tone={TONE[r]}>{NAME[r]}</Badge>;

const L = 8, R = 52, NIFTY = 170, SCORE = 170, GAP = 30, TOP = 22;

/** Nifty 50 above, score below, on one time axis. */
function History({ points, picked, pick }: { points: Point[]; picked: string; pick: (d: string) => void }) {
  const [W, setW] = useState(960), [at, setAt] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setW(Math.max(300, Math.round(e.contentRect.width))));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);
  const last = points.length - 1, scoreTop = TOP + NIFTY + GAP, bottom = scoreTop + SCORE, H = bottom + 26;
  const x = (i: number) => L + (last ? i / last : 0.5) * (W - L - R);
  const [lo, hi] = useMemo(() => {
    const v = points.flatMap((p) => (p.nifty == null ? [] : [p.nifty]));
    return [Math.min(...v), Math.max(...v)];
  }, [points]);
  const ny = (v: number) => TOP + (1 - (v - lo) / (hi - lo || 1)) * NIFTY, sy = (v: number) => scoreTop + (1 - v / 100) * SCORE;
  const path = (get: (p: Point) => number | null, y: (v: number) => number) => points.map((p, i) => {
    const v = get(p);
    return v == null ? "" : `${i && get(points[i - 1]) != null ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
  }).join("");
  const score = (p: Point) => (p.score == null ? null : Number(p.score));
  const nearest = (clientX: number) => Math.max(0, Math.min(last, Math.round(((clientX - box.current!.getBoundingClientRect().left - L) / (W - L - R)) * last)));
  const i = at == null ? null : Math.min(at, last), p = i == null ? null : points[i], chosen = points.findIndex((q) => q.date === picked);
  return <div className="chart pick" ref={box}>
    <svg width={W} height={H} role="img" tabIndex={0} aria-label="Nifty 50 and the market score. Use the arrow keys to read values and Enter to open a day."
      onPointerMove={(e) => setAt(nearest(e.clientX))} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)} onClick={(e) => pick(points[nearest(e.clientX)].date)}
      onKeyDown={(e) => {
        const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
        if (d) { e.preventDefault(); setAt((v) => Math.max(0, Math.min(last, (v ?? last) + d))); }
        if (e.key === "Enter" && p) pick(p.date);
      }}>
      <text x={L} y={12}>Nifty 50</text>
      {[hi, lo].map((v) => <g key={v}><line className="grid" x1={L} x2={W - R} y1={ny(v)} y2={ny(v)} /><text x={W - R + 6} y={ny(v) + 4}>{num(v, 0)}</text></g>)}
      <path className="line" d={path((q) => q.nifty, ny)} />
      <text x={L} y={scoreTop - 8}>Market score</text>
      {([["GREEN", 65, 100], ["AMBER", 45, 65], ["RED", 0, 45]] as const).map(([k, a, b]) => <g key={k}>
        <rect className={`band ${k}`} x={L} width={W - L - R} y={sy(b)} height={sy(a) - sy(b)} />
        <text x={W - R + 6} y={(sy(a) + sy(b)) / 2 + 4}>{NAME[k]}</text></g>)}
      <path className="line" d={path(score, sy)} />
      {chosen >= 0 && <line className="picked" x1={x(chosen)} x2={x(chosen)} y1={TOP} y2={bottom} />}
      <text x={L} y={H - 6}>{day(points[0].date)}</text><text x={W - R} y={H - 6} textAnchor="end">{day(points[last].date)}</text>
      {p && i != null && <><line className="cross" x1={x(i)} x2={x(i)} y1={TOP} y2={bottom} />
        {p.nifty != null && <circle className="point" cx={x(i)} cy={ny(p.nifty)} r={4} />}
        {p.score != null && <circle className="point" cx={x(i)} cy={sy(Number(p.score))} r={4} />}</>}
    </svg>
    {p && i != null && <div className="tip" style={i > last / 2 ? { left: 12 } : { right: R + 8 }}>
      <div><strong>{num(p.score, 1)}</strong> {NAME[p.regime]}</div><div>{day(p.date)}</div><div>Nifty 50 {num(p.nifty)}</div></div>}
  </div>;
}

const value = (i: Input) => i.raw == null ? "Missing" : i.unit === "% of stocks" || i.unit === "% of sectors" ? `${num(i.raw, 0)}${i.unit}`
  : i.unit.startsWith("%") ? `${i.raw > 0 ? "+" : ""}${num(i.raw)}${i.unit === "%" ? "%" : ` ${i.unit}`}` : num(i.raw);

const N = (label: string) => ({ label, n: true });
const Pct = ({ v, unit = "%" }: { v: number | null; unit?: string }) => <td className="n">{v == null ? "–" : <span className={v > 0 ? "gain" : v < 0 ? "loss" : ""}>{v > 0 ? "+" : ""}{num(v)}{unit}</span>}</td>;
const Stock = ({ s }: { s: string }) => <a href={`#stock/${encodeURIComponent(s)}`}>{s}</a>;

const Readings = ({ rows, id }: { rows: Reading[]; id: string }) => <Table id={id} cols={["Reading", N("Latest"), N("Earlier"), N("Change"), N("Past-year low"), N("Past-year high"), "Latest from"]}>
  {rows.map((r) => <tr key={r.name}><td>{r.name}</td><td className="n">{num(r.now)}</td><td className="n">{num(r.before)}</td>
    <td className="n">{r.change > 0 ? "+" : ""}{num(r.change)}{r.change_unit === "%" ? "%" : ` ${r.change_unit}`}</td><td className="n">{num(r.low)}</td><td className="n">{num(r.high)}</td><td>{day(r.as_of)}</td></tr>)}</Table>;

/** The figures behind one part. */
function Behind({ part, detail }: { part: string; detail: Detail }) {
  if (part === "trend") return <><h3>The two indices</h3><Table id="why-trend" cols={["Index", N("Close"), "Average", N("Value"), N("Distance"), N("Score")]}>
    {detail.trend.rows.flatMap((r) => r.averages.map((a) => <tr key={r.symbol + a.days}><td>{r.symbol}</td><td className="n">{num(r.close)}</td><td>{a.days}-day</td><td className="n">{num(a.value)}</td><Pct v={a.distance} /><td className="n">{num(a.score, 0)}</td></tr>))}</Table></>;
  if (part === "sectors") return <><h3>Sectors, weakest first</h3><p className="muted small">Ranked by return over 20 sessions. "Leader" marks the three strongest, whose stocks feed the last input above.</p>
    <Table id="why-sectors" cols={["Sector", N("Against 20-day average"), N("Return, 20 sessions"), N("Against Nifty 100"), "Stocks above their 20-day average", "Stocks below"]}>
      {detail.sectors.rows.map((r) => { const low = r.members.filter((x) => x.above20 <= 0);
        return <tr key={r.symbol}><td><Stock s={r.symbol} /><br /><span className="muted">{r.name}{r.leader && " · Leader"}</span></td><Pct v={r.above20} /><Pct v={r.move20} /><Pct v={r.relative} unit=" points" />
          <td>{r.members.length - low.length} of {r.members.length}</td><td className="detail">{low.length ? low.map((x, i) => <span key={x.symbol}>{i > 0 && ", "}<Stock s={x.symbol} /></span>) : "None"}</td></tr>; })}</Table></>;
  if (part === "breadth") return <><h3>By industry, weakest first</h3><div className="filters">{detail.breadth.industries?.map((g) => <span className="chip" key={g.industry}>{g.industry}: {g.above} of {g.stocks}</span>)}</div>
    <p className="muted small">Stocks above their 20-day average.</p>
    <h3>Every stock, weakest first</h3><Table id="why-breadth" tall cols={["Stock", "Industry", N("Against 20-day average"), N("Against 50-day average"), N("5 sessions"), N("That day")]}>
      {detail.breadth.rows.map((r) => <tr key={r.symbol}><td><Stock s={r.symbol} /></td><td>{r.industry}</td><Pct v={r.above20} /><Pct v={r.above50} /><Pct v={r.move5} /><Pct v={r.day} /></tr>)}</Table></>;
  const list = part === "volatility" ? detail.volatility.rows : detail.global.rows;
  return <><h3>The readings</h3><p className="muted small">"Earlier" is {list[0]?.steps ?? 0} readings before.{part === "global" && " Rising yields, a rising dollar, rising oil and high US volatility lower the score."}</p><Readings id={`why-${part}`} rows={list} /></>;
}

function PartRow({ part, before, session, detail }: { part: Part; before?: number | null; session: string; detail?: Detail }) {
  const { score } = part, moved = score != null && before != null ? score - before : null;
  return <details className="part"><summary><strong>{part.name}</strong><span className="n">{num(score, 0)}</span>
    <span className="meter" aria-hidden="true"><i style={{ width: `${score ?? 0}%` }} /></span>
    <span className="muted">{score == null ? "Input missing" : `${num(score * part.weight / 100, 1)} of ${part.weight} points${moved == null || Math.abs(moved) < 0.5 ? "" : `, ${moved > 0 ? "▲" : "▼"} ${num(Math.abs(moved), 0)}`}`}</span>
    <span className="why">{detail?.[part.key as keyof Detail].summary}</span></summary>
    <Table id="market-points" cols={["Input", N("Value"), N("Score"), N("Points"), "Data from"]}>
      {part.inputs.map((i) => <tr key={i.key}><td className="detail">{i.name}</td><td className="n">{value(i)}</td><td className="n">{num(i.score, 0)}</td>
        <td className="n">{i.score == null ? "–" : num(i.score * i.weight * part.weight / 1e4, 1)} of {num(i.weight * part.weight / 100, 1)}</td><td>{i.as_of === session ? "Same day" : day(i.as_of)}</td></tr>)}</Table>
    {detail && <div className="behind"><Behind part={part.key} detail={detail} /></div>}</details>;
}

export function Market() {
  const [picked, setPicked] = useState(""), [range, setRange] = useState<keyof typeof RANGES>("1Y");
  const { data: fresh, error } = useApi<Data>(`regime${picked ? `?day=${picked}` : ""}`, 60000);
  // Keep the page in place while another day loads.
  const kept = useRef<Data>(undefined);
  if (fresh) kept.current = fresh;
  const data = fresh ?? kept.current;
  const { data: detail, error: detailError } = useApi<Detail>(data?.day ? `regime/${data.day.date}/detail` : "");
  if (!data) return error ? <Failed error={error} /> : <Notice>Loading…</Notice>;
  const now = data.day;
  if (!now) return <Card title="Market score"><Notice>No score yet. It is worked out after prices load.</Notice></Card>;
  const latest = data.history[data.history.length - 1].date, isLatest = now.date === latest;
  // The inputs that cost the most points, so the reason for a low score comes first.
  const drags = now.components.flatMap((c) => c.inputs.filter((i) => i.score != null && i.score < 50).map((i) => ({ ...i, part: c.name, lost: (100 - i.score!) * i.weight * c.weight / 1e4 })))
    .sort((a, b) => b.lost - a.lost).slice(0, 3);
  const points = data.history.slice(-Math.min(RANGES[range], data.history.length));
  const change = now.score != null && data.previous?.score != null ? Number(now.score) - Number(data.previous.score) : null;
  return <>
    <div className="hero"><div><h1>Market score</h1><p className="muted">How strong is the market? After the close on {day(now.date)}</p></div>
      {!isLatest && <button onClick={() => setPicked("")}>Back to latest</button>}</div>
    <Failed error={error ?? detailError} />
    {!data.current && <p className="alert" role="alert">There is no score for {day(data.due)} yet. The latest score is from {day(latest)}. Log in to Kite on the Status page to load prices.</p>}
    <section className="card lead"><div className="price"><strong>{now.score == null ? "No score" : num(now.score, 1)}</strong><Label r={now.regime} />
      {change != null && <span className="muted">{change > 0 ? "▲" : change < 0 ? "▼" : ""} {num(Math.abs(change), 1)} since {day(data.previous!.date)}</span>}</div>
      <p>{MEANING[now.regime]}</p>
      {drags.length > 0 && <><p className="small"><strong>Holding it back most</strong></p><ul className="drags">{drags.map((i) => <li key={i.key}>{i.part}: {i.name}, {value(i)} <span className="muted">(costs {num(i.lost, 1)} points)</span></li>)}</ul></>}
      <p className="muted small">This describes conditions. It is not a signal to buy or sell.</p>
      {now.published_at && now.published_score !== now.score && <p className="muted small">{`First shown as ${now.published_score == null ? "no score" : num(now.published_score, 1)} (${NAME[now.published_regime!]}) on ${when(now.published_at)}, before later data arrived.`}</p>}
    </section>
    <Card title="What makes up the score"><Notice>Each part runs from 0 to 100, and higher means stronger or calmer. Open one to see the sectors, stocks and readings behind it.</Notice>
      {now.components.map((c) => <PartRow key={c.key} part={c} session={now.date} detail={detail} before={data.previous?.components.find((b) => b.key === c.key)?.score} />)}</Card>
    <Card title="History" action={<Segmented label="Range" options={Object.keys(RANGES) as (keyof typeof RANGES)[]} value={range} onChange={setRange} />}>
      <History points={points} picked={now.date} pick={setPicked} /><p className="muted small">Select a day to see its score in detail.</p></Card>
    <Card title="What happened next"><Notice>What the Nifty 50 did over the 20 sessions after each label. The weights are starting guesses and the periods overlap, so treat the score as a description, not a forecast.</Notice>
      <Table id="market-record" cols={["Label", { label: "Sessions", n: true }, { label: "Average", n: true }, { label: "Rose", n: true }, { label: "Usual swing", n: true }, { label: "Worst", n: true }]}>
        {data.record.map((r) => <tr key={r.regime}><td><Label r={r.regime} /></td><td className="n">{r.sessions}</td><td className="n">{signed(r.average)}</td>
          <td className="n">{num(r.rose, 0)}%</td><td className="n">±{num(r.swing, 1)}%</td><td className="n">{signed(r.worst)}</td></tr>)}</Table></Card>
  </>;
}
