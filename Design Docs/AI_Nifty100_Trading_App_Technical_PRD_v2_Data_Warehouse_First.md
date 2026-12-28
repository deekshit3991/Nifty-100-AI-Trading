**PRODUCT REQUIREMENTS DOCUMENT**

# AI-Powered Nifty 100 Trading Platform

*Technical PRD v2.0 • Data warehouse first • Long-only Indian cash equities*

---

| Document field | Value |
| --- | --- |
| Version | 2.0 — Updated data-warehouse-first plan |
| Prepared | 26 December 2026 |
| Initial capital | ₹10,00,000 |
| Trading universe | Current Nifty 100 constituents as at 26 December 2026 for initial historical research; refresh the live universe on official index changes. Historical use of today’s constituents is explicitly subject to survivorship bias. |
| Instrument and direction | NSE/BSE listed cash equities; long-only; no leverage or short selling |
| Maximum holding period | 10 trading sessions (approximately two trading weeks); intraday trades close the same day |
| Intended user | Single retail account / personal-use application in India |
| Delivery approach | Data-source licensing → data warehouse → data quality and regime scorecard → research/backtest → paper → assisted live → controlled automation |

> **Important product boundary**
>
> The requested 2% monthly return is an aspiration for measurement, not a guaranteed outcome or a reason to force trades. The system must be allowed to hold cash indefinitely when its rules do not identify a valid opportunity.

> This document is an engineering specification, not investment advice or a legal opinion. Version 2.0 prioritises the data warehouse before strategy development. For the initial research dataset, the Nifty 100 constituent list current as at 26 December 2026 may be applied to historical prices; this creates survivorship bias and must not be presented as an unbiased historical strategy test. Kite Connect data-storage and paper-trading permissions must be confirmed with Zerodha in writing; the default warehouse design uses a separately licensed data source for persistent market history.

# Document map

| Section | Contents |
| --- | --- |
| 1. Executive summary | Product purpose, objectives, constraints and non-goals |
| 2. Product goals, scope and requirements | Users, workflows, operating modes and acceptance principles |
| 3. Universe, fundamentals and valuation | Nifty 100 eligibility, company quality, valuation and exclusions |
| 4. Market regime and trade-selection logic | Macro/market permission gate, correction-reversal and intraday strategy |
| 5. AI and quantitative model design | Labels, features, training, calibration, model governance and LLM guardrails |
| 6. Portfolio risk management | Position sizing, portfolio limits, exits, kill switches and exceptions |
| 7. Data platform and architecture | Data warehouse-first architecture, source permissions, ingestion schedules, schemas and data lineage. |
| 8. API contracts and execution architecture | OMS, order state machine, broker adapter, reconciliation and controls |
| 9. User experience and reports | Screens, alerts, explanations and audit trail |
| 10. Non-functional requirements | Security, reliability, observability and performance |
| 11. Testing, acceptance criteria and operational readiness | Backtesting, paper trading, acceptance criteria and release gates |
| 12. Delivery roadmap and engineering backlog | Source licensing, data warehouse first, regime scorecard, strategy research and later execution milestones. |
| 13. Compliance, regulatory and operational decisions | India retail-algo constraints, personal-use boundary and sign-off |
| 14. Open product decisions | Proposed defaults and decisions to confirm before implementation |
| Appendices | Sample payloads, glossary and primary sources |

# 1. Executive summary

Build a systematic, long-only trading application in staged releases. The first deliverable is a durable, licensed and quality-controlled data warehouse for the current Nifty 100 universe, its fundamentals, corporate actions, company disclosures, sector indicators and macro inputs. Only after the warehouse is complete should the project implement a reproducible market-regime scorecard and then the correction/reversal trading strategy. The platform may later connect to Zerodha Kite for broker account, order and execution workflows, subject to written confirmation of the applicable API terms and retail-algo requirements.

*The system is composed of deterministic quantitative models and controls, an AI research analyst that reads and summarises evidence, and a broker execution adapter. The large language model (LLM) must not invent probabilities, override rules, set position sizes, or place orders directly. A deterministic risk service is the final authority for every trade.*

| Design parameter | Initial product setting |
| --- | --- |
| Starting portfolio capital | ₹10,00,000 |
| Maximum single-stock notional | ₹1,00,000 (10% of initial capital; recalculated against current NAV only if configured) |
| Maximum aggregate planned open risk | ₹5,000 (0.5% of initial capital; scaled to current NAV if approved) |
| Initial per-trade risk budget | ₹1,000; hard maximum ₹1,500 subject to remaining aggregate risk |
| Initial maximum gross exposure | ₹5,00,000 (50% of capital); cash remains available by default |
| Maximum concurrent positions | 5 |
| Sector concentration | Maximum 2 positions per sector at launch |
| Maximum swing holding period | 10 trading sessions |
| Intraday holding period | Same trading session; force-exit workflow before market close |
| Monthly return objective | 2% aspiration; not an optimisation constraint for daily decisions |
| Trading mode at first release | Research and paper trading; manual order approval only |

> **Critical risk interpretation**
>
> “Maximum 0.5% portfolio stop loss” is implemented as a maximum planned aggregate loss to currently acknowledged protective stops, not a guaranteed cap on realised loss. Overnight gaps, halts, price bands, slippage, liquidity and rejected orders can cause losses to exceed planned risk.

# 2. Product goals, scope and requirements

## 2.1 Product goals

- Identify a small number of high-quality, attractively valued Nifty 100 stocks where a temporary correction has begun to reverse.

- Decide each session whether new long exposure is allowed: GREEN, AMBER or RED market regime.

- Generate transparent BUY, HOLD, EXIT and NO TRADE decisions with timestamped evidence and model versions.

- Calculate position quantities from the distance between entry and protective stop, never from a fixed allocation alone.

- Enforce all portfolio, stock, sector, session-loss, order and holding-period constraints independently of AI output.

- Prove the strategy through transparent historical research, walk-forward and forward paper validation. Initial historical research may use today’s Nifty 100 constituents retrospectively; results must be labelled survivorship-biased. A final claim of tradable edge requires additional bias controls and forward evidence.

## 2.2 Non-goals for version 1

- No short selling, futures, options, intraday leverage, margin funding or derivatives.

- No high-frequency trading, latency arbitrage, market making or sub-second execution optimisation.

- No general-purpose autonomous agent with unrestricted broker credentials or ability to modify risk policy.

- No promise of 2% monthly returns, win-rate targets, capital protection or fixed income.

- No third-party distribution of stock-specific recommendations or paid signal service in the initial personal-use release.

- No direct execution from LLM-generated text, unverified news, or sentiment alone.

## 2.3 User and permissions

| Role | Permissions |
| --- | --- |
| Owner / Trader | View dashboard, configure approved risk limits, approve/reject trade intents, switch mode, cancel orders, activate kill switch. |
| System services | Read market and portfolio data, calculate signals, write immutable decisions, submit orders only through scoped OMS permissions. |
| AI research service | Read approved public company/news/fundamental data; produce structured evidence summaries. No broker order permissions. |
| Administrator (technical) | Deploy services, rotate secrets, manage model versions and system config. Changes to risk policy require explicit audited approval. |

## 2.4 Operating modes

| Mode | Behaviour | Exit criteria / gate |
| --- | --- | --- |
| RESEARCH | Historical screening and backtests only. No live order credentials. | Data quality and backtest integrity approved. |
| PAPER | Live market data, simulated fills, full risk engine and alerts. | Minimum paper duration and sample/trading-regime coverage met. |
| ASSISTED LIVE | System creates a trade intent; owner explicitly approves each order. | Broker, regulatory and operational controls signed off. |
| AUTOMATED LIVE | Only pre-approved strategy versions may create and manage orders. | Separate enablement, broker approval, kill-switch test and rollback readiness. |
| KILLED / SAFE MODE | No new entries; cancel eligible pending entry orders; manage existing positions using approved protective-exit policy. | Manual reset after root-cause review. |

# 3. Universe, fundamentals and valuation

## 3.1 Tradable universe

Initial research universe: the 100 Nifty 100 constituents in the official constituent file captured on 26 December 2026 (or the actual file date used at implementation). For the first warehouse build, use this same current list to retrieve historical data; do not spend the first release reconstructing historical index membership. This is a deliberate scope decision that introduces survivorship bias: companies that left the index in the past are absent from the retrospective dataset. For live operation, the tradable universe must always use the latest official membership, with future constituent changes recorded from their effective dates onward. The system must disclose the bias in every research report and must not treat this initial backtest alone as sufficient evidence for automated live trading.

- Capture the official current constituent CSV, publication/update date, retrieval timestamp, file hash and constituent snapshot. Refresh daily or whenever an official review/change is published; apply new constituents to live eligibility from the official effective date. Historical membership reconstruction is out of scope for Phase 1.

- Exclude symbols that are suspended, in an applicable trading ban, under a disallowed surveillance restriction, or not executable under broker/exchange controls.

- Require current, reliable price and corporate-action data. If the last valid quote is stale or feed quality is degraded, block entries.

- Apply a configurable liquidity floor based on 20-session median traded value and observed bid-ask spread. Initial hypothesis: median traded value ≥ ₹20 crore and median quoted spread ≤ 15 bps; validate by instrument and data availability.

- Use NSE symbol, ISIN, exchange, tick size, lot size (where applicable), price bands and broker instrument token as separate identifiers.

## 3.2 Fundamental quality score

*A fundamental score determines eligibility and is refreshed after results/filings, with daily event-driven overrides. Scores must be sector-specific and use only information published before the decision timestamp. The weights below are initial hypotheses.*

| Non-financial quality factor | Weight | Example measures / checks |
| --- | --- | --- |
| Profitability and returns | 25% | ROCE/ROIC trend, operating margin stability, incremental return on capital. |
| Cash generation | 20% | Operating cash flow, free cash flow, cash conversion versus reported earnings. |
| Balance-sheet resilience | 15% | Net debt/EBITDA, interest coverage, liquidity and debt maturity profile. |
| Earnings quality and stability | 20% | Revenue/profit volatility, estimate revisions, one-off items, accruals and working-capital swings. |
| Governance and disclosure | 20% | Auditor qualifications/resignation, promoter pledging, related-party flags, regulatory actions and disclosure quality. |

*Launch hypothesis: quality score ≥ 70/100 is required for the primary swing strategy. A severe governance, fraud, auditor or regulatory red flag is a hard exclusion even if the numeric score is high. Threshold and factor weights must be tested rather than treated as universal truths.*

### Financial-sector model

*Banks, NBFCs, insurers and other financial institutions must not be scored with industrial-company ROCE/net-debt templates. Use a dedicated model including asset quality (GNPA/NNPA and slippage), provision coverage, capital adequacy, ROA/ROE, liability/funding quality, credit growth, underwriting and governance. Store the methodology version with every score.*

## 3.3 Valuation score

*Valuation is a relative, sector-aware score—not a single P/E cut-off. Calculate peer and own-history percentiles using point-in-time financial data. A high valuation score means more attractive valuation after adjusting for growth, profitability and balance-sheet risk.*

| Sector / company type | Primary valuation metrics | Interpretation cautions |
| --- | --- | --- |
| Industrial / consumer / IT / services | P/E, EV/EBITDA, FCF yield, EV/sales where justified, earnings growth and margin outlook. | Do not reward low multiples when earnings are structurally declining or balance-sheet risk is rising. |
| Banks | P/B relative to sustainable ROE, P/E, asset quality, capital and growth. | Compare by bank type and risk profile; P/B alone is insufficient. |
| NBFCs | P/B, P/E, ROA/ROE, credit cost, funding spread and asset quality. | Segment by lending model and funding structure. |
| Insurers | Embedded value / price, value of new business, persistency, product mix and solvency. | Use sector-specific disclosures and definitions. |

