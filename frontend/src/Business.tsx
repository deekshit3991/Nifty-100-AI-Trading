import { useEffect, useState, type ReactNode } from "react";
import { clock, companyLink, day, istDay, num, plain, post, useApi, when } from "./api";
import { useLive } from "./pulse";
import { Card, Dialog, Failed, Notice, Source } from "./ui";

/** The sentence for the lists, and how the last run went. */
export type Told = { symbol: string; name: string; asked_at: string; by_itself: boolean; running: boolean; run_url: string | null; failed: string | null; text: { id: number; written_on: string; short: string; line: string } | null };
type Year = { label: string; sales: number; profit: number };
type Quarter = { quarter_end: string; debt?: number; cash_and_short_investments?: number; gross_bad_loans_pct?: number; net_profit?: number };
type Books = { kind: string; basis: string; years: Year[]; quarters: Quarter[]; hundred: { year: string; parts: [string, number][]; profit: number } | null };
type Words = {
  line: string; short: string; since: number; facts: { value: string; label: string }[]; steps: { icon: string; title: string; text: string }[]; parts: { title: string; list: { name: string; pct: number }[] };
  moats: { name: string; strength: 1 | 2 | 3; text: string }[]; weak: string; rivals: { title: string; unit: string | null; list: { name: string; symbol: string | null; value: number | null; note: string | null; me: boolean }[] };
  flags: { tone: "good" | "watch"; title: string; text: string }[]; story: { year: number; text: string }[]; not_checked: string[]; sources: { id: string; title: string; url: string | null; date: string | null }[];
};
type Mine = { ready: boolean; figures: Books | null; text: Words | null; written_on: string | null; run_url: string | null };

