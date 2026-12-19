# Hamir Sniper — validation and automatic stop-audit report

**Report generated:** 2026-12-18 13:47:45 UTC  
**Source workflow:** [HAMIR HSLTC historical backtest](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50308210149)  
**Source commit:** `7662bb0e10ccf6d53c88fe4f1f890fb285889d10`  
**Universe:** 10 symbols; 22 signals; no data errors reported.

## Method and assumptions

- Signal decision at the close of a 15-minute candle; only fully closed 1-hour context candles are visible.
- Entry at the next 15-minute open with adverse entry slippage.
- Fee: 6 bps per side; slippage: 3 bps per side.
- Maximum holding period: 4 x 15-minute bars (about one hour).
- Stop is prioritized when stop and target are both touched in one OHLC bar.
- TP1, TP2 and TP3 are independent full-exit scenarios, not a partial-exit portfolio.
- Returns are unleveraged net price-return approximations. Funding is excluded.
- OHLC data cannot establish the exact intrabar path.

## Aggregate results

| Scenario | TP hits | Stop losses | Time exits | Net expectancy / trade | Profit factor | Max drawdown |
|---|---:|---:|---:|---:|---:|---:|
| TP1 | 2 | 2 | 18 | +0.0616% | 1.240 | 2.841% |
| TP2 | 1 | 2 | 19 | +0.0770% | 1.300 | 2.841% |
| TP3 | 0 | 2 | 20 | +0.0746% | 1.291 | 2.841% |

The aggregate in-sample result is not sufficient to approve the strategy. The chronological holdout is the decisive caution:

| Split | Signals | TP1 hits | Stops | Time exits | TP1 expectancy | Profit factor |
|---|---:|---:|---:|---:|---:|---:|
| In-sample (first 70%) | 15 | 1 | 2 | 12 | +0.1146% | 1.440 |
| Out-of-sample (latest 30%) | 7 | 1 | 0 | 6 | -0.0521% | 0.790 |

The OOS sample is small, but its negative expectancy and sub-1 profit factor mean the strategy has **not** passed the release gate. Zero OOS stops does not mean the strategy is profitable: six of seven OOS trades timed out, and time exits can lose money.

## Automatic stop audit

The audit processed both stop-loss cases:

### ETHUSDT SHORT — immediate adverse invalidation

- Stop distance: 0.204549%.
- Exit after 1 bar.
- MAE before exit: 0.50625%; MFE: 0.04389%.
- MFE/R: 0.2146; MAE/R: 2.475.
- No gap stop and no same-bar target collision.
- Provisional next checks: entry timing, FVG midpoint retest rejection, trigger-candle range and stop buffer.
- Review flags: tight stop (<=0.25%) and adverse excursion above 1R.

### DOGEUSDT SHORT — favorable move then reversal

- Stop distance: 0.616562%.
- Exit after 4 bars.
- MAE before exit: 1.09401%; MFE: 0.53654%.
- MFE/R: 0.8702; MAE/R: 1.7744.
- No gap stop and no same-bar target collision.
- Provisional next checks: continuation failure, nearby liquidity, and controlled tests of time/partial-exit rules.
- Review flag: adverse excursion above 1R.

These are evidence-based classifications, not proven causal root causes. Two observations are not enough to justify widening stops or changing exits. The automatic audit deliberately does not mutate strategy parameters.

## Current release decision

**NOT APPROVED for live signal publication.**

The active candidate remains the trend-aligned 1h EMA50/EMA200 context plus 15m liquidity sweep, displacement, FVG and midpoint retest/rejection. The previously tested momentum and countertrend branches remain disabled for candidate signal generation pending independent validation.

Required before approval:
1. More independent chronological and rolling walk-forward periods.
2. Forward paper observations with persistent trade state and realistic fees, slippage, spread and funding.
3. Review every stop and every TIME exit, with separate root-cause evidence.
4. Demonstrate robust positive OOS expectancy and profit factor above 1 across enough trades and market regimes.
5. Keep exchange order execution disabled; this repository is a signal/research system, not an execution engine.

## Operational boundary

The historical backtest and automatic stop audit run in GitHub Actions and upload JSON artifacts. This does **not** provide a continuously running paper-trade monitor. Persistent forward tracking still requires a deployed long-running worker and durable storage. The Telegram bot and Mini App are not evidence of such deployment.
