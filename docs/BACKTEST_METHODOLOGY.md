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


## 30-day baseline run (2026-12-17)

The scheduled/manual GitHub Actions run completed successfully on five symbols
(BTCUSDT, BTWUSDT, ETHUSDT, HYPEUSDT, ZECUSDT), with no symbol history-fetch
errors. It loaded approximately 30 days of 15m/30m/1h candles and generated
757 candidate trades. The chronological split contained 529 in-sample and
228 out-of-sample trades.

| Scenario | All-sample win rate | Net expectancy / trade | Profit factor |
|---|---:|---:|---:|
| TP1 | 49.27% | -0.2038% | 0.531 |
| TP2 | 36.20% | -0.2145% | 0.580 |
| TP3 | 33.82% | -0.2059% | 0.607 |

Out-of-sample TP1 expectancy was -0.1831% per trade, win rate 43.42%, and
profit factor 0.532. All three target scenarios had negative expectancy
and profit factor below 1. The baseline therefore FAILS the profitability
gate. These results must not be used to advertise a win rate or activate
Telegram signal publishing.

The first run's drawdown field used an additive-return approximation. The
implementation was corrected to calculate peak-to-trough drawdown on a
compounded equity curve; subsequent reports should be used for drawdown
comparisons. Expectancy and profit-factor figures above are unaffected.

## Activation gate

Signal publication remains disabled. Do not enable it until:
1. a fresh run with compounded drawdown calculation is reviewed;
2. a larger multi-regime sample and walk-forward validation show positive
   out-of-sample expectancy after realistic costs;
3. funding costs and actual account fee tier are included;
4. the exchange's OHLCV and order-book units and timestamp semantics are
   verified;
5. a forward paper-trading period independently confirms the backtest.
