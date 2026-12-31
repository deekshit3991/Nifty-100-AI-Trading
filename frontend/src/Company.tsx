import { useMemo, useState } from "react";
import { clock, companyLink, crore, day, istDay, many, num, pct, plain, price as rupee, tone, trade, useApi, when } from "./api";
import { isOpen, move, useBuys } from "./buys";
import { compact, EVENT_NAMES, PriceChart, signed, type Average, type OpenInterest, type Bar, type ChartEvent, type EventKind, type Step, type Zone } from "./Chart";
import { Scores, type One } from "./Companies";
import { Business, useTold } from "./Business";
import { DeepCard, ResearchTag } from "./Deep";
import { LiveSwitch, Ticking, useLook } from "./Live";
import { Owned, useShares } from "./Holdings";
import { Card, Check, Failed, Fold, Head, Loading, N, Notice, RangeBar, Segmented, Source, Table, useSaved } from "./ui";
import { ViewCard } from "./View";
import { useView, zone as watched } from "./views";

type Fact = { metric: string; period_type: string; value: string; unit: string };
type Detail = {
  symbol: string; name: string; isin: string | null; industry: string | null; kind: string;
  actions: { ex_date: string; subject: string }[];
  results: { id: number; period_end: string; basis: string; is_revision: boolean; published_at: string; status: string; error: string | null; source_url: string | null; facts: Fact[]; flags: string[] }[];
  announcements: { category: string; summary: string | null; attachment_url: string | null; published_at: string }[];
  flags: { session_date: string; ts: string; interval: string; kind: string; note: string }[];
  provisional_close: string | null;
  quote: { quoted_at: string; last_price: string; best_bid: string | null; best_ask: string | null; spread_bps: string | null; lower_circuit: string | null; upper_circuit: string | null } | null;
};
type Ratio = { now: number | null; low: number | null; high: number | null; median: number | null; since: string | null; peer_median: number | null; peers: number };
type Valuation = { steps: Step[]; basis: string | null; period_end: string | null; eps: number | null; book: number | null; demerged_on: string | null; low_52w: number | null; high_52w: number | null; pe: Ratio; pb: Ratio };

type Strike = { strike: string; call_oi: number | null; call_price: string | null; call_iv: string | null; put_oi: number | null; put_price: string | null; put_iv: string | null };
type Expiry = { expiry: string; future_price: string | null; put_call_ratio: number | null; implied_volatility: number | null; expected_move: number | null; top_call_strike: string | null; top_put_strike: string | null; spot: string; strikes: Strike[] };
type Derivatives = { open_interest: OpenInterest[]; just_expired: boolean; options: { session: string; expiries: Expiry[] } | null };
type Owners = { period_end: string; published_at: string; promoter: number | null; foreign: number; domestic: number; mutual: number | null };
type Member = { symbol: string; name: string; month: number | null; quarter: number | null; pe: number | null; pb: number | null; profit_growth: number | null; period: string | null; institutions: number | null; change: number | null };
type Sector = { symbol: string; month: number | null; quarter: number | null; members: Member[]; middle: Record<"pe" | "pb" | "profit_growth" | "quarter" | "change", number | null> };
type Deep = {
  averages: Average[]; zones: Zone[]; owners: Owners[]; sector: Sector | null;
  deals: { deal_date: string; kind: string; client: string; side: string; quantity: number; price: number; value: number; institution: boolean }[];
  results: { period: string; basis: string; revenue: number | null; profit: number | null; profit_before: number | null; revenue_growth: number | null; profit_growth: number | null } | null;
};

const RANGES = { "10 days": 10, "3 months": 91, "1 year": 365, "All": 0 } as const;
type Range = keyof typeof RANGES;
const RESULT_COLUMNS = [["revenue", "Revenue"], ["profit_before_tax", "Profit before tax"], ["net_profit", "Net profit"], ["eps_basic", "EPS"]];
const NONE: never[] = [];
const KINDS: EventKind[] = ["action", "result", "filing"];
const OPTIONS = { style: "Line" as "Line" | "Candles", volume: true, pe: false, oi: true, averages: true, zones: true, action: true, result: true, filing: true };

