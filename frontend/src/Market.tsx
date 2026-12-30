import { useMemo, useRef, useState } from "react";
import { companyLink, day, num, pct, tone, useApi, when } from "./api";
import { isOpen, useBuys } from "./buys";
import { Impact, Research, Theme, type ResearchData } from "./Research";
import { Badge, Card, Failed, Head, Loading, N, nice, Notice, Segmented, Table, useWidth, Views } from "./ui";

type Regime = "GREEN" | "AMBER" | "RED" | "UNKNOWN";
type Input = { key: string; name: string; weight: number; unit: string; source: string; raw: number | null; score: number | null; as_of: string | null };
type Part = { key: string; name: string; weight: number; score: number | null; inputs: Input[] };
type Day = { date: string; score: string | null; regime: Regime; published_score: string | null; published_regime: Regime | null; published_at: string | null; components: Part[] };
type Point = { date: string; score: string | null; regime: Regime; nifty: number | null };
type Data = { version: string; due: string; current: boolean; day: Day | null; previous: Day | null; history: Point[] };

type Reading = { name: string; now: number; before: number; steps: number; change: number; change_unit: string; low: number; high: number; as_of: string };
type Sector = { symbol: string; name: string; above20: number; move20: number; relative: number; leader: boolean; members: { symbol: string; above20: number }[] };
type Mover = { symbol: string; industry: string; day: number | null; move5: number | null; above20: number | null; above50: number | null };
type Detail = {
  trend: { summary: string; rows: { symbol: string; close: number; averages: { days: number; value: number; distance: number; score: number }[] }[] };
  breadth: { summary: string; industries?: { industry: string; above: number; stocks: number }[]; rows: Mover[] };
  volatility: { summary: string; rows: Reading[] }; sectors: { summary: string; rows: Sector[] }; global: { summary: string; rows: Reading[] };
};

const NAME: Record<Regime, string> = { GREEN: "Green", AMBER: "Amber", RED: "Red", UNKNOWN: "Unknown" };
const MEANING: Record<Regime, string> = {
  GREEN: "Strong: most measures of the market are healthy.",
  AMBER: "Mixed: some measures of the market are healthy and others are weak.",
  RED: "Weak: most measures of the market are poor.",
  UNKNOWN: "Some inputs are missing or too old, so there is no score.",
};
const RANGES = { "3M": 63, "6M": 126, "1Y": 252, All: Infinity } as const;

const L = 54, R = 12, GAP = 40, TOP = 24;

/** Nifty 50 above, the mood below, on one time axis. */
function History({ points, picked, pick }: { points: Point[]; picked: string; pick: (d: string) => void }) {
  const [box, W] = useWidth(), [at, setAt] = useState<number | null>(null), small = W < 620, NIFTY = small ? 150 : 210, SCORE = small ? 100 : 130;
  const last = points.length - 1, scoreTop = TOP + NIFTY + GAP, bottom = scoreTop + SCORE, H = bottom + 26;
  const x = (i: number) => L + (last ? i / last : 0.5) * (W - L - R);
  const [lo, hi] = useMemo(() => { const v = points.flatMap((p) => (p.nifty == null ? [] : [p.nifty])); return [Math.min(...v), Math.max(...v)]; }, [points]);
  const ny = (v: number) => TOP + (1 - (v - lo) / (hi - lo || 1)) * NIFTY, sy = (v: number) => scoreTop + (1 - v / 100) * SCORE;
  const path = (get: (p: Point) => number | null, y: (v: number) => number) => points.map((p, i) => { const v = get(p); return v == null ? "" : `${i && get(points[i - 1]) != null ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`; }).join("");
  const score = (p: Point) => (p.score == null ? null : Number(p.score));
  const nearest = (clientX: number) => Math.max(0, Math.min(last, Math.round(((clientX - box.current!.getBoundingClientRect().left - L) / (W - L - R)) * last)));
  const i = at == null ? null : Math.min(at, last), p = i == null ? null : points[i], chosen = points.findIndex((q) => q.date === picked);
  return <figure className="plot pick" ref={box as never}>
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" tabIndex={0} aria-label="Nifty 50 and the market mood. Use the arrow keys to read values and Enter to open a day."
      onPointerMove={(e) => setAt(nearest(e.clientX))} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)} onClick={(e) => pick(points[nearest(e.clientX)].date)}
      onKeyDown={(e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (d) { e.preventDefault(); setAt((v) => Math.max(0, Math.min(last, (v ?? last) + d))); } if (e.key === "Enter" && p) pick(p.date); }}>
      <text className="ink" x={L} y={14}>Nifty 50</text>
      {nice(lo, hi, 4).map((v) => <g key={v}><line x1={L} x2={W - R} y1={ny(v)} y2={ny(v)} stroke="var(--line)" /><text x={L - 8} y={ny(v) + 4} textAnchor="end">{num(v, 0)}</text></g>)}
      <path d={path((q) => q.nifty, ny)} fill="none" stroke="var(--ink)" strokeWidth="2" strokeLinejoin="round" />
      <text className="ink" x={L} y={scoreTop - 12}>Market mood</text>
      {([["var(--uptint)", 65, 100], ["var(--warntint)", 45, 65], ["var(--downtint)", 0, 45]] as const).map(([c, a, b]) => <g key={a}><rect x={L} width={W - L - R} y={sy(b)} height={sy(a) - sy(b)} fill={c} /><text x={L - 8} y={sy(a) + 4} textAnchor="end">{a}</text></g>)}
      <path d={path(score, sy)} fill="none" stroke="var(--ink)" strokeWidth="2" strokeLinejoin="round" />
      {chosen >= 0 && chosen < last && <line x1={x(chosen)} x2={x(chosen)} y1={TOP} y2={bottom} stroke="var(--blue)" strokeWidth="2" />}
      {[0, .5, 1].map((f) => { const k = Math.round(f * last); return <text key={f} x={x(k)} y={H - 6} textAnchor={f === 0 ? "start" : f === 1 ? "end" : "middle"}>{day(points[k].date)}</text>; })}
      {p && i != null && <line x1={x(i)} x2={x(i)} y1={TOP} y2={bottom} stroke="var(--mut)" />}
    </svg>
    {p && i != null && <div className="tip" style={i > last / 2 ? { right: W - x(i) + 14 } : { left: x(i) + 14 }}><b>{num(p.nifty)}</b> {day(p.date)}<br />Mood {num(p.score, 1)}, {NAME[p.regime].toLowerCase()}</div>}
  </figure>;
}