const P: Record<string, ReactNode> = {
  bank: <path d="M4 10l8-5 8 5M5 10h14M6.500 10v7M12 10v7M17.500 10v7M4 20h16M5 17h14" />, bed: <path d="M3 6v13M3 15h18v4M21 15v-2a3 3 0 0 0-3-3H9v5M6 11.500h.010" />,
  bike: <><circle cx="6" cy="16" r="3.500" /><circle cx="18" cy="16" r="3.500" /><path d="M6 16l4-6h5l3 6M10 10l3 6h5M14 7h3" /></>, bolt: <path d="M13 3L5 13.500h6L10 21l9-11h-6.500z" />,
  building: <path d="M5 21V4h9v17M14 9h5v12M3 21h18M8 8h3M8 12h3M8 16h3M16.500 13h.010M16.500 17h.010" />, car: <><path d="M4 17v-4l2-5.500h12l2 5.500v4M3 17h18M4 13h16" /><circle cx="7.500" cy="17.500" r="1.800" /><circle cx="16.500" cy="17.500" r="1.800" /></>,
  chip: <path d="M7 7h10v10H7zM10 3v4M14 3v4M10 17v4M14 17v4M3 10h4M3 14h4M17 10h4M17 14h4" />, cup: <path d="M5 8h12v7a4 4 0 0 1-4 4H9a4 4 0 0 1-4-4zM17 10h1.500a2.500 2.500 0 0 1 0 5H17M9 3v2M13 3v2" />,
  drop: <path d="M12 3c4 5 6 8 6 11a6 6 0 0 1-12 0c0-3 2-6 6-11z" />, factory: <path d="M4 20V10l5 3.500V10l5 3.500V4h5v16zM3 20h18M8 17h.010M12 17h.010M16 17h.010" />, flask: <path d="M10 3h4M10.500 3v6L5 18.500A1.700 1.700 0 0 0 6.500 21h11a1.700 1.700 0 0 0 1.500-2.500L13.500 9V3M7.500 15h9" />,
  gear: <><circle cx="12" cy="12" r="3.200" /><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.600 5.600l2.200 2.200M16.200 16.200l2.200 2.200M18.400 5.600l-2.200 2.200M7.800 16.200l-2.200 2.200" /></>, leaf: <path d="M5 19C4 10 9 4 20 4c0 11-5 16-13 14M5 20c2-5 5-8 9-10" />,
  melt: <path d="M12 3c1 4 5 5.500 5 10.500A5 5 0 0 1 7 13.500c0-2 1-3 2-4 .300 1.500 1 2 1.500 2C10.500 8 11 5.500 12 3z" />, mine: <path d="M4 20L15 9M8 5c5-1.500 10 3 11 11M12.500 6.500l5 5" />, paper: <path d="M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5" />,
  people: <><circle cx="9" cy="8" r="3.200" /><path d="M3 20c0-4 2.500-6 6-6s6 2 6 6M15.500 5.200a3.200 3.200 0 0 1 0 5.600M17.500 14.500c2.200.700 3.500 2.500 3.500 5.500" /></>, person: <><circle cx="12" cy="7" r="3.500" /><path d="M6 21c0-5 2.500-8 6-8s6 3 6 8" /></>,
  phone: <><rect x="7" y="3" width="10" height="18" rx="2.5" /><path d="M11 18h2" /></>, pill: <><rect x="2.500" y="8" width="19" height="8" rx="4" transform="rotate(-45 12 12)" /><path d="M9.200 9.200l5.600 5.600" /></>, plane: <path d="M3 13l18-8-6 16-3.500-6.500zM11.500 14.500L21 5" />,
  rupee: <path d="M7 5h10M7 9h10M8 5c7 0 7 8 0 8l6.500 6.500" />, screen: <path d="M3 5h18v11H3zM9 20h6M12 16v4" />, shield: <path d="M12 3l7 3v5c0 5-3 8-7 10-4-2-7-5-7-10V6z" />,
  shop: <path d="M4 10l1.500-5h13L20 10M5 10v9h14v-9M4 10a2.700 2.700 0 0 0 5.300 0 2.700 2.700 0 0 0 5.400 0 2.700 2.700 0 0 0 5.300 0M10 19v-5h4v5" />, tower: <><path d="M12 10l-4 11M12 10l4 11M9.500 17h5M8 6a5 5 0 0 0 0 6M16 6a5 5 0 0 1 0 6" /><circle cx="12" cy="9" r="1.300" /></>,
  truck: <><path d="M3 6h11v10H3zM14 10h4l3 3v3h-7" /><circle cx="7" cy="17.500" r="1.800" /><circle cx="17" cy="17.500" r="1.800" /></>, wrench: <path d="M15 4a5 5 0 0 0-4.600 6.800L4 17.200 6.800 20l6.400-6.400A5 5 0 0 0 20 9l-3 2-2.500-2.500L16.500 5.500A5 5 0 0 0 15 4z" />,
};
const Icon = ({ k }: { k: string }) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.700" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{P[k] ?? P.gear}</svg>;
const POWER = ["", "Weak", "Some", "Strong"];

export const useTold = (symbol: string) => useLive().business?.find((x) => x.symbol === symbol);
const age = (w: Words) => new Date().getFullYear() - w.since;

/** One bar cut into parts, with the names under it. */
function Split({ parts, lead, label }: { parts: [string, number][]; lead?: number; label: string }) {
  return <div className="split" role="img" aria-label={`${label}: ${parts.map(([n, v]) => `${n} ${num(v, 0)}`).join(", ")}`}><div className="cut">{parts.map(([n, v], i) => <i key={n} className={`c${i === lead ? "x" : i}`} style={{ flexGrow: v }}>{v >= 9 ? num(v, 0) : ""}</i>)}</div>
    <ul>{parts.map(([n, v], i) => <li key={n}><i className={`c${i === lead ? "x" : i}`} />{n} <b>{num(v, v < 1 ? 1 : 0)}</b></li>)}</ul></div>;
}

