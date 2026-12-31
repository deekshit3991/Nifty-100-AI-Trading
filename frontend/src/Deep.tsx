import { useEffect, useState, type ReactNode } from "react";
import { clock, companyLink, day, istDay, num, pct, plain, post, price, short, tone, useApi, when } from "./api";
import { useLive } from "./pulse";
import { Badge, Card, Dialog, Failed, Figs, Fold, Head, Loading, N, Notice, Source, Table, type Tone } from "./ui";

export type Verdict = "clear" | "clear_with_conditions" | "avoid" | "not_enough_evidence";
/** The newest verdict on a company, and how the last run went. */
export type Label = { symbol: string; name: string; asked_at: string; running: boolean; run_url: string | null; failed: string | null;
  report: { id: number; verdict: Verdict; headline: string; run_date: string; at_gain: "exit" | "hold"; outdated: boolean } | null };
type Point = { title: string; detail: string; sources: string[] };
type Written = {
  run_date: string; price: { value: number | null; date: string | null }; verdict: Verdict; headline: string; summary: string; must_believe: string; next_results: { date: string | null; note: string };
  conditions: { text: string; status: "met" | "not_met" | "unknown"; evidence: string; sources: string[] }[]; at_gain_10: { default: "exit" | "hold"; why: string; hold_only_if: string[] }; at_loss_10: string; reasons_for: Point[]; reasons_against: Point[];
  questions: { id: number; answer: string; confidence: "high" | "medium" | "low"; sources: string[] }[]; payments_to_promoter: { item: string; previous_year: number | null; latest_year: number | null; latest_year_end: string; unit: string; note: string | null; sources: string[] }[];
  estimate: { method: string; back_check: string; back_check_error_pct: number | null; next_quarter: string | null }; scenarios: { name: string; assumption: string; value_per_share: number; change_pct: number }[];
  would_change_verdict: string[]; scores_missed: { score: string; gap: string; sources: string[] }[]; not_checked: string[]; sources: { id: string; title: string; url: string | null; date: string | null; opened: boolean; kind: string }[];
};
type Full = { id: number; symbol: string; name: string; run_date: string; asked_at: string; finished_at: string; run_url: string | null; report: Written; outdated: boolean; now: { price: number; on_date: string } | null; split: number; since: number | null };
type Mine = { ready: boolean; report: Full | null; earlier: { id: number; run_date: string; verdict: Verdict; headline: string }[] };

const SAYS: Record<Verdict, [Tone, string]> = { clear: ["good", "Clear"], clear_with_conditions: ["warning", "Clear with conditions"], avoid: ["critical", "Avoid"], not_enough_evidence: ["idle", "Not enough evidence"] };
const STATUS: Record<string, [Tone, string]> = { met: ["good", "Met"], not_met: ["critical", "Not met"], unknown: ["idle", "Open"] };
const QUESTIONS = ["What drives profit, and is this a normal year?", "Where does the cash go, and who benefits?", "Can the promoter and the accounts be trusted?", "Will the business be stronger in 3 to 5 years?", "What does today's price assume?", "Why is it priced this way now, and what could change that soon?", "What is the best case against the verdict?"];
const KIND: Record<string, string> = { app: "This app", filing: "Exchange filing", company: "Company", regulator: "Regulator", market_data: "Market data", press: "Press", broker: "Broker" };
export const reportLink = (symbol: string, id?: number) => `${companyLink(symbol)}/report${id ? `/${id}` : ""}`;

export const useLabel = (symbol: string) => useLive().research?.find((r) => r.symbol === symbol);
export const VerdictTag = ({ verdict, outdated }: { verdict: Verdict; outdated?: boolean }) => <Badge tone={outdated ? "idle" : SAYS[verdict][0]}>{SAYS[verdict][1]}{outdated && ", out of date"}</Badge>;

/** The verdict in a list. It only informs: nothing is ever left out because of it. */
export function ResearchTag({ symbol }: { symbol: string }) {
  const x = useLabel(symbol), r = x?.report;
  if (!r) return x?.running ? <Badge tone="blue">Research running</Badge> : null;
  const [tone, full] = SAYS[r.verdict];
  return <span title={`Deep research of ${day(r.run_date)}: ${full}${r.outdated ? ". New results came out since" : ""}`}><Badge tone={r.outdated ? "idle" : tone}>{r.outdated ? "Research out of date" : `Research: ${full.toLowerCase()}`}</Badge></span>;
}

