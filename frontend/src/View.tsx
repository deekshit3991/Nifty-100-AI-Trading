import { useEffect, useState } from "react";
import { companyLink, day, istDay, num, pct, plain, price, short, tone, when } from "./api";
import { Badge, Dialog, Failed, Notice } from "./ui";
import { turned, useChange, useView, useViews, zone, type View } from "./views";

export type Pick = { price: number; text: string };
export type Subject = { symbol: string; name: string; now: number | null; picks?: Pick[] };
export type Kind = View["kind"];
const REASONS = ["Price still too high", "Too much debt", "Growth is slowing", "I don't trust the promoter", "I don't understand the business", "Enough of this sector already", "Chart looks weak"];
const tidy = (v: number) => (v >= 1000 ? Math.round(v / 5) * 5 : v >= 100 ? Math.round(v) : Math.round(v * 10) / 10);

export const ViewTag = ({ v }: { v?: View }) => (!v ? null : v.kind === "no" ? <Badge tone="idle">Not interested</Badge> : <Badge tone={v.reached ? "good" : "blue"}>{v.reached ? "Reached" : "Waiting for"} {price(v.level)}</Badge>);

/** Two answers to "why not now?". The first is followed, the second is only kept. */
export function ViewForm({ of, start, close, draw }: { of: Subject; start?: Kind; close: () => void; draw?: (level: number | null) => void }) {
  const { save } = useChange(), old = useView(of.symbol), [kind, setKind] = useState<Kind>(start ?? old?.kind ?? "wait"), now = of.now;
  const picks: Pick[] = [...(of.picks ?? []).filter((p) => now && p.price < now * .997).slice(0, 2), ...(now ? [{ price: tidy(now * .95), text: "5% lower" }, { price: tidy(now * .9), text: "10% lower" }] : [])];
  const [text, setText] = useState(old?.level && !old.reached ? String(Math.round(old.level * 100) / 100) : picks[0] ? String(picks[0].price) : ""), [note, setNote] = useState(old?.note ?? ""), [why, setWhy] = useState<string[]>(old?.why ?? []), [busy, setBusy] = useState(false), [error, setError] = useState<string>();
  const level = Number(text.replace(/,/g, "")) || null, low = level && now ? 100 * (level / now - 1) : null, fault = !level ? "Enter a price." : now && level >= now ? `It is already at or below that: ${price(now)} now. Enter a lower price.` : now && level < now * .4 ? "That is more than 60% lower. Check the number." : null, wait = kind === "wait";
  useEffect(() => { draw?.(wait && !fault ? level : null); return () => draw?.(null); }, [wait, level, fault]);  // eslint-disable-line
  const go = async () => {
    setBusy(true); setError(undefined);
    try { await save(of.symbol, { kind, level: wait ? level : null, why: wait ? [] : why, note: note.trim() }, wait ? `${plain(of.name)}: waiting for ${price(level)}` : `${plain(of.name)}: noted as not interested`); close(); } catch (e) { setError((e as Error).message); setBusy(false); }
  };
  return <form className="vform" onSubmit={(e) => { e.preventDefault(); if (!busy && (!wait || !fault)) void go(); }}>
    <div className="vkind" role="group" aria-label="Your view"><button type="button" aria-pressed={wait} onClick={() => setKind("wait")}><b>Wait for a lower price</b><span>The app watches it and tells you</span></button>
      <button type="button" aria-pressed={!wait} onClick={() => setKind("no")}><b>Not interested</b><span>A note for yourself, nothing more</span></button></div>
    {wait ? <div className="vwait"><label className="vprice"><span>Tell me at</span><span className="rupee"><i>₹</i><input inputMode="decimal" value={text} aria-invalid={!!fault} onChange={(e) => setText(e.target.value.replace(/[^\d.,]/g, ""))} /></span></label>
      <div className="vpicks">{picks.map((p) => <button type="button" key={p.text + p.price} className="chip" aria-pressed={p.price === level} onClick={() => setText(String(p.price))}><b>{price(p.price)}</b> {p.text}</button>)}</div>
      <p className={`vsay ${fault ? "down" : ""}`}>{fault ?? <>{low != null && <><b>{num(-low, 1)}% below</b> the price now. </>}Watched as your support, {price(zone(level!).low)} to {price(level)}.</>}</p></div>
      : <div className="vpicks why" role="group" aria-label="Reasons">{[...REASONS, ...why.filter((x) => !REASONS.includes(x))].map((r) => <button type="button" key={r} className="chip" aria-pressed={why.includes(r)} onClick={() => setWhy(why.includes(r) ? why.filter((x) => x !== r) : [...why, r])}>{r}</button>)}</div>}
    <label className="vnote"><span>{wait ? "Why this price? (optional)" : "How did you decide it was not worth the risk?"}</span><textarea rows={2} maxLength={2000} value={note} onChange={(e) => setNote(e.target.value)} placeholder={wait ? "" : "In your own words, for when you look back"} /></label>
    <Failed error={error} /><div className="answers"><button type="button" className="btn" onClick={close}>Cancel</button><button className="btn go" disabled={busy || wait && !!fault}>{wait ? level && !fault ? `Watch ${price(level)}` : "Watch this price" : "Save note"}</button></div>
  </form>;
}

