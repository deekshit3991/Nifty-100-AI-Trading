import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { day, many, num, post, useApi, when } from "./api";
import { Badge, Failed, Figs, Head, Loading, N, Notice, Table, useSaved, Views } from "./ui";

type Column = { name: string; type: string; nullable: boolean; key: boolean; link: { table: string; column: string } | null; default: boolean; about: string };
type TableInfo = { name: string; group: string; about: string; rows: number; exact: boolean; unique: string[][]; columns: Column[] };
export type Schema = { groups: string[]; tables: TableInfo[]; queries: { name: string; about: string; sql: string }[]; limit: number; seconds: number };
type Value = string | number | boolean | null;
type Stat = { name: string; kind: "number" | "day" | "time" | "text" | "yes or no" | "structured"; empty_pct: number | null; low?: Value; high?: Value; mean?: number | null; median?: number | null; different?: number };
type Statistics = { table: string; rows: number; sampled: boolean; columns: Stat[]; covers: { column: string; from: string; to: string } | null };
type Result = { columns: string[]; rows: Value[][]; more: boolean; limit: number; seconds: number };

const VIEWS = ["map", "dictionary", "statistics", "query"] as const;
const big = (v: number) => (v >= 1e7 ? `${num(v / 1e7, 2)} crore` : v >= 1e5 ? `${num(v / 1e5, 1)} lakh` : num(v, 0));
const size = (t: TableInfo) => `${t.exact ? "" : "about "}${big(t.rows)}`;
const To = ({ t, view = "map" }: { t: string; view?: string }) => <a href={`#database/${view}/${t}`}><code>{t}</code></a>;
/** Keys and rules of one column in words. */
const rules = (t: TableInfo, c: Column) => [c.key && "names the row", !c.key && t.unique.some((u) => u.length === 1 && u[0] === c.name) && "never twice the same", !c.nullable && !c.key && "always filled", c.default && "filled in by itself"].filter(Boolean).join(", ");
const together = (t: TableInfo) => t.unique.filter((u) => u.length > 1).map((u) => u.join(" + "));

export function Database({ view, name }: { view?: string; name?: string }) {
  const { data: d, error } = useApi<Schema>("database"), at = VIEWS.find((v) => v === view) ?? "map", [last, keep] = useSaved("database-table", "buy_idea");
  const picked = d?.tables.find((t) => t.name === name)?.name ?? d?.tables.find((t) => t.name === last)?.name ?? d?.tables[0].name;
  if (picked && picked !== last) keep(picked);
  if (!d || !picked) return error ? <><Head title="Database" /><div className="wrap body"><Failed error={error} /></div></> : <Loading />;
  const [title, text] = {
    map: [`${d.tables.length} tables, about ${big(d.tables.reduce((a, t) => a + t.rows, 0))} rows`, "Select a table to see what it holds and what it links to. The dot sits at the table that is referred to."], dictionary: ["What every column means", "Search by any word: a table, a column or what it stands for."],
    statistics: ["What is in each table", "How much is stored, for which days, and where there are gaps."], query: ["Ask the database", "Start from a ready-made question or write your own. This page can only read, never change anything."],
  }[at];
  return <><Head title={title} text={text} above={<Views label="Database views" at={`#database/${at}`} list={[["#database/map", "Map"], ["#database/dictionary", "Dictionary"], ["#database/statistics", "Statistics"], ["#database/query", "Query"]]} />} />
    <div className="wrap body"><Failed error={error} />{at === "map" ? <Atlas d={d} picked={picked} /> : at === "dictionary" ? <Dictionary d={d} /> : at === "statistics" ? <Numbers d={d} picked={picked} /> : <Workbench d={d} />}</div></>;
}