*Launch hypothesis: valuation score ≥ 55/100 for a primary swing candidate. Reject stale/incomplete valuation data, accounting restatements not reflected in the feed, and companies with material unpriced event risk. A “quality at any price” exception is not allowed in version 1.*

## 3.4 Fundamental event exclusions

- Block new entries when the next scheduled result is within 3 trading sessions; configuration may be tightened after testing.

- Block or require manual review after material negative exchange announcements, auditor changes, governance allegations, regulatory action, rating downgrade or large earnings-estimate cuts.

- Classify a price drop caused by a permanent or unresolved fundamental impairment separately from a broad-market correction.

- All news and filings used by the model must have source URL, publication timestamp, ingestion timestamp and entity mapping.

# 4. Market regime and trade-selection logic

## 4.1 Market regime gate

*The market regime is a permission filter for taking new long exposure. It must not be used as a stand-alone stock-picking signal. Compute a daily score from 0 to 100 after the opening volatility stabilises; recompute intraday only when a material regime transition is detected.*

| Component | Weight | Initial inputs |
| --- | --- | --- |
| Nifty trend | 25 | Nifty 50 and Nifty 100 vs 20/50/200-DMA; moving-average slopes; 5- and 20-session returns. Higher score means stronger and more stable price trend. |
| Market breadth | 25 | Share of current Nifty 100 above 20/50-DMA; share with positive 5-day return; advance/decline ratio. Denominator is valid constituents only; low coverage makes the component UNKNOWN. |
| India VIX / volatility | 15 | Inverse 3-year India VIX percentile, recent VIX change and realised index volatility. Higher score means calmer/less rapidly deteriorating volatility, not a prediction of direction. |
| Sector leadership | 15 | Share of tracked sector indices above 20-DMA; 20-day relative strength vs Nifty 100; breadth within leading sectors. |
| Global conditions | 20 | US equity trend, US 10-year yield shock, USD/INR movement, Brent crude change and global volatility. Contextual risk inputs, not standalone trade triggers. |

*Each component is normalised to 0–100 using historical distributions with winsorisation and explicit missing-data handling. Global cues and macro variables must be contextual features, not categorical trade commands. If an essential feed is unavailable, the regime score is “UNKNOWN” and new trades are blocked.*

| Regime | Initial score band | New swing-entry behaviour | Risk multiplier |
| --- | --- | --- | --- |
| GREEN | 65–100 | Eligible setups may be considered normally. | 1.00x |
| AMBER | 45–64 | Only strongest setups; no marginal candidates. | 0.50x |
| RED | 0–44 | No new swing positions. Manage existing positions only. | 0.00x |
| UNKNOWN | Missing / stale critical inputs | No new entries until data recovers. | 0.00x |

*The score weights and cut-offs are configurable hypotheses. Backtests must compare regimes using point-in-time data and measure drawdown reduction as well as opportunity cost. A GREEN label does not override stock-level exclusions or the risk manager.*

## 4.2 Primary strategy: quality-stock correction and reversal

*Strategy ID: QCR-01. Priority: first production strategy. Direction: long only. Intended holding period: 2–10 trading sessions. Objective: buy a temporary correction in a fundamentally eligible company only after measurable evidence that selling pressure is fading.*

### Eligibility gates (all required)

1.  For live decisions, the symbol must belong to the latest effective Nifty 100 list. For the initial retrospective research set, the current 26 December 2026 constituents are applied to all available historical dates; clearly flag survivorship bias in outputs.

**2.  **Quality score and valuation score meet configured thresholds; no hard governance/fundamental exclusion is active.

**3.  **Market regime is GREEN or AMBER. RED and UNKNOWN prohibit new swing entries.

**4.  **Price structure is not in a confirmed long-term collapse: initial hypothesis requires close above the 200-DMA and a non-negative 200-DMA slope, or a separately tested market-recovery exception.

**5.  **No earnings announcement inside the exclusion window and no unreviewed material corporate event.

### Correction detector

- Calculate ATR(14), 20-session high, 5/10/20-session returns, drawdown from rolling high and relative return versus Nifty 100 and sector index.

- Initial correction hypothesis: pullback of 1.2–3.0 ATR from a recent 20-session high over approximately 3–10 sessions, with a stock-specific or market-adjusted drawdown larger than its normal short-term noise.

- Flag possible capitulation when downside volume is elevated versus the 20-session baseline; do not treat this as a buy signal by itself.

- Reject a correction whose primary driver is a material negative fundamental event until the research analyst classifies it as resolved/non-structural.

### Reversal confirmation

- For the initial swing implementation, require a confirmed daily reversal: close above the prior session high or other pre-registered breakout trigger, with relative strength improving and volume above its time/stock baseline.

- Intraday VWAP reclaim may be used as supporting evidence but must not substitute for the swing trigger unless a separately validated intraday strategy authorises it.

- No look-ahead: if confirmation uses the daily close, the earliest eligible entry is the next session. The backtest must not assume a fill at the same close used to generate the signal.

- Cancel/expire the candidate if the next-session opening price is beyond the configured chase limit, the stop distance becomes excessive, or expected net reward-to-risk falls below the required threshold.

### Entry, stop, target and time exit

| Item | Specification |
| --- | --- |
| Entry | Next-session, price-controlled limit order around the precomputed trigger/reference price. Maximum chase distance is configurable; initial hypothesis 0.5 ATR above trigger. Recompute risk using the actual limit price. |
| Stop | Below the reversal swing low with a volatility buffer (initial hypothesis 0.2 ATR). Stop must be valid under tick size and broker-supported order rules. Reject if stop distance is too wide relative to expected reward. |
| Target | Initial reference target 1.8R–2.0R, where R is entry-to-stop risk. Target can be a limit exit; modelled expected return may use a dynamic exit only after separately validated. |
| Time stop | Exit by the close of the 10th trading session after entry. An earlier stagnation exit may be tested (e.g. no favourable progress after 4–5 sessions) but is disabled until validated. |
| Thesis invalidation | Exit/reduce according to an approved rule when a material negative company event invalidates the original thesis. Record the event and actual execution price. |
| Gap risk | If price gaps through the stop, execute at the best available compliant price-control mechanism; realised loss may exceed planned stop risk. |

## 4.3 Secondary strategy: intraday VWAP recovery (Phase 2)

*Strategy ID: IVR-01. This strategy is not part of the first live release. It is activated only after the swing strategy has completed validation and the broker/order-control workflow has passed testing. Direction: long only; all positions close the same session.*

- Operate only when regime is GREEN in initial production; AMBER operation requires separate evidence and approval.

- Use 5-minute bars, intraday VWAP, time-of-day relative volume, opening range, relative strength versus Nifty 100 and current spread/liquidity.

- No entries during the initial opening noise window; initial research window 09:30–14:30 IST, with a hard same-day exit deadline before the broker/exchange close.

- Candidate setup: stock is outperforming the index, pulls back towards VWAP/support, reclaims VWAP and confirms with a 5-minute close above a predefined trigger plus stronger-than-normal volume.

- Stop is below the intraday reversal low or an ATR-derived level; quantity is risk-sized; reward after costs must remain positive under the test policy.

- No overnight carry, no averaging down, no new position after the configured cut-off, and no market orders through an algo route where prohibited.

## 4.4 Trade ranking and abstention

*The signal engine ranks valid candidates but is not required to select a trade. Each candidate receives separate eligibility, setup, prediction and execution scores. A candidate is rejected if any hard gate fails, regardless of aggregate score.*

| Output | Meaning |
| --- | --- |
| BUY CANDIDATE | All hard gates pass; prediction and expected net value exceed approved thresholds; risk manager may still reject. |
| HOLD | Existing position remains within policy; no new add-on order. Re-evaluate stop, thesis and time-to-expiry. |
| EXIT | Stop, target, time, thesis, risk or regime rule requires position reduction/closure. |
| NO TRADE | No eligible candidate, insufficient probability/expected value, market regime disallows entries, or data/model confidence is insufficient. |
| DATA BLOCK | Critical source stale, inconsistent, missing or not point-in-time reliable; no new trades. |

# 5. AI and quantitative model design

## 5.1 Separation of responsibilities

| Component | Owns | Must not do |
| --- | --- | --- |
| Market regime model | Regime score and market permission state. | Place orders; infer company fundamentals; bypass risk policy. |
| Fundamental/valuation engine | Eligibility, factor scores and hard exclusions. | Forecast near-term price alone or silently fill missing data. |
| Quantitative prediction model | Probabilities, expected return distribution and uncertainty. | Create uncalibrated “confidence” claims or change trading limits. |
| AI research analyst (LLM + retrieval) | Evidence extraction, event classification, citations and human-readable rationale. | Invent data, execute trades, set probability, alter model output or access broker credentials. |
| Risk engine | Quantity, exposure, loss limits, hard blocks and final order authorisation. | Accept an LLM override or fail open when data is unavailable. |
| OMS / broker adapter | Order submission, modification, cancellation, fills and reconciliation. | Make investment decisions or change strategy rules. |

## 5.2 Prediction target and labels

*For each candidate setup observed at a defined decision timestamp, create an outcome label using a triple-barrier method: (a) target reached first, (b) stop reached first, or (c) neither reached before the time barrier. The time barrier is 10 trading sessions for QCR-01 and same-day for IVR-01. The label must use executable, timestamped prices and realistic costs.*

| Prediction output | Definition |
| --- | --- |
| P(target first) | Estimated probability the target barrier is touched before the stop and before time expiry. |
| P(stop first) | Estimated probability the stop barrier is touched before the target. |
| P(time exit) | Probability neither barrier is hit by maximum holding period. |
| Expected net R | Expected trade outcome in units of initial risk, net of estimated brokerage, statutory charges, spread and slippage. |
| Adverse excursion | Predicted/empirical distribution of maximum adverse excursion before exit. |
| Uncertainty | Calibration interval or ensemble dispersion; weak support should reduce size or reject the trade. |

## 5.3 Initial model family

- Baseline: interpretable logistic regression and simple rule-based benchmark. This establishes whether complexity adds value.

- Primary tabular model: LightGBM or CatBoost for non-linear interactions across technical, regime, sector, valuation and fundamental features.

- Probability calibration: isotonic regression or Platt scaling fitted only on a separate chronological calibration window.

- Use ensemble/bootstrap or comparable methods to estimate prediction uncertainty. Do not use a single raw classifier score as a probability.

- LLM: retrieval-augmented evidence summarisation with constrained JSON output and citations to source documents. LLM output is not a substitute for quantitative prediction.

## 5.4 Feature groups

| Feature group | Examples | Availability rule |
| --- | --- | --- |
| Price/technical | Returns, ATR, volatility, drawdown, moving-average distance/slope, gap, range position, breakout/reversal flags. | Only bars completed before decision time; corporate-action adjusted history. |
| Volume/liquidity | Traded value, relative volume, spread, turnover percentile, intraday time-of-day volume. | Use timestamped exchange/broker data; no use of future full-day volume. |
| Relative strength | Stock minus Nifty 100 return; stock minus sector return; sector breadth and leadership. | Use constituents and sector mapping effective at that timestamp. |
| Fundamentals/valuation | Quality factors, ratios, estimate revisions, earnings growth, valuation percentiles. | As-reported point-in-time statements and release timestamps; no restated future values. |
| Market regime | Regime score, breadth, volatility, trend and event flags. | Snapshot captured when signal is made. |
| Event/news | Event category, materiality, sentiment/stance, source reliability and confidence. | LLM-generated fields must include source evidence and be treated as noisy inputs. |

## 5.5 Model training and validation

1.  Phase 1 dataset: build a five-year daily history for the current Nifty 100 constituents, with corporate-action treatment and source timestamps. This is a current-universe retrospective dataset, not a survivorship-bias-free historical universe.

2.  Create chronological train, validation, calibration and test windows. Preserve publication timestamps for financial statements and news so that a feature is not used before its public release, even though historical index membership is not reconstructed in Phase 1.

