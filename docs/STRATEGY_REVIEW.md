# Hamir Sniper strategy review — simple price-action model

## Objective

Reduce contradictory filters and use one explicit, testable setup instead of
stacking indicators. The active research candidate is:

**Two independent entry patterns:** (A) 1h directional bias → 15m liquidity sweep → displacement → FVG midpoint retest/rejection; (B) 1h directional bias → fresh 15m 20-bar range breakout → ATR-normalized displacement + relative-volume expansion + close near candle extreme.

This is inspired by common ICT/SMC concepts, but the code uses explicit OHLC
rules rather than subjective chart labels.

## Current decision rules

1. **Directional context (1h):** LONG only when EMA50 is above EMA200 and the
   latest closed 1h close is above EMA50. SHORT is the inverse. Mixed context
   means NO SIGNAL.
2. **Liquidity event (15m):** a candle must trade beyond the previous 20
   completed candles' high/low and close back inside that range. A wick through
   the level without a reclaim is not enough.
3. **Displacement and FVG:** after the sweep, a directional candle must have a
   body at least 0.8 ATR. A three-candle imbalance must exist in the same
   direction.
4. **Entry trigger:** a later closed 15m candle must revisit the FVG midpoint
   and close back in the trade direction. A sweep, breakout, or FVG alone is
   not an entry.
5. **Invalidation:** stop is beyond the sweep extreme and the retest candle
   extreme, with a small ATR/price buffer. Trades with non-positive, unusually
   wide (>2% of entry), or inadequate TP1 reward/risk are rejected.
6. **Targets:** existing TP percentages are retained as execution parameters;
   they are not evidence of an edge and must be tested separately.

## Removed from directional voting

- MACD, RSI, ADX, VWAP, Bollinger Bands and relative-volume score stacking.
- EMA20 pullback/reclaim as an independent alternative entry.
- Multiple overlapping 15m/30m trend confirmations.
- The previous additive score threshold that could reject a valid price-action
  setup because several correlated indicators disagreed.

EMA50/EMA200 remains only as a simple higher-timeframe directional context.
ATR remains only for stop buffer and displacement normalization. These tools
have distinct roles and do not vote against the same setup.

## Important implementation safeguards

- Only closed candles are evaluated.
- The backtest uses higher-timeframe candles fully closed by the decision time.
- The FVG midpoint must be retested after formation; no look-ahead is intended.
- Stop is prioritized if stop and target are both touched in one OHLC candle.
- Entry is simulated at the next 15m open with adverse slippage; levels are
  shifted consistently with the actual simulated entry.
- No live order placement or Telegram publication is enabled.

## Known limitations and next validation

- Current stop/target backtest still uses OHLC bars; intrabar path is unknown.
- The 1h EMA context is a simple regime proxy, not a complete market-structure
  classification.
- The 20-candle sweep range and 0.8 ATR displacement are hypotheses, not
  proven universal parameters.
- FVG midpoint fill and retest assumptions need more tests, including gap
  opens, partial fills, and spread/slippage.
- A 60-day run must be followed by rolling walk-forward and paper-forward
  evaluation. Compare setup frequency, win rate, expectancy, profit factor,
  drawdown, and results by symbol and LONG/SHORT. Do not optimize against the
  same holdout repeatedly.

## Claude reference comparison

The reference's useful ideas were liquidity sweeps, displacement and FVG-style
imbalance concepts. Its close-price change proxy was not real open interest and
was excluded. Single order-book snapshots, funding, and OI are not used as
directional evidence until timestamp-aligned historical series are available.

## Release gate

**NOT APPROVED for live signals.** This simplified model is a research candidate
until fresh backtests, independent walk-forward periods, and paper-forward
results demonstrate positive net expectancy after realistic costs.


## Hunter momentum continuation branch

A second setup was added to avoid missing clean explosive continuation moves
that never provide a textbook sweep/FVG retest. It requires a close beyond the
prior 20 closed 15m bars, candle range >= 1.2 ATR, body >= 0.9 ATR, volume >=
1.5x the prior 20-bar median, close in the outer 25% of the candle, and breakout
extension <= 0.8 ATR. It inherits the 1h EMA regime, structural stop and
structure/R-multiple target mapper. This is a research hypothesis, not a
validated edge; it must be evaluated separately from the sweep/FVG branch.