/** Every table by group. Only the links of the selected one are drawn, so they stay readable. */
function Atlas({ d, picked }: { d: Schema; picked: string }) {
  const box = useRef<HTMLDivElement>(null), sheet = useRef<HTMLElement>(null), [wires, setWires] = useState<{ d: string; x: number; y: number }[]>([]), [area, setArea] = useState([0, 0]);
  const links = useMemo(() => d.tables.flatMap((t) => t.columns.filter((c) => c.link).map((c) => ({ from: t.name, to: c.link!.table }))), [d]);
  const t = d.tables.find((x) => x.name === picked)!, used = [...new Set(links.filter((l) => l.to === picked && l.from !== picked).map((l) => l.from))], near = new Set(links.filter((l) => l.from === picked || l.to === picked).flatMap((l) => [l.from, l.to]));
  useLayoutEffect(() => {
    const draw = () => {
      const o = box.current!.getBoundingClientRect(), at = (name: string) => { const r = box.current!.querySelector(`[data-table="${name}"]`)!.getBoundingClientRect(); return { l: r.left - o.left, r: r.right - o.left, y: r.top - o.top + r.height / 2 }; };
      const me = at(picked), seen = new Set<string>(), out: typeof wires = [];
      for (const w of links) {
        if (w.from === w.to || (w.from !== picked && w.to !== picked) || seen.has(w.from + w.to)) continue;
        seen.add(w.from + w.to);
        // One trunk leaves the selected table; it turns off in the gap beside each table it reaches.
        const b = at(w.from === picked ? w.to : w.from), [sx, gx, ox] = b.l > me.r ? [me.r, b.l - 24, b.l] : b.r < me.l ? [me.l, b.r + 24, b.r] : [me.l, me.l - 16, b.l];
        const d1 = Math.sign(gx - sx), d2 = Math.sign(ox - gx), r = Math.min(8, Math.abs(b.y - me.y) / 2) * Math.sign(b.y - me.y), k = Math.abs(r), dot = w.to === picked ? [sx, me.y] : [ox, b.y];
        out.push({ d: `M${sx},${me.y}H${gx - d1 * k}Q${gx},${me.y} ${gx},${me.y + r}V${b.y - r}Q${gx},${b.y} ${gx + d2 * k},${b.y}H${ox}`, x: dot[0], y: dot[1] });
      }
      setWires(out); setArea([o.width, o.height]);
    };
    const watch = new ResizeObserver(draw);
    watch.observe(box.current!); draw();
    return () => watch.disconnect();
  }, [d, picked, links]);  // eslint-disable-line
  const pick = (name: string) => { const y = scrollY; location.replace(`#database/map/${name}`); requestAnimationFrame(() => { scrollTo(0, y); if (innerWidth <= 1120) sheet.current?.scrollIntoView({ behavior: "smooth" }); }); };
  return <div className="atlas"><div className="map" ref={box}><svg width={area[0]} height={area[1]} aria-hidden="true">{wires.map((w, k) => <g key={k}><path d={w.d} /><circle cx={w.x} cy={w.y} r="4" /></g>)}</svg>
    {d.groups.map((g) => <section key={g}><h3>{g}</h3>{d.tables.filter((x) => x.group === g).map((x) => <button key={x.name} data-table={x.name} title={x.about} className={`ent${near.has(x.name) ? " near" : ""}`} aria-pressed={x.name === picked} onClick={() => pick(x.name)}><code>{x.name}</code><span>{big(x.rows)}</span></button>)}</section>)}</div>
    <aside className="sheet" ref={sheet as never}><h2><code>{t.name}</code></h2><p>{t.about}.</p><p className="mut s">{size(t)} rows, {many(t.columns.length, "column")}. <a href={`#database/statistics/${t.name}`}>Statistics</a></p>
      {used.length > 0 && <p className="s after"><b>Used by</b> {used.map((x, k) => <span key={x}>{k > 0 && ", "}<To t={x} /></span>)}</p>}{together(t).length > 0 && <p className="s mut">Never twice the same: {together(t).join("; ")}.</p>}
      <ul className="cols">{t.columns.map((c) => <li key={c.name}><div><code>{c.name}</code><span className="mut">{c.type}</span>{c.key && <Badge tone="blue">Key</Badge>}{c.link && <span className="tag">to <To t={c.link.table} /></span>}</div><p>{c.about}</p></li>)}</ul></aside></div>;
}