const value = (i: Input) => i.raw == null ? "Missing" : i.unit === "% of stocks" || i.unit === "% of sectors" ? `${num(i.raw, 0)}${i.unit}`
  : i.unit.startsWith("%") ? `${i.raw > 0 ? "+" : ""}${num(i.raw)}${i.unit === "%" ? "%" : ` ${i.unit}`}` : num(i.raw);

const Pct = ({ v, unit = "%" }: { v: number | null; unit?: string }) => <td className="n">{v == null ? "–" : <span className={v > 0 ? "up" : v < 0 ? "down" : ""}>{v > 0 ? "+" : ""}{num(v)}{unit}</span>}</td>;
const Stock = ({ s }: { s: string }) => <a href={companyLink(s)}>{s}</a>;

const Readings = ({ rows, id }: { rows: Reading[]; id: string }) => <Table id={id} cols={["Reading", N("Latest"), N("Earlier"), N("Change"), N("Past-year low"), N("Past-year high"), "Latest from"]}>
  {rows.map((r) => <tr key={r.name}><td>{r.name}</td><td className="n">{num(r.now)}</td><td className="n">{num(r.before)}</td>
    <td className="n">{r.change > 0 ? "+" : ""}{num(r.change)}{r.change_unit === "%" ? "%" : ` ${r.change_unit}`}</td><td className="n">{num(r.low)}</td><td className="n">{num(r.high)}</td><td>{day(r.as_of)}</td></tr>)}</Table>;

