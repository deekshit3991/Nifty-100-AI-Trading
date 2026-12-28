# Nifty 100 data platform

Loads and maintains prices, corporate actions, quarterly results, macro series and filings for today's Nifty 100, from 1 January 2023. It has no strategy or order code.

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
| 07:30 | Claude cloud task writes to the GitHub repo (PC not needed) |
| 08:30 | Collect Claude's files; also checked every 3 minutes |
| 09:45, 11:00, 12:30, 14:00, 15:15 | Quote snapshots: bid, offer, spread and price band. A missed one cannot be recovered |
| 16:15 | Prices, then quality checks |
| 16:20 | Futures and options. A missed day of options cannot be recovered |
| 18:30 | Corporate actions |
| 18:40 | Quarterly results |
| Saturday 10:00 | Quality checks |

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
- Using today's Nifty 100 for past dates is survivorship-biased.
- Storage rights are listed on the Status page. Kite's are still unconfirmed.