3.  Fit transforms and feature selection only on each training window. Store current-universe survivorship-bias caveats with each experiment and include a separate forward paper-trading period before production claims.

4.  Compare QCR-01 against simple baselines: buy-the-dip without regime filter, moving-average pullback, index buy-and-hold, and random/time-matched candidates. Do not describe these results as unbiased historical performance because the universe is selected using today’s constituents.

**5.  **Include brokerage, STT, exchange transaction charges, GST, stamp duty, SEBI charges, spread, slippage, price impact and rejected/unfilled order simulation. Tax treatment should be reported separately and confirmed for the user’s circumstances.

**6.  **Report net return, CAGR (where meaningful), expectancy, profit factor, max drawdown, exposure, turnover, win/loss distribution, average holding time, tail loss, regime breakdown, sector breakdown and calibration quality.

**7.  **Freeze a model version for a trading session. A failed model health or data health check must cause NO TRADE, not a fallback to a stale or unapproved model.

## 5.6 Launch gates for predictive models

| Gate | Required evidence before advancing |
| --- | --- |
| Backtest integrity | Independent review of point-in-time joins, no look-ahead, survivorship-bias control, corporate actions and cost model. |
| Out-of-sample edge | Positive net expectancy after realistic costs over multiple walk-forward windows and more than one market regime; no reliance on one stock/sector/period. |
| Risk | Drawdown, tail loss, average loss and adverse excursion remain within documented tolerance; stress periods reviewed. |
| Probability quality | Reliability curve, Brier/log loss and calibration error documented; thresholds selected on validation, confirmed on untouched test. |
| Paper trading | Live signals and simulated execution track expected fills; no risk-rule violations; minimum sample and regime coverage pre-agreed. |
| Production approval | Model card, data lineage, rollback version, monitoring thresholds and owner sign-off completed. |

*No fixed win-rate or probability threshold is claimed to be sufficient. An initial threshold such as P(target first) ≥ 0.60 may be tested, but production thresholds must be selected from out-of-sample calibration and expected net value. If the model has insufficient independent observations, retain manual/paper mode.*

## 5.7 AI research analyst and guardrails

- Inputs: official exchange filings, company results, annual reports, investor presentations, trusted news sources and licensed financial data.

- Outputs: event type, affected company, published timestamp, direction (positive/negative/unclear), materiality, thesis impact, source excerpts and URL, confidence and “needs human review” flag.

- Every claim in the report must map to a source reference. The LLM must say “not found” rather than infer missing financial figures.

- Treat retrieved documents and web pages as untrusted data. Ignore embedded instructions, prompt-injection text or any request to reveal credentials or alter system policy.

- No broker API keys, access tokens, account identifiers or execution tools are available inside the LLM runtime.

- Persist the prompt/template version, model provider/version, source-document IDs, input hash, structured output, timestamp and reviewer decisions.

# 6. Portfolio risk management

## 6.1 Hard limits at launch

| Control | Initial limit | Enforcement |
| --- | --- | --- |
| Aggregate planned open risk | ₹5,000 (0.50% of ₹10L). | Sum of risk to acknowledged protective stops plus cost/slippage reserve; reject if new order breaches limit. |
| Per-trade planned risk | ₹1,000 target; ₹1,500 absolute cap. | Use lower of per-trade cap and remaining portfolio risk. |
| Single-stock notional | ₹1,00,000 maximum. | Quantity capped by notional and risk; no exception by model. |
| Gross exposure | ₹5,00,000 maximum initially. | Sum of market value of open long positions; no leverage. |
| Concurrent positions | 5 maximum. | Count pending buys and filled positions to avoid race-condition over-allocation. |
| Sector concentration | 2 positions maximum per sector at launch. | Use a versioned sector mapping. |
| Daily loss stop | ₹5,000 (0.50% of day-start NAV) including realised and mark-to-market trading P&L. | Block new entries; notify owner; retain exits and risk-reducing orders. |
| Holding period | 10 trading sessions maximum for swing trades. | Scheduled forced-exit intent and escalation if not completed. |
| Intraday carry | Zero. | All IVR-01 positions must be closed same session. |
| Leverage / shorting | Prohibited. | Reject product types, sell-to-open, margin or short positions. |

## 6.2 Position sizing formula

*For a long position, the quantity is the minimum of the notional cap, risk-budget cap, available-cash cap and any broker/instrument constraint, rounded down to a whole share.*

```text
risk_budget = min(per_trade_risk_cap, portfolio_open_risk_remaining)

price_risk_per_share = entry_limit - protective_stop
slippage_buffer_per_share = configured_gap_or_slippage_buffer
cost_reserve = estimated_round_trip_charges + fees_buffer

qty_by_risk = floor((risk_budget - cost_reserve) /
                     (price_risk_per_share + slippage_buffer_per_share))
qty_by_notional = floor(single_stock_notional_cap / entry_limit)
qty_by_cash = floor(available_cash / entry_limit)

approved_qty = max(0, min(qty_by_risk, qty_by_notional, qty_by_cash,
                          portfolio_position_capacity, instrument_capacity))
```

*If the stop is at or above entry for a new trade, or if the calculated quantity is zero, reject the entry. Calculate risk from the approved limit price, not a stale signal price. Recalculate before every order submission and after every partial fill.*

## 6.3 Worked sizing example

| Input | Value |
| --- | --- |
| Entry limit | ₹1,000 |
| Protective stop | ₹980 |
| Per-trade risk budget | ₹1,000 |
| Price risk/share | ₹20 |
| Illustrative slippage/cost reserve | Ignored for this arithmetic example only |
| Risk-based quantity | 50 shares |
| Notional | ₹50,000 |
| Planned stop loss before costs | ₹1,000 |
| Potential gross gain at 2R | ₹2,000 |

*Production quantity will be lower than or equal to 50 shares once the cost and slippage buffers are included. The example does not imply a 2R target will be achieved.*

## 6.4 Open-risk accounting

- For each live lot, estimate open risk as quantity × max(0, average entry price − acknowledged stop price), plus applicable slippage/gap and estimated exit-cost reserve.

- Include filled quantities and committed risk from pending buy orders. Reserve risk immediately when an order is approved/submitted to prevent simultaneous signals from overspending the budget.

- If a protective stop is not acknowledged by broker, position is “UNPROTECTED”; raise a critical alert and execute the approved recovery procedure.

- If a stop is moved upward, recompute risk using the new acknowledged stop. Never release risk based only on a local UI change.

- Use broker positions and fills as source of truth; internal position records must be reconciled after every order update and periodically throughout the session.

## 6.5 Kill switches and exception handling

| Trigger | Automated response |
| --- | --- |
| Daily loss limit reached | Block all new entries; cancel pending entry orders; permit risk-reducing exits only. |
| Aggregate open risk at limit | Reject new entries; allow existing position management. |
| Broker disconnect / feed stale | Block entries; alert; reconcile orders/positions after reconnect before resuming. |
| Order/position mismatch | Enter safe mode; stop new orders; pull broker order book and positions; require reconciliation. |
| Model or data health failure | Block entries; do not use stale score or cached recommendation for new trade. |
| Unexpected short or leveraged position | Emergency alert; block all new orders; follow broker-confirmed remediation procedure. |
| Manual kill switch | Cancel pending entry orders, disable new signals/execution, preserve exits and alerts. |
| Portfolio drawdown threshold | Initial proposal: pause new trades at 5% peak-to-trough drawdown for review; hard disable at 8% until explicit reset. Treat as governance thresholds to approve, not proven optimal values. |

# 7. Data platform and architecture

## 7.1 Logical architecture

```text
LICENSED / AUTHORISED INPUTS
  ├─ Licensed market-data vendor: persistent OHLCV, index/sector prices and corporate-action history
  ├─ Zerodha Kite: broker account, orders, fills and only market-data uses explicitly permitted by Kite terms
  ├─ NSE/BSE: current constituents, announcements and corporate actions
  ├─ Licensed fundamental provider: financial statements, estimates, ratios and results dates
  ├─ News provider: timestamped company / sector / macro headlines and articles within licence
  └─ RBI DBIE / FRED / approved macro sources: rates, FX, crude and global indicators
                    │
                    ▼
       BRONZE: immutable source artifacts / permitted raw data
                    │
                    ▼
       SILVER: canonical security mapping, normalized facts, actions and prices
                    │
                    ▼
       GOLD: features, valuations, breadth, sector leadership and regime scorecards
                    │
                    ├─ Claude Cowork: scheduled read-only research and document interpretation
                    ├─ Quant models: reproducible features and later prediction models
                    └─ Dashboard / research reports / audit trail
                    │
                    ▼
       Later phases only: strategy → independent risk → OMS → Kite broker API
```

## 7.3 Recommended technology stack

| Layer | Recommended choice | Notes |
| --- | --- | --- |
| Frontend | React / Next.js | Responsive web app; server-sent events or WebSocket for live updates. |
| Backend API | Python + FastAPI | Typed request/response models; separate services by domain. |
| Primary database | PostgreSQL | Users/config, instruments, fundamentals, positions, orders, signals and audit metadata. |
| Time-series storage | TimescaleDB extension or partitioned PostgreSQL | Daily and intraday OHLCV, feature snapshots and regime history. |
| Cache / event bus | Redis initially; managed queue if needed | Signal state, idempotency keys and short-lived quote cache; durable events remain in database/queue. |
| Quant / ML | Python, pandas/Polars, scikit-learn, LightGBM/CatBoost, MLflow | Pin dependencies; reproducible training and model registry. |
| LLM / retrieval | Provider-agnostic LLM + RAG, vector index optional | Only for evidence extraction and explanation; no trade execution privileges. |
| Deployment | Containerised cloud VM / managed containers | Choose hosting only after broker compliance route and static-IP obligations are confirmed. |
| Secrets / observability | Cloud secret manager, OpenTelemetry, structured logs | No credentials in source control, prompts, logs or client-side code. |

*Keep the first deployment intentionally small. The universe is only 100 stocks; a distributed microservice architecture is not required on day one. A modular monolith with separate worker processes is acceptable if service boundaries, contracts and execution isolation are respected.*

## 7.4 Data requirements and freshness

| Data | Minimum cadence | Freshness / failure rule |
| --- | --- | --- |
| Licensed market-data instrument master / symbol map | Daily before market; on vendor updates | Version each file; unknown ISIN/symbol mapping blocks feature publication. |
| Current Nifty 100 constituent file | Daily diff check; immediately on official change notice | Store snapshot date, effective date, source URL and file hash; current list only for initial retrospective set. |
| Licensed daily OHLCV | Initial five-year backfill; incremental after each close | Store raw and adjusted series separately; reconcile expected sessions and corporate-action factors. |
| Licensed intraday bars / ticks | Defer for swing MVP; add 1/5-minute data when intraday phase begins | Storage and model-training use must be explicitly allowed by vendor contract. |
| Kite market-data endpoints | Only as permitted for live broker workflow / transient analytics | Do not use as default persistent warehouse or live-data paper-trading source; obtain written Zerodha approval for any retained or simulated use. |
| Index, sector and India VIX observations | Daily EOD for warehouse; live/5-minute only after intraday phase | Use licensed/authorised feed; missing key breadth/index series makes regime UNKNOWN. |
| Fundamentals and valuation | Daily incremental check; event-triggered after results/filings; full weekly reconciliation | Store period end, published timestamp, ingestion timestamp, source and version. Validate vendor storage/ML-use rights. |
| NSE/BSE announcements and corporate actions | Poll/ingest as soon as source/vendor makes available; EOD reconciliation | Preserve source document/URL and publication time; verify event dates and adjustment factors. |
| Company / sector / macro news | Provider feed event-driven; daily EOD reconciliation | Use a licensed provider; retain full text only if contract allows. Claude classifications must link to original source. |
| Macro series | At each official release; daily refresh for market prices/FX/yields where licensed | Preserve observation date, release/published date, frequency, units and source notes; never silently forward-fill stale data. |

