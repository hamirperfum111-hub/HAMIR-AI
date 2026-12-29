# Magic Cat Professional Strategy V2

Status: research implementation specification. This document does not approve live publication.

## Objective

Build a selective, execution-aware crypto futures strategy for Hamir Sniper. The strategy is designed to find a small number of high-quality opportunities without forcing a trade when market structure is unclear. It is signal-only: no order placement or exchange execution.

## Market model

Use three independent market states:

1. **Trend** — directional structure is established on the highest reliable closed timeframe, in priority order 1h, 30m, then 15m.
2. **Range** — price is rotating inside a bounded range with low directional efficiency. Only edge-based opportunities are eligible; the range middle is not an entry zone.
3. **Transition** — direction and range are not sufficiently established. Do not force a directional signal. A fresh, independently confirmed breakout may be researched, but must pass the same execution and cost gates.

A neutral 1h reading is not an automatic veto. The engine may use a valid 30m or 15m context. A lower timeframe may time an entry but may not contradict a confirmed higher-timeframe direction.

## Setup families

Each family has one defined job. Do not stack indicators that measure the same property.

### A. Liquidity sweep → reclaim → displacement / FVG retest
- Identify a sweep beyond a recent confirmed high or low and a close back through the level.
- Require directional displacement and a valid three-candle fair-value gap.
- Require a current, non-invalidated retest/reclaim and post-sweep structure confirmation.
- Stop is beyond the sweep extreme plus a volatility buffer.
- Targets are mapped to confirmed swing liquidity; R-multiple fallback is allowed only when structural targets are sparse.

### B. Sweep and reclaim without FVG
- Separate research family; not a relaxed version of A.
- Require the sweep candle to reclaim the range edge and close through the short micro-structure in the reversal direction.
- Stop remains beyond the sweep extreme.
- Do not let this family vote on the trend direction; it must align with the regime when a directional context exists.

### C. Momentum expansion
- Require a close beyond a defined prior range, a strong ATR-normalized body, relative volume expansion, and a close near the directional end of the candle.
- Reject an overextended breakout; do not chase a candle that has already travelled too far from the broken level.
- Stop is beyond the impulse candle with an ATR buffer; targets follow structure.

### D. SP2L (spike → pullback → second leg)
- Treat as an independent continuation setup, not as an extra confirmation indicator for A–C.
- Require a qualified impulse, controlled retracement that preserves the impulse origin, and a second-leg close beyond the pullback structure.
- Stop is beyond the pullback swing; targets follow confirmed structure.

### E. Structure break → retest → reclaim
- Research-only until independent out-of-sample validation is complete.
- Require a confirmed break, controlled retest that holds the broken level, and a fresh micro-structure trigger.
- No use of future candles or unclosed higher-timeframe context.

Previously negative trend-pullback and range-edge-rejection families remain quarantined. They must not be reintroduced simply to increase signal count.

## Non-overlapping tool responsibilities

| Input | Sole responsibility |
|---|---|
| EMA50 / EMA200 | Broad directional regime only |
| Confirmed swing structure and liquidity | Structure, invalidation and target placement |
| ATR | Volatility normalization and stop buffer |
| Relative volume | Momentum-expansion qualification only |
| FVG | Location/imbalance for setup A only |
| Order book bid/ask | Executable entry, spread and slippage validation |
| Funding / open interest | Context and risk warnings only; not duplicate directional votes |

No RSI/MACD/ADX voting stack. A tool must be removed or replaced if it duplicates another input without measurable out-of-sample benefit.

## Candidate arbitration

- Evaluate setup families independently; one failed family must not suppress a valid candidate from another family.
- Reject candidates that conflict with an established higher-timeframe direction.
- Reject malformed levels, invalid target ordering, non-positive risk, stale candles, and excessive stop distance.
- Rank only candidates that pass all structural gates. Prefer the fresher 15m execution when quality is otherwise equal; a 30m setup is valid only when its separate 15m execution trigger is still valid.
- Recheck current TheTrueTrade bid/ask and two-sided order book immediately before publication. Recalculate entry, stop distance, net reward/risk, spread and estimated slippage from executable prices. If price has moved beyond the allowed entry boundary, discard the candidate; never publish a stale candle-close entry.

## Risk and exit rules

- No fixed percentage-only take-profit ladder. Use structural liquidity levels and volatility-aware invalidation.
- Require positive net reward/risk after estimated fees and slippage. A raw chart RR is not sufficient.
- TP1 must be far enough to cover estimated friction and still leave a positive expected reward. The minimum net-RR threshold is a parameter to validate, not an arbitrary promise.
- Stop placement must correspond to a clear invalidation point. Do not widen a stop after entry to avoid recording a loss.
- Define partial exits, break-even movement and time-exit rules in the simulator before live release. Report their outcomes separately so a time exit is never silently counted as TP or SL.
- No leverage recommendation or automatic order execution.

## Validation gates (required before live release)

1. **Data integrity:** contiguous candles, closed-bar timestamps, duplicate/gap checks, no look-ahead, and verified exchange symbol mapping.
2. **Chronological backtest:** next executable bar / live-quote proxy, fees, spread and slippage included; same-bar stop/target ambiguity resolved conservatively.
3. **Walk-forward:** at least three chronological out-of-sample folds; parameters frozen before each test fold.
4. **Robustness:** results by symbol, asset group, timeframe, trend/range/transition regime, long/short, and volatility bucket.
5. **Statistical evidence:** trade count, net expectancy in R, profit factor, drawdown, win rate, confidence interval, and sensitivity to higher costs. A high win rate alone is not a pass.
6. **Prospective paper phase:** record every eligible candidate, rejected candidate, executable quote, and eventual outcome. Compare live paper results with backtest expectations.
7. **Stop audit:** classify no-follow-through, favorable-then-reversal, structural invalidation, spread/slippage and data/entry errors. Fix root causes rather than simply widening stops.
8. **Release review:** source approval and independent runtime approval remain false until the evidence is reviewed. Passing unit tests or a successful scan benchmark alone is not strategy validation.

## Reporting

Every candidate and every published signal must record:
- engine and setup name, symbol, direction, timeframe and regime;
- signal candle timestamp and executable quote timestamp;
- entry, invalidation stop, TP1/TP2/TP3 and gross/net R;
- spread, estimated slippage and fee assumptions;
- reasons for acceptance or rejection;
- final outcome, maximum favorable/adverse excursion, and stop/time-exit reason.

Summary format: total closed trades, TP/SL/time-exit counts, net expectancy, profit factor, drawdown, and breakdown by setup family. Paper and live records must never be mixed.

## Release state

This specification is not a live-release approval. The existing fail-closed source and runtime gates must remain in place until the strategy has passed the full validation sequence above.
