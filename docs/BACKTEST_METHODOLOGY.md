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

The workflow requests 5,760 15m, 2,880 30m, and 1,440 1h bars (approximately 60 days) for the top five contracts by quote volume. Requests are split into 400-bar windows. Every history is deduplicated, sorted, filtered to closed bars, and rejected if timestamps are misaligned or contain gaps.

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


## Revised setup run (2026-12-17, 30-day diagnostic)

After adding confirmed market structure, breakout/pullback-reclaim entry
triggers, swing-aware stop placement, Bollinger anti-chase filtering, and
nearest opposing swing clearance, the first diagnostic run completed on five
symbols with no history-fetch errors. It produced only 21 trades.

| Scenario | Win rate | Net expectancy / trade | Profit factor |
|---|---:|---:|---:|
| TP1 | 9.52% | -0.4038% | 0.096 |
| TP2 | 4.76% | -0.3924% | 0.122 |
| TP3 | 4.76% | -0.3876% | 0.133 |

The latest 30% timestamp-based out-of-sample segment contained six trades;
all six stopped out. TP1 out-of-sample expectancy was -0.5418% per trade.
This is a very small sample and does not justify tuning against these same
30 days. It does show that the revised filters have not established an edge.
The revised strategy remains NOT APPROVED for live signal publication.

The next validation run extends history to approximately 60 days and reports
performance by setup type (BREAKOUT, EMA20_RECLAIM, EMA20_PULLBACK_HOLD) so
that setups can be assessed separately rather than hidden in an aggregate.
Do not select a winning setup from this sample alone; require adequate
out-of-sample trades and walk-forward confirmation.

## Activation gate

Signal publication remains disabled. Do not enable it until:
1. a fresh run with compounded drawdown calculation is reviewed;
2. a larger multi-regime sample and walk-forward validation show positive
   out-of-sample expectancy after realistic costs;
3. funding costs and actual account fee tier are included;
4. the exchange's OHLCV and order-book units and timestamp semantics are
   verified;
5. a forward paper-trading period independently confirms the backtest.
