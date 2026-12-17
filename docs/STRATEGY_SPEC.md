# HAMIR Smart Liquidity & Trend Confluence (HSLTC)

Status: **design specification only — not connected to signal publishing or live execution**.

## Verified data constraints

- Live market catalogue, 24h statistics, and two-sided order books have been read successfully.
- In the latest successful smoke test, the 20 highest quote-volume markets passed the configured initial spread/order-book screen.
- BTCUSDT returned 499 bars each for 15m, 30m, and 1h history. Closed-candle, interval alignment, and continuity checks passed; indicator snapshots calculated successfully.
- The exchange returned HTTP 400 for the 10m UDF resolution probe. Do not request or assume 10m bars until a documented, tested aggregation route is available.
- The 15m/30m/1h sample proves endpoint connectivity, not that every symbol has complete history or that the strategy is profitable.

## Intended timeframes

- 1h: directional regime filter.
- 30m: trend and structure confirmation.
- 15m: setup and entry evaluation using closed candles only.
- 10m: excluded until its data source is verified.

## Candidate LONG setup

All conditions are evaluated on closed candles:

1. 1h regime is bullish: close above EMA200 and EMA50 is above EMA200.
2. 30m confirmation is bullish: close above EMA50; EMA20 is not falling.
3. 15m momentum is constructive: close above EMA20 and VWAP; MACD histogram is positive; RSI is within a non-extreme band.
4. ADX is used as a trend-strength filter, not as a direction signal.
5. The entry must not be directly below a nearby confirmed resistance level; there must be room for the planned reward after estimated fees and slippage.
6. A valid structural stop must exist. If the stop distance is too wide, too close to normal noise, or violates the configured risk/reward floor, reject the setup.

## Candidate SHORT setup

Mirror the LONG rules:

1. 1h close below EMA200 and EMA50 below EMA200.
2. 30m close below EMA50; EMA20 is not rising.
3. 15m close below EMA20 and VWAP; MACD histogram is negative; RSI is not excessively oversold.
4. ADX confirms trend strength, never direction by itself.
5. Avoid entering immediately above nearby confirmed support.
6. Require a structurally valid stop and positive net reward after costs.

## Hard rejection gates

Reject rather than lower the threshold when:
- required timeframe data is stale, incomplete, misaligned, duplicated, or contains gaps;
- any required candle is still forming;
- 1h and 30m direction conflict;
- bid/ask is missing, crossed, stale, or spread exceeds the configured limit;
- expected reward after fees, slippage, and funding is below the minimum;
- price is too close to the next major support/resistance barrier;
- a valid stop cannot be placed;
- exchange data or indicator calculations raise validation errors.

## Initial score framework (not calibrated)

| Component | Weight |
|---|---:|
| Trend and market structure | 25 |
| Momentum | 15 |
| Liquidity and order flow | 20 |
| Volume and open interest | 15 |
| Support/resistance and entry quality | 15 |
| Risk and execution quality | 10 |
| **Total** | **100** |

The score is a confluence quality score, **not a probability of winning**. Liquidity/order-flow and OI components must remain unavailable or neutral until their live data definitions, units, and freshness are verified. Never fabricate missing values.

## Risk and exit policy requiring backtest

- No automatic orders in this project version.
- Proposed unleveraged price-move targets for evaluation: TP1 0.5–0.7%, TP2 about 0.9%, TP3 about 1.0%.
- Stops must be structure/volatility based and validated against fees, spread, slippage, and funding.
- Leverage must not be used to disguise a poor underlying setup. No 50x default.
- TP allocation percentages are intentionally unspecified until explicitly selected and tested.
- If TP and SL occur inside the same candle and order cannot be determined, use conservative stop-first accounting.
- After TP1, if neither TP2 nor SL occurs within two hours, evaluate the documented TP1 exit rule; after TP2, apply the corresponding TP2 rule. These rules require event-driven tests before use.

## Activation gates

1. Verify all market-data fields and timestamp freshness across a broad symbol sample.
2. Verify trade, funding, and open-interest semantics and units.
3. Add deterministic strategy tests for both directions and every rejection gate.
4. Build a no-lookahead backtester using only closed candles.
5. Include maker/taker fees, spread, slippage, funding, stop/target collisions, and realistic fill assumptions.
6. Run out-of-sample and walk-forward tests; report trade count, win rate by TP definition, expectancy, profit factor, max drawdown, and performance by symbol/regime.
7. Run paper-only forward validation.
8. Only after review may a separate Telegram publishing feature be enabled.

Passing unit tests or a successful API smoke test is not evidence of profitability. This specification must not be interpreted as a live signal rule until all activation gates pass.
