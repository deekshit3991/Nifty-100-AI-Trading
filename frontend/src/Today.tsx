import { useEffect, useRef, useState, type ReactNode } from "react";
import { clock, companyLink, day, gain, istDay, long, many, num, pct, plain, post, price, rupees, short, tone, trade, useApi, when } from "./api";
import { above, choice, isOpen, move, useBuys, verdict, weakest, type Choice, type Idea, type Near, type Order, type Page, type Reason } from "./buys";
import { BusinessLine } from "./Business";
import { DeepLine, ResearchTag } from "./Deep";
import { LiveSwitch, Ticking, useLook } from "./Live";
import { PlanChart, type Candle } from "./PlanChart";
import { LATEST, LIST, TAKEN, useLive, usePhase, useSeconds, type Phase } from "./pulse";
import { Purchases } from "./Purchases";
import { Theme, type Watch } from "./Research";
import { Badge, Card, Check, Failed, Figs, Fold, Head, Loading, Notice, Segmented, Source, Views, useSaved } from "./ui";
import { ViewForm, ViewTag, Waiting, type Kind } from "./View";
import { settled, turned, useChange, usePlaced, type View } from "./views";

const HERE: Record<Phase, string> = { off: "", early: "morning", open: "morning", list: "list", late: "list", after: "evening" };
const LABEL: Record<string, string> = { quality: "Quality", valuation: "Valuation", support: "Support", sector: "Sector", research: "Claude's research", market: "Market mood", stop: "Where it goes wrong", results: "Results are near", check: "Read first" };
const SHARE: Record<string, number> = { quality: 35, valuation: 35, support: 15, sector: 15 };
const ago = (at: string) => clock(at);

/** Which part shows: the one asked for, or the one that fits the time. */
export function Today({ part }: { part?: string }) {
  const { p } = useLive(), phase = usePhase(), { data: d, error, reload } = useBuys();
  if (!p || !phase || !d) return error ? <div className="wrap body"><Failed error={error} /></div> : <Loading />;
  const now = HERE[phase], at = part && ["morning", "list", "evening"].includes(part) ? part : now || "list";
  const tab = (key: string, name: string): [string, ReactNode] => [key === now ? "#today" : `#today/${key}`, <>{name}{key === now && <span className="live">now</span>}</>];
  const parts = <><Views label="Parts of the day" at={at === now ? "#today" : `#today/${at}`} list={[tab("morning", "Morning"), tab("list", "3 pm"), tab("evening", "Evening")]} /><span>{long(p.today)}</span></>;
  const all = { d, phase, parts, reload };
  return <>{at === "morning" ? <Morning {...all} /> : at === "evening" ? <Evening {...all} /> : <List {...all} />}{error && <div className="wrap"><Failed error={error} /></div>}</>;
}
type All = { d: Page; phase: Phase; parts: ReactNode; reload: () => void };
const Login = () => <a className="btn go" href="/api/v1/kite/login">Log in to Kite</a>;

function NearList({ list, most = 99 }: { list: Near[]; most?: number }) {
  const [all, setAll] = useState(false);
  return !list.length ? <Notice>None within 5% of a support level.</Notice> : <><ul className="near">{[...list].sort((a, b) => above(a) - above(b)).slice(0, all ? 999 : most).map((x) => <li key={x.symbol} title={x.why ?? undefined}>
  <a href={companyLink(x.symbol)}>{plain(x.name)}</a><span className="mut nw">{above(x) < .05 ? "at support" : `${num(above(x), 1)}% above`}</span></li>)}</ul>{!all && list.length > most && <p className="after"><button className="btn" onClick={() => setAll(true)}>Show all {list.length}</button></p>}</>;
}

// ---------- the list ----------
function Clock({ next }: { next: string }) {
  const at = useSeconds(), left = Math.max(0, TAKEN - Math.floor(at));
  return <div className="clock"><strong>{left ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : "15:15"}</strong><span>{left ? "left to buy at today's 15:15 price" : `has passed. A purchase now takes the first price of ${short(next)}`}</span>
    <div className="run"><i style={{ width: `${100 * Math.min(1, 1 - left / (TAKEN - LIST))}%` }} /></div><div className="ends"><span>15:00 list</span><span>15:15 price is taken</span></div></div>;
}