export type Firm = { symbol: string; name: string };
/** The question before a run. A run is started here and nowhere else, because it costs part of the Claude allowance. */
export function Ask({ of, close }: { of?: Firm; close: () => void }) {
  const { say, renew } = useLive(), [busy, setBusy] = useState(false), [error, setError] = useState<string>();
  useEffect(() => setError(undefined), [of]);
  const go = async () => {
    setBusy(true); setError(undefined);
    try { await post(`instruments/${encodeURIComponent(of!.symbol)}/research`); close(); say(`Research on ${plain(of!.name)} has started`); } catch (e) { setError((e as Error).message); }
    setBusy(false); renew();
  };
  return <Dialog open={!!of} close={close} label="Deep research"><div className="in"><h2>Research {plain(of?.name ?? "")}?</h2>
      <p>Claude reads the filings, the results call and the news, and comes back with a verdict and a report. It takes about 10 minutes and counts towards your Claude usage.</p>
      <p>The app sends the company's name, price, results and scores. It sends nothing about you or your purchases.</p><Failed error={error} />
      <div className="answers"><button className="btn" onClick={close}>Not now</button><button className="btn go" disabled={busy} onClick={go}>{busy ? "Starting…" : "Start"}</button></div></div></Dialog>;
}

function Start({ symbol, name, again, small }: Firm & { again?: boolean; small?: boolean }) {
  const [of, setOf] = useState<Firm>();
  return <><button className={`btn${small ? " sm" : ""}`} onClick={() => setOf({ symbol, name })}>{again ? "Run it again" : "Start deep research"}</button><Ask of={of} close={() => setOf(undefined)} /></>;
}

/** In a table of companies: the verdict, which opens the report, and the button for a run. The table holds one question for all its rows. `alone`: not under a heading, so the words must say what it is. */
export function ResearchCell({ symbol, name, ask, alone }: Firm & { ask: (of: Firm) => void; alone?: boolean }) {
  const { research } = useLive(), x = useLabel(symbol), r = x?.report;
  if (!research) return null;
  const word = r ? "Run again" : x?.failed ? "Try again" : alone ? "Deep research" : "Start", what = (s: string) => (alone ? `Research ${s.toLowerCase()}` : s);
  return <span className="rescell">{r && <a href={reportLink(symbol)} title={`Read the research of ${day(r.run_date)}: ${r.headline}`}>{alone ? <ResearchTag symbol={symbol} /> : <VerdictTag verdict={r.verdict} outdated={r.outdated} />}</a>}
    {x?.running ? <Badge tone="blue">{what("Running")}</Badge> : <>{x?.failed && <span title={x.failed}><Badge tone="critical">{what("Failed")}</Badge></span>}<button className="btn sm" aria-label={`${word}${word === "Deep research" ? "" : ": deep research"} on ${plain(name)}`} onClick={() => ask({ symbol, name })}>{word}</button></>}</span>;
}

const Running = ({ x }: { x: Label }) => <p className="note">Research has been running since {istDay(x.asked_at) === istDay(Date.now()) ? clock(x.asked_at) : when(x.asked_at)}. It takes about 10 minutes and appears here by itself. {x.run_url ? <Source url={x.run_url}>Watch the run</Source> : "Claude did not confirm the start, so it may not come."}</p>;
const Trouble = ({ x }: { x: Label }) => <p className="note warn">The run of {when(x.asked_at)} failed. {x.failed} <Source url={x.run_url}>Open the run</Source></p>;

/** On a company's page, above its scores. */
export function DeepCard({ symbol, name }: { symbol: string; name: string }) {
  const x = useLabel(symbol), { data: d, reload } = useApi<Mine>(`instruments/${encodeURIComponent(symbol)}/research`), r = d?.report;
  useEffect(() => { reload(); }, [x?.report?.id, x?.report?.outdated, reload]);
  if (!d) return null;
  return <Card title={<>Deep research {r && <VerdictTag verdict={r.report.verdict} outdated={r.outdated} />}</>} action={r ? `${day(r.run_date)}. A label only: it changes no score` : undefined}>
    {x?.running && <Running x={x} />}{x?.failed && !x.running && <Trouble x={x} />}
    {r ? <><p className="lead small">{r.report.headline}</p><p className="read">{r.report.summary}</p>{r.outdated && <p className="note warn">New quarterly results came out after this report.</p>}
      <div className="acts"><a className="btn" href={reportLink(symbol)}>Read the report</a>{!x?.running && d.ready && <Start symbol={symbol} name={name} again />}</div></>
      : !x?.running && <><p className="read">The scores use reported figures only. Deep research has Claude read what lies behind them: where the cash goes, how the promoter behaves, what drives profit now, and what a rise of 10% would need.</p>
        {d.ready ? <div className="acts"><Start symbol={symbol} name={name} /></div> : <Notice>It is not set up: the task and its key are missing from the .env file.</Notice>}</>}</Card>;
}

