# Exchange source and failover policy

Date: 22 December 2026

## Exchange roles

- **Primary:** TheTrueTrade.
- **Secondary / fallback:** Toobit.
- **Execution:** read-only market data and paper tracking only; no order placement is enabled.

## Data isolation

The two exchanges must never be treated as one continuous market-data feed.

- Store and label candles, order books, trades, funding settlements, fills and fees by exchange.
- Do not splice a Toobit candle into a TheTrueTrade historical series, or vice versa.
- Do not transfer a funding rate, spread, mark price or symbol filter between venues.
- A backtest must use one exchange's complete data set and that exchange's own fee/slippage assumptions.
- Every signal and paper trade must carry an exchange identifier and the venue-specific symbol.
- A failover signal may be published only if its entry is executable on the exchange named in the alert. If the user is trading only on TheTrueTrade and its API is unavailable, the safe behavior is to pause publication rather than publish a Toobit price as a TheTrueTrade entry.

## Toobit public API research

Official base URL: `https://api.toobit.com` (Toobit API FAQ).

The official USDT-M market-data documentation describes these public read-only routes:

| Purpose | Endpoint | Key response fields |
|---|---|---|
| Exchange and contract information | `GET /api/v1/exchangeInfo` | `contracts[].symbol`, `inverse`, `marginToken`, `underlying`, `status` |
| Order book | `GET /quote/v1/depth` | `t`, `b`, `a` |
| Candles | `GET /quote/v1/klines` | open time, OHLCV; `interval`, `startTime`, `endTime`, `limit` |
| Current funding | `GET /api/v1/futures/fundingRate` | `symbol`, `rate`, `period`, `nextFundingTime` |
| Historical funding | `GET /api/v1/futures/historyFundingRate` | `symbol`, `settleTime`, `settleRate`, `period` |

USDT-M perpetual symbols use the contract format, e.g. `BTC-SWAP-USDT`; the TheTrueTrade symbol `BTCUSDT` must not be sent unchanged to these futures endpoints. Historical funding pagination is documented using `fromId`, `endId` and `limit`.

Public market-data endpoints were directly probed without credentials on 22 December 2026:

- `/api/v1/exchangeInfo` returned exchange and contract metadata.
- `/quote/v1/depth?symbol=BTC-SWAP-USDT&limit=5` returned a two-sided book.
- `/api/v1/futures/fundingRate?symbol=BTC-SWAP-USDT` returned the current rate and an 8H interval.

This proves public read access for those tested endpoints only. It does not prove complete historical candle/funding coverage, trading permission, or profitability.

## Integration gates

1. Build a dedicated read-only Toobit adapter; do not reuse TheTrueTrade endpoint paths or symbol formats.
2. Add contract-symbol mapping and tests for USDT-M only; exclude inverse contracts.
3. Validate candle alignment, pagination, missing bars, duplicate timestamps, and closed-candle availability.
4. Archive funding prospectively and verify the full historical range before funding-inclusive backtests.
5. Keep separate 60/120-day reports and separate fee/slippage assumptions for each venue.
6. Only after independent validation should the user choose whether Toobit is a data-only failover or a separately selectable signal venue.

## Sources

- [Toobit — USDT-M Market Data API](https://api-docs.toobit.com/api/usdt-m-market-data.html)
- [Toobit — API FAQ](https://www.toobit.com/support/api-faq)
- [Toobit — API documentation](https://api-docs.toobit.com/)
