import { useEffect, useRef, useState } from "react";
import { day, num, useApi, when } from "./api";
import { Badge, Card, Failed, Fold, Notice, Table, type Tone } from "./ui";

type Key = "quality" | "breakouts" | "all" | "index";
type Point = { date: string } & Record<Key, number>;
type Name = { id: number; symbol: string; name: string };
type Money = { value: number; return: number; lead: number; lead_index: number; fall: number; cash: number; costs: number; holdings: number };
type Verdict = { verdict: "early" | "ahead" | "behind" | "unclear"; t: number | null; done: number; of: number };
type Closed = Name & { since: string; until: string; sessions: number; result: number; how: "review" | "time" | "stop"; lead?: number };
type Holding = Name & { quality: number | null; valuation: number | null; since: string; value: number; result: number; leaving: boolean };
type Position = Name & { quality: number; since: string; entry: number; stop: number; close: number | null; sessions: number; value: number; result: number; leaving: boolean };
type Report = { date: string; start: string; next: string; capital: number; computed_at: string; names: Record<Key, string>; line: Point[]; review: { next: string; last: string | null };
  rules: { quality: number; fair: number; spread: number; places: number; hold: number; stop: number; months: number; trades: number };
  portfolios: { all: Money;
    quality: Money & Verdict & { companies: Holding[]; joining: (Name & { quality: number | null; valuation: number | null })[]; closed: Closed[] };
    breakouts: Money & Verdict & { companies: Position[]; buying: (Name & { quality: number; stop_below: number })[]; passed: Name[]; closed: Closed[]; missed: (Name & { date: string; why: string })[]; won?: number; average?: number; average_lead?: number } };
  evenings: { date: string; decided_at: string; on_time: boolean; fair: number; buy: string[]; first_values: Record<Key, number> | null }[] };
type Data = Report | { date: null };

const N = (label: string) => ({ label, n: true });
const signed = (v: number, d = 1) => { const x = Number(v.toFixed(d)); return `${x > 0 ? "+" : x < 0 ? "−" : ""}${num(Math.abs(x), d)}`; };
const pct = (v?: number | null, d = 1) => (v == null ? "–" : `${signed(v, d)}%`);
const points = (v: number) => `${signed(v)} points`;
const rupees = (v: number) => `₹${num(v, 0)}`;
const tone = (v: number) => (Number(v.toFixed(1)) > 0 ? "gain" : Number(v.toFixed(1)) < 0 ? "loss" : "");
const Pct = ({ v }: { v?: number | null }) => <td className="n">{v == null ? "–" : <span className={tone(v)}>{pct(v)}</span>}</td>;
const Company = ({ x }: { x: Name }) => <td><a href={`#stock/${encodeURIComponent(x.symbol)}`}>{x.symbol}</a><br /><span className="muted">{x.name}</span></td>;
const HOW = { review: "No longer qualified", time: "20 sessions over", stop: "Stop reached" } as const;
const SHORT: Record<Key, string> = { quality: "High quality, fair price", breakouts: "Breakouts", all: "All companies", index: "Nifty 100" };
const LINES: Key[] = ["quality", "breakouts", "all", "index"];
const VERDICT: Record<Verdict["verdict"], [Tone, string]> = { early: ["idle", "Too early to judge"], ahead: ["good", "Ahead by more than luck explains"], unclear: ["warning", "No clear difference"], behind: ["critical", "Behind by more than luck explains"] };