const percent = (v: string | number | null) => (v == null ? "–" : `${num(Number(v) * 100, 1)}%`);
const times = (v: number) => num(v, 1);

function RatioTile({ name, note, ratio, missing }: { name: string; note: string; ratio: Ratio; missing: string }) {
  const { now, low, high, median, peer_median: peer } = ratio;
  return <div className="tile"><h3>{name}</h3>
    <div className="figure">{now == null ? "–" : times(now)}</div>
    <Notice>{now == null ? missing : note}</Notice>
    {now != null && low != null && high != null && high > low && <RangeBar low={low} high={high} now={now} mid={median} format={times} />}
    <dl>{median != null && <><dt>Own middle value since {day(ratio.since)}</dt><dd>{times(median)}</dd></>}
      {peer != null && <><dt>Middle of {ratio.peers} Nifty 100 peers</dt><dd>{times(peer)}</dd></>}</dl></div>;
}

function reading(price: number, oi: number) {
  if (Math.abs(oi) < 3 || Math.abs(price) < 1) return "An ordinary day; nothing to read into it.";
  return oi > 0 ? (price > 0 ? "Often a sign of new buying." : "Often a sign of new short selling.")
    : price > 0 ? "Often a sign of short sellers closing out." : "Often a sign of buyers getting out.";
}

function FuturesAndOptions({ data }: { data: Derivatives }) {
  const [now, before] = [data.open_interest.at(-1), data.open_interest.at(-2)], o = data.options;
  const move = now && before && before.oi && Number(before.spot) && now.spot ? { oi: (now.oi / before.oi - 1) * 100, price: (Number(now.spot) / Number(before.spot) - 1) * 100 } : null;
  const months = o?.expiries ?? [];
  const main = months.find((e) => e.expected_move != null), [shown, show] = useState("");
  const chain = months.find((e) => e.expiry === shown) ?? main ?? months[0];
  const nearest = chain && chain.strikes.reduce((a, b) => (Math.abs(Number(b.strike) - Number(chain.spot)) < Math.abs(Number(a.strike) - Number(chain.spot)) ? b : a), chain.strikes[0]);
  return <Card title="Futures and options">
    <div className="facts">
      {now && <div><h3>Futures open interest</h3><div className="figure">{compact(now.oi)}</div>
        <Notice>{day(now.date)}, all months{move && `. Open interest ${signed(move.oi)}, price ${signed(move.price)} on the day. ${data.just_expired ? "The month before has just expired, so a drop is normal." : reading(move.price, move.oi)}`}</Notice></div>}
      {main && <div><h3>Move priced in by {day(main.expiry)}</h3><div className="figure">±{percent(main.expected_move)}</div>
        <Notice>Up or down from the current price. Option prices imply roughly two chances in three of staying inside it.</Notice></div>}
      {main?.put_call_ratio != null && <div><h3>Put/call ratio</h3><div className="figure">{num(main.put_call_ratio)}</div>
        <Notice>Open puts for each open call, {day(main.expiry)} expiry. Compare it with the same stock over time, not with other stocks.</Notice></div>}
    </div>
    {!!months.length && <Table id="expiries" cols={["Options expiry", { label: "Futures price", n: true }, { label: "Put/call ratio", n: true }, { label: "Implied volatility", n: true }, { label: "Move priced in", n: true }, { label: "Most open calls at", n: true }, { label: "Most open puts at", n: true }]}>
      {months.map((e) => <tr key={e.expiry}><td>{day(e.expiry)}</td><td className="n">{num(e.future_price)}</td><td className="n">{num(e.put_call_ratio)}</td><td className="n">{percent(e.implied_volatility)}</td>
        <td className="n">{e.expected_move == null ? "–" : `±${percent(e.expected_move)}`}</td><td className="n">{num(e.top_call_strike)}</td><td className="n">{num(e.top_put_strike)}</td></tr>)}</Table>}
    {chain && <details><summary>Strikes near the price</summary>
      {months.length > 1 && <div className="toolbar"><Segmented label="Expiry" options={months.map((e) => day(e.expiry))} value={day(chain.expiry)} onChange={(d) => show(months.find((e) => day(e.expiry) === d)!.expiry)} /></div>}
      <Table id="strikes" tall cols={["Call open interest", "Call price", "Call volatility", "Strike", "Put price", "Put volatility", "Put open interest"].map((label) => ({ label, n: true }))}>
        {chain.strikes.map((k) => <tr key={k.strike} className={k === nearest ? "nearest" : ""}><td className="n">{num(k.call_oi, 0)}</td><td className="n">{num(k.call_price)}</td><td className="n">{percent(k.call_iv)}</td>
          <td className="n"><strong>{num(k.strike)}</strong></td><td className="n">{num(k.put_price)}</td><td className="n">{percent(k.put_iv)}</td><td className="n">{num(k.put_oi, 0)}</td></tr>)}</Table>
      <Notice>The shaded row is closest to the current price. A dash means no recent trade or narrow quote to go by.</Notice></details>}
    <Notice>{o ? `Options are as at the close of ${day(o.session)}. ` : "Options have not been collected yet. "}Open interest counts contracts still open, in shares. Kite finalises it overnight, so the futures figure is a day behind and option figures are the evening ones. Every contract has both a buyer and a seller, so read it as a hint, not proof.</Notice>
  </Card>;
}