function List({ d, phase, parts, reload }: All) {
  const { p } = useLive(), t = d.day, late = useSeconds() >= LATEST, today = p!.today, fresh = !!t && t.date === today, due = fresh && (phase === "list" || phase === "late");
  const ideas = (d.groups ?? []).flatMap((g) => g.ideas), placed = usePlaced(), hits = placed.filter((v) => v.reached), left = ideas.filter((x) => !choice(x, d.orders) && !settled(placed.find((v) => v.symbol === x.symbol))).length, open = !!t && Date.now() < Date.parse(t.until), free = Math.max(0, d.limits.most - d.orders.filter(isOpen).length);
  const waiting = !fresh && p!.trades && (phase === "list" || phase === "late" || phase === "after"), run = p!.run;
  const places = `${many(free, "place")} of ${d.limits.most} free, about ₹${num(free * d.limits.size / 1e5, 0)} lakh.`;
  const old = t && !fresh && <p className="note">{t.live ? `This is the list given on ${long(t.date)}.` : `This is the list for ${long(t.date)}, worked out that evening from the prices at 15:00.`} {open ? `A purchase now takes the first price of ${day(istDay(t.until))}, 09:15.` : "It is closed: its prices are out of date."}</p>;
  let head: ReactNode;
  if (due) head = <Head now above={parts} title={left ? `${many(left, "company", "companies")} to decide on` : ideas.length ? "All decided for today" : "Nothing to buy today"} text={<><b>Pretend money.</b> {verdict(d.study)} You have {places}</>}><Clock next={p!.next} /></Head>;
  else if (waiting && !p!.kite.connected && !late) head = <Head above={parts} title="Log in to Kite to get today's list" text="The list needs the prices of 15:00, and those come from Kite. It can still be made until 15:25."><Login /></Head>;
  else if (waiting && !late && (p!.asked || run?.status === "running" || !run)) head = <Head above={parts} title="Today's list is being made" text={`${run?.status === "running" && run.progress ? run.progress : "It starts at 15:00"}. This takes a minute or two, and it appears here by itself.`} />;
  else if (waiting) head = <Head above={parts} title="No list at 15:00 today" text={`${run?.error ?? run?.progress ?? "The app was not running or not logged in to Kite at the time"}. The list is worked out this evening after the prices are loaded.`} />;
  else if (!t) head = <Head above={parts} title="No list yet" text={d.loading ? `${num(d.loading.loaded, 0)} of ${num(d.loading.total, 0)} companies have results so far. The first list appears by itself when the scores are ready.` : undefined} />;
  else head = <Head above={parts} title={fresh ? ideas.length ? left ? `${left} of ${many(ideas.length, "company", "companies")} undecided` : "All decided for today" : "Nothing to buy today" : p!.trades ? "The list comes at 15:00" : "No trading today"}
    text={<><b>Pretend money.</b> {verdict(d.study)} {fresh ? `Today's price of 15:15 has passed, so a purchase now takes the first price of ${short(p!.next)}.` : p!.trades ? `You have ${places}` : `The next list comes on ${long(p!.next)} at 15:00.`}</>}>
    {!fresh && p!.trades && !p!.kite.connected && <Login />}</Head>;
  return <>{head}<div className="wrap body">{old}{t && (ideas.length ? <Review key={t.date + t.live} d={d} ideas={ideas} open={open} fresh={fresh} reload={reload} /> : <div className="stack top"><Notice>No company met every rule on {day(t.date)}. {t.companies} are good enough and cheap enough, but none of them turned up from support by 15:00.</Notice>{hits.length > 0 && <Card title="Reached your price" action="Have another look"><Waiting list={hits} /></Card>}<Card title="Close to support" action="Good companies at an attractive price"><NearList list={t.near} /></Card></div>)}
    {t && <Background d={d} />}</div></>;
}