export function ViewDialog({ of, close }: { of?: Subject & { start?: Kind }; close: () => void }) {
  return <Dialog open={!!of} close={close} label="Your view"><div className="in">{of && <><header><h2>{plain(of.name)}</h2><span className="mut">{price(of.now)} now</span></header><ViewForm of={of} start={of.start} close={close} /></>}</div></Dialog>;
}

/** How far the price has come from where it stood when you set your level. */
export function Way({ v }: { v: View }) {
  if (v.now == null || !v.level) return null;
  const from = Math.max(v.price ?? v.now, v.now, v.level * 1.02), at = Math.max(0, Math.min(1, (from - v.now) / (from - v.level)));
  return <div className={`way${v.reached ? " there" : ""}`} role="img" aria-label={`${price(v.now)} now, your price is ${price(v.level)}`}><i style={{ width: `${at * 100}%` }} /><b style={{ left: `${at * 100}%` }} /></div>;
}

/** When the price was reached and what it did since. */
export const Since = ({ v }: { v: View }) => <>Reached {when(v.reached_at)}. {turned(v)}</>;

/** On a company's page. */
export function ViewCard({ of }: { of: Subject }) {
  const { end } = useChange(), v = useView(of.symbol), old = useViews().filter((x) => x.symbol === of.symbol && x.ended_at), [on, set] = useState(false), [start, setStart] = useState<Kind>(), open = (k?: Kind) => { setStart(k); set(true); }, now = v?.now ?? of.now;
  return <section className={`sec yours${v?.reached ? " there" : ""}`}><header><h2>Your view</h2>{v && <div className="mut s">{day(istDay(v.at))}</div>}</header>
    {!v ? <div className="vnone"><p>Not buying it now? Say why, so you can find it later.</p><div className="acts"><button className="btn" onClick={() => open("wait")}>Wait for a lower price</button><button className="btn" onClick={() => open("no")}>Not interested</button></div></div>
      : <div className="vhave"><div>{v.kind === "wait" ? <><p className="vbig">{v.reached ? <>Reached your price of {price(v.level)}</> : <>Waiting for {price(v.level)}</>}</p><Way v={v} /><p className="mut s">{v.reached ? <><Since v={v} /> Have another look, then decide.</> : `${price(now)} now, ${num(v.away, 1)}% above your price. You are told as soon as it gets there.`}</p></>
        : <><p className="vbig">Not interested</p>{v.why.length > 0 && <p className="tags wrapt">{v.why.map((w) => <Badge key={w} tone="idle">{w}</Badge>)}</p>}</>}
        {v.note && <blockquote>{v.note}</blockquote>}</div>
        <div className="acts"><button className="btn" onClick={() => open()}>{v.reached ? "Set a lower price" : "Change"}</button><button className="btn" onClick={() => end(of.symbol, `${plain(of.name)}: view removed`)}>{v.kind === "wait" ? "Stop waiting" : "Remove"}</button></div></div>}
    {old.length > 0 && <details className="more"><summary>Earlier views ({old.length})</summary><ul className="rows">{old.map((x) => <li key={x.id} className="pairrow"><span>{x.kind === "wait" ? `Waited for ${price(x.level)}${x.reached_at ? `, reached ${short(istDay(x.reached_at))}` : ""}` : ["Not interested", ...x.why].join(". ")}{x.ended_how === "bought" && ". Then bought"}{x.note && `. ${x.note}`}</span><span className="mut s nw">{day(istDay(x.at))}</span></li>)}</ul></details>}
    <ViewDialog of={on ? { ...of, start } : undefined} close={() => set(false)} /></section>;
}