const Change = ({ v, unit = "%" }: { v: number | null; unit?: string }) => {
  const x = v == null ? null : Number(v.toFixed(1));
  return x == null ? <>–</> : <span className={x > 0 ? "up" : x < 0 ? "down" : ""}>{x > 0 ? "+" : x < 0 ? "−" : ""}{num(Math.abs(x), 1)}{unit}</span>;
};
const both = (o: Owners) => o.foreign + o.domestic;
/** Change against the quarter before. Nothing when a quarter is missing in between. */
const step = (list: Owners[], i: number) => (i > 0 && Date.parse(list[i].period_end) - Date.parse(list[i - 1].period_end) < 100 * 864e5 ? list[i - 1] : null);

function Highlights({ data }: { data: Deep }) {
  const { results: r, owners } = data, last = owners.at(-1), before = last && step(owners, owners.length - 1);
  return <>
    {r && r.revenue != null && <div className="tile"><h3>Latest quarter, to {day(r.period)}</h3>
      <div className="figure">{r.profit == null ? "–" : `₹${crore(r.profit)} crore`}</div><Notice>net profit, {r.basis}{r.profit != null && r.profit_before != null && r.profit_growth == null ? `, against ₹${crore(r.profit_before)} crore a year before` : ""}</Notice>
      <dl>{r.profit_growth != null && <><dt>Profit against a year before</dt><dd><Change v={r.profit_growth} /></dd></>}<dt>Revenue, ₹ crore</dt><dd>{crore(r.revenue)}</dd>{r.revenue_growth != null && <><dt>Revenue against a year before</dt><dd><Change v={r.revenue_growth} /></dd></>}</dl></div>}
    {last && <div className="tile"><h3>Held by institutions, {day(last.period_end)}</h3>
      <div className="figure">{num(both(last), 1)}%</div><Notice>{before ? <><Change v={both(last) - both(before)} unit=" points" /> in the quarter</> : "The quarter before is not loaded"}</Notice>
      <dl><dt>Foreign (FII)</dt><dd>{num(last.foreign, 1)}%{before && <> (<Change v={last.foreign - before.foreign} unit="" />)</>}</dd><dt>Domestic (DII)</dt><dd>{num(last.domestic, 1)}%{before && <> (<Change v={last.domestic - before.domestic} unit="" />)</>}</dd>
        {last.mutual != null && <><dt>of which mutual funds</dt><dd>{num(last.mutual, 1)}%{before?.mutual != null && <> (<Change v={last.mutual - before.mutual} unit="" />)</>}</dd></>}</dl></div>}
  </>;
}

