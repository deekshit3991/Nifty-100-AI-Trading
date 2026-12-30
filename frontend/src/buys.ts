import { useEffect } from "react";
import { useApi } from "./api";
import { useLive, usePhase } from "./pulse";

export type Turn = { from: string; to: string; price: number; kind: "low" | "high" };
export type Level = { low: number; high: number; chart: "week" | "day"; turns: Turn[] };
export type Reason = { kind: string; text: string; url?: string | null };
export type How = "target" | "stop" | "open";
/** The price of the last minute. `close` is the close of the session before. */
export type Now = { price: number; low: number | null; high: number | null; close: number | null; at: string };
export type Past = {
  id: number; symbol: string; name: string; industry: string; large: boolean; sector: string | null; session_date: string; live: boolean; given_at: string; price: number; stop: number; target: number; quality: number; valuation: number;
  base: number; research: number; conviction: number; index_ok: boolean; counted: boolean | null; entry: number | null; exit_date: string | null; exit: number | null; exit_kind: How | null; sessions: number | null; result_pct: number | null;
  skipped_at: string | null; approved: boolean;
};
export type Idea = Past & {
  reasons: { lead?: string; for: Reason[]; against: Reason[]; moves?: { points: number; text?: string }[] }; facts: { points: Record<string, number>; levels: Level[]; index: Level[] | null; traded: number };
  held: string | null; first: string | null; quantity: number; now: Now | null;
};
export type Order = {
  id: number; idea_id: number; symbol: string; name: string; industry: string; quantity: number; status: "waiting" | "held" | "selling" | "sold"; approved_at: string; bought_at: string | null; entry: number | null; stop: number | null; target: number | null;
  sell_asked_at: string | null; sold_at: string | null; exit: number | null; costs: number | null; dividends: number | null; profit: number | null; result_pct: number | null; last_price: number | null; last_date: string | null;
  touched: "stop" | "target" | null; touched_on: string | null; touched_at: string | null; asked: number; at: string | null; before?: number | null;
};
export type Sum = { trades: number; open?: number; won?: number; after?: number; lead?: number; t?: number | null; sessions?: number };
export type Part = { companies: number; all: Sum; years: Record<string, Sum>; steps: (Sum & { key: string; name: string })[]; every: Sum; upper: Sum; lower: Sum; passes: boolean; account: { trades: number; missed: number; value: number; fall: number; holding: number; holding_fall: number } };
export type Study = { until: string; passes: boolean; parts: { new: Part; large: Part; all: Part } };
export type Near = { symbol: string; name: string; industry: string; price: number; low: number; high: number; away: number; quality: number; valuation: number; why: string | null; now: Now | null };
export type ListDay = {
  date: string; live: boolean; decided_at: string; companies: number; near: Near[]; until: string;
  background: { market: { date: string; score: number | null; regime: string } | null; research: { date: string; summary: string | null; macro: string | null } | null; themes: { theme: string; outlook: string; why_it_matters: string; what_to_watch: string; symbols: string[] }[] };
};
export type Page = {
  begin: string; today: string; study: Study | null; orders: Order[]; limits: { size: number; most: number; sector: number }; day: ListDay | null; loading?: { loaded: number; total: number };
  groups?: { industry: string; ideas: Idea[] }[]; past?: Past[]; record?: { live: Sum; index: Sum }; mine?: { trades: number; profit: number; won: number; open: number };
};

/** The list and your purchases, renewed with the prices while the market is open. */
export function useBuys() {
  const phase = usePhase(), { p } = useLive(), open = phase === "open" || phase === "list" || phase === "late", got = useApi<Page>("buys", open ? 20000 : 60000), newest = `${p?.list?.at} ${p?.list?.count}`;
  useEffect(() => { if (p?.list) got.reload(); }, [newest]);  // eslint-disable-line
  return got;
}

export const isOpen = (o: Order) => o.status !== "sold";
export const move = (o: Order) => (o.entry && o.last_price ? 100 * (o.last_price / o.entry - 1) : null);
/** Weakest first; a purchase that still waits for its price comes before them. */
export const weakest = (list: Order[]) => [...list].sort((a, b) => (move(a) ?? -99) - (move(b) ?? -99));

export type Choice = "yes" | "no" | "held" | null;
export const choice = (x: Idea, orders: Order[]): Choice => (orders.some((o) => o.idea_id === x.id && isOpen(o)) ? "yes" : x.skipped_at ? "no" : x.held ? "held" : null);
export const above = (n: Near) => Math.max(0, n.now ? 100 * (n.now.price / n.high - 1) : n.away);

/** What the test on past data said, in one line. */
export const verdict = (s: Study | null) => {
  const n = s?.parts.new.all;
  return !n || n.after == null ? "This strategy has not been tested on past data yet." : s!.passes ? `It passed the test on past data: ${n.after.toFixed(2)}% a trade after costs.`
    : `The strategy failed its test on past data: a trade ${n.after < 0 ? "lost" : "made"} ${Math.abs(n.after).toFixed(2)}% on average after costs.`;
};
