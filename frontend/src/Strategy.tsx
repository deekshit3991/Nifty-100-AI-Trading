import { Fragment, useEffect, useRef, useState } from "react";
import { day, num, useApi } from "./api";
import { Badge, Card, Failed, Fold, Notice, Segmented, Source, Table, type Tone } from "./ui";

type State = "signal" | "read" | "hold" | "unscreened" | "waiting" | "none";
type Rule = { key: string; name: string; need: string; unit: string };
type Order = { trigger: number; limit: number; stop: number; target: number; qty: number; value: number; risk: number };
type Company = { symbol: string; name: string; industry: string; state: State; gates: { key: string; value: number | null; ok: boolean }[] | null; quality: number | null; valuation: number | null;
  checks: { level: string; text: string; url: string | null }[]; high?: number; high_day?: string; low?: number; low_day?: string; close?: number; atr?: number; order?: Order };
type Evening = { date: string | null; candidates: Company[]; rules: Rule[]; limits: { capital: number; trade_risk: number; notional: number; gross: number; positions: number; per_sector: number } };
type Sum = { signals: number; trades: number; won?: number; average?: number; median?: number; range?: [number, number] | null; before_costs?: number; costs?: number; pct?: number; over_index?: number;
  profit_factor?: number | null; sessions?: number; target?: number; stop?: number; gap?: number; time?: number; worst?: number; tail?: number };
type Trade = { symbol: string; industry: string; signal: string; gates: Record<string, number | null>; high: number; high_day: string; low: number; low_day: string; limit: number; stop: number; quality: number | null; valuation: number | null;
  regime: string | null; why_not: string; in_account: boolean; entry_day?: string; entry?: number; target?: number; qty?: number; exit_day?: string; exit?: number; how?: string; sessions?: number; net?: number; costs?: number; r?: number; pct?: number; index?: number };
type Group = { name: string; trades: number; average: number; won: number; total: number };
type Period = { start: string; end: string; sessions: number; screened: boolean; verdict: "few" | "unclear" | "gain" | "loss"; strategy: Sum;
  account: { trades: number; open: number; profit: number; return: number; drawdown: number; worst_day: number; worst_week: number; losing_streak: number; invested: number; turnover: number; costs: number; skipped: Record<string, number> };
  rivals: (Sum & { name: string; account: number })[]; chance: { trades: number; average: number; mine: number; beaten: number } | null;
  holding: { index: number; index_drawdown: number; equal: number; equal_drawdown: number; stocks: number }; not_filled: Record<string, number>;
  splits: { name: string; rows: Group[] }[]; best: Group[]; worst: Group[]; variations: (Sum & { name: string })[]; funnel: { name: string; left: number }[]; trades: Trade[] };
type Backtest = { date: string | null; report: { stocks: number; periods: Partial<Record<"screen" | "same" | "full", Period>> } };

const STATE: Record<State, [Tone, string]> = {
  signal: ["good", "Signal"], read: ["warning", "Signal: read first"], hold: ["warning", "Signal: wait"], unscreened: ["idle", "Price signal, fails the screen"], waiting: ["idle", "Fallen, not recovering yet"], none: ["idle", "No signal"],
};
const HOW: Record<string, string> = { target: "Target reached", stop: "Stopped out", gap: "Opened below the stop", time: "Time ran out", open: "Still open" };
const N = (label: string) => ({ label, n: true });
const signed = (v: number, d = 2) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${num(Math.abs(v), d)}`;
const r = (v?: number | null) => (v == null ? "–" : `${signed(v)} R`);
const pct = (v?: number | null, d = 1) => (v == null ? "–" : `${signed(v, d)}%`);
const rupees = (v?: number | null) => (v == null ? "–" : `${v < 0 ? "−" : ""}₹${num(Math.abs(v), 0)}`);
const tone = (v?: number | null) => (v == null ? "n" : v > 0 ? "n gain" : v < 0 ? "n loss" : "n");
const reading = (rule: Rule, v: number | null) => rule.key === "results" && v == null ? "None announced" : v == null ? "" : rule.unit === "crore" ? `₹${num(v / 1e7, 0)} crore` : rule.unit === "%" ? pct(v) : rule.unit === "x" ? `${num(v, 2)}x`
  : rule.unit === "points" ? `${signed(v)} points` : rule.unit === "ATR" ? `${num(v, 1)} ATR` : `${num(v, 0)} ${v === 1 ? "session" : "sessions"}`;

/** Running total of finished trades, in units of risk. */
function Running({ trades }: { trades: Trade[] }) {
  const [W, setW] = useState(900), [at, setAt] = useState<number | null>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => setW(Math.max(300, Math.round(e.contentRect.width))));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);
  const done = trades.filter((t) => t.how && t.how !== "open").sort((a, b) => a.exit_day!.localeCompare(b.exit_day!));
  let sum = 0;
  const totals = [0, ...done.map((t) => (sum += t.r!))], last = totals.length - 1, H = 220, L = 8, R = 52;
  const lo = Math.min(...totals), hi = Math.max(...totals), x = (i: number) => L + (i / (last || 1)) * (W - L - R), y = (v: number) => 14 + (1 - (v - lo) / (hi - lo || 1)) * (H - 44);
  const i = at == null ? null : Math.min(at, last), t = i ? done[i - 1] : null;
  const marks = [hi, 0, lo].filter((v, k, all) => all.findIndex((o) => Math.abs(y(o) - y(v)) < 14) === k);
  return <div className="chart" ref={box}>
    <svg width={W} height={H} role="img" tabIndex={0} aria-label={`Running total of ${last} trades, ending at ${num(totals[last], 1)} R. Use the arrow keys to read each trade.`} onPointerLeave={() => setAt(null)} onBlur={() => setAt(null)}
      onPointerMove={(e) => setAt(Math.max(0, Math.min(last, Math.round(((e.clientX - box.current!.getBoundingClientRect().left - L) / (W - L - R)) * last))))}
      onKeyDown={(e) => { const d = { ArrowLeft: -1, ArrowRight: 1 }[e.key]; if (d) { e.preventDefault(); setAt((v) => Math.max(0, Math.min(last, (v ?? last) + d))); } }}>
      {marks.map((v) => <g key={v}><line className={v === 0 ? "axis" : "grid"} x1={L} x2={W - R} y1={y(v)} y2={y(v)} /><text x={W - R + 6} y={y(v) + 4}>{num(v, 1)} R</text></g>)}
      <path className="line" d={totals.map((v, k) => `${k ? "L" : "M"}${x(k).toFixed(1)},${y(v).toFixed(1)}`).join("")} />
      <text x={L} y={H - 6}>First trade</text><text x={W - R} y={H - 6} textAnchor="end">Latest of {last}</text>
      {t && i && <><line className="cross" x1={x(i)} x2={x(i)} y1={14} y2={H - 30} /><circle className="point" cx={x(i)} cy={y(totals[i])} r={4.5} /></>}
    </svg>
    {t && i && <div className="tip" style={x(i) > W / 2 ? { right: W - x(i) + 12 } : { left: x(i) + 12 }}><strong>{num(totals[i], 1)} R in total</strong><br />{t.symbol}, {day(t.exit_day)}<br />{HOW[t.how!]}: {r(t.r)}</div>}
  </div>;
}

function Rules({ c, rules, limits }: { c: Company; rules: Rule[]; limits: Evening["limits"] }) {
  const o = c.order;
  return <div className="behind flat">
    {o && <div className="facts">
      <div><h3>Order for the next session</h3><p>{o.qty ? <>Buy {num(o.qty, 0)} shares at ₹{num(o.limit)} or less, about {rupees(o.value)}.</> : <>No order: the stop is too far away, or one share is over a limit.</>}</p></div>
      <div><h3>Way out</h3><p>Stop at ₹{num(o.stop)}, target near ₹{num(o.target)}, or the close 10 sessions later.</p></div>
      <div><h3>Planned loss if stopped</h3><p>{o.qty ? `${rupees(o.risk)}, costs included. The limit is ${rupees(limits.trade_risk)}. A fall overnight can lose more.` : "–"}</p></div></div>}
    {c.checks.map((x, i) => <p key={i} className="alert soft">{x.text} <Source url={x.url} /></p>)}
    {c.gates ? <><p>Highest price of 20 sessions: ₹{num(c.high)} on {day(c.high_day)}. Lowest since: ₹{num(c.low)} on {day(c.low_day)}. Close: ₹{num(c.close)}. Usual daily range (ATR): ₹{num(c.atr)}.</p>
      <Table id="strategy-rules" cols={["Rule", N("Value"), "Needed", "Result"]}>
        {rules.map((k) => { const g = c.gates!.find((x) => x.key === k.key)!; return <tr key={k.key}><td>{k.name}</td><td className="n">{reading(k, g.value)}</td><td>{k.need}</td><td><Badge tone={g.ok ? "good" : "critical"}>{g.ok ? "Pass" : "Fail"}</Badge></td></tr>; })}</Table></>
      : <Notice>Too little price history: the rules need about 220 sessions.</Notice>}
  </div>;
}

const SHOW = ["Signals", "Fallen", "All"] as const;

function Tonight({ data }: { data: Evening }) {
  const [show, setShow] = useState<(typeof SHOW)[number] | null>(null), [open, setOpen] = useState("");
  const signals = data.candidates.filter((c) => c.order), fallen = data.candidates.filter((c) => c.state === "waiting");
  const at = show ?? (signals.length ? "Signals" : "Fallen"), rows = at === "Signals" ? signals : at === "Fallen" ? [...signals, ...fallen] : data.candidates;
  const failed = (c: Company) => (c.gates ?? []).filter((g) => !g.ok).map((g) => data.rules.find((k) => k.key === g.key)!.name);
  const good = signals.filter((c) => c.state === "signal").length;
  return <Card title="This evening" action={<Segmented label="Show" options={SHOW} value={at} onChange={setShow} />}>
    <p>{good ? <><strong>{good}</strong> {good === 1 ? "company passes" : "companies pass"} every rule.</> : "No company passes every rule."} {signals.length - good > 0 && `${signals.length - good} more passed the price rules but not the stock screen or its checks. `}{fallen.length} have fallen far enough but are not recovering yet.</p>
    {!rows.length ? <Notice>Nothing to show.</Notice> : <Table id="strategy-tonight" cols={["Company", N("Quality"), N("Valuation"), N("Close"), "Result", "Rules not met"]}>
      {rows.map((c) => <Fragment key={c.symbol}><tr>
        <td><button className="link" aria-expanded={open === c.symbol} onClick={() => setOpen(open === c.symbol ? "" : c.symbol)}>{open === c.symbol ? "▾" : "▸"} {c.symbol}</button><br /><span className="muted">{c.industry}</span></td>
        <td className="n">{num(c.quality, 0)}</td><td className="n">{num(c.valuation, 0)}</td><td className="n">{num(c.close)}</td><td><Badge tone={STATE[c.state][0]}>{STATE[c.state][1]}</Badge></td>
        <td className="detail">{c.gates ? failed(c).join("; ") || "None" : "Too little price history"}</td></tr>
        {open === c.symbol && <tr className="open"><td colSpan={6}><Rules c={c} rules={data.rules} limits={data.limits} /><p><a href={`#stock/${encodeURIComponent(c.symbol)}`}>Open {c.name}</a></p></td></tr>}</Fragment>)}</Table>}
  </Card>;
}

