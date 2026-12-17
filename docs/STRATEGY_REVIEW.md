# Strategy review: Claude reference vs HAMIR HSLTC

## Reference inspected

The Library contains the earlier `hamir-ai-worker.js` / `HamirAI_worker_phone.txt`
reference implementation. This review compares its analytical methods and setup
logic only; capital, leverage, score thresholds, and fixed numeric parameters
are intentionally not treated as reasons to copy the strategy.

## Useful concepts retained and integrated

- Multi-timeframe directional alignment remains the primary regime filter.
- Confirmed swing structure (higher highs/higher lows for LONG; lower highs/lower
  lows for SHORT) is now part of the 15m setup context.
- A trade needs a fresh 15m trigger: a five-bar breakout or an EMA20
  pullback/reclaim (rejection for SHORT). A trend alone is not an entry.
- Stops can use a nearby confirmed swing with an ATR buffer; ATR remains the
  fallback when the swing is stale or too distant.
- The next opposing confirmed swing level is checked. If there is not enough
  room before that obstacle, the setup is rejected.
- Bollinger envelope extension is used as an anti-chasing filter.
- Existing EMA, RSI, MACD, ADX, VWAP, and relative-volume checks are retained.

## Concepts not copied into the backtest yet

- Order-book imbalance and depth: the reference uses a single live snapshot.
  It can be noisy or spoofed and has no historical series in the current
  backtest, so adding it to the score would make historical validation
  inconsistent. It may later be used only as a live execution-quality veto,
  after unit and timestamp semantics are verified.
- Funding and open interest: these require correctly timestamped historical
  observations for a fair backtest. The current exchange client exposes a
  funding-history route, but the workflow does not yet align funding events
  to each historical decision timestamp.
- 4h regime: the reference checks 4h, while the current reproducible backtest
  is built on 15m/30m/1h histories. It is not silently added until 4h data is
  included in the same no-lookahead test harness.
- Fixed leverage/position sizing: these are risk/execution policy, not entry
  edge, and do not repair a negative expectancy strategy.

## Analytical defects found in the reference

1. Its `oiProxyTrend` is calculated from the change in closing price over five
   candles, not from open-interest observations. It therefore is not an OI
   trend and must never be scored or described as one.
2. The reference derives breakout/retest labels from a small set of pivots;
   its retest test is a proximity check on the breakout candle, not a fully
   confirmed later retest sequence. HAMIR now uses an explicit recent
   breakout or EMA20 pullback/reclaim trigger.
3. Its regime helper can label a wide sideways market as TREND merely because
   the recent swing range is not narrow. HAMIR relies on the explicit 1h
   EMA regime, 30m confirmation, ADX, and 15m structure instead.
4. A single order-book snapshot is not a robust standalone directional signal.

## Current HAMIR decision sequence

1. Use only fully closed 15m/30m/1h candles.
2. Require aligned 1h EMA50/EMA200 regime and 30m EMA20/EMA50 confirmation.
3. Reject an opposing 15m swing structure.
4. Require a 15m five-bar breakout or EMA20 pullback/reclaim trigger.
5. Reject overextended closes beyond the relevant Bollinger envelope.
6. Score EMA20, rolling 24h VWAP, MACD, RSI, ADX, volume, and structure.
7. Place invalidation beyond a nearby confirmed swing with an ATR buffer,
   otherwise use ATR fallback.
8. Require minimum TP1 reward/risk and sufficient room to the next opposing
   swing. Otherwise return NO SIGNAL.

## Validation status

These are research changes, not proof of profitability. The revised strategy
must pass unit tests and a fresh historical run with realistic fees/slippage,
then walk-forward and paper-forward validation. Telegram publication remains
disabled while expectancy is negative or not independently validated.
