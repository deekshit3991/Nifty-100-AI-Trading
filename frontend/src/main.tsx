import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Coverage } from "./Coverage";
import { Market } from "./Market";
import { Paper } from "./Paper";
import { Research } from "./Research";
import { Screen } from "./Screen";
import { Status } from "./Status";
import { Stock } from "./Stock";
import { Strategy } from "./Strategy";
import "./style.css";

const PAGES = ["Status", "Market", "Screen", "Strategy", "Paper", "Stock", "Coverage", "Research"] as const;
const read = () => {
  const [page, arg] = location.hash.slice(1).split("/");
  return { page: PAGES.find((p) => p.toLowerCase() === page) ?? "Status", symbol: arg ? decodeURIComponent(arg) : "NIFTY 50" };
};

function App() {
  const [at, setAt] = useState(read);
  useEffect(() => {
    const f = () => setAt(read());
    addEventListener("hashchange", f);
    return () => removeEventListener("hashchange", f);
  }, []);
  const open = (s: string) => { location.hash = `stock/${encodeURIComponent(s)}`; };
  return (
    <>
      <nav aria-label="Pages"><span className="brand"><i aria-hidden="true">N</i>Nifty 100 data</span>{PAGES.map((p) => <a key={p} href={`#${p.toLowerCase()}`} aria-current={p === at.page ? "page" : undefined}>{p}</a>)}</nav>
      <main>
        {at.page === "Status" && <Status />}
        {at.page === "Market" && <Market />}
        {at.page === "Screen" && <Screen />}
        {at.page === "Strategy" && <Strategy />}
        {at.page === "Paper" && <Paper />}
        {at.page === "Coverage" && <Coverage open={open} />}
        {at.page === "Stock" && <Stock key={at.symbol} symbol={at.symbol} open={open} />}
        {at.page === "Research" && <Research />}
      </main>
    </>
  );
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
