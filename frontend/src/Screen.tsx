import { Fragment, useState } from "react";
import { day, num, useApi, when } from "./api";
import { Badge, Card, Failed, Fold, Notice, Segmented, Source, Table, type Tone } from "./ui";

type Result = "meets" | "check" | "hold" | "below" | "none";
type CheckItem = { level: "hold" | "check"; kind: string; text: string; url: string | null };
type Row = { symbol: string; name: string; industry: string; quality: string | null; valuation: string | null; result: Result; model: string | null;
  parts: { quality: Record<string, number | null>; valuation: Record<string, number | null> }; why_quality: string; why_valuation: string; checks: CheckItem[]; computed_at: string };
type Overview = { date: string | null; quality_mark: number; valuation_mark: number; rows: Row[]; part_names: Record<string, string>;
  methods: { model: string; parts: { name: string; weight: number }[]; not_covered: string }[] };
type Input = { name: string; weight: number; unit: string; raw: number | null; note: string; score: number | null; as_of: string | null; peer: number | null; zero_at: number | null; full_at: number | null };
type Part = { key: string; name: string; weight: number; score: number | null; inputs: Input[] };
type Measure = { name: string; weight: number; now: number | null; loss: boolean; own_middle: number | null; own: number | null; peer_middle: number | null; peers: number | null; sessions: number };
type Detail = {
  model: string | null; why_quality: string; why_valuation: string; basis: string; period_end: string | null; not_covered: string; group: string | null; quality: Part[]; checks: CheckItem[]; result: Result;
  valuation: { group: string | null; basis: string; period_end: string | null; capped: boolean; parts: { key: string; name: string; weight: number; score: number | null }[]; measures: Measure[]; growth: Input | null } | null;
  facts: { traded?: number; spread_bps?: number; results_on?: string; promoter_pct?: number; pledged_pct?: number | null; holding_on?: string; holding_url?: string };
};
type One = { date: string | null; quality: string | null; valuation: string | null; detail: Detail; quality_mark: number; valuation_mark: number;
  published_quality: string | null; published_valuation: string | null; published_at: string | null; before: { date: string; quality: string | null; valuation: string | null } | null };

const RESULT: Record<Result, [Tone, string]> = {
  meets: ["good", "Meets both marks"], check: ["warning", "Meets both, read first"], hold: ["warning", "Meets both, wait"], below: ["idle", "Below a mark"], none: ["idle", "No score"],
};
const N = (label: string) => ({ label, n: true });
const figure = (v: number | null, unit: string) => v == null ? "–" : unit === "x" ? `${num(v, 1)}x` : unit === "%" ? `${num(v, 1)}%` : `${num(v, 1)} ${unit}`;
const shown = (i: Input) => i.note || figure(i.raw, i.unit);
const times = (v: number | null) => (v == null ? "–" : `${num(v, 1)}x`);

const Score = ({ v, mark }: { v: string | null; mark: number }) => v == null ? <span className="muted">–</span>
  : <span className="score"><strong>{num(v, 0)}</strong><span className="meter" aria-hidden="true"><i style={{ width: `${v}%` }} /><b style={{ left: `${mark}%` }} /></span></span>;

const PartHead = ({ name, score, weight, why }: { name: string; score: number | null; weight: number; why?: string }) => <summary><strong>{name}</strong><span className="n">{num(score, 0)}</span>
  <span className="meter" aria-hidden="true"><i style={{ width: `${score ?? 0}%` }} /></span>
  <span className="muted">{score == null ? "Too little data" : `${num(score * weight / 100, 1)} of ${weight} points`}</span>{why && <span className="why">{why}</span>}</summary>;

/** The two inputs that cost a part the most. */
const weakest = (p: Part) => {
  const low = p.inputs.filter((i) => i.score != null && i.score < 60).sort((a, b) => (100 - b.score!) * b.weight - (100 - a.score!) * a.weight).slice(0, 2);
  const gone = p.inputs.filter((i) => i.score == null);
  return [low.length ? `Held back by: ${low.map((i) => `${i.name.toLowerCase()} (${shown(i)})`).join("; ")}.` : "", gone.length ? `Not known: ${gone.map((i) => i.name.toLowerCase()).join("; ")}.` : ""].join(" ").trim();
};

