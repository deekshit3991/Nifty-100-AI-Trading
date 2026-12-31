"""What every table and column means in plain words, and the ready-made questions. A test checks that nothing is missing."""

GROUPS = ("Companies and index", "Prices", "Results and events", "Futures and options", "Market background", "Scores", "Buy list", "Your shares", "Claude research", "Operations")

COMMON = {  # used where a table has no wording of its own
    "id": "Number of the row", "instrument_id": "The company or index, see instrument", "session_date": "Trading day", "run_id": "The load that wrote the row, see ingestion_run",
    "first_seen_at": "When this app first saw it", "published_at": "When it was made public", "computed_at": "When it was last worked out", "created_at": "When the row was made",
    "updated_at": "When it last changed", "source_url": "Where it came from", "version": "Version of the method", "interval": "day, or 15minute", "ts": "Start of the bar", "expiry": "Day the contract ends",
    "open": "First price", "high": "Highest price", "low": "Lowest price", "close": "Last price", "volume": "Shares traded", "error": "What went wrong, if anything", "content_hash": "Fingerprint of the content, to spot changes",
}

TABLES = {
    "instrument": ("Companies and index", "Every company and index the app follows", {
        "kind": "stock, index, global (overseas index) or fund (one you hold)", "symbol": "Short name on the exchange", "isin": "International number of the share", "name": "Full name", "industry": "Industry, as NSE sorts companies",
        "is_active": "In the Nifty 100 today, or an index still followed", "in_500": "In the Nifty 500 today. A company in neither list is there because you hold it, or once was in one"}),
    "instrument_mapping": ("Companies and index", "How each company or index is known at Kite", {
        "provider": "Data provider, kite", "provider_symbol": "Symbol at the provider", "provider_token": "Number the provider uses in requests", "valid_from": "First day this mapping was used", "valid_to": "Last day; empty while in use"}),
    "universe_snapshot": ("Companies and index", "Each version of the Nifty 100 and Nifty 500 lists", {
        "index_name": "The index", "snapshot_date": "Day the list was read", "added": "Companies that joined", "removed": "Companies that left", "bias_note": "Why today's list flatters past results", "last_checked_at": "Last time the list was unchanged"}),
    "universe_member": ("Companies and index", "The companies in each version of the list", {"snapshot_id": "The version of the list, see universe_snapshot"}),
    "trading_session": ("Companies and index", "Every day the exchange traded", {"bars_15m": "15-minute bars the Nifty 50 has that day; 25 on a full day"}),
    "trading_holiday": ("Companies and index", "Days the exchange is closed", {"holiday_date": "The day", "description": "The occasion"}),
    "market_bar": ("Prices", "Daily and 15-minute prices since January 2023, as Kite supplies them, already adjusted for splits and bonuses", {
        "source": "kite, or kite_provisional while the official close is not out"}),
    "price_series": ("Prices", "How far each price history is loaded", {"loaded_from": "First day loaded", "loaded_to": "Last day loaded"}),
    "price_revision": ("Prices", "Times Kite changed prices already loaded", {"kind": "rebased (split or bonus) or corrected", "ratio": "New price divided by old", "details": "Examples of what changed", "detected_at": "When it was noticed"}),
    "price_flag": ("Prices", "Price bars that need care", {"kind": "demerger, or bad_bar for a wrong 15-minute bar", "note": "Why it is marked"}),
    "quote_snapshot": ("Prices", "Live quotes taken five times a day", {
        "captured_at": "When the app asked", "quoted_at": "Time of the quote", "last_price": "Last traded price", "average_price": "Average price of the day so far", "best_bid": "Highest price a buyer offers", "best_ask": "Lowest price a seller asks",
        "spread_bps": "Gap between the two, in hundredths of a percent", "buy_quantity": "Shares wanted by buyers", "sell_quantity": "Shares offered by sellers", "lower_circuit": "Lowest price allowed that day", "upper_circuit": "Highest price allowed that day", "depth": "Best five orders on each side"}),
    "live_price": ("Prices", "The latest price, renewed once a minute while the market is open, for the newest buy list, your purchases and the shares in your Kite account. No history is kept", {
        "price": "Last traded price", "low": "Lowest price of that day so far", "high": "Highest price of that day so far", "previous_close": "Close of the session before", "quoted_at": "Time of the price", "fetched_at": "When the app asked"}),
    "corporate_action": ("Results and events", "Dividends, splits, bonuses and demergers. For reference only: prices already reflect splits", {
        "ex_date": "First day the share trades without the benefit", "record_date": "Day on which owners are counted", "subject": "The exchange's wording", "action_types": "Kinds of action", "price_factor": "What a split or bonus multiplies the price by", "cash_amount": "Dividend in rupees a share"}),
    "announcement": ("Results and events", "Company filings with the exchange", {"seq_id": "Number at the exchange", "category": "Subject", "summary": "What it says", "attachment_url": "The document"}),
    "financial_filing": ("Results and events", "Each quarterly results file", {
        "feed": "Which exchange list it came from", "source_key": "Its key in that list", "period_end": "Last day of the quarter", "basis": "standalone, or consolidated with subsidiaries", "is_revision": "Whether it corrects an earlier file",
        "xbrl_url": "The data file", "status": "listed, parsed, no_xbrl or failed", "template": "Kind of company the form is for", "raw_facts": "Everything in the file"}),
    "financial_fact": ("Results and events", "The figures read from each results file", {
        "filing_id": "The results file, see financial_filing", "metric": "What is measured, for example revenue or net_profit", "period_type": "quarter, ytd (year to date) or instant (on one day)", "period_start": "First day covered", "period_end": "Last day covered",
        "value": "The figure, as filed", "unit": "INR, or per share", "source_tag": "Name of the field in the file"}),
    "result_flag": ("Results and events", "Results files that contradict themselves", {"filing_id": "The results file, see financial_filing", "kind": "profit_split, year_to_date or scale", "period_type": "Which figures it concerns", "note": "What does not fit"}),
    "shareholding": ("Results and events", "Who owns each company, from the quarterly files. Shares run from 0 to 100", {
        "period_end": "Day the owners were counted", "is_revision": "Whether it corrects an earlier file", "promoter_pct": "Share of the promoters (founders and controlling owners)", "pledged_pct": "How much of the promoters' own shares is pledged for loans",
        "foreign_pct": "Share of foreign institutions (FII)", "domestic_pct": "Share of domestic institutions (DII)", "mutual_pct": "Share of mutual funds, part of the domestic share", "status": "listed, parsed or failed"}),
    "large_deal": ("Results and events", "Bulk deals (one client trading over 0.5% of a company in a day) and block deals", {
        "kind": "bulk or block", "deal_date": "Day of the deal", "client": "Who traded", "side": "BUY or SELL", "quantity": "Shares, as counted that day", "price": "Price that day, not adjusted for later splits", "copy": "Tells identical lines of one day apart",
        "institution": "Whether the name looks like a fund, insurer or bank. A guess from the name"}),
    "exchange_notice": ("Results and events", "Coming results dates and surveillance lists", {"kind": "results or surveillance", "on_date": "Date of the results, or of the listing", "note": "Details", "last_seen_at": "Last time the exchange still listed it"}),
    "future_bar": ("Futures and options", "Daily futures prices and open contracts", {"position": "1 is the contract that ends next", "oi": "Open interest: contracts still open, in shares of that day"}),
    "option_summary": ("Futures and options", "Options at the end of each day, all strikes together", {
        "captured_at": "When it was read", "spot": "Share or index price", "future_price": "Price of the matching futures contract", "call_oi": "Open calls", "put_oi": "Open puts", "call_volume": "Calls traded", "put_volume": "Puts traded",
        "implied_volatility": "Yearly price swing that option prices imply; 0.2 is 20%", "top_call_strike": "Strike with the most open calls", "top_put_strike": "Strike with the most open puts"}),
    "option_strike": ("Futures and options", "Options at the end of each day, strikes near the price", {
        "strike": "Price at which the option can be used", "call_oi": "Open calls", "call_volume": "Calls traded", "call_price": "Price of the call", "call_iv": "Volatility implied by the call", "put_oi": "Open puts", "put_volume": "Puts traded", "put_price": "Price of the put", "put_iv": "Volatility implied by the put"}),
    "macro_series": ("Market background", "Economic series the app follows", {
        "code": "Short name", "name": "Full name", "unit": "Unit", "frequency": "How often it is published", "source": "Publisher, see data_source", "provider_id": "Its name at the publisher", "stale_after_days": "Age at which it counts as out of date"}),
    "macro_observation": ("Market background", "Values of those series. A correction adds a row", {"series_code": "The series, see macro_series", "observation_date": "Day the value is for", "value": "The value", "release_date": "Day it was published, if known", "is_latest": "Whether this is the current version"}),
    "regime_score": ("Market background", "The daily market score. It describes conditions and does not steer any trade", {
        "score": "0 to 100", "regime": "GREEN, AMBER, RED or UNKNOWN", "components": "The parts behind it", "published_score": "Score as first shown", "published_regime": "Colour as first shown", "published_at": "When it was first shown"}),
    "stock_score": ("Scores", "Quality and valuation scores with the Nifty 100 alone as peers, each evening. Kept as a record; the pages show wide_score", {
        "quality": "Quality score, 0 to 100", "valuation": "Valuation score, 0 to 100; higher is cheaper", "parts": "The parts of the scores", "detail": "Everything behind them", "published_quality": "Quality as first shown", "published_valuation": "Valuation as first shown", "published_at": "When first shown"}),
    "wide_score": ("Buy list", "The scores the pages and the buy list use: quality and valuation of each company, compared with peers from the whole Nifty 500", {
        "quality": "Quality score, 0 to 100", "valuation": "Valuation score, 0 to 100; higher is cheaper", "parts": "The parts of the scores", "detail": "Everything behind them, kept for recent days"}),
    "buy_day": ("Buy list", "Each day's buy list", {
        "live": "Given at 15:00 on the day. Otherwise worked out that evening", "decided_at": "When it was given", "companies": "Companies checked", "background": "Market score and research known at the time", "near": "Good companies at an attractive price that are not at support yet"}),
    "buy_idea": ("Buy list", "Each company on a day's buy list. What became of it uses a stop and target of 10%, whether you bought it or not", {
        "sector_id": "Sector index of the company, see instrument", "live": "Given at 15:00 on the day", "given_at": "When it was given", "price": "Price at 15:00", "stop": "10% below it", "target": "10% above it", "quality": "Quality score the evening before",
        "valuation": "Valuation score the evening before", "base": "Points for the order of the list, before research", "research": "Points added or taken off for Claude's research", "conviction": "Points for the order of the list", "index_ok": "Whether the sector index was at support too",
        "reasons": "The arguments for and against", "facts": "Support levels and the parts of the points", "skipped_at": "When you decided against it; empty if you did not", "counted": "Whether it counts in the record: one trade at a time per company", "entry": "Price at 15:15", "exit_date": "Day the stop or target was reached", "exit": "Price then, or the last price",
        "exit_kind": "stop, target or open", "sessions": "Trading days since", "result_pct": "Result after all costs, in %"}),
    "buy_order": ("Buy list", "Purchases you approved, with pretend money. No orders are placed", {
        "idea_id": "The recommendation, see buy_idea", "quantity": "Shares", "status": "waiting for a price, held, selling (waiting for a price), sold or cancelled", "approved_at": "When you approved it", "bought_at": "Start of the 15-minute bar it was bought in", "entry": "Price paid",
        "stop": "10% below the price paid, for information", "target": "10% above it, for information", "sell_asked_at": "When you asked to sell", "sold_at": "Start of the bar it was sold in", "exit": "Price received", "costs": "Charges and slippage in rupees", "dividends": "Dividends in rupees",
        "profit": "Result in rupees so far", "result_pct": "Result after all costs, in %", "last_price": "Latest price", "last_date": "Day of that price", "touched": "Whether the stop or the target was reached first", "touched_on": "Day it was reached", "touched_at": "When it was reached: the time of the price, or the start of the 15-minute bar"}),
    "holding": ("Your shares", "The company shares in your Kite account, and the funds the app follows, as last read. Other funds and bonds are left out", {
        "isin": "International number of the share", "symbol": "Symbol as Kite shows it", "exchange": "NSE or BSE: whose price Kite shows for it. The app uses the NSE price", "instrument_id": "The company, see instrument; empty if it is not on NSE", "quantity": "Shares, pledged ones and those not yet delivered included", "average_price": "Average price you paid", "last_price": "Price at Kite when read",
        "previous_close": "Close of the session before", "read_at": "When the account was read"}),
    "stock_view": ("Buy list", "Why you did not buy a company: a lower price you wait for, or that you are not interested. Earlier views are kept", {
        "kind": "wait (for a lower price) or no (not interested)", "level": "The price you wait for, in the shares of the day you set it", "reasons": "The reasons you picked", "note": "Your own words", "made_at": "When you noted it", "price_then": "Price at that time",
        "reached_at": "When the price first touched yours", "reached_price": "The price then", "ended_at": "When the view ended; empty while it is open", "ended_how": "changed, removed or bought"}),
    "research_run": ("Claude research", "Each daily file from the Claude task", {
        "run_date": "Day of the file", "file_name": "Name of the file", "model": "Claude model", "prompt_version": "Version of the instructions", "macro_summary": "Summary of the economy", "executive_summary": "Summary of the day", "watch": "Things to watch",
        "gaps": "What it could not find", "rejected_items": "Items that failed the checks", "superseded": "Replaced by a newer file for that day", "imported_at": "When it was loaded"}),
    "research_assessment": ("Claude research", "Each item in those files", {
        "run_id": "The file it came in, see research_run", "kind": "filing, macro or proposal", "announcement_id": "The filing it is about, see announcement", "payload": "The item", "needs_review": "Whether you should approve it", "review_status": "pending, approved or rejected", "reviewed_at": "When it was reviewed"}),
    "deep_report": ("Claude research", "Deep research on one company, asked for on its page. The verdict is a label and steers nothing", {
        "request_id": "Name of the request, part of the file name", "status": "starting, running, done or failed", "asked_at": "When you asked for it; for a report started elsewhere, when it was collected", "sent": "What the run was told about the company",
        "run_url": "The run on claude.ai", "finished_at": "When the report came in or the run failed", "run_date": "Day of the report", "verdict": "clear, clear_with_conditions, avoid or not_enough_evidence", "headline": "The verdict in a sentence", "report": "The whole report"}),
    "business_text": ("Claude research", "What a company does, how it earns, what protects it and who it competes with. The figures beside it on the page come from the filings", {
        "request_id": "Name of the request, part of the file name; one run can write about several companies", "status": "starting, running, done or failed", "by_itself": "Whether the app asked for it by itself", "asked_at": "When it was asked for", "run_url": "The run on claude.ai",
        "finished_at": "When the text came in or the run failed", "written_on": "Day of the text", "body": "The whole text"}),
    "data_source": ("Operations", "Where data comes from and what may be stored", {"code": "Short name", "name": "Full name", "url": "Website", "terms_note": "What its terms say", "storage_status": "Whether storing is allowed"}),
    "source_artifact": ("Operations", "The untouched copy of every response", {"source": "The source, see data_source", "url": "Address asked", "path": "File name in storage", "size": "Bytes", "retrieved_at": "When"}),
    "job": ("Operations", "Queue of loads and calculations", {"name": "Which job", "lane": "Jobs in one lane run one at a time", "params": "Settings", "status": "queued, running, succeeded, failed or needs_login", "trigger": "schedule, manual or follow-up", "run_after": "Not before this time", "attempts": "Times tried"}),
    "ingestion_run": ("Operations", "Each run of a job", {"job_id": "The job, see job", "name": "Which job", "started_at": "Start", "heartbeat_at": "Last sign of life", "finished_at": "End", "status": "How it ended", "rows_written": "Rows written", "progress": "Last message", "details": "More figures"}),
    "data_quality_issue": ("Operations", "Problems found by the daily checks", {"check_name": "Which check", "severity": "How serious", "on_date": "Day it concerns", "message": "What was found", "found_at": "When"}),
}
HIDDEN = {"kite_session", "alembic_version"}  # the Kite login, and the database's own version number

