# Nifty 100 data platform

Loads and maintains prices, corporate actions, quarterly results, macro series and filings for today's Nifty 100, from 1 January 2023. It also scores the market and each company every day. At 15:00 it lists companies of the Nifty 500 to buy, with the reasons for and against. You approve purchases with pretend money. The app places no orders.

## Start

1. Copy `.env.example` to `.env`. Set a password and an encryption key (`openssl rand -base64 32 | tr '+/' '-_'`).
2. Add your Kite Connect key and secret. Register this redirect URL with Zerodha: `http://localhost:8000/api/v1/kite/callback`
3. Run `docker compose up -d --build`, then open http://localhost:3000
4. Click **Log in to Kite**. The price backfill starts by itself.
5. Set up the Claude tasks: see `claude/README.md`.

## Each trading day

Log in to Kite once, ideally before 09:45 IST so the quote snapshots work, and at the latest before 15:00 for the buy list and 16:15 for prices. The token expires about 06:00 the next morning. If you miss days, the next login loads everything since the last date.

| IST | Job |
|---|---|
| 06:45 | Nifty 100 and Nifty 500 lists, and holidays |
| 06:50 | Macro series |
| 07:00 | New filings |
| 07:05 | Coming results dates and exchange surveillance lists |
| 07:30 | Claude cloud task writes to the GitHub repo (PC not needed) |
| 08:30 | Collect Claude's files; also checked every 3 minutes |
| 09:20, 15:40 | Your holdings in Kite, also read at each login. A company outside the Nifty 500 joins the followed companies. Funds and bonds are left out, except the funds named in `FUNDS` in `backend/app/jobs/holdings.py`, which get prices and a chart and no scores |
| 09:45, 11:00, 12:30, 14:00, 15:15 | Quote snapshots: bid, offer, spread and price band. A missed one cannot be recovered |
| 14:20 | Shareholding files: promoters, pledged shares, foreign and domestic institutions, mutual funds |
| 15:00 | Buy list: companies to buy, on the Today page a minute or two later. Needs the Kite login. After a login between 14:50 and 15:25 the list is made first and the other loads wait. Nothing is given after 15:25; the evening run then fills in the day, marked as such |
| 09:15 to 15:31 | Once a minute: the latest price of the newest buy list, of companies near it, of those whose price you wait for, of what you hold and of the Nifty 50 |
| After 15:31 | Claude writes what a company does, for companies on the newest list, those you wait for and those you hold that have no text yet: at most 12 a day |
| 16:05 | Macro series again, for the market score |
| 16:15 | Prices, then quality checks, then the market score, stock screen, the scores among the Nifty 500 and the buy list |
| 16:20 | Futures and options. A missed day of options cannot be recovered |
| 18:30 | Corporate actions |
| 18:40 | Quarterly results |
| 18:50 | Bulk and block deals |
| 19:00 | Corporate actions, results and shareholding of the 400 companies outside the Nifty 100. The first load takes about 7 hours and continues where it stopped |
| Saturday 10:00 | Quality checks |

Jobs missed while the PC was off run at the next start.

## Commands

| Task | Command |
|---|---|
| Tests | `docker compose run --rm --no-deps -T migrate pytest -q -n 6` (needs `db` running) |
| Logs | `docker compose logs -f worker` |
| Stop, keeping data | `docker compose down` |
| Backup | `docker compose exec -T db pg_dump -U nifty -Fc nifty > backups/nifty.dump` (use Git Bash; Windows PowerShell corrupts binary output) |
| Restore into an empty database | `docker compose exec -T db pg_restore -U nifty -d nifty --no-owner --no-privileges < backups/nifty.dump` |

`docker compose down -v` deletes all loaded data.

## Pages

