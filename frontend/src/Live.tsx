import { useEffect, useRef, useState } from "react";
import { price, useApi } from "./api";
import { useLive, usePhase } from "./pulse";
import { Check, useSaved } from "./ui";

/** The price of this moment. `close` is the close of the session before; bid and ask are the best offers to buy and to sell. */
export type Look = { price: number; low: number | null; high: number | null; close: number | null; at: string; bid: number | null; ask: number | null; volume: number | null };
const EVERY = 5000, exact = (t: string) => new Date(t).toLocaleTimeString("en-IN", { timeZone: "Asia/Kolkata", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });

/** The live price of the company you are looking at, straight from Kite: only when you switch it on, only while the market is open, and only while this tab is in view. */
export function useLook(symbol: string, can = true) {
  const [on, set] = useSaved("live-price", false), phase = usePhase(), open = phase === "open" || phase === "list" || phase === "late", run = can && on && open;
  const { data, error, reload } = useApi<Look>(run ? `instruments/${encodeURIComponent(symbol)}/live` : ""), busy = useRef(false);
  useEffect(() => {
    if (!run) return;
    const again = async () => { if (document.hidden || busy.current) return; busy.current = true; await reload(); busy.current = false; }, t = setInterval(again, EVERY);  // never a second question before the first is answered
    document.addEventListener("visibilitychange", again);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", again); };
  }, [run, reload]);
  return { on, set, open, can, look: run && !error ? data : undefined, error: run ? error : undefined, run };
}
export type Looking = ReturnType<typeof useLook>;

export function LiveSwitch({ l }: { l: Looking }) {
  const { p } = useLive(), x = l.look;
  if (!l.can) return null;
  return <div className="live1"><Check on={l.on} set={l.set} disabled={!l.open}>Live price</Check>
    {!l.open ? <span className="mut s">{p?.trades ? "from 09:15 to 15:30" : "when the market is open"}</span> : !l.run ? null
      : l.error ? <span className="s down">{l.error}. {!p?.kite.connected && <a href="/api/v1/kite/login">Log in</a>}</span> : !x ? <span className="mut s">asking Kite…</span>
        : <span className="s"><i className="beat" aria-hidden="true" />{exact(x.at)}</span>}
    {x && <dl>{x.low != null && x.high != null && <div><dt>Today</dt><dd>{price(x.low)} to {price(x.high)}</dd></div>}{x.bid != null && <div><dt>Buyers at</dt><dd>{price(x.bid)}</dd></div>}{x.ask != null && <div><dt>Sellers at</dt><dd>{price(x.ask)}</dd></div>}</dl>}</div>;
}

/** A price that lights up for a moment when it changes. */
export function Ticking({ value }: { value: number | null | undefined }) {
  const last = useRef(value), [way, setWay] = useState("");
  useEffect(() => { if (value != null && last.current != null && value !== last.current) setWay(value > last.current ? "rose" : "fell"); last.current = value; }, [value]);
  return <span key={value ?? ""} className={way}>{price(value)}</span>;
}
