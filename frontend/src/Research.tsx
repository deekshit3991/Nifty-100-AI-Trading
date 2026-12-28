import { useState } from "react";
import { day, num, post, useApi, when } from "./api";
import { Badge, Card, Failed, Fold, Notice, Source, type Tone } from "./ui";

type Item = { id: number; kind: "macro" | "filing" | "proposal"; source_url: string; needs_review: boolean; review_status: string; symbol: string | null; payload: any };
type Outlook = "tailwind" | "headwind" | "mixed" | "unclear";
type Watch = { theme: string; why_it_matters: string; what_to_watch: string; outlook: Outlook; symbols: string[] };
type Data = { dates: string[]; items: Item[]; run: null | { run_date: string; imported_at: string; model: string | null; macro_summary: string; executive_summary: string | null; watch: Watch[]; gaps: string[]; rejected_items: { item: string; reason: string }[] } };

const LEVELS = ["high", "medium", "low"] as const;
const IMPACT: Record<string, [string, string]> = {
  positive: ["▲", "gain"], tailwind: ["▲", "gain"], negative: ["▼", "loss"], headwind: ["▼", "loss"],
  neutral: ["•", ""], mixed: ["◆", ""], unclear: ["?", ""],
};
const Impact = ({ value }: { value: string }) => <span className={`chip ${IMPACT[value]?.[1] ?? ""}`}><i aria-hidden="true">{IMPACT[value]?.[0]}</i>{value}</span>;
const Ticker = ({ s }: { s: string }) => <a className="chip" href={`#stock/${encodeURIComponent(s)}`}>{s}</a>;

