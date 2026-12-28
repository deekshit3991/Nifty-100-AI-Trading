import { useMemo, useState } from "react";
import { crore, day, num, useApi, when } from "./api";
import { EVENT_NAMES, PriceChart, type Bar, type ChartEvent, type EventKind, type Step } from "./Chart";
import type { CoverageRow } from "./Coverage";
import { Card, Check, Failed, Notice, RangeBar, Segmented, Source, Table, useSaved } from "./ui";

type Fact = { metric: string; period_type: string; value: string; unit: string };
type Detail = {
  symbol: string; name: string; isin: string | null; industry: string | null; kind: string;
  actions: { ex_date: string; subject: string }[];
  results: { id: number; period_end: string; basis: string; is_revision: boolean; published_at: string; status: string; error: string | null; source_url: string | null; facts: Fact[]; flags: string[] }[];
  announcements: { category: string; summary: string | null; attachment_url: string | null; published_at: string }[];
  flags: { session_date: string; ts: string; interval: string; kind: string; note: string }[];
  provisional_close: string | null;
  quote: { quoted_at: string; last_price: string; best_bid: string | null; best_ask: string | null; spread_bps: string | null; lower_circuit: string | null; upper_circuit: string | null } | null;
};
type Ratio = { now: number | null; low: number | null; high: number | null; median: number | null; since: string | null; peer_median: number | null; peers: number };
type Valuation = { steps: Step[]; basis: string | null; period_end: string | null; eps: number | null; book: number | null; demerged_on: string | null; low_52w: number | null; high_52w: number | null; pe: Ratio; pb: Ratio };

const RANGES = { "10 days": 10, "3 months": 91, "1 year": 365, "All": 0 } as const;
type Range = keyof typeof RANGES;
const RESULT_COLUMNS = [["revenue", "Revenue"], ["profit_before_tax", "Profit before tax"], ["net_profit", "Net profit"], ["eps_basic", "EPS"]];
const KINDS: EventKind[] = ["action", "result", "filing"];
const OPTIONS = { style: "Line" as "Line" | "Candles", volume: true, pe: false, action: true, result: true, filing: true };

const IST_DAY = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" });
const istDay = (t: string) => IST_DAY.format(new Date(t));
const times = (v: number) => num(v, 1);

function RatioTile({ name, note, ratio, missing }: { name: string; note: string; ratio: Ratio; missing: string }) {
  const { now, low, high, median, peer_median: peer } = ratio;
  return <div className="card tile"><h3>{name}</h3>
    <div className="figure">{now == null ? "–" : times(now)}</div>
    <Notice>{now == null ? missing : note}</Notice>
    {now != null && low != null && high != null && high > low && <RangeBar low={low} high={high} now={now} mid={median} format={times} />}
    <dl>{median != null && <><dt>Own middle value since {day(ratio.since)}</dt><dd>{times(median)}</dd></>}
      {peer != null && <><dt>Middle of {ratio.peers} Nifty 100 peers</dt><dd>{times(peer)}</dd></>}</dl></div>;
}

