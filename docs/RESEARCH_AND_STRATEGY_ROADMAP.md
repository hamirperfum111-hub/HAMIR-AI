# Research and Strategy Evolution — Hamir Sniper

Updated: 2026-12-19

## Research conclusion

There is no universally reliable indicator or setup. Published FX research finds that technical-rule profitability varies by sample, period, and transaction costs. Intraday rules have also failed to show excess returns after realistic costs in some studies. Trend-following evidence in futures is more supportive at longer horizons, but it does not prove a 15m/30m crypto-futures edge. Therefore every candidate is a hypothesis until tested on unseen data and then forward paper-traded.

Research references:
- Zarrabi, Snaith & Coakley (2017), *FX technical trading rules can be profitable sometimes!* https://doi.org/10.1016/j.irfa.2016.12.010
- Hsu, Taylor & Wang (2016), *Technical trading: Is it still beating the foreign exchange market?* https://doi.org/10.1016/j.jinteco.2016.03.012
- *Intraday technical trading in the foreign exchange market* (2003), https://doi.org/10.1016/S0261-5606(02)00101-8
- Szakmary, Shen & Sharma (2010), trend-following in commodity futures, https://doi.org/10.1016/j.jbankfin.2009.08.004
- Bailey et al., *The Probability of Backtest Overfitting*, https://doi.org/10.21314/jcf.2016.322
- CME Group, support/resistance: https://www.cmegroup.com/education/courses/technical-analysis/support-and-resistance
- CME Group, order types and execution: https://www.cmegroup.com/education/courses/things-to-know-before-trading-cme-futures/futures-order-types
- BIS, FX execution landscape (2025 survey): https://www.bis.org/publications/qr-202512/fx-trade-execution-landscape-through-prism-2025-bis-triennial-survey

## Candidate methods compared with current engine

| Method | Potential role | Decision |
|---|---|---|
| Swing structure (HH/HL, LH/LL), prior highs/lows | Regime and nearby invalidation/target zones | Add as a distinct price-structure input; do not duplicate EMA trend votes |
| Breakout + retest | Continuation entry when a range genuinely breaks | Research candidate; test separately from sweep reversal |
| Liquidity sweep + displacement + FVG retest | Reversal/failed-auction entry | Keep as current research candidate, not validated |
| EMA 50/200 | Simple broad trend regime | Retain one regime filter; do not stack more moving averages |
| ATR | Volatility-normalized stop distance and risk comparison | Retain for sizing/normalization, not directional voting |
| Relative volume | Participation confirmation for breakouts | Use only in a dedicated breakout branch; avoid applying as generic veto |
| RSI/MACD/Stochastic/ADX | Momentum/strength descriptions | Do not stack them as votes; test incremental value against a price-only baseline |
| VWAP / anchored VWAP | Intraday fair-value context | Candidate for ablation test only if reliable volume and session definition exist |
| Order book spread/depth | Executability and market-quality control | Mandatory execution-quality check, not a directional signal |
| Funding/open interest | Crowding and positioning context | Optional contextual feature only after source quality and history are verified |

## Timeframe policy to implement

- 1h (and optionally 4h) describes the broader regime and major structure.
- 30m is an allowed setup/structure timeframe.
- 15m is an allowed setup/trigger timeframe.
- Do not require all timeframes to agree mechanically. Record each timeframe's independent state; use higher timeframe as context, not as a second copy of the same indicator.
- A signal must identify its actual setup timeframe. The paper ledger must monitor it using that same interval and its own holding horizon.
- Never use an unfinished candle to confirm a setup.

## Executable-entry contract

A candidate based on a closed candle is only a hypothesis, not an executable quote.

At signal publication time:
1. Fetch a fresh two-sided order book after analysis (not only before downloading candles).
2. LONG entry reference = current ask; SHORT entry reference = current bid.
3. Recalculate stop distance, all target distances, and net R:R from that exact quote. Do not merely translate all levels and assume the economics stayed valid.
4. Reject if quote is missing/stale, spread exceeds the configured market-specific limit, the entry has moved beyond the setup's invalidation/maximum chase distance, or net reward after fees/slippage is inadequate.
5. Include quote timestamp, spread, expected slippage assumption, setup timeframe, and signal candle timestamp in the signal record.
6. If the quote changes before a user can act, the signal must expire or be revalidated; never present a stale entry as currently valid.