QUERIES = [
    ("Latest buy list", "Every company on the newest list, highest points first.", """select b.session_date, i.symbol, i.industry, b.conviction as points, b.price, b.stop, b.target,
       b.quality, b.valuation, b.research, b.index_ok as sector_index_at_support
from buy_idea b
join instrument i on i.id = b.instrument_id
where b.session_date = (select max(session_date) from buy_day)
order by b.conviction desc"""),
    ("How the recommendations did", "Lists given live at 15:00 and lists worked out later, each sold at 10% above or below. Open ones count at the last price.", """select case when live then 'Given live' else 'Worked out later' end as origin,
       count(*) as trades,
       count(*) filter (where exit_kind = 'open') as still_open,
       round(100.0 * avg((result_pct > 0)::int), 1) as won_pct,
       round(avg(result_pct), 2) as average_pct
from buy_idea
where counted and result_pct is not null
group by live
order by 1"""),
    ("Your purchases", "Everything you approved, with pretend money.", """select o.approved_at, i.symbol, o.status, o.quantity, o.entry, o.last_price, o.exit,
       o.profit, o.result_pct, o.touched as stop_or_target_reached
from buy_order o
join instrument i on i.id = o.instrument_id
order by o.approved_at desc"""),
    ("Good companies at an attractive price", "Everyone in the Nifty 500 above both marks on the newest evening, whether at support or not.", """select i.symbol, i.name, i.industry, w.quality, w.valuation, i.is_active as in_nifty_100
from wide_score w
join instrument i on i.id = w.instrument_id
where i.in_500 and w.session_date = (select max(session_date) from wide_score) and w.quality >= 70 and w.valuation >= 55
order by w.quality + w.valuation desc"""),
    ("Deep research so far", "Every report on a company, newest first.", """select d.run_date, i.symbol, d.verdict, d.headline, d.report -> 'at_gain_10' ->> 'default' as at_a_gain_of_10
from deep_report d
join instrument i on i.id = d.instrument_id
where d.status = 'done'
order by d.run_date desc, d.finished_at desc"""),
    ("Where institutions bought most", "Change in the share of foreign and domestic institutions over the latest quarter, in points.", """with files as (
  select distinct on (instrument_id, period_end) instrument_id, period_end, foreign_pct, domestic_pct, mutual_pct
  from shareholding
  where status = 'parsed' and domestic_pct is not null and extract(month from period_end) in (3, 6, 9, 12)
    and period_end = (date_trunc('month', period_end) + interval '1 month - 1 day')::date
  order by instrument_id, period_end, published_at desc
), steps as (
  select *, foreign_pct - lag(foreign_pct) over w as foreign_change, domestic_pct - lag(domestic_pct) over w as domestic_change,
         mutual_pct - lag(mutual_pct) over w as mutual_change, row_number() over (partition by instrument_id order by period_end desc) as n
  from files window w as (partition by instrument_id order by period_end)
)
select i.symbol, s.period_end, round(s.foreign_change + s.domestic_change, 2) as institutions, round(s.foreign_change, 2) as foreign_funds,
       round(s.domestic_change, 2) as domestic, round(s.mutual_change, 2) as of_which_mutual_funds
from steps s join instrument i on i.id = s.instrument_id
where s.n = 1 and s.foreign_change is not null
order by institutions desc
limit 25"""),
    ("Latest bulk and block deals", "In the companies the app follows, newest first.", """select d.deal_date, i.symbol, d.kind, d.side, d.client, d.quantity, d.price,
       round(d.quantity * d.price / 1e7, 1) as crore, d.institution
from large_deal d join instrument i on i.id = d.instrument_id
order by d.deal_date desc, crore desc
limit 100"""),
]
