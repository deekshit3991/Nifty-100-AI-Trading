import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { num, pct } from "./api";

export type Tone = "good" | "warning" | "critical" | "idle" | "blue";
const LOOK: Record<Tone, string> = { good: "yes", warning: "warn", critical: "bad", idle: "", blue: "blue" };

export const Badge = ({ tone, children }: { tone: Tone; children: ReactNode }) => <span className={`tag ${LOOK[tone]}`}>{children}</span>;

export const Card = ({ title, action, children }: { title: ReactNode; action?: ReactNode; children: ReactNode }) => (
  <section className="sec"><header><h2>{title}</h2>{action && <div className="mut s">{action}</div>}</header>{children}</section>
);

/** A section that stays closed until it is wanted. */
export const Fold = ({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) => (
  <details className="fold"><summary><h2>{title}</h2>{note && <span className="mut s">{note}</span>}</summary>{children}</details>
);

export const Notice = ({ children }: { children: ReactNode }) => <p className="mut s">{children}</p>;
export const Loading = () => <p className="wrap empty">Loading…</p>;
export const Failed = ({ error }: { error?: string }) => (error ? <p role="alert" className="note bad">{error}</p> : null);

/** Links come from stored data, so only web addresses are made clickable. */
export const Source = ({ url, children = "Source" }: { url?: string | null; children?: ReactNode }) =>
  url && /^https?:\/\//.test(url) ? <a href={url} target="_blank" rel="noreferrer noopener">{children}</a> : null;

export const Head = ({ title, text, children, now, above }: { title: ReactNode; text?: ReactNode; children?: ReactNode; now?: boolean; above?: ReactNode }) => (
  <section className={`head${now ? " now" : ""}`}>{above && <div className="wrap above">{above}</div>}<div className="wrap"><div><h1>{title}</h1>{text && <p>{text}</p>}</div>{children}</div></section>
);

/** Views of one page. They sit inside that page. */
export const Views = ({ list, at, label }: { list: [string, ReactNode][]; at: string; label: string }) => (
  <nav className="seg views" aria-label={label}>{list.map(([h, t]) => <a key={h} href={h} aria-current={h === at ? "page" : undefined}>{t}</a>)}</nav>
);

export const Figs = ({ list }: { list: [string, ReactNode, string?][] }) => <dl className="figs">{list.map(([k, v, c]) => <div key={k}><dt>{k}</dt><dd className={c}>{v}</dd></div>)}</dl>;

export function Segmented<T extends string>({ label, options, value, onChange }: { label: string; options: readonly T[]; value: T; onChange: (v: T) => void }) {
  return <div className="seg" role="group" aria-label={label}>
    {options.map((o) => <button key={o} aria-pressed={o === value} onClick={() => onChange(o)}>{o}</button>)}</div>;
}

export const Check = ({ on, set, disabled, children }: { on: boolean; set: (v: boolean) => void; disabled?: boolean; children: ReactNode }) => (
  <label className={`check${disabled ? " off" : ""}`}><input type="checkbox" checked={on && !disabled} disabled={disabled} onChange={(e) => set(e.target.checked)} />{children}</label>
);

export const Meter = ({ name, value, text, says }: { name: ReactNode; value: number | null; text?: ReactNode; says?: string }) => (
  <div className="meter"><span>{name}</span><span className="bar1"><i style={{ width: `${value ?? 0}%` }} /></span><b>{says ?? num(value, 0)}</b>{text && <p>{text}</p>}</div>
);

/** Where a purchase stands between its stop, 10% below, and its target, 10% above. */
export const Runway = ({ move }: { move: number }) => {
  const at = 50 + 5 * Math.max(-10, Math.min(10, move));
  return <div className={`track ${move >= 0 ? "up" : "down"}`} role="img" aria-label={`${pct(move)} since the purchase, between the stop at −10% and the target at +10%`}><i style={{ left: `${Math.min(50, at)}%`, width: `${Math.abs(at - 50)}%` }} /><em /><b style={{ left: `${at}%` }} /></div>;
};

/** A window over the page. Escape, a click outside or a button closes it. */
export function Dialog({ open, close, label, className, children }: { open: boolean; close: () => void; label: string; className?: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => { const d = ref.current!; if (open && !d.open) d.showModal(); if (!open && d.open) d.close(); }, [open]);
  return <dialog ref={ref} className={className} aria-label={label} onClose={close} onClick={(e) => { if (e.target === ref.current) close(); }}>{open && children}</dialog>;
}

/** Width of an element, for charts that are drawn to fit. */
export function useWidth(start = 900) {
  const box = useRef<HTMLElement>(null), [W, set] = useState(start);
  useEffect(() => {
    const watch = new ResizeObserver(([e]) => set(Math.max(280, Math.round(e.contentRect.width))));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);
  return [box, W] as const;
}

export const nice = (lo: number, hi: number, k = 5) => {
  const raw = (hi - lo) / k || 1, m = 10 ** Math.floor(Math.log10(raw)), step = [1, 2, 2.5, 5, 10].map((x) => x * m).find((x) => x >= raw)!, out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) out.push(v);
  return out;
};

/** State remembered in this browser. Unreadable or blocked storage just means the default. */
export function useSaved<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() => {
    try { const s = localStorage.getItem(key); return s ? JSON.parse(s) as T : initial; } catch { return initial; }
  });
  useEffect(() => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* not saved */ } }, [key, value]);
  return [value, setValue] as const;
}

