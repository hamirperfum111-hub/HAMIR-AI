# Super-Risky Scalper — Research Specification v1

Status: research-only; paper evaluation only; isolated channel publisher integration behind an independent release gate. No order placement.
Venue: TheTrueTrade only. No cross-venue candles, quotes, fees, funding or fills.
Purpose: a separate 5m execution strategy for short-lived impulse/reversal trades. It is not HSLTC-1.0 and is not the gold engine.

## Design principles

- Current code v1 uses closed 5m candles for execution and trigger. A 15m local-context input is planned but not yet wired into the evaluator. 1h direction is intentionally not a mandatory veto: a valid local reversal can trade against a 1h trend if the 5m structure actually turns.
- EMA200 has one role: classify the local 5m price regime and display whether the signal closes above or below it. It is context, not a hard veto; a confirmed 5m sweep and micro-structure break may trade against EMA200 and against the 1h direction.
- No RSI/MACD/ADX/VWAP/Bollinger stack. Use only EMA200, ATR(14) for scale/stop buffer, a recent liquidity sweep, and a two-bar micro-structure break.
- Long: a sweep below the prior 12 completed 5m lows must reclaim the swept level; the final bullish decision candle then breaks the preceding two-bar micro high. The sweep may occur on the decision candle or up to three closed 5m bars earlier, but any later close-bar violation of the sweep extreme invalidates it. EMA200 position is recorded as context, not a prerequisite.
- Short: symmetric sweep above prior 12 highs and close back below; the final bearish decision candle then breaks below the preceding two-bar micro low. The same three-bar recency and invalidation rule applies. EMA200 position is recorded as context, not a prerequisite.
- All candles must be closed, chronological, continuous 5m bars. Entry reference is the signal close only for research; live/paper entry must refresh same-venue bid/ask and apply spread, slippage and drift checks.
- One structural stop beyond the sweep extreme plus ATR buffer. One target at the nearest opposing local liquidity level. Reject if target is not beyond entry or does not provide at least 1.0R before costs.
- Maximum holding period: three 5m bars, then time exit. No trailing or partial target in v1.
- Leverage selection is conditional, never hard-coded. Only estimate leverage when the exact contract-and-position-size maintenance-margin rate, contract maximum leverage tier and actual fee/slippage budget are known. If venue risk-tier inputs are missing or unverified, retain the technical setup for paper research but omit leverage and margin-ROI fields. Require stop distance plus round-trip friction to fit within at most half the estimated liquidation headroom at the selected leverage. The exchange's official liquidation formula and risk tier supersede this conservative approximation; paper/live integration must use exact venue contract data.
- The desired 12–25% margin ROI is a reporting band, not a fixed price target. The target is structural; estimated ROI = net price return × leverage, and a setup is rejected if the structural target cannot support the chosen risk/reward after costs. Never stretch a target to hit the ROI band.
- Signal TTL is short: refresh quote at issue time; cancel if the entry has moved more than 0.15R, book is stale/crossed, spread is too wide, or the signal is older than one 5m bar.
- One open paper position per symbol/strategy; no duplicate signals while one is active. No order placement endpoints.

## Required tests before any release

1. Synthetic deterministic unit tests: long/short sweep, EMA200 reclaim/rejection, opposing 1h context not supplied as a veto, stale/gapped/unfinished input rejection, no target / poor R rejection, leverage headroom rejection, leverage cap and single target.
2. Historical TheTrueTrade 5m backtest with point-in-time closed candles, next executable quote, actual symbol tick/lot sizes, bid/ask spread, fees, adverse slippage and funding when verified.
3. Conservative intrabar ordering (stop first if both stop and target touched), gap-through-stop modeling, censored incomplete windows, no overlapping positions.
4. Chronological walk-forward folds and a final untouched holdout; block-bootstrap confidence interval; symbol/time-of-day/regime breakdown; friction stress.
5. Forward paper trial on TheTrueTrade before channel publishing. No profitability claim from unit tests or synthetic examples.

