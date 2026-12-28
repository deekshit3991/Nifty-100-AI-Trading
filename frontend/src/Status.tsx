import { useState } from "react";
import { day, num, post, useApi, when } from "./api";
import { Badge, Card, Failed, Notice, Source, type Tone } from "./ui";

type Run = { status: string; started_at: string; rows_written: number; progress: string | null; error: string | null };
type Job = { name: string; queued_for: string | null; last_success: string | null; last_run: Run | null };
type StatusData = {
  kite: { configured: boolean; connected: boolean; expires_at: string | null };
  universe: { date: string; checked_at: string; added: string[] | null; removed: string[] | null; bias_note: string } | null;
  research: { last_run_date: string | null; missed_today: boolean };
  jobs: Job[];
  issues: { check_name: string; severity: string; symbol: string | null; on_date: string | null; message: string }[];
  sources: { code: string; name: string; url: string; storage_status: string; terms_note: string }[];
};

const LABELS: Record<string, string> = {
  universe: "Nifty 100 list", filings: "New filings", corporate_actions: "Corporate actions",
  results: "Quarterly results", prices: "Prices", quotes: "Quote snapshots", macro: "Macro series", research_sync: "Claude research files", quality: "Quality checks",
};
const LEVEL: Record<string, Tone> = { error: "critical", warning: "warning" };
const STATE: Record<string, [Tone, string]> = {
  succeeded: ["good", "Done"], running: ["idle", "Running"], failed: ["critical", "Failed"],
  needs_login: ["warning", "Needs Kite login"], interrupted: ["warning", "Paused"],
};

export function Status() {
  const { data, error, reload } = useApi<StatusData>("status", 5000);
  const [problem, setProblem] = useState<string>();
  const returned = new URLSearchParams(location.search).get("kite");
  const act = async (f: () => Promise<unknown>) => {
    setProblem(undefined);
    try { await f(); } catch (e) { setProblem((e as Error).message); }
    reload();
  };
  if (!data) return error ? <Failed error={error} /> : <Notice>Loading…</Notice>;
  const { kite, universe, research } = data;
  return (
    <>
      <Failed error={error ?? problem} />
      {returned === "failed" && !kite.connected && <Failed error="Kite login did not complete. Try again." />}
      <div className="tiles">
        <div className="card"><h2>Kite</h2>
          {kite.connected ? <Badge tone="good">Connected until {when(kite.expires_at)}</Badge>
            : <Badge tone="warning">{kite.configured ? "Login needed" : "Keys not set"}</Badge>}
          {!kite.connected && (kite.configured
            ? <p><a className="button" href="/api/v1/kite/login">Log in to Kite</a></p>
            : <Notice>Add KITE_API_KEY and KITE_API_SECRET to .env, then run docker compose up -d.</Notice>)}
        </div>
        <div className="card"><h2>Nifty 100 list</h2>
          {universe ? <><Badge tone="good">Dated {day(universe.date)}</Badge><Notice>Checked {when(universe.checked_at)}.
            {universe.added?.length ? ` Added ${universe.added.join(", ")}.` : ""}{universe.removed?.length ? ` Removed ${universe.removed.join(", ")}.` : ""}</Notice></>
            : <Badge tone="warning">Not loaded</Badge>}
          <label className="upload">Upload the official CSV instead
            <input type="file" accept=".csv" onChange={(e) => {
              const f = e.target.files?.[0]; e.target.value = "";
              if (f) act(async () => post("universe/upload", await f.text()));
            }} /></label>
        </div>
        <div className="card"><h2>Claude research</h2>
          {research.missed_today ? <Badge tone="warning">No file yet today</Badge>
            : <Badge tone={research.last_run_date ? "good" : "idle"}>{research.last_run_date ? "Received" : "No file yet"}</Badge>}
          <Notice>Last run {day(research.last_run_date)}.</Notice>
        </div>
      </div>
      <Card title="Jobs">
        <div className="scroll"><table>
          <thead><tr><th>Job</th><th>State</th><th className="n">Rows</th><th>Last success</th><th>Detail</th><th /></tr></thead>
          <tbody>{data.jobs.map((j) => {
            const r = j.last_run;
            const [tone, text] = j.queued_for ? ["idle", "Waiting"] as [Tone, string] : r ? STATE[r.status] ?? ["idle", r.status] as [Tone, string] : ["idle", "Not run"] as [Tone, string];
            return <tr key={j.name}>
              <td>{LABELS[j.name] ?? j.name}</td><td><Badge tone={tone}>{text}</Badge></td>
              <td className="n">{r ? num(r.rows_written, 0) : "–"}</td><td>{when(j.last_success)}</td>
              <td className="detail">{r?.error ?? r?.progress ?? ""}{j.queued_for && r?.status === "failed" ? ` Next try ${when(j.queued_for)}.` : ""}</td>
              <td><button disabled={r?.status === "running" && !j.queued_for} onClick={() => act(() => post(`jobs/${j.name}`))}>Run</button></td>
            </tr>;
          })}</tbody>
        </table></div>
      </Card>
      <Card title={`Data issues (${data.issues.length}${data.issues.length === 300 ? "+" : ""})`}>
        {data.issues.length ? <div className="scroll tall"><table>
          <thead><tr><th>Level</th><th>Stock</th><th>Issue</th><th>Latest date</th></tr></thead>
          <tbody>{data.issues.map((q, i) => <tr key={i}>
            <td><Badge tone={LEVEL[q.severity] ?? "idle"}>{q.severity}</Badge></td>
            <td>{q.symbol ?? "–"}</td><td className="detail">{q.message}</td><td>{day(q.on_date)}</td></tr>)}</tbody>
        </table></div> : <Notice>None found in the last quality check.</Notice>}
      </Card>
      <Card title="Sources and storage rights">
        <div className="scroll"><table><thead><tr><th>Source</th><th>Storage</th><th>Note</th></tr></thead>
          <tbody>{data.sources.map((s) => <tr key={s.code}><td><Source url={s.url}>{s.name}</Source></td><td>{s.storage_status}</td><td className="detail">{s.terms_note}</td></tr>)}</tbody></table></div>
        {universe && <Notice>{universe.bias_note}</Notice>}
      </Card>
    </>
  );
}
