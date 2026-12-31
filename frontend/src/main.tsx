import { StrictMode, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { clock, companyLink, istDay, pct, plain, price, short, useApi, when } from "./api";
import type { Told } from "./Business";
import { Companies } from "./Companies";
import { Company } from "./Company";
import { Database } from "./Database";
import { Report, type Label } from "./Deep";
import { Find } from "./Find";
import { Market } from "./Market";
import { Portfolio } from "./Portfolio";
import { LiveContext, phaseAt, seconds, type Alert, type Pulse } from "./pulse";
import { System } from "./System";
import { Today } from "./Today";
import { Dialog, useSaved } from "./ui";
import { turned, type View } from "./views";
import "./style.css";

const icon = (inner: ReactNode) => <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{inner}</svg>, dot = (x: number, y: number, r = 2) => <circle cx={x} cy={y} r={r} fill="currentColor" />;
const PAGES: [string, string, ReactNode][] = [
  ["today", "Today", icon(<><circle cx="12" cy="12" r="8.5" /><path d="M12 7.5V12h4" /></>)], ["portfolio", "Portfolio", icon(<><path d="M4 7h16M4 12h16M4 17h16" />{dot(9, 7)}{dot(15, 12)}{dot(7, 17)}</>)],
  ["companies", "Companies", icon(<><path d="M4 4v16h16" />{dot(9, 14, 1.4)}{dot(13, 9, 1.4)}{dot(18, 7, 1.4)}</>)], ["market", "Market", icon(<path d="M3 15l5-6 4 4 4-7 5 9" />)],
  ["database", "Database", icon(<><ellipse cx="12" cy="6" rx="7.5" ry="2.8" /><path d="M4.5 6v12c0 1.5 3.4 2.8 7.5 2.8s7.500-1.300 7.500-2.800V6M4.500 12c0 1.500 3.400 2.800 7.500 2.800s7.500-1.300 7.500-2.800" /></>)], ["system", "System", icon(<path d="M3 12h4l2.500-6 4.500 12 2.500-6H21" />)],
];
const OLD: Record<string, string> = { buys: "today", stock: "company", screen: "companies", research: "market/research", status: "system", coverage: "system/coverage" };  // addresses of the pages before this version
const route = () => { const [page, ...rest] = location.hash.slice(1).split("/").map((x) => { try { return decodeURIComponent(x); } catch { return x; } }), now = page in OLD ? [...OLD[page].split("/"), ...rest] : [page, ...rest];
  return now[0] === "company" || PAGES.some(([p]) => p === now[0]) ? now : ["today"]; };

const Logo = () => <svg viewBox="0 0 26 26" aria-hidden="true"><rect width="26" height="26" rx="7" fill="var(--field)" /><path d="M5 19h16" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" opacity=".55" /><path d="M5 9l5 7 4-4 7-6" fill="none" stroke="#fff" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" /></svg>;
const reached = (a: Alert) => (a.what === "stop" ? "fell to your stop" : "reached your target");

function App() {
  const [at, setAt] = useState(route), { data: p, error, reload } = useApi<Pulse>("pulse", 15000), behind = useMemo(() => (p ? Date.parse(p.now) - Date.now() : 0), [p]);
  const [toast, setToast] = useState<{ text: string; undo?: () => void; id: number }>(), [find, setFind] = useState(false), [login, setLogin] = useState(false), [seen, setSeen] = useSaved<string[]>("alerts-seen", []);
  const say = useMemo(() => (text: string, undo?: () => void) => setToast({ text, undo, id: Date.now() }), []), deep = useApi<Label[]>("research/deep", 30000), running = useRef<string[]>([]), own = useApi<View[]>("views", 20000), told = useApi<Told[]>("business", 30000), writing = useRef<string[]>([]);
  const live = useMemo(() => ({ p, behind, reload, say, research: deep.data, renew: deep.reload, views: own.data, renewViews: own.reload, business: told.data, renewBusiness: told.reload }), [p, behind, reload, say, deep.data, deep.reload, own.data, own.reload, told.data, told.reload]);
  useEffect(() => { if (!deep.data) return; for (const r of deep.data) if (!r.running && running.current.includes(r.symbol)) say(`Research on ${plain(r.name)} ${r.failed ? "failed" : "is ready"}`); running.current = deep.data.filter((r) => r.running).map((r) => r.symbol); }, [deep.data, say]);
  useEffect(() => { if (!told.data) return; for (const x of told.data) if (!x.running && writing.current.includes(x.symbol)) say(x.failed ? `Writing about ${plain(x.name)} failed` : `The business of ${plain(x.name)} is written`); writing.current = told.data.filter((x) => x.running && !x.by_itself).map((x) => x.symbol); }, [told.data, say]);
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(undefined), toast.undo ? 7000 : 5000); return () => clearTimeout(t); }, [toast]);
  useEffect(() => {
    const moved = () => { const next = route(); setAt((was) => { if (was[0] !== next[0] || next[0] !== "database" || was[1] !== next[1]) scrollTo(0, 0); return next; }); setToast((t) => (t?.undo ? t : undefined)); };
    const key = (e: globalThis.KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k" || e.key === "/" && !(e.target as HTMLElement).closest("input,select,textarea,dialog")) { e.preventDefault(); setFind(true); } };
    addEventListener("hashchange", moved); addEventListener("keydown", key);
    const back = new URLSearchParams(location.search).get("kite");
    if (back) { say(back === "connected" ? "Kite is connected" : "Kite login did not complete. Try again."); history.replaceState(null, "", location.pathname + location.hash); }
    return () => { removeEventListener("hashchange", moved); removeEventListener("keydown", key); };
  }, [say]);
  const id = (a: Alert) => `${a.id}:${a.what}:${a.on}`, alerts = (p?.alerts ?? []).filter((a) => !seen.includes(id(a))), phase = p && phaseAt(p, seconds(behind)), fresh = !!p?.list && p.list.date === p.today, left = fresh ? p!.list!.left : 0, due = left > 0 && phase === "list", hits = (own.data ?? []).filter((v) => v.reached && !v.ended_at && !seen.includes(`view:${v.id}`));
  useEffect(() => { const page = at[0] === "company" ? at[1] : PAGES.find(([h]) => h === at[0])![1]; document.title = `${alerts.length ? `(!) ${alerts[0].symbol} ${reached(alerts[0])}` : hits.length ? `(!) ${hits[0].symbol} reached your price` : due ? `(${left}) to decide by 15:15` : page} – Nifty desk`; }, [at, alerts.length, alerts[0]?.id, hits.length, hits[0]?.id, due, left]);  // eslint-disable-line
  const [page, a, b, c] = at, on = p?.kite.connected;
  useLayoutEffect(() => { document.body.dataset.page = page === "company" ? "companies" : page; }, [page]);
  return <LiveContext value={live}>
    <header className="bar"><div className="wrap"><a className="brand" href="#today"><Logo />Nifty desk</a>
      <nav className="tabs" aria-label="Pages">{PAGES.map(([h, name, svg]) => <a key={h} href={`#${h}`} aria-current={h === (page === "company" ? "companies" : page) ? "page" : undefined}>{svg}{name}{h === "today" && left > 0 && <span className="count">{left}</span>}{h === "portfolio" && alerts.length > 0 && <span className="count bad">{alerts.length}</span>}</a>)}</nav>
      {p && (on ? <button className="link" onClick={() => setLogin(true)}><span>Kite<i> connected</i></span></button> : <a className="link off" href="/api/v1/kite/login"><span>Log in<i> to Kite</i></span></a>)}
      <button className="find" onClick={() => setFind(true)} aria-label="Search a company"><svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><circle cx="7" cy="7" r="4.8" /><path d="M10.600 10.600L14 14" /></svg><span>Search a company</span><kbd>Ctrl K</kbd></button></div>
      {alerts.map((x) => <div key={id(x)} role="alert" className={`alarm ${x.what}`}><div className="wrap"><p><b>{plain(x.name)} {reached(x)}</b> of {price(x.what === "stop" ? x.stop : x.target)}{x.at && istDay(x.at) === x.on ? (x.on === p!.today ? ` at ${clock(x.at)}` : ` on ${when(x.at)}`) : ` on ${short(x.on)}`}.{x.price != null ? ` It is at ${price(x.price)} now.` : x.pct != null ? ` It stood at ${pct(x.pct)} after costs.` : ""} Selling is your decision.</p>
        <a className="btn sm" href="#portfolio">Open portfolio</a><button className="btn sm" onClick={() => setSeen([...seen.slice(-50), id(x)])}>Hide</button></div></div>)}
      {hits.length > 0 && <div role="alert" className="alarm target mineprice"><div className="wrap">{hits.length > 1 ? <p><b>{hits.length} companies reached your price:</b> {hits.slice(0, 4).map((v) => `${plain(v.name)} ${price(v.level)}`).join(", ")}{hits.length > 4 && ` and ${hits.length - 4} more`}.</p>
        : <p><b>{plain(hits[0].name)} reached your price</b> of {price(hits[0].level)}{hits[0].reached_at && (istDay(hits[0].reached_at) === p?.today ? ` at ${clock(hits[0].reached_at)}` : ` on ${when(hits[0].reached_at)}`)}. {turned(hits[0])}</p>}
        <a className="btn sm" href={hits.length > 1 ? "#companies/waiting" : companyLink(hits[0].symbol)}>{hits.length > 1 ? "Look at them" : "Look at it"}</a><button className="btn sm" onClick={() => setSeen([...seen.slice(-50), ...hits.map((v) => `view:${v.id}`)])}>Hide</button></div></div>}
      {error && <div role="alert" className="alarm stop"><div className="wrap"><p><b>The app does not answer.</b> What you see may be out of date. {error}</p></div></div>}</header>
    <main>{page === "today" ? <Today part={a} /> : page === "portfolio" ? <Portfolio /> : page === "companies" ? <Companies part={a} /> : page === "company" && a && b === "report" ? <Report key={`${a}/${c}`} symbol={a} id={c} /> : page === "company" ? <Company key={a} symbol={a ?? "NIFTY 50"} /> : page === "market" ? <Market view={a} /> : page === "database" ? <Database view={a} name={b} /> : <System view={a} />}</main>
    <Dialog open={find} close={() => setFind(false)} label="Search" className="finder"><Find close={() => setFind(false)} /></Dialog>
    <Dialog open={login} close={() => setLogin(false)} label="Kite login"><div className="in"><h2>Kite is connected</h2><p>The login lasts until {when(p?.kite.expires_at)}. You log in once each trading day: before 15:00 for the list, and before 16:15 for the day's prices.{p?.priced_at && ` The newest price is from ${when(p.priced_at)}.`}</p>
      <div className="answers"><a className="btn" href="/api/v1/kite/login">Log in again</a><button className="btn go" onClick={() => setLogin(false)}>Close</button></div></div></Dialog>
    {toast && <div className="toast" role="status" key={toast.id}><span>{toast.text}</span>{toast.undo && <button onClick={() => { toast.undo!(); setToast(undefined); }}>Undo</button>}</div>}
  </LiveContext>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
