import { clock, companyLink, day, gain, istDay, many, num, pct, plain, price, rupees, short, tone, trade } from "./api";
import { counted, Holdings, sums, useShares } from "./Holdings";
import { isOpen, useBuys, type How, type Order, type Page, type Study, type Sum } from "./buys";
import { Purchases } from "./Purchases";
import { Badge, Card, Failed, Figs, Fold, Head, Loading, Meter, N, Notice, Table, type Tone } from "./ui";

const ENDS: Record<How, [Tone, string]> = { target: ["good", "Target reached"], stop: ["critical", "Stop reached"], open: ["idle", "Still open"] };
const lakh = (v: number) => `₹${num(v / 1e5, 2)} lakh`, points = (v?: number | null) => (v == null ? "–" : pct(v, 2).replace("%", " points"));

const Row = ({ name, v, strong, inset }: { name: string; v: Sum; strong?: boolean; inset?: boolean }) => <tr><td className={inset ? "inset" : ""}>{strong ? <strong>{name}</strong> : name}</td><td className="n">{num(v.trades, 0)}</td><td className="n">{v.won == null ? "–" : `${num(v.won, 0)}%`}</td>
  <td className={`n ${tone(v.after, 2)}`}>{pct(v.after, 2)}</td><td className={`n ${tone(v.lead, 2)}`}>{points(v.lead)}</td><td className="n">{v.t == null ? "–" : pct(v.t).replace("%", "")}</td></tr>;

function Tested({ s }: { s: Study }) {
  const p = s.parts.new, a = s.parts;
  return <Fold title="How the rules did on past data" note={`${num(p.all.trades, 0)} trades in ${p.companies} companies outside the Nifty 100, January 2025 to ${day(s.until)}`}>
    <Notice>Judged on the companies outside the Nifty 100, which no earlier study had used. "Against holding" is the result minus what the average of the same companies did over the same days.</Notice>
    <Table id="buys-study" cols={["", N("Trades"), N("Won"), N("Average after costs"), N("Against holding"), N("Reliability, 3 needed")]}>
      <Row name="The rules, outside the Nifty 100" v={p.all} strong />{Object.entries(p.years).map(([y, v]) => <Row key={y} name={`Bought in ${y}`} v={v} inset />)}{p.steps.map((x) => <Row key={x.key} name={x.name} v={x} inset />)}
      <Row name="Upper half of the list" v={p.upper} inset /><Row name="Lower half of the list" v={p.lower} inset /><Row name="Bought at 15:15 whatever the chart shows" v={p.every} inset />
      <Row name="The rules, Nifty 100" v={a.large.all} strong /><Row name="The rules, all of the Nifty 500" v={a.all.all} strong /></Table>
    <p className="read">With ₹10 lakh and at most 10 trades at a time, all of the Nifty 500 would have given {rupees(a.all.account.value)}. The same companies held equally: {rupees(a.all.account.holding)}. The worst fall was {num(-a.all.account.fall, 0)}% against {num(-a.all.account.holding_fall, 0)}%.</p>
    <Notice>After Zerodha's charges and slippage. Today's Nifty 500 is used for past years, so companies that did badly and left the index are missing. This flatters every line. Claude's research is too new to be part of the test.</Notice></Fold>;
}

const Rules = () => <Fold title="The exact rules"><ul className="dot read">
  <li><b>Quality and valuation:</b> a quality score of 70 or more and a valuation score of 55 or more the evening before. The valuation compares a company with its own past, its peers in the Nifty 500 and its growth. Insurers, holding companies and brokers have no score.</li>
  <li><b>Support:</b> a price zone from which the price turned up at least twice, on both the weekly and the daily chart. The price falls to it, and a green 15-minute candle closes back above it by 15:00.</li>
  <li><b>Not on the list:</b> companies with results due by the end of the next session or bad results in the last 3 sessions, and those with less than ₹5 crore traded on a usual day.</li>
  <li><b>Sector index:</b> your choice, with the filter on the list. It is at support when it came down to a level of its own in the last 3 sessions and still stands there.</li>
  <li><b>Order:</b> quality 35%, valuation 35%, support 15%, sector index 15%. Claude's research then adds or takes off up to 15 points. The order has no proven link with returns.</li>
  <li><b>Selling:</b> you decide. The record assumes a sale 10% above or below the purchase.</li></ul></Fold>;