/** Return since the start, all four on one scale. */
function Lines({ line }: { line: Point[] }) {
  const [W, setW] = useState(900), [at, setAt] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setW(Math.max(300, Math.round(e.contentRect.width))));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);
  const wide = W > 640, H = 300, L = 44, R = wide ? 210 : 62, T = 14, B = 30, last = line.length;
  const get = (i: number, k: Key) => (i ? (line[i - 1][k] / 1e6 - 1) * 100 : 0);
  const all = LINES.flatMap((k) => Array.from({ length: last + 1 }, (_, i) => get(i, k)));
  const lo = Math.min(...all), hi = Math.max(...all), x = (i: number) => L + (i / last) * (W - L - R), y = (v: number) => T + (1 - (v - lo) / (hi - lo || 1)) * (H - T - B);
  const step = [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100].find((s) => (hi - lo) / s <= 5) ?? 200;
  const marks = Array.from({ length: Math.floor(hi / step) - Math.ceil(lo / step) + 1 }, (_, i) => (Math.ceil(lo / step) + i) * step);
  // Labels at the right end, moved apart where they would overlap.
  const ends = LINES.map((k) => ({ k, v: get(last, k), y: y(get(last, k)) })).sort((a, b) => a.y - b.y);
  ends.forEach((e, i) => { if (i) e.y = Math.max(e.y, ends[i - 1].y + 16); });
  const over = ends[3].y - (H - B); if (over > 0) for (let i = 3, floor = H - B; i >= 0; i--, floor -= 16) ends[i].y = Math.min(ends[i].y, floor);
  const i = at == null ? null : Math.min(at, last), move = (to: number) => setAt(Math.max(0, Math.min(last, to)));
  return <><div className="legend">{LINES.map((k) => <span key={k}><i className={`swatch ${k}`} aria-hidden="true" />{SHORT[k]}</span>)}</div>
    <div className="chart" ref={box}>
      <svg width={W} height={H} role="img" tabIndex={0} aria-label={`Return since the start. ${LINES.map((k) => `${SHORT[k]} ${pct(get(last, k))}`).join(", ")}. Use the arrow keys to read each day.`} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
        onPointerMove={(e) => move(Math.round(((e.clientX - box.current!.getBoundingClientRect().left - L) / (W - L - R)) * last))}
        onKeyDown={(e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (d) { e.preventDefault(); move((at ?? last) + d); } }}>
        {marks.map((v) => <g key={v}><line className={Math.abs(v) < step / 2 ? "axis" : "grid"} x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text x={L - 6} y={y(v) + 4} textAnchor="end">{pct(v)}</text></g>)}
        {LINES.map((k) => <path key={k} className={`line ${k}`} d={Array.from({ length: last + 1 }, (_, j) => `${j ? "L" : "M"}${x(j).toFixed(1)},${y(get(j, k)).toFixed(1)}`).join("")} />)}
        {ends.map((e) => <g key={e.k}><rect className={`swatch ${e.k}`} x={W - R + 6} y={e.y - 1} width={8} height={2} /><text className="ink" x={W - R + 18} y={e.y + 4}>{wide ? `${SHORT[e.k]} ${pct(e.v)}` : pct(e.v)}</text></g>)}
        <text x={L} y={H - 6}>{day(line[0].date)}</text>{last > 1 && <text x={W - R} y={H - 6} textAnchor="end">{day(line[last - 1].date)}</text>}
        {i != null && <><line className="cross" x1={x(i)} x2={x(i)} y1={T} y2={H - B} />{LINES.map((k) => <circle key={k} className={`point ${k}`} cx={x(i)} cy={y(get(i, k))} r={4} />)}</>}
      </svg>
      {i != null && <div className="tip" style={x(i) > (W - R) / 2 ? { left: 12 } : { right: 12 }}><div>{i ? day(line[i - 1].date) : "Start"}</div>
        {[...LINES].sort((a, b) => get(i, b) - get(i, a)).map((k) => <div key={k}><i className={`swatch ${k}`} aria-hidden="true" /><strong>{pct(get(i, k))}</strong> {SHORT[k]}</div>)}</div>}
    </div></>;
}

function Tile({ title, p, v, unit }: { title: string; p: Money; v: Verdict; unit: string }) {
  return <div className="card tile"><h3>{title}</h3><div className="figure">{pct(p.return)}</div>
    <p><Badge tone={VERDICT[v.verdict][0]}>{VERDICT[v.verdict][1]}</Badge><br /><span className="muted small">{Math.min(v.done, v.of)} of {v.of} {unit}</span></p>
    <dl><dt>Against all companies</dt><dd className={tone(p.lead)}>{points(p.lead)}</dd><dt>Against the Nifty 100</dt><dd className={tone(p.lead_index)}>{points(p.lead_index)}</dd>
      <dt>Value</dt><dd>{rupees(p.value)}</dd><dt>Not invested</dt><dd>{rupees(Math.max(0, p.cash))}</dd><dt>Largest fall from a high</dt><dd>{pct(p.fall)}</dd><dt>Costs so far</dt><dd>{rupees(p.costs)}</dd></dl></div>;
}

