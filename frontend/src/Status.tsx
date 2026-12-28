import { useState } from "react";
import { day, num, post, useApi, when } from "./api";
import { Badge, Card, Failed, Fold, Notice, Source, Table, type Tone } from "./ui";

type Run = { status: string; started_at: string; rows_written: number; progress: string | null; error: string | null };
type Job = { name: string; queued_for: string | null; last_success: string | null; last_run: Run | null };
type Issue = { check_name: string; severity: string; symbol: string | null; on_date: string | null; message: string; needs_action: boolean };
type StatusData = {
  kite: { configured: boolean; connected: boolean; expires_at: string | null };
  universe: { date: string; checked_at: string; added: string[] | null; removed: string[] | null; bias_note: string } | null;
  research: { last_run_date: string | null; missed_today: boolean };
  jobs: Job[];
  issues: Issue[];
  sources: { code: string; name: string; url: string; storage_status: string; terms_note: string }[];
};

const LABELS: Record<string, string> = {
  universe: "Nifty 100 list", filings: "New filings", corporate_actions: "Corporate actions",
  results: "Quarterly results", prices: "Prices", quotes: "Quote snapshots", derivatives: "Derivatives (futures and options)", macro: "Macro series", research_sync: "Claude research files", quality: "Quality checks", regime: "Market score", screen: "Stock screen", strategy: "Strategy check and backtest", paper: "Paper tracking", study: "Study of measures (once)", notices: "Results dates and surveillance", shareholding: "Shareholding",
};
const CHECKS: Record<string, string> = {
  bad_bars: "Wrong 15-minute bars, marked", bar_shape: "Broken bars", missing_sessions: "Missing trading days", short_intraday: "Short 15-minute days",
  intraday_vs_daily: "15-minute and daily prices differ", results_file_failed: "Results files NSE cannot supply", results_contradict: "Results that contradict themselves, marked",
  macro_stale: "Macro series out of date", macro_starts_late: "Macro series with a late start", missing_results: "Quarters without results",
};
const STATE: Record<string, [Tone, string]> = {
  succeeded: ["good", "Done"], running: ["idle", "Running"], failed: ["critical", "Failed"],
  needs_login: ["warning", "Needs Kite login"], interrupted: ["warning", "Paused"],
};

const IssueRows = ({ list }: { list: Issue[] }) => <>{list.map((q, i) => <tr key={i}><td>{q.symbol ?? "–"}</td><td className="detail">{q.message}</td><td>{day(q.on_date)}</td></tr>)}</>;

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
  const { kite, universe, research, issues } = data;
  const urgent = issues.filter((q) => q.needs_action), known = issues.filter((q) => !q.needs_action);
  const groups = [...new Set(known.map((q) => q.check_name))];
  return (
    <>
      <div className="hero"><div><h1>Status</h1><p className="muted">Connections, jobs and data health</p></div></div>
      <Failed error={error ?? problem} />
      {returned === "failed" && !kite.connected && <Failed error="Kite login did not complete. Try again." />}
      <div className="tiles">
        <div className="card tile"><h3>Kite</h3>
          {kite.connected ? <Badge tone="good">Connected</Badge> : <Badge tone="warning">{kite.configured ? "Login needed" : "Keys not set"}</Badge>}
          {kite.connected ? <Notice>Until {when(kite.expires_at)}</Notice> : kite.configured
            ? <p><a className="button primary" href="/api/v1/kite/login">Log in to Kite</a></p>
            : <Notice>Add KITE_API_KEY and KITE_API_SECRET to .env, then run docker compose up -d.</Notice>}
        </div>
        <div className="card tile"><h3>Nifty 100 list</h3>
          {universe ? <><Badge tone="good">Dated {day(universe.date)}</Badge><Notice>Checked {when(universe.checked_at)}.
            {universe.added?.length ? ` Added ${universe.added.join(", ")}.` : ""}{universe.removed?.length ? ` Removed ${universe.removed.join(", ")}.` : ""}</Notice></>
            : <Badge tone="warning">Not loaded</Badge>}
          <label className="upload">Upload the official CSV instead
            <input type="file" accept=".csv" onChange={(e) => {
              const f = e.target.files?.[0]; e.target.value = "";
              if (f) act(async () => post("universe/upload", await f.text()));
            }} /></label>
        </div>
        <div className="card tile"><h3>Claude research</h3>
          {research.missed_today ? <Badge tone="warning">No file yet today</Badge>
            : <Badge tone={research.last_run_date ? "good" : "idle"}>{research.last_run_date ? "Received" : "No file yet"}</Badge>}
          <Notice>Last run {day(research.last_run_date)}</Notice>
        </div>
        <div className="card tile"><h3>Data health</h3>
          {urgent.length ? <Badge tone="warning">{urgent.length} to look at</Badge> : <Badge tone="good">Nothing needs action</Badge>}
          <Notice>{known.length} known limits of the sources, listed below</Notice>
        </div>
      </div>
      {urgent.length > 0 && <Card title="Needs a look"><Table id="urgent" cols={["Stock", "Issue", "Latest date"]}><IssueRows list={urgent} /></Table></Card>}
      <Card title="Jobs">
        <Table id="jobs" cols={["Job", "State", { label: "Rows", n: true }, "Last success", "Detail", ""]}>
          {data.jobs.map((j) => {
            const r = j.last_run;
            const [tone, text] = j.queued_for ? ["idle", "Waiting"] as [Tone, string] : r ? STATE[r.status] ?? ["idle", r.status] as [Tone, string] : ["idle", "Not run"] as [Tone, string];
            return <tr key={j.name}>
              <td>{LABELS[j.name] ?? j.name}</td><td><Badge tone={tone}>{text}</Badge></td>
              <td className="n">{r ? num(r.rows_written, 0) : "–"}</td><td>{when(j.last_success)}</td>
              <td className="detail">{r?.error ?? r?.progress ?? ""}{j.queued_for && r?.status === "failed" ? ` Next try ${when(j.queued_for)}.` : ""}</td>
              <td><button disabled={r?.status === "running" && !j.queued_for} onClick={() => act(() => post(`jobs/${j.name}`))}>Run</button></td>
            </tr>;
          })}
        </Table>
      </Card>
      {known.length > 0 && <Fold title="Known data limits" note={`${known.length} notes, no action needed`}>
        {groups.map((g) => { const list = known.filter((q) => q.check_name === g);
          return <details key={g} className="group"><summary>{CHECKS[g] ?? g} <span className="muted">({list.length})</span></summary>
            <Table id="issues" tall cols={["Stock", "Issue", "Latest date"]}><IssueRows list={list} /></Table></details>; })}
      </Fold>}
      <Fold title="Sources and storage rights" note={`${data.sources.length} sources`}>
        <Table id="sources" cols={["Source", "Storage", "Note"]}>
          {data.sources.map((s) => <tr key={s.code}><td><Source url={s.url}>{s.name}</Source></td><td>{s.storage_status}</td><td className="detail">{s.terms_note}</td></tr>)}</Table>
        {universe && <Notice>{universe.bias_note}</Notice>}
      </Fold>
    </>
  );
}