function SectorCard({ sector: s, symbol }: { sector: Sector; symbol: string }) {
  const m = s.middle;
  return <Card title={s.symbol === symbol ? "Companies in this sector" : `Sector: ${s.symbol}`} action={s.symbol === symbol ? undefined : <a href={companyLink(s.symbol)}>Open the sector</a>}>
    <p>The index moved <Change v={s.month} /> over the last 20 sessions and <Change v={s.quarter} /> over the last 60. {s.members.length} Nifty 100 compan{s.members.length === 1 ? "y is" : "ies are"} counted to it.</p>
    <Table id="sector-members" tall cols={["Company", N("60 sessions"), N("P/E"), N("P/B"), N("Profit growth"), N("Institutions")]}>
      {m.pe != null && <tr><td><strong>Middle</strong></td><td className="n"><Change v={m.quarter} /></td><td className="n">{num(m.pe, 1)}</td><td className="n">{num(m.pb, 1)}</td><td className="n"><Change v={m.profit_growth} /></td><td className="n"><Change v={m.change} unit=" pts" /></td></tr>}
      {s.members.map((x) => <tr key={x.symbol} className={x.symbol === symbol ? "nearest" : ""}><td><a href={companyLink(x.symbol)}>{x.symbol}</a></td><td className="n"><Change v={x.quarter} /></td><td className="n">{num(x.pe, 1)}</td><td className="n">{num(x.pb, 1)}</td>
        <td className="n"><Change v={x.profit_growth} /></td><td className="n"><Change v={x.change} unit=" pts" /></td></tr>)}</Table>
    <p className="mut s">Profit growth compares the newest quarter with the same quarter a year before. Institutions is the change in their share over the newest quarter, in points.</p>
  </Card>;
}

const OwnersTable = ({ owners }: { owners: Owners[] }) => <Table id="owners" tall cols={["Quarter ended", N("Promoters"), N("Foreign"), N("Domestic"), N("Mutual funds"), N("Institutions, change"), "Published"]}>
  {owners.map((o, i) => { const b = step(owners, i); return <tr key={o.period_end}><td>{day(o.period_end)}</td><td className="n">{num(o.promoter, 1)}%</td><td className="n">{num(o.foreign, 1)}%</td><td className="n">{num(o.domestic, 1)}%</td><td className="n">{o.mutual == null ? "–" : `${num(o.mutual, 1)}%`}</td>
    <td className="n">{b ? <Change v={both(o) - both(b)} unit=" points" /> : "–"}</td><td>{day(o.published_at)}</td></tr>; }).reverse()}</Table>;

/** Net profit of the last eight quarters. */
function Profits({ list }: { list: { end: string; profit: number }[] }) {
  const top = Math.max(1, ...list.map((x) => Math.abs(x.profit)));
  return <div className="bars">{list.map((x) => <div key={x.end}><b className={x.profit < 0 ? "down" : ""}>{num(x.profit / 1e7, 0)}</b><i className={x.profit < 0 ? "minus" : ""} style={{ height: Math.max(2, 108 * Math.abs(x.profit) / top) }} />{day(x.end).split(" ").slice(1).map((w, k) => (k ? w.slice(2) : w)).join(" ")}</div>)}</div>;
}

function Holders({ owners }: { owners: Owners[] }) {
  const o = owners[owners.length - 1], b = step(owners, owners.length - 1), rest = Math.max(0, 100 - (o.promoter ?? 0) - o.foreign - o.domestic);
  const who = ([["Promoters", o.promoter ?? 0, "var(--own1)"], ["Foreign funds", o.foreign, "var(--own2)"], ["Domestic funds", o.domestic, "var(--own3)"], ["Others", rest, "var(--own4)"]] as const).filter((x) => x[1] > 0);
  return <><div className="own" role="img" aria-label={who.map((x) => `${x[0]} ${num(x[1], 1)}%`).join(", ")}>{who.map((x) => <i key={x[0]} style={{ width: `${x[1]}%`, background: x[2] }} />)}</div><div className="legend">{who.map((x) => <span key={x[0]}><i style={{ background: x[2] }} />{x[0]} {num(x[1], 1)}%</span>)}</div>
    <p className="read">Institutions hold {num(both(o), 1)}%{b ? <>, <Change v={both(o) - both(b)} unit=" points" /> in the quarter: foreign <Change v={o.foreign - b.foreign} unit="" />, domestic <Change v={o.domestic - b.domestic} unit="" />{o.mutual != null && b.mutual != null && <>, of which mutual funds <Change v={o.mutual - b.mutual} unit="" /></>}</> : ""}.</p></>;
}