const VIEWS = { "With the screen": "screen", "Same days, no screen": "same", "Longest period, no screen": "full" } as const;
type View = keyof typeof VIEWS;

function verdict(p: Period) {
  const s = p.strategy, from = `From ${day(p.start)} to ${day(p.end)}, the rules made ${p.strategy.trades} finished trades`;
  if (!s.trades) return `${from}.`;
  const average = `an average result of ${r(s.average)} after costs`;
  return p.verdict === "few" ? `${from}, with ${average}. That is too few trades to judge the strategy either way.`
    : p.verdict === "unclear" ? `${from}, with ${average}. The true average could easily be zero or below, so this does not show an edge.`
    : p.verdict === "loss" ? `${from}, with ${average}. The strategy lost money, by more than chance easily explains.`
    : `${from}, with ${average}. That is better than chance easily explains, but only paper trading on new days can confirm it.`;
}

const Range = ({ v }: { v?: [number, number] | null }) => <>{v ? `${signed(v[0])} to ${signed(v[1])}` : "–"}</>;

function Trades({ p, rules }: { p: Period; rules: Rule[] }) {
  const [open, setOpen] = useState(""), [all, setAll] = useState(false);
  const rows = all ? p.trades : p.trades.filter((t) => !t.why_not);
  return <Fold title="Every trade" note={`${p.strategy.trades} finished, ${p.trades.filter((t) => t.why_not).length} orders not filled`}>
    <label className="check"><input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />Include orders that were not filled</label>
    <Table id="strategy-trades" tall cols={["Company", "Signal", N("Bought at"), N("Stop"), N("Target"), "Sold", N("Sold at"), "How it ended", N("Result"), N("Nifty 100, same days")]}>
      {rows.map((t) => { const id = `${t.symbol}${t.signal}`; return <Fragment key={id}><tr>
        <td><button className="link" aria-expanded={open === id} onClick={() => setOpen(open === id ? "" : id)}>{open === id ? "▾" : "▸"} {t.symbol}</button></td><td>{day(t.signal)}</td>
        <td className="n">{num(t.entry)}</td><td className="n">{num(t.stop)}</td><td className="n">{num(t.target)}</td><td>{t.how === "open" ? "–" : day(t.exit_day)}</td><td className="n">{t.how === "open" ? `Now ${num(t.exit)}` : num(t.exit)}</td><td>{t.why_not || HOW[t.how!]}</td><td className={tone(t.r)}>{r(t.r)}</td><td className="n">{pct(t.index)}</td></tr>
        {open === id && <tr className="open"><td colSpan={10}><div className="behind flat">
          <p>Fell from ₹{num(t.high)} on {day(t.high_day)} to ₹{num(t.low)} on {day(t.low_day)}. The most we would pay was ₹{num(t.limit)}.{t.qty ? ` Bought ${num(t.qty, 0)} shares on ${day(t.entry_day)}, held ${t.sessions} sessions: ${rupees(t.net)} after ${rupees(t.costs)} of charges (${pct(t.pct)}).${t.in_account ? "" : " The account had no place for this trade."}` : ""}</p>
          <p className="muted">Quality {num(t.quality, 0)}, valuation {num(t.valuation, 0)}, market score {t.regime ? t.regime.toLowerCase() : "not available"}.</p>
          <p>{rules.filter((k) => t.gates[k.key] != null).map((k) => `${k.name}: ${reading(k, t.gates[k.key])}`).join(" · ")}</p></div></td></tr>}</Fragment>; })}</Table>
  </Fold>;
}

