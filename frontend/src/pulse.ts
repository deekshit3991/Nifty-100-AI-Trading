import { createContext, useContext, useEffect, useState } from "react";
import type { Told } from "./Business";
import type { Label } from "./Deep";
import type { View } from "./views";

export type Alert = { id: number; symbol: string; name: string; what: "stop" | "target"; on: string; at: string | null; stop: number; target: number; pct: number | null; price: number | null };
export type Pulse = {
  now: string; today: string; trades: boolean; next: string; begin: string; asked: boolean; priced_at: string | null; alerts: Alert[]; kite: { configured: boolean; connected: boolean; expires_at: string | null };
  list: { date: string; live: boolean; at: string; count: number; left: number; until: string } | null;
  run: { status: string; started_at: string; finished_at: string | null; progress: string | null; error: string | null } | null;
  nifty: { price: number; close: number | null; at: string } | null;
};
/** off: no trading today. early: before 09:15. open: until 15:00. list: until 15:15, when the price is taken. late: until the close. after: the evening. */
export type Phase = "off" | "early" | "open" | "list" | "late" | "after";
type Live = { p?: Pulse; behind: number; reload: () => void; say: (text: string, undo?: () => void) => void; research?: Label[]; renew: () => void; views?: View[]; renewViews: () => Promise<void>; business?: Told[]; renewBusiness: () => Promise<void> };

export const LiveContext = createContext<Live>({ behind: 0, reload: () => {}, say: () => {}, renew: () => {}, renewViews: async () => {}, renewBusiness: async () => {} });
export const useLive = () => useContext(LiveContext);

export const LIST = 15 * 3600, TAKEN = LIST + 900, LATEST = LIST + 1500, CLOSE = LIST + 1800;
/** Seconds since midnight in India, by the clock of the app's own server. */
export const seconds = (behind: number) => ((Date.now() + behind) / 1000 + 19800) % 86400;

export function phaseAt(p: Pulse, at: number): Phase {
  return !p.trades ? "off" : at < 9.25 * 3600 ? "early" : at < LIST ? "open" : at < TAKEN ? "list" : at < CLOSE ? "late" : "after";
}

/** The part of the day. It changes by itself when the time comes. */
export function usePhase(): Phase | undefined {
  const { p, behind } = useLive(), read = () => (p ? phaseAt(p, seconds(behind)) : undefined), [phase, set] = useState(read);
  useEffect(() => {
    set(read());
    const t = setInterval(() => set(read()), 1000);
    return () => clearInterval(t);
  }, [p, behind]);  // eslint-disable-line
  return phase ?? read();
}

export function useSeconds() {
  const { behind } = useLive(), [at, set] = useState(() => seconds(behind));
  useEffect(() => { const t = setInterval(() => set(seconds(behind)), 1000); return () => clearInterval(t); }, [behind]);
  return at;
}