function Columns({ title, list, say, good }: { title: string; list: { label: string; v: number; text?: string }[]; say: ReactNode; good?: boolean }) {
  const top = Math.max(...list.map((x) => Math.abs(x.v)), 1);
  return <div className="cols"><h3>{title}</h3><p className={good == null ? "mut" : good ? "up" : "down"}>{say}</p><div className="sticks">{list.map((x) => <div key={x.label}><b>{x.text ?? num(x.v, 0)}</b><i className={x.v < 0 ? "minus" : ""} style={{ height: `${Math.max(3, 74 * Math.abs(x.v) / top)}px` }} /><span>{x.label}</span></div>)}</div></div>;
}

const yearly = (a: number, b: number, n: number) => (a > 0 && b > 0 ? 100 * ((b / a) ** (1 / n) - 1) : null);
/** A tax credit or a one-off: then the last year's split and growth in profit would mislead. */
const odd = (d: Books) => !!d.hundred?.parts.some(([, v]) => v <= -.5);
const monthYear = (d: string) => `${{ "03": "Mar", "06": "Jun", "09": "Sep", 12: "Dec" }[d.slice(5, 7)] ?? d.slice(5, 7)} ${d.slice(2, 4)}`;

function Growth({ d }: { d: Books }) {
  const y = d.years, n = y.length - 1, s = n > 0 ? yearly(y[0].sales, y[n].sales, n) : null, p = n > 0 ? yearly(y[0].profit, y[n].profit, n) : null, q = [...d.quarters].reverse();
  const debt = q.filter((x) => x.debt != null).map((x) => ({ label: monthYear(x.quarter_end), v: x.debt! - (x.cash_and_short_investments ?? 0) })).slice(-4), end = debt.at(-1)?.v ?? 0;
  const bad = q.filter((x) => x.gross_bad_loans_pct != null && /-(03|09)-/.test(x.quarter_end)).map((x) => ({ label: monthYear(x.quarter_end), v: x.gross_bad_loans_pct!, text: `${num(x.gross_bad_loans_pct, 1)}%` })).slice(-4);
  const grew = (v: number | null) => (v == null ? "" : `${v >= 0 ? "Up" : "Down"} ${num(Math.abs(v), 0)}% a year`);
  if (n < 1 && debt.length < 2) return <Notice>Too few years of results for a picture.</Notice>;
  return <div className="three">{n > 0 && <><Columns title={d.kind === "bank" ? "Income" : "Sales"} list={y.map((x) => ({ label: x.label, v: x.sales }))} say={grew(s)} good={s == null ? undefined : s >= 0} /><Columns title="Profit" list={y.map((x) => ({ label: x.label, v: x.profit }))} say={odd(d) ? "Last year had a one-off or tax credit" : grew(p)} good={odd(d) || p == null ? undefined : p >= 0} /></>}
    {bad.length > 1 ? <Columns title="Loans gone bad" list={bad} say={bad.at(-1)!.v < bad[0].v ? "Falling" : "Rising"} good={bad.at(-1)!.v < bad[0].v} /> : debt.length > 1 && <Columns title={end < 0 ? "Cash above debt" : "Debt after cash"} list={debt.map((x) => ({ ...x, v: end < 0 ? -x.v : x.v }))} say={end < 0 ? "More cash than debt" : end < debt[0].v ? "Falling" : "Rising"} good={end < 0 || end < debt[0].v} />}</div>;
}

