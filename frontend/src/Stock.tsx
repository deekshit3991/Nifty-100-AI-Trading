import { useState } from "react";
import { crore, day, num, useApi, when } from "./api";
import { PriceChart, type Bar } from "./Chart";
import type { CoverageRow } from "./Coverage";
import { Card, Failed, Notice, Source } from "./ui";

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
const RANGES = { "10 days": 10, "3 months": 91, "1 year": 365, "All": 0 } as const;
const RESULT_COLUMNS = [["revenue", "Revenue"], ["profit_before_tax", "Profit before tax"], ["net_profit", "Net profit"], ["eps_basic", "EPS"]];

export function Stock({ symbol, open }: { symbol: string; open: (s: string) => void }) {
  const [range, setRange] = useState<keyof typeof RANGES>("1 year");
  const [basis, setBasis] = useState("consolidated");
  const path = `instruments/${encodeURIComponent(symbol)}`;
  const names = useApi<CoverageRow[]>("coverage");
  const { data, error } = useApi<Detail>(path);
  const intraday = range === "10 days" && data?.kind !== "global", span = RANGES[range];
  const start = span ? new Date(Date.now() - span * 864e5).toISOString().slice(0, 10) : "";
  const bars = useApi<Bar[]>(`${path}/bars?interval=${intraday ? "15minute" : "day"}${start ? `&start=${start}` : ""}`);
  const other = data?.results.length && !data.results.some((r) => r.basis === "consolidated") ? "standalone" : basis;
  const results = data?.results.filter((r) => r.basis === other) ?? [];
  const value = (facts: Fact[], metric: string) => {
    const f = facts.find((x) => x.metric === metric && x.period_type === "quarter");
    return !f ? "–" : f.unit === "INR" ? crore(f.value) : num(f.value);
  };
  return (
    <>
      <div className="filters">
        <select aria-label="Stock or index" value={symbol} onChange={(e) => open(e.target.value)}>
          {(names.data ?? [{ symbol, kind: "" } as CoverageRow]).map((n) => <option key={n.symbol}>{n.symbol}</option>)}
        </select>
        {Object.keys(RANGES).map((r) => <button key={r} aria-pressed={r === range} onClick={() => setRange(r as keyof typeof RANGES)}>{r}</button>)}
      </div>
      <Failed error={error ?? bars.error} />
      <Card title={data ? `${data.name}${data.industry ? ` · ${data.industry}` : ""}` : symbol}>
        {!bars.data ? <Notice>Loading…</Notice> : bars.data.length < 2 ? <Notice>No prices loaded yet for this range.</Notice>
          : <><PriceChart bars={bars.data} intraday={intraday} />
            <details><summary>Show as table</summary><div className="scroll tall"><table>
              <thead><tr><th>Time</th><th className="n">Open</th><th className="n">High</th><th className="n">Low</th><th className="n">Close</th><th className="n">Volume</th></tr></thead>
              <tbody>{bars.data.slice(-300).reverse().map((b) => <tr key={b.ts}><td>{intraday ? when(b.ts) : day(b.session_date)}</td><td className="n">{num(b.open)}</td><td className="n">{num(b.high)}</td><td className="n">{num(b.low)}</td><td className="n">{num(b.close)}</td><td className="n">{num(b.volume, 0)}</td></tr>)}</tbody>
            </table></div></details></>}
        {data?.provisional_close && <Notice>The close for {day(data.provisional_close)} is provisional until the official price is loaded.</Notice>}
        {data?.quote && <Notice>Quote at {when(data.quote.quoted_at)}: {num(data.quote.last_price)}
          {data.quote.spread_bps && `, bid ${num(data.quote.best_bid)}, offer ${num(data.quote.best_ask)}, spread ${num(data.quote.spread_bps)} basis points`}
          {data.quote.lower_circuit && `, price band ${num(data.quote.lower_circuit)} to ${num(data.quote.upper_circuit)}`}.</Notice>}
      </Card>
      {!!data?.flags.length && <Card title="Marked prices">
        <div className="scroll tall"><table><thead><tr><th>Bar</th><th>Type</th><th>Why</th></tr></thead>
          <tbody>{data.flags.map((f) => <tr key={f.kind + f.ts}><td>{f.interval === "day" ? day(f.session_date) : when(f.ts)}</td>
            <td>{f.kind === "demerger" ? "Demerger" : "Wrong 15-minute bar"}</td><td className="detail">{f.note}</td></tr>)}</tbody></table></div>
        <Notice>Prices are kept as Kite supplied them. These bars are marked so that later calculations can skip them.</Notice>
      </Card>}
      {data?.kind === "stock" && <>
        <Card title="Quarterly results (₹ crore)" action={<select aria-label="Basis" value={other} onChange={(e) => setBasis(e.target.value)}><option>consolidated</option><option>standalone</option></select>}>
          {results.length ? <div className="scroll tall"><table>
            <thead><tr><th>Quarter ended</th>{RESULT_COLUMNS.map(([k, l]) => <th key={k} className="n">{l}</th>)}<th>Published</th><th /></tr></thead>
            <tbody>{results.map((r) => <tr key={r.id}><td>{day(r.period_end)}{r.is_revision ? " (revised)" : ""}{r.flags.length ? " (marked)" : ""}</td>
              {r.status === "parsed" ? RESULT_COLUMNS.map(([k]) => <td key={k} className="n">{value(r.facts, k)}</td>)
                : <td colSpan={RESULT_COLUMNS.length}>{r.status === "listed" ? "Waiting to load" : r.error ?? "No structured file"}</td>}
              <td>{when(r.published_at)}</td><td><Source url={r.source_url} /></td></tr>)}</tbody>
          </table></div> : <Notice>None loaded yet.</Notice>}
          {results.some((r) => r.flags.length) && <>
            <h3>Marked results</h3>
            <div className="scroll tall"><table><thead><tr><th>Quarter ended</th><th>Why</th></tr></thead>
              <tbody>{results.flatMap((r) => r.flags.map((f) => <tr key={r.id + f}><td>{day(r.period_end)}</td><td className="detail">{f}</td></tr>))}</tbody></table></div>
            <Notice>These files contradict themselves. The figures are kept as filed; check the original before relying on them.</Notice>
          </>}
          <Notice>Revenue is interest earned for banks and net premium for insurers. EPS is as reported and not adjusted for later splits or bonuses.</Notice>
        </Card>
        <Card title="Corporate actions">
          {data.actions.length ? <div className="scroll tall"><table><thead><tr><th>Ex-date</th><th>Action</th></tr></thead>
            <tbody>{data.actions.map((a, i) => <tr key={i}><td>{day(a.ex_date)}</td><td>{a.subject}</td></tr>)}</tbody></table></div> : <Notice>None loaded yet.</Notice>}
        </Card>
        <Card title="Filings">
          {data.announcements.length ? <div className="scroll tall"><table><thead><tr><th>Published</th><th>Category</th><th>Summary</th><th /></tr></thead>
            <tbody>{data.announcements.map((a, i) => <tr key={i}><td>{when(a.published_at)}</td><td>{a.category}</td><td className="detail">{a.summary}</td><td><Source url={a.attachment_url}>Open</Source></td></tr>)}</tbody></table></div> : <Notice>None since collection began.</Notice>}
        </Card>
      </>}
    </>
  );
}
