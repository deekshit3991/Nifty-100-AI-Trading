import { useState } from "react";
import { day, num, useApi } from "./api";
import { Badge, Card, Failed, Notice, Source } from "./ui";

export type CoverageRow = {
  kind: string; symbol: string; name: string; industry: string | null; first_day: string | null; last_day: string | null;
  daily: number; expected: number | null; intraday: number; quarters: number; last_quarter: string | null; results_failed: number;
  actions: number; filings: number; issues: number;
};
type Macro = { code: string; name: string; unit: string; observation_date: string | null; value: string | null; source_url: string | null; observations: number; first_date: string | null; stale: boolean };

export function Coverage({ open }: { open: (symbol: string) => void }) {
  const { data, error } = useApi<CoverageRow[]>("coverage", 30000);
  const macro = useApi<Macro[]>("macro", 60000);
  const [q, setQ] = useState("");
  const [only, setOnly] = useState(false);
  const rows = data?.filter((r) => `${r.symbol} ${r.name} ${r.industry ?? ""}`.toLowerCase().includes(q.toLowerCase())
    && (!only || r.issues > 0 || r.daily < (r.expected ?? 0) || !r.daily));
  return (
    <>
      <Failed error={error ?? macro.error} />
      <Card title="Macro series">
        <div className="scroll"><table>
          <thead><tr><th>Series</th><th className="n">Latest</th><th>Unit</th><th>Date</th><th>From</th><th className="n">Values</th><th>State</th><th /></tr></thead>
          <tbody>{macro.data?.map((m) => <tr key={m.code}><td>{m.name}</td><td className="n">{num(m.value)}</td><td>{m.unit}</td><td>{day(m.observation_date)}</td>
            <td>{day(m.first_date)}</td><td className="n">{num(m.observations, 0)}</td>
            <td><Badge tone={m.stale ? "warning" : "good"}>{!m.observations ? "Missing" : m.stale ? "Stale" : "Current"}</Badge></td><td><Source url={m.source_url} /></td></tr>)}</tbody>
        </table></div>
      </Card>
      <Card title="Stocks and indices" action={<div className="filters">
        <input type="search" placeholder="Search" aria-label="Search stocks" value={q} onChange={(e) => setQ(e.target.value)} />
        <label><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} /> Only gaps</label></div>}>
        {!rows ? <Notice>Loading…</Notice> : <div className="scroll"><table>
          <thead><tr><th>Symbol</th><th>Industry</th><th>From</th><th>To</th><th className="n">Daily bars</th><th className="n">Expected</th>
            <th className="n">15-min bars</th><th className="n">Quarters</th><th>Latest quarter</th><th className="n">Actions</th><th className="n">Filings</th><th className="n">Issues</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.kind + r.symbol}>
            <td><button className="link" onClick={() => open(r.symbol)}>{r.symbol}</button></td><td>{r.industry ?? (r.kind === "global" ? "Global index" : "Index")}</td>
            <td>{day(r.first_day)}</td><td>{day(r.last_day)}</td><td className="n">{num(r.daily, 0)}</td><td className="n">{num(r.expected, 0)}</td>
            <td className="n">{num(r.intraday, 0)}</td><td className="n">{r.kind === "stock" ? r.quarters : "–"}</td><td>{day(r.last_quarter)}</td>
            <td className="n">{r.kind === "stock" ? r.actions : "–"}</td><td className="n">{r.kind === "stock" ? r.filings : "–"}</td><td className="n">{r.issues}</td></tr>)}</tbody>
        </table>{!rows.length && <Notice>Nothing matches.</Notice>}</div>}
      </Card>
    </>
  );
}