| Page | What it is for |
|---|---|
| Today | What to do now: before the list, at 15:00 with 15 minutes to decide, and after the close. It opens at the right part of the day. For each company you approve a purchase, wait for a lower price, or note why you are not interested. A company that reached your price stands on top |
| Portfolio | Your own holdings in Kite first (companies and the funds named in `FUNDS`, read and never changed), then the pretend purchases between their stop and their target, selling, and how good the list has been |
| Companies | All 500 companies of the Nifty 500 by quality and valuation, with filters for the Nifty 100, the others and your own shares. The last two columns hold your own view of a company and its deep research. Two more views list the prices you wait for and the companies you turned down, with your reasons |
| Market | The market mood and Claude's daily briefing |
| A company | Your view of it, its chart, what the business does, scores and figures. **Start deep research** has Claude read what lies behind the scores and brings back a verdict and a report |
| Database | Every table explained, with statistics and read-only queries |
| System | Kite login, jobs, coverage and storage rights |

**Search a company** at the top right (Ctrl K or `/`) finds any company of the Nifty 500, your own shares and the indices by name, symbol, short form or sector.

**Live price**, next to the price on Today and on a company's page, asks Kite every 5 seconds while the market is open and the page is in view.

A banner on every page says when a purchase has touched its stop or target, and when a company has reached the price you wait for. Old addresses such as `#buys` still work.

## Good to know