export type Col = string | { label: string; n?: boolean };
export const N = (label: string) => ({ label, n: true });
const MIN = 48;

/** A table whose columns can be resized: drag a header's right edge, or focus it and use the arrow keys.
    Double-click an edge to go back to automatic widths. */
export function Table({ id, cols, tall, children }: { id: string; cols: Col[]; tall?: boolean | "page"; children: ReactNode }) {
  const [saved, save] = useSaved<number[] | null>(`widths:${id}`, null);
  const widths = Array.isArray(saved) && saved.length === cols.length && saved.every((w) => w >= MIN) ? saved : null;
  const head = useRef<HTMLTableRowElement>(null);
  const drag = useRef<{ x: number; from: number[] } | null>(null);
  const measure = () => widths ?? Array.from(head.current!.cells, (c) => Math.max(MIN, Math.round(c.getBoundingClientRect().width)));
  const resized = (from: number[], i: number, by: number) => from.map((w, k) => (k === i ? Math.max(MIN, Math.round(w + by)) : w));
  const down = (e: PointerEvent<HTMLElement>) => {
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    drag.current = { x: e.clientX, from: measure() };
  };
  const key = (e: KeyboardEvent, i: number) => {
    const by = { ArrowLeft: -16, ArrowRight: 16 }[e.key];
    if (by) { e.preventDefault(); save(resized(measure(), i, by)); }
  };
  return (
    <div className={`scroll${tall ? " tall" : ""}${tall === "page" ? " page" : ""}`}>
      <table className={widths ? "fixed" : ""} style={widths ? { width: widths.reduce((a, b) => a + b, 0) } : undefined}>
        {widths && <colgroup>{widths.map((w, i) => <col key={i} style={{ width: w }} />)}</colgroup>}
        <thead><tr ref={head}>{cols.map((c, i) => {
          const { label, n } = typeof c === "string" ? { label: c, n: false } : c;
          return <th key={i} className={n ? "n" : ""}>{label}
            <span className="grip" role="separator" aria-orientation="vertical" tabIndex={0} aria-label={`Resize ${label || "last"} column`} title="Drag to resize. Double-click to reset."
              onPointerDown={down} onPointerMove={(e) => { if (drag.current) save(resized(drag.current.from, i, e.clientX - drag.current.x)); }}
              onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}
              onDoubleClick={() => save(null)} onKeyDown={(e) => key(e, i)} /></th>;
        })}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}

/** Where today's value sits between its own lowest and highest. */
export function RangeBar({ low, high, now, mid, format }: { low: number; high: number; now: number; mid?: number | null; format: (v: number) => string }) {
  const id = useId();
  const at = (v: number) => `${Math.max(0, Math.min(1, (v - low) / (high - low || 1))) * 100}%`;
  return <div className="range" role="img" aria-labelledby={id}>
    <span id={id} hidden>{`Now ${format(now)}, between ${format(low)} and ${format(high)}${mid ? `, middle value ${format(mid)}` : ""}`}</span>
    <div className="rail">{mid != null && <i className="mid" style={{ left: at(mid) }} />}<i className="here" style={{ left: at(now) }} /></div>
    <div className="ends"><span>{format(low)}</span><span>{format(high)}</span></div></div>;
}
