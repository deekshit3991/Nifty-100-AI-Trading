import type { ReactNode } from "react";

const ICONS = { good: "✓", warning: "!", critical: "✕", idle: "•" } as const;
export type Tone = keyof typeof ICONS;

export const Badge = ({ tone, children }: { tone: Tone; children: ReactNode }) => (
  <span className="badge"><i className={`dot ${tone}`} aria-hidden="true">{ICONS[tone]}</i>{children}</span>
);

export const Card = ({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) => (
  <section className="card"><header><h2>{title}</h2>{action}</header>{children}</section>
);

export const Notice = ({ children }: { children: ReactNode }) => <p className="muted">{children}</p>;

export const Failed = ({ error }: { error?: string }) => (error ? <p role="alert" className="alert">{error}</p> : null);

/** Links come from stored data, so only web addresses are made clickable. */
export const Source = ({ url, children = "Source" }: { url?: string | null; children?: ReactNode }) =>
  url && /^https?:\/\//.test(url) ? <a href={url} target="_blank" rel="noreferrer noopener">{children}</a> : null;