function Review({ d, ideas, open, fresh, reload }: { d: Page; ideas: Idea[]; open: boolean; fresh: boolean; reload: () => void }) {
  const { say, renewViews } = useLive(), views = usePlaced(), of = (v: Idea) => views.find((w) => w.symbol === v.symbol), [form, setForm] = useState<{ id: number; kind: Kind }>(), [index, setIndex] = useSaved("buys-index", false), [sel, setSel] = useState<number>(), [shown, show] = useState(false), [busy, setBusy] = useState(false), box = useRef<HTMLDivElement>(null);
  const groups = (d.groups ?? []).map((g) => ({ ...g, ideas: g.ideas.filter((x) => !index || x.index_ok) })).filter((g) => g.ideas.length), seen = groups.flatMap((g) => g.ideas);
  const x = seen.find((v) => v.id === sel) ?? [...seen].sort((a, b) => Number(!!of(b)?.reached) - Number(!!of(a)?.reached) || Number(!!choice(a, d.orders) || settled(of(a))) - Number(!!choice(b, d.orders) || settled(of(b))) || b.conviction - a.conviction)[0], at = seen.indexOf(x);
  useEffect(() => { if (sel == null && x) setSel(x.id); }, [sel, x]);  // stay on a company after deciding on it
  const pick = (id: number) => { setSel(id); show(true); const y = box.current?.getBoundingClientRect().top ?? 0; if (y < 0 || innerWidth <= 860) scrollTo(0, scrollY + y - 70); };
  const decide = async (v: Idea, what: "approve" | "undo", quantity = v.quantity) => {
    if (busy) return;
    setBusy(true);
    try {
      const mine = d.orders.find((o) => o.idea_id === v.id && isOpen(o));
      if (what === "undo") { await post(`buys/orders/${mine!.id}/undo`); say(`${v.symbol} is open again`); }
      else {
        const done = await post<{ id: number }>(`buys/${v.id}/approve`, { quantity });
        say(`${v.symbol}: ${num(quantity, 0)} shares approved`, async () => { try { await post(`buys/orders/${done.id}/undo`); } catch (e) { say((e as Error).message); } reload(); void renewViews(); });
      }
    } catch (e) { say((e as Error).message); }
    setBusy(false); reload(); void renewViews();
  };
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey || e.repeat || !x || (e.target as HTMLElement).closest("input,select,textarea,dialog,figure")) return;
      const step = { j: 1, k: -1 }[e.key];
      if (step) pick(seen[(at + step + seen.length) % seen.length].id);
      if (choice(x, d.orders)) return;
      if (e.key === "w" || e.key === "n") { e.preventDefault(); setForm({ id: x.id, kind: e.key === "w" ? "wait" : "no" }); }
      if (e.key === "a" && open && !settled(of(x)) && form?.id !== x.id) void decide(x, "approve");
    };
    addEventListener("keydown", key);
    return () => removeEventListener("keydown", key);
  });
  const next = seen.slice(at + 1).concat(seen.slice(0, at)).find((v) => !choice(v, d.orders) && !settled(of(v)));
  const hits = views.filter((w) => w.reached), waits = views.filter((w) => w.kind === "wait" && !w.reached);
  return <div className={`review${shown ? " open" : ""}`} ref={box}><aside className="queue">
    <Check on={index} set={setIndex}>Only where the sector index is at support too</Check>
    {hits.length > 0 && <section className="hits"><h3>Reached your price</h3>{hits.map((w) => { const v = seen.find((i) => i.symbol === w.symbol), inner = <><b>₹</b><strong>{plain(w.name)}</strong><span /><small>Yours {price(w.level)}, now {price(w.now)}{w.since === "at" ? ". Not turned up yet" : w.since === "through" ? ". It did not hold" : ""}{w.note && <><br />“{w.note}”</>}</small></>;
      return v ? <button key={w.id} className="cand hit" aria-current={v === x} onClick={() => pick(v.id)}>{inner}</button> : <a key={w.id} className="cand hit" href={companyLink(w.symbol)}>{inner}</a>; })}</section>}
    {groups.map((g) => ({ ...g, ideas: g.ideas.filter((v) => !of(v)?.reached) })).filter((g) => g.ideas.length).map((g) => <section key={g.industry}><h3>{trade(g.industry)}</h3>{g.ideas.map((v) => { const c = choice(v, d.orders), p = v.now?.price ?? v.price, up = 100 * (p / v.facts.levels[0].high - 1), under = p < v.facts.levels[0].low;
      return <button key={v.id} className={`cand${of(v) ? " seen" : ""}`} aria-current={v === x} onClick={() => pick(v.id)}><b>{num(v.conviction, 0)}</b><strong>{plain(v.name)}</strong>{c ? <Badge tone="good">{c === "yes" ? "Approved" : "You hold it"}</Badge> : <span />}
        <small>{price(p)}, {under ? "below support" : up < .05 ? "at support" : `${num(up, 1)}% above support`}</small><span className="said">{of(v) && <><ViewTag v={of(v)} /> </>}<ResearchTag symbol={v.symbol} /></span></button>; })}</section>)}
    {!seen.length && <Notice>None with this filter. {many(ideas.length, "company is", "companies are")} at support, but their sector indices are not.</Notice>}
    <details className="near"><summary>{d.day!.near.length} more are close to support</summary><NearList list={d.day!.near} /></details>
    {waits.length > 0 && <details className="near" open><summary>You wait for {many(waits.length, "price")}</summary><Waiting list={waits} /><p className="after"><a href="#companies/waiting">See and change them</a></p></details>}
    <p className="mut s keys"><kbd>J</kbd> <kbd>K</kbd> next and previous, <kbd>A</kbd> approve, <kbd>W</kbd> wait for a price, <kbd>N</kbd> not interested</p></aside>
    {x && <Case key={x.id} x={x} d={d} open={open} fresh={fresh} busy={busy} next={next !== x ? next : undefined} back={() => { show(false); scrollTo(0, 0); }} pick={pick} decide={decide} view={of(x)} form={form?.id === x.id ? form.kind : undefined} setForm={(kind) => setForm(kind && { id: x.id, kind })} />}</div>;
}

