import { useMemo, useState } from "react";
import { companyLink, day, many, num, pct, plain, tone, trade, useApi } from "./api";
import { useBuys } from "./buys";
import { Ask, ResearchCell, type Firm as Asked } from "./Deep";
import { useShares } from "./Holdings";
import { useLive } from "./pulse";
import { Badge, Card, Failed, Fold, Head, Loading, Meter, N, Notice, Source, Table, Views, useSaved, useWidth, type Tone } from "./ui";
import { Passed, ViewCell, ViewDialog, Waiting, type Subject } from "./View";
import { usePlaced, type View } from "./views";

type Result = "meets" | "check" | "hold" | "below" | "none";
type CheckItem = { level: "hold" | "check"; kind: string; text: string; url: string | null };
type Row = { symbol: string; name: string; industry: string | null; large: boolean; quality: string | null; valuation: string | null; result: Result; model: string | null; why_quality: string; why_valuation: string; checks: CheckItem[] };
type Overview = { date: string | null; quality_mark: number; valuation_mark: number; rows: Row[];
  methods: { model: string; parts: { name: string; weight: number }[]; not_covered: string }[] };
type Listing = { date: string; rows: { symbol: string; price: number; day: number; year: number | null; line: number[]; support: { low: number; high: number; away: number } | null }[] };
type Input = { name: string; weight: number; unit: string; raw: number | null; note: string; score: number | null; as_of: string | null; peer: number | null; zero_at: number | null; full_at: number | null };
type Part = { key: string; name: string; weight: number; score: number | null; inputs: Input[] };
type Measure = { name: string; weight: number; now: number | null; loss: boolean; own_middle: number | null; own: number | null; peer_middle: number | null; peers: number | null; sessions: number };
type Detail = {
  model: string | null; why_quality: string; why_valuation: string; basis: string; period_end: string | null; not_covered: string; group: string | null; quality: Part[]; checks: CheckItem[]; result: Result;
  valuation: { group: string | null; basis: string; period_end: string | null; capped: boolean; parts: { key: string; name: string; weight: number; score: number | null }[]; measures: Measure[]; growth: Input | null } | null;
  facts: { traded?: number; spread_bps?: number; results_on?: string; promoter_pct?: number; pledged_pct?: number | null; holding_on?: string; holding_url?: string };
};
export type One = { date: string | null; quality: string | null; valuation: string | null; detail: Detail; quality_mark: number; valuation_mark: number; before: { date: string; quality: string | null; valuation: string | null } | null };

const RESULT: Record<Result, [Tone, string]> = {
  meets: ["good", "Meets both marks"], check: ["warning", "Read first"], hold: ["warning", "Wait"], below: ["idle", "Below a mark"], none: ["idle", "No score"],
};
const figure = (v: number | null, unit: string) => v == null ? "–" : unit === "x" ? `${num(v, 1)}x` : unit === "%" ? `${num(v, 1)}%` : `${num(v, 1)} ${unit}`;
const shown = (i: Input) => i.note || figure(i.raw, i.unit);
const times = (v: number | null) => (v == null ? "–" : `${num(v, 1)}x`);

const PartHead = ({ name, score, weight, why }: { name: string; score: number | null; weight: number; why?: string }) => <summary><Meter name={name} value={score}
  text={<>{score == null ? "Too little data" : `${num(score * weight / 100, 1)} of ${weight} points`}{why && `. ${why}`}</>} /></summary>;

/** The two inputs that cost a part the most. */
const weakest = (p: Part) => {
  const low = p.inputs.filter((i) => i.score != null && i.score < 60).sort((a, b) => (100 - b.score!) * b.weight - (100 - a.score!) * a.weight).slice(0, 2);
  const gone = p.inputs.filter((i) => i.score == null);
  return [low.length ? `Held back by: ${low.map((i) => `${i.name.toLowerCase()} (${shown(i)})`).join("; ")}.` : "", gone.length ? `Not known: ${gone.map((i) => i.name.toLowerCase()).join("; ")}.` : ""].join(" ").trim();
};

/** Whole points, but 69.8 stays 69.8 beside a mark of 70. */
const near = (v: number | string, mark: number) => num(v, Number(v) < mark && Math.round(Number(v)) >= mark ? 1 : 0);

