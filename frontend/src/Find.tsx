import { useMemo, useState, type KeyboardEvent } from "react";
import { companyLink, many, pct, plain, price, tone, trade, useApi } from "./api";
import { Badge, Failed, useSaved } from "./ui";

export type Name = { symbol: string; name: string; industry: string | null; kind: "stock" | "index" | "global" | "fund"; large: boolean; price: number | null; day: number | null; held: boolean; listed: boolean };

const letters = (t: string) => t.toLowerCase().replace(/[^a-z0-9& ]/g, " ").split(" ").filter(Boolean);
const pairs = (t: string) => { const x = t.replace(/[^a-z0-9]/g, ""); return Array.from({ length: Math.max(0, x.length - 1) }, (_, k) => x.slice(k, k + 2)); };
/** How alike two words are, from 0 to 1, so that a spelling mistake still finds the company. */
const alike = (a: string, b: string) => { const x = pairs(a), y = pairs(b), left = [...y]; let n = 0; for (const p of x) { const k = left.indexOf(p); if (k >= 0) { left.splice(k, 1); n += 1; } } return x.length + y.length ? 2 * n / (x.length + y.length) : 0; };

/** 0 is the best match: the symbol, then the start of the name, any word of the name, its first letters (HUL, SBI), and the sector. */
export function rank(c: Name, asked: string): number | null {
  const w = asked.trim().toLowerCase(), words = letters(w), symbol = c.symbol.toLowerCase(), name = letters(c.name), first = name.map((x) => x[0]).join("");
  if (!words.length) return null;
  if (symbol === w) return 0;
  if (symbol.startsWith(w) || name.join(" ").startsWith(words.join(" "))) return 1;
  if (words.every((x) => name.some((n) => n.startsWith(x)))) return 2;
  if (w.length > 1 && first.startsWith(w.replace(/[^a-z0-9&]/g, ""))) return c.large && w.length > 2 ? 1 : 3;
  if (symbol.includes(w) || name.join(" ").includes(words.join(" "))) return 4;
  return c.industry && trade(c.industry).toLowerCase().includes(w) ? 5 : null;
}

const SHOWN = 12;
export function search(all: Name[], asked: string) {
  const found = all.flatMap((c) => { const r = rank(c, asked); return r == null ? [] : [{ c, r }]; }).sort((a, b) => a.r - b.r || Number(b.c.kind === "stock") - Number(a.c.kind === "stock") || Number(b.c.large) - Number(a.c.large) || a.c.name.localeCompare(b.c.name)).map((x) => x.c);
  if (found.length || asked.trim().length < 3) return { found, close: false };
  const w = asked.trim().toLowerCase(), like = all.map((c) => ({ c, a: Math.max(alike(w, c.symbol.toLowerCase()), alike(w, plain(c.name).toLowerCase()), ...letters(c.name).map((n) => alike(w, n))) }));
  return { found: like.filter((x) => x.a >= .5).sort((a, b) => b.a - a.a).slice(0, 6).map((x) => x.c), close: true };
}

/** Any company by name, symbol or sector. Before you type: your shares, the newest list, and what you looked at last. */
export function Find({ close }: { close: () => void }) {
  const { data: all, error } = useApi<Name[]>("names"), [q, setQ] = useState(""), [at, setAt] = useState(0), [last, keep] = useSaved<string[]>("looked-at", []);
  const { groups, more } = useMemo(() => {
    if (!all) return { groups: [] as [string, Name[]][], more: 0 };
    if (q.trim()) { const { found, close: guessed } = search(all, q); return { groups: [[guessed ? "Did you mean" : "", found.slice(0, SHOWN)]] as [string, Name[]][], more: found.length - SHOWN }; }
    const seen = new Set<string>(), once = (list: Name[]) => list.filter((c) => !seen.has(c.symbol) && seen.add(c.symbol));
    return { groups: ([["Looked at last", once(last.flatMap((s) => all.find((c) => c.symbol === s) ?? []).slice(0, 4))], ["Your holdings", once(all.filter((c) => c.held))], ["On the newest list", once(all.filter((c) => c.listed))]] as [string, Name[]][]).filter(([, l]) => l.length), more: 0 };
  }, [all, q, last]);
  const flat = groups.flatMap(([, l]) => l), firms = all?.filter((c) => c.kind === "stock").length;
  const go = (c: Name) => { keep([c.symbol, ...last.filter((s) => s !== c.symbol)].slice(0, 8)); close(); location.hash = companyLink(c.symbol); };
  const key = (e: KeyboardEvent) => {
    const m = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (m && flat.length) { e.preventDefault(); const k = (at + m + flat.length) % flat.length; setAt(k); document.getElementById(`found-${k}`)?.scrollIntoView({ block: "nearest" }); }
    if (e.key === "Enter" && flat[at]) { e.preventDefault(); go(flat[at]); }
  };
  let k = -1;
  return <><input autoFocus type="search" role="combobox" aria-expanded="true" aria-controls="found" aria-activedescendant={flat[at] ? `found-${at}` : undefined} placeholder={firms ? `Search ${firms} companies by name or symbol` : "Search a company"} autoComplete="off" spellCheck={false} aria-label="Search a company" value={q} onChange={(e) => { setQ(e.target.value); setAt(0); }} onKeyDown={key} />
    <Failed error={error} />
    <div className="found" id="found" role="listbox" aria-label="Companies">{groups.map(([title, list]) => <div key={title} role="group" aria-label={title || "Results"}>{title && list.length > 0 && <h3>{title}</h3>}{list.map((c) => { k += 1; const n = k; return <button key={c.symbol} id={`found-${n}`} role="option" aria-selected={n === at} tabIndex={-1} onPointerMove={() => n !== at && setAt(n)} onClick={() => go(c)}>
      <span><b>{plain(c.name)}</b> {c.held && title !== "Your holdings" && <Badge tone="blue">You own it</Badge>} {c.listed && title !== "On the newest list" && <Badge tone="good">On the list</Badge>}<small>{c.symbol}, {c.kind === "stock" || c.kind === "fund" ? trade(c.industry) || "no sector yet" : c.kind === "index" ? "index" : "overseas index"}</small></span>
      {c.price != null && <span className="r">{c.kind === "stock" || c.kind === "fund" ? price(c.price) : price(c.price).slice(1)}<small className={tone(c.day)}>{pct(c.day)}</small></span>}</button>; })}</div>)}
      {!all && !error && <p className="empty">Loading…</p>}{all && !flat.length && <p className="empty">{q.trim() ? `No company called “${q.trim()}” among the ${firms} the app follows.` : "Type a name, a symbol or a sector."}</p>}</div>
    {all && flat.length > 0 && <p className="s mut foot">{more > 0 ? `${many(more, "more match", "more matches")}. Type on to narrow it down. ` : ""}Prices of the last close.</p>}</>;
}
