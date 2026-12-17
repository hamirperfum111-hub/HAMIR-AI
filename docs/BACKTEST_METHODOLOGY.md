# HSLTC Historical Backtest Methodology

Status: research implementation; not a validated trading system.

## Execution

- Decision is made only after a 15m candle closes.
- 30m and 1h context includes only bars whose close timestamp is at or before that decision time.
- Entry is the next 15m candle open, with adverse entry slippage.
- Each target is tested as an independent full-exit scenario. This avoids silently assuming an unapproved partial TP allocation.
- Stop is evaluated before target when both appear inside the same OHLC candle because intrabar ordering is unavailable.
- Exit slippage is adverse; fees are charged on entry and exit.
- At most one open position per symbol; a new signal is not evaluated during the holding window.
- Maximum holding period is four 15m bars (one hour).

## Current setup logic (revised 2026-12-17)

- The 1h EMA50/EMA200 regime and 30m EMA20/EMA50 alignment must agree.
- The 15m structure is assessed using confirmed pivots only; opposing HH/HL
  versus LH/LL structure blocks the setup.
- A 15m entry requires a fresh five-bar breakout or EMA20 pullback/reclaim.
- A close beyond the relevant Bollinger envelope is rejected as a chase entry.
- Existing EMA20, rolling 24h VWAP, MACD, RSI, ADX and relative-volume checks
  remain part of the confluence score.
- A nearby confirmed swing can define stop invalidation with an ATR buffer;
  otherwise an ATR stop is used.
- The setup is rejected if the nearest opposing swing leaves insufficient
  room for TP1, or if TP1 reward/risk is below the minimum gate.
- No live order-book, funding or open-interest score is included in this
  historical strategy version. These data are not yet aligned historically
  to each decision timestamp.

The detailed comparison with the older Claude reference and the reasons for
not copying its unvalidated live-snapshot rules are in
`docs/STRATEGY_REVIEW.md`.

## Initial assumptions (must be replaced with actual account fee schedule)

- Fee: 6 basis points per side.
- Slippage: 3 basis points per side.
- TP1: 0.6% unleveraged price move.
- TP2: 0.9% unleveraged price move.
- TP3: 1.0% unleveraged price move.
- Stop: 1.2 × 15m ATR, with a 0.25% minimum distance.
- Funding is excluded until funding timestamps, units, and settlement timing are verified. Results are therefore not fully net of carrying costs.
- No leverage is applied to returns.

## Data

The workflow requests 1,200 15m, 600 30m, and 300 1h bars for the top five contracts by quote volume. Requests are split into 400-bar windows. Every history is deduplicated, sorted, filtered to closed bars, and rejected if timestamps are misaligned or contain gaps.

## Reported metrics

Each target scenario reports hit count, stop count, timeout count, win rate, net expectancy per trade, profit factor, and compounded-equity peak-to-trough max drawdown. A zero-trade sample is reported as not estimable, not as 0% win rate.

## Interpretation limits

- A historical backtest is not proof of future accuracy.
- OHLC bars cannot reveal intrabar path; stop-first collision handling is intentionally conservative.
- Fixed fees/slippage may not match the user's tier, spread, order type, or market conditions.
- Funding is excluded.
- No partial exits or leverage are modeled.
- The initial score is confluence points, not probability of success.
- A credible evaluation needs adequate trade count, out-of-sample and walk-forward splits, regime/symbol breakdown, paper-forward validation, and review of every false positive/false negative before signal publication.


## 30-day baseline run (2026-12-17, corrected report)

The latest successful run (GitHub Actions run 50004501833, commit
127720b703dd08e33da72f4cea129de0eee2cfa9) completed on five symbols
(BTCUSDT, BTWUSDT, ETHUSDT, HYPEUSDT, ZECUSDT), with no history-fetch
errors. It loaded 2,879 15m, 1,439 30m, and 719 1h closed candles per
symbol and generated 758 candidate trades. The timestamp-based chronological
split contains 530 in-sample and 228 out-of-sample trades.

| Scenario | All-sample win rate | Net expectancy / trade | Profit factor | Compounded max drawdown |
|---|---:|---:|---:|---:|
| TP1 | 49.21% | -0.2034% | 0.531 | 79.293% |
| TP2 | 36.15% | -0.2140% | 0.581 | 81.091% |
| TP3 | 33.77% | -0.2054% | 0.608 | 79.867% |

Out-of-sample TP1 expectancy was -0.1769% per trade, win rate 43.42%,
profit factor 0.541, and compounded max drawdown 33.985%. TP2 and TP3
out-of-sample expectancy were also negative (-0.1736% and -0.1761%).
All three target scenarios fail the profitability gate. Drawdown is an
illustrative sequential compounded simulation of these non-overlapping
per-symbol candidates, not an account-level portfolio simulation.

The earlier 757-trade/529 in-sample report is superseded. The split now uses
unique signal timestamps so simultaneous signals across symbols cannot be
separated between training and validation. This is a more defensible
chronological boundary, but the sample remains small and is not proof of
future performance.

## Activation gate

Signal publication remains disabled. Do not enable it until:
1. a fresh run with compounded drawdown calculation is reviewed;
2. a larger multi-regime sample and walk-forward validation show positive
   out-of-sample expectancy after realistic costs;
3. funding costs and actual account fee tier are included;
4. the exchange's OHLCV and order-book units and timestamp semantics are
   verified;
5. a forward paper-trading period independently confirms the backtest.