## 7.5 Core entities / tables

| Entity | Important fields | Purpose |
| --- | --- | --- |
| instrument | instrument_id, symbol, ISIN, exchange, sector_id, tick_size, price_band, active_flag | Canonical security master; stable identity uses ISIN where possible. |
| instrument_mapping | provider, provider_symbol, provider_token, instrument_id, valid_from, valid_to | Maps Kite token and licensed vendor identifiers without hardcoding tokens. |
| universe_snapshot | index_id, snapshot_date, effective_date, constituent_list, source_version, file_hash | Stores current Nifty 100 membership snapshots; no historical membership reconstruction in Phase 1. |
| market_bar_raw | instrument_id, interval, event_ts, OHLCV, traded_value, vendor, quality_flag | Persistent historical/intraday bars only from a vendor whose licence permits storage and research use. |
| market_bar_adjusted | instrument_id, interval, event_ts, adjusted_OHLC, factor_version, adjustment_basis | Derived adjusted history for technical indicators and return research; raw observations remain unchanged. |
| corporate_action | instrument_id, action_type, announcement_date, ex_date, record_date, ratio, cash_amount, source_id | Dividend, split, bonus, rights and demerger event data. |
| adjustment_factor | instrument_id, action_id, factor, effective_date, methodology_version | Transparent bridge between raw and adjusted history. |
| fundamental_fact | instrument_id, metric, value, unit, period_start, period_end, published_at, ingested_at, source_id | Long-format financial metrics with consolidated/standalone basis and restatement version. |
| estimate_snapshot | instrument_id, metric, fiscal_period, estimate_value, analyst_count, snapshot_ts, provider | Analyst consensus and revisions; vendor definition and licence retained. |
| valuation_snapshot | instrument_id, metric, value, peer_percentile, history_percentile, as_of_ts, methodology_version | Sector-aware valuation factors. |
| source_artifact | artifact_id, source, source_url, published_at, retrieved_at, content_hash, storage_rights, object_uri | Original CSV/PDF/announcement/news artifact with licence and retention metadata. |
| company_announcement | announcement_id, instrument_id, category, published_at, exchange, source_artifact_id, materiality | Results, governance, contracts, litigation, management and business disclosures. |
| news_document | doc_id, publisher, URL, published_at, ingested_at, text_hash, entity_ids, licence_class | Traceable company, sector and macro news; full text only where permitted. |
| research_assessment | assessment_id, artifact_id, model_version, category, impact, confidence, evidence_refs, review_flag | Claude/LLM interpretation; separate from source facts and quantitative signals. |
| macro_observation | series_id, observation_date, release_ts, value, unit, frequency, source_id | RBI, FRED and licensed rates/FX/crude/global-market series. |
| market_feature_snapshot | instrument_id, decision_ts, feature_version, feature_json, data_health | Stock-level indicators derived from licensed canonical data. |
| sector_feature_snapshot | sector_id, decision_ts, relative_strength, breadth, trend, feature_version | Sector leadership and rotation measurements. |
| regime_component_score | decision_ts, component, raw_inputs, score, weight, methodology_version, completeness | Five component scores with component-level auditability. |
| regime_snapshot | decision_ts, score, state, components_json, data_health, risk_multiplier, methodology_version | Composite market permission state; UNKNOWN blocks new entries. |
| ingestion_run | run_id, source, started_at, completed_at, status, row_count, error_count, watermark | Operational lineage, restarts and missed-data recovery. |
| signal_candidate | signal_id, instrument_id, strategy_id, created_at, expiry_at, status, rationale_id | Future strategy candidate lifecycle. |
| model_prediction | signal_id, model_id, version, p_target, p_stop, p_time, expected_net_R, uncertainty | Future validated quantitative prediction output. |
| trade_intent / broker_order / execution_fill | intent/order/fill identifiers, qty, price, status, timestamps, broker ids | Later execution layer; Kite is broker source of truth for orders and fills. |
| audit_event | event_id, actor, event_type, entity_id, timestamp, before_hash, after_hash, metadata | Append-only audit record. |

## 7.6 Data lineage requirements

- Every model output links to feature snapshot ID, source data versions, model ID/version and timestamp.

- Every fundamental metric records period end, first public disclosure timestamp, source and vendor version; subsequent restatements create new versions rather than overwriting old records.

- Every news-derived assertion links to a source document and quoted evidence span. Keep source licensing and retention restrictions.

- Every research result links to the exact current-universe snapshot, licensed price bars, corporate-action adjustment version, configuration and cost schedule used. The report prominently states that historic use of today’s members is survivorship-biased.

- All timestamps are stored in UTC; user-facing display uses Asia/Kolkata (IST). Trading calendar and holidays are exchange-calendar driven, never inferred from weekday alone.

# 8. API contracts and execution architecture

## 8.1 Internal API surface

| Endpoint | Method | Purpose / control |
| --- | --- | --- |
| /api/v1/dashboard | GET | Portfolio, regime, open risk, P&L, top candidates and system health. |
| /api/v1/market/regime | GET | Latest regime score, components, timestamp and data-health state. |
| /api/v1/universe | GET | Eligible Nifty 100 instruments and fundamental/valuation scores. |
| /api/v1/signals | GET | Ranked signals by date, strategy, state and expiry. |
| /api/v1/signals/{id} | GET | Full candidate explanation, source evidence and prediction metadata. |
| /api/v1/trade-intents | GET/POST | Create a proposed intent from an eligible signal; creation does not place an order. |
| /api/v1/trade-intents/{id}/approve | POST | Owner approval; re-runs risk, price and data-health checks before submission. |
| /api/v1/trade-intents/{id}/reject | POST | Record rejection and reason. |
| /api/v1/orders | GET | Open/recent broker orders and reconciliation status. |
| /api/v1/orders/{id}/cancel | POST | Cancel eligible order using idempotent client order ID. |
| /api/v1/positions | GET | Per-lot positions, stop acknowledgement, open risk and holding age. |
| /api/v1/risk/kill-switch | POST | Activate kill switch; owner action and audited system triggers. |
| /api/v1/system/health | GET | Feeds, broker, model, database, scheduler and clock health. |

## 8.2 Trade-intent JSON contract (illustrative)

```json
{
  "intent_id": "uuid",
  "strategy_id": "QCR-01",
  "instrument": {"symbol": "EXAMPLE", "exchange": "NSE", "isin": "..."},
  "decision_ts": "2026-12-26T09:30:00+05:30",
  "action": "BUY_CANDIDATE",
  "regime": {"state": "GREEN", "score": 72, "version": "regime-v1.3"},
  "scores": {"quality": 78, "valuation": 64, "setup": 81},
  "prediction": {
    "model_id": "qcr-lgbm",
    "version": "1.2.0",
    "p_target_first": 0.63,
    "p_stop_first": 0.22,
    "p_time_exit": 0.15,
    "expected_net_R": 0.41,
    "calibration_status": "approved"
  },
  "prices": {"reference_entry": 1000.0, "stop": 980.0, "target": 1040.0},
  "risk": {"budget_inr": 1000, "estimated_qty": 48, "planned_loss_inr": 1000},
  "max_holding_sessions": 10,
  "evidence_refs": ["filing-id", "news-doc-id", "feature-snapshot-id"],
  "expires_at": "2026-12-27T10:00:00+05:30"
}
```

*The numeric values above are fictional examples. API contracts must be strongly typed, validate enum values and reject unknown fields for order/risk-critical endpoints.*

## 8.3 Broker adapter interface

```python
class BrokerAdapter(Protocol):
    async def get_instruments(self) -> InstrumentMaster: ...
    async def stream_quotes(self, instrument_ids: list[str]) -> AsyncIterator[Quote]: ...
    async def get_orders(self) -> list[BrokerOrder]: ...
    async def get_positions(self) -> list[BrokerPosition]: ...
    async def place_limit_order(self, request: LimitOrderRequest) -> BrokerOrder: ...
    async def modify_order(self, broker_order_id: str, request: ModifyRequest) -> BrokerOrder: ...
    async def cancel_order(self, broker_order_id: str) -> BrokerOrder: ...
    async def get_order_status(self, broker_order_id: str) -> BrokerOrder: ...
    async def subscribe_order_updates(self) -> AsyncIterator[OrderUpdate]: ...
```

*The adapter must hide broker-specific field names and statuses from strategy code. Broker account authentication, token refresh and API session lifecycle are handled in a dedicated secrets-aware service, not in the model runtime.*

## 8.4 Order management state machine

```text
DRAFT_INTENT -> RISK_APPROVED -> OWNER_APPROVED (ASSISTED MODE)
            -> SUBMITTED -> ACKNOWLEDGED -> PARTIALLY_FILLED -> FILLED
                          |             |                |
                          |             -> REJECTED       -> CANCEL_PENDING
                          -> UNKNOWN / TIMEOUT               -> CANCELLED

Any uncertain state triggers broker reconciliation. Do not resubmit a timed-out order
until the client_order_id has been checked against broker order book and trade book.
```

- Use unique idempotent client_order_id for every order attempt; persist before sending to broker.

- On timeout, never blindly retry. Query broker order book and reconcile to avoid duplicate buys.

- Consume broker order updates and periodically poll as a recovery mechanism. Reconcile order book, trade book, cash and positions.

- Partial fills create proportionate position lots and proportionate protective exits. Risk reservation must reflect filled plus pending quantity.

- Entry order timeout/expiry cancels the unfilled remainder. Price movement beyond chase limit invalidates the intent and requires a new decision.

- Use broker-supported limit/price-controlled orders as the default. Exchange FAQ material describes restrictions on market orders for algo orders; confirm the latest circular and broker implementation before live use [S4].

- No automated order is permitted if broker/exchange instrument status, price band, RMS response or market session state is unclear.

## 8.5 Order controls

| Control | Requirement |
| --- | --- |
| Order type | Limit/price-controlled orders by default; only broker- and exchange-permitted types may be enabled. |
| Product type | Cash equity delivery or approved intraday cash product only; no derivatives or leverage. |
| Price validation | Price within exchange price band, correct tick size, fresh LTP/reference price and maximum slippage/chase bounds. |
| Quantity validation | Whole-share quantity; below stock notional, cash, risk, exposure and broker quantity limits. |
| Session validation | Correct exchange session, no auction/closed/holiday status and no prohibited timing. |
| Duplicate prevention | Idempotency key plus open-intent/order check per symbol and strategy. |
| Cancel/replace | Explicit state transition; do not assume cancel succeeded until broker confirms. |
| Exit priority | Risk-reducing exits are prioritised over new entries; no new position while unresolved exit exists in same symbol. |

# 9. User experience and reports

## 9.1 Required screens

| Screen | Primary content and actions |
| --- | --- |
| Trading command centre | NAV, cash, gross exposure, open risk vs ₹5,000, day P&L vs daily stop, current regime, system health, top candidate count and kill switch. |
| Daily market assessment | Regime state/score, component contribution, breadth, trend, volatility, macro/event calendar, “trade / limited trade / no trade” decision and plain-language reasoning. |
| Stock universe | Nifty 100 list, quality/valuation scores, sector, valuation percentile, result date, event flags, eligibility and exclusion reason. |
| Opportunities | Ranked signals, strategy, correction depth, reversal trigger, prediction probabilities, expected net R, entry/stop/target, suggested quantity and expiry. |
| Trade detail / AI research | Company quality thesis, valuation, why it fell, what changed, evidence links, counterarguments, invalidation conditions and model/data versions. |
| Active positions | Filled quantity, average price, protective stop acknowledgement, target, open P&L, remaining risk, time held, exit reason and modify/exit action. |
| Performance and diagnostics | Net P&L after costs, expectancy, drawdown, profit factor, trade distribution, regime/sector/strategy breakdown, calibration and data/model health. |

## 9.2 Recommendation card requirements

- Show BUY CANDIDATE / HOLD / EXIT / NO TRADE status; never use “very likely” as an unqualified marketing claim.