/** Everything behind one company's two scores. */
export function Scores({ data }: { data: One }) {
  const d = data.detail, v = d.valuation, f = d.facts;
  return <div>
    {d.checks.map((c, i) => <p key={i} className="note warn">{c.level === "hold" ? "Wait: " : "Read first: "}{c.text} <Source url={c.url} /></p>)}
    <div className="even">
      <Card title={`Quality ${data.quality == null ? "not scored" : near(data.quality, data.quality_mark)}`} action={`Mark ${data.quality_mark}`}>
        <Notice>{d.why_quality || `${d.model}, ${d.basis} accounts to ${day(d.period_end)}. Open a part to see its figures.`}</Notice>
        {d.quality.map((p) => <details className="part" key={p.key}><PartHead name={p.name} score={p.score} weight={p.weight} why={weakest(p)} />
          <Table id="screen-inputs" cols={["Input", N("Value"), N(d.group ? "Middle of peers" : "Peers"), N("Scores 0 at"), N("Scores 100 at"), N("Score"), N("Weight"), "Data to"]}>
            {p.inputs.map((i) => <tr key={i.name}><td className="detail">{i.name}</td><td className="n">{i.score == null ? <span className="mut">{i.note}</span> : shown(i)}</td><td className="n">{figure(i.peer, i.unit)}</td>
              <td className="n">{i.unit ? figure(i.zero_at, i.unit) : "Qualified"}</td><td className="n">{i.unit ? figure(i.full_at, i.unit) : "Clean"}</td><td className="n">{num(i.score, 0)}</td><td className="n">{i.weight}%</td><td>{day(i.as_of)}</td></tr>)}</Table></details>)}
        {d.quality.length > 0 && <Notice>{d.not_covered}{d.group ? ` Peers: ${d.group}.` : " There are fewer than three close peers to compare with."}</Notice>}</Card>
      <Card title={`Valuation ${data.valuation == null ? "not scored" : near(data.valuation, data.valuation_mark)}`} action={`Mark ${data.valuation_mark}. Higher is cheaper`}>
        <Notice>{d.why_valuation || (v?.capped ? "Held at 50 because profit has fallen two years running, so a low price may be deserved." : "Open a part to see its figures.")}</Notice>
        {v?.parts.map((p) => <details className="part" key={p.key}><PartHead name={p.name} score={p.score} weight={p.weight} />
          {p.key === "support" ? <><Table id="screen-support" cols={["Input", N("Value"), N("Score"), N("Weight")]}>
            {v.growth && <tr><td className="detail">{v.growth.name}</td><td className="n">{shown(v.growth)}</td><td className="n">{num(v.growth.score, 0)}</td><td className="n">{v.growth.weight}%</td></tr>}
            {d.quality.filter((q) => ["returns", "balance", "assets"].includes(q.key)).map((q) => <tr key={q.key}><td>{q.name}, from the quality score</td><td className="n">–</td><td className="n">{num(q.score, 0)}</td><td className="n">30%</td></tr>)}</Table>
            <Notice>A low price means little if the business is shrinking or weak, so these count too.</Notice></>
            : <Table id={`screen-${p.key}`} cols={["Measure", N("Now"), N(p.key === "own" ? "Usually" : "Peers"), N(p.key === "own" ? "Cheaper than on" : "Cheaper than"), N("Weight")]}>
              {v.measures.map((m) => { const [mid, rank] = p.key === "own" ? [m.own_middle, m.own] : [m.peer_middle, m.peers];
                return <tr key={m.name}><td className="detail">{m.name}</td><td className="n">{m.loss ? "Negative" : times(m.now)}</td><td className="n">{times(mid)}</td>
                  <td className="n">{rank == null ? <span className="mut">Too little data</span> : `${num(rank, 0)}% of ${p.key === "own" ? "days" : "the group"}`}</td><td className="n">{m.weight}%</td></tr>; })}</Table>}</details>)}
        {v && <Notice>{v.group ? `Peers: ${v.group}.` : "No group of close peers is large enough, so its own past counts for more."} The price-to-earnings figure leaves out one-off items, so it can differ from the one further down.</Notice>}</Card></div>
    <Notice>{[`After the close on ${day(data.date)}, with the Nifty 500 as peers`, data.before && `on ${day(data.before.date)} quality was ${num(data.before.quality, 0)} and valuation ${num(data.before.valuation, 0)}`, f.results_on && `next results ${day(f.results_on)}`, f.traded && `usually ₹${num(f.traded / 1e7, 0)} crore traded a day`,
      f.spread_bps != null && `bid-offer gap ${num(f.spread_bps, 1)} basis points`, f.promoter_pct != null && `promoters hold ${num(f.promoter_pct, 1)}%${f.pledged_pct ? `, of which ${num(f.pledged_pct, 1)}% is pledged` : ""}`].filter(Boolean).join("; ")}. <Source url={f.holding_url}>Shareholding file</Source></Notice>
  </div>;
}