/** Everything behind one company's two scores. Used on the Screen page and the Stock page. */
export function Scores({ symbol, heading }: { symbol: string; heading?: boolean }) {
  const { data, error } = useApi<One>(`instruments/${encodeURIComponent(symbol)}/screen`);
  if (!data) return error ? <Failed error={error} /> : <Notice>Loading…</Notice>;
  if (!data.date) return heading ? null : <Notice>No scores yet.</Notice>;
  const d = data.detail, v = d.valuation, f = d.facts;
  const body = <div className="behind flat">
    <div className="facts">
      <div><h3>Quality</h3><div className="figure">{data.quality == null ? "No score" : num(data.quality, 0)}</div><Notice>{d.why_quality || `Mark ${data.quality_mark}. ${d.model}, ${d.basis} accounts to ${day(d.period_end)}.`}</Notice></div>
      <div><h3>Valuation</h3><div className="figure">{data.valuation == null ? "No score" : num(data.valuation, 0)}</div><Notice>{d.why_valuation || `Mark ${data.valuation_mark}. Higher means cheaper.${v?.capped ? " Held at 50 because profit has fallen two years running, so a low price may be deserved." : ""}`}</Notice></div>
      <div><h3>Result</h3><p><Badge tone={RESULT[d.result][0]}>{RESULT[d.result][1]}</Badge></p>{data.before && <Notice>On {day(data.before.date)}: quality {num(data.before.quality, 0)}, valuation {num(data.before.valuation, 0)}.</Notice>}</div>
    </div>
    {d.checks.map((c, i) => <p key={i} className="alert soft">{c.level === "hold" ? "Wait: " : "Read first: "}{c.text} <Source url={c.url} /></p>)}
    {d.quality.length > 0 && <div><h3>What makes up quality</h3>
      {d.quality.map((p) => <details className="part" key={p.key}><PartHead name={p.name} score={p.score} weight={p.weight} why={weakest(p)} />
        <Table id="screen-inputs" cols={["Input", N("Value"), N(d.group ? "Middle of peers" : "Peers"), N("Scores 0 at"), N("Scores 100 at"), N("Score"), N("Weight"), "Data to"]}>
          {p.inputs.map((i) => <tr key={i.name}><td className="detail">{i.name}</td><td className="n">{i.score == null ? <span className="muted">{i.note}</span> : shown(i)}</td><td className="n">{figure(i.peer, i.unit)}</td>
            <td className="n">{i.unit ? figure(i.zero_at, i.unit) : "Qualified"}</td><td className="n">{i.unit ? figure(i.full_at, i.unit) : "Clean"}</td><td className="n">{num(i.score, 0)}</td><td className="n">{i.weight}%</td><td>{day(i.as_of)}</td></tr>)}</Table></details>)}
      <p className="muted small">{d.not_covered}{d.group ? ` Peers: ${d.group}.` : " There are fewer than three close peers to compare with."}</p></div>}
    {v && <div><h3>What makes up valuation</h3>
      {v.parts.map((p) => <details className="part" key={p.key}><PartHead name={p.name} score={p.score} weight={p.weight} />
        {p.key === "support" ? <><Table id="screen-support" cols={["Input", N("Value"), N("Score"), N("Weight")]}>
          {v.growth && <tr><td className="detail">{v.growth.name}</td><td className="n">{shown(v.growth)}</td><td className="n">{num(v.growth.score, 0)}</td><td className="n">{v.growth.weight}%</td></tr>}
          {d.quality.filter((q) => ["returns", "balance", "assets"].includes(q.key)).map((q) => <tr key={q.key}><td>{q.name}, from the quality score</td><td className="n">–</td><td className="n">{num(q.score, 0)}</td><td className="n">30%</td></tr>)}</Table>
          <p className="muted small">A low price means little if the business is shrinking or weak, so these count too.</p></>
          : <Table id={`screen-${p.key}`} cols={["Measure", N("Now"), N(p.key === "own" ? "Own middle value" : "Middle of peers"), N(p.key === "own" ? "Cheaper than on" : "Cheaper than"), N("Weight")]}>
            {v.measures.map((m) => { const [mid, rank] = p.key === "own" ? [m.own_middle, m.own] : [m.peer_middle, m.peers];
              return <tr key={m.name}><td className="detail">{m.name}</td><td className="n">{m.loss ? "Negative" : times(m.now)}</td><td className="n">{times(mid)}</td>
                <td className="n">{rank == null ? <span className="muted">Too little data</span> : `${num(rank, 0)}% of ${p.key === "own" ? "days" : "the group"}`}</td><td className="n">{m.weight}%</td></tr>; })}</Table>}</details>)}
      <p className="muted small">{v.group ? `Peers: ${v.group}.` : "No group of close peers is large enough, so its own past counts for more."} The price-to-earnings figure leaves out one-off items, so it can differ from the one on the Stock page.</p></div>}
    <p className="muted small">{[f.results_on && `Next results: ${day(f.results_on)}`, f.traded && `Usually traded each day: ₹${num(f.traded / 1e7, 0)} crore`, f.spread_bps != null ? `Bid-offer gap: ${num(f.spread_bps, 1)} basis points` : "Bid-offer gap: no quotes collected yet",
      f.promoter_pct != null && `Promoters hold ${num(f.promoter_pct, 1)}%${f.pledged_pct ? `, of which ${num(f.pledged_pct, 1)}% is pledged` : ""}`].filter(Boolean).join(" · ")} <Source url={f.holding_url}>Shareholding file</Source></p>
    {data.published_at && (num(data.published_quality, 0) !== num(data.quality, 0) || num(data.published_valuation, 0) !== num(data.valuation, 0)) && <p className="muted small">First shown on {when(data.published_at)} as quality {num(data.published_quality, 0)} and valuation {num(data.published_valuation, 0)}, before later data arrived.</p>}
  </div>;
  return heading ? <Card title="Quality and valuation scores" action={<span className="muted">After the close on {day(data.date)}</span>}>{body}</Card> : body;
}