function Earlier({ d }: { d: Page }) {
  const all = d.past ?? [], mean = (list: typeof all) => { const got = list.filter((x) => x.live && x.counted && x.result_pct != null); return got.length ? `${many(got.length, "trade")}, ${pct(got.reduce((a, x) => a + x.result_pct!, 0) / got.length)} on average` : "none yet"; };
  return <Fold title="Earlier recommendations" note={d.record?.live.trades ? `${d.record.live.trades} given live, ${pct(d.record.live.after)} on average` : `The live record starts on ${day(d.begin)}`}>{!all.length ? <Notice>Only the newest list exists so far.</Notice> : <>
    <p className="read">Of those given live, you bought: {mean(all.filter((x) => x.approved))}. You passed on: {mean(all.filter((x) => x.skipped_at))}.</p>
    <Table id="buys-past" tall cols={["Day", "Company", "Sector", N("Points"), "You", N("Price at 15:15"), "What became of it", N("Sessions"), N("After costs")]}>{all.map((x) => { const [mark, label] = ENDS[x.exit_kind ?? "open"]; return <tr key={x.id}><td>{day(x.session_date)}{!x.live && <><br /><span className="mut s">Worked out later</span></>}</td><td><a href={companyLink(x.symbol)}>{x.symbol}</a></td><td>{trade(x.industry)}</td>
      <td className="n">{num(x.conviction, 0)}</td><td>{x.approved ? "Bought" : x.skipped_at ? "Passed on" : "–"}</td><td className="n">{price(x.entry)}</td><td><Badge tone={mark}>{label}</Badge></td><td className="n">{x.sessions ?? "–"}</td><td className={`n ${tone(x.result_pct)}`}>{pct(x.result_pct)}</td></tr>; })}</Table>
    <Notice>Every recommendation, sold at 10% above or below, whether you bought it or not.</Notice></>}</Fold>;
}