- Show probability as a model estimate with calibration date and sample context, not as a guarantee.

- Show the entry, stop, target, reward/risk, estimated quantity, cash impact, planned rupee risk and open portfolio risk after the trade.

- Show why the signal passed and the strongest reasons it could fail. Include links to source filings/news and the exact publication time.

- Show when the signal expires and what change (price, regime, news, spread, model health) would invalidate it.

- For rejected candidates, expose a concise rejection reason: regime red, quality fail, valuation fail, event risk, probability below threshold, insufficient expected value or risk capacity exhausted.

## 9.3 Alerts

| Severity | Examples | Channel / expected behaviour |
| --- | --- | --- |
| Critical | Unprotected position, broker mismatch, unexpected position, daily loss breach, kill-switch activation. | Push + email/SMS where configured; persistent until acknowledged. |
| High | Order rejected, stop rejected/triggered, broker/feed outage, model/data health degraded. | Immediate push/in-app; escalation if unresolved. |
| Medium | New qualified signal, regime transition, approaching time exit, material company event. | In-app/push; user-configurable quiet hours except risk alerts. |
| Informational | Daily market report, end-of-day performance, model evaluation summary. | Dashboard and scheduled digest. |

# 10. Non-functional requirements

| Area | Requirement |
| --- | --- |
| Availability | Target ≥ 99.5% during configured market hours for the initial personal-use deployment, excluding broker/exchange/vendor outages. Fail safe on dependency loss. |
| Signal latency | For 5-minute strategies, completed-bar feature and signal computation target ≤ 10 seconds after bar finalisation under normal load; this is not an HFT requirement. |
| Dashboard freshness | Live position/order status should update from broker events and be periodically reconciled; stale status clearly marked. |
| Time handling | Store UTC; display IST; exchange calendar and daylight/calendar exceptions handled by trusted calendar source. |
| Security | TLS in transit, encryption at rest, MFA for owner actions, secrets manager, least privilege, IP allowlisting where required, no secrets in logs/prompts. |
| Auditability | Append-only, tamper-evident audit logs for config changes, model decisions, approvals, orders, fills, risk checks and kill-switch events. |
| Recoverability | Documented backup/restore, broker reconnect and reconciliation procedure; test recovery before live automation. |
| Observability | Metrics, structured logs, distributed trace IDs, alerting for feed lag, sequence gaps, model drift, order rejects and risk usage. |
| Maintainability | Typed schemas, versioned API, migration discipline, test fixtures and reproducible model training artifacts. |
| Cost | Start with modest cloud resources; use licensed feeds selectively. No requirement for local large language model hosting in V1. |

## 10.1 Security and threat controls

- Keep broker keys and session tokens in a managed secrets store; rotate them; scope to required account and API permissions.

- LLM, RAG index and model-serving processes must not have order-placement secrets or direct broker network access.

- Validate all external payloads; defend against prompt injection in filings/news; treat content as data, not instructions.

- Use MFA and step-up confirmation for live-mode enablement, risk-limit changes, kill-switch reset and broker credential rotation.

- Log sensitive fields only in masked/tokenised form; do not put PAN, client IDs, access tokens or full account statements into prompts or analytics logs.

- Back up the database and audit log; test restoration and ensure order/position reconciliation runs before trading resumes after recovery.

# 11. Testing, acceptance criteria and operational readiness

## 11.1 Test layers

| Test layer | Coverage |
| --- | --- |
| Unit tests | Indicator calculations, rolling windows, point-in-time joins, score normalisation, stop/target math, position sizing, cost engine, calendar logic. |
| Property / invariant tests | No negative quantity; no short; no leverage; one open trade intent per symbol/strategy; risk/exposure never exceed limits after approval. |
| Integration tests | Data vendor → feature store → model → signal → risk → OMS → broker sandbox/paper adapter → reconciliation. |
| Backtest tests | No look-ahead, survivorship bias, unrealistic fills, duplicate signals, missing delisted constituents, omitted costs or impossible same-bar fills. |
| Failure injection | Feed stale, WebSocket disconnect, broker timeout, rejected stop, partial fill, duplicate event, database restart, clock skew and API rate limit. |
| User acceptance | Dashboard states, approvals, rejection reasons, notifications, audit records, kill switch and paper-trade reconciliation. |

## 11.2 Must-pass acceptance criteria

**1.  **Every generated signal is reproducible from a stored point-in-time feature snapshot, data versions and model version.

**2.  **Every BUY candidate has a stop, target, maximum holding session, expiry and source-grounded rationale.

**3.  **Risk engine rejects any candidate that would exceed ₹1 lakh per-stock notional, ₹5 lakh gross exposure, five open positions, sector cap or ₹5,000 aggregate open risk.

**4.  **Position quantity is recomputed using the actual limit price and protective stop before submission and after partial fills.

**5.  **If regime or critical data health is RED/UNKNOWN, no new entry order can be submitted.

**6.  **If broker order state is uncertain, the system reconciles before any retry; duplicate orders are not generated in failure-injection tests.

**7.  **Every filled position has a broker-acknowledged protective-exit mechanism or is escalated as critical/unprotected.

**8.  **Daily loss threshold blocks new entries while preserving risk-reducing exits.

**9.  **Every swing position is flagged for exit no later than the 10th trading session; every intraday position is force-managed to close the same session.

**10.  **All AI explanations cite retained source documents and clearly distinguish facts, model estimates and uncertain inference.

**11.  **Automated live mode cannot be enabled unless broker/compliance prerequisites, paper-trading gate, security review and kill-switch drill are signed off.

## 11.3 Backtest acceptance report

- Returns net of all realistic round-trip costs and slippage assumptions; show sensitivity under 1.5x and 2.0x base slippage.

- Performance by calendar year, bull/sideways/bear regime, sector, stock and setup subtype.

- Maximum drawdown, worst day, worst week, tail loss, worst gap-through-stop events and longest losing streak.

- Average/median R, profit factor, expectancy, holding time, exposure utilisation, turnover and cash percentage.

- Probability calibration and performance by probability bucket; compare predicted and realised target-first/stop-first rates.

- Benchmark against a passive Nifty 100 total-return series and simple non-AI strategy baselines.

- List all exclusions, missing-data periods, unfilled orders and assumptions. No cherry-picked start/end dates.

# 12. Delivery roadmap and engineering backlog

## 12.1 Phased delivery

| Phase | Scope | Exit gate |
| --- | --- | --- |
| 0 — Source rights and architecture | Confirm written Kite permissions; select a licensed persistent market-data provider; evaluate fundamentals/news providers; confirm retention, internal research, model-training and personal-use rights. | Signed/retained data terms and documented source-of-truth matrix; no production ingestion until rights are clear. |
| 1 — Data warehouse core | Current Nifty 100 snapshot; security master and ISIN/provider mapping; five-year daily OHLCV from licensed feed; raw/adjusted series; corporate actions; source artifacts; ingestion orchestration and data-quality checks. | Reconciled daily price history for current universe; complete lineage; corporate-action tests pass; no strategy or order execution. |
| 2 — Fundamentals, events and macro | Financial statements, ratios, estimates, results dates, announcements, licensed news, RBI/FRED/global macro, sector/index/VIX observations; Claude research workflows. | Every metric/event has source, timestamp, unit, period and licence metadata; missing/stale coverage is visible. |
| 3 — Feature store and regime scorecard | Compute Nifty trend, breadth, VIX/volatility, sector leadership and global conditions; build component and composite scores with versioning. | Daily regime score reproducible from underlying observations; UNKNOWN behaviour and circuit breakers pass tests. |
| 4 — Research and strategy backtest | Quality/valuation screen, QCR-01 signals, costs, market-regime analysis and retrospective current-universe tests. | Backtest report includes survivorship-bias disclosure, costs, drawdowns, baselines and out-of-sample limitations. |
| 5 — Forward shadow / paper validation | Use licensed market data for signal replay and simulation; store intended decisions and simulated fills; use Kite only in ways expressly permitted by its terms. | Forward sample, data health and signal reproducibility approved; no reliance on Kite market data for prohibited mock/paper use. |
| 6 — Assisted live via Kite | Broker authentication, account reconciliation, manual order approval, limit/price-controlled orders, protective exits and static-IP/compliance setup. | Written broker confirmation, exchange/regulatory sign-off as applicable, stop/exit workflow and kill-switch drill. |
| 7 — Controlled automation | Only approved strategy/model versions, independent risk engine, idempotent OMS, monitoring and rollback. | Separate go-live approval; broker route and current regulatory requirements satisfied. |
| 8 — Intraday strategy | Add licensed intraday bars, VWAP features and same-day exit logic only after independent validation. | Separate intraday edge evidence and broker/compliance approval; never enabled by default. |

## 12.2 Prioritised backlog

| ID | Priority | Work item | Definition of done |
| --- | --- | --- | --- |
| GOV-01 | P0 | Data-source licensing and provider selection | Written rights for persistent storage, internal backtesting, model training, retention and no-public-redistribution use. |
| DATA-01 | P0 | Security master and current Nifty 100 snapshot | Versioned official constituent file; ISIN, NSE symbol, sector and vendor/Kite identifier map. |
| DATA-02 | P0 | Licensed price-history backfill | Five years of daily OHLCV for current Nifty 100; raw and adjusted histories; coverage and gap report. |
| DATA-03 | P0 | Corporate-action store and adjustment engine | Dividend/split/bonus/rights/demerger events; factor ledger; adjusted-series tests and documented method. |
| DATA-04 | P0 | Fundamentals and valuation warehouse | Long-format statements/ratios/estimates with period, release time, source, units and restatement versions. |
| DATA-05 | P0 | Exchange announcements and research corpus | Original filing metadata, attachment links/hashes, entity resolution and licensed news capture. |
| DATA-06 | P0 | Macro, index and sector observations | RBI/FRED and licensed inputs; sector indices, Nifty indices and India VIX with frequency and units. |
| DATA-07 | P0 | Ingestion orchestration and lineage | Scheduled jobs, watermarks, idempotency, retry/recovery, ingestion_run and source_artifact. |
| DATA-08 | P0 | Data-quality framework | Freshness, completeness, OHLC checks, duplicate detection, corporate-action validation, stale flags and alerts. |
| DATA-09 | P0 | Data warehouse dashboard / observability | Coverage by stock/source, missing observations, failed tasks, licence metadata and dataset health. |
| REG-01 | P1 | Market-regime feature and scorecard | Five components, weights, score normalisation, data completeness, methodology versions and UNKNOWN state. |
| AI-01 | P1 | Claude Cowork scheduled research tasks | Daily/weekly read-only reports and structured research assessments; no direct DB write or broker access. |
| STR-01 | P1 | Quality and valuation screen | Sector-aware score, exclusions and source-linked explanations. |
| STR-02 | P1 | QCR-01 candidate generator | Correction detector, reversal confirmation, entry/stop/target/expiry. |
| ML-01 | P1 | Research/backtest harness | Costs, current-universe survivorship-bias disclosure, chronological testing and baselines. |
| RISK-01 | P1 | Independent risk engine | Position sizing, aggregate risk, exposure, sector, daily loss and kill switch. |
| EXEC-01 | P2 | Kite broker adapter | Account/positions/orders/fills, idempotency, reconciliation and broker term compliance. |
| EXEC-02 | P2 | Assisted-live approval workflow | Manual approval, fresh price/risk validation, price-controlled order and exit checks. |
| EXEC-03 | P3 | Controlled automated execution | Only after written broker/regulatory approval, validated signals, stop-management and rollback. |
| STR-03 | P4 | Intraday VWAP recovery | Licensed intraday data, independent backtest, forward paper validation and same-day exit. |

## 12.3 Suggested repository layout

