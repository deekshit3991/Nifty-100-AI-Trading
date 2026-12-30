import { useState } from "react";
import { companyLink, day, num, post, useApi, when } from "./api";
import { Badge, Card, Failed, Fold, Head, Loading, Notice, Source, type Tone } from "./ui";

type Item = { id: number; kind: "macro" | "filing" | "proposal"; source_url: string; needs_review: boolean; review_status: string; symbol: string | null; payload: any };
type Outlook = "tailwind" | "headwind" | "mixed" | "unclear";
export type Watch = { theme: string; why_it_matters: string; what_to_watch: string; outlook: Outlook; symbols: string[] };
export type ResearchData = { dates: string[]; items: Item[]; run: null | { run_date: string; imported_at: string; model: string | null; macro_summary: string; executive_summary: string | null; watch: Watch[]; gaps: string[]; rejected_items: { item: string; reason: string }[] } };

const LEVELS = ["high", "medium", "low"] as const;
const LOOK: Record<string, [Tone, string]> = {
  tailwind: ["good", "Tailwind"], headwind: ["critical", "Headwind"], positive: ["good", "Positive"], negative: ["critical", "Negative"], mixed: ["warning", "Mixed"], neutral: ["idle", "Neutral"], unclear: ["idle", "Unclear"],
};
export const Impact = ({ value }: { value: string }) => { const [t, w] = LOOK[value] ?? LOOK.unclear; return <Badge tone={t}>{w}</Badge>; };
const Ticker = ({ s }: { s: string }) => <a className="tag" href={companyLink(s)}>{s}</a>;

/** One theme of the briefing. Your own companies are named first. */
export const Theme = ({ t, mine, full }: { t: Watch; mine: string[]; full?: boolean }) => { const hit = t.symbols.filter((s) => mine.includes(s));
  return <article className="theme"><h3>{t.theme} <Impact value={t.outlook} />{hit.length > 0 && <Badge tone="blue">You hold {hit.join(", ")}</Badge>}</h3><p>{t.why_it_matters}</p>
    {full && <><p><b>Watch for:</b> {t.what_to_watch}</p>{t.symbols.length > 0 && <div className="filters">{t.symbols.map((s) => <Ticker key={s} s={s} />)}</div>}</>}</article>; };