export function Stock({ symbol, open }: { symbol: string; open: (s: string) => void }) {
  const [range, setRange] = useState<Range>("1 year");
  const [basis, setBasis] = useState("consolidated");
  const [saved, setOptions] = useSaved("chart", OPTIONS);
  const options = { ...OPTIONS, ...saved };
  const set = (o: Partial<typeof OPTIONS>) => setOptions({ ...options, ...o });
  const path = `instruments/${encodeURIComponent(symbol)}`;
  const names = useApi<CoverageRow[]>("coverage");
  const { data, error } = useApi<Detail>(path);
  const stock = data?.kind === "stock";
  const value = useApi<Valuation>(stock ? `${path}/valuation` : "");
  const intraday = range === "10 days" && data?.kind !== "global", span = RANGES[range];
  const start = span ? new Date(Date.now() - span * 864e5).toISOString().slice(0, 10) : "";
  const bars = useApi<Bar[]>(`${path}/bars?interval=${intraday ? "15minute" : "day"}${start ? `&start=${start}` : ""}`);
  const recent = useApi<Bar[]>(`${path}/bars?interval=day&start=${new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10)}`);
  const other = data?.results.length && !data.results.some((r) => r.basis === "consolidated") ? "standalone" : basis;
  const results = data?.results.filter((r) => r.basis === other) ?? [];
  const fact = (facts: Fact[], metric: string) => {
    const f = facts.find((x) => x.metric === metric && x.period_type === "quarter");
    return !f ? "–" : f.unit === "INR" ? crore(f.value) : num(f.value);
  };

  const all = useMemo(() => {
    if (!data) return [];
    const seen = new Set<string>();
    const out: ChartEvent[] = data.actions.map((a) => ({ date: a.ex_date, kind: "action", text: a.subject }));
    for (const r of data.results) {  // standalone and consolidated usually come out together
      const e: ChartEvent = { date: istDay(r.published_at), kind: "result", text: `Results for the quarter to ${day(r.period_end)}${r.is_revision ? " (revised)" : ""}` };
      if (!seen.has(e.date + e.text)) { seen.add(e.date + e.text); out.push(e); }
    }
    for (const a of data.announcements) out.push({ date: istDay(a.published_at), kind: "filing", text: a.category });
    return out;
  }, [data]);
  const events = useMemo(() => all.filter((e) => options[e.kind]), [all, options.action, options.result, options.filing]);

  const list = bars.data, [previous, end] = recent.data?.slice(-2) ?? [];
  const change = end && previous ? Number(end.close) - Number(previous.close) : null;
  const hasVolume = !!list?.some((b) => b.volume > 0);
  const v = value.data, price = end && Number(end.close);

  return (
    <>
      <div className="hero">
        <div><h1>{data?.name ?? symbol}</h1><p className="muted">{[symbol, data?.industry ?? (data?.kind === "index" ? "Index" : data?.kind === "global" ? "Global index" : null)].filter(Boolean).join(" · ")}</p></div>
        {end && <div className="price"><strong>{stock ? "₹" : ""}{num(end.close)}</strong>
          {change != null && <span className={change >= 0 ? "gain" : "loss"}>{change >= 0 ? "▲" : "▼"} {num(Math.abs(change))} ({num(Math.abs(change / Number(previous!.close)) * 100)}%)</span>}
          <span className="muted">{day(end.session_date)}</span></div>}
        <select aria-label="Stock or index" value={symbol} onChange={(e) => open(e.target.value)}>
          {(names.data ?? [{ symbol, kind: "" } as CoverageRow]).map((n) => <option key={n.symbol}>{n.symbol}</option>)}
        </select>
      </div>
      <Failed error={error ?? bars.error ?? (stock ? value.error : undefined)} />
      <section className="card">
        <div className="toolbar">
          <Segmented label="Period" options={Object.keys(RANGES) as Range[]} value={range} onChange={setRange} />
          <Segmented label="Chart type" options={["Line", "Candles"] as const} value={options.style} onChange={(style) => set({ style })} />
          <Check on={options.volume} disabled={!!list && !hasVolume} set={(volume) => set({ volume })}>Volume</Check>
          {stock && <><Check on={options.pe} set={(pe) => set({ pe })}>P/E</Check><span className="rule" />
            {KINDS.map((k) => <Check key={k} on={options[k]} set={(on) => set({ [k]: on })}><i className={`key ${k}`} />{EVENT_NAMES[k]}</Check>)}</>}
        </div>
        {!list ? <Notice>Loading…</Notice> : list.length < 2 ? <Notice>No prices loaded yet for this range.</Notice>
          : <><PriceChart bars={list} intraday={intraday} money={stock} show={options} events={events} steps={v?.steps ?? []} />
            <details><summary>Show as table</summary><Table id="bars" tall cols={["Time", { label: "Open", n: true }, { label: "High", n: true }, { label: "Low", n: true }, { label: "Close", n: true }, { label: "Volume", n: true }]}>
              {list.slice(-300).reverse().map((b) => <tr key={b.ts}><td>{intraday ? when(b.ts) : day(b.session_date)}</td><td className="n">{num(b.open)}</td><td className="n">{num(b.high)}</td><td className="n">{num(b.low)}</td><td className="n">{num(b.close)}</td><td className="n">{num(b.volume, 0)}</td></tr>)}
            </Table></details></>}
        {data?.provisional_close && <Notice>The close for {day(data.provisional_close)} is provisional until the official price is loaded.</Notice>}
        {data?.quote && <Notice>Quote at {when(data.quote.quoted_at)}: {num(data.quote.last_price)}
          {data.quote.spread_bps && `, bid ${num(data.quote.best_bid)}, offer ${num(data.quote.best_ask)}, spread ${num(data.quote.spread_bps)} basis points`}
          {data.quote.lower_circuit && `, price band ${num(data.quote.lower_circuit)} to ${num(data.quote.upper_circuit)}`}.</Notice>}
      </section>
      {v && <>
        <div className="tiles">
          <RatioTile name="Price to earnings (P/E)" ratio={v.pe} note={`Earnings of ₹${num(v.eps)} a share over four quarters to ${day(v.period_end)}, ${v.basis}`}
            missing={v.eps != null && v.eps <= 0 ? "Not meaningful: the last four quarters add up to a loss." : "Needs four quarters of results in a row."} />
          <RatioTile name="Price to book (P/B)" ratio={v.pb} note={`Net worth of ₹${num(v.book)} a share, ${v.basis}`}
            missing={v.book != null && v.book <= 0 ? "Not meaningful: net worth is negative." : "No usable balance sheet loaded."} />
          {v.low_52w != null && v.high_52w != null && price != null && <div className="card tile"><h3>52-week closing range</h3>
            <div className="figure">{num((price / v.high_52w - 1) * 100, 1)}%</div><Notice>from the highest close of the year</Notice>
            <RangeBar low={v.low_52w} high={v.high_52w} now={price} format={(x) => num(x)} /></div>}
        </div>
        <p className="muted small">These ratios are worked out from reported results and adjusted for splits and bonuses. Earnings include one-off gains and losses. {v.demerged_on
          ? `They also include business that left in the demerger of ${day(v.demerged_on)}, so P/E looks lower than it is.` : ""} Peers are the other Nifty 100 companies in the same industry.</p>
      </>}
      {!!data?.flags.length && <Card title="Marked prices">
        <Table id="marked" tall cols={["Bar", "Type", "Why"]}>
          {data.flags.map((f) => <tr key={f.kind + f.ts}><td>{f.interval === "day" ? day(f.session_date) : when(f.ts)}</td>
            <td>{f.kind === "demerger" ? "Demerger" : "Wrong 15-minute bar"}</td><td className="detail">{f.note}</td></tr>)}</Table>
        <Notice>Prices are kept as Kite supplied them. These bars are marked so that later calculations can skip them.</Notice>
      </Card>}
      {stock && <>
        <Card title="Quarterly results (₹ crore)" action={<Segmented label="Basis" options={["consolidated", "standalone"]} value={other} onChange={setBasis} />}>
          {results.length ? <Table id="results" tall cols={["Quarter ended", ...RESULT_COLUMNS.map(([, label]) => ({ label, n: true })), "Published", ""]}>
            {results.map((r) => <tr key={r.id}><td>{day(r.period_end)}{r.is_revision ? " (revised)" : ""}{r.flags.length ? " (marked)" : ""}</td>
              {r.status === "parsed" ? RESULT_COLUMNS.map(([k]) => <td key={k} className="n">{fact(r.facts, k)}</td>)
                : <td colSpan={RESULT_COLUMNS.length}>{r.status === "listed" ? "Waiting to load" : r.error ?? "No structured file"}</td>}
              <td>{when(r.published_at)}</td><td><Source url={r.source_url} /></td></tr>)}
          </Table> : <Notice>None loaded yet.</Notice>}
          {results.some((r) => r.flags.length) && <>
            <h3>Marked results</h3>
            <Table id="marked-results" tall cols={["Quarter ended", "Why"]}>
              {results.flatMap((r) => r.flags.map((f) => <tr key={r.id + f}><td>{day(r.period_end)}</td><td className="detail">{f}</td></tr>))}</Table>
            <Notice>These files contradict themselves. The figures are kept as filed; check the original before relying on them.</Notice>
          </>}
          <Notice>Revenue is interest earned for banks and net premium for insurers. EPS here is as reported and not adjusted for later splits or bonuses.</Notice>
        </Card>
        <div className="pair">
          <Card title="Corporate actions">
            {data.actions.length ? <Table id="actions" tall cols={["Ex-date", "Action"]}>
              {data.actions.map((a, i) => <tr key={i}><td>{day(a.ex_date)}</td><td className="detail">{a.subject}</td></tr>)}</Table> : <Notice>None loaded yet.</Notice>}
          </Card>
          <Card title="Filings">
            {data.announcements.length ? <Table id="filings" tall cols={["Published", "Category", "Summary", ""]}>
              {data.announcements.map((a, i) => <tr key={i}><td>{when(a.published_at)}</td><td>{a.category}</td><td className="detail">{a.summary}</td><td><Source url={a.attachment_url}>Open</Source></td></tr>)}</Table> : <Notice>None since collection began on 25 December 2026.</Notice>}
          </Card>
        </div>
      </>}
    </>
  );
}