export function Portfolio() {
  const { data: d, error, reload } = useBuys(), own = useShares();
  if (!d || (!own.data && !own.error)) return error ? <div className="wrap body"><Failed error={error} /></div> : <Loading />;
  const open = d.orders.filter(isOpen), held = open.filter((o) => o.entry), sold = d.orders.filter((o) => o.status === "sold"), waiting = open.length - held.length, paid = held.reduce((a, o) => a + o.quantity * o.entry!, 0) + open.filter((o) => !o.entry).reduce((a, o) => a + o.quantity * o.asked, 0);
  const total = held.reduce((a, o) => a + (o.profit ?? 0), 0), spent = held.reduce((a, o) => a + o.quantity * o.entry!, 0), done = sold.reduce((a, o) => a + (o.profit ?? 0), 0), live = held.length > 0 && held.every((o) => o.at), n = d.study?.parts.new;
  const sectors = Object.entries(open.reduce<Record<string, Order[]>>((a, o) => ({ ...a, [o.industry]: [...(a[o.industry] ?? []), o] }), {})).sort((a, b) => b[1].length - a[1].length);
  const real = own.data?.shares ?? [], sum = sums(real);
  return <><Head title={real.length ? `${lakh(sum.value)} in ${counted(real)}` : open.length ? `${many(open.length, "purchase")}, ${lakh(paid)} at work` : "Nothing bought yet"}
    text={real.length ? "Your own holdings come first. Below them are the purchases you approved from the buy list, which are pretend money." : "Pretend money: no orders are placed. The app never sells for you. It tells you when a purchase has reached its stop or its target."}>
    {real.length ? <Figs list={[["Gain on your holdings", <>{gain(sum.gain)} <small>{pct(sum.pct)}</small></>, tone(sum.gain, 0)], [real.some((x) => x.at || x.on === d.today) ? "Today" : "Last session", <>{gain(sum.today)} <small>{pct(sum.todayPct)}</small></>, tone(sum.today, 0)]]} />
      : held.length > 0 && <Figs list={[["Result after costs", gain(total), tone(total, 0)], ["On money spent", pct(100 * total / spent), tone(100 * total / spent)]]} />}</Head>
    <div className="wrap body stack"><Failed error={error ?? own.error} />
      {own.data && <Holdings d={own.data} reload={own.reload} />}
      <Card title="Bought from the list, pretend money" action={open.length ? <>{held.length > 0 && <><b className={tone(total, 0)}>{gain(total)}</b> after costs, {pct(100 * total / spent)}. </>}Weakest first{live ? `, prices of ${clock(held[0].at)}` : ""}</> : "No orders are placed"}>{open.length ? <Purchases orders={open} done={reload} /> : <p className="empty">Approve a company on <a href="#today/list">today's list</a> and it stands here, between its stop and its target.</p>}</Card>
      <div className="even"><Card title="Places"><div className="slots" role="img" aria-label={`${open.length} of ${d.limits.most} places taken`}>{Array.from({ length: d.limits.most }, (_, k) => <i key={k} className={k < held.length ? "on" : k < open.length ? "wait" : ""} />)}</div>
        <Notice>{Math.max(0, d.limits.most - open.length)} of {d.limits.most} free, ₹1 lakh each.{waiting ? ` ${many(waiting, "purchase")} waiting for a price.` : ""}</Notice>
        {sectors.map(([g, x]) => <Meter key={g} name={trade(g)} value={100 * Math.min(1, x.length / d.limits.sector)} says={`${x.length} of ${d.limits.sector}`} text={x.length >= d.limits.sector ? "Your limit in one sector is reached" : undefined} />)}</Card>
        <Card title="Finished" action={sold.length ? `${gain(done)} after costs` : "After costs"}>{!sold.length ? <p className="empty">Nothing sold yet.</p> : <ul className="rows">{sold.map((o) => <li key={o.id} className="ended"><div><a className="name" href={companyLink(o.symbol)}>{plain(o.name)}</a><div className="s mut">{short(istDay(o.bought_at!))} to {short(istDay(o.sold_at!))}, {price(o.entry)} to {price(o.exit)}</div></div>
          {o.touched ? <Badge tone={o.touched === "stop" ? "critical" : "good"}>{o.touched === "stop" ? "Had touched the stop" : "Had touched the target"}</Badge> : <span />}<b className={`r ${tone(o.result_pct)}`}>{pct(o.result_pct)}</b></li>)}</ul>}</Card></div>
      <div><Card title="Is the list any good?" action={d.study ? `Tested to ${day(d.study.until)}` : undefined}>{n ? <><Figs list={[["Average trade, after costs", pct(n.all.after, 2), tone(n.all.after, 2)], ["Against holding the same companies", points(n.all.lead), tone(n.all.lead, 2)], ["Trades won", `${num(n.all.won, 0)}%`]]} />
        <p className="read">{d.study!.passes ? "The rules passed the test on past data." : `No, not on past data. On ${n.companies} companies the rules had never seen, ${num(n.all.trades, 0)} trades did worse than simply holding the same companies.`} The live record since {day(d.begin)} is the next check: {d.record?.live.trades ? `${many(d.record.live.trades, "trade")}, ${pct(d.record.live.after)} on average` : "no finished day yet"}.</p></>
        : <Notice>Not tested yet.</Notice>}</Card>
        {d.study && <Tested s={d.study} />}<Earlier d={d} /><Rules /></div></div></>;
}