function Results({ data, rules, limits }: { data: Backtest; rules: Rule[]; limits: Evening["limits"] }) {
  const views = (Object.keys(VIEWS) as View[]).filter((v) => data.report.periods[VIEWS[v]]);
  const [view, setView] = useState<View>(views[0]);
  const p = data.report.periods[VIEWS[view]]!, s = p.strategy, a = p.account, first = p.funnel[0].left;
  return <>
    <div className="toolbar"><h2 className="section">Backtest: buying after a short fall</h2><Segmented label="Test" options={views} value={view} onChange={setView} /></div>
    <section className="card lead"><p>{verdict(p)}</p>
      <p className="muted small">R is the amount at risk between the buying price and the stop. A result of −0.20 R means losing 20 paise for each rupee at risk. These are today's Nifty 100 companies looked at in the past, which flatters every result here.</p></section>
    {!!s.trades && <>
      <div className="tiles">
        <section className="card tile"><h3>Average result per trade</h3><div className="figure">{r(s.average)}</div><p className="muted">90% range <Range v={s.range} /></p><dl><dt>Before charges</dt><dd>{r(s.before_costs)}</dd><dt>Middle trade</dt><dd>{r(s.median)}</dd><dt>As % of the price</dt><dd>{pct(s.pct)}</dd></dl></section>
        <section className="card tile"><h3>Trades that made money</h3><div className="figure">{num(s.won, 0)}%</div><p className="muted">of {s.trades} finished trades</p><dl><dt>Target reached</dt><dd>{num(s.target, 0)}%</dd><dt>Stopped out</dt><dd>{num(s.stop, 0)}%</dd><dt>Time ran out</dt><dd>{num(s.time, 0)}%</dd></dl></section>
        <section className="card tile"><h3>Account of ₹10 lakh</h3><div className="figure">{rupees(a.profit)}</div><p className="muted">{pct(a.return, 2)} over the period, {num(a.invested, 1)}% invested on average</p><dl><dt>Deepest fall</dt><dd>{pct(a.drawdown, 2)}</dd><dt>Worst day</dt><dd>{rupees(a.worst_day)}</dd><dt>Worst week</dt><dd>{rupees(a.worst_week)}</dd><dt>Longest losing run</dt><dd>{a.losing_streak} trades</dd><dt>Charges paid</dt><dd>{rupees(a.costs)}</dd></dl></section>
        <section className="card tile"><h3>Simply holding</h3><div className="figure">{pct(p.holding.index)}</div><p className="muted">Nifty 100, fully invested, without dividends</p><dl><dt>Deepest fall</dt><dd>{pct(p.holding.index_drawdown)}</dd><dt>All {p.holding.stocks} companies equally</dt><dd>{pct(p.holding.equal)}</dd><dt>Their deepest fall</dt><dd>{pct(p.holding.equal_drawdown)}</dd></dl></section>
      </div>
      <Card title="Running total of all trades"><Running key={view} trades={p.trades} /></Card>
      <Card title="Does it beat simpler rules?">
        <Table id="strategy-rivals" cols={["Rule", N("Trades"), N("Made money"), N("Average"), N("90% range"), N("Against Nifty 100"), N("Account")]}>
          {p.rivals.map((x) => <tr key={x.name}><td>{x.name}</td><td className="n">{x.trades}</td><td className="n">{num(x.won, 0)}%</td><td className={tone(x.average)}>{r(x.average)}</td><td className="n"><Range v={x.range} /></td><td className="n">{pct(x.over_index, 2)}</td><td className="n">{pct(x.account, 2)}</td></tr>)}
          {p.chance && <tr><td className="detail">Random eligible company, same days and stop distance</td><td className="n">{p.chance.trades}</td><td className="n">–</td><td className={tone(p.chance.average)}>{r(p.chance.average)}</td><td className="n">–</td><td className="n">–</td><td className="n">–</td></tr>}</Table>
        {p.chance && <p>The strategy did better than {num(p.chance.beaten, 0)}% of {num(2000, 0)} random picks. A real edge would beat at least 95%.</p>}
        <p className="muted small">"Against Nifty 100" is the average result of each trade in %, less the index over the same days.</p></Card>
      <Card title="Where the results came from">{p.splits.map((g) => <details className="part" key={g.name}><summary><strong>{g.name}</strong></summary><Table id="strategy-split" cols={[g.name, N("Trades"), N("Made money"), N("Average"), N("Total")]}>
        {g.rows.map((x) => <tr key={x.name}><td>{x.name}</td><td className="n">{x.trades}</td><td className="n">{num(x.won, 0)}%</td><td className={tone(x.average)}>{r(x.average)}</td><td className="n">{r(x.total)}</td></tr>)}</Table></details>)}
        <p className="muted small">Best: {p.best.map((x) => `${x.name} ${r(x.total)}`).join(", ")}. Worst: {p.worst.map((x) => `${x.name} ${r(x.total)}`).join(", ")}. Groups with few trades say very little.</p></Card>
      <Fold title="Would other settings change the answer?" note="One change at a time">
        <p>These show how much the answer depends on each guess. Picking the best one afterwards would only fit the past.</p>
        <Table id="strategy-variations" cols={["Change", N("Trades"), N("Made money"), N("Average"), N("90% range")]}>
          <tr><td><strong>As designed</strong></td><td className="n">{s.trades}</td><td className="n">{num(s.won, 0)}%</td><td className={tone(s.average)}>{r(s.average)}</td><td className="n"><Range v={s.range} /></td></tr>
          {p.variations.map((x) => <tr key={x.name}><td>{x.name}</td><td className="n">{x.trades}</td><td className="n">{num(x.won, 0)}%</td><td className={tone(x.average)}>{r(x.average)}</td><td className="n"><Range v={x.range} /></td></tr>)}</Table></Fold>
      <Fold title="Why are there so few trades?" note={`${num(p.funnel[p.funnel.length - 1].left, 0)} of ${num(first, 0)} stock-days pass every rule`}>
        <Table id="strategy-funnel" cols={["Rule, in order", N("Left"), N("Share of all")]}>{p.funnel.map((f) => <tr key={f.name}><td>{f.name}</td><td className="n">{num(f.left, 0)}</td><td className="n">{num((100 * f.left) / first, 2)}%</td></tr>)}</Table>
        <p>Then, of {s.signals} orders: {Object.entries(p.not_filled).map(([k, v]) => `${k.toLowerCase()} (${v})`).join(", ") || "all filled"}.</p></Fold>
      <Trades key={view + "t"} p={p} rules={rules} /></>}
    <Fold title="How the test works">
      <p><strong>Buying.</strong> A signal uses only what was known that evening. The order goes in the next session after the open, and is dropped if the price opens more than 0.5 ATR above the day-before high that triggered it.</p>
      <p><strong>Selling.</strong> The stop is 0.2 ATR below the low of the fall. The target is twice the risk. Otherwise the shares are sold at the close 10 sessions later. If a day touched both, 15-minute prices decide which came first, and the stop counts when they cannot. If the price opens below the stop, the sale is at that lower price.</p>
      <p><strong>Costs.</strong> Zerodha's delivery charges of December 2026: 0.1% STT each way, 0.015% stamp duty, exchange and SEBI charges with GST, and ₹15.34 for each sale. On top, 0.05% is lost on each order and 0.1% on a stop. Dividends are added. Income tax is not included.</p>
      <p><strong>Account.</strong> At most {rupees(limits.trade_risk)} at risk per trade, {rupees(limits.notional)} in one company, {rupees(limits.gross)} in total, {limits.positions} positions, and {limits.per_sector} in a sector. The PRD's daily loss limit is not simulated.</p>
      <p><strong>Own choices.</strong> The PRD left these open: the low must be at most 3 sessions old, the stop at most 2.5 ATR away, and the reward at least 1.5 times the risk after costs. The slippage figures are also mine. The market score is not a rule here.</p>
      <p><strong>Not covered.</strong> Companies that left the Nifty 100, news and filings on past days, and price limits or halts. For past days, the day results came out stands in for the date announced beforehand. Past days use today's charges.</p></Fold>
  </>;
}

type Judged = { days: number; agreement: number; t: number | null; best_fifth: number } | null;
type Study = { date: string | null; report: { until: string; top: number; keep: number; pass_share: number;
  measures: { key: string; name: string; about: string; "5": Judged; "20": Judged; "60": Judged; large: Judged; years: Record<string, number>; passes: boolean }[];
  portfolios: { key: string; name: string; uses: string[]; from: string; months: number; return: number; everyone: number; index: number; years: Record<string, { return: number; everyone: number }>;
    beaten: number; drawdown: number; everyone_drawdown: number; turnover: number; passes: boolean; holds: string[] }[];
  checks: { name: string; return: number; everyone: number }[]; bias: { year: number; ours: number; real: number }[] } };

