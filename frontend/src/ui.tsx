import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";

const ICONS = { good: "✓", warning: "!", critical: "✕", idle: "•" } as const;
export type Tone = keyof typeof ICONS;

export const Badge = ({ tone, children }: { tone: Tone; children: ReactNode }) => (
  <span className="badge"><i className={`dot ${tone}`} aria-hidden="true">{ICONS[tone]}</i>{children}</span>
);

export const Card = ({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) => (
  <section className="card"><header><h2>{title}</h2>{action}</header>{children}</section>
);

/** A card that stays closed until it is wanted. */
export const Fold = ({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) => (
  <details className="card fold"><summary><h2>{title}</h2>{note && <span className="muted">{note}</span>}</summary>{children}</details>
);

export const Notice = ({ children }: { children: ReactNode }) => <p className="muted">{children}</p>;

export const Failed = ({ error }: { error?: string }) => (error ? <p role="alert" className="alert">{error}</p> : null);

/** Links come from stored data, so only web addresses are made clickable. */
export const Source = ({ url, children = "Source" }: { url?: string | null; children?: ReactNode }) =>
  url && /^https?:\/\//.test(url) ? <a href={url} target="_blank" rel="noreferrer noopener">{children}</a> : null;

export function Segmented<T extends string>({ label, options, value, onChange }: { label: string; options: readonly T[]; value: T; onChange: (v: T) => void }) {
  return <div className="segmented" role="group" aria-label={label}>
    {options.map((o) => <button key={o} aria-pressed={o === value} onClick={() => onChange(o)}>{o}</button>)}</div>;
}

export const Check = ({ on, set, disabled, children }: { on: boolean; set: (v: boolean) => void; disabled?: boolean; children: ReactNode }) => (
  <label className={`check${disabled ? " off" : ""}`}><input type="checkbox" checked={on && !disabled} disabled={disabled} onChange={(e) => set(e.target.checked)} />{children}</label>
);

/** State remembered in this browser. Unreadable or blocked storage just means the default. */
export function useSaved<T>(key: string, initial: T) {
  const [value, setValue] = useState<T>(() => {
    try { const s = localStorage.getItem(key); return s ? JSON.parse(s) as T : initial; } catch { return initial; }
  });
  useEffect(() => { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* not saved */ } }, [key, value]);
  return [value, setValue] as const;
}

export type Col = string | { label: string; n?: boolean };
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
    <div className="track">{mid != null && <i className="mid" style={{ left: at(mid) }} />}<i className="now" style={{ left: at(now) }} /></div>
    <div className="ends"><span>{format(low)}</span><span>{format(high)}</span></div></div>;
}
