import { useState } from "react";
import { companyLink, day, num, many, post, trade, useApi, when } from "./api";
import { useLive } from "./pulse";
import { Badge, Card, Failed, Figs, Fold, Head, Loading, N, Notice, Source, Table, Views, type Tone } from "./ui";

type Run = { status: string; started_at: string; rows_written: number; progress: string | null; error: string | null };
type Job = { name: string; queued_for: string | null; last_success: string | null; last_run: Run | null };
type Issue = { check_name: string; severity: string; symbol: string | null; on_date: string | null; message: string; needs_action: boolean };
type StatusData = {
  kite: { configured: boolean; connected: boolean; expires_at: string | null };
  universe: { date: string; checked_at: string; added: string[] | null; removed: string[] | null; bias_note: string } | null;
  research: { last_run_date: string | null; missed_today: boolean }; jobs: Job[]; issues: Issue[];
  sources: { code: string; name: string; url: string; storage_status: string; terms_note: string }[];
};

const JOB: Record<string, string> = {
  universe: "Nifty 100 and 500 lists", companies: "Results of the wider list", filings: "New filings", corporate_actions: "Dividends, splits and bonuses", results: "Quarterly results", prices: "Prices", quotes: "Quotes during the day", derivatives: "Futures and options", macro: "Macro series",
  research_sync: "Claude's research files", quality: "Quality checks", regime: "Market mood", screen: "Company scores", notices: "Results dates and surveillance", shareholding: "Shareholding", deals: "Bulk and block deals", wide: "Scores in the Nifty 500", buys: "Buy list, followed", buys_live: "Buy list at 15:00", holdings: "Your holdings in Kite",
};
const CHECKS: Record<string, string> = {
  bad_bars: "Wrong 15-minute bars, marked", bar_shape: "Broken bars", missing_sessions: "Missing trading days", short_intraday: "Short 15-minute days", intraday_vs_daily: "15-minute and daily prices differ", results_file_failed: "Results files NSE cannot supply",
  results_contradict: "Results that contradict themselves, marked", macro_stale: "Macro series out of date", macro_starts_late: "Macro series with a late start", missing_results: "Quarters without results",
};
const STATE: Record<string, [Tone, string]> = { succeeded: ["good", "Done"], running: ["blue", "Running"], failed: ["critical", "Failed"], needs_login: ["warning", "Needs Kite login"], interrupted: ["warning", "Paused"] };
const views = (at: string) => <Views label="System views" at={at} list={[["#system", "Status"], ["#system/coverage", "Coverage"]]} />;
const IssueRows = ({ list }: { list: Issue[] }) => <>{list.map((q, i) => <tr key={i}><td>{q.symbol ?? "–"}</td><td className="detail">{q.message}</td><td>{day(q.on_date)}</td></tr>)}</>;

export const System = ({ view }: { view?: string }) => (view === "coverage" ? <Coverage /> : <Status />);