const Verdict = ({ ok }: { ok: boolean }) => <Badge tone={ok ? "good" : "idle"}>{ok ? "Passes" : "Does not pass"}</Badge>;

/** The wider search: which measures, and which simple portfolios, have come before better returns. */
function Ideas({ data }: { data: Study["report"] }) {
  const m = [...data.measures].sort((a, b) => (b["20"]?.t ?? -9) - (a["20"]?.t ?? -9)), p = data.portfolios, count = (x: { passes: boolean }[]) => x.filter((y) => y.passes).length || "None";
  const years = [...new Set(p.flatMap((x) => Object.keys(x.years)))].sort();
  return <>
    <h2 className="section">Other ideas tested</h2>
    <section className="card lead"><p><strong>{count(m)}</strong> of {m.length} measures and <strong>{count(p)}</strong> of {p.length} portfolios passed. The pass marks were set before any result was seen.</p>
      <p className="muted small">The study was run once, on data to {day(data.until)}, and does not update. Running it again and again until something passes would only find luck.</p></section>
    <Card title="Monthly portfolios">
      <Notice>Each holds the {data.top} best-ranked companies in equal amounts, changed once a month, after all costs. "All" is holding every company equally.</Notice>
      <Table id="study-portfolios" cols={["Portfolio", N("Return"), N("All"), N("Nifty 100"), ...years.map((y) => N(`${y}, against all`)), N("Beats random"), N("Deepest fall"), "Result"]}>
        {p.map((x) => <tr key={x.key}><td>{x.name}<br /><span className="muted">since {day(x.from)}</span></td><td className="n">{pct(x.return)}</td><td className="n">{pct(x.everyone)}</td><td className="n">{pct(x.index)}</td>
          {years.map((y) => { const v = x.years[y]; return <td key={y} className={tone(v && v.return - v.everyone)}>{v ? `${signed(v.return - v.everyone, 1)} points` : "–"}</td>; })}
          <td className="n">{num(x.beaten, 0)}%</td><td className="n">{pct(x.drawdown)}</td><td><Verdict ok={x.passes} /></td></tr>)}</Table>
      <p className="muted small">To pass, a portfolio must beat holding all companies in every year and beat {data.pass_share}% of random portfolios that trade as often.</p></Card>
    <Card title="Quality and valuation came closest. Does it hold up?">
      <Table id="study-checks" cols={["Change", N("Return"), N("All"), N("Difference")]}>{data.checks.map((x) => <tr key={x.name}><td className="detail">{x.name}</td><td className="n">{pct(x.return)}</td><td className="n">{pct(x.everyone)}</td><td className={tone(x.return - x.everyone)}>{signed(x.return - x.everyone, 1)} points</td></tr>)}</Table>
      <p className="muted small">A dependable approach would not need a certain buying day or three lucky companies.</p></Card>
    <Fold title="Every measure" note={`${count(m)} of ${m.length} passed`}>
      <p>Each evening of 2024 and 2025 the companies were ranked on each measure, and that ranking was compared with their returns over the next 20 sessions. Agreement runs from −1 to +1: 0 means no link, and 0.05 would already be useful. t of 2 or more is needed, and agreement in both years.</p>
      <Table id="study-measures" cols={["Measure", N("Agreement"), N("t"), N("2024"), N("2025"), N("Best fifth against average"), N("5 sessions"), N("60 sessions"), "Result"]}>
        {m.map((x) => <tr key={x.key}><td className="detail">{x.name}<br /><span className="muted">{x.about}</span></td><td className="n">{x["20"] ? signed(x["20"].agreement, 3) : "–"}</td><td className="n">{x["20"]?.t == null ? "–" : signed(x["20"].t, 1)}</td>
          <td className="n">{x.years["2024"] == null ? "–" : signed(x.years["2024"], 3)}</td><td className="n">{x.years["2025"] == null ? "–" : signed(x.years["2025"], 3)}</td><td className="n">{pct(x["20"]?.best_fifth, 2)}</td>
          <td className="n">{x["5"] ? signed(x["5"].agreement, 3) : "–"}</td><td className="n">{x["60"] ? signed(x["60"].agreement, 3) : "–"}</td><td><Verdict ok={x.passes} /></td></tr>)}</Table></Fold>
    <Fold title="How much does using today's list flatter the past?" note="Several points a year">
      <p>Today's Nifty 100 includes companies that joined because they had already risen. Holding them equally looks better than NSE's own equal-weight index, which held the companies that were in it at the time.</p>
      <Table id="study-bias" cols={["Year", N("Today's companies, held equally"), N("NSE equal-weight index")]}>{data.bias.map((x) => <tr key={x.year}><td>{x.year}</td><td className="n">{pct(x.ours)}</td><td className="n">{pct(x.real)}</td></tr>)}</Table>
      <p className="muted small">The first column includes dividends and the index does not, which explains a little over 1 point a year.</p></Fold>
  </>;
}

type Side = { trades: number; before: number; after: number; won: number; target: number; stop: number; years: number[] };
type Quick = { until: string; periods: string[]; slip: number; day: { charges: number; pair: string; any: Side }; days: { charges: number; pair: string; any: Side }; all: Side; often: Side; every_support: Side;
  patterns: { name: string; passes: boolean; day: Side; days: Side; pairs: ({ pair: string; hold: string } & Side)[] }[]; supports: { name: string; with: Side; without: Side }[];
  models: { hold: string; pair: string; kind: string; inputs: number; y2025: Yearly; y2026: Yearly }[]; oi: { sessions: number; rows: { name: string; trades: number; before: number; after: number }[] }; night: number; inside: number };
type Yearly = { trades: number; average: number; before_costs: number; won: number };
const small = (v: number) => (Math.abs(v) < 0.005 ? "0%" : `${signed(v)}%`);