function Dictionary({ d }: { d: Schema }) {
  const [q, setQ] = useState(""), words = q.trim().toLowerCase().split(/\s+/).filter(Boolean), has = (s: string) => words.every((w) => s.toLowerCase().includes(w));
  const found = d.tables.map((t) => ({ t, whole: has(`${t.name} ${t.about}`), columns: t.columns.filter((c) => has(`${t.name} ${c.name} ${c.about} ${c.type}`)) })).filter((x) => !words.length || x.whole || x.columns.length);
  return <><input type="search" className="field" placeholder="Search tables, columns and meanings" aria-label="Search the dictionary" value={q} onChange={(e) => setQ(e.target.value)} />
    <p className="mut found">{words.length ? found.length ? `${many(found.length, "table")} found.` : "Nothing found. Try a shorter word." : `${d.tables.length} tables with ${num(d.tables.reduce((n, t) => n + t.columns.length, 0), 0)} columns, each explained.`}</p>
    {d.groups.filter((g) => found.some((x) => x.t.group === g)).map((g) => <section key={g} className="grp"><h3 className="mut">{g}</h3>{found.filter((x) => x.t.group === g).map(({ t, whole, columns }) => <details key={`${t.name}${words.length > 0}`} open={words.length > 0 && found.length <= 6}><summary><code>{t.name}</code><span>{t.about}</span><span className="mut nw">{big(t.rows)}</span></summary>
      <Table id="dictionary" cols={["Column", "Type", "Meaning", "Rules", "Links to"]}>{(words.length && !whole ? columns : t.columns).map((c) => <tr key={c.name}><td><code>{c.name}</code></td><td className="mut">{c.type}</td><td className="detail">{c.about}</td><td className="mut detail">{rules(t, c)}</td><td>{c.link && <To t={c.link.table} />}</td></tr>)}</Table>
      {together(t).length > 0 && <Notice>Never twice the same: {together(t).join("; ")}.</Notice>}</details>)}</section>)}</>;
}

const figure = (v: Value | undefined, kind: Stat["kind"]) => (v == null ? "" : kind === "day" ? day(String(v)) : kind === "time" ? when(String(v)) : typeof v === "number" ? num(v, Math.abs(v) >= 1000 ? 0 : 2) : String(v));
const gaps = (v: number | null) => (v == null ? "" : v === 0 ? "None" : v < 0.1 ? "under 0.1%" : v > 99.9 && v < 100 ? "over 99.9%" : `${num(v, 1)}%`);

function Numbers({ d, picked }: { d: Schema; picked: string }) {
  const { data, error } = useApi<Statistics>(`database/${encodeURIComponent(picked)}/statistics`), t = d.tables.find((x) => x.name === picked)!;
  return <div className="pair2"><nav className="picks" aria-label="Tables">{[...d.tables].sort((a, b) => b.rows - a.rows).map((x) => <a key={x.name} href={`#database/statistics/${x.name}`} aria-current={x.name === picked ? "true" : undefined}><code>{x.name}</code><span className="mut">{big(x.rows)}</span></a>)}</nav>
    <div><label className="onlysmall">Table <select value={picked} onChange={(e) => { location.hash = `#database/statistics/${e.target.value}`; }}>{d.tables.map((x) => <option key={x.name}>{x.name}</option>)}</select></label>
      <h2><code>{t.name}</code></h2><p className="mut under">{t.about}. <a href={`#database/map/${t.name}`}>Columns and links</a></p><Failed error={error} />
      {!data ? !error && <Notice>Counting…</Notice> : <><Figs list={[["Rows", num(data.rows, 0)], ...(data.covers ? [["Covers", `${day(data.covers.from)} to ${day(data.covers.to)}`] as [string, string]] : []), ["Columns with gaps", `${data.columns.filter((c) => (c.empty_pct ?? 0) > 0).length} of ${data.columns.length}`]]} />
        {!data.rows ? <p className="note after">No rows yet.</p> : <><Table id="statistics" cols={["Column", N("Empty"), N("Lowest"), N("Highest"), N("Average"), N("Middle"), N("Different values")]}>
          {data.columns.map((c) => <tr key={c.name}><td><code>{c.name}</code></td><td className="n">{gaps(c.empty_pct)}</td><td className="n">{figure(c.low, c.kind)}</td><td className="n">{figure(c.high, c.kind)}</td>
            <td className="n">{c.kind === "yes or no" && c.mean != null ? `${num(c.mean * 100, 1)}% yes` : figure(c.mean, "number")}</td><td className="n">{figure(c.median, "number")}</td><td className="n">{c.different == null ? "" : num(c.different, 0)}</td></tr>)}</Table>
          <Notice>Average and middle leave out empty values. {data.sampled && "The table is large, so the middle and the different values come from about 2 lakh of its rows. "}Rows of different kinds share some columns, so a figure across the whole table may not mean much; use a query to look at one kind.</Notice></>}</>}</div></div>;
}

