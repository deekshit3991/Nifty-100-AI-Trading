# Nifty 100 data platform

Loads and maintains prices, corporate actions, quarterly results, macro series and filings for today's Nifty 100, from 1 January 2023. It also scores the market and each company every day. It tests trading ideas on past data and follows two of them with pretend money. It places no orders.

## Start

1. Copy `.env.example` to `.env`. Set a password and an encryption key (`openssl rand -base64 32 | tr '+/' '-_'`).
2. Add your Kite Connect key and secret. Register this redirect URL with Zerodha: `http://localhost:8000/api/v1/kite/callback`
3. Run `docker compose up -d --build`, then open http://localhost:3000
4. Click **Log in to Kite**. The price backfill starts by itself.
5. Set up the Claude task: see `claude/README.md`.

## Each trading day

Log in to Kite once, ideally before 09:45 IST so the quote snapshots work, and before 16:15 for prices. The token expires about 06:00 the next morning. If you miss days, the next login loads everything since the last date.

| IST | Job |
|---|---|
| 06:45 | Nifty 100 list and holidays |
| 06:50 | Macro series |
| 07:00 | New filings |
| 07:05 | Coming results dates and exchange surveillance lists |
| 07:30 | Claude cloud task writes to the GitHub repo (PC not needed) |
| 08:30 | Collect Claude's files; also checked every 3 minutes |
| 09:45, 11:00, 12:30, 14:00, 15:15 | Quote snapshots: bid, offer, spread and price band. A missed one cannot be recovered |
| 16:05 | Macro series again, for the market score |
| 16:15 | Prices, then quality checks, then the market score, stock screen, paper tracking and strategy backtest |
| 16:20 | Futures and options. A missed day of options cannot be recovered |
| 18:30 | Corporate actions |
| 18:40 | Quarterly results |
| Saturday 10:00 | Quality checks |
| Saturday 10:05 | Shareholding files (pledged shares) |

Jobs missed while the PC was off run at the next start.

## Commands

| Task | Command |
|---|---|
| Tests | `docker compose run --rm --no-deps -T migrate pytest -q -n 6` (needs `db` running) |
| Logs | `docker compose logs -f worker` |
| Stop, keeping data | `docker compose down` |
| Backup | `docker compose exec -T db pg_dump -U nifty -Fc nifty > backups/nifty.dump` (use Git Bash; Windows PowerShell corrupts binary output) |
| Restore into an empty database | `docker compose exec -T db pg_restore -U nifty -d nifty --no-owner < backups/nifty.dump` |

`docker compose down -v` deletes all loaded data.

## Good to know