/** Fourteen 15-minute patterns, aimed at 0.5 to 1% a trade. */
function QuickTrades({ d }: { d: Quick }) {
  const [open, setOpen] = useState(""), passed = d.patterns.filter((p) => p.passes).length, cost = d.all.before - d.all.after;
  const rows = [...d.patterns].sort((a, b) => b.day.before - a.day.before);
  return <>
    <h2 className="section">Quick trades on 15-minute patterns</h2>
    <section className="card lead"><p><strong>{passed || "None"}</strong> of {d.patterns.length} patterns made money. Before costs the average same-day trade earned {small(d.all.before)}. Buying and selling costs about {num(cost)}%.</p>
      <p className="muted small">{num(d.all.trades, 0)} signals in today's Nifty 100 companies, January 2023 to {day(d.until)}. The study was run once and does not update.</p></section>
    <Card title="Every pattern">
      <Notice>All figures are the average result of a trade. Same day: target 0.75%, stop 0.5%, sold by 15:15. Up to 5 sessions: target 1%, stop 1%. Select a pattern for the other targets and stops.</Notice>
      <Table id="quick-patterns" cols={["Pattern", N("Trades"), N("Same day, before costs"), ...d.periods.map((y) => N(`After costs, ${y}`)), N("5 sessions, before costs"), N("5 sessions, after costs"), "Result"]}>
        {rows.map((p) => <Fragment key={p.name}><tr><td className="detail"><button className="link" style={{ textAlign: "left" }} aria-expanded={open === p.name} onClick={() => setOpen(open === p.name ? "" : p.name)}>{open === p.name ? "▾" : "▸"} {p.name}</button></td>
          <td className="n">{num(p.day.trades, 0)}</td><td className="n">{small(p.day.before)}</td>{p.day.years.map((v, i) => <td key={i} className={tone(v)}>{small(v)}</td>)}<td className="n">{small(p.days.before)}</td><td className={tone(p.days.after)}>{small(p.days.after)}</td><td><Verdict ok={p.passes} /></td></tr>
          {open === p.name && <tr className="open"><td colSpan={9}><Table id="quick-pairs" cols={["Held", "Target / stop, %", N("Trades"), N("Made money"), N("Target reached"), N("Stopped out"), N("Before costs"), N("After costs")]}>
            {p.pairs.map((x) => <tr key={x.hold + x.pair}><td>{x.hold}</td><td>{x.pair}</td><td className="n">{num(x.trades, 0)}</td><td className="n">{num(x.won, 0)}%</td><td className="n">{num(x.target, 0)}%</td><td className="n">{num(x.stop, 0)}%</td><td className="n">{small(x.before)}</td><td className={tone(x.after)}>{small(x.after)}</td></tr>)}</Table></td></tr>}</Fragment>)}
        <tr><td><strong>Buying at any time</strong></td><td className="n">{num(d.day.any.trades, 0)}</td><td className="n">{small(d.day.any.before)}</td>{d.day.any.years.map((v, i) => <td key={i} className={tone(v)}>{small(v)}</td>)}<td className="n">{small(d.days.any.before)}</td><td className={tone(d.days.any.after)}>{small(d.days.any.after)}</td><td /></tr></Table></Card>
    <Card title="Do volume, open interest and the market help?">
      <Notice>All patterns together, same day, before costs. Each kind of support would need to add about {num(cost)} points to pay its way.</Notice>
      <Table id="quick-supports" cols={["Support", N("Trades with it"), N("With it"), N("Without it"), N("With it, after costs")]}>
        {d.supports.map((x) => <tr key={x.name}><td>{x.name}</td><td className="n">{num(x.with.trades, 0)}</td><td className="n">{small(x.with.before)}</td><td className="n">{small(x.without.before)}</td><td className={tone(x.with.after)}>{small(x.with.after)}</td></tr>)}
        <tr><td><strong>All seven at once</strong></td><td className="n">{num(d.every_support.trades, 0)}</td><td className="n">{small(d.every_support.before)}</td><td className="n">–</td><td className={tone(d.every_support.after)}>{small(d.every_support.after)}</td></tr></Table>
      <p>Open interest during the day could only be tested on {d.oi.sessions} sessions, because Kite keeps it only for contracts still trading. Patterns with open interest up 1% or more that day earned {small(d.oi.rows[1].before)} before costs, against {small(d.oi.rows[0].before)} for all patterns.</p></Card>
    <Fold title="Could a model find a better combination?" note="Not after costs">
      <p>Models learned from {d.models[0].inputs} inputs at every quarter hour of 2023 and 2024: prices, volume, patterns, open interest, sector, market and volatility. The best on 2025 was then tried once on 2026.</p>
      <Table id="quick-models" cols={["Held", "Target / stop, %", N("Trades 2025"), N("After costs 2025"), N("Trades 2026"), N("Before costs 2026"), N("After costs 2026")]}>{d.models.map((m) => <tr key={m.hold}><td>{m.hold}</td><td>{m.pair}</td><td className="n">{m.y2025.trades}</td><td className={tone(m.y2025.average)}>{small(m.y2025.average)}</td><td className="n">{m.y2026.trades}</td><td className="n">{small(m.y2026.before_costs)}</td><td className={tone(m.y2026.average)}>{small(m.y2026.average)}</td></tr>)}</Table></Fold>
    <Fold title="Why small targets are so hard" note="Costs, and winning often is not enough">
      <p><strong>Costs.</strong> A same-day trade of ₹1 lakh pays {num(d.day.charges)}% in charges and about 0.05% to 0.1% in slippage. Holding overnight pays {num(d.days.charges)}% in charges, because STT is taken on both sides.</p>
      <p><strong>Winning often.</strong> With a 0.5% target and a 2% stop, {num(d.often.won, 0)}% of trades make money, yet the average trade loses {num(-d.often.after)}%. One stop wipes out several wins.</p>
      <p><strong>Time of day.</strong> These shares rose {num(d.night)}% on average between one afternoon and the next morning's open, and fell {num(-d.inside)}% during trading hours. Same-day trades miss the part of the day that has paid.</p></Fold>
  </>;
}

type NamedSide = { trades: number; before?: number; after?: number; excess?: number; win?: number; loss?: number; won?: number; bars?: number };
type NamedRow = { key: string; family: string; name: string; leaves: string; same_day: boolean; daily: boolean; passes: boolean; all: NamedSide; years: NamedSide[]; supports: { name: string; with: NamedSide; without: NamedSide }[]; every_support: NamedSide; lengths: ({ pair: string } & NamedSide)[] };
type Named = { until: string; periods: string[]; charges: { day: number; days: number }; slip: number; rows: NamedRow[] };
const maybe = (v?: number) => (v == null ? "–" : small(v));

/** EMA crossovers, mean reversion and VWAP, each leaving by its own rule. */
function NamedStrategies({ d }: { d: Named }) {
  const [open, setOpen] = useState(""), passed = d.rows.filter((x) => x.passes).length;
  const rows = (same: boolean) => d.rows.filter((x) => x.same_day === same), span = d.periods.length + 6;
  const table = (id: string, same: boolean) => <Table id={id} cols={["Strategy", N("Trades"), N("Made money"), N("Before costs"), ...d.periods.map((y) => N(`After costs, ${y}`)), ...(same ? [] : [N("Against holding all")]), "Result"]}>
    {rows(same).map((x) => <Fragment key={x.key}><tr><td className="detail"><button className="link" style={{ textAlign: "left" }} aria-expanded={open === x.key} onClick={() => setOpen(open === x.key ? "" : x.key)}>{open === x.key ? "▾" : "▸"} {x.name}</button><div className="muted small">{x.family}. Ends: {x.leaves[0].toLowerCase() + x.leaves.slice(1)}</div></td>
      <td className="n">{num(x.all.trades, 0)}</td><td className="n">{num(x.all.won ?? 0, 0)}%</td><td className="n">{maybe(x.all.before)}</td>{x.years.map((y, i) => <td key={i} className={tone(y.after ?? 0)}>{maybe(y.after)}</td>)}
      {!same && <td className={tone(x.all.excess ?? 0)}>{maybe(x.all.excess)}</td>}<td><Verdict ok={x.passes} /></td></tr>
      {open === x.key && <tr className="open"><td colSpan={span}>
        <p>The average winner made {maybe(x.all.win)} and the average loser {maybe(x.all.loss)}. Trades lasted {num(x.all.bars ?? 0, 0)} {x.daily ? "sessions" : "bars of 15 minutes"} on average.</p>
        <Table id="named-supports" cols={["With this support", N("Trades"), N("Before costs"), N("Before costs, without it"), N("After costs")]}>
          {x.supports.map((s) => <tr key={s.name}><td>{s.name}</td><td className="n">{num(s.with.trades, 0)}</td><td className="n">{maybe(s.with.before)}</td><td className="n">{maybe(s.without.before)}</td><td className={tone(s.with.after ?? 0)}>{maybe(s.with.after)}</td></tr>)}
          <tr><td>All four at once</td><td className="n">{num(x.every_support.trades, 0)}</td><td className="n">{maybe(x.every_support.before)}</td><td className="n">–</td><td className={tone(x.every_support.after ?? 0)}>{maybe(x.every_support.after)}</td></tr></Table>
        {x.lengths.length > 0 && <Table id="named-lengths" cols={["Other average lengths", N("Trades"), N("Before costs"), N("After costs")]}>
          {x.lengths.map((l) => <tr key={l.pair}><td>{l.pair}</td><td className="n">{num(l.trades, 0)}</td><td className="n">{maybe(l.before)}</td><td className={tone(l.after ?? 0)}>{maybe(l.after)}</td></tr>)}</Table>}</td></tr>}</Fragment>)}</Table>;
  return <>
    <h2 className="section">EMA crossover, mean reversion and VWAP</h2>
    <section className="card lead"><p><strong>{passed || "None"}</strong> of {d.rows.length} versions passed. The same-day ones lost money after costs. The overnight ones rose with the market and earned less than holding all the companies.</p>
      <p className="muted small">Today's Nifty 100 companies, January 2023 to {day(d.until)}. Each strategy leaves by its own rule. The study was run once and does not update.</p></section>
    <Card title="Bought and sold the same day">
      <Notice>All figures are the average result of a trade. Charges are {num(d.charges.day)}% and slippage about 0.1% for a round trip of ₹1 lakh. Select a strategy to see volume, open interest and other support.</Notice>{table("named-day", true)}</Card>
    <Card title="Held overnight">
      <Notice>Charges are {num(d.charges.days)}% and slippage about 0.1%. "Against holding all" is the result after costs minus what all the companies earned over the same hours. A strategy below zero there did not add anything.</Notice>{table("named-days", false)}</Card>
  </>;
}

