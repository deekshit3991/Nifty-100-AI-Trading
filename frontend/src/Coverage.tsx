import { useState } from "react";
import { day, num, useApi } from "./api";
import { Badge, Card, Check, Failed, Notice, Source, Table } from "./ui";

export type CoverageRow = {
  kind: string; symbol: string; name: string; industry: string | null; first_day: string | null; last_day: string | null;
  daily: number; expected: number | null; intraday: number; quarters: number; last_quarter: string | null; results_failed: number;
  actions: number; filings: number; issues: number;
};
type Macro = { code: string; name: string; unit: string; observation_date: string | null; value: string | null; source_url: string | null; observations: number; first_date: string | null; stale: boolean };
const n = (label: string) => ({ label, n: true });

export function Coverage({ open }: { open: (symbol: string) => void }) {
  const { data, error } = useApi<CoverageRow[]>("coverage", 30000);
  const macro = useApi<Macro[]>("macro", 60000);
  const [q, setQ] = useState("");
  const [only, setOnly] = useState(false);
  const rows = data?.filter((r) => `${r.symbol} ${r.name} ${r.industry ?? ""}`.toLowerCase().includes(q.toLowerCase())
    && (!only || r.issues > 0 || r.daily < (r.expected ?? 0) || !r.daily));
  return (
    <>
      <div className="hero"><div><h1>Coverage</h1><p className="muted">What is loaded, and how far back. Drag a column edge to resize it; double-click to reset.</p></div></div>
      <Failed error={error ?? macro.error} />
      <Card title={`Stocks and indices${rows ? ` (${rows.length})` : ""}`} action={<div className="filters">
        <input type="search" placeholder="Search" aria-label="Search stocks" value={q} onChange={(e) => setQ(e.target.value)} />
        <Check on={only} set={setOnly}>Only gaps</Check></div>}>
        {!rows ? <Notice>Loading…</Notice> : rows.length === 0 ? <Notice>Nothing matches.</Notice>
          : <Table id="coverage" tall="page" cols={["Symbol", "Industry", "From", "To", n("Daily bars"), n("Expected"), n("15-min bars"), n("Quarters"), "Latest quarter", n("Actions"), n("Filings"), n("Issues")]}>
            {rows.map((r) => <tr key={r.kind + r.symbol}>
              <td><button className="link" onClick={() => open(r.symbol)}>{r.symbol}</button></td><td>{r.industry ?? (r.kind === "global" ? "Global index" : "Index")}</td>
              <td>{day(r.first_day)}</td><td>{day(r.last_day)}</td><td className="n">{num(r.daily, 0)}</td><td className="n">{num(r.expected, 0)}</td>
              <td className="n">{num(r.intraday, 0)}</td><td className="n">{r.kind === "stock" ? r.quarters : "–"}</td><td>{day(r.last_quarter)}</td>
              <td className="n">{r.kind === "stock" ? r.actions : "–"}</td><td className="n">{r.kind === "stock" ? r.filings : "–"}</td><td className="n">{r.issues}</td></tr>)}</Table>}
      </Card>
      <Card title="Macro series">
        <Table id="macro" tall cols={["Series", n("Latest"), "Unit", "Date", "From", n("Values"), "State", ""]}>
          {macro.data?.map((m) => <tr key={m.code}><td>{m.name}</td><td className="n">{num(m.value)}</td><td>{m.unit}</td><td>{day(m.observation_date)}</td>
            <td>{day(m.first_date)}</td><td className="n">{num(m.observations, 0)}</td>
            <td><Badge tone={m.stale ? "warning" : "good"}>{!m.observations ? "Missing" : m.stale ? "Stale" : "Current"}</Badge></td><td><Source url={m.source_url} /></td></tr>)}</Table>
      </Card>
    </>
  );
}