- Kite's history already reflects past splits and bonuses, so corporate actions are stored for reference only. When a new one restates prices, the loader notices and reloads that stock's whole history. Original responses stay in the `raw_data` volume.
- The daily close loaded in the evening comes from the live quote and is marked `kite_provisional`. The next load on a later day replaces it with the official one.
- `price_flag` marks demerger days (Kite does not fully adjust for them) and wrong 15-minute bars. Prices are never altered, so calculations must check it.
- Futures cover three months back to January 2023, for stocks that have them plus Nifty 50 and Nifty Bank. After a split Kite restates past futures prices but not past open interest, so `future_bar.oi` is in old shares; `backend/app/derivatives.py` converts it on request.
- Kite's open interest is provisional in the evening, so futures are loaded up to the previous settled day. Options keep the evening figure, which is less reliable for the expiring month in expiry week.
- Options cover the nearest two monthly expiries and exist only from 28 December 2026. `option_summary` adds up every strike. `option_strike` keeps those near the price and is not adjusted for later splits.
- P/E and P/B on a company's page are worked out on request in `backend/app/valuation.py`, not stored. Figures are moved to today's share basis and count only from the day they were published.
- `result_flag` marks results files that contradict themselves: profit shares that do not add up, year-to-date revenue no higher than the quarter, or amounts in the wrong scale. Figures stay as filed, so calculations must check it too.
- GIFT Nifty, US 500, Japan 225 and Hang Seng have daily bars only and follow their own trading days.
- Year-to-date and quarterly results are stored separately (`period_type`). EPS is as reported.
- Macro and corporate-action rows loaded in the backfill have no reliable first-publication time. `first_seen_at` is when this system saw them, so do not treat backfilled rows as point-in-time.
- The market score (Market page, `backend/app/regime.py`) runs from 0 to 100 every session since early 2024: Green from 65, Amber from 45, Red below. Its weights and limits are the PRD's starting guesses, not tested ones. Any missing or old input makes it UNKNOWN. It describes conditions and must not block, trigger or size trades.
- Each score uses only what was known that evening. FRED gives no release dates, so macro values wait for each publisher's usual timetable. `regime_score.published_score` keeps the score first shown; `score` follows later corrections. Raise `VERSION` in `regime.py` when the method changes.
- The scores (Companies page, `backend/app/screen.py`) gives each company a quality score and a valuation score from 0 to 100, from its own filings, compared with the companies of the Nifty 500. Banks, lenders, insurers and power or telecom companies have their own methods; holding companies have none. The weights, scales and marks (70 and 55) are starting guesses, not tested ones, and meeting them is not a signal to buy.
- Scores use only what was published by each day, and missing inputs are named, never filled in. Past days keep the scores alone; from 28 December 2026 `stock_score.detail` keeps everything behind them. `published_*` keeps what was first shown. Raise `VERSION` in `screen.py` when the method changes.
- The buy list (`backend/app/buys.py`, with the plan and every rule at the top) names companies of the Nifty 500 with a quality score of 70, a valuation score of 55 and a turn up from support by 15:00, each with the reasons for and against. The sector index at support is a filter on the page. `research/buy_list.py` tests the rules and writes `backend/seed/buy_list.json`, which the page quotes. To change a rule, raise `VERSION` and write the change into the plan first.
- `backend/app/support.py` finds the support levels and says when a price turns up from one. `backend/app/trading.py` holds charges, slippage and which sector index a company belongs to. Charges are Zerodha's of December 2026 and need checking when they change.
- You approve each company on the Today page or say why not. A purchase is pretend money: a purchase or sale takes the first price of the next 15-minute candle, and the app never sells by itself. `buy_idea` keeps every entry as it was given and follows it with 10% each way, whether approved or not. `backend/app/jobs/live.py` keeps only the latest price of each company in `live_price`, no history, and notes the first touch of a stop or target. On the day of the purchase only the last price counts, because the low and high of the day may be from before it.
- Your own view of a company is kept in `stock_view` (`backend/app/views.py`). A price you wait for is watched once a minute from that price down to 1% below it. The first touch is noted at once, whether or not the price has turned up again, and the evening run looks for a touch while the app was off. A later split moves your price with the share. "Not interested" is only a note. Neither changes a score or the buy list; on the 3 pm list such a company is greyed out and not counted as undecided until its price is reached. A purchase ends the view.
- The live price comes from `GET /instruments/{symbol}/live`, which asks Kite at most every 2 seconds however many pages are open. It also refreshes `live_price`.
- What a company does (`backend/app/business.py`) has two halves. The figures come from its filings each time the page opens. The text (`business_text`) is written once by the deep research task on claude.ai: by itself for the newest list, the prices you wait for and your holdings, at most 6 companies in a run and 12 a day, and for any other company when you press the button. It counts towards your Claude usage and is not renewed by itself.
- `instrument.is_active` means today's Nifty 100, and everything except the buy list uses only those companies. `instrument.in_500` marks the Nifty 500. Their scores are in `wide_score`, where the peers are those of the whole Nifty 500, so a company can score differently there than in `stock_score`.
- Deep research (`backend/app/deep_research.py`) starts a Claude cloud task for one company when you press the button, never by itself. It takes about 10 minutes and counts towards your Claude usage. The verdict is a label: it changes no score and removes nothing from the buy list. It is marked out of date once newer quarterly results are out. While a run is under way the app looks for the report every 30 seconds, and calls it failed after 90 minutes; a report that comes later still counts.
- A deep research report or a business text is stored only if it passes `backend/app/deep_check.py`. The prompt in `claude/deep_research_prompt.md` holds a copy of that check, so change both together, and the task on claude.ai with them.
- NSE's web list of bulk and block deals stops at 70 rows without saying so. The loader uses the CSV version, one year at a time. Whether a client is an institution is judged by its name.
- The Database page explains every table and runs read-only queries as a database user of its own, `nifty_reader`. It is made on first use, can only read, stops after 20 seconds and cannot see the Kite login. A new table or column needs a line in `backend/app/dictionary.py`; a test fails without it.
- `LENDERS`, `FEE_BASED`, `HOLDINGS`, `BROKERS`, `PUBLIC_BANKS` and `FINANCE_ARM` in `screen.py` are lists kept by hand. A new financial company in the index has no score until it is added.
- Results dates and surveillance lists show only what is in force now, so past days have none.
- Using today's Nifty 100 for past dates is survivorship-biased.
- Storage rights are listed on the System page. Kite's are still unconfirmed.
