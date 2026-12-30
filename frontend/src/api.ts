import { useCallback, useEffect, useRef, useState } from "react";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`/api/v1/${path}`, init);
  if (!r.ok) {
    const body = await r.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `Request failed (${r.status})`);
  }
  return r.json();
}

export const post = <T,>(path: string, body?: unknown) =>
  call<T>(path, {
    method: "POST",
    headers: { "X-App": "nifty100", ...(typeof body === "string" ? {} : { "Content-Type": "application/json" }) },
    body: typeof body === "string" ? body : JSON.stringify(body ?? {}),
  });

/** Load a path, keep the last good data while refreshing, and ignore late replies. */
export function useApi<T>(path: string, refreshMs = 0) {
  const [state, setState] = useState<{ path: string; data?: T; error?: string }>({ path });
  const current = useRef(path);
  current.current = path;
  const reload = useCallback(async () => {
    if (!path) return;  // nothing to load yet
    try {
      const data = await call<T>(path);
      if (current.current === path) setState({ path, data });
    } catch (e) {
      if (current.current === path) setState((s) => ({ path, data: s.path === path ? s.data : undefined, error: (e as Error).message }));
    }
  }, [path]);
  useEffect(() => { reload(); }, [reload]);
  useEffect(() => {
    if (!refreshMs) return;
    const t = setInterval(reload, refreshMs), seen = () => { if (!document.hidden) reload(); };  // a hidden tab is slowed down by the browser
    document.addEventListener("visibilitychange", seen);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", seen); };
  }, [reload, refreshMs]);
  const fresh = state.path === path;
  return { data: fresh ? state.data : undefined, error: fresh ? state.error : undefined, reload };
}

// ---------- words and numbers ----------
const TZ = "Asia/Kolkata";
export const when = (t?: string | null) =>
  t ? new Date(t).toLocaleString("en-IN", { timeZone: TZ, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }) : "–";
export const clock = (t?: string | null) => (t ? new Date(t).toLocaleTimeString("en-IN", { timeZone: TZ, hour: "2-digit", minute: "2-digit", hour12: false }) : "–");
export const day = (d?: string | null) =>
  d ? new Date(`${d.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-IN", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }) : "–";
export const short = (d?: string | null) => (d ? new Date(`${d.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-IN", { timeZone: "UTC", day: "numeric", month: "short" }) : "–");
export const long = (d: string) => new Date(`${d}T00:00:00Z`).toLocaleDateString("en-IN", { timeZone: "UTC", weekday: "long", day: "numeric", month: "long", year: "numeric" });
/** The day in India of a moment, as 2026-12-30. */
export const istDay = (t: string | number) => new Date((typeof t === "string" ? Date.parse(t) : t) + 19800e3).toISOString().slice(0, 10);

export const num = (v: string | number | null | undefined, digits = 2) =>
  v == null ? "–" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: digits }).replace("-", "−");
export const fixed = (v: number, d = 2) => v.toLocaleString("en-IN", { minimumFractionDigits: d, maximumFractionDigits: d }).replace("-", "−");
export const crore = (v: string | number) => num(Number(v) / 1e7, 0);
const rounded = (v: number, d: number) => Number(v.toFixed(d));
export const plus = (v: number, d = 1) => { const x = rounded(v, d); return `${x > 0 ? "+" : x < 0 ? "−" : ""}${fixed(Math.abs(x), d)}`; };
export const pct = (v?: number | null, d = 1) => (v == null ? "–" : `${plus(v, d)}%`);
export const price = (v?: number | null) => (v == null ? "–" : `₹${fixed(v, v < 10000 ? 2 : 0)}`);
export const rupees = (v: number) => `${v < -0.5 ? "−" : ""}₹${num(Math.abs(Math.round(v)), 0)}`;
export const gain = (v: number) => `${v > 0.5 ? "+" : ""}${rupees(v)}`;
export const tone = (v?: number | null, d = 1) => (v == null ? "" : rounded(v, d) > 0 ? "up" : rounded(v, d) < 0 ? "down" : "");
export const many = (k: number, one: string, more = `${one}s`) => `${num(k, 0)} ${k === 1 ? one : more}`;
export const plain = (name: string) => name.replace(/ Ltd\.?$/, "");
const TRADE: Record<string, string> = { "Fast Moving Consumer Goods": "Consumer goods (FMCG)", "Oil Gas & Consumable Fuels": "Oil, gas and fuels" };
export const trade = (i?: string | null) => (i ? TRADE[i] ?? i : "");
export const companyLink = (s: string) => `#company/${encodeURIComponent(s)}`;
