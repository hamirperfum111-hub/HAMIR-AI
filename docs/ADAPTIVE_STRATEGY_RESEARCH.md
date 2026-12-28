# Adaptive multi-engine strategy research plan

**Status: research specification only. No strategy in this document is approved for live publication.**

## Objective

Increase the number of *valid opportunities found* without relaxing execution, risk, or data-quality controls. The scanner should select among independent setup engines based on the current market regime, rather than requiring every market to satisfy one liquidity-sweep/FVG pattern.

The exchange remains read-only. No order placement or live channel approval is changed by this proposal.

## What the current verified evidence says

The evidence snapshot below supersedes the older 10-symbol artifact summarized in the original proposal. All results are from 2026-12-21 and remain insufficient for live promotion.

### Latest completed historical artifact: run 50820182832

This 90-day run covered **11 eligible symbols**, not the intended 60-symbol universe. Its assumptions included 6 bps fee and 3 bps slippage per side, next-bar-open entries, 15m decision candle close, 4-bar maximum hold, funding excluded, and stop-first same-bar handling. It did not model portfolio concurrency or margin.

- Production Sweep + Displacement + FVG: **2 trades**, 0 TP1, 0 SL, 2 TIME; net expectancy **-0.0718%**, PF **0.708**.
- 15m Structure Pullback research: **196 trades**, 11 TP1, 47 SL, 138 TIME; net expectancy **-0.2976%**, PF **0.472**.
- 5m Impulse research: **39 trades**, 8 TP1, 22 SL, 9 TIME; net expectancy **-0.2386%**, PF **0.616**.

The production sample of two trades is not enough to estimate an edge. The two research engines were negative on the full sample and must not be promoted.

### Latest live scan: run 50828826154

TheTrueTrade returned 71 futures contracts; 60 order books were usable, 57 symbols passed spread eligibility and were evaluated. There were zero order-book errors, stale candles, quote-refresh failures or final-entry rejections. **Zero strategy candidates** were found. Common rejection causes were sweep without qualifying displacement, displacement without a valid FVG, and FVG without a current midpoint rejection. This is a live scan funnel, not a historical performance result.

### Expanded-universe run status

The full-universe backtest workflow is now configured to select up to the top 60 eligible contracts. Run **50826309075** is processing the historical-backtest step; later run **50829623841** is queued behind the repository's serialized backtest concurrency group. Neither has produced a report artifact yet.

These figures are specific runs, not a promise of future performance. The 11-symbol backtest excludes funding and portfolio concurrency and uses a sequential-trade drawdown proxy. Do not compare it as if it were a full portfolio simulation.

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
| B. Trend pullback continuation | Established trend, orderly pullback, continuation structure | Find entries without requiring a liquidity sweep | No separate validated engine yet; keep distinct from BOS/retest |
| C. Structure breakout + retest | Compression/range break, controlled retest and directional micro-structure reclaim | Capture genuine range expansion without FVG dependency | Implemented research-only; 196 trades in the latest completed 11-symbol run, net expectancy -0.2976%, PF 0.472; not promotable |
| D. Range-edge rejection / mean reversion | Confirmed low-efficiency range, bounded edge sweep and reclaim | Capture failed auction at range extremes | Implemented as isolated research detector and next-bar simulator in PR #45; expanded-universe result pending; research-only |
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

### Independent SP2L and multi-engine candidate evaluation (research branch)

A separate `evaluate_sp2l_research` detector has been added. It recognizes a directional impulse, a bounded first pullback, and a second-leg close beyond the pullback candle. It deliberately does not require EMA direction, liquidity sweep, or FVG. ATR is used only for volatility-scaled impulse qualification and stop padding; it is not a directional vote.

The first implementation is intentionally conservative and uses explicit structural conditions:
- impulse body >= 1.2 ATR and >= 62% of the candle range;
- impulse close in the outer 25% of its range;
- pullback retracement between 15% and 65% of the impulse body without breaking the impulse origin;
- second-leg candle closes beyond the pullback extreme, in the impulse direction, without chasing more than 1 ATR beyond the impulse close;
- stop beyond the pullback swing, risk < 1.5% of entry, and Magic Cat target bands with >= 1.2R TP1.

A new `evaluate_adaptive_candidates_research` evaluates sweep/reclaim, momentum breakout and SP2L independently on both 15m and 30m. It does not stop after the first candidate and one engine's rejection cannot veto another. It returns all same-direction candidates for subsequent executable quote, friction, freshness and net-RR comparison. If independent engines disagree on direction while higher-timeframe context does not resolve the conflict, it returns no candidate and records `ADAPTIVE_ENGINE_DIRECTION_CONFLICT`.

**Safety status:** both additions are research-only. The live publisher still uses its existing approved path; no research engine is automatically promoted or published. The negative historical trend-pullback and range-edge families remain quarantined. SP2L must pass causal unit tests, broad TheTrueTrade walk-forward tests, per-asset/per-regime checks, cost/funding/slippage modelling, and forward paper tracking before any promotion.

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


## 2026-12-28 execution-gate audit

The latest scheduled live scan (run 52247261123) completed successfully against 60 symbols with complete history and no candle, order-book, quote-refresh, or data errors. It found 22 adaptive research candidates and recorded 3 in the isolated paper ledger, while the production HSLTC path produced zero candidates. The dominant baseline rejections were:
- 30m sweep without qualifying displacement: 37
- 15m sweep without qualifying displacement: 29
- 15m no liquidity sweep in lookback: 20
- 30m no liquidity sweep in lookback: 8

This confirms the immediate bottleneck is setup-family coverage, not an exchange data outage. The baseline requires the full sweep -> displacement -> FVG -> midpoint retest -> BOS chain. The independent structure-break/retest family found candidates where the baseline found none, but it is still under prospective validation.

A second avoidable rejection was found in the crypto target path: the production evaluator forced all three structural targets into narrow fixed price-distance bands (0.4-0.7%, 0.6-0.8%, 0.8-1.5%) and the live validator repeated the same veto after the executable quote refresh. This could reject a structurally valid setup or move target levels away from actual liquidity. The new implementation preserves the three structure-derived targets and applies direction/order plus net-RR checks instead. This does not lower stop, data-quality, freshness, or execution-cost protections.

The target-distance correction is covered by unit tests. It does not promote research-only engines or open the source-controlled live release gate. The production publisher remains intentionally locked until an engine-specific, cost-aware validation report is reviewed.


## Chronological multi-engine validation

The historical backtest now evaluates the same independent candidate families as the adaptive shadow router (Sweep-Reclaim, Momentum Breakout, SP2L, and Structure Break-Retest). At each 15m decision point it uses only fully closed 15m/30m/1h candles, rejects unresolved direction conflicts, selects the highest-score remaining candidate (preferring 15m on exact ties), and simulates next-bar entry with adverse slippage, fees, the executable-entry drift check, net-RR floor, and stop-first same-bar handling. Results are reported separately by setup type and chronological segment. This remains research-only; no candidate family is promoted merely because it increases trade count.
