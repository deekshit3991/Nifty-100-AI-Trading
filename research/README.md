# Study of 15-minute patterns, 28 December 2026

Question: can chart patterns with volume, open interest and other support earn a quick 0.5 to 1% after costs? Answer: not in this data.

- `intraday_study.py`: part one, trades closed the same day. The plan is at the top of the file.
- `intraday_study_2.py`: part two, the same signals held for up to 5 sessions.
- `followup_flag.py`: why the one promising pattern (a flag) is not an edge. Exploring only, after every year had been seen.
- `followup_open_interest.py`: open interest during the day, on 22 sessions.
- `check_plain_loops.py`: recalculates two patterns for three companies with plain loops.
- `summarise.py`: writes `backend/seed/intraday_study.json` for the app.

The plan files were fingerprinted (SHA-256) before their first run: `9306eb40…` for part one, `2a666100…` for part two.

To run it again, export these tables to CSV files in one folder: `bars` and `daily` (from `market_bar`), `futures` (`future_bar`), `instruments`, `splits` (`corporate_action`), `flags` (`price_flag`) and `results` (`financial_filing`). The expected columns are read in `load()` and `build()`. It needs numpy, pandas and scikit-learn, which the app does not use. All years have now been seen, so a new idea needs new data to be tested fairly.

## EMA crossover, mean reversion and VWAP

Question: do these strategies pay when they leave by their own rule, are also sold short, and also run on daily bars? Answer: no. Same-day versions lose after costs. Overnight versions earned less than holding all the companies over the same hours.

- `named_strategies.py`: the plan (at the top) and the study. Fingerprint before its first run: `dc601754…`.
- `check_named.py`: recalculates four strategies for three companies with plain loops. One of 8,304 trades differs, where a price sits on the Bollinger band to within rounding.
- `summarise_named.py`: writes `backend/seed/named_strategies.json`.

It uses the same CSV files, and `daily` also needs `o` and `v`.

## Six daily strategies and a market filter

Question: do momentum breakout, trend pullback, volatility contraction, relative strength ranking, mean reversion and the 50/200-day crossover pay, and does a market filter help? Answer: no strategy passed. Nearly all gains came from trades bought before January 2024.

- `six_strategies.py`: the plan (at the top, with every setting the original list left open) and the study. Fingerprint before its first run: `9bccd7bf…`.
- `check_six.py`: recalculates five of the six for five companies with plain loops.
- `followup_six.py`: when the gains came, the order of signals, the filter on its own; writes `backend/seed/six_strategies.json`.

It needs only `daily`, `instruments` and `flags`.

## Candlestick patterns

Question: do 11 bullish and 11 bearish candlestick patterns help on 15-minute and daily bars? Answer: no. The 15-minute patterns earn about zero before costs, and the daily ones earned less than holding all the companies.

- `candles.py`: the plan (at the top) and the study. Fingerprint before its first run: `15ac3b53…`.
- `check_candles.py`: recalculates five patterns for five companies with plain loops. Prices often tie exactly in candle rules, so rounding decides about 0.8% of signals. With prices rounded to whole paise, 12 of 11,536 signals differ and no result does.
- `summarise_candles.py`: writes `backend/seed/candles.json`.

It uses the same CSV files as `named_strategies.py`.

## Longer trades in high-quality companies

Question: do fewer, longer trades with a wider stop, only in high-quality companies, solve the problem of costs? Answer: costs stop mattering after about 20 sessions, but the signals still earn less than holding the companies. Simply holding high-quality companies did better than trading in and out of them.

- `longer.py`: the plan (at the top) and the study. Fingerprint before its first run: `9db47b6d…`.
- `check_longer.py`: recalculates 170 trades and the holdings with plain loops. All match.
- `summarise_longer.py`: writes `backend/seed/longer.json`.

It needs `daily`, `instruments`, `flags` and `scores` (from `stock_score`: i, d, q, v).

## Paper tracking

- `check_paper.py`: follows both paper ideas from December 2024 with plain loops, straight from the database, and compares every day and trade with `backend/app/paper.py`. It then decides 25 evenings again without later data. Everything matches. This is a check of the code: that period had already been studied, so it is not evidence for the ideas.

Run it from the project folder: `docker compose run --rm --no-deps -T migrate python - < research/check_paper.py`
