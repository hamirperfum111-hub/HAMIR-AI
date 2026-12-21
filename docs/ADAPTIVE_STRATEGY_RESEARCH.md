# Adaptive multi-engine strategy research plan

**Status: research specification only. No strategy in this document is approved for live publication.**

## Objective

Increase the number of *valid opportunities found* without relaxing execution, risk, or data-quality controls. The scanner should select among independent setup engines based on the current market regime, rather than requiring every market to satisfy one liquidity-sweep/FVG pattern.

The exchange remains read-only. No order placement or live channel approval is changed by this proposal.

## What the current verified evidence says

The latest available historical artifact in GitHub Actions run 50774434346 was generated 2026-12-21 and covers approximately 90 days for a 10-symbol universe. It reports:

- Production HSLTC: 4 trades; 0 TP1 hits; 4 time exits; net expectancy -0.0338% per trade; profit factor 0.841.
- Chronological holdout: 2 trades; 0 TP1 hits; 2 time exits; net expectancy -0.0615%; profit factor 0.75. This sample is far too small for a performance conclusion, but it does not pass the release gate.
- 5m impulse research: 45 trades; full-sample TP1 expectancy -0.3232%; PF 0.535. Its 14-trade holdout is +0.1376% and PF 1.294, but the holdout is too small and the full sample is negative; research only.
- 15m structure-pullback research: 205 trades; expectancy -0.2300%; PF 0.572. The 61-trade holdout is -0.0942%; PF 0.792. Do not route it into production.
- Current production setup has 73,120 historical decision evaluations. The most common rejection families are absence of a 15m/30m liquidity sweep, sweep without qualifying displacement, and FVG retest/confirmation failures. Rejection reason counts can overlap across execution timeframes and must not be summed as unique missed trades.

These numbers are a specific artifact/run, not a promise of future performance. The artifact's drawdown is a sequential-trade proxy, not a portfolio-level drawdown. It excludes funding and cannot infer intrabar price path from OHLC.

## Why the scanner often says NO SIGNAL

The production candidate currently depends on a conjunction:

1. directional EMA50/EMA200 regime,
2. a 20-bar liquidity sweep and reclaim,
3. at least 0.8 ATR displacement,
4. a valid three-candle FVG,
5. a later midpoint retest/rejection,
6. post-sweep structure break,
7. valid entry, stop, target ordering, and net reward/risk.

This is a narrow pattern, not a universal market model. The absence of a sweep alone rejects many market states even when a different setup type could be appropriate. The correct fix is independent setup engines and regime routing, not lowering all thresholds or inventing a signal.

## Candidate engines to compare

| Engine | Eligible regime | Distinct job | Initial status |
|---|---|---|---|
| A. Sweep + displacement + FVG retest | Trend continuation / reversal after confirmed structure shift | Capture liquidity grab followed by displacement and a retest | Existing baseline; research only |
| B. Trend pullback continuation | Established trend, orderly pullback, continuation structure | Find entries without requiring a liquidity sweep | Existing research branch; rejected by current historical evidence |
| C. Breakout + retest continuation | Compression followed by close outside a well-defined range, then retest/hold | Capture genuine range expansion without FVG dependency | New isolated experiment; not yet tested |
| D. Range-edge rejection / mean reversion | Confirmed range, low directional efficiency, rejection at range edge | Capture failed auction at range extremes | Research only; must overcome fees/spread |
| E. 1h cost-aware trend/momentum | Persistent directional regime with forecast edge materially above round-trip friction | Reduce weak trades and turnover; not a high-frequency signal generator | Research only; test simple interpretable baselines before ML |
| F. 5m impulse | Only after higher-timeframe regime and only for execution timing | Improve entry timing, not determine the main direction | Existing research only; not approved |

No engine may be activated merely because it increases signal count.

## Research evidence and implications

1. **Cost-aware decisions matter more than raw direction accuracy.** The 2026 walk-forward BTC forecasting study reports that naive ML direction rules lose after transaction costs; a cost-aware execution threshold reduces turnover and improves selected configurations. It also reports that gains vary by regime and does not establish a universally dominant model. Test a simple expected-edge-versus-cost hurdle before adding complex ML. https://arxiv.org/abs/2606.00060
2. **Do not assume 15m mean reversion is tradable.** A 2026 cross-market study finds a measurable 15m reversal effect, but its estimated gross edge peaks around 1.3 bps versus a 5 bps cheapest round-trip cost band; statistical predictability does not imply executable profitability. Do not add a naive fade-last-candle engine. https://arxiv.org/abs/2608.21888
3. **Complex ML is not automatically better.** A December 2026 Bitcoin direction study reports small and fragile 24h directional skill; funding, ETH and open-interest additions did not significantly improve its tested forecasts, while shorter 1h/4h horizons were more predictable in that dataset. Start with simple causal baselines and only retain features that improve net OOS results. https://arxiv.org/abs/2612.18797
4. **Trend results are highly sensitive to timing and implementation.** A 2026 audit of a cryptocurrency trend factor found that comprehensive corrections to timing, indicators, coverage and accounting materially reduced the claimed performance. Every engine needs point-in-time data checks and an untouched final holdout. https://arxiv.org/abs/2611.01951
5. **Use nested walk-forward validation and one-time final holdout.** The double out-of-sample study emphasizes that repeated optimization against a nominal holdout creates data-mining risk. https://arxiv.org/abs/2602.10785