/** On a case of the buy list. */
export function DeepLine({ symbol, name }: { symbol: string; name: string }) {
  const { research } = useLive(), x = useLabel(symbol), r = x?.report;
  if (!research) return null;
  if (!r && x?.running) return <Running x={x} />;
  return <div className="deepline">{r ? <><VerdictTag verdict={r.verdict} outdated={r.outdated} /><p>{r.headline.replace(/[.\s]*$/, "")}. <a href={reportLink(symbol)}>Read the research of {short(r.run_date)}</a>{x.running && " A new run is under way."}</p></>
    : <><p className="mut">{x?.failed ? "The last research run failed." : "No deep research on this company yet."}</p><Start symbol={symbol} name={name} small again={!!x?.failed} /></>}</div>;
}

// ---------- the report ----------
const Bullets = ({ list }: { list: string[] }) => <ul className="dot">{list.map((t, i) => <li key={i}>{t}</li>)}</ul>;

export function Report({ symbol, id }: { symbol: string; id?: string }) {
  const own = useApi<Mine>(`instruments/${encodeURIComponent(symbol)}/research`), one = useApi<Full>(id ? `research/deep/${encodeURIComponent(id)}` : ""), label = useLabel(symbol), d = id ? one.data : own.data?.report, error = id ? one.error : own.error, { reload } = own;
  useEffect(() => { reload(); }, [label?.report?.id, reload]);
  const back = <a href={companyLink(symbol)}>Back to the company</a>;
  if (!d) return error || own.data ? <Head above={back} title="No report here" text={error ?? (label?.running ? "Research is running. The report appears here when it is ready." : "This company has not been researched yet.")} /> : <Loading />;
  const r = d.report, number = new Map(r.sources.map((s, i) => [s.id, i + 1])), then = r.price.value, same = <T,>(list: T[]) => list.every((v) => v === list[0]), pays = r.payments_to_promoter, noted = pays.some((p) => p.note), others = [...(own.data?.report ? [{ ...own.data.report, verdict: own.data.report.report.verdict, headline: own.data.report.report.headline }] : []), ...(own.data?.earlier ?? [])].filter((e) => e.id !== d.id);
  const Refs = ({ of }: { of: string[] }) => <span className="refs">{of.map((s) => { const src = r.sources[number.get(s)! - 1]; return <span key={s} title={src?.title}>{src?.url && /^https?:/.test(src.url) ? <Source url={src.url}>{number.get(s)}</Source> : number.get(s)}</span>; })}</span>;
  const Points = ({ title, list }: { title: string; list: Point[] }) => <Card title={title}><ul className="but">{list.map((p, i) => <li key={i}><b>{p.title}</b>{p.detail} <Refs of={p.sources} /></li>)}</ul></Card>;
  const figs: [string, ReactNode, string?][] = [[`Price on ${short(r.price.date ?? r.run_date)}`, price(then)]];
  if (d.now && d.now.on_date !== r.price.date) figs.push([`Price on ${short(d.now.on_date)}`, <>{price(d.now.price)}{d.since != null && <small className={tone(d.since)}> {pct(d.since)}</small>}</>]);
  if (r.next_results.date) figs.push(["Next results", short(r.next_results.date)]);
  return <><Head above={<>{back}<span>Deep research of {day(d.run_date)}</span></>} title={<>{plain(d.name)} <VerdictTag verdict={r.verdict} outdated={d.outdated} /></>} text={r.headline}><Figs list={figs} /></Head>
    <div className="wrap body stack report">
      {(d.outdated || label?.running || d.split !== 1 || own.data?.report && own.data.report.id !== d.id) && <div className="behind">
        {own.data?.report && own.data.report.id !== d.id && <p className="note">This is an earlier report. <a href={reportLink(symbol)}>Open the newest</a></p>}{label?.running && <Running x={label} />}
        {d.outdated && <p className="note warn">New quarterly results came out after this report. Run it again before you rely on it.</p>}
        {d.split !== 1 && <p className="note warn">The shares were split or a bonus was paid since. Amounts per share below are in the old shares; multiply them by {num(d.split, 4)} to compare with today's price.</p>}</div>}
      <section><p className="lead">{r.summary}</p><p className="read"><b>To buy it, you must believe:</b> {r.must_believe}</p><p className="read mut"><b>Next results.</b> {r.next_results.note}</p></section>
      <div className="two"><Card title="What to check" action={`As of ${short(d.run_date)}`}>{r.conditions.length ? <ul className="rows checks">{r.conditions.map((c, i) => <li key={i}><Badge tone={STATUS[c.status][0]}>{STATUS[c.status][1]}</Badge><div><b>{c.text}</b><p className="mut">{c.evidence} <Refs of={c.sources} /></p></div></li>)}</ul> : <Notice>The verdict rests on no further conditions.</Notice>}</Card>
        <Card title={<>If it rises 10%: {r.at_gain_10.default}</>} action="You decide"><p className="read">{r.at_gain_10.why}</p><h3 className="gap">{r.at_gain_10.default === "exit" ? "Hold only if" : "Hold as long as"}</h3><Bullets list={r.at_gain_10.hold_only_if} /><h3 className="gap">If it falls 10%</h3><p className="read">{r.at_loss_10}</p></Card></div>
      <div className="even"><Points title="What speaks for it" list={r.reasons_for} /><Points title="What speaks against it" list={r.reasons_against} /></div>
      <Card title="What the share would be worth" action={r.estimate.back_check_error_pct != null ? `Claude's estimate. On past quarters it was wrong by up to ${num(Math.abs(r.estimate.back_check_error_pct), 1)}%` : "Claude's estimate"}>
        {r.scenarios.length ? <Table id="deep-scenarios" cols={["If", "This means", N("A share"), N("Against the price")]}>{r.scenarios.map((s, i) => <tr key={i}><td><b>{s.name}</b></td><td className="detail">{s.assumption}</td><td className="n">{price(s.value_per_share)}</td><td className={`n ${tone(s.change_pct)}`}>{pct(s.change_pct)}</td></tr>)}</Table> : <Notice>No estimate is given, because the method could not be shown to work. {r.estimate.back_check}</Notice>}
        {r.estimate.next_quarter && <p className="read">{r.estimate.next_quarter}</p>}</Card>
      <Card title="Seven questions" action="With how sure Claude is of each answer"><ol className="qa">{[...r.questions].sort((a, b) => a.id - b.id).map((q) => <li key={q.id}><div><h3>{QUESTIONS[q.id - 1]}</h3><span className="mut s">{{ high: "Sure", medium: "Fairly sure", low: "Not sure" }[q.confidence]}</span></div><p>{q.answer} <Refs of={q.sources} /></p></li>)}</ol></Card>
      {pays.length > 0 && <Card title={`Between the company and its promoters${same(pays.map((p) => p.unit)) ? `, ${pays[0].unit}` : ""}`}><Table id="deep-payments" cols={["What", N("Year before"), N(same(pays.map((p) => p.latest_year_end)) ? `Year to ${day(pays[0].latest_year_end)}` : "Latest year"), ...(noted ? ["Why it changed"] : [])]}>
        {pays.map((p, i) => <tr key={i}><td className="detail">{p.item}{!same(pays.map((v) => v.unit)) && `, ${p.unit}`} <Refs of={p.sources} /></td><td className="n">{num(p.previous_year, 1)}</td><td className="n">{num(p.latest_year, 1)}</td>{noted && <td className="detail mut">{p.note ?? ""}</td>}</tr>)}</Table></Card>}
      {r.scores_missed.length > 0 && <Card title="What the scores do not see"><ul className="but wide">{r.scores_missed.map((m, i) => <li key={i}><b>{m.score}</b>{m.gap} <Refs of={m.sources} /></li>)}</ul></Card>}
      <div><Fold title="What would change the verdict"><Bullets list={r.would_change_verdict} /></Fold>
        <Fold title="How the estimate was made"><p className="read">{r.estimate.method}</p>{r.scenarios.length > 0 && <p className="read"><b>Tried on past quarters.</b> {r.estimate.back_check}</p>}</Fold>
        {r.not_checked.length > 0 && <Fold title="What was not checked" note={`${r.not_checked.length}`}><Bullets list={r.not_checked} /></Fold>}
        <Fold title="Sources" note={`${r.sources.length}`}><ol className="srcs">{r.sources.map((s) => <li key={s.id}>{s.url && /^https?:/.test(s.url) ? <Source url={s.url}>{s.title}</Source> : s.title} <span className="mut s">{KIND[s.kind] ?? s.kind}{s.date && `, ${day(s.date)}`}{!s.opened && ". Seen in search results only"}</span></li>)}</ol></Fold>
        {others.length > 0 && <Fold title="Other reports on this company" note={`${others.length}`}><ul className="rows">{others.map((e) => <li key={e.id} className="pairrow"><a className="name" href={reportLink(symbol, e.id)}>{day(e.run_date)}: {e.headline}</a><VerdictTag verdict={e.verdict} /></li>)}</ul></Fold>}</div>
      <p className="mut s">Written by Claude on {day(d.run_date)} from public sources. It can be wrong: open the source before you rely on a figure. The verdict changes no score and removes no company from the buy list. <Source url={d.run_url}>Open the run</Source></p></div></>;
}