const trim = (t: string): ReactNode => { const x = t.replace(/(quality|valuation) score \d+ of 100[,.] ?/, ""), k = x.indexOf(": "); return k > 0 && k < 24 ? <><b>{x.slice(0, k)}.</b> {x.charAt(k + 2).toUpperCase() + x.slice(k + 3)}</> : x; };
const TABS = ["Weekly", "Daily", "15 minutes"] as const;

function Case({ x, d, open, fresh, busy, next, back, pick, decide, view, form, setForm }: { view?: View; form?: Kind; setForm: (k?: Kind) => void; x: Idea; d: Page; open: boolean; fresh: boolean; busy: boolean; next?: Idea; back: () => void; pick: (id: number) => void; decide: (x: Idea, what: "approve" | "undo", quantity?: number) => void }) {
  const [q, setQ] = useState(x.quantity), [tab, setTab] = useSaved<(typeof TABS)[number]>("case-chart", "Daily"), { data: c, error } = useApi<{ days: { from: string; o: number; h: number; l: number; c: number }[]; weeks: { from: string; to: string; o: number; h: number; l: number; c: number }[]; quarters: Candle[] }>(`buys/${x.id}/charts`);
  const done: Choice = choice(x, d.orders), order = d.orders.find((o) => o.idea_id === x.id && isOpen(o)), others = d.orders.filter((o) => isOpen(o) && o.symbol !== x.symbol), same = others.filter((o) => o.industry === x.industry).length, full = others.length >= d.limits.most, crowded = same >= d.limits.sector;
  const cost = q * x.price, most = Math.floor(1e6 / x.price), live = useLook(x.symbol), now = live.look ?? x.now, since = now && Date.parse(now.at) > Date.parse(x.given_at) ? 100 * (now.price / x.price - 1) : null, today = now?.close ? 100 * (now.price / now.close - 1) : null;
  const set = (v: number) => setQ(Math.max(1, Math.min(most, Math.round(v) || 1)));
  const { end } = useChange(), [draft, setDraft] = useState<number | null>(null), deep = useApi<{ zones: { low: number; high: number }[] }>(`instruments/${encodeURIComponent(x.symbol)}/deep`).data, mine = draft ?? (view?.kind === "wait" ? view.level : null), kept = settled(view);
  const picks = (deep?.zones ?? []).filter((z) => z.high < x.facts.levels[0].low * .995).map((z) => ({ price: Math.round(z.high), text: "next support" })), page = useRef<HTMLElement>(null);
  useEffect(() => {  // choosing a price: the chart comes to stand right above the form, so that your line can be seen moving
    if (form !== "wait") return;
    const f = requestAnimationFrame(() => { const plot = page.current?.querySelector(".plot"), bar = page.current?.querySelector(".decide"); if (plot && bar) scrollBy({ top: plot.getBoundingClientRect().bottom - (innerHeight - bar.getBoundingClientRect().height) + 8, behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); });
    return () => cancelAnimationFrame(f);
  }, [form]);
  const level = x.facts.levels.find((l) => l.chart === (tab === "Weekly" ? "week" : "day")) ?? x.facts.levels[0], minutes = tab === "15 minutes";
  const rows: Candle[] = !c ? [] : tab === "Weekly" ? c.weeks.map((v) => [v.from, v.o, v.h, v.l, v.c]) : minutes ? c.quarters : c.days.map((v) => [v.from, v.o, v.h, v.l, v.c]), find = (t: string) => rows.findLastIndex((r) => r[0].slice(0, 10) <= t);
  const reason = (k: string) => x.reasons.for.find((r) => r.kind === k) ?? (k === "sector" ? x.reasons.against.find((r) => r.kind === k) : undefined), more = x.reasons.for.filter((r) => !(r.kind in SHARE));
  const said = (r: Reason) => <>{r.text} <Source url={r.url}>Filing</Source></>;
  return <article ref={page} className="case" aria-label={x.name}><button className="plain back" onClick={back}>Back to the list</button>
    <header><div><h2>{plain(x.name)}</h2><p className="mut"><a href={companyLink(x.symbol)}>{x.symbol}</a>, {trade(x.industry)}{x.large ? "" : ", outside the Nifty 100"}{x.first ? `. On the list since ${short(x.first)}` : ""}</p></div>
      <div><div className="price"><Ticking value={now?.price ?? x.price} /></div><p className="r s">{now ? <><span className={tone(today)}>{pct(today)}</span> <span className="mut">{istDay(now.at) === d.today ? `today, ${ago(now.at)}` : when(now.at)}</span></> : <span className="mut">at 15:00</span>}</p><LiveSwitch l={live} /></div></header>
    {view?.reached && <p className="note hitnote"><b>It reached your price of {price(view.level)}</b> on {when(view.reached_at)}. {turned(view, now?.price ?? view.now)} You set it on {short(istDay(view.at))}, when it stood at {price(view.price)}.{view.note && <> You wrote: “{view.note}”</>}</p>}
    {view && kept && <p className="note"><b>{view.kind === "wait" ? `You are waiting for ${price(view.level)}` : "You were not interested"}</b>{` since ${short(istDay(view.at))}. `}{view.why.map((w) => `${w}. `)}{view.note && <>“{view.note}”</>}</p>}
    {x.reasons.lead && <p className="lead">{x.reasons.lead}</p>}
    <BusinessLine symbol={x.symbol} name={x.name} />
    <DeepLine symbol={x.symbol} name={x.name} />
    {since != null && Math.abs(since) >= .5 && <p className="note">Since 15:00 the price has moved {pct(since)}, from {price(x.price)}.</p>}
    <div className="charthead"><Segmented label="Chart" options={TABS} value={tab} onChange={setTab} /><span className="mut s">Blue is the support level. Circles mark where the price turned.</span></div>
    {!c ? <div className="hold">{error ? <Failed error={error} /> : <Notice>Loading the chart…</Notice>}</div> : <PlanChart name={`${tab} chart of ${x.name}`} rows={rows} near={minutes} mine={minutes ? null : mine} plan={{ entry: x.price, stop: x.stop, target: x.target }} bands={level ? [{ low: level.low, high: level.high, from: minutes ? 0 : find(level.turns[0].from) }] : []}
      turns={minutes || !level ? [] : level.turns.map((t) => ({ i: find(t.from), p: t.price }))} label={(t) => (minutes ? `${short(t)}, ${t.slice(11, 16)}` : tab === "Weekly" ? `week of ${day(t)}` : day(t))} tick={(t) => (minutes ? short(t) : day(t).split(" ").slice(1).join(" "))} />}
    <div className="sides"><section><h2>Why buy</h2><ul className="why">{Object.keys(SHARE).map((k) => { const r = reason(k); return r && <li key={k}><div className="pt">{num(x.facts.points[k], 0)}<small>{LABEL[k]}<br />{SHARE[k]}% share</small></div><div>{trim(r.text)}</div></li>; })}
      {more.map((r, n) => <li key={n}><div className="pt sm"><small>{LABEL[r.kind] ?? r.kind}</small></div><div>{said(r)}</div></li>)}</ul>
      <p className="mut s">Together {num(x.base, 0)} points{x.research ? `, and ${x.research > 0 ? "+" : "−"}${num(Math.abs(x.research), 0)} for Claude's research` : ""}. They set the order of the list and have no proven link with returns.</p></section>
      <section><h2>What speaks against it</h2><ul className="but">{x.reasons.against.filter((r) => r !== reason("sector")).map((r, n) => <li key={n}><b>{LABEL[r.kind] ?? r.kind}</b>{said(r)}</li>)}</ul></section></div>
    <div className={`decide${form ? " asking" : ""}`}>{form && !done ? <ViewForm key={form} of={{ symbol: x.symbol, name: x.name, now: now?.price ?? x.price, picks }} start={form} close={() => setForm()} draw={setDraft} />
      : view && kept && !done ? <><div className="sum"><b>{view.kind === "wait" ? `Waiting for ${price(view.level)}` : "Not interested"}</b><br /><span className="mut">{view.kind === "wait" ? `${num(view.away, 1)}% to go. You are told when it gets there.` : "Kept for you to read. It changes nothing else."}</span></div><button className="btn" onClick={() => setForm(view.kind)}>Change</button><button className="btn" onClick={() => end(x.symbol, `${plain(x.name)} is open again`)}>Undo</button>{next && <button className="btn go" onClick={() => pick(next.id)}>Next: {next.symbol}</button>}</>
      : !open ? <><div className="sum"><b>{done === "yes" ? "Bought" : done === "held" ? "You hold this company" : "No decision"}</b><br /><span className="mut">This list is closed. The next one comes at 15:00.</span></div>{!done && <><button className="btn" onClick={() => setForm("no")}>Not interested</button><button className="btn" onClick={() => setForm("wait")}>Wait for a lower price</button></>}</>
      : done ? <><div className="sum"><b>{done === "yes" ? `Approved: ${num(order!.quantity, 0)} shares` : "You hold this company"}</b><br /><span className="mut">{done === "yes" ? order!.entry ? `Bought at ${price(order!.entry)}.` : `Takes the first price after ${clock(order!.approved_at)}.` : "From an earlier list."}</span></div>
        {order?.status === "waiting" && <button className="btn" disabled={busy} onClick={() => decide(x, "undo")}>Undo</button>}{next ? <button className="btn go" onClick={() => pick(next.id)}>Next: {next.symbol}</button> : <a className="btn go" href="#portfolio">See your portfolio</a>}</>
      : <>{(full || crowded) && <p className="note warn">{full ? `All ${d.limits.most} places are taken. Sell something first, or leave this one.` : `You already have ${same} purchases in ${trade(x.industry)}, and your limit is ${d.limits.sector}. One bad week there would hit all of them.`}</p>}
        <div className="step"><button onClick={() => set(q - 1)} aria-label="One share less">−</button><input inputMode="numeric" value={q} aria-label="Shares" onChange={(e) => set(Number(e.target.value.replace(/\D/g, "")))} /><button onClick={() => set(q + 1)} aria-label="One share more">+</button></div>
        <div className="sum"><b>{rupees(cost)}</b><br /><span className="mut">About {rupees(cost * .1)} lost at the stop</span></div><button className="btn" onClick={() => setForm("no")}>Not interested</button><button className="btn" onClick={() => setForm("wait")}>{view?.reached ? "Wait for less" : "Wait for a lower price"}</button>
        <button className="btn go" disabled={busy || full} onClick={() => decide(x, "approve", q)}>{crowded && !full ? "Approve anyway" : fresh ? "Approve purchase" : "Approve"}</button></>}</div></article>;
}

/** What was known about the market and the research when the list was made. */
function Background({ d }: { d: Page }) {
  const b = d.day!.background, mine = d.orders.filter(isOpen).map((o) => o.symbol);
  return <Fold title="The market and the research behind this list" note={b.market?.score != null ? `Market mood ${num(b.market.score, 0)} of 100` : undefined}>
    {b.research?.summary ? <p className="read">{b.research.summary}</p> : <Notice>No research file in the last week.</Notice>}{b.themes.map((t) => <Theme key={t.theme} t={t as Watch} mine={mine} />)}
    <Notice>{b.research && `Claude's research of ${day(b.research.date)}. It covers filings of the Nifty 100 only. `}It moves a company by at most 15 points. The market mood moves nothing: it did not predict returns in our tests.</Notice></Fold>;
}

// ---------- morning ----------
function Morning({ d, phase, parts }: All) {
  const { p } = useLive(), mine = weakest(d.orders.filter((o) => o.status === "held" || o.status === "selling")), names = d.orders.filter(isOpen).map((o) => o.symbol), low = mine.find((o) => (move(o) ?? -99) > -10 && !o.touched), research = useApi<{ run: { run_date: string; watch: Watch[] } | null }>("research", 300000);
  const hits = (t: Watch) => t.symbols.filter((s) => names.includes(s)).length, watch = [...(research.data?.run?.watch ?? [])].sort((a, b) => hits(b) - hits(a)).slice(0, 3), on = p!.kite.connected, over = phase === "list" || phase === "late" || phase === "after";
  const live = !!mine.length && mine.every((o) => o.at), waits = usePlaced().filter((v) => v.kind === "wait");
  return <><Head above={parts} title={phase === "off" ? "No trading today" : over ? "This morning is over" : "Nothing to buy until 15:00"} text={phase === "off" ? `The next list comes on ${long(p!.next)} at 15:00.` : over ? "Today's list is on the next tab." : on ? "Kite is connected. The list comes at 15:00, and you then have 15 minutes to decide." : "Log in to Kite before then. Without it there are no prices, and no list can be made today."}>
    {on || phase === "off" || over ? <Figs list={[["Next list", over || phase === "off" ? short(p!.next) : "15:00"], ["Places free", `${Math.max(0, d.limits.most - names.length)} of ${d.limits.most}`]]} /> : <Login />}</Head>
    <div className="wrap body stack"><Card title="Your purchases, weakest first" action={mine.length ? live ? `Prices of ${ago(mine[0].at!)}` : "Prices of the last close" : undefined}>{mine.length ? <><Purchases orders={mine} />
      {low && <p className="note">{plain(low.name)} is closest to its stop: {move(low)! < 0 ? `down ${num(-move(low)!, 1)}% of the 10% you allow` : "and still above what you paid"}.</p>}</> : <p className="empty">You hold nothing yet. {phase === "off" || over ? "" : "The first purchase can come from today's list."}</p>}</Card>
      <div className="two"><Card title="From the research" action={research.data?.run ? `${day(research.data.run.run_date)}. What touches your purchases comes first` : undefined}>{watch.map((t) => <Theme key={t.theme} t={t} mine={names} />)}{research.data && !watch.length && <Notice>No themes in the newest file.</Notice>}<p className="after"><a href="#market/research">Read the full briefing</a></p></Card>
        <div className="stack"><Card title="Waiting for your price" action="Nearest first"><Waiting list={waits} />{waits.length > 0 && <p className="after"><a href="#companies/waiting">See and change them</a></p>}</Card>
          <Card title="May reach the list" action="Good companies close to support"><NearList list={d.day?.near ?? []} most={10} /></Card></div></div></div></>;
}

// ---------- evening ----------
const CHOICE: Record<string, [string, "good" | "idle" | "warning"]> = { yes: ["Bought", "good"], no: ["Passed on", "idle"], held: ["Held already", "good"], none: ["No decision", "warning"] };
function Evening({ d, phase, parts }: All) {
  const { p } = useLive(), placed = usePlaced(), t = d.day, fresh = t?.date === p!.today, ideas = (d.groups ?? []).flatMap((g) => g.ideas).sort((a, b) => b.conviction - a.conviction), mine = d.orders.filter(isOpen), priced = mine.filter((o) => o.profit != null), total = priced.reduce((a, o) => a + o.profit!, 0);
  const got = fresh ? ideas.filter((x) => choice(x, d.orders) === "yes").length : 0, n = p!.nifty, closed = n && istDay(n.at) === p!.today, early = p!.trades && phase !== "after";
  return <><Head above={parts} title={early ? "The evening has not come yet" : phase === "off" ? "No trading today" : !fresh ? "No list today" : got ? `You bought ${many(got, "company", "companies")} today` : "You bought nothing today"}
    text={early ? "This page fills in after the close at 15:30. Below is how things stand now." : <>{closed && n.close ? `The Nifty 50 ended at ${num(n.price, 0)}, ${pct(100 * (n.price / n.close - 1), 2)}. ` : ""}The next list comes on {long(p!.next)} at 15:00.</>}>
    <Figs list={[["All purchases, after costs", priced.length ? gain(total) : "–", tone(total, 0)]]} /></Head>
    <div className="wrap body stack">{!early && !p!.kite.connected && <p className="note warn">Kite is logged out. The day's prices are loaded at 16:15 and need the login. <a href="/api/v1/kite/login">Log in to Kite</a></p>}
      {t && <Card title={fresh ? "Today's list and what you did" : `The list of ${day(t.date)}`} action={fresh && !ideas.some((x) => x.entry) ? "The 15:15 prices come in after 16:15" : undefined}>{!ideas.length ? <Notice>Nobody was on it.</Notice> : <><div className="scroll"><table><thead><tr><th>Company</th><th>Your decision</th><th className="n">At 15:00</th><th className="n">At 15:15</th><th className="n">Last price</th><th className="n">Since 15:15</th></tr></thead>
        <tbody>{ideas.map((x) => { const pick = choice(x, d.orders), mark = pick ? undefined : placed.find((v) => v.symbol === x.symbol), c = CHOICE[pick ?? (x.skipped_at ? "no" : "none")], last = x.now?.price ?? x.exit, m = last && (x.entry ?? x.price) ? 100 * (last / (x.entry ?? x.price) - 1) : null, o = d.orders.find((v) => v.idea_id === x.id && isOpen(v));
          return <tr key={x.id}><td><a href={companyLink(x.symbol)}>{plain(x.name)}</a></td><td>{mark ? <ViewTag v={mark} /> : <Badge tone={c[1]}>{c[0]}{o ? ` ${num(o.quantity, 0)}` : ""}</Badge>}</td><td className="n">{price(x.price)}</td><td className="n">{price(x.entry)}</td><td className="n">{price(last)}</td><td className={`n ${tone(m)}`}>{x.entry ? pct(m) : "–"}</td></tr>; })}</tbody></table></div>
        <p className="mut s after">Every recommendation is followed to its stop or target, bought or not, so your choices can be compared with the list later.</p></>}</Card>}
      <Card title="Your purchases" action="Weakest first">{mine.length ? <><Purchases orders={mine} /><p className="after"><a href="#portfolio">Sell or review in Portfolio</a></p></> : <p className="empty">You hold nothing.</p>}</Card></div></>;
}

export type { Order };