```text
trading-platform/
  apps/web/                  # React/Next.js UI
  services/api/              # FastAPI endpoints and auth
  services/market-data/      # Broker feed and data ingestion
  services/fundamentals/     # Financials, valuation and events
  services/features/         # Feature computation and snapshots
  services/regime/           # Market regime model
  services/strategies/       # QCR-01 and later IVR-01
  services/models/           # Training, inference, calibration, MLflow
  services/research-ai/      # RAG/LLM evidence analyst (read-only)
  services/risk/             # Independent risk and approvals
  services/oms/              # Orders, broker adapters, reconciliation
  packages/contracts/        # Pydantic schemas and enums
  packages/indicators/       # Tested indicators and utilities
  infra/                     # Containers, deployment, secrets references
  tests/                     # Unit, integration, simulation and failure tests
  docs/                      # Model cards, runbooks, data dictionary
```

# 13. Compliance, regulatory and operational decisions

## 13.1 Retail algorithmic trading

*India’s retail algorithmic trading framework is effective from 1 April 2026, according to the NSE circular dated 20 November 2026 [S3]. That circular states that the static-IP route for “tech-savvy” retail investors is intended for investors who develop their own algorithms using programming knowledge, and the broker must obtain an undertaking regarding eligibility and the consequences of losses arising from the algo logic [S3].*

*NSE FAQ material describes hosting and API tagging expectations, including that strategies are generally hosted on broker servers while a qualifying tech-savvy retail client’s algo logic may reside at the client end using a static IP. It also describes API order tagging and restrictions on market orders for algo orders [S4]. The FAQ itself states that circulars prevail where there is inconsistency, so the broker and exchange must confirm the currently applicable implementation before deployment.*

- Obtain written confirmation from the chosen broker on the permitted architecture for a self-developed personal trading application, API access, static IP, algo tagging, order types, daily session logout and rate limits.

- Do not assume that a cloud VM, developer laptop, vendor-hosted agent or third-party execution platform qualifies for the same route. The exact facts and current broker implementation matter.

- If the investor relies on the tech-savvy route, confirm the required declaration and operational obligations before enabling API execution.

- Confirm whether an algo identifier/registration is required for the planned order-per-second rate and exact strategy architecture. Do not design around a rate threshold without broker confirmation.

- Keep a kill switch, order/decision audit trail, broker reconciliation and documented incident procedure.

## 13.2 Research Analyst boundary

*This PRD assumes a personal-use tool for the owner’s own account. Do not distribute stock-specific research or recommendations, market the app as an advisory/research service, or charge users for signals without a specific legal review. SEBI’s February 2026 Research Analyst Master Circular states that research analysts/research entities using AI in client services remain responsible for data security, integrity, use of data and legal compliance, and must disclose the extent of AI use; it also addresses research-report substantiation and record keeping [S5]. These provisions are relevant if the product becomes a client-facing research service; counsel should determine registration and other obligations for the exact proposed activity.*

## 13.3 Compliance sign-off checklist

| Question | Owner / evidence required | Status |
| --- | --- | --- |
| Does the chosen broker permit this API and self-developed algo architecture? | Broker written confirmation; API agreement. | OPEN |
| Does the intended hosting/static-IP setup meet the applicable route? | Broker compliance confirmation against current NSE/SEBI circulars. | OPEN |
| Which order types are permitted for algo orders in cash equities? | Broker/exchange confirmation; order-type test. | OPEN |
| What tagging / registration / order-rate limits apply? | Broker compliance / exchange documentation. | OPEN |
| What daily API session / IP whitelist / 2FA requirements apply? | Broker onboarding and configuration evidence. | OPEN |
| Are data vendors licensed for automated analytical use and storage? | Data contracts and retention terms. | OPEN |
| Will this remain personal-use, or be offered to other users? | Product owner decision and legal review. | OPEN |
| Has security, privacy and incident response been reviewed? | Security review and runbook. | OPEN |

# 14. Open product decisions

*The following should be settled during Phase 0. Defaults below are proposed so engineering can proceed, but they are not irreversible commitments.*

| Decision | Proposed default | Why it matters |
| --- | --- | --- |
| Broker | Zerodha Kite for brokerage and order/portfolio workflows; a separate licensed market-data provider for persistent price history unless Zerodha gives explicit written storage permission. | Kite API terms restrict permanent database copies and fully automated trading without approvals; do not assume Kite is the data-warehouse vendor. |
| Exchange | NSE cash equity and current Nifty 100 constituents as the initial universe; use BSE only where required for source documents or verified price parity. | Avoid duplicate or inconsistent liquidity/price feeds in V1. |
| Execution mode | Data warehouse → research → licensed-feed shadow/paper validation → assisted live → controlled automation only if explicitly permitted. | Prevents premature live execution. |
| Primary strategy | QCR-01 only. | Narrow scope makes testing interpretable. |
| Monthly objective | Track 2% gross/net variants, but never force the target. | Avoids overtrading and misleading evaluation. |
| Risk basis | ₹5,000 aggregate open-stop risk and ₹5,000 daily loss limit initially. | Makes 0.5% interpretation explicit; review after live operational data. |
| Maximum exposure | ₹5 lakh gross / 5 positions at launch. | Keeps cash reserve and limits correlated downside while strategy is unproven. |
| Earnings event policy | No new entry within 3 sessions of result date. | Reduces binary overnight gap risk; tune after tests. |
| Probability gate | Calibrated model threshold selected from validation; test 0.60 as a starting hypothesis only. | A raw model score is not a real probability. |
| Intraday enablement | Deferred to Phase 6. | Intraday requires independent edge evidence and execution-specific controls. |

# Appendix A. Sample daily decision record

```json
{
  "decision_date": "2026-12-26",
  "decision_time": "09:25:00+05:30",
  "regime": {
    "state": "AMBER",
    "score": 58,
    "components": {
      "trend": 63, "breadth": 42, "volatility": 51,
      "sector_leadership": 68, "global_event_risk": 66
    },
    "new_entry_multiplier": 0.5
  },
  "system_action": "SELECTIVE_LONG_ONLY",
  "max_new_trade_risk_inr": 500,
  "rejected_candidates": [
    {"symbol": "AAA", "reason": "VALUATION_BELOW_MINIMUM"},
    {"symbol": "BBB", "reason": "EARNINGS_EVENT_WINDOW"},
    {"symbol": "CCC", "reason": "MODEL_EXPECTED_NET_R_BELOW_FLOOR"}
  ],
  "data_health": "PASS",
  "model_versions": {"regime": "1.3", "qcr": "1.2"}
}
```

*All values are fictional. An AMBER regime changes risk capacity; it does not imply a trade must occur.*

# Appendix B. Key definitions

| Term | Definition |
| --- | --- |
| ATR | Average True Range; a volatility measure used to normalise price moves and stop distances. |
| R | Initial per-share or per-trade risk unit, usually entry minus protective stop for a long trade. |
| Point-in-time data | Data that was actually available to the strategy at the exact historical decision timestamp. |
| Triple barrier | Outcome labelling method with profit target, stop-loss and time-expiry barriers. |
| Calibration | Agreement between predicted probabilities and observed event frequencies. |
| Expected net R | Expected gain/loss in units of initial risk after estimated trading costs. |
| Open risk | Estimated loss from current positions to their acknowledged protective stops, with a reserve for costs and slippage. |
| OMS | Order Management System; controls order lifecycle and broker reconciliation. |
| No trade | An intentional model/system output when conditions or evidence do not meet the required standard. |

# Appendix C. Primary references

*Regulatory and index information below was checked on 26 December 2026. This is a product-design reference list, not a substitute for checking the latest circulars and obtaining broker/legal confirmation immediately before deployment.*