type SixSide = { trades: number; before?: number; after?: number; excess?: number; win?: number; loss?: number; risk?: number; won?: number; sessions?: number };
type Curve = { years: { year: number; return: number }[]; total: number; a_year: number; fall: number; invested?: number; trades?: number };
type SixRow = { key: string; name: string; passes: boolean; all: SixSide; years: SixSide[]; early: SixSide; since: SixSide; states: Record<string, SixSide>; other: ({ name: string; years: number[] } & Omit<SixSide, "sessions">)[]; plain: Curve; filtered: Curve };
type Six = { until: string; first: string; periods: string[]; charges: number; slip: number; already_over: number; rows: SixRow[]; start: string; holding: Curve; holding_filtered: Curve; index: Curve; combined: Curve; combined_plain: Curve; combined_order: [number, number];
  states: { state: string; sessions: number; next20: number; spells: number }[] };
const MARKET: Record<string, string> = { full: "Full: above the 200-day average, breadth over 60%", some: "Selective: everything between", none: "No new purchases: below it, breadth under 40%" };
const ratio = (x: SixSide) => (x.win && x.loss ? -x.win / x.loss : 0);

/** Six daily strategies and the market filter that came with them. */
function SixStrategies({ d }: { d: Six }) {
  const [open, setOpen] = useState(""), passed = d.rows.filter((x) => x.passes).length, losing = d.rows.filter((x) => (x.since.after ?? 0) < 0).length;
  const line = (name: string, c: Curve, strong = false) => <tr key={name}><td>{strong ? <strong>{name}</strong> : name}</td><td className={tone(c.a_year)}>{pct(c.a_year)}</td>{c.years.map((y) => <td key={y.year} className={tone(y.return)}>{pct(y.return)}</td>)}<td className="n">{pct(c.fall)}</td><td className="n">{c.invested == null ? "–" : `${num(c.invested, 0)}%`}</td></tr>;
  return <>
    <h2 className="section">Six daily strategies and a market filter</h2>
    <section className="card lead"><p><strong>{passed || "None"}</strong> of {d.rows.length} strategies passed. Since {day(d.start)}, {losing === d.rows.length ? "all of them" : `${losing} of them`} lost money after costs on the average trade. The gains before that came from the strong market at the end of 2023.</p>
      <p className="muted small">Today's Nifty 100 companies, daily bars, signals from {day(d.first)} to {day(d.until)}. The study was run once and does not update.</p></section>
    <Card title="Every strategy">
      <Notice>The figures by year are the average result of a trade after costs. Reward to risk is the average winner divided by the average loser. "Needed" is the share of winners that would break even. Select a strategy for the market state and other settings.</Notice>
      <Table id="six-rows" cols={["Strategy", N("Trades"), N("Reward to risk"), N("Won"), N("Needed"), ...d.periods.map((y) => N(y)), N(`Since ${day(d.start)}`), N("Against holding all"), "Result"]}>
        {d.rows.map((x) => <Fragment key={x.key}><tr><td className="detail"><button className="link" style={{ textAlign: "left" }} aria-expanded={open === x.key} onClick={() => setOpen(open === x.key ? "" : x.key)}>{open === x.key ? "▾" : "▸"} {x.name}</button></td>
          <td className="n">{num(x.all.trades, 0)}</td><td className="n">{num(ratio(x.all), 1)}</td><td className="n">{num(x.all.won ?? 0, 0)}%</td><td className="n">{num(100 / (1 + ratio(x.all)), 0)}%</td>{x.years.map((y, i) => <td key={i} className={tone(y.after ?? 0)}>{maybe(y.after)}</td>)}
          <td className={tone(x.since.after ?? 0)}>{maybe(x.since.after)}</td><td className={tone(x.all.excess ?? 0)}>{maybe(x.all.excess)}</td><td><Verdict ok={x.passes} /></td></tr>
          {open === x.key && <tr className="open"><td colSpan={d.periods.length + 8}>
            <p>The average winner made {maybe(x.all.win)} and the average loser {maybe(x.all.loss)}. The first stop was {num(x.all.risk ?? 0, 1)}% below the purchase and trades lasted {num(x.all.sessions ?? 0, 0)} sessions on average.{x.key === "reversion" && ` On ${d.already_over}% of signals RSI(2) was already above 70, so the exit rule sold almost at once.`}</p>
            <Table id="six-states" cols={["Market on the signal day", N("Trades"), N("Made money"), N("After costs"), N("Against holding all")]}>{Object.entries(x.states).map(([k, v]) => <tr key={k}><td>{MARKET[k]}</td><td className="n">{num(v.trades, 0)}</td><td className="n">{num(v.won ?? 0, 0)}%</td><td className={tone(v.after ?? 0)}>{maybe(v.after)}</td><td className={tone(v.excess ?? 0)}>{maybe(v.excess)}</td></tr>)}</Table>
            <Table id="six-other" cols={["Other settings", N("Trades"), ...d.periods.map((y) => N(`After costs, ${y}`)), N("Against holding all")]}>{x.other.map((o) => <tr key={o.name}><td>{o.name}</td><td className="n">{num(o.trades, 0)}</td>{o.years.map((v, i) => <td key={i} className={tone(v)}>{small(v)}</td>)}<td className={tone(o.excess ?? 0)}>{maybe(o.excess)}</td></tr>)}</Table></td></tr>}</Fragment>)}</Table></Card>
    <Card title="What ₹10 lakh would have done">
      <Notice>From {day(d.start)}, up to 10 positions of a tenth each, best-ranked signals first, idle cash earning nothing. With the filter: 5 positions in a selective market and no new ones in a weak market.</Notice>
      <Table id="six-accounts" cols={["Account", N("A year"), ...d.holding.years.map((y) => N(String(y.year))), N("Worst fall"), N("Invested")]}>
        {line("All companies held equally", d.holding, true)}{line("Nifty 100", d.index, true)}{line("All companies, share invested set by the filter", d.holding_filtered)}{line("Strategies switched by market, with the filter", d.combined)}{line("All six together, no filter", d.combined_plain)}
        {d.rows.flatMap((x) => [line(x.name, x.plain), line(`${x.name}, with the filter`, x.filtered)])}</Table>
      <p className="muted small">The switched account depends on which signal is taken first. In 20 random orders its total result ran from {pct(d.combined_order[0])} to {pct(d.combined_order[1])}. Results leave out dividends.</p></Card>
    <Card title="Did the filter point the right way?">
      <Table id="six-filter" cols={["Market state", N("Sessions"), N("Separate spells"), N("All companies over the next 20 sessions")]}>{d.states.map((s) => <tr key={s.state}><td>{MARKET[s.state]}</td><td className="n">{s.sessions}</td><td className="n">{s.spells}</td><td className={tone(s.next20)}>{pct(s.next20)}</td></tr>)}</Table>
      <p>Prices rose about as much after weak days as after strong ones. The filter made falls smaller mainly by holding less, and it also missed recoveries.</p></Card>
    <Fold title="Settings chosen where the list left them open" note="Fixed before the first run">
      <ul><li>Trailing stop: the highest close minus 3 ATR, acting on the close. The first stop of 2 ATR is a resting order.</li>
        <li>Pullback: the low came within 1% of the 20- or 50-day average and RSI(14) was at 40 or less in the last 5 days. The stop is the lowest low of 10 days. The trend has deteriorated on a close below the 50-day average, once the price has been above it, or below the 200-day average.</li>
        <li>Contraction: the bandwidth was in its lowest 20% on one of the 5 days before the breakout.</li>
        <li>Ranking: top 15, sold below rank 30, bought on a breakout or pullback signal.</li>
        <li>Mean reversion: the first stop is 2 ATR. The 50/200-day crossover counts for 10 sessions.</li>
        <li>Filter: the two cases the list does not name count as selective. High VIX means the highest 20% of 126 days, with breadth down 10 points in 10 sessions.</li></ul></Fold>
  </>;
}