function Next({ d }: { d: Report }) {
  const q = d.portfolios.quality, b = d.portfolios.breakouts, due = d.review.next === d.next, leaving = q.companies.filter((x) => x.leaving), out = b.companies.filter((x) => x.leaving);
  const waiting = !d.evenings.some((x) => x.date === d.date);
  const list = (x: Name[]) => x.map((c, i) => <span key={c.id}>{i > 0 && ", "}<a href={`#stock/${encodeURIComponent(c.symbol)}`}>{c.symbol}</a></span>);
  if (waiting) return <Card title={`At the open on ${day(d.next)}`}><Notice>The companies have not been scored for {day(d.date)} yet, so nothing is decided.</Notice></Card>;
  return <Card title={`At the open on ${day(d.next)}`}>
    <h3>High quality at a fair price</h3>
    {due ? <><p>{q.companies.length ? "Monthly review." : `First purchase: ${q.joining.length} companies, about ${rupees(q.value / (q.joining.length || 1))} each.`}</p>
      {q.joining.length > 0 && <p>Buy {list(q.joining)}.</p>}{leaving.length > 0 && <p>Sell {list(leaving)}.</p>}{!q.joining.length && !leaving.length && <p>No company joins or leaves.</p>}</>
      : <p>Nothing. The next review is on {day(d.review.next)}.{(q.joining.length > 0 || leaving.length > 0) && ` On this evening's scores, ${q.joining.length} would join and ${leaving.length} would leave.`}</p>}
    <h3>Breakouts</h3>
    {!b.buying.length && !out.length && <p>Nothing. No high-quality company broke out this evening.</p>}
    {b.buying.length > 0 && <Table id="paper-buying" cols={["Buy", N("Quality"), N("Stop below the purchase")]}>{b.buying.map((x) => <tr key={x.id}><Company x={x} /><td className="n">{num(x.quality, 0)}</td><td className="n">{num(x.stop_below, 1)}%</td></tr>)}</Table>}
    {out.length > 0 && <p>Sell {list(out)}: the 20 sessions are over.</p>}
    {b.passed.length > 0 && <p className="muted">No free place for {list(b.passed)}.</p>}
  </Card>;
}

const Finished = ({ id, rows, lead }: { id: string; rows: Closed[]; lead?: boolean }) => <Table id={id} tall cols={["Company", "Bought", "Sold", N("Sessions"), N("Result after costs"), ...(lead ? [N("Against all companies")] : []), "Why"]}>
  {rows.map((x) => <tr key={`${x.id}${x.since}`}><Company x={x} /><td>{day(x.since)}</td><td>{day(x.until)}</td><td className="n">{x.sessions}</td><Pct v={x.result} />{lead && <Pct v={x.lead} />}<td>{HOW[x.how]}</td></tr>)}</Table>;