function Status() {
  const { data, error, reload } = useApi<StatusData>("status", 5000), { p, say } = useLive();
  const act = async (f: () => Promise<unknown>, words: string) => { try { await f(); say(words); } catch (e) { say((e as Error).message); } reload(); };
  if (!data) return error ? <><Head above={views("#system")} title="Status" /><div className="wrap body"><Failed error={error} /></div></> : <Loading />;
  const { kite, universe, research, issues, jobs } = data, urgent = issues.filter((q) => q.needs_action), known = issues.filter((q) => !q.needs_action), groups = [...new Set(known.map((q) => q.check_name))];
  const state = (j: Job): [Tone, string] => (j.queued_for ? ["idle", "Waiting"] : j.last_run ? STATE[j.last_run.status] ?? ["idle", j.last_run.status] : ["idle", "Not run"]), bad = jobs.filter((j) => state(j)[0] === "critical"), login = jobs.filter((j) => state(j)[1] === "Needs Kite login"), busy = jobs.filter((j) => state(j)[1] === "Running");
  const title = !kite.connected ? "Kite is logged out" : bad.length ? `${many(bad.length, "job")} failed` : urgent.length ? `${many(urgent.length, "thing")} to look at` : "Everything is in order";
  return <><Head above={views("#system")} title={title} text={!kite.connected ? kite.configured ? "No prices arrive until you log in. Everything already stored stays." : "Add KITE_API_KEY and KITE_API_SECRET to .env, then run docker compose up -d." : busy.length ? `Running now: ${busy.map((j) => JOB[j.name] ?? j.name).join(", ")}.` : "Nothing is running. Jobs start by themselves on schedule."}>
    {kite.connected || !kite.configured ? <Figs list={[["Kite", kite.connected ? "Connected" : "No keys"], ["Prices of the last minute", p?.priced_at ? when(p.priced_at) : "–"]]} /> : <a className="btn go" href="/api/v1/kite/login">Log in to Kite</a>}</Head>
    <div className="wrap body stack"><Failed error={error} />
      {login.length > 0 && kite.connected && <p className="note">{login.map((j) => JOB[j.name] ?? j.name).join(", ")} stopped for the login. Press Run to try again now, or wait for the next time on the schedule.</p>}
      {urgent.length > 0 && <Card title="Needs a look"><Table id="urgent" cols={["Company", "What", "Latest date"]}><IssueRows list={urgent} /></Table></Card>}
      <Card title="Jobs" action="All start by themselves. Run starts one now"><Table id="jobs" cols={["Job", "State", N("Rows"), "Last success", "Detail", ""]}>{jobs.map((j) => { const r = j.last_run, [t, words] = state(j); return <tr key={j.name}><td><b>{JOB[j.name] ?? j.name}</b></td><td><Badge tone={t}>{words}</Badge></td>
        <td className="n">{r ? num(r.rows_written, 0) : "–"}</td><td className="nw">{when(j.last_success)}</td><td className="detail mut">{r?.error ?? r?.progress ?? ""}{j.queued_for && r?.status === "failed" ? ` Next try ${when(j.queued_for)}.` : j.queued_for && Date.parse(j.queued_for) > Date.now() ? ` Starts ${when(j.queued_for)}.` : ""}</td>
        <td className="n"><button className="btn sm" disabled={r?.status === "running" && !j.queued_for} onClick={() => act(() => post(`jobs/${j.name}`), `${JOB[j.name] ?? j.name}: started`)}>Run</button></td></tr>; })}</Table></Card>
      <div className="even"><Card title="Lists of companies" action={universe ? `Dated ${day(universe.date)}` : undefined}>{universe ? <p className="read">The Nifty 100 was checked {when(universe.checked_at)}.{universe.added?.length ? ` Added ${universe.added.join(", ")}.` : ""}{universe.removed?.length ? ` Removed ${universe.removed.join(", ")}.` : ""}</p> : <Notice>Not loaded yet.</Notice>}
        <label className="upload">Upload the official CSV instead<input type="file" accept=".csv" onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) void act(async () => post("universe/upload", await f.text()), "The list is loaded"); }} /></label></Card>
        <Card title="Claude's research" action={`Last file ${day(research.last_run_date)}`}>{research.missed_today ? <p className="note warn">No file has come in today. The daily task runs in the cloud at 07:00 and the app fetches its file every few minutes.</p> : <p className="read">{research.last_run_date ? "The newest file is in." : "No file yet."} <a href="#market/research">Read it</a></p>}</Card></div>
      <div>{known.length > 0 && <Fold title="Known limits of the data" note={`${known.length} notes, no action needed`}>{groups.map((g) => { const list = known.filter((q) => q.check_name === g); return <details key={g} className="more"><summary>{CHECKS[g] ?? g} <span className="mut">{list.length}</span></summary><Table id="issues" tall cols={["Company", "What", "Latest date"]}><IssueRows list={list} /></Table></details>; })}</Fold>}
        <Fold title="Sources and storage rights" note={`${data.sources.length} sources`}><Table id="sources" cols={["Source", "Storage", "Note"]}>{data.sources.map((s) => <tr key={s.code}><td><Source url={s.url}>{s.name}</Source></td><td>{s.storage_status}</td><td className="detail">{s.terms_note}</td></tr>)}</Table>{universe && <Notice>{universe.bias_note}</Notice>}</Fold></div>
    </div></>;
}

