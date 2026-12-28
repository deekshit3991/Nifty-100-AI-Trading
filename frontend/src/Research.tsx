import { useState } from "react";
import { day, num, post, useApi, when } from "./api";
import { Badge, Card, Failed, Notice, Source } from "./ui";

type Item = { id: number; kind: "macro" | "filing" | "proposal"; source_url: string; needs_review: boolean; review_status: string; symbol: string | null; payload: any };
type Data = { dates: string[]; items: Item[]; run: null | { run_date: string; imported_at: string; model: string | null; macro_summary: string; gaps: string[]; rejected_items: { item: string; reason: string }[] } };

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
  const Review = ({ i }: { i: Item }) => i.review_status === "auto" ? null : i.review_status !== "pending"
    ? <Badge tone={i.review_status === "approved" ? "good" : "idle"}>{i.review_status}</Badge>
    : <span className="filters"><button onClick={() => decide(i.id, "approved")}>Approve</button><button onClick={() => decide(i.id, "rejected")}>Reject</button></span>;
  return (
    <>
      <Failed error={error ?? problem} />
      <div className="filters"><select aria-label="Research date" value={run.run_date} onChange={(e) => setPicked(e.target.value)}>
        {data.dates.map((d) => <option key={d} value={d}>{day(d)}</option>)}</select>
        <span className="muted">Imported {when(run.imported_at)}. Written by Claude{run.model ? ` (${run.model})` : ""}; not a source of record.</span></div>
      <Card title="Macro brief"><p>{run.macro_summary}</p>
        {of("macro").map((i) => <article key={i.id}><strong>{i.payload.topic}</strong> <span className="muted">{day(i.payload.observation_date)}</span>
          <p>{i.payload.observation}{i.payload.value != null ? ` (${num(i.payload.value)} ${i.payload.unit ?? ""})` : ""}</p>
          <p className="muted">Claude's reading: {i.payload.interpretation} <Source url={i.source_url} /></p></article>)}
      </Card>
      {of("proposal").length > 0 && <Card title="Macro values found by Claude">
        <Notice>Values with at least 40% confidence are saved automatically. For the others, check the source, then approve or reject.</Notice>
        {of("proposal").map((i) => <article key={i.id}><strong>{i.payload.series_code}: {num(i.payload.value)}</strong> <span className="muted">for {day(i.payload.observation_date)}</span>{" "}
          {i.review_status === "auto" && <Badge tone="good">Saved automatically</Badge>}
          <p>“{i.payload.quote}”{i.payload.confidence != null ? ` Confidence ${num(i.payload.confidence * 100, 0)}%.` : ""} <Source url={i.source_url} /></p><Review i={i} /></article>)}
      </Card>}
      <Card title={`Filings (${of("filing").length})`}>
        {!of("filing").length && <Notice>No filings were assessed.</Notice>}
        {of("filing").map((i) => <article key={i.id}>
          <strong>{i.symbol} · {i.payload.category}</strong> <span className="muted">{when(i.payload.published_at)}</span>{" "}
          {i.needs_review && i.review_status === "pending" && <Badge tone="warning">Needs review</Badge>}
          {!i.needs_review && i.payload.needs_review && <Badge tone="idle">Claude suggests a closer look</Badge>}
          <ul>{i.payload.reported_facts.map((f: string, n: number) => <li key={n}>{f}</li>)}</ul>
          <p className="muted">Claude's reading: {i.payload.interpretation} Impact {i.payload.impact}, materiality {i.payload.materiality}, confidence {num(i.payload.confidence * 100, 0)}%. <Source url={i.source_url} /></p>
          <Review i={i} /></article>)}
      </Card>
      {(run.gaps?.length > 0 || run.rejected_items?.length > 0) && <Card title="Gaps and dropped items">
        <ul>{run.gaps?.map((g, i) => <li key={i}>{g}</li>)}{run.rejected_items?.map((r, i) => <li key={`r${i}`}>Dropped {r.item}: {r.reason}</li>)}</ul></Card>}
    </>
  );
}