export function Research() {
  const [picked, setPicked] = useState("");
  const { data, error, reload } = useApi<Data>(`research${picked ? `?day=${picked}` : ""}`, 30000);
  const [problem, setProblem] = useState<string>();
  const decide = async (id: number, decision: "approved" | "rejected") => {
    setProblem(undefined);
    try { await post(`research/items/${id}/review`, { decision }); } catch (e) { setProblem((e as Error).message); }
    reload();
  };
  if (!data) return error ? <Failed error={error} /> : <Notice>Loading…</Notice>;
  if (!data.run) return <Card title="Claude research"><Notice>No research file has arrived. See claude/README.md to set up the daily task.</Notice></Card>;
  const { run } = data;
  const of = (k: Item["kind"]) => data.items.filter((i) => i.kind === k);
  const filings = of("filing"), topics = [...new Set(of("macro").map((i) => i.payload.topic as string))];
  const asks = (i: Item) => i.kind !== "macro" && i.needs_review && i.review_status === "pending";
  const waiting = data.items.filter(asks).length;
  // Files written before the summary section existed: lead with what they do have.
  const notable = filings.filter((i) => i.payload.materiality === "high");
  const review = (i: Item) => i.review_status === "auto" || (i.review_status === "pending" && !asks(i)) ? null : i.review_status !== "pending"
    ? <Badge tone={(i.review_status === "approved" ? "good" : "idle") as Tone}>{i.review_status}</Badge>
    : <span className="filters"><button onClick={() => decide(i.id, "approved")}>Approve</button><button onClick={() => decide(i.id, "rejected")}>Reject</button></span>;
  return (
    <>
      <div className="hero"><div><h1>Research</h1><p className="muted">Written by Claude{run.model ? ` (${run.model})` : ""}, not a source of record. Imported {when(run.imported_at)}.</p></div>
        <select aria-label="Research date" value={run.run_date} onChange={(e) => setPicked(e.target.value)}>
          {data.dates.map((d) => <option key={d} value={d}>{day(d)}</option>)}</select></div>
      <Failed error={error ?? problem} />
      {waiting > 0 && <p className="alert soft">{waiting} {waiting === 1 ? "item needs" : "items need"} your approval below.</p>}

      <section className="card lead"><h2>Executive summary</h2><p>{run.executive_summary ?? run.macro_summary}</p></section>

      <h2 className="section">What to look out for</h2>
      {run.watch.length ? <div className="themes">{run.watch.map((w, i) => <section className="card" key={i}>
        <header><h3>{w.theme}</h3><Impact value={w.outlook} /></header>
        <p>{w.why_it_matters}</p><p><strong>Watch for:</strong> {w.what_to_watch}</p>
        {w.symbols.length > 0 && <div className="filters">{w.symbols.map((s) => <Ticker key={s} s={s} />)}</div>}</section>)}</div>
        : <>{notable.length > 0 && <div className="themes">{notable.map((i) => <section className="card" key={i.id}>
          <header><h3>{i.symbol}: {i.payload.category}</h3><Impact value={i.payload.impact} /></header><p>{i.payload.interpretation}</p></section>)}</div>}
          <Notice>{notable.length ? "This file has no themes, so these are its most important company events." : "This file has no themes and no high-importance events."} Themes appear once the Claude task uses prompt version 6.</Notice></>}

      <h2 className="section">The detail</h2>
      <Card title="Economy and markets">{run.executive_summary && <p>{run.macro_summary}</p>}
        <div className="topics">{topics.map((t) => <section key={t}><h3>{t}</h3>
          {of("macro").filter((i) => i.payload.topic === t).map((i) => <article key={i.id}>
            <p>{i.payload.observation}{i.payload.value != null && <> <strong>{Number.isFinite(Number(i.payload.value)) ? num(i.payload.value) : i.payload.value} {i.payload.unit}</strong></>} <span className="muted">{day(i.payload.observation_date)}</span> <Source url={i.source_url} /></p>
            <p className="muted">{i.payload.interpretation}</p></article>)}</section>)}</div>
      </Card>
      {of("proposal").length > 0 && <Card title="Macro values found by Claude">
        <Notice>Values with at least 40% confidence are saved automatically. For the others, check the source, then approve or reject.</Notice>
        {of("proposal").map((i) => <article key={i.id}><strong>{i.payload.series_code}: {num(i.payload.value)}</strong> <span className="muted">for {day(i.payload.observation_date)}</span>{" "}
          {i.review_status === "auto" && <Badge tone="good">Saved automatically</Badge>}
          <p>“{i.payload.quote}”{i.payload.confidence != null ? ` Confidence ${num(i.payload.confidence * 100, 0)}%.` : ""} <Source url={i.source_url} /></p>{review(i)}</article>)}
      </Card>}

      <h2 className="section">Company events ({filings.length})</h2>
      {!filings.length && <Notice>No filings were assessed.</Notice>}
      {LEVELS.map((level) => {
        const list = filings.filter((i) => i.payload.materiality === level);
        return list.length > 0 && <Card key={level} title={`${level[0].toUpperCase()}${level.slice(1)} importance (${list.length})`}>
          {list.map((i) => <details className="event-row" key={i.id} open={asks(i)}>
            <summary><strong>{i.symbol}</strong><span className="grow">{i.payload.category}: <span className="muted">{i.payload.interpretation}</span></span>
              {asks(i) ? <Badge tone="warning">Needs approval</Badge> : i.payload.needs_review && <Badge tone="idle">Worth a closer look</Badge>}<Impact value={i.payload.impact} /></summary>
            <ul>{i.payload.reported_facts.map((f: string, n: number) => <li key={n}>{f}</li>)}</ul>
            <p className="muted">Claude's reading: {i.payload.interpretation}</p>
            <p className="muted">{when(i.payload.published_at)} · confidence {num(i.payload.confidence * 100, 0)}% · <Source url={i.source_url} /> · <a href={`#stock/${encodeURIComponent(i.symbol ?? "")}`}>Open {i.symbol}</a></p>
            {review(i)}</details>)}</Card>;
      })}
      {(run.gaps?.length > 0 || run.rejected_items?.length > 0) && <Fold title="Gaps and dropped items" note={`${(run.gaps?.length ?? 0) + (run.rejected_items?.length ?? 0)} notes`}>
        <ul>{run.gaps?.map((g, i) => <li key={i}>{g}</li>)}{run.rejected_items?.map((r, i) => <li key={`r${i}`}>Dropped {r.item}: {r.reason}</li>)}</ul></Fold>}
    </>
  );
}