const SORTS = ["Quality", "Valuation", "Name"] as const, SHOW = ["Meets both", "All", "No score"] as const;

export function Screen() {
  const { data, error } = useApi<Overview>("screen", 60000);
  const [show, setShow] = useState<(typeof SHOW)[number]>("Meets both"), [sort, setSort] = useState<(typeof SORTS)[number]>("Quality");
  const [q, setQ] = useState(""), [industry, setIndustry] = useState(""), [open, setOpen] = useState("");
  if (!data) return error ? <Failed error={error} /> : <Notice>Loading…</Notice>;
  if (!data.date) return <Card title="Stock screen"><Notice>No scores yet. They are worked out after prices load.</Notice></Card>;
  const meets = (r: Row) => r.result === "meets" || r.result === "check" || r.result === "hold";
  const rows = data.rows.filter((r) => (show === "All" || (show === "Meets both" ? meets(r) : r.quality == null || r.valuation == null)) && (!industry || r.industry === industry)
    && `${r.symbol} ${r.name}`.toLowerCase().includes(q.toLowerCase()));
  const key = sort === "Valuation" ? "valuation" : "quality";
  if (sort !== "Name") rows.sort((a, b) => Number(b[key] ?? -1) - Number(a[key] ?? -1));
  const parts = (r: Row, best: boolean) => {
    const p = Object.entries(r.parts.quality).filter((x): x is [string, number] => x[1] != null && x[0] !== "governance").sort((a, b) => best ? b[1] - a[1] : a[1] - b[1])[0];
    return p ? `${data.part_names[p[0]]} ${p[1]}` : "–";
  };
  const count = (f: (r: Row) => boolean) => data.rows.filter(f).length;
  const toggle = (s: string) => setOpen(open === s ? "" : s);
  return <>
    <div className="hero"><div><h1>Stock screen</h1><p className="muted">Which companies are strong, and which are reasonably priced? After the close on {day(data.date)}</p></div></div>
    <Failed error={error} />
    <section className="card lead"><p><strong>{count(meets)} of {data.rows.length}</strong> companies meet both marks: quality of {data.quality_mark} or more, and valuation of {data.valuation_mark} or more. {count((r) => Number(r.quality) >= data.quality_mark)} meet the quality mark and {count((r) => Number(r.valuation) >= data.valuation_mark)} the valuation mark. {count((r) => r.result === "none")} lack at least one score.</p>
      <p className="muted small">The weights and marks are starting guesses. Meeting them is not a signal to buy.</p></section>
    <Card title={`Companies (${rows.length})`} action={<div className="filters">
      <Segmented label="Show" options={SHOW} value={show} onChange={setShow} /><Segmented label="Sort by" options={SORTS} value={sort} onChange={setSort} />
      <select aria-label="Industry" value={industry} onChange={(e) => setIndustry(e.target.value)}><option value="">All industries</option>{[...new Set(data.rows.map((r) => r.industry))].sort().map((i) => <option key={i}>{i}</option>)}</select>
      <input type="search" placeholder="Search" aria-label="Search companies" value={q} onChange={(e) => setQ(e.target.value)} /></div>}>
      <Notice>Select a company to see what is behind its scores. The small line on each bar is the mark.</Notice>
      {!rows.length ? <Notice>Nothing matches.</Notice> : <Table id="screen" cols={["Company", "Quality", "Valuation", "Strongest part", "Weakest part", "Result"]}>
        {rows.map((r) => <Fragment key={r.symbol}><tr>
          <td><button className="link" aria-expanded={open === r.symbol} onClick={() => toggle(r.symbol)}>{open === r.symbol ? "▾" : "▸"} {r.symbol}</button><br /><span className="muted">{r.industry}</span></td>
          <td><Score v={r.quality} mark={data.quality_mark} /></td><td><Score v={r.valuation} mark={data.valuation_mark} /></td><td>{parts(r, true)}</td><td>{parts(r, false)}</td>
          <td className="detail"><Badge tone={RESULT[r.result][0]}>{RESULT[r.result][1]}</Badge>{(r.why_quality || r.why_valuation) && <><br /><span className="muted">{r.why_quality || r.why_valuation}</span></>}
            {r.checks.map((c, i) => <Fragment key={i}><br /><span className="muted">{c.text}</span></Fragment>)}</td></tr>
          {open === r.symbol && <tr className="open"><td colSpan={6}><Scores symbol={r.symbol} /><p><a href={`#stock/${encodeURIComponent(r.symbol)}`}>Open {r.name}</a></p></td></tr>}</Fragment>)}</Table>}
    </Card>
    <Fold title="How the scores work">
      <p>Both scores run from 0 to 100. Only figures already published on the day count. A missing input is left out and named, and a score needs enough data in every part.</p>
      <p><strong>Quality</strong> uses a method that suits the type of company:</p>
      <Table id="screen-methods" cols={["Type", "Parts and weights", "Not covered"]}>{data.methods.map((m) => <tr key={m.model}><td>{m.model}</td><td className="detail">{m.parts.map((p) => `${p.name} ${p.weight}%`).join(", ")}</td><td className="detail">{m.not_covered}</td></tr>)}</Table>
      <p><strong>Valuation</strong> compares the price with the company's own past 3 years (40%), with its peers (30%), and with the growth and strength behind it (30%). Without enough peers, the other two share that weight. Insurers and holding companies have no valuation score, because the figures they are judged on are not in the exchange files.</p>
      <p><strong>Results.</strong> "Read first" means there is a serious negative filing or an audit qualification. "Wait" means results are due within 3 sessions, the stock is under exchange surveillance, or it is hard to trade.</p></Fold>
  </>;
}