/** The figures behind one part. */
function Behind({ part, detail }: { part: string; detail: Detail }) {
  if (part === "trend") return <><h3>The two indices</h3><Table id="why-trend" cols={["Index", N("Close"), "Average", N("Value"), N("Distance"), N("Score")]}>
    {detail.trend.rows.flatMap((r) => r.averages.map((a) => <tr key={r.symbol + a.days}><td>{r.symbol}</td><td className="n">{num(r.close)}</td><td>{a.days}-day</td><td className="n">{num(a.value)}</td><Pct v={a.distance} /><td className="n">{num(a.score, 0)}</td></tr>))}</Table></>;
  if (part === "sectors") return <><h3>Sectors, weakest first</h3><p className="mut s">Ranked by return over 20 sessions. "Leader" marks the three strongest, whose stocks feed the last input above.</p>
    <Table id="why-sectors" cols={["Sector", N("Against 20-day average"), N("Return, 20 sessions"), N("Against Nifty 100"), "Stocks above their 20-day average", "Stocks below"]}>
      {detail.sectors.rows.map((r) => { const low = r.members.filter((x) => x.above20 <= 0);
        return <tr key={r.symbol}><td><Stock s={r.symbol} /><br /><span className="mut s">{r.name}{r.leader && ", leader"}</span></td><Pct v={r.above20} /><Pct v={r.move20} /><Pct v={r.relative} unit=" points" />
          <td>{r.members.length - low.length} of {r.members.length}</td><td className="detail">{low.length ? low.map((x, i) => <span key={x.symbol}>{i > 0 && ", "}<Stock s={x.symbol} /></span>) : "None"}</td></tr>; })}</Table></>;
  if (part === "breadth") return <><h3>By industry, weakest first</h3><div className="filters">{detail.breadth.industries?.map((g) => <span className="tag" key={g.industry}>{g.industry}: {g.above} of {g.stocks}</span>)}</div>
    <p className="mut s">Stocks above their 20-day average.</p>
    <h3>Every stock, weakest first</h3><Table id="why-breadth" tall cols={["Stock", "Industry", N("Against 20-day average"), N("Against 50-day average"), N("5 sessions"), N("That day")]}>
      {detail.breadth.rows.map((r) => <tr key={r.symbol}><td><Stock s={r.symbol} /></td><td>{r.industry}</td><Pct v={r.above20} /><Pct v={r.above50} /><Pct v={r.move5} /><Pct v={r.day} /></tr>)}</Table></>;
  const list = part === "volatility" ? detail.volatility.rows : detail.global.rows;
  return <><h3>The readings</h3><p className="mut s">"Earlier" is {list[0]?.steps ?? 0} readings before.{part === "global" && " Rising yields, a rising dollar, rising oil and high US volatility lower the score."}</p><Readings id={`why-${part}`} rows={list} /></>;
}

function PartRow({ part, before, session, detail }: { part: Part; before?: number | null; session: string; detail?: Detail }) {
  const { score } = part, moved = score != null && before != null ? score - before : null;
  return <details className="part"><summary><div className="meter"><span>{part.name}</span><span className="bar1"><i style={{ width: `${score ?? 0}%` }} /></span><b>{num(score, 0)}</b>
    <p>{detail?.[part.key as keyof Detail].summary} {score == null ? "Input missing." : `${num(score * part.weight / 100, 1)} of ${part.weight} points${moved == null || Math.abs(moved) < 0.5 ? "" : `, ${moved > 0 ? "up" : "down"} ${num(Math.abs(moved), 0)} on the day before`}.`}</p></div></summary>
    <Table id="market-points" cols={["Input", N("Value"), N("Score"), N("Points"), "Data from"]}>
      {part.inputs.map((i) => <tr key={i.key}><td className="detail">{i.name}</td><td className="n">{value(i)}</td><td className="n">{num(i.score, 0)}</td>
        <td className="n">{i.score == null ? "–" : num(i.score * i.weight * part.weight / 1e4, 1)} of {num(i.weight * part.weight / 100, 1)}</td><td>{i.as_of === session ? "Same day" : day(i.as_of)}</td></tr>)}</Table>
    {detail && <div className="behind"><Behind part={part.key} detail={detail} /></div>}</details>;
}

/** Each sector's move over 20 sessions, strongest first. */
function Sectors({ rows }: { rows: Sector[] }) {
  const v = [...rows].sort((a, b) => b.move20 - a.move20), lo = Math.min(0, ...v.map((r) => r.move20)), hi = Math.max(0, ...v.map((r) => r.move20)), span = hi - lo || 1, zero = -100 * lo / span;
  return <div className="sectors" style={{ "--z": `${zero}%` } as React.CSSProperties}>{v.map((r) => <div className="div" key={r.symbol}><a href={companyLink(r.symbol)}>{r.name}</a><span><i style={{ left: `${r.move20 < 0 ? zero + 100 * r.move20 / span : zero}%`, width: `${100 * Math.abs(r.move20) / span}%`, background: `var(--${r.move20 < 0 ? "down" : "up"})` }} /></span><b className={tone(r.move20)}>{pct(r.move20)}</b></div>)}</div>;
}

const views = (at: string) => <Views label="Market views" at={at} list={[["#market", "Mood"], ["#market/research", "Research"]]} />;

export function Market({ view }: { view?: string }) {
  const buys = useBuys().data, mine = (buys?.orders ?? []).filter(isOpen).map((o) => o.symbol);
  return view === "research" ? <Research mine={mine} above={views("#market/research")} /> : <Mood mine={mine} />;
}

