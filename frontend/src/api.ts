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
  useEffect(() => {
    reload();
    if (!refreshMs) return;
    const t = setInterval(reload, refreshMs);
    return () => clearInterval(t);
  }, [reload, refreshMs]);
  const fresh = state.path === path;
  return { data: fresh ? state.data : undefined, error: fresh ? state.error : undefined, reload };
}

const TZ = "Asia/Kolkata";
export const when = (t?: string | null) =>
  t ? new Date(t).toLocaleString("en-IN", { timeZone: TZ, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hour12: false }) : "–";
export const day = (d?: string | null) =>
  d ? new Date(`${d.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-IN", { timeZone: "UTC", day: "numeric", month: "short", year: "numeric" }) : "–";
export const num = (v: string | number | null | undefined, digits = 2) =>
  v == null ? "–" : Number(v).toLocaleString("en-IN", { maximumFractionDigits: digits });
export const crore = (v: string | number) => num(Number(v) / 1e7, 0);
