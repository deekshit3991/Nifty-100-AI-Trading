import { clock, companyLink, day, gain, many, num, pct, plain, post, price, rupees, short, tone, trade, useApi, when } from "./api";
import { ResearchTag } from "./Deep";
import { useLive } from "./pulse";
import { Badge, Card, N, Notice, Table } from "./ui";

/** One company, or one followed fund, in your Kite account. `at` is set while the market is open, `on` is the day of a close. */
export type Share = {
  exchange: string; symbol: string; name: string; industry: string | null; kind: "stock" | "fund"; quantity: number; average: number; price: number; before: number | null; at: string | null; on: string | null;
  quality: number | null; valuation: number | null; result: string | null; why: string | null; results_on: string | null; support: { low: number; high: number; away: number } | null;
};
export type Account = { read_at: string | null; left_out: string[]; shares: Share[] };

export const useShares = () => useApi<Account>("holdings", 60000);
export const worth = (x: Share) => x.quantity * x.price;
export const won = (x: Share) => x.quantity * (x.price - x.average);
const total = (list: Share[], f: (x: Share) => number) => list.reduce((a, x) => a + f(x), 0);

export const sums = (list: Share[]) => {
  const value = total(list, worth), paid = total(list, (x) => x.quantity * x.average), today = total(list, (x) => (x.before ? x.quantity * (x.price - x.before) : 0));
  return { value, paid, gain: value - paid, pct: paid ? 100 * (value / paid - 1) : null, today, todayPct: value - today ? 100 * today / (value - today) : null };
};

/** 3 companies and 1 fund. */
export const counted = (list: Share[]) => { const f = list.filter((x) => x.kind === "fund").length, c = list.length - f; return [c && many(c, "company", "companies"), f && many(f, "fund")].filter(Boolean).join(" and "); };

/** The real holdings, read from Kite. Largest first. */
export function Holdings({ d, reload }: { d: Account; reload: () => void }) {
  const { p, say } = useLive(), list = [...d.shares].sort((a, b) => worth(b) - worth(a)), live = list.find((x) => x.at), closed = list.find((x) => x.on), bse = list.filter((x) => x.exchange === "BSE" && (x.at || x.on)).map((x) => x.symbol);
  const again = async () => { try { await post("jobs/holdings"); say("Reading your Kite account"); setTimeout(reload, 5000); } catch (e) { say((e as Error).message); } };
  return <Card title="Your holdings in Kite" action={live ? `Prices of ${clock(live.at)}` : closed ? `Prices of the close on ${short(closed.on)}` : undefined}>
    {!list.length ? <p className="empty">{d.read_at ? "There are no shares in your Kite account." : p?.kite.connected ? "Your account has not been read yet." : <>Log in to Kite and your shares appear here. <a href="/api/v1/kite/login">Log in</a></>}</p>
      : <Table id="holdings" cols={["Holding", N("Worth"), N("Gain"), N("Day"), N("Quantity"), N("You paid"), N("Price"), N("Quality"), N("Valuation"), N("Above support")]}>{list.map((x) => { const g = won(x), t = x.before ? 100 * (x.price / x.before - 1) : null; return <tr key={x.symbol}>
        <td className="detail"><a href={companyLink(x.symbol)}>{plain(x.name)}</a> <ResearchTag symbol={x.symbol} />{x.result === "hold" && <> <Badge tone="warning">Wait</Badge></>}<div className="mut s">{[x.industry ? trade(x.industry) : "Not among the companies the app follows", x.results_on && `results on ${short(x.results_on)}`].filter(Boolean).join(", ")}{x.kind === "fund" && ". Not a company, so no scores"}{x.why && `. No score: ${x.why.charAt(0).toLowerCase()}${x.why.slice(1)}`}</div></td>
        <td className="n">{rupees(worth(x))}</td><td className={`n ${tone(g, 0)}`}>{gain(g)}<div className="s">{pct(100 * (x.price / x.average - 1))}</div></td><td className={`n ${tone(t)}`}>{pct(t)}</td>
        <td className="n">{num(x.quantity, 0)}</td><td className="n">{price(x.average)}</td><td className="n">{price(x.price)}</td><td className="n">{num(x.quality, 0)}</td><td className="n">{num(x.valuation, 0)}</td><td className="n">{x.support ? x.support.away < .05 ? "At support" : `${num(x.support.away, 1)}%` : "–"}</td></tr>; })}</Table>}
    <Notice>{d.read_at && <>Read from Kite {when(d.read_at)}. </>}The app only reads your account: it cannot buy or sell there.{d.left_out.length > 0 && ` ${many(d.left_out.length, "fund or bond", "funds and bonds")} left out: ${d.left_out.join(", ")}.`}{bse.length > 0 && ` Prices are those of NSE. Kite shows ${bse.join(" and ")} at the BSE price, so its figures differ a little.`} {p?.kite.connected && <button className="plain s" onClick={again}>Read it again</button>}</Notice></Card>;
}

/** On a company's page. */
export const Owned = ({ x }: { x: Share }) => <p className="note">You own {many(x.quantity, x.kind === "fund" ? "unit" : "share")} in your Kite account, bought at {price(x.average)} on average. That is {gain(won(x))}, or {pct(100 * (x.price / x.average - 1))}{x.on ? `, at the close of ${day(x.on)}` : ""}. <a href="#portfolio">Open portfolio</a></p>;