type CoverageRow = {
  kind: string; symbol: string; name: string; industry: string | null; first_day: string | null; last_day: string | null; daily: number; expected: number | null; intraday: number; quarters: number; last_quarter: string | null; results_failed: number; actions: number; filings: number; issues: number;
};
type Macro = { code: string; name: string; unit: string; observation_date: string | null; value: string | null; source_url: string | null; observations: number; first_date: string | null; stale: boolean };

function Coverage() {
  const { data, error } = useApi<CoverageRow[]>("coverage", 60000), macro = useApi<Macro[]>("macro", 60000), [q, setQ] = useState(""), [only, setOnly] = useState(false);
  const gaps = (r: CoverageRow) => r.daily < (r.expected ?? 0) || !r.daily, rows = data?.filter((r) => `${r.symbol} ${r.name} ${r.industry ?? ""}`.toLowerCase().includes(q.trim().toLowerCase()) && (!only || r.issues > 0 || gaps(r)));
  return <><Head above={views("#system/coverage")} title="Prices since January 2023" text={data ? `${data.length} companies and indices, ${data.filter((r) => !gaps(r)).length} of them without a missing day. This covers the Nifty 100 and the indices.` : "Loading…"} />
    <div className="wrap body stack"><Failed error={error ?? macro.error} />
      <div><div className="filters"><input type="search" className="field" placeholder="Search a company or index" aria-label="Search" value={q} onChange={(e) => setQ(e.target.value)} /><button className="chip" aria-pressed={only} onClick={() => setOnly(!only)}>Only with gaps or notes</button>{rows && <span className="mut s">{many(rows.length, "row")}</span>}</div>
        {rows && (!rows.length ? <Notice>Nothing matches.</Notice> : <Table id="coverage" tall="page" cols={["Name", "Sector", "From", "To", N("Days"), N("Expected"), N("15-minute bars"), N("Quarters"), "Latest quarter", N("Actions"), N("Filings"), N("Notes")]}>
          {rows.map((r) => <tr key={r.kind + r.symbol}><td><a href={companyLink(r.symbol)}>{r.symbol}</a></td><td className="mut">{r.industry ? trade(r.industry) : r.kind === "global" ? "Overseas index" : "Index"}</td><td>{day(r.first_day)}</td><td>{day(r.last_day)}</td><td className="n">{num(r.daily, 0)}{r.expected != null && r.daily < r.expected && <> <Badge tone="warning">{r.expected - r.daily} missing</Badge></>}</td><td className="n">{num(r.expected, 0)}</td>
            <td className="n">{num(r.intraday, 0)}</td><td className="n">{r.kind === "stock" ? r.quarters : "–"}</td><td>{day(r.last_quarter)}</td><td className="n">{r.kind === "stock" ? r.actions : "–"}</td><td className="n">{r.kind === "stock" ? r.filings : "–"}</td><td className="n">{r.issues || "–"}</td></tr>)}</Table>)}</div>
      <Card title="Macro series"><Table id="macro" cols={["Series", N("Latest"), "Unit", "Date", "From", N("Values"), "State", ""]}>{macro.data?.map((m) => <tr key={m.code}><td>{m.name}</td><td className="n">{num(m.value)}</td><td className="mut">{m.unit}</td><td>{day(m.observation_date)}</td><td>{day(m.first_date)}</td><td className="n">{num(m.observations, 0)}</td>
        <td><Badge tone={m.stale ? "warning" : "good"}>{!m.observations ? "Missing" : m.stale ? "Late" : "Current"}</Badge></td><td><Source url={m.source_url} /></td></tr>)}</Table></Card></div></>;
}