function Mood({ mine }: { mine: string[] }) {
  const [picked, setPicked] = useState(""), [range, setRange] = useState<keyof typeof RANGES>("1Y");
  const { data: fresh, error } = useApi<Data>(`regime${picked ? `?day=${picked}` : ""}`, 60000);
  // Keep the page in place while another day loads.
  const kept = useRef<Data>(undefined);
  if (fresh) kept.current = fresh;
  const data = fresh ?? kept.current;
  const { data: detail, error: detailError } = useApi<Detail>(data?.day ? `regime/${data.day.date}/detail` : "");
  const research = useApi<ResearchData>("research", 300000).data;
  if (!data) return error ? <><Head above={views("#market")} title="Market mood" /><div className="wrap body"><Failed error={error} /></div></> : <Loading />;
  const now = data.day;
  if (!now) return <Head above={views("#market")} title="No market mood yet" text="It is worked out after prices load." />;
  const latest = data.history[data.history.length - 1].date, isLatest = now.date === latest;
  // The inputs that cost the most points, so the reason for a low score comes first.
  const drags = now.components.flatMap((c) => c.inputs.filter((i) => i.score != null && i.score < 50).map((i) => ({ ...i, part: c.name, lost: (100 - i.score!) * i.weight * c.weight / 1e4 }))).sort((a, b) => b.lost - a.lost).slice(0, 3);
  const points = data.history.slice(-Math.min(RANGES[range], data.history.length)), change = now.score != null && data.previous?.score != null ? Number(now.score) - Number(data.previous.score) : null;
  const events = (research?.items ?? []).filter((i) => i.kind === "filing" && i.payload.materiality !== "low").slice(0, 6), run = research?.run;
  return <><Head above={views("#market")} title={now.score == null ? "The market mood is not known" : `The market mood ${isLatest ? "is" : "was"} ${NAME[now.regime].toLowerCase()}, ${num(now.score, 0)} of 100`}
    text={<>{MEANING[now.regime]} It describes conditions after the close on {day(now.date)} and never decides what is on your buy list.{change != null && Math.abs(change) >= .05 && ` It is ${num(Math.abs(change), 1)} ${change > 0 ? "higher" : "lower"} than on ${day(data.previous!.date)}.`}</>}>
    {!isLatest && <button className="btn" onClick={() => setPicked("")}>Back to the latest day</button>}</Head>
    <div className="wrap body stack"><Failed error={error ?? detailError} />
      {!data.current && <p className="note warn">There is no score for {day(data.due)} yet. The latest is from {day(latest)}. Prices need the Kite login, at the top of the page.</p>}
      <div><div className="charthead"><Segmented label="Range" options={Object.keys(RANGES) as (keyof typeof RANGES)[]} value={range} onChange={setRange} /><span className="mut s">Red ends at 45, green begins at 65. Select a day to see it in detail.</span></div>
        <History points={points} picked={now.date} pick={setPicked} /></div>
      <div className="even"><Card title="What makes it up" action="Higher is stronger or calmer. Open one to see behind it">
        {now.components.map((c) => <PartRow key={c.key} part={c} session={now.date} detail={detail} before={data.previous?.components.find((b) => b.key === c.key)?.score} />)}</Card>
        <div className="stack"><Card title="Sectors over 20 sessions" action="Strongest first">{detail ? <Sectors rows={detail.sectors.rows} /> : <Notice>Loading…</Notice>}</Card>
          {drags.length > 0 && <Card title="Holding it back most"><ul className="rows">{drags.map((i) => <li key={i.key} className="pairrow"><div><b>{i.part}</b><div className="s mut">{i.name}, {value(i)}</div></div><span className="mut nw">costs {num(i.lost, 1)} points</span></li>)}</ul></Card>}</div></div>
      {now.published_at && now.published_score !== now.score && <Notice>{`First shown as ${now.published_score == null ? "no score" : num(now.published_score, 1)} (${NAME[now.published_regime!].toLowerCase()}) on ${when(now.published_at)}, before later data arrived.`}</Notice>}
      {run && <div className="two"><Card title="Claude's briefing" action={`${day(run.run_date)}, filings of the Nifty 100`}><p className="lead small">{run.executive_summary ?? run.macro_summary}</p>{run.watch.map((t) => <Theme key={t.theme} t={t} mine={mine} />)}<p className="after"><a href="#market/research">Read it in full, with sources and earlier days</a></p></Card>
        <Card title="Company events" action="High and medium importance">{!events.length ? <p className="empty">None in this file.</p> : <ul className="rows">{events.map((i) => <li key={i.id}><div><a className="name" href={companyLink(i.symbol ?? "")}>{i.symbol}</a> <Impact value={i.payload.impact} />{mine.includes(i.symbol ?? "") && <Badge tone="blue">You hold it</Badge>}</div><p className="s mut">{i.payload.interpretation}</p></li>)}</ul>}</Card></div>}
    </div></>;
}
