# Hamir Sniper — Strategy, Search and Analysis Engine Architecture

Date: 23 December 2026

## Release boundary

This document describes a research architecture. The new regime router and all strategy-family selection remain research-only until the same-venue historical and prospective paper gates pass. No exchange order endpoints are permitted. Telegram publication remains separately locked.

## 1. Market discovery / search engine

The search engine answers **which markets deserve analysis first**, not which direction to trade.

1. Read the TheTrueTrade perpetual contract catalogue and 24-hour market statistics.
2. Keep the requested universe bounded to the highest-turnover eligible contracts (currently up to 60), with gold instruments explicitly retained when eligible.
3. Select up to 60 turnover-ranked contracts with valid market price/volume; retain gold instruments independently.
4. Fetch closed 15m and 1h histories. Derive aligned 30m bars from adjacent closed 15m candles, rejecting missing or misaligned pairs. If a symbol lacks 220 valid aggregated bars, fall back to its native 30m endpoint only for that symbol. This normally removes one history request per symbol without disabling the independent 30m setup path.
5. Evaluate the setup before requesting an order book. Only a genuine strategy candidate triggers a fresh same-venue bid/ask request; reject missing, crossed, stale, excessively wide or unexecutable quotes at final validation.
6. Rank the analysis universe by distinct available fields: quote turnover, open interest where supplied, and current funding burden normalized to a 24-hour equivalent using each contract's settlement interval; unknown intervals remain neutral. Spread is checked at candidate execution, not assumed before the book is fetched. Keep signed mark/index basis separate from the quality score.
7. Treat ranking as evaluation priority, not an alpha signal and not an additional exclusion gate. Preserve per-symbol history failures and missing-timeframe reasons rather than substituting data from another exchange.

Order-book imbalance and microprice remain shadow diagnostics. They may be promoted only after timestamp-aligned TheTrueTrade forward tests show incremental net value beyond spread and price-action inputs.

## 2. Analysis engine

The analysis engine has separate responsibilities:

- Data validation: chronological timestamps, aligned intervals, no gaps, valid OHLCV and fully closed candles.
- Regime classification: keep higher-timeframe directional context (1h, then 30m, then 15m fallback) separate from the local 15m/30m execution regime. A local range must not be hidden by an aligned 1h EMA bias. If a range-edge candidate exists while higher-timeframe direction is known, require the edge setup to agree with that direction. When no local range or directional context exists, abstain as TRANSITION.
- Setup detection: each setup family has its own detector and risk map. No universal indicator vote stack.
- Execution validation: refresh same-venue bid/ask after analysis; reject crossed/stale books, excessive spread, entry drift, invalid stop distance and inadequate net reward/risk.
- Explanation: retain setup name, timeframe, direction source, entry/stop/targets and deterministic rejection reasons.

The regime label is a router, not a trade signal. It does not predict profitability.

## 3. Setup families and routing

| Market regime | Research setup family | Entry idea | Status |
|---|---|---|---|
| Trend | EMA20 pullback + two-bar reclaim | Pullback toward EMA20 followed by reclaim of the prior micro-range in the higher-timeframe direction | Quarantined from router after negative historical expectancy; offline research only |
| Trend / continuation | Structure break + retest | Confirmed range break, controlled retest and micro-structure reclaim | Research-only; prior results weak |
| Trend / expansion | Momentum range breakout | 20-bar range break with ATR expansion and relative-volume confirmation | Not eligible for production; historical stop rate was poor |
| Range | Range-edge rejection | Bounded sweep of a range edge and close back inside | Quarantined from router after negative historical expectancy; offline research only |
| Reversal / transition | Liquidity sweep + displacement + FVG retest | Sweep, displacement, imbalance and reclaim | Frozen **Magic Cat (کت جادویی)** baseline; legacy internal function name remains HSLTC; profitability gate not yet passed |
| Very short-term | 5m impulse timing | 5m expansion aligned to higher timeframe | Research-only; prior sample negative |

The research router currently routes:
- TREND -> simple trend-pullback detector.
- RANGE -> range-edge rejection detector.
- TRANSITION -> abstain. A separate transition/reversal engine must be validated before this regime can create a candidate.

It deliberately does not choose between strategies using hard-coded score values. Scores are labels, not probabilities. No engine is enabled for Telegram publication by this change.

## 4. Validation and reporting

Every variant must be compared on the same symbol universe, time window, candle-close rules, entry convention and cost assumptions. Reports must include:

- trade count, win rate, TP/SL/time/censored outcomes, net expectancy and profit factor;
- symbol, direction, timeframe and regime breakdowns;
- MAE/MFE, stop gaps, same-bar collisions and reason-specific rejection counts;
- entry spread, drift, fees and funding coverage;
- equal-duration chronological stability slices for frozen rules;
- genuinely untouched walk-forward/out-of-sample folds, with no tuning on the holdout;
- friction stress and parameter sensitivity;
- prospective TheTrueTrade paper records.

The new chronological slices are descriptive stability checks only. They are **not** out-of-sample folds because no model is trained or reselected between them. They make weak or empty periods visible and prevent pooled metrics from concealing time concentration.

Historical backtests currently omit verified historical spread and funding coverage. Consequently, a positive fee/slippage-only result is not sufficient for release approval.

## 5. Release policy

A setup remains research-only until it has enough completed, non-overlapping out-of-sample trades, multiple chronological folds, positive net expectancy after all venue-specific costs including funding, acceptable profit factor and confidence interval, stable symbol/regime performance, friction robustness, and prospective forward-paper confirmation. No thresholds are loosened solely to increase signal count.

TheTrueTrade remains the primary venue. Toobit data may not be blended with TheTrueTrade prices, order books, fees or funding. Toobit signals, if ever enabled, require a separately labelled and independently validated pipeline.


## 2026-12-27 research quarantine

The 120-day historical report showed negative net expectancy for the experimental
regime router (1,517 trades; TP1 net expectancy -0.2032%, profit factor 0.516).
Its range-edge family (1,032 trades; -0.2137%, PF 0.503) and EMA20 pullback
family (485 trades; -0.1809%, PF 0.547) both failed the release criteria.
These families are therefore quarantined from live-scan shadow paper generation
by default (HAMIR_ENABLE_SHADOW_ROUTER=false). Their evaluators remain in the
offline research/backtest suite for future controlled experiments; this is not
a promotion or deletion of their research code.

The dedicated gold technical sample was only three trades and negative, so Gold
publishing remains independently approval-gated. Super-Risky 5m also remains
research-only until the dedicated history, execution-cost, margin-tier and
forward-paper gates are complete. No strategy is approved by these results.


## Paper ledger timeframe integrity

Paper records now persist their own `timeframe` and are advanced only by matching
closed candles: 15m records use 15m bars and 30m records use 30m bars. The
uniqueness key includes timeframe, so simultaneous same-symbol/same-side entries
at a shared 15m/30m boundary cannot overwrite each other. Legacy 30m rows are
reopened and replayed on 30m candles because prior TIME outcomes may have counted
15m bars; those historical 30m exits are not treated as verified results. The
legacy 15m panel signal ID format is preserved for backward compatibility.
Unapproved candidates remain private Paper research and are no longer returned
as actionable panel signals or channel posts.