type Firm = Row & { q: number | null; v: number | null; price?: number; day?: number; year?: number | null; line?: number[]; away: number | null; listed: boolean; own: boolean };

/** Each company by quality and valuation. The shaded corner holds those that meet both marks. */
function Scatter({ list, marks }: { list: Firm[]; marks: [number, number] }) {
  const [box, W] = useWidth(), [over, setOver] = useState<Firm>(), small = W < 620, H = small ? 360 : 470, L = 44, R = 10, T = 28, B = 44, lo = 20, [mq, mv] = marks;
  const dots = list.filter((c) => c.q != null && c.v != null), x = (v: number) => L + (W - L - R) * Math.max(0, v) / 100, y = (q: number) => T + (H - T - B) * (1 - (Math.max(lo, q) - lo) / (100 - lo)), good = (c: Firm) => c.q! >= mq && c.v! >= mv;
  // Each name goes where it covers the fewest points.
  const names = useMemo(() => { const put: [number, number, number][] = []; return small ? [] : dots.filter((c) => c.listed || c.own).map((c) => {
    const a = x(c.v!), b = y(c.q!), w = 8.2 * c.symbol.length, spots = [[a + 12, b - 9], [a - 12 - w, b - 9], [a - w / 2, b - 28], [a - w / 2, b + 11], [a + 6, b - 27], [a - 6 - w, b - 27], [a + 6, b + 9], [a - 6 - w, b + 9]].filter(([l]) => l > L && l + w < W);
    const cost = ([l, t]: number[]) => dots.filter((o) => o !== c && x(o.v!) > l - 7 && x(o.v!) < l + w + 7 && y(o.q!) > t - 7 && y(o.q!) < t + 25).length + 9 * put.filter(([m, u, v]) => l < m + v && m < l + w && Math.abs(t - u) < 18).length;
    const [l, t] = spots.reduce((p, q) => (cost(q) < cost(p) ? q : p)); put.push([l, t, w]); return { s: c.symbol, l, t }; }); }, [list, W]);  // eslint-disable-line
  return <figure className="plot" ref={box as never}><svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Quality against valuation for each company. The same figures are in the table below." onPointerLeave={() => setOver(undefined)}>
    <rect x={x(mv)} y={T} width={W - R - x(mv)} height={y(mq) - T} rx="10" fill="var(--tint)" />
    {[0, 25, 50, 75, 100].map((v) => <text key={v} x={x(v)} y={H - 24} textAnchor={v ? v === 100 ? "end" : "middle" : "start"}>{v}</text>)}
    {[20, 40, 60, 80, 100].map((v) => <g key={v}><line x1={L} x2={W - R} y1={y(v)} y2={y(v)} stroke="var(--line)" /><text x={L - 8} y={y(v) + 4} textAnchor="end">{v}</text></g>)}
    <text x={L} y={H - 5}>Dearer</text><text x={W - R} y={H - 5} textAnchor="end">Valuation: cheaper</text><text className="ink" x={W - R} y={T - 10} textAnchor="end" style={{ fill: "var(--blue)" }}>Good and well priced</text><text x={L} y={T - 10}>Quality: better</text>
    {[...dots].sort((a, b) => Number(a.own) - Number(b.own) || Number(a.listed) - Number(b.listed) || Number(good(a)) - Number(good(b))).map((c) => <a key={c.symbol} href={companyLink(c.symbol)} tabIndex={-1} onPointerEnter={() => setOver(c)}><circle cx={x(c.v!)} cy={y(c.q!)} r="13" fill="transparent" />
      <circle cx={x(c.v!)} cy={y(c.q!)} r={c.own || c.listed ? 7.5 : dots.length > 200 ? 4.5 : 5.5} fill={`var(--${good(c) ? "blue" : "dot"})`} stroke={c.own ? "var(--ink)" : "var(--bg)"} strokeWidth={c.own ? 2.5 : 1.5} /></a>)}
    {names.map((n) => <text key={n.s} className="ink halo soft" x={n.l} y={n.t + 14}>{n.s}</text>)}</svg>
    {over && <div className="tip" style={{ left: Math.max(0, Math.min(W - 230, x(over.v!) - 90)), top: Math.max(0, y(over.q!) - 68) }}><b>{plain(over.name)}</b><br />Quality {num(over.q, 0)}, valuation {num(over.v, 0)}</div>}</figure>;
}