/** Have Claude write the text, or write it again. One press starts one run, which can take one company or, by itself after the close, several. */
function Write({ symbol, name, ready, has }: { symbol: string; name: string; ready: boolean; has: boolean }) {
  const { say, renewBusiness } = useLive(), x = useTold(symbol), [busy, setBusy] = useState(false), [error, setError] = useState<string>();
  const go = async () => {
    setBusy(true); setError(undefined);
    try { await post(`instruments/${encodeURIComponent(symbol)}/business`); say(`Claude is writing about ${plain(name)}`); } catch (e) { setError((e as Error).message); }
    await renewBusiness(); setBusy(false);
  };
  if (x?.running) return <p className="note">Claude has been writing about this company since {istDay(x.asked_at) === istDay(Date.now()) ? clock(x.asked_at) : when(x.asked_at)}. It appears here by itself. {x.run_url ? <Source url={x.run_url}>Watch the run</Source> : "Claude did not confirm the start, so it may not come."}</p>;
  return <div className="write">{!has && <p>{ready ? "What it does, how it earns, what protects it and who it competes with is not written yet." : "The text is not written, and the task that writes it is not set up: its keys are missing from the .env file."}</p>}
    {x?.failed && !error && <p className="note warn">The run of {when(x.asked_at)} failed. {x.failed} <Source url={x.run_url}>Open the run</Source></p>}<Failed error={error} />
    {ready && <div className="acts"><button className={`btn${has ? " sm" : ""}`} disabled={busy} onClick={go}>{busy ? "Starting…" : has ? "Write it again" : x?.failed ? "Try again" : "Have Claude write it"}</button><span className="mut s">It takes a few minutes and counts towards your Claude usage.</span></div>}</div>;
}