/** Where the company stands for the buy list, in a sentence. */
function standing(one: One | undefined, listed: boolean, away: number | null) {
  if (!one) return "";
  if (listed) return "It is on the newest buy list.";
  if (!one.date || one.quality == null || one.valuation == null) return "It lacks a score, so it cannot reach the buy list.";
  const q = Number(one.quality) >= one.quality_mark, v = Number(one.valuation) >= one.valuation_mark;
  return q && v ? away != null && away <= 5 ? "Good and well priced, and close to support. It reaches the list when it turns up." : "Good and well priced, but not at support." : !q && !v ? "Below both marks, so it cannot reach the buy list."
    : q ? `Good, but not cheap enough: the valuation mark is ${one.valuation_mark}.` : `Its quality score is below the mark of ${one.quality_mark}.`;
}

export function Company({ symbol }: { symbol: string }) {
  const [range, setRange] = useState<Range>("1 year"), mine = useView(symbol), told = useTold(symbol)?.text;
  const [basis, setBasis] = useState("consolidated");
  const [saved, setOptions] = useSaved("chart", OPTIONS);
  const options = { ...OPTIONS, ...saved };
  const set = (o: Partial<typeof OPTIONS>) => setOptions({ ...options, ...o });
  const path = `instruments/${encodeURIComponent(symbol)}`;
  const { data, error } = useApi<Detail>(path);
  const stock = data?.kind === "stock", fund = data?.kind === "fund", looking = useLook(symbol, stock || fund);
  const scores = useApi<One>(stock ? `${path}/screen` : "").data, buys = useBuys().data, share = useShares().data?.shares.find((x) => x.symbol === symbol);
  const value = useApi<Valuation>(stock ? `${path}/valuation` : "");
  const derived = useApi<Derivatives>(data && data.kind !== "global" ? `${path}/derivatives` : "");
  const deep = useApi<Deep>(data && data.kind !== "global" ? `${path}/deep` : ""), more = deep.data;
  const intraday = range === "10 days" && data?.kind !== "global", span = RANGES[range];
  const start = span ? new Date(Date.now() - span * 864e5).toISOString().slice(0, 10) : "";
  const bars = useApi<Bar[]>(`${path}/bars?interval=${intraday ? "15minute" : "day"}${start ? `&start=${start}` : ""}`);
  const recent = useApi<Bar[]>(`${path}/bars?interval=day&start=${new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10)}`);
  const other = data?.results.length && !data.results.some((r) => r.basis === "consolidated") ? "standalone" : basis;
  const results = data?.results.filter((r) => r.basis === other) ?? [];
  const fact = (facts: Fact[], metric: string) => {
    const f = facts.find((x) => x.metric === metric && x.period_type === "quarter");
    return !f ? "–" : f.unit === "INR" ? crore(f.value) : num(f.value);
  };

  const all = useMemo(() => {
    if (!data) return [];
    const seen = new Set<string>();
    const out: ChartEvent[] = data.actions.map((a) => ({ date: a.ex_date, kind: "action", text: a.subject }));
    for (const r of data.results) {  // standalone and consolidated usually come out together; the note tells them apart when they don't
      const e: ChartEvent = { date: istDay(r.published_at), kind: "result", note: r.basis, text: `Results for the quarter to ${day(r.period_end)}${r.is_revision ? " (revised)" : ""}` };
      if (data.results.every((o) => o.basis === r.basis || o.period_end !== r.period_end || o.is_revision !== r.is_revision || istDay(o.published_at) === e.date)) delete e.note;
      if (!seen.has(e.date + e.text)) { seen.add(e.date + e.text); out.push(e); }
    }
    for (const a of data.announcements) out.push({ date: istDay(a.published_at), kind: "filing", text: a.category });
    return out;
  }, [data]);
  const events = useMemo(() => all.filter((e) => options[e.kind]), [all, options.action, options.result, options.filing]);

  const quarters = useMemo(() => { const got = new Map<string, number>();
    for (const r of data?.results ?? []) { const f = r.basis === other && r.status === "parsed" && r.facts.find((x) => x.metric === "net_profit" && x.period_type === "quarter"); if (f && !got.has(r.period_end)) got.set(r.period_end, Number(f.value)); }
    return [...got].map(([end, profit]) => ({ end, profit })).sort((a, b) => a.end.localeCompare(b.end)).slice(-8); }, [data, other]);

  if (!data) return error ? <Head title="No such company" text={<>{error}. <a href="#companies">See all companies</a></>} /> : <Loading />;
  const list = bars.data, [previous, end] = recent.data?.slice(-2) ?? [];
  const idea = buys?.groups?.flatMap((g) => g.ideas).find((x) => x.symbol === symbol), own = buys?.orders.find((o) => o.symbol === symbol && isOpen(o)), now = looking.look ?? idea?.now ?? buys?.day?.near.find((x) => x.symbol === symbol)?.now ?? (own?.at ? { price: own.last_price!, close: own.before ?? null, at: own.at } : share?.at ? { price: share.price, close: share.before, at: share.at } : null);
  const live = now && end && istDay(now.at) > end.session_date ? now : null, price = live ? live.price : end && Number(end.close), before = live ? live.close ?? (end && Number(end.close)) : previous && Number(previous.close), change = price && before ? 100 * (price / before - 1) : null;
  const hasVolume = !!list?.some((b) => b.volume > 0), v = value.data, zone = more?.zones[0], away = zone && price ? 100 * Math.max(0, price / zone.high - 1) : null, failed = bars.error ?? (stock ? value.error : undefined) ?? derived.error ?? deep.error;
  return <><Head title={<>{plain(data.name)} <ResearchTag symbol={symbol} /></>} text={`${told ? `${told.line} ` : ""}${symbol}, ${stock || fund ? trade(data.industry) : data.kind === "index" ? "index" : "overseas index"}. ${stock ? standing(scores, !!idea, away) : fund ? "It is not a company, so it has no scores and cannot reach the buy list." : ""}`}>
      {price != null && <div className="quote"><div className="price">{stock || fund ? <Ticking value={price} /> : num(price)}</div><p className={`r ${tone(change)}`}>{pct(change)} {live ? `today, ${clock(live.at)}` : `on ${day(end!.session_date)}`}</p><LiveSwitch l={looking} /></div>}</Head>
    <div className="wrap body stack"><Failed error={failed} />
      {share && <Owned x={share} />}
      {(idea || own) && <p className="note">{own ? <>You bought {num(own.quantity, 0)} shares with pretend money{own.entry ? ` at ${rupee(own.entry)}, now ${pct(move(own))}` : ", waiting for a price"}. <a href="#portfolio">Open portfolio</a></> : <>Recommended on {day(idea!.session_date)} with {num(idea!.conviction, 0)} points. <a href="#today/list">Read the case</a></>}</p>}
      {stock && <ViewCard of={{ symbol, name: data.name, now: price ?? null, picks: (more?.zones ?? []).slice(0, 3).map((z) => ({ price: Math.round(z.high), text: "support" })) }} />}
      <section>
        <div className="charthead"><Segmented label="Period" options={Object.keys(RANGES) as Range[]} value={range} onChange={setRange} /><Segmented label="Chart type" options={["Line", "Candles"] as const} value={options.style} onChange={(style) => set({ style })} /></div>
        <div className="show">
          <Check on={options.volume} disabled={!!list && !hasVolume} set={(volume) => set({ volume })}>Volume</Check>
          {!!more?.averages.length && <Check on={options.averages} set={(averages) => set({ averages })}>Averages</Check>}
          {!!more?.zones.length && <Check on={options.zones} set={(zones) => set({ zones })}>Support</Check>}
          {!!derived.data?.open_interest.length && <Check on={options.oi} set={(oi) => set({ oi })}>Open interest</Check>}
          {stock && <><Check on={options.pe} set={(pe) => set({ pe })}>P/E</Check>
            {KINDS.map((k) => <Check key={k} on={options[k]} set={(on) => set({ [k]: on })}><i className={`mark ${k}`} />{EVENT_NAMES[k]}</Check>)}</>}
        </div>
        {!list ? <div className="hold"><Notice>Loading…</Notice></div> : list.length < 2 ? <p className="empty">No prices loaded yet for this range.</p>
          : <><PriceChart bars={list} intraday={intraday} money={stock || fund} show={options} events={events} steps={v?.steps ?? []} openInterest={derived.data?.open_interest ?? []} averages={more?.averages ?? NONE} zones={mine?.level ? [{ ...watched(mine.level), times: 0, last: "", mine: true }, ...(more?.zones ?? [])] : more?.zones ?? NONE} />
            {!!more?.zones.length && <details className="more"><summary>Support levels</summary><Table id="zones" cols={[N("From"), N("To"), N("Turned up there"), "Last time"]}>
              {more.zones.map((z) => <tr key={z.low}><td className="n">{num(z.low)}</td><td className="n">{num(z.high)}</td><td className="n">{z.times} times</td><td>{day(z.last)}</td></tr>)}</Table>
              <Notice>The nearest levels at or below the price, found as for the buy list: a narrow range from which the price rose at least twice, on both the daily and the weekly chart. It describes the past; it does not have to hold.</Notice></details>}
            <details className="more"><summary>Show as table</summary><Table id="bars" tall cols={["Time", N("Open"), N("High"), N("Low"), N("Close"), N("Volume")]}>
              {list.slice(-300).reverse().map((b) => <tr key={b.ts}><td>{intraday ? when(b.ts) : day(b.session_date)}</td><td className="n">{num(b.open)}</td><td className="n">{num(b.high)}</td><td className="n">{num(b.low)}</td><td className="n">{num(b.close)}</td><td className="n">{num(b.volume, 0)}</td></tr>)}
            </Table></details></>}
        {data.provisional_close && <Notice>The close for {day(data.provisional_close)} is provisional until the official price is loaded.</Notice>}
        {data.quote && <Notice>Quote at {when(data.quote.quoted_at)}: {num(data.quote.last_price)}
          {data.quote.spread_bps && `, bid ${num(data.quote.best_bid)}, offer ${num(data.quote.best_ask)}, spread ${num(data.quote.spread_bps)} basis points`}
          {data.quote.lower_circuit && `, price band ${num(data.quote.lower_circuit)} to ${num(data.quote.upper_circuit)}`}.</Notice>}
      </section>
      {stock && <Business symbol={symbol} name={data.name} />}
      {stock && <DeepCard symbol={symbol} name={data.name} />}
      {scores?.date && <Scores data={scores} />}
      {(quarters.length > 1 || !!more?.owners.length) && <div className="even">{quarters.length > 1 && <Card title="Net profit by quarter, ₹ crore" action={other}><Profits list={quarters} /></Card>}
        {!!more?.owners.length && <Card title="Who owns it" action={day(more.owners.at(-1)!.period_end)}><Holders owners={more.owners} /></Card>}</div>}
      {stock && (v || more) && <Card title="In figures"><div className="tiles">
        {v && <><RatioTile name="Price to earnings (P/E)" ratio={v.pe} note={`Earnings of ₹${num(v.eps)} a share over four quarters to ${day(v.period_end)}, ${v.basis}`}
            missing={v.eps != null && v.eps <= 0 ? "Not meaningful: the last four quarters add up to a loss." : "Needs four quarters of results in a row."} />
          <RatioTile name="Price to book (P/B)" ratio={v.pb} note={`Net worth of ₹${num(v.book)} a share, ${v.basis}`}
            missing={v.book != null && v.book <= 0 ? "Not meaningful: net worth is negative." : "No usable balance sheet loaded."} />
          {v.low_52w != null && v.high_52w != null && price != null && <div className="tile"><h3>52-week closing range</h3>
            <div className="figure">{num((price / v.high_52w - 1) * 100, 1)}%</div><Notice>from the highest close of the year</Notice>
            <RangeBar low={v.low_52w} high={v.high_52w} now={price} format={(x) => num(x)} /></div>}</>}
        {more && <Highlights data={more} />}</div>
        {v && <p className="mut s">The ratios are worked out from reported results and adjusted for splits and bonuses. Earnings include one-off gains and losses. {v.demerged_on
          ? `They also include business that left in the demerger of ${day(v.demerged_on)}, so P/E looks lower than it is.` : ""} Peers are the other Nifty 100 companies in the same industry.</p>}</Card>}
      {more?.sector && <SectorCard sector={more.sector} symbol={symbol} />}
      {derived.data && (!!derived.data.open_interest.length || derived.data.options) && <FuturesAndOptions data={derived.data} />}
      {stock && <>
        <Card title="Quarterly results, ₹ crore" action={<Segmented label="Basis" options={["consolidated", "standalone"]} value={other} onChange={setBasis} />}>
          {results.length ? <Table id="results" tall cols={["Quarter ended", ...RESULT_COLUMNS.map(([, label]) => N(label)), "Published", ""]}>
            {results.map((r) => <tr key={r.id}><td>{day(r.period_end)}{r.is_revision ? " (revised)" : ""}{r.flags.length ? " (marked)" : ""}</td>
              {r.status === "parsed" ? RESULT_COLUMNS.map(([k]) => <td key={k} className="n">{fact(r.facts, k)}</td>)
                : <td colSpan={RESULT_COLUMNS.length}>{r.status === "listed" ? "Waiting to load" : r.error ?? "No structured file"}</td>}
              <td>{when(r.published_at)}</td><td><Source url={r.source_url} /></td></tr>)}
          </Table> : <Notice>None loaded yet.</Notice>}
          {results.some((r) => r.flags.length) && <>
            <h3>Marked results</h3>
            <Table id="marked-results" tall cols={["Quarter ended", "Why"]}>
              {results.flatMap((r) => r.flags.map((f) => <tr key={r.id + f}><td>{day(r.period_end)}</td><td className="detail">{f}</td></tr>))}</Table>
            <Notice>These files contradict themselves. The figures are kept as filed; check the original before relying on them.</Notice>
          </>}
          <Notice>Revenue is interest earned for banks and net premium for insurers. EPS here is as reported and not adjusted for later splits or bonuses.</Notice>
        </Card>
        <div className="even">
          <Card title="Corporate actions">
            {data.actions.length ? <Table id="actions" tall cols={["Ex-date", "Action"]}>
              {data.actions.map((a, i) => <tr key={i}><td>{day(a.ex_date)}</td><td className="detail">{a.subject}</td></tr>)}</Table> : <Notice>None loaded yet.</Notice>}
          </Card>
          <Card title="Filings">
            {data.announcements.length ? <Table id="filings" tall cols={["Published", "Category", "Summary", ""]}>
              {data.announcements.map((a, i) => <tr key={i}><td>{when(a.published_at)}</td><td>{a.category}</td><td className="detail">{a.summary}</td><td><Source url={a.attachment_url}>Open</Source></td></tr>)}</Table> : <Notice>None since collection began on 25 December 2026.</Notice>}
          </Card>
        </div>
      </>}
      <div>{!!more?.owners.length && <Fold title="Owners by quarter" note={`${more.owners.length} quarters`}><OwnersTable owners={more.owners} /></Fold>}
        {!!more?.deals.length && <Fold title="Bulk and block deals" note={`${more.deals.length} most recent, newest ${day(more.deals[0].deal_date)}`}>
          <Table id="deals" tall cols={["Day", "Kind", "Client", "Side", N("Shares"), N("Price"), N("₹ crore"), "Institution"]}>{more.deals.map((x, i) => <tr key={i}><td>{day(x.deal_date)}</td><td>{x.kind === "bulk" ? "Bulk" : "Block"}</td><td className="detail">{x.client}</td><td>{x.side === "BUY" ? "Bought" : "Sold"}</td>
            <td className="n">{num(x.quantity, 0)}</td><td className="n">{num(x.price)}</td><td className="n">{num(x.value / 1e7, 1)}</td><td>{x.institution ? "Yes" : "–"}</td></tr>)}</Table>
          <Notice>Whether a client is an institution is judged by its name, so a few will be wrong. Prices are as quoted that day.</Notice></Fold>}
        {!!data.flags.length && <Fold title="Marked prices" note={many(data.flags.length, "bar")}>
          <Table id="marked" tall cols={["Bar", "Type", "Why"]}>
            {data.flags.map((f) => <tr key={f.kind + f.ts}><td>{f.interval === "day" ? day(f.session_date) : when(f.ts)}</td>
              <td>{f.kind === "demerger" ? "Demerger" : "Wrong 15-minute bar"}</td><td className="detail">{f.note}</td></tr>)}</Table>
          <Notice>Prices are kept as Kite supplied them. These bars are marked so that later calculations can skip them.</Notice></Fold>}</div>
    </div></>;
}