const Spark = ({ line }: { line?: number[] }) => { if (!line || line.length < 2) return null; const lo = Math.min(...line), hi = Math.max(...line);
  return <svg width="120" height="28" aria-hidden="true"><path d={`M${line.map((v, k) => `${(k * 118 / (line.length - 1) + 1).toFixed(1)},${(26 - 24 * (v - lo) / (hi - lo || 1)).toFixed(1)}`).join("L")}`} fill="none" stroke="var(--mut)" strokeWidth="1.5" /></svg>; };

type Key = "name" | "industry" | "q" | "v" | "away" | "year";
const SHOW = [["all", "All"], ["pass", "Pass both marks"], ["near", "And close to support"], ["none", "No score"]] as const, FEW = 50;
/** Which companies: all of them, one of the two lists, or your own shares. */
const WHO = [["", "All companies"], ["large", "Nifty 100"], ["rest", "Outside the Nifty 100"], ["own", "Your shares"]] as const;

export function Companies({ part }: { part?: string }) {
  const placed = usePlaced(), waits = placed.filter((v) => v.kind === "wait"), nos = placed.filter((v) => v.kind === "no").sort((a, b) => b.at.localeCompare(a.at)), [of, setOf] = useState<Subject>(), change = (v: View) => setOf({ symbol: v.symbol, name: v.name, now: v.now }), hit = waits.filter((v) => v.reached).length;
  const told = useLive().business, does = useMemo(() => new Map(told?.flatMap((x) => (x.text ? [[x.symbol, x.text.short] as const] : []))), [told]), mine = useMemo(() => new Map(placed.map((v) => [v.symbol, v])), [placed]);
  const { data, error } = useApi<Overview>("screen", 120000), extra = useApi<Listing>("companies", 300000), buys = useBuys().data, shares = useShares().data;
  const [who, setWho] = useState<(typeof WHO)[number][0]>(""), [show, setShow] = useState<(typeof SHOW)[number][0]>("all"), [sector, setSector] = useState(""), [q, setQ] = useState(""), [[key, way], sort] = useState<[Key, 1 | -1]>(["v", -1]), [whole, setWhole] = useSaved("companies-all", false), [ask, setAsk] = useState<Asked>();
  const firms = useMemo<Firm[]>(() => { const by = new Map(extra.data?.rows.map((r) => [r.symbol, r])), listed = new Set((buys?.groups ?? []).flatMap((g) => g.ideas).map((x) => x.symbol)), own = new Set(shares?.shares.map((x) => x.symbol));
    return (data?.rows ?? []).map((r) => { const e = by.get(r.symbol); return { ...r, q: r.quality == null ? null : Number(r.quality), v: r.valuation == null ? null : Number(r.valuation), price: e?.price, day: e?.day, year: e?.year, line: e?.line, away: e?.support?.away ?? null, listed: listed.has(r.symbol), own: own.has(r.symbol) }; }); }, [data, extra.data, buys, shares]);
  const at = part === "waiting" || part === "passed" ? `#companies/${part}` : "#companies", tabs = <Views label="Companies" at={at} list={[["#companies", "All companies"], ["#companies/waiting", <>Waiting for a price <span className="live">{waits.length}</span></>], ["#companies/passed", <>Not interested <span className="live">{nos.length}</span></>]]} />, box = <ViewDialog of={of} close={() => setOf(undefined)} />;
  if (part === "waiting") return <><Head above={tabs} title={hit ? `${many(hit, "company", "companies")} reached your price` : waits.length ? `You wait for ${many(waits.length, "price")}` : "You wait for no price"} text="Each price you set is watched once a minute while the market is open. When it is reached you see it on every page, and the company goes to the top of the 3 pm list." />
    <div className="wrap body stack"><Card title="Your prices" action="Nearest first"><Waiting list={waits} change={change} /></Card>{box}</div></>;
  if (part === "passed") return <><Head above={tabs} title={nos.length ? `You turned down ${many(nos.length, "company", "companies")}` : "You turned down no company"} text="Your own reasons, to look back on. Nothing is worked out from them: no score and no list changes." />
    <div className="wrap body stack"><Card title="Why not" action="Newest first"><Passed list={nos} change={change} /></Card>{box}</div></>;
  if (!data) return error ? <div className="wrap body"><Failed error={error} /></div> : <Loading />;
  if (!data.date) return <Head above={tabs} title="Companies" text="No scores yet. They are worked out after prices load." />;
  const pass = (r: Firm) => r.q != null && r.v != null && r.q >= data.quality_mark && r.v >= data.valuation_mark, close = (r: Firm) => r.away != null && r.away <= 5;
  const list = firms.filter((r) => (!who || (who === "own" ? r.own : r.large === (who === "large"))) && (show === "all" || (show === "pass" ? pass(r) : show === "near" ? pass(r) && close(r) : r.q == null || r.v == null)) && (!sector || r.industry === sector) && `${r.symbol} ${r.name}`.toLowerCase().includes(q.trim().toLowerCase()));
  const get = (r: Firm) => (key === "name" ? r.name : key === "industry" ? trade(r.industry) : r[key]);
  list.sort((a, b) => { const x = get(a), y = get(b); return x == null ? 1 : y == null ? -1 : (typeof x === "string" ? x.localeCompare(y as string) : x - (y as number)) * way; });
  const Th = ({ k, n, hide, children }: { k: Key; n?: boolean; hide?: boolean; children: string }) => <th className={`${n ? "n" : ""}${hide ? " hide" : ""}`} aria-sort={k === key ? way > 0 ? "ascending" : "descending" : undefined}><button onClick={() => sort([k, k === key ? (way === 1 ? -1 : 1) : k === "name" || k === "industry" || k === "away" ? 1 : -1])}>{children}{k === key ? way > 0 ? " ↑" : " ↓" : ""}</button></th>;
  return <><Head above={tabs} title={`${firms.filter(pass).length} of ${firms.length} companies are good and well priced`} text={`The Nifty 500 after the close on ${day(data.date)}. Quality ${data.quality_mark} or more and valuation ${data.valuation_mark} or more is the first gate of the buy list. The second is a turn up from support.`} />
    <div className="wrap body stack"><Failed error={error ?? extra.error} /><div><div className="filters">{SHOW.map(([v, t]) => <button key={v} className="chip" aria-pressed={show === v} onClick={() => setShow(v)}>{t}</button>)}
      <select aria-label="Which companies" value={who} onChange={(e) => setWho(e.target.value as typeof who)}>{WHO.map(([v, t]) => <option key={v} value={v}>{t} ({firms.filter((r) => !v || (v === "own" ? r.own : r.large === (v === "large"))).length})</option>)}</select>
      <select aria-label="Sector" value={sector} onChange={(e) => setSector(e.target.value)}><option value="">All sectors</option>{[...new Set(firms.flatMap((r) => r.industry ?? []))].sort().map((i) => <option key={i} value={i}>{trade(i)}</option>)}</select>
      <input type="search" className="field" placeholder="Search a company" aria-label="Search companies" value={q} onChange={(e) => setQ(e.target.value)} /><span className="mut s">{many(list.length, "company", "companies")}</span></div>
      <Scatter list={list} marks={[data.quality_mark, data.valuation_mark]} /></div>
      {!list.length ? <Notice>Nothing matches.</Notice> : <div><div className="scroll"><table className="firms"><thead><tr><Th k="name">Company</Th><Th k="industry" hide>Sector</Th><Th k="q" n>Quality</Th><Th k="v" n>Valuation</Th><Th k="away" n>Above support</Th><th className="hide spark">One year</th><Th k="year" n hide>Change</Th><th className="hide deepcol">Your view</th><th className="hide deepcol">Deep research</th></tr></thead>
        <tbody>{list.slice(0, whole ? 999 : FEW).map((r) => <tr key={r.symbol} className="go" onClick={(e) => { if (!(e.target as HTMLElement).closest("a,button")) location.hash = companyLink(r.symbol); }}><td className="detail"><a href={companyLink(r.symbol)}>{plain(r.name)}</a>{r.own && <> <Badge tone="blue">You own it</Badge></>}{r.listed && <> <Badge tone="good">On the list</Badge></>}{(r.result === "check" || r.result === "hold") && <> <Badge tone="warning">{RESULT[r.result][1]}</Badge></>}
          {does.has(r.symbol) && <div className="mut s">{does.get(r.symbol)}</div>}{(r.checks.length > 0 || r.why_quality || r.why_valuation) && <div className="mut s">{r.checks.map((c) => c.text).join(" ") || r.why_quality || r.why_valuation}</div>}
          <div className="onlysmall"><ViewCell alone name={r.name} v={mine.get(r.symbol)} open={() => setOf({ symbol: r.symbol, name: r.name, now: mine.get(r.symbol)?.now ?? r.price ?? null })} /> <ResearchCell symbol={r.symbol} name={r.name} ask={setAsk} alone /></div></td>
          <td className="hide mut">{trade(r.industry)}</td><td className="n">{num(r.q, 0)}</td><td className="n">{num(r.v, 0)}</td><td className="n">{r.away == null ? "–" : `${num(r.away, 1)}%`}</td><td className="hide spark"><Spark line={r.line} /></td><td className={`n hide ${tone(r.year, 0)}`}>{pct(r.year, 0)}</td><td className="hide deepcol"><ViewCell name={r.name} v={mine.get(r.symbol)} open={() => setOf({ symbol: r.symbol, name: r.name, now: mine.get(r.symbol)?.now ?? r.price ?? null })} /></td><td className="hide deepcol"><ResearchCell symbol={r.symbol} name={r.name} ask={setAsk} /></td></tr>)}</tbody></table></div><Ask of={ask} close={() => setAsk(undefined)} />{box}
        {list.length > FEW && <button className="btn more" onClick={() => setWhole(!whole)}>{whole ? `Show the first ${FEW} only` : `Show all ${list.length}`}</button>}</div>}
      <Fold title="How the scores work" note="Weights and marks are starting guesses">
        <p className="read">Both scores run from 0 to 100. Only figures already published on the day count. A missing input is left out and named, and a score needs enough data in every part. Meeting the marks is not a signal to buy.</p>
        <p className="read"><b>Quality</b> uses a method that suits the type of company:</p>
        <Table id="screen-methods" cols={["Type", "Parts and weights", "Not covered"]}>{data.methods.map((m) => <tr key={m.model}><td>{m.model}</td><td className="detail">{m.parts.map((p) => `${p.name} ${p.weight}%`).join(", ")}</td><td className="detail">{m.not_covered}</td></tr>)}</Table>
        <p className="read"><b>Valuation</b> compares the price with the company's own past 3 years (40%), with its peers (30%), and with the growth and strength behind it (30%). Without enough peers, the other two share that weight. Insurers and holding companies have no valuation score, because the figures they are judged on are not in the exchange files.</p>
        <p className="read"><b>Read first</b> means there is a serious negative filing or an audit qualification. <b>Wait</b> means results are due within 3 sessions, the stock is under exchange surveillance, or it is hard to trade.</p>
        <p className="read"><b>Peers</b> are always taken from the whole Nifty 500, also for a Nifty 100 company, so every score on this page can be compared with every other.</p>
        <p className="read"><b>Above support</b> is the distance to the nearest price level from which the share turned up at least twice, on both the daily and the weekly chart.</p></Fold></div></>;
}