export function Research({ mine, above }: { mine: string[]; above: React.ReactNode }) {
  const [picked, setPicked] = useState("");
  const { data, error, reload } = useApi<ResearchData>(`research${picked ? `?day=${picked}` : ""}`, 30000);
  const [problem, setProblem] = useState<string>();
  const decide = async (id: number, decision: "approved" | "rejected") => {
    setProblem(undefined);
    try { await post(`research/items/${id}/review`, { decision }); } catch (e) { setProblem((e as Error).message); }
    reload();
  };
  if (!data) return error ? <><Head above={above} title="Claude's research" /><div className="wrap body"><Failed error={error} /></div></> : <Loading />;
  if (!data.run) return <Head above={above} title="No research yet" text="No research file has arrived. See claude/README.md to set up the daily task." />;
  const { run } = data;
  const of = (k: Item["kind"]) => data.items.filter((i) => i.kind === k);
  const filings = of("filing"), topics = [...new Set(of("macro").map((i) => i.payload.topic as string))];
  const asks = (i: Item) => i.kind !== "macro" && i.needs_review && i.review_status === "pending";
  const waiting = data.items.filter(asks).length;
  // Files written before the summary section existed: lead with what they do have.
  const notable = filings.filter((i) => i.payload.materiality === "high");
  const review = (i: Item) => i.review_status === "auto" || (i.review_status === "pending" && !asks(i)) ? null : i.review_status !== "pending"
    ? <Badge tone={i.review_status === "approved" ? "good" : "idle"}>{i.review_status}</Badge>
    : <span className="filters"><button className="btn sm" onClick={() => decide(i.id, "approved")}>Approve</button><button className="btn sm" onClick={() => decide(i.id, "rejected")}>Reject</button></span>;
  return <><Head above={above} title={`The briefing of ${day(run.run_date)}`} text={`Written by Claude${run.model ? ` (${run.model})` : ""} from the filings of the Nifty 100 and the economy. It is not a source of record. Imported ${when(run.imported_at)}.`}>
    <select aria-label="Research date" value={run.run_date} onChange={(e) => setPicked(e.target.value)}>{data.dates.map((d) => <option key={d} value={d}>{day(d)}</option>)}</select></Head>
    <div className="wrap body stack">
      <Failed error={error ?? problem} />
      {waiting > 0 && <p className="note warn">{waiting} {waiting === 1 ? "item needs" : "items need"} your approval below.</p>}
      <p className="lead">{run.executive_summary ?? run.macro_summary}</p>
      <div className="two"><Card title="What to look out for">{run.watch.map((t) => <Theme key={t.theme} t={t} mine={mine} full />)}
        {!run.watch.length && <>{notable.map((i) => <article className="theme" key={i.id}><h3>{i.symbol}: {i.payload.category} <Impact value={i.payload.impact} /></h3><p>{i.payload.interpretation}</p></article>)}
          <Notice>{notable.length ? "This file has no themes, so these are its most important company events." : "This file has no themes and no high-importance events."}</Notice></>}</Card>
        <Card title="Economy and markets">{run.executive_summary && <p className="read">{run.macro_summary}</p>}
          {topics.map((t) => <section key={t} className="theme"><h3>{t}</h3>{of("macro").filter((i) => i.payload.topic === t).map((i) => <p key={i.id}><span className="ink">{i.payload.observation}{i.payload.value != null && <> <b>{Number.isFinite(Number(i.payload.value)) ? num(i.payload.value) : i.payload.value} {i.payload.unit}</b></>}</span> {day(i.payload.observation_date)}. {i.payload.interpretation} <Source url={i.source_url} /></p>)}</section>)}</Card></div>
      {of("proposal").length > 0 && <Card title="Macro values found by Claude"><Notice>Values with at least 40% confidence are saved automatically. For the others, check the source, then approve or reject.</Notice>
        {of("proposal").map((i) => <article className="theme" key={i.id}><h3>{i.payload.series_code}: {num(i.payload.value)} <span className="mut s">for {day(i.payload.observation_date)}</span> {i.review_status === "auto" && <Badge tone="good">Saved automatically</Badge>}</h3>
          <p>“{i.payload.quote}”{i.payload.confidence != null ? ` Confidence ${num(i.payload.confidence * 100, 0)}%.` : ""} <Source url={i.source_url} /></p>{review(i)}</article>)}</Card>}
      <Card title={`Company events, ${filings.length}`}>{!filings.length && <Notice>No filings were assessed.</Notice>}
        {LEVELS.map((level) => { const list = filings.filter((i) => i.payload.materiality === level); return list.length > 0 && <section key={level} className="grp"><h3 className="mut">{`${level[0].toUpperCase()}${level.slice(1)} importance, ${list.length}`}</h3>
          {list.map((i) => <details key={i.id} open={asks(i)} className="happened"><summary><b>{i.symbol}</b><span>{i.payload.category}: <span className="mut">{i.payload.interpretation}</span></span>
            <span className="tags">{asks(i) ? <Badge tone="warning">Needs approval</Badge> : i.payload.needs_review && <Badge tone="idle">Worth a closer look</Badge>}<Impact value={i.payload.impact} /></span></summary>
            <ul className="dot">{i.payload.reported_facts.map((f: string, n: number) => <li key={n}>{f}</li>)}</ul>
            <p>Claude's reading: {i.payload.interpretation}</p><p className="mut s">{when(i.payload.published_at)}, confidence {num(i.payload.confidence * 100, 0)}%. <Source url={i.source_url}>Filing</Source> <a href={companyLink(i.symbol ?? "")}>Open {i.symbol}</a></p>{review(i)}</details>)}</section>; })}</Card>
      {(run.gaps?.length > 0 || run.rejected_items?.length > 0) && <Fold title="Gaps and dropped items" note={`${(run.gaps?.length ?? 0) + (run.rejected_items?.length ?? 0)} notes`}>
        <ul className="dot">{run.gaps?.map((g, i) => <li key={i}>{g}</li>)}{run.rejected_items?.map((r, i) => <li key={`r${i}`}>Dropped {r.item}: {r.reason}</li>)}</ul></Fold>}
    </div></>;
}