type CandleRow = { key: string; daily: boolean; short: boolean; name: string; passes: boolean; all: NamedSide; years: NamedSide[]; confirmed: NamedSide; exits: ({ name: string } & NamedSide)[] };
type CandleGroup = { daily: boolean; short: boolean; all: NamedSide; random: NamedSide; confirmed: NamedSide; four: NamedSide; supports: { name: string; with: NamedSide; without: NamedSide }[] };
type Candles = { until: string; periods: string[]; charges: { day: number; days: number }; slip: number; rows: CandleRow[]; groups: CandleGroup[]; warnings: { name: string; signals: number; move: number; years: number[] }[] };
/** Winners needed to break even with a target and a stop, when a round trip costs `cost`. All in percent. */
const needed = (target: number, stop: number, cost: number) => ((stop + cost) / (target + stop)) * 100;

/** Bullish and bearish candlestick patterns on 15-minute and daily bars. */
function CandlePatterns({ d }: { d: Candles }) {
  const [open, setOpen] = useState(""), passed = d.rows.filter((x) => x.passes).length, day15 = d.charges.day + 2 * d.slip;
  const table = (id: string, daily: boolean) => <Table id={id} cols={["Pattern", N("Trades"), N("Reward to risk"), N("Won"), N("Needed"), N("Before costs"), ...d.periods.map((y) => N(`After costs, ${y}`)), ...(daily ? [N("Against holding all")] : []), "Result"]}>
    {d.rows.filter((x) => x.daily === daily).map((x) => { const id2 = x.name + daily, k = -(x.all.win ?? 0) / (x.all.loss || -1); return <Fragment key={id2}><tr><td className="detail"><button className="link" style={{ textAlign: "left" }} aria-expanded={open === id2} onClick={() => setOpen(open === id2 ? "" : id2)}>{open === id2 ? "▾" : "▸"} {x.name}</button></td>
      <td className="n">{num(x.all.trades, 0)}</td><td className="n">{num(k, 1)}</td><td className="n">{num(x.all.won ?? 0, 0)}%</td><td className="n">{num(100 / (1 + k), 0)}%</td><td className="n">{maybe(x.all.before)}</td>{x.years.map((y, i) => <td key={i} className={tone(y.after ?? 0)}>{maybe(y.after)}</td>)}
      {daily && <td className={tone(x.all.excess ?? 0)}>{maybe(x.all.excess)}</td>}<td><Verdict ok={x.passes} /></td></tr>
      {open === id2 && <tr className="open"><td colSpan={d.periods.length + (daily ? 8 : 7)}><Table id="candle-exits" cols={["Other ways to trade it", N("Trades"), N("Won"), N("Before costs"), N("After costs")]}>
        {[...x.exits, { ...x.confirmed, name: "Waiting for the next bar to confirm" }].map((e) => <tr key={e.name}><td>{e.name}</td><td className="n">{num(e.trades, 0)}</td><td className="n">{num(e.won ?? 0, 0)}%</td><td className="n">{maybe(e.before)}</td><td className={tone(e.after ?? 0)}>{maybe(e.after)}</td></tr>)}</Table></td></tr>}</Fragment>; })}</Table>;
  const label = (g: CandleGroup) => (g.daily ? "Daily, bullish" : g.short ? "15-minute, bearish" : "15-minute, bullish");
  const line = (name: string, pick: (g: CandleGroup) => NamedSide) => <tr key={name}><td>{name}</td>{d.groups.map((g) => <td key={label(g)} className="n">{maybe(pick(g).before)}</td>)}</tr>;
  return <>
    <h2 className="section">Candlestick patterns</h2>
    <section className="card lead"><p><strong>{passed || "None"}</strong> of {d.rows.length} tests passed. On 15-minute bars the patterns earned about nothing before costs. On daily bars they earned less than holding all the companies.</p>
      <p className="muted small">Today's Nifty 100 companies, January 2023 to {day(d.until)}. Bought at the open after the pattern, stop just beyond it, target twice the risk. The study was run once and does not update.</p></section>
    <Card title="15-minute bars, closed the same day"><Notice>Average result of a trade. A round trip costs about {num(day15)}%, slippage included. Bearish patterns are sold short. Select a pattern for other exits.</Notice>{table("candles-15m", false)}</Card>
    <Card title="Daily bars, held up to 10 sessions"><Notice>Bullish patterns only, because shares cannot be held short overnight. A round trip costs about {num(d.charges.days + 2 * d.slip)}%.</Notice>{table("candles-day", true)}</Card>
    <Card title="Does the pattern itself add anything?">
      <Notice>All patterns together, average result before costs. The comparison trades use the same exits on randomly chosen bars after a fall (or after a rise, for short sales).</Notice>
      <Table id="candle-groups" cols={["", ...d.groups.map((g) => N(label(g)))]}>{line("With a pattern", (g) => g.all)}{line("Without a pattern, chosen at random", (g) => g.random)}{line("Pattern, confirmed by the next bar", (g) => g.confirmed)}{d.groups[0].supports.map((s, i) => line(`Pattern, and ${(s.name.startsWith("Nifty") ? s.name : s.name[0].toLowerCase() + s.name.slice(1)).replace("lowest low (or highest high)", "low or high")}`, (g) => g.supports[i].with))}</Table></Card>
    <Fold title="Do bearish patterns on daily bars warn of a fall?" note="Not reliably"><p>Average move over the next 10 sessions, compared with all the companies. A useful warning would be clearly below zero in every period.</p>
      <Table id="candle-warnings" cols={["Pattern", N("Signals"), N("All years"), ...d.periods.map((y) => N(y))]}>{d.warnings.map((w) => <tr key={w.name}><td>{w.name}</td><td className="n">{num(w.signals, 0)}</td><td className="n">{small(w.move)}</td>{w.years.map((v, i) => <td key={i} className={tone(v)}>{small(v)}</td>)}</tr>)}</Table></Fold>
    <Fold title="Would scalping be easier?" note="Smaller targets make costs weigh more">
      <p>Scalping itself was not tested, because it needs 1-minute prices. The costs can still be worked out. With a target of 0.3% and a stop of 0.2%, pure chance reaches the target first about 40% of the time.</p>
      <Table id="scalp-costs" cols={["Cost of a round trip", N("Target 0.3%, stop 0.2%"), N("Target 0.5%, stop 0.3%"), N("Target 1%, stop 0.5%")]}>
        {([["By chance, no costs", 0], ["₹5 lakh a trade, no slippage: 0.045%", .045], [`₹1 lakh a trade, with slippage: ${num(day15)}%`, day15]] as [string, number][]).map(([n, c]) => <tr key={n}><td>{n}</td><td className="n">{num(needed(.3, .2, c), 0)}%</td><td className="n">{num(needed(.5, .3, c), 0)}%</td><td className="n">{num(needed(1, .5, c), 0)}%</td></tr>)}</Table>
      <p className="muted small">The table shows the share of trades that must reach the target to break even.</p></Fold>
  </>;
}