/** In the table of companies. */
export const ViewCell = ({ v, open, name, alone }: { v?: View; open: () => void; name: string; alone?: boolean }) => <button className={`vcell${v ? " has" : ""}`} aria-label={`Your view on ${plain(name)}`} onClick={open} title={v?.note || undefined}>{!v ? alone ? "Your view" : "Add" : v.kind === "no" ? "Not interested" : <>{v.reached ? "Reached " : ""}{price(v.level)}<small>{v.reached ? "your price" : `${num(v.away, 1)}% to go`}</small></>}</button>;

/** The companies you wait for, nearest first. */
export function Waiting({ list, change }: { list: View[]; change?: (v: View) => void }) {
  const { end } = useChange();
  if (!list.length) return <Notice>You are not waiting for any price. Open a company and choose "Wait for a lower price".</Notice>;
  return <ul className="vlist">{list.map((v) => <li key={v.id} className={v.reached ? "there" : ""}><div className="vname"><a href={companyLink(v.symbol)}>{plain(v.name)}</a>{change && v.reached && <p className="mut s"><Since v={v} /></p>}{(change || v.reached) && v.note && <p className="mut s">{v.note}</p>}</div>
    <div className="vway"><Way v={v} /><div className="ends"><span>{price(v.now)} now</span><b>{price(v.level)}</b></div></div>
    <div className="vaway">{v.reached ? <Badge tone="good">Reached</Badge> : <><b>{num(v.away, 1)}%</b><small>to go</small></>}</div>
    {change && <div className="acts"><button className="btn sm" onClick={() => change(v)}>Change</button><button className="btn sm" onClick={() => end(v.symbol, `${plain(v.name)}: no longer waiting`)}>Stop</button></div>}</li>)}</ul>;
}

/** The companies you turned down. Nothing is worked out from this. */
export function Passed({ list, change }: { list: View[]; change: (v: View) => void }) {
  if (!list.length) return <Notice>Nothing here yet. When you choose "Not interested" on a company, your reason is kept here.</Notice>;
  return <ul className="vcards">{list.map((v) => { const m = v.price && v.now ? 100 * (v.now / v.price - 1) : null; return <li key={v.id}><header><a href={companyLink(v.symbol)}>{plain(v.name)}</a><span className="mut s">{short(istDay(v.at))}</span></header>
    {v.why.length > 0 && <p className="tags wrapt">{v.why.map((w) => <Badge key={w} tone="idle">{w}</Badge>)}</p>}{v.note && <blockquote>{v.note}</blockquote>}
    <footer><span className="mut s">{v.price ? <>{price(v.price)} then, {price(v.now)} now <span className={tone(m)}>{pct(m)}</span></> : <>{price(v.now)} now</>}</span><button className="btn sm" onClick={() => change(v)}>Change</button></footer></li>; })}</ul>;
}