These are research inputs, not evidence that any cited method will work on TheTrueTrade or on this bot's symbols.

## Proposed adaptive decision architecture

### 1. Data-quality gate (common to all engines)

- Require complete, time-aligned, fully closed candles and reject stale decision bars.
- Verify symbol contract, quote currency, tick/lot sizes and market status.
- Refresh executable bid/ask and order book immediately before paper entry.
- Estimate spread, slippage, fees and funding over expected holding time.
- Reject any entry that moved beyond a predeclared fraction of initial risk.
- No exchange order execution.

### 2. Regime classifier (descriptive, not a vote)

Classify each symbol independently as:
- directional trend,
- range / low directional efficiency,
- volatility expansion,
- volatility contraction,
- transition / uncertain.

Use distinct evidence for each role: confirmed swing structure for market structure; EMA slope/relative position for trend context; ATR percentile for volatility state; range efficiency/overlap for range state. Do not combine several correlated oscillators into a majority vote. If regime confidence is ambiguous, keep NO SIGNAL.

### 3. Engine routing

- Trend regime: compare A, B and C independently.
- Range regime: test D only after range boundaries and invalidation are explicit.
- Volatility expansion: test C and E; do not chase an extended candle.
- Transition / uncertain: no directional engine unless a confirmed structure break resolves the transition.
- 5m may refine timing only after a higher-timeframe engine has independently formed a candidate.

Each engine emits a candidate with its own setup type, direction, reference entry, stop, structural targets, invalidation, timestamp, and diagnostics. A failed engine must not veto a valid candidate from a different engine.

### 4. Candidate ranking

Rank only candidates that independently pass their own hard validity gates. Rank on:
- net reward/risk after fees, spread and estimated slippage,
- available distance to next opposing liquidity/structure,
- setup freshness and entry drift,
- regime/setup compatibility,
- historical OOS performance for that engine and asset group,
- liquidity and execution quality.

Do not use an arbitrary high score to hide missing evidence. If two candidates conflict, select neither unless a pre-tested conflict policy resolves it.

## Experiment protocol

For every engine, run the same frozen universe, date range, data-quality rules, fee/slippage/funding model, entry timing and stop-first collision convention.

1. Unit tests for causal timing, no look-ahead, gap handling, and long/short symmetry.
2. In-sample development only for rule design.
3. Rolling walk-forward with purging/embargo where labels overlap.
4. One untouched chronological final holdout, evaluated once.
5. Per-symbol and per-regime reporting; do not let one coin dominate.
6. Sensitivity tests around parameters; reject razor-thin parameter optima.
7. Forward paper tracking with durable state and actual live bid/ask checks.

Report for each engine: candidates, trades, TP1/2/3, SL, TIME, net expectancy, PF, max portfolio drawdown, average MAE/MFE, cost contribution, turnover, long/short split, symbol split, and regime split. Keep separate results for independent TP exit scenarios; do not call a TIME exit a TP.

## No-signal observability and resolution

Every scan should produce counts at each stage, not only a final NO SIGNAL:

- eligible symbols / data-quality rejects,
- valid trend/range/transition regimes,
- each engine evaluated,
- engine-specific setup found / rejected reason,
- candidates failing net-cost or RR gate,
- candidates failing live quote freshness/drift,
- final ranked candidate count.

Add a bounded diagnostic classification:
- NO_MARKET_DATA / STALE_DATA / WIDE_SPREAD,
- NO_CLEAR_REGIME,
- ENGINE_NO_PATTERN,
- PATTERN_INVALIDATED,
- ENTRY_ALREADY_MISSED,
- NET_EDGE_BELOW_COST,
- INSUFFICIENT_NET_RR,
- ENGINE_CONFLICT,
- VALID_CANDIDATE.

This makes it possible to distinguish a strategy that sees no pattern from a scanner that cannot access data or whose execution filters reject otherwise valid entries. Never turn diagnostic counts into synthetic trades.

## Promotion gate

An engine may move from research to paper-forward only when:
- final holdout expectancy is positive after realistic costs,
- PF is above 1 with a sufficiently large, predeclared sample,
- results are not concentrated in one coin or one regime,
- rolling folds are stable and parameter sensitivity is acceptable,
- drawdown and adverse excursion remain within predeclared risk limits,
- no critical look-ahead, data or execution issue remains.

Live Telegram publication remains blocked until independent walk-forward and forward-paper evidence passes the repository's existing release gate. No secret, approval flag, or order-execution permission is changed by this research plan.