export function Paper() {
  const { data: d, error } = useApi<Data>("paper", 60000);
  if (!d) return error ? <Failed error={error} /> : <Notice>Loading…</Notice>;
  if (!d.date) return <Card title="Paper tracking"><Notice>Nothing yet. It starts after the first evening's stock screen.</Notice></Card>;
  const r = d as Report, q = r.portfolios.quality, b = r.portfolios.breakouts, k = r.rules, late = r.evenings.filter((x) => !x.on_time).length;
  return <>
    <Failed error={error} />
    <section className="card"><h2>Paper tracking</h2>
      <p>Two ideas, each followed with {rupees(r.capital)} of pretend money from {day(r.start)}. No orders are placed. Prices up to {day(r.date)}.</p>
      <p className="muted">Each idea has to beat simply holding every Nifty 100 company in equal amounts, run with the same costs. These three include charges, slippage and dividends. The Nifty 100 figure includes none of them.</p></section>
    <div className="tiles">
      <Tile title={r.names.quality} p={q} v={q} unit="full months" /><Tile title={r.names.breakouts} p={b} v={b} unit="finished trades" />
      <div className="card tile"><h3>{r.names.all}</h3><div className="figure">{pct(r.portfolios.all.return)}</div><p className="muted small">The mark both ideas have to beat</p>
        <dl><dt>Nifty 100, without dividends</dt><dd>{pct(r.portfolios.all.return - r.portfolios.all.lead_index)}</dd><dt>Value</dt><dd>{rupees(r.portfolios.all.value)}</dd><dt>Largest fall from a high</dt><dd>{pct(r.portfolios.all.fall)}</dd><dt>Costs so far</dt><dd>{rupees(r.portfolios.all.costs)}</dd></dl></div></div>
    <Card title="Return since the start">{r.line.length ? <Lines line={r.line} /> : <Notice>The first purchases are at the open on {day(r.start)}. The chart starts that evening.</Notice>}</Card>
    <Next d={r} />
    {q.companies.length > 0 && <Card title={`High quality at a fair price: ${q.companies.length} companies held`}>
      <Table id="paper-quality" tall cols={["Company", N("Quality"), N("Valuation"), "Bought", N("Value"), N("Result after buying costs"), "Next review"]}>
        {q.companies.map((x) => <tr key={x.id}><Company x={x} /><td className="n">{num(x.quality, 0)}</td><td className="n">{num(x.valuation, 0)}</td><td>{day(x.since)}</td><td className="n">{rupees(x.value)}</td><Pct v={x.result} /><td>{x.leaving ? "Would leave" : "Stays"}</td></tr>)}</Table></Card>}
    {b.companies.length > 0 && <Card title={`Breakouts: ${b.companies.length} of ${k.places} places used`}>
      <Table id="paper-breakouts" cols={["Company", N("Quality"), "Bought", N("Price paid"), N("Close"), N("Stop"), N("Session"), N("Result after buying costs")]}>
        {b.companies.map((x) => <tr key={x.id}><Company x={x} /><td className="n">{num(x.quality, 0)}</td><td>{day(x.since)}</td><td className="n">₹{num(x.entry)}</td><td className="n">₹{num(x.close)}</td><td className="n">₹{num(x.stop)}</td><td className="n">{x.sessions} of {k.hold}</td><Pct v={x.result} /></tr>)}</Table></Card>}
    {b.closed.length > 0 && <Fold title="Finished breakouts" note={`${b.done}, ${num(b.won, 0)}% made money, ${pct(b.average)} each on average, ${points(b.average_lead ?? 0)} against all companies`}><Finished id="paper-breakouts-done" rows={b.closed} lead /></Fold>}
    {q.closed.length > 0 && <Fold title="Companies sold from the quality portfolio" note={`${q.closed.length}`}><Finished id="paper-quality-done" rows={q.closed} /></Fold>}
    {r.line.length > 0 && <Fold title="Daily values" note="The chart as a table"><Table id="paper-days" tall cols={["Day", ...LINES.map((x) => N(SHORT[x]))]}>
      {[...r.line].reverse().map((x) => <tr key={x.date}><td>{day(x.date)}</td>{LINES.map((c) => <td className="n" key={c}>{rupees(x[c])}</td>)}</tr>)}</Table></Fold>}
    <Card title="How much this can show">
      <p>Each idea is judged once: the first after {k.months} full months, the second after {k.trades} finished trades. That is enough to expose an idea that does badly, but not to prove a small edge.</p>
      <p>Replayed over December 2024 to December 2026, the first idea led by about 0.3% a month. To pass after a year it needs about 0.7% a month. The second led by about 0.3% a trade and needs about 2.4%, over roughly 13 months of trades. Its account also grew less than holding every company: 3.9% against 8.9% a year. If the leads stay this small, expect "No clear difference".</p></Card>
    <Fold title="The rules" note="Fixed on 29 December 2026">
      <h3>High quality at a fair price</h3><p>Hold every company with a quality score of {k.quality} or more and a valuation score of {k.fair} or more, in equal amounts. Review at the first open of each month, using the scores of the evening before, and sell only companies that no longer qualify. Cut a holding back when it is more than {num(k.spread, 0)}% above its equal share.</p>
      <h3>Breakouts</h3><p>Buy a company with a quality score of {k.quality} or more when it closes above its highest price of the 20 sessions before, on 1.5 times its usual volume, while its price is above its 50-day average and that is above its 200-day average. Buy at the next open with a tenth of the account, best quality first, at most {k.places} at a time. Sell at the open {k.hold} sessions later, or at a stop {k.stop} ATR below the purchase. ATR is the usual daily range.</p>
      <h3>Both</h3><p>The market score plays no part. Parts of shares are allowed, so the result shows the rule and not the size of the account. If a rule changes, tracking starts again from zero.</p></Fold>
    <Fold title="Evening log" note={late ? `${late} of ${r.evenings.length} decisions stored late` : "Every decision was stored before the next open"}>
      <p className="muted">A decision can change until the next session opens, and never after that. Values are worked out again each evening, so "first shown" is kept to reveal any later correction.</p>
      <Table id="paper-log" tall cols={["Evening", "Decided", "In time", N("Companies that qualify"), "Breakouts to buy", N("Quality, first shown"), N("Breakouts, first shown")]}>
        {r.evenings.map((x) => <tr key={x.date}><td>{day(x.date)}</td><td>{when(x.decided_at)}</td><td><Badge tone={x.on_time ? "good" : "warning"}>{x.on_time ? "Yes" : "Late"}</Badge></td><td className="n">{x.fair}</td><td className="detail">{x.buy.join(", ") || "None"}</td>
          <td className="n">{x.first_values ? rupees(x.first_values.quality) : "–"}</td><td className="n">{x.first_values ? rupees(x.first_values.breakouts) : "–"}</td></tr>)}</Table></Fold>
  </>;
}
