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

Each target scenario reports hit count, stop count, timeout count, win rate, net expectancy per trade, profit factor, and simple cumulative-return max drawdown. A zero-trade sample is reported as not estimable, not as 0% win rate.

## Interpretation limits

- A historical backtest is not proof of future accuracy.
- OHLC bars cannot reveal intrabar path; stop-first collision handling is intentionally conservative.
- Fixed fees/slippage may not match the user's tier, spread, order type, or market conditions.
- Funding is excluded.
- No partial exits or leverage are modeled.
- The initial score is confluence points, not probability of success.
- A credible evaluation needs adequate trade count, out-of-sample and walk-forward splits, regime/symbol breakdown, paper-forward validation, and review of every false positive/false negative before signal publication.
