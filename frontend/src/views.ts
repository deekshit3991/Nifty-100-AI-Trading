import { useMemo } from "react";
import { post, price } from "./api";
import { useLive } from "./pulse";

/** Your own view of a company you did not buy: a lower price you wait for, or why you are not interested. */
export type View = {
  id: number; symbol: string; name: string; kind: "wait" | "no"; level: number | null; why: string[]; note: string; at: string; price: number | null; now: number | null; now_at: string | null; now_on: string | null; away: number | null;
  reached: boolean; reached_at: string | null; since: "up" | "at" | "through" | null; ended_at: string | null; ended_how: "changed" | "removed" | "bought" | null;
};
export type Wish = { kind: "wait" | "no"; level: number | null; why: string[]; note: string };

const NONE: View[] = [];
export const useViews = () => useLive().views ?? NONE;
/** The open views: those whose price is reached first, then the nearest. */
export function usePlaced() { const all = useViews(); return useMemo(() => all.filter((v) => !v.ended_at).sort((a, b) => Number(b.reached) - Number(a.reached) || (a.away ?? 999) - (b.away ?? 999)), [all]); }
export const useView = (symbol: string) => usePlaced().find((v) => v.symbol === symbol);
/** Decided for now: it does not ask for an answer until its price is reached. */
export const settled = (v?: View) => !!v && !v.reached;

/** The zone that is followed: from your price down to 1% below it. */
export const zone = (level: number) => ({ low: level * .99, high: level });
/** Whether the price has turned up since it reached yours, in words. */
export const turned = (v: View, now = v.now) => (now == null || !v.level ? "" : `It is at ${price(now)} now${now > v.level ? ", back above your price, so it has turned up" : now < zone(v.level).low ? ", more than 1% below your price, so it did not hold" : " and has not turned up yet"}.`);

/** Save or remove a view, renew what the pages show, and offer to take it back. */
export function useChange() {
  const { say, reload, renewViews } = useLive(), after = () => { void renewViews(); reload(); };
  const back = (id: number) => async () => { try { await post(`views/${id}/undo`); } catch (e) { say((e as Error).message); } after(); };
  return {
    save: async (symbol: string, wish: Wish, text: string) => { const x = await post<{ id: number }>(`instruments/${encodeURIComponent(symbol)}/view`, wish); after(); say(text, back(x.id)); },
    end: async (symbol: string, text: string) => { try { const x = await post<{ id: number }>(`instruments/${encodeURIComponent(symbol)}/view/end`); say(text, back(x.id)); } catch (e) { say((e as Error).message); } after(); },
  };
}