const cell = (v: Value) => (v == null ? <span className="mut">empty</span> : typeof v === "boolean" ? (v ? "yes" : "no") : typeof v === "number" ? num(v, 4) : /^\d{4}-\d\d-\d\d$/.test(v) ? day(v) : v);

function Workbench({ d }: { d: Schema }) {
  const [sql, setSql] = useSaved("database-query", d.queries[0].sql), [result, setResult] = useState<Result>(), [error, setError] = useState<string>(), [busy, setBusy] = useState(false);
  const chosen = d.queries.findIndex((q) => q.sql === sql), latest = useRef(0);
  const run = async (text = sql) => {
    const mine = ++latest.current;
    setBusy(true); setError(undefined);
    try { const r = await post<Result>("database/query", { sql: text }); if (mine === latest.current) setResult(r); }
    catch (e) { if (mine === latest.current) { setError((e as Error).message); setResult(undefined); } }
    if (mine === latest.current) setBusy(false);
  };
  useLayoutEffect(() => { void run(); }, []);  // eslint-disable-line
  const ask = (k: number) => { const q = d.queries[k]; if (q) { setSql(q.sql); void run(q.sql); } }, numeric = result?.columns.map((_, i) => result.rows.some((r) => typeof r[i] === "number") && result.rows.every((r) => r[i] == null || typeof r[i] === "number"));
  return <div className="pair2 ask"><nav className="picks tall" aria-label="Ready-made questions"><h3>Ready-made questions</h3>{d.queries.map((q, k) => <button key={q.name} aria-current={k === chosen ? "true" : undefined} onClick={() => ask(k)}><b>{q.name}</b><span className="mut">{q.about}</span></button>)}</nav>
    <div><label className="onlysmall">Question <select value={chosen} onChange={(e) => ask(Number(e.target.value))}>{chosen < 0 && <option value={-1}>Your own query</option>}{d.queries.map((q, k) => <option key={q.name} value={k}>{q.name}</option>)}</select></label>
      <label htmlFor="sql"><h2>{chosen >= 0 ? d.queries[chosen].name : "Your own query"}</h2></label>
      <textarea id="sql" spellCheck={false} rows={Math.min(16, sql.split("\n").length + 1)} value={sql} onChange={(e) => setSql(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); void run(); } }} />
      <div className="asking"><button className="btn go" disabled={busy || !sql.trim()} onClick={() => run()}>{busy ? "Running…" : "Run"}</button><span className="mut s">Or press Ctrl + Enter. A query stops after {d.seconds} seconds and shows at most {num(d.limit, 0)} rows.</span></div><Failed error={error} />
      {result && <><Notice>{result.more ? `The first ${num(result.rows.length, 0)} rows` : many(result.rows.length, "row")}, in {num(result.seconds)} s</Notice>
        {result.rows.length > 0 && <Table key={result.columns.join()} id={`query-${result.columns.join()}`} tall="page" cols={result.columns.map((c, i) => ({ label: c.replaceAll("_", " "), n: numeric![i] }))}>
          {result.rows.map((r, i) => <tr key={i}>{r.map((v, k) => <td key={k} className={numeric![k] ? "n" : typeof v === "string" && v.length > 60 ? "detail" : ""}>{cell(v)}</td>)}</tr>)}</Table>}</>}</div></div>;
}
