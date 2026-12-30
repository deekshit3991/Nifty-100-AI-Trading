import { useState } from "react";
import { clock, companyLink, day, gain, istDay, num, pct, plain, post, price, short, tone } from "./api";
import { move, weakest, type Order } from "./buys";
import { reportLink, ResearchTag } from "./Deep";
import { useLive } from "./pulse";
import { Dialog, Runway } from "./ui";

const touched = (o: Order) => o.touched && `${o.touched === "stop" ? "Fell to your stop" : "Reached the target"} on ${short(o.touched_on)}${o.touched_at && istDay(o.touched_at) === o.touched_on ? `, ${clock(o.touched_at)}` : ""}`;

/** Your open purchases on the way between stop and target. Without `done` they can only be looked at. */
export function Purchases({ orders, done }: { orders: Order[]; done?: () => void }) {
  const { say, research } = useLive(), [asked, ask] = useState<Order>(), [busy, setBusy] = useState(false);
  const act = async (o: Order, what: "sell" | "undo", words: string) => {
    setBusy(true);
    try { await post(`buys/orders/${o.id}/${what}`); say(words); } catch (e) { say((e as Error).message); }
    setBusy(false); ask(undefined); done?.();
  };
  return <div className={done ? "" : "look"}>
    <div className="axis10"><span /><div><span className="down">Stop −10%</span><span>Bought</span><span className="up">Target +10%</span></div><span className="r">Now</span><span className="r">After costs</span>{done && <span />}</div>
    <ul className="rows">{weakest(orders).map((o) => { const m = move(o), found = research?.find((r) => r.symbol === o.symbol)?.report; return <li key={o.id} className="run10">
      <div><a className="name" href={companyLink(o.symbol)}>{plain(o.name)}</a><div className="s mut">{num(o.quantity, 0)} {o.entry ? `at ${price(o.entry)}, ${short(istDay(o.bought_at!))}` : "shares"}</div>
        {o.touched && <span className={`tag ${o.touched === "stop" ? "bad" : "yes"}`}>{touched(o)}</span>}{found && <a className="s found10" href={reportLink(o.symbol)}>{o.touched === "target" && !found.outdated ? <span className="tag blue">Research at +10%: {found.at_gain}</span> : <ResearchTag symbol={o.symbol} />}</a>}{o.status === "selling" && <span className="tag blue">Sale takes the next price</span>}</div>
      {m == null ? <><span className="mut s">Takes the first price after {clock(o.approved_at)}, filled in after 16:15</span><span /><span className="val" /></>
        : <><Runway move={m} /><b className={`r ${tone(m)}`}>{pct(m)}</b><span className={`r val ${tone(o.profit, 0)}`}>{gain(o.profit ?? 0)}</span></>}
      {done && <span className="r">{o.status === "held" ? <button className="btn sm" onClick={() => ask(o)}>Sell</button> : <button className="btn sm" disabled={busy} onClick={() => act(o, "undo", o.status === "selling" ? `${o.symbol} is kept` : `The purchase of ${o.symbol} is taken back`)}>{o.status === "selling" ? "Undo sale" : "Undo"}</button>}</span>}
    </li>; })}</ul>
    <Dialog open={!!asked} close={() => ask(undefined)} label="Sell">{asked && <div className="in"><h2>Sell {num(asked.quantity, 0)} shares of {plain(asked.name)}?</h2>
      <p>It stands at {pct(move(asked))}, or {gain(asked.profit ?? 0)} after costs{asked.at ? `, at the price of ${clock(asked.at)}` : `, at the close of ${day(asked.last_date)}`}. The sale takes the first price of the next 15-minute candle. You can undo it until then.</p>
      <div className="answers"><button className="btn" onClick={() => ask(undefined)}>Keep it</button><button className="btn go" disabled={busy} onClick={() => act(asked, "sell", `${asked.symbol} will be sold at the next price`)}>Sell</button></div></div>}</Dialog>
  </div>;
}