type LongSide = { trades: number; before: number; after: number; lead: number; lead_good?: number; win: number; loss: number; won: number; stopped: number; t?: number };
type Longer = { until: string; first: string; scored: string; cost: number; holds: ({ sessions: number; cost_a_year: number } & LongSide)[]; stops: ({ stop: number | null } & LongSide)[]; quality: ({ group: string; parts: LongSide[] } & LongSide)[];
  idea: { passes: boolean; parts: LongSide[] } & LongSide; grid: ({ buy: string; sessions: number; stop: number | null; parts: LongSide[] } & LongSide)[]; start: string; holding: ({ group: string; companies: number; turnover: number } & Curve)[]; index: Curve; account: Curve };
const GROUP: Record<string, string> = { all: "All companies", high: "High quality (70 or more)", best: "Best 25 quality scores", fair: "High quality at a fair price", low: "Quality below 70" };
const PURCHASE: Record<string, string> = { pullback: "Pullback", breakout: "Breakout", monthly: "Every month, no timing" };

/** Fewer, longer trades with a wider stop, in high-quality companies. */
function LongerTrades({ d }: { d: Longer }) {
  const stop = (m: number | null) => (m ? `${m} ATR` : "No stop"), both = d.grid.filter((x) => x.parts.every((p) => p.lead > 0)).length;
  const line = (name: string, c: Curve, strong = false) => <tr key={name}><td>{strong ? <strong>{name}</strong> : name}</td><td className={tone(c.a_year)}>{pct(c.a_year)}</td>{c.years.map((y) => <td key={y.year} className={tone(y.return)}>{pct(y.return)}</td>)}<td className="n">{pct(c.fall)}</td></tr>;
  return <>
    <h2 className="section">Longer trades in high-quality companies</h2>
    <section className="card lead"><p>Holding longer solves the cost problem, but the signals still <strong>{d.idea.passes ? "beat" : "did not beat"}</strong> holding the companies. Owning high-quality companies did better than trading in and out of them.</p>
      <p className="muted small">Signals from {day(d.first)}, and from {day(d.scored)} where quality scores are used, to {day(d.until)}. The study was run once and does not update.</p></section>
    <Card title="How long to hold">
      <Notice>The same pullback and breakout signals in all companies, without a stop. A round trip costs {num(d.cost)}% however long it lasts. "Against holding all" is the result after costs minus what all the companies earned over the same days.</Notice>
      <Table id="long-holds" cols={["Sessions held", N("Costs a year, if always invested"), N("Won"), N("Before costs"), N("After costs"), N("Against holding all")]}>{d.holds.map((x) => <tr key={x.sessions}><td>{x.sessions}</td><td className="n">{num(x.cost_a_year, 1)}%</td><td className="n">{num(x.won, 0)}%</td><td className="n">{small(x.before)}</td><td className={tone(x.after)}>{small(x.after)}</td><td className={tone(x.lead)}>{small(x.lead)}</td></tr>)}</Table></Card>
    <Card title="How wide the stop should be">
      <Notice>The same signals, held up to 60 sessions.</Notice>
      <Table id="long-stops" cols={["Stop", N("Stopped out"), N("Won"), N("Average winner"), N("Average loser"), N("After costs"), N("Against holding all")]}>{d.stops.map((x) => <tr key={String(x.stop)}><td>{stop(x.stop)}</td><td className="n">{num(x.stopped, 0)}%</td><td className="n">{num(x.won, 0)}%</td><td className="n">{small(x.win)}</td><td className="n">{small(x.loss)}</td><td className={tone(x.after)}>{small(x.after)}</td><td className={tone(x.lead)}>{small(x.lead)}</td></tr>)}</Table></Card>
    <Card title="Whether quality helps">
      <Notice>Signals since {day(d.scored)}, held up to 60 sessions with a stop of 4 ATR. The last row is the idea fixed beforehand: pullbacks in high-quality companies, one position at a time in each.</Notice>
      <Table id="long-quality" cols={["Companies", N("Trades"), N("Won"), N("After costs"), N("Against holding all"), N("The same, to 2025"), N("The same, 2026")]}>{d.quality.map((x) => <tr key={x.group}><td>{GROUP[x.group]}</td><td className="n">{num(x.trades, 0)}</td><td className="n">{num(x.won, 0)}%</td><td className={tone(x.after)}>{small(x.after)}</td><td className={tone(x.lead)}>{small(x.lead)}</td>{x.parts.map((p, i) => <td key={i} className={tone(p.lead)}>{small(p.lead)}</td>)}</tr>)}
        <tr><td><strong>The idea: high quality, pullback</strong></td><td className="n">{num(d.idea.trades, 0)}</td><td className="n">{num(d.idea.won, 0)}%</td><td className={tone(d.idea.after)}>{small(d.idea.after)}</td><td className={tone(d.idea.lead)}>{small(d.idea.lead)}</td>{d.idea.parts.map((p, i) => <td key={i} className={tone(p.lead)}>{small(p.lead)}</td>)}</tr></Table></Card>
    <Card title="Holding against trading">
      <Notice>₹10 lakh from {day(d.start)}. The groups are held in equal amounts and changed at the start of each month, after costs and without dividends.</Notice>
      <Table id="long-holding" cols={["", N("A year"), ...d.index.years.map((y) => N(String(y.year))), N("Worst fall")]}>{d.holding.map((x) => line(`Holding: ${GROUP[x.group][0].toLowerCase()}${GROUP[x.group].slice(1)}`, x))}{line("Nifty 100", d.index)}{line("Trading the idea, up to 10 positions", d.account, true)}</Table></Card>
    <Fold title="All 36 combinations in high-quality companies" note={`${both} were ahead of holding all in both periods`}><p>With this many combinations some will look good by luck. None has a lead with t of 2 or more, which is the usual sign of more than luck.</p>
      <Table id="long-grid" cols={["Bought on", N("Sessions"), N("Stop"), N("Trades"), N("Won"), N("After costs"), N("Against holding all"), N("The same, to 2025"), N("The same, 2026"), N("t")]}>{d.grid.map((x) => <tr key={x.buy + x.sessions + x.stop}><td>{PURCHASE[x.buy]}</td><td className="n">{x.sessions}</td><td className="n">{stop(x.stop)}</td><td className="n">{num(x.trades, 0)}</td><td className="n">{num(x.won, 0)}%</td><td className={tone(x.after)}>{small(x.after)}</td><td className={tone(x.lead)}>{small(x.lead)}</td>{x.parts.map((p, i) => <td key={i} className={tone(p.lead)}>{small(p.lead)}</td>)}<td className="n">{x.t == null ? "–" : num(x.t, 1)}</td></tr>)}</Table></Fold>
  </>;
}

export function Strategy() {
  const now = useApi<Evening>("strategy", 60000), test = useApi<Backtest>("strategy/backtest", 300000), study = useApi<Study>("strategy/study"), quick = useApi<Quick>("strategy/intraday"), named = useApi<Named>("strategy/named"), six = useApi<Six>("strategy/six"), candles = useApi<Candles>("strategy/candles"), longer = useApi<Longer>("strategy/longer");
  if (!now.data) return now.error ? <Failed error={now.error} /> : <Notice>Loading…</Notice>;
  if (!now.data.date) return <Card title="Strategy"><Notice>Nothing yet. The strategy is checked after prices load.</Notice></Card>;
  return <>
    <div className="hero"><div><h1>Strategy</h1><p className="muted">Buy a strong company after a short fall, once the price starts to recover. After the close on {day(now.data.date)}</p></div></div>
    <Failed error={now.error || test.error} />
    <p className="alert soft">Research only. The app places no orders.</p>
    <Tonight data={now.data} />
    {test.data?.date ? <Results data={test.data} rules={now.data.rules} limits={now.data.limits} /> : <Notice>The backtest has not finished yet.</Notice>}
    {study.data?.date && <Ideas data={study.data.report} />}
    {quick.data && <QuickTrades d={quick.data} />}
    {named.data && <NamedStrategies d={named.data} />}
    {six.data && <SixStrategies d={six.data} />}
    {candles.data && <CandlePatterns d={candles.data} />}
    {longer.data && <LongerTrades d={longer.data} />}
  </>;
}