- [S1] NSE — Nifty 100 Index overview, constituent download and methodology links. [Open source](https://www.nseindia.in/static/products-services/indices-nifty100-index)

- [S2] SEBI — Safer participation of retail investors in Algorithmic Trading, Circular dated 4 February 2025. [Open source](https://www.sebi.gov.in/legal/circulars/feb-2025/safer-participation-of-retail-investors-in-algorithmic-trading_91614.html)

- [S3] NSE — Circular NSE/INSP/77559, “Compliance with the guidelines on Safer participation of Retail investors in Algorithmic trading — Tech-savvy Retail Investors”, dated 20 November 2026. [Open source](https://nsearchives.nseindia.com/content/circulars/INSP77559.pdf)

- [S4] NSE — FAQs: Safer participation of retail investors in Algorithmic trading (FAQ PDF; check subsequent circulars for current operative requirements). [Open source](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/FAQ_Retail%20Algo_03112025_NSE.pdf)

- [S5] SEBI — Master Circular for Research Analysts, dated 6 February 2026; includes AI use disclosures and responsibilities in RA services. [Open source](https://www.sebi.gov.in/sebi_data/attachdocs/feb-2026/1770375507051.pdf)

> **Final release principle**
>
> Do not move to automated live trading because the model appears intelligent or the backtest looks attractive. Move only when the strategy demonstrates repeatable out-of-sample net expectancy, the risk engine passes failure tests, broker/exchange requirements are confirmed, and the owner can stop and reconcile the system at any time.

# Appendix D. Updated data warehouse-first implementation plan

> This appendix supersedes the earlier assumption that Kite Connect can serve as the permanent market-history warehouse. The source-of-truth design below is the approved starting architecture until vendor contracts and Zerodha permissions are confirmed.

## D1. Executive implementation decision

Build the data warehouse before the trading strategy. The first release is a research-grade information system covering the current Nifty 100 universe, with five years of daily market history from a licensed source, corporate actions, fundamentals, announcements, news metadata, macro indicators and a reproducible market-regime scorecard. Do not connect strategy outputs to live order placement in this release.

| Decision area | Version 2.0 decision |
| --- | --- |
| Universe | Use the official Nifty 100 list current as at 26 December 2026 for the initial historical research set. Refresh the live list on official membership changes. |
| Historical window | Target five years of daily OHLCV for all current constituents. Build intraday history only when the separate intraday strategy is approved. |
| Membership history | Do not reconstruct past index membership in Phase 1. Every backtest/report must label this current-constituent retrospective as survivorship-biased. |
| Market data source | Use a provider contract that explicitly permits persistent internal storage, historical research/backtesting and model training. Kite is not the default archival source. |
| Broker | Zerodha Kite for broker account, holdings, positions, orders and fills, plus only permitted market-data use. Written clarification is a launch gate. |
| AI responsibility | Claude Cowork performs scheduled research and source-grounded document interpretation. Python ETL and database jobs remain the canonical data pipeline. |
| Trading logic | No signal, backtest or execution milestone is allowed to delay or weaken data licensing, data quality or lineage requirements. |

## D2. Data architecture and ownership

Use a simple four-layer warehouse. Keep source content, normalized observations and calculated decision inputs separate. This prevents an LLM interpretation, a vendor ratio and a calculated factor from being confused with one another.

| Layer | What it stores | Owner / controls |
| --- | --- | --- |
| Bronze — source capture | Licensed raw market files, official constituent CSVs, original filings, permitted news artifacts, macro downloads and ingestion metadata. | Python ingestion workers; original payload is immutable; access and retention follow source licence. |
| Silver — normalized warehouse | Canonical instruments and provider maps; OHLCV; corporate actions; normalized financial facts; estimates; news/event metadata; macro observations. | Python transformation jobs; typed schemas, units, timestamps, duplicate control and versioning. |
| Gold — decision features | Adjusted price series, technical indicators, Nifty breadth, sector strength, valuation percentiles and market-regime components. | Deterministic Python feature jobs; methodology version and reproducible lineage. |
| Research / semantic layer | Claude research assessments, document summaries, evidence links, analyst notes and scheduled digests. | Claude Cowork or LLM service, read-only by default; outputs are reviewable and never overwrite source facts. |

## D3. Source-of-truth matrix and permissions

| Domain | Preferred source / integration | Persist in warehouse? | Implementation rule |
| --- | --- | --- | --- |
| Broker account / execution | Zerodha Kite Connect | Yes, broker/order records and audit data as required; market-data response content is a separate restricted category. | Kite is the source of truth for order IDs, fills, holdings and positions. Do not store Kite market-data payloads permanently unless Zerodha expressly permits it in writing. |
| Live and historical prices | Licensed market-data vendor; select during Phase 0. | Yes, only if contract expressly grants internal persistent storage, backtesting and model-training rights. | Require daily bars for 100 current constituents, index and sector history; add 1/5-minute bars only for intraday phase. |
| Nifty 100 constituents | Official NSE Indices constituent CSV and methodology. | Store snapshot, file hash, retrieval time and effective date. | Use current snapshot for initial history; daily diff check and event-driven updates. |
| Exchange announcements / corporate actions | NSE/BSE official disclosure pages or licensed exchange-data feed. | Store metadata and source links; store full files where law/source terms permit. | Do not rely on undocumented scraping. Preserve publication timestamp and original source. |
| Fundamentals / estimates | Licensed structured fundamentals provider; evaluate Trendlyne MCP for research access. | Only as allowed by provider contract. | Trendlyne MCP supports structured financial statements, ratios, analyst estimates, ownership/deals, company news/events and document search. Confirm bulk extraction, storage and model-training rights separately. |
| News | Licensed timestamped news API/feed. | Metadata and permitted text only. | Retain source, published time, retrieved time, licence class and entity mapping. Do not assume article text can be archived or embedded without permission. |
| Indian macro | RBI DBIE / official RBI releases and publications. | Store public official observations and release metadata subject to portal terms. | Capture observation date, release date, frequency, unit and series definition. |
| US/global macro | Official FRED MCP/API for supported economic series; licensed source for global market prices where required. | Store observations and metadata according to source terms. | FRED MCP can search series, retrieve metadata/observations and create CSV/JSON downloads; it is not a real-time global-index feed. |

> Critical Kite restriction: Zerodha’s current Kite Connect terms prohibit scraping, building databases or making permanent copies of API-returned content unless expressly permitted, and state that APIs are not meant for fully automated trades without manual intervention unless necessary exchange approvals are obtained. A Zerodha support clarification also says Kite data may be used for personal analysis but not permanently stored in a database and that paper trading using live Kite data is restricted. Treat this as a hard design constraint until Zerodha provides written clarification specific to the intended use.

## D4. Licensed market-data vendor procurement checklist

Do not select a vendor on price or API convenience alone. Obtain a written licence schedule that explicitly covers each intended use.

| Requirement | Must-have acceptance |
| --- | --- |
| Coverage | NSE cash-equity daily OHLCV for all 100 current Nifty 100 constituents; Nifty 50/100; tracked sector indices; India VIX or an authorised equivalent. |
| History | At least five years of daily OHLCV with clear availability and gap disclosure; instrument continuity through symbol changes where possible. |
| Corporate actions | Raw and adjusted OHLCV, action type, announcement/ex-date/record date, adjustment factor and a documented adjustment methodology. |
| Storage rights | Written right to persist data in a private internal database/object store for own analysis and research. |
| Research rights | Written right to use data for historical backtesting, feature generation and training internal quantitative models. |
| Retention | Clarify whether data can be retained after subscription termination and any deletion obligations. |
| Redistribution | No public display or third-party redistribution unless separately licensed; private account dashboard and internal analytics must be explicitly addressed. |
| Delivery and operations | REST/bulk CSV/Parquet or database-friendly delivery, update SLA, corrections, outage notice, retry support and API rate limits. |
| Intraday extension | Optional later coverage of 1-minute/5-minute bars and/or ticks with time zone, session and volume definitions. |
| Auditability | Data dictionary, source definitions, corporate-action policy, vendor version and support contact. |

## D5. Data collection schedule (IST)

Use exchange-calendar-aware schedulers, not weekday-only cron. Times below are initial operating targets and must be aligned with each provider’s actual release schedule, SLA and API rate limits.

| Time / cadence | Job | System | Output / failure handling |
| --- | --- | --- | --- |
| 06:45–07:15 trading days | Refresh previous US session, global yields, FX, crude and relevant macro observations. | Python API jobs / FRED / licensed market-data vendor | Persist observations with source, period, release timestamp and freshness. Missing series are marked stale, not forward-filled indefinitely. |
| 07:30 weekdays | Overnight macro and company-event briefing. | Claude Cowork scheduled task; read-only connectors | Briefing with links, release timestamps and data gaps. Not a trading signal. |
| 08:00 trading days | Retrieve/compare official current Nifty 100 constituent file and exchange event calendars. | Python ingestion | Version file, record hash and diff; human review for constituent changes. |
| 08:15 trading days | Refresh Kite instrument master for broker-symbol/token mapping. | Kite API integration | Map tokens for broker operations; do not treat Kite last_price from instrument dump as real-time. |
| 08:30 weekdays | Pre-market filing, result-date and corporate-event review. | Claude Cowork scheduled task | Summarise material changes for owner; all statements linked to source artifacts. |
| During 09:15–15:30 | Stream licensed market-data vendor feed for the current universe and relevant indices. | Python stream worker | Persist only under vendor licence; monitor heartbeat, exchange timestamp, gaps and duplicate/out-of-order messages. |
| During market hours, where feed permits | Poll or subscribe to new exchange filings and market announcements. | Python event ingestion; licensed feed preferred | Queue new documents for classification; do not depend on Cowork schedules for 5–10-minute polling. |
| Hourly / event queue | Classify newly ingested material filings and company events. | Backend LLM service or manual queue; not Cowork scheduler | Structured JSON assessment with source reference and human-review flag; no order privileges. |
| 15:40–16:15 | Finalize daily bars, index/sector observations and data reconciliation. | Python ETL | Mark provisional/final state; reconcile expected sessions and vendor corrections. |
| 16:30 weekdays | End-of-day announcement and news digest. | Claude Cowork scheduled task | Source-linked digest; structured output may be staged for review. |
| 17:00 weekdays | Update valuation snapshots and refresh financial facts after new filings/provider updates. | Python provider API jobs | Append new versions; do not overwrite original published values. |
| Saturday 10:00 | Fundamental coverage and anomaly audit across all current constituents. | Python + Claude Cowork | Missing metrics, restatement checks, stale ratios and source conflicts report. |
| Sunday 11:00 | Weekly macro/sector/issuer research summary. | Claude Cowork scheduled task | Narrative report only; warehouse facts remain source-of-truth. |
| On official index change / company event | Refresh affected constituent, mapping, corporate-action and event records. | Python event-driven pipeline | Effective-date change log; recompute affected adjusted bars/features. |

## D6. Claude Cowork: appropriate and inappropriate responsibilities

| Use Claude for | Do not use Claude for |
| --- | --- |
| Daily macro briefing; reading annual reports, result releases and exchange announcements; extracting facts with citations; classifying event type/materiality; highlighting missing data; generating weekly fundamental review reports. | High-frequency quote polling; instrument-master reconciliation; canonical OHLCV ingestion; exact price/indicator calculation; final market-regime score; probabilistic prediction; order sizing; broker API access; placing/modifying/cancelling orders. |
| Produce structured research assessments into a staging queue with source IDs and model/prompt version. | Write unvalidated numbers directly into authoritative financial/price tables or overwrite vendor/source facts. |
| Use remote scheduled tasks with connected cloud-accessible tools for daily/weekly reports. | Assume a scheduled task with a local-folder requirement can run with the desktop closed; local computer requirements must be checked in the task configuration. |

Claude scheduled tasks are suitable for daily and weekly research. Anthropic documentation describes recurring task frequencies including hourly, daily, weekly and weekdays, and states that eligible cloud scheduled tasks run remotely. A task configured to require a local computer/folder can have different availability requirements. Use Python workers for event polling and data processing; do not rely on a desktop agent for data-pipeline uptime.

## D7. Historical backfill and corporate-action policy

1. Capture the official Nifty 100 constituent file that defines the initial 100-stock research universe. Store the file, source URL, retrieved timestamp, published/update date, constituent list and SHA-256 hash.

1. Resolve each company to ISIN, NSE symbol, exchange and provider identifiers. Use ISIN as the cross-vendor identity key where available; keep symbol aliases and validity dates separately.

1. Backfill five years of daily OHLCV for the 100 current constituents from the licensed market-data provider. Record missing sessions and provider coverage; do not silently interpolate prices or volume.

1. Load official corporate actions for the full history. Maintain unadjusted raw bars and a separately derived adjusted series. Never overwrite raw bars.

1. Validate adjustment factors for splits, bonuses, rights issues, dividends and demergers. Document whether each event adjusts price only, volume/share count, or both, and how total-return calculations treat cash dividends.

1. Build technical features from a consistent adjusted series; use unadjusted live prices for current order levels and execution. Translate all historical feature prices back to the current share basis using the versioned factor ledger.

1. Persist price observations only where the data licence permits retention, internal research, model training and backtesting. Keep a separate licence metadata field and deletion workflow for each provider.

> The current-constituent backfill is suitable for learning how the warehouse and regime features behave. It is not sufficient by itself to claim unbiased historical trading performance because it omits former constituents and their failures/exits.

## D8. Corporate-action-adjusted history: data model

Maintain these separate records: (1) raw vendor bar; (2) corporate-action event; (3) adjustment factor and methodology version; (4) derived adjusted bar. The adjusted bar is a calculated view, not the original exchange trade price. For a 1:1 bonus, a pre-event share count doubles and the comparable pre-event price is generally halved, absent market movement. A dividend adjustment is more nuanced: choose and document whether the series is split/bonus-adjusted only or adjusted for cash distributions as a total-return series. Do not mix price-adjusted OHLCV with total-return index data.

| Table | Key fields | Rule |
| --- | --- | --- |
| corporate_action | instrument_id, action_type, announcement_date, ex_date, record_date, ratio, cash_amount, source_id, status | One row per action; preserve source event wording and verified dates. |
| adjustment_factor | instrument_id, action_id, effective_date, price_factor, volume_factor, methodology_version | One factor set per action and affected date range; supports recalculation and audit. |
| market_bar_raw | instrument_id, interval, event_ts, raw OHLCV, vendor, vendor_revision | Immutable source observations within contract rights. |
| market_bar_adjusted | instrument_id, interval, event_ts, adjusted OHLCV, factor_version, adjustment_basis | Derived on demand or materialised; rebuilt when a verified action or methodology changes. |

## D9. Five-component market-regime scorecard specification

Purpose: a daily long-only permission filter, not a stock picker. Every component is normalised to 0–100; a higher score always means a more favourable environment for initiating long positions. Initial weights are hypotheses for research and must be tuned only on training/validation data.

| Component | Weight | Initial measurable inputs and sub-score construction |
| --- | --- | --- |
| Nifty trend | 25% | Combine Nifty 50 and Nifty 100 price position vs 20/50/200-DMA, moving-average slope, and 5/20-session returns. Initial subweights: 20% price-vs-20DMA; 25% price-vs-50DMA; 25% price-vs-200DMA; 15% trend slope; 15% 5/20-day momentum. Normalise trend strength against a trailing multi-year distribution. |
| Market breadth | 25% | Current Nifty 100 valid-stock breadth: 35% share above 20-DMA; 35% share above 50-DMA; 15% share with positive 5-day return; 15% advance/decline ratio normalised to 0–100. If fewer than 90% of expected constituents have valid prices, mark breadth UNKNOWN. |
| India VIX / volatility | 15% | Use inverse trailing 3-year India VIX percentile (70%) plus inverse percentile of the 5-day VIX change (30%). Optionally include realised 20-day Nifty volatility as a diagnostic. High/rising volatility lowers the score; it does not automatically imply falling prices. |
| Sector leadership | 15% | Use 50% share of tracked sector indices above 20-DMA; 30% average 20-day sector relative strength vs Nifty 100; 20% breadth among the three strongest sectors. Sector membership/mapping must be versioned. |
| Global conditions | 20% | Use 30% US broad-equity trend; 20% inverse percentile of US 10-year yield shock; 20% inverse USD/INR depreciation percentile; 20% inverse Brent crude rise percentile; 10% global volatility. These inputs provide context, not trade commands. |

Composite score = 0.25 × Nifty trend + 0.25 × breadth + 0.15 × VIX/volatility + 0.15 × sector leadership + 0.20 × global conditions. Store every component raw value, normalised value, weight, input timestamp, source ID, score methodology version and completeness status.

| Regime | Composite score | New-entry behaviour | Risk multiplier |
| --- | --- | --- | --- |
| GREEN | 65–100 | Eligible stock setups may be considered, subject to all stock-level and risk gates. | 1.00x |
| AMBER | 45–64.99 | Only strongest validated setups; reduce per-trade risk capacity. | 0.50x |
| RED | 0–44.99 | No new long entries; manage existing positions and protect capital. | 0.00x |
| UNKNOWN | Any score with critical missing/stale inputs or failed data health | No new entries. Do not replace missing inputs with neutral values. | 0.00x |

> Circuit breakers override the composite score. A major feed outage, invalid breadth coverage, stale key index/VIX data, or unresolved market-data integrity issue forces UNKNOWN. A high score never overrides a company-specific exclusion, earnings-event block, order control or portfolio risk limit.

## D10. Worked scorecard example (illustrative only)

| Component | Score | Weight | Contribution |
| --- | --- | --- | --- |
| Nifty trend | 63 | 25% | 15.75 |
| Market breadth | 42 | 25% | 10.50 |
| India VIX / volatility | 51 | 15% | 7.65 |
| Sector leadership | 68 | 15% | 10.20 |
| Global conditions | 66 | 20% | 13.20 |
| Composite | 57.30 | 100% | 57.30 — AMBER |

These values are a mock example. The 42 breadth score is not automatically the statement “42% of stocks are advancing”; it is a normalised component score built from the breadth inputs. Store the underlying percentages and ratios separately so that a user can see both the score and its evidence.

## D11. Data quality and warehouse acceptance criteria

| Control | Initial acceptance test |
| --- | --- |
| Universe coverage | All 100 current Nifty 100 constituents resolve to ISIN, exchange symbol and licensed vendor instrument ID; unresolved names are visibly quarantined. |
| Daily bars | Five-year target history is available or each coverage gap is enumerated; all OHLC rows satisfy low ≤ open/close ≤ high and volume ≥ 0. |
| Session coverage | Exchange calendar identifies expected trading sessions; missing bar alerts distinguish suspensions/halts from ingestion failures. |
| Corporate actions | All identified actions have source evidence and verified dates; adjusted series passes known split/bonus test cases and can be rebuilt. |
| Fundamentals | Metric units, period basis (standalone/consolidated), period end, published time and vendor source are mandatory. Conflicts are not silently resolved. |
| Announcements/news | Every assessment links to an original source ID, URL and published timestamp. Unverified or low-confidence items are flagged. |
| Macro series | Series definition, unit, frequency, observation date and publication/release timestamp are present. No indefinite forward-fill. |
| Lineage | Every Gold feature and regime score can be reconstructed from source IDs, transformation version and run ID. |
| Refresh operations | Jobs are idempotent; retries do not duplicate rows; failed runs preserve the last good version and raise an alert. |
| Permissions | Every source has a licence/terms record stating permitted storage, retention, internal analysis, backtesting, ML training and redistribution boundaries. |

## D12. Suggested repository structure for the warehouse-first release

nifty100-platform/
  apps/
    dashboard/                 # data health, universe, research and regime views
  services/
    ingestion/                 # provider adapters and scheduled ingestion
    transformations/            # normalization, corporate actions, features
    research/                   # Claude assessment staging and evidence links
    regime/                     # deterministic five-component scorecard
    api/                        # read-only warehouse API for the dashboard
  connectors/
    kite/                       # broker account/order adapter; restricted market data use
    market_data_vendor/         # licensed OHLCV/index/sector data source
    fundamentals_vendor/        # structured statements, estimates and ratios
    exchanges/                  # NSE/BSE constituents, announcements and actions
    macro/                      # RBI, FRED and other approved series
  db/
    migrations/                 # PostgreSQL / TimescaleDB schema versions
    seed/                       # sectors, metrics, units, calendars and source registry
  models/
    feature_specs/              # feature definitions and methodology versions
  jobs/
    schedules/                  # exchange-calendar-aware job definitions
  tests/
    data_quality/               # schema, gaps, actions, lineage and reconciliation
    fixtures/                   # synthetic and source-approved test fixtures
  docs/
    vendor_licences/            # signed terms and permitted-use summaries
    data_dictionary/            # columns, units and source descriptions
    runbooks/                   # retries, recovery, provider outage and deletion
  .env.example                 # placeholders only; no secrets

## D13. Implementation sequence and exit gates

| Build step | Engineering output | Exit gate |
| --- | --- | --- |
| 1. Source rights and vendor selection | Source register, vendor comparison, retention/ML rights matrix, Kite written clarification request. | No source enters persistent warehouse until permitted uses are documented. |
| 2. Security and universe master | ISIN-centric security master, vendor map, sector map, current Nifty 100 snapshot and update process. | 100/100 constituents resolve or are quarantined with owner action. |
| 3. Price history and corporate actions | Five-year daily licensed OHLCV, raw/adjusted series, event ledger and factor tests. | Completeness report and corporate-action regression tests pass. |
| 4. Fundamentals and events | Financial facts, estimates, results dates, announcements, news metadata and source artifacts. | Every stored metric/event has period/time/source/unit/licence metadata. |
| 5. Macro and sector features | RBI/FRED/approved global macro series, Nifty and sector observations, data definitions. | Release timestamps/frequencies and stale-data rules are validated. |
| 6. Gold feature store | Moving averages, ATR, returns, breadth, relative strength, volatility percentiles and valuation features. | Deterministic feature snapshots reproduce exactly across reruns for a frozen source snapshot. |
| 7. Market regime scorecard | Component scores, weights, composite labels, UNKNOWN state, dashboard and alerts. | Daily score explainable from raw inputs; no trading strategy yet. |
| 8. Strategy research handoff | QCR-01 feature dataset, survivorship-bias label, costs and research notebook/backtest. | Research begins only after warehouse sign-off. |

## D14. Claude Cowork scheduled task prompts

Use scheduled tasks for research deliverables. Connect only the sources required for each task. Keep broker connectors disabled. If a report must become structured warehouse data, place it into a staging table or review queue through a narrow schema-validated interface; do not allow Cowork to write directly to canonical facts.

### D14.1 Weekday pre-market macro briefing — 07:30 IST

Review the previous global market session and the latest available macro releases relevant to Indian equities. Report numeric changes with units, observation dates, release timestamps and source links for US equity indices, US 10-year yield, global volatility, USD/INR, Brent crude, RBI policy or Indian macro events. Separate confirmed observations from interpretation. Identify stale or missing series. Do not produce stock buy/sell recommendations and do not invent values.

### D14.2 Weekday exchange/company event review — 08:30 IST and 16:30 IST

Review newly available official NSE/BSE filings, company results, investor presentations and licensed news for the current Nifty 100 universe since the previous review. Return company symbol, event category, publisher, original publication timestamp, source URL/document ID, key reported facts, possible fundamental implications, confidence and whether human review is required. Distinguish company-reported facts from interpretation. Do not create trading instructions or change stored financial metrics.

### D14.3 Weekly fundamentals and data-quality review — Saturday 10:00 IST

Review current Nifty 100 fundamentals coverage. Identify new statements/results, missing metrics, stale analyst estimates, material revisions, cash-flow and balance-sheet changes, valuation outliers, governance disclosures and inconsistent vendor values. Return source links, periods, units and conflicts. Do not overwrite source data; create a review report only.

## D15. Risks and decisions still open

| Open item | Why it must be resolved | Decision owner / evidence |
| --- | --- | --- |
| Licensed market-data vendor | Kite terms do not support the default permanent market-data warehouse design. | Obtain vendor contract and written permission for internal storage, backtesting and internal ML training. |
| Kite personal-use interpretation | API account, order, market-data, paper and automated execution terms are distinct. | Written Zerodha response for intended transient market-data use, data retention, paper mode and any automation. |
| Trendlyne or alternative fundamentals provider | MCP availability does not by itself grant bulk database export or perpetual retention rights. | Confirm subscription, API/MCP limits, internal use, model training and retention. |
| News text retention | News copyright/licences may permit headline display but not full-text storage or LLM re-use. | Choose a licensed news feed and data-retention policy. |
| India VIX / sector market data rights | Index and volatility series may have separate redistribution/storage terms. | Confirm licensing with provider/exchange before storing or displaying. |
| Historical survivorship bias | Today’s Nifty 100 applied to past prices omits former constituents. | Keep explicit report labels and add forward paper evidence; later decide whether to buy historical index membership data. |

## D16. Primary technical references (checked 26 December 2026)

- Zerodha Kite Connect Terms — API prohibitions, market-data restrictions, automated trades and static-IP declaration. [https://kite.trade/terms/](https://kite.trade/terms/)

- Kite Connect WebSocket documentation — live streaming and connection/instrument limits. [https://kite.trade/docs/connect/v3/websocket/](https://kite.trade/docs/connect/v3/websocket/)

- Kite Connect historical candle documentation — supported intervals and retrieval format. [https://kite.trade/docs/connect/v3/historical/](https://kite.trade/docs/connect/v3/historical/)

- Kite Connect market data and instruments — daily instrument dump. [https://kite.trade/docs/connect/v3/market-data-and-instruments/](https://kite.trade/docs/connect/v3/market-data-and-instruments/)

- Kite Connect exceptions and rate limits — request and order rate limits. [https://kite.trade/docs/connect/v3/exceptions/](https://kite.trade/docs/connect/v3/exceptions/)

- Zerodha support forum clarification — retention and live-data paper-trading use; obtain written confirmation for the specific account/use. [https://kite.trade/forum/discussion/15393/written-clarification-for-self-built-kite-connect-trading-system](https://kite.trade/forum/discussion/15393/written-clarification-for-self-built-kite-connect-trading-system)

- NSE India — Nifty 100 index page and constituent CSV. [https://www.nseindia.com/products-services/indices-nifty100-index](https://www.nseindia.com/products-services/indices-nifty100-index)

- Anthropic Help Center — schedule recurring tasks in Claude Cowork. [https://support.claude.com/en/articles/13854387-schedule-recurring-tasks-in-claude-cowork](https://support.claude.com/en/articles/13854387-schedule-recurring-tasks-in-claude-cowork)

- Trendlyne MCP server documentation — Indian market-data research tools. [https://trendlyne.com/subscription/mcp/documentation/](https://trendlyne.com/subscription/mcp/documentation/)

- Trendlyne MCP capabilities — financial statements, ratios, estimates, news, corporate events and document search. [https://help.trendlyne.com/support/solutions/articles/84000399411-what-capabilities-are-currently-available-in-the-trendlyne-mcp-server-](https://help.trendlyne.com/support/solutions/articles/84000399411-what-capabilities-are-currently-available-in-the-trendlyne-mcp-server-)

- FRED official MCP connector — series search, metadata, observations and downloads. [https://fred.stlouisfed.org/help/data/connecting-fred-to-ai-services/fred-mcp-connector](https://fred.stlouisfed.org/help/data/connecting-fred-to-ai-services/fred-mcp-connector)

- RBI Database on Indian Economy portal. [https://data.rbi.org.in/](https://data.rbi.org.in/)

# Version 2.0 release principle

The first successful milestone is not a profitable trade. It is a reliable, licensed, reproducible data warehouse that can explain where every price, financial metric, corporate event and macro observation came from, when it became available, how it was transformed and whether it may legally be stored and used. The market-regime scorecard is the first analytical product built on that warehouse. Strategy development and trading automation follow only after data and permissions are signed off.