Market orders prioritize execution but can suffer price impact; limit orders control worst acceptable price but may not fill. The bot is signal-only and must not imply a fill occurred.

## Asset selection

Rank eligible contracts by market quality and opportunity, not by a directional indicator score alone:
- adequate traded volume and two-sided depth;
- spread and estimated execution cost;
- volatility suitable for the intended holding period;
- clean structure and room to the next opposing swing level;
- setup quality and net reward/risk after costs.

Avoid forcing a trade merely because an asset ranks first. If none pass, return NO SIGNAL.

## Validation and release gates

- Keep a simple price-action baseline.
- Test each proposed feature with ablation: baseline vs baseline + one feature.
- Use chronological train/validation/test splits and rolling walk-forward; keep a final untouched holdout.
- Account for fees, spread, slippage, funding where applicable, gaps, and conservative same-bar ordering.
- Report expectancy, profit factor, drawdown, trade count, exposure, win/loss/time exits, and results by symbol, direction, setup, timeframe, and volatility regime.
- Track every tested parameter/configuration to reduce selection bias and backtest overfitting.
- Require adequate sample size and positive robust OOS results before forward paper testing; require sustained forward paper evidence before enabling channel publication.
- No single win-rate threshold is sufficient; expectancy and drawdown after realistic costs matter.

## Current implementation gap (verified from source)

- `evaluate_hsltc` currently discards its `candles_30m` argument and only evaluates 15m setup candles with 1h EMA bias.
- Telegram scanner currently fetches 15m and 1h only; it does not fetch 30m.
- Latest code refreshes the two-sided order book after candle analysis, rejects excessive final spread and stale/chased entries, preserves structural stop/target levels rather than translating them with price, and rejects candidates whose estimated TP1 net R multiple falls below 1.2 after assumed round-trip fees/slippage. This change is committed but its latest CI run is still pending; the estimate is not a guarantee of actual fills.
- Paper ledger currently identifies trades by symbol/side/signal timestamp and processes 15m candles with a four-bar timeout. It needs a timeframe field and timeframe-aware monitoring before 30m signals can safely enter the same ledger.
- The current historical evidence is insufficient and OOS expectancy has been negative. Strategy approval and channel publishing must remain locked.

## Implementation order

1. Correct executable-entry validation: refresh order book immediately before signal construction; recompute net R:R and expiry conditions.
2. Add 30m setup evaluation as a separate candidate path; store setup timeframe and use matching candles in paper monitoring.
3. Add structure-based regime/levels as a non-overlapping alternative to EMA regime; compare both by ablation rather than combining blindly.
4. Add a separate breakout-retest hypothesis; keep it isolated from sweep/FVG results.
5. Test per-asset/per-regime configuration only when sample size supports it; otherwise use shared defaults with group-level diagnostics.
6. Run chronological OOS and forward paper tests; keep publication locked.

This document is a research and engineering plan, not evidence that the proposed methods are profitable.


## Expanded asset-adaptive research

The deeper evidence review, selected three-hypothesis regime router, gold-specific session/instrument treatment, asset-group research profiles, executable-entry contract, and validation gates are documented in [ASSET_ADAPTIVE_STRATEGY_RESEARCH.md](ASSET_ADAPTIVE_STRATEGY_RESEARCH.md). This is a research specification, not an activated or validated strategy. In particular, verify the connected venue's actual gold contract before enabling any XAU profile.


## Gold and macro-news engine

The user's exchange screenshots confirm both XAUUSDT Perp and PAXGUSDT Perp are visible on TheTrueTrade. They are separate instruments and must be researched/backtested independently. See [GOLD_NEWS_INTELLIGENCE_ENGINE.md](GOLD_NEWS_INTELLIGENCE_ENGINE.md) for screenshot observations, Tehran/London/New York timezone handling, official macro-calendar sources, event-risk state machine, news-analysis boundaries, separate gold profiles, execution contract and validation plan. This is a specification; no gold/news engine is active yet.