- Kite's history already reflects past splits and bonuses, so corporate actions are stored for reference only. When a new one restates prices, the loader notices and reloads that stock's whole history. Original responses stay in the `raw_data` volume.
- The daily close loaded in the evening comes from the live quote and is marked `kite_provisional`. The next load on a later day replaces it with the official one.
- `price_flag` marks demerger days (Kite does not fully adjust for them) and wrong 15-minute bars. Prices are never altered, so calculations must check it.
- Futures cover three months back to January 2023, for stocks that have them plus Nifty 50 and Nifty Bank. After a split Kite restates past futures prices but not past open interest, so `future_bar.oi` is in old shares; `backend/app/derivatives.py` converts it on request.
- Kite's open interest is provisional in the evening, so futures are loaded up to the previous settled day. Options keep the evening figure, which is less reliable for the expiring month in expiry week.
- Options cover the nearest two monthly expiries and exist only from 28 December 2026. `option_summary` adds up every strike. `option_strike` keeps those near the price and is not adjusted for later splits.
- P/E and P/B on the Stock page are worked out on request in `backend/app/valuation.py`, not stored. Figures are moved to today's share basis and count only from the day they were published.
- `result_flag` marks results files that contradict themselves: profit shares that do not add up, year-to-date revenue no higher than the quarter, or amounts in the wrong scale. Figures stay as filed, so calculations must check it too.
- GIFT Nifty, US 500, Japan 225 and Hang Seng have daily bars only and follow their own trading days.
- Year-to-date and quarterly results are stored separately (`period_type`). EPS is as reported.
- Macro and corporate-action rows loaded in the backfill have no reliable first-publication time. `first_seen_at` is when this system saw them, so do not treat backfilled rows as point-in-time.
- The market score (Market page, `backend/app/regime.py`) runs from 0 to 100 every session since early 2024: Green from 65, Amber from 45, Red below. Its weights and limits are the PRD's starting guesses, not tested ones. Any missing or old input makes it UNKNOWN. It describes conditions and must not block, trigger or size trades: the PRD's "no new buys in Red" was tested and dropped.
- Each score uses only what was known that evening. FRED gives no release dates, so macro values wait for each publisher's usual timetable. `regime_score.published_score` keeps the score first shown; `score` follows later corrections. Raise `VERSION` in `regime.py` when the method changes.
- The stock screen (Screen page, `backend/app/screen.py`) gives each company a quality score and a valuation score from 0 to 100, from its own filings. Banks, lenders, insurers and power or telecom companies have their own methods; holding companies have none. The weights, scales and marks (70 and 55) are starting guesses, not tested ones, and meeting them is not a signal to buy.
- Scores use only what was published by each day, and missing inputs are named, never filled in. Past days keep the scores alone; from 28 December 2026 `stock_score.detail` keeps everything behind them. `published_*` keeps what was first shown. Raise `VERSION` in `screen.py` when the method changes.
- The strategy (Strategy page, `backend/app/strategy.py`) checks every company against the PRD's QCR-01 rules each evening and runs the backtest again. It places no orders. The market score is not one of its rules. The first backtest did not show an edge.
- `RULES` holds what was fixed before the first run. To try something else, add it to `VARIATIONS`, where every result is shown, and raise `VERSION` if a rule itself changes. `strategy_day.published_candidates` keeps what was first shown each evening. Charges are Zerodha's of December 2026 and need checking when they change.
- `backend/app/study.py` is a one-time study of 15 measures and 5 monthly portfolios, with its plan at the top of the file. None passed. The job `study` is not scheduled: its final check on 2026 was meant to be looked at once, so a new idea needs a new plan and new data, not another run.
- `research/` holds five finished studies: 15-minute patterns; EMA crossover, mean reversion and VWAP strategies; six daily strategies with a market filter; candlestick patterns; and longer trades with wider stops in high-quality companies. None passed. The app shows the summaries in `backend/seed/intraday_study.json`, `named_strategies.json`, `six_strategies.json`, `candles.json` and `longer.json`.
- Paper tracking (Paper page, `backend/app/paper.py`) follows two ideas with pretend money from 29 December 2026: high-quality companies at a fair price, reviewed monthly, and 20-session breakouts in high-quality companies. Both are compared with holding all 100 companies. The rules are fixed at the top of the file. To change one, raise `VERSION` and set a new `BEGIN`; never edit a rule that is being tracked.
- `paper_day` keeps each evening's decision. It can change until the next session opens and never after that. An evening filled in later is marked late. Values are worked out again every evening, and `first_values` keeps what was first shown. `research/check_paper.py` recalculates everything with plain loops.
- The first idea is judged once after 12 full months and the second once after 100 finished trades. At the size of the leads seen in past data, expect "No clear difference".
- `LENDERS`, `HOLDINGS`, `PUBLIC_BANKS` and `FINANCE_ARM` in `screen.py` are lists kept by hand. A new financial company in the index has no score until it is added.
- Results dates and surveillance lists show only what is in force now, so past days have none.
- Using today's Nifty 100 for past dates is survivorship-biased.
- Storage rights are listed on the Status page. Kite's are still unconfirmed.
