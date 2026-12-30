# The buy list, tested on past data

Question: do good companies at an attractive price, bought at 15:00 when they turn up from support, earn more than holding the same companies?

- The plan and every rule are at the top of `backend/app/buys.py`. It was written on 29 December 2026, before any result for the 400 companies outside the Nifty 100. Those 400 alone decide.
- `buy_list.py` runs the plan and writes `backend/seed/buy_list.json`, which the Portfolio page quotes. With `COUNT=1` it prints only how many companies and signals there are, and no result.
- `check_buys.py` finds the entries of 40 companies and follows their trades again with plain loops. It also repeats 240 days with everything after 15:00 taken away.

Each file starts with the command that runs it. Run a changed rule only after writing it into the plan and raising `VERSION`.

The plan file was fingerprinted (SHA-256) before any result: `8d7290ba…`.

## Result, 30 December 2026: it does not pass

Purchases from January 2025 to 29 December 2026, after Zerodha's charges and slippage. "Against holding" is the result minus what the average of the same companies did over the same days.

| | Trades | Won | Average after costs | Against holding | t |
|---|---|---|---|---|---|
| **The rules, outside the Nifty 100 (decides)** | 465 | 43% | −1.57% | −1.39 points | −3.4 |
| Bought in 2025 | 227 | 42% | −2.24% | −1.45 points | −2.2 |
| Bought in 2026 | 238 | 45% | −0.94% | −1.33 points | −2.8 |
| The rules, Nifty 100 | 169 | 56% | +1.46% | −0.04 points | −0.1 |
| The rules, all of the Nifty 500 | 634 | 47% | −0.76% | −1.02 points | −2.5 |

- It needed more than 0% after costs and a lead over holding in both years, with t of 3 or more. It missed each of these except the number of trades.
- ₹10 lakh with at most 10 trades at a time became ₹9.57 lakh over all of the Nifty 500. The same companies held equally became ₹11.12 lakh.
- With the sector index at support too: −1.74% outside the Nifty 100 (192 trades), +4.76% in the Nifty 100 (68 trades, t 2.7). The second figure is not evidence. It is one of many lines, stays below 3, rests on companies that earlier studies had used, and the 396 other companies say the opposite.
- The order of the list did not help where it counts: outside the Nifty 100 the upper half made −1.37% and the lower half −1.77%, both behind holding.
- Not in the test: BAGMANE, BIRET, EMBASSY and STLTECH, which have no prices. 31 old results files no longer exist on NSE's site and one cannot be read.
- `check_buys.py` found no difference: 42 trades of 40 companies followed again, and 224 days cut off at 15:00.