function Body({ symbol, name, d }: { symbol: string; name: string; d: Mine }) {
  const w = d.text, f = d.figures, split = f?.hundred && !odd(f) ? f.hundred : null, parts: [string, number][] = split ? [["Profit", split.profit], ...split.parts.filter(([, v]) => v >= .5).sort((a, b) => b[1] - a[1])] : [], top = w ? Math.max(...w.rivals.list.map((r) => r.value ?? 0)) : 0, unit = w?.rivals.unit ?? "";
  const loss = !!split && split.profit < 0;
  return <div className="biz">
    {w ? <><p className="lead">{w.line}</p><dl className="big">{[{ value: `${age(w)} years`, label: `in business, since ${w.since}` }, ...w.facts].map((x) => <div key={x.label}><dd>{x.value}</dd><dt>{x.label}</dt></div>)}</dl>
      <section><h3 className="tt">How it makes money</h3><ol className="flow">{w.steps.map((x) => <li key={x.title}><span className="ic"><Icon k={x.icon} /></span><b>{x.title}</b><small>{x.text}</small></li>)}</ol></section></> : <Write symbol={symbol} name={name} ready={d.ready} has={false} />}
    <div className="pairs">{w && w.parts.list.length > 0 && <section><h3 className="tt">{w.parts.title}</h3><Split parts={w.parts.list.map((x) => [x.name, x.pct])} label={w.parts.title} /></section>}
      <section><h3 className="tt">Where each ₹100 {f?.kind === "bank" ? "of income" : "of sales"} goes</h3>{split && !loss ? <Split parts={parts} lead={0} label="Out of 100 rupees" /> : <Notice>{loss ? `It lost ₹${num(-split!.profit, 0)} on every ₹100 last year, so there is nothing to divide.` : f?.hundred ? "Not split: a one-off or a tax credit in the last year would give a wrong picture." : "No yearly results loaded."}</Notice>}</section></div>
    {w && <div className="pairs"><section><h3 className="tt">What protects it <small>3 bars: strong, 1 bar: weak</small></h3><ul className="moats">{w.moats.map((x) => <li key={x.name}><span className={`pips p${x.strength}`} role="img" aria-label={POWER[x.strength]}><i /><i /><i /></span><div><b>{x.name}</b><small>{x.text}</small></div></li>)}</ul><p className="weak"><b>Weak spot</b>{w.weak}</p></section>
      <section><h3 className="tt">Who it competes with</h3><p className="mut s">{w.rivals.title}</p><ul className="riv">{w.rivals.list.map((r) => <li key={r.name} className={r.me ? "me" : ""}><span>{r.symbol && !r.me ? <a href={companyLink(r.symbol)}>{r.name}</a> : r.name}{r.note && <small>{r.note}</small>}</span>{r.value != null && <><span className="run"><i style={{ width: `${top ? 100 * r.value / top : 0}%` }} /></span><b>{num(r.value, 1)}{unit.length > 1 ? ` ${unit}` : unit}</b></>}</li>)}</ul></section></div>}
    {f && <section><h3 className="tt">Growth and debt, ₹ crore</h3><Growth d={f} /></section>}
    {w && <><section><h3 className="tt">Worth knowing</h3><ul className="flags">{w.flags.map((x) => <li key={x.title} className={x.tone}><b>{x.title}</b><span>{x.text}</span></li>)}</ul></section>
      <section><h3 className="tt">Its story</h3><ol className="story">{w.story.map((x) => <li key={`${x.year}${x.text}`}><b>{x.year}</b><span>{x.text}</span></li>)}</ol></section>
      <details className="more"><summary>Where this comes from</summary><ul className="dot">{w.sources.map((x) => <li key={x.id}>{x.url ? <Source url={x.url}>{x.title}</Source> : x.title}{x.date && <span className="mut s"> {day(x.date)}</span>}</li>)}</ul>{w.not_checked.length > 0 && <Notice>Could not be checked: {w.not_checked.join(" ")}</Notice>}
        <Notice>Written by Claude on {day(d.written_on)}. Figures on sales, profit, debt and the ₹100 come from the company's filings in this app. How strong each protection is, is a judgement, not a measurement.</Notice><Write symbol={symbol} name={name} ready={d.ready} has /></details></>}</div>;
}

/** The text and the figures, loaded again when a new text comes in. */
function useMine(symbol: string) {
  const { data, error, reload } = useApi<Mine>(`instruments/${encodeURIComponent(symbol)}/business`), id = useTold(symbol)?.text?.id;
  useEffect(() => { reload(); }, [id, reload]);
  return { d: data, error };
}

/** On a company's page. */
export function Business({ symbol, name }: { symbol: string; name: string }) {
  const { d, error } = useMine(symbol);
  return <Card title="The business" action={d?.text ? `Figures from its filings, words by Claude, ${day(d.written_on)}` : "Figures from its filings"}><Failed error={error} />{d ? <Body symbol={symbol} name={name} d={d} /> : !error && <Notice>Loading…</Notice>}</Card>;
}

/** On a case of the list: the least you should know before buying. */
export function BusinessLine({ symbol, name }: { symbol: string; name: string }) {
  const { d } = useMine(symbol), told = useTold(symbol), w = d?.text, [open, set] = useState(false), kept = d?.figures?.hundred?.profit, rival = w?.rivals.list.find((r) => !r.me), best = w && [...w.moats].sort((a, b) => b.strength - a.strength)[0];
  return <div className="bizline"><div className="bl1"><span className="mut s">What it does</span><p>{w ? w.line : !d ? "…" : told?.running ? "Claude is writing this now." : "Not written yet. Its figures are there."}</p></div>
    {w && <dl><div><dt>In business</dt><dd>{age(w)} years</dd></div>{kept != null && <div><dt>Keeps of ₹100</dt><dd>{kept < 0 ? "−" : ""}₹{num(Math.abs(kept), 0)}</dd></div>}{best && <div><dt>Best protection</dt><dd>{best.name}</dd></div>}{rival && <div><dt>Main rival</dt><dd>{rival.name}</dd></div>}</dl>}
    <button className="btn sm" onClick={() => set(true)}>See the business</button>
    <Dialog open={open} close={() => set(false)} label="The business" className="wide"><div className="in"><header><h2>{plain(name)}</h2><button className="btn sm" onClick={() => set(false)}>Close</button></header>{d ? <Body symbol={symbol} name={name} d={d} /> : <Notice>Loading…</Notice>}</div></Dialog></div>;
}