## Release gate

Research-only until at least 100 completed non-overlapping OOS trades, three chronological folds with >=25 trades each, positive net expectancy after all venue costs, PF >1.20, positive expectancy in >=2/3 folds, 95% block-bootstrap lower bound >0, positive under +25% friction stress, and successful prospective paper validation. If data or venue margin tiers are incomplete, leverage recommendations and publishing remain disabled.

## Venue margin-data blocker (verified 2026-12-24)

TheTrueTrade's public help-center contract overview says risk tiers expose position value, maximum leverage and MMR; its example lists 125x maximum leverage alongside 10% MMR. Its liquidation guide says liquidation is triggered by Mark Price and gives approximate long/short formulas using MMR. Taken literally, 10% MMR exceeds the 2.0% initial margin at 50x (and 0.8% at 125x), so those example values cannot safely be combined as a usable risk tier. This is a documentation/example inconsistency, not a value the bot may guess around.

The current read-only market adapter does not normalize or validate the actual per-symbol risk-tier schedule. Therefore the live super-risky path must remain disabled until a machine-readable, contract-and-position-size-specific MMR / maximum-leverage tier and the exact liquidation calculation are independently verified. Synthetic unit tests use 0.5% only to exercise the guard math; that is not asserted to be TheTrueTrade's actual MMR.

## Research review notes

- Cheng et al., *Liquidation, Leverage and Optimal Margin in Bitcoin Futures Markets* (2021, BitMEX perpetuals; [arXiv:2102.04591](https://arxiv.org/abs/2102.04591)): the study documents substantial forced liquidations and estimates much lower leverage levels for its chosen daily margin-call risk threshold. It is not a TheTrueTrade estimate, but it is a strong reason not to treat 30x–50x as a default or assume a stop always executes before liquidation.
- *Volatility-Aware Extreme Event Detection in High-Frequency Financial Markets* (2026, [arXiv:2607.17555](https://arxiv.org/abs/2607.17555)): the BTC limit-order-book sample spans about 12 days; event/volatility detection improves, while directional prediction remains only marginally above a random baseline in the authors' discussion. It supports separating volatility detection from directional confidence, not copying a model or claiming an edge.
- Neither paper validates this strategy. Only TheTrueTrade point-in-time fills, contract-specific MMR, realistic costs and forward paper results can do that.

For the requested 12%–25% *margin* return band, the approximate net underlying move would be 0.24%–0.50% at 50x, or 0.40%–0.83% at 30x, before any differences in margin accounting. Fees, spread, slippage and funding reduce the net result. These are arithmetic translations of the requested ROI band, not fixed TP distances or a promise that the market will provide such a move. The single TP remains the nearest valid structural liquidity level; if it does not meet risk and venue-liquidation constraints, the setup is rejected rather than stretching the target.


## December 27, 2026 risk metadata correction

TheTrueTrade /futures/markets metadata exposes maintenanceMarginRate, maxLeverage, defaultLeverage and notional-based leverageTiers. Hamir Sniper now normalizes these fields and includes them in the research report. The raw MMR unit and the user's intended position notional are not yet independently verified, so the 5m engine withholds leverage and margin-ROI estimates by default. It still detects and tests the technical setup independently. The earlier hypothetical 0.5% MMR / 50x assumption is not treated as venue fact.


## Pump-hunt research separation — 2026-12-29

The requested channel-only pump-hunt engine must not be conflated with the existing Super-Risky sweep/reclaim scalper. Its research baseline is the independent 5m impulse/volume-expansion detector, evaluated against a 15m directional context. The 5m branch is currently research-only and historical evidence from the earlier small sample was negative; this commit requests a fresh 120-day read-only TheTrueTrade run with the 5m research branch enabled. No pump-hunt signal is eligible for channel publication until the full cost-aware walk-forward and paper-forward release criteria are met. The intended production surface is the Telegram channel only, not the user panel.
