# TheTrueTrade funding-history coverage audit

Date: 22 December 2026  
Purpose: determine whether the current TheTrueTrade funding-history endpoint can support a funding-inclusive 120-day Hamir Sniper backtest.

## Official funding mechanics

TheTrueTrade's public funding-rate documentation states:

- Positive funding: longs pay, shorts receive.
- Negative funding: shorts pay, longs receive.
- Funding fee = position notional × funding rate.
- Funding settlement intervals can differ by perpetual contract.

Source: [TheTrueTrade — Funding Rate / Fee](https://www.thetruetrade.io/en/web3/docs/funding-rate).

The historical endpoint currently used by the exchange client is:

`GET https://apiv2.thetruetrade.io/futures/markets/funding-history?symbol=SYMBOL&page=N`

A live response exposes `calcTime` (ISO-8601 UTC), `lastFundingRate` (decimal rate), `markPrice`, and `fundingIntervalHours`. Do not assume a universal 8-hour interval; use the interval returned for each contract and the actual settlement timestamps.

## Observed historical coverage

For ZECUSDT, querying pages 1 through 5 returned:

- `totalItems = 90`
- `itemsPerPage = 20`
- `totalPages = 5`
- The oldest row on page 5 was 2026-11-22 00:00 UTC.
- Supplying `start=2026-09-03` and `end=2026-12-22` did not extend the returned range beyond those 90 rows.

The 90-record window is approximately 30 days for the observed 8-hour ZECUSDT schedule. The current endpoint response therefore does **not** establish full 120-day funding coverage. The same limitation must be checked per symbol because settlement intervals can differ.

## Impact on the completed 120-day backtest

The completed 120-day OHLCV validation spans 2026-09-03 through 2026-12-21 and contains 36 baseline trades across 24 symbols. Its fee/slippage-adjusted results are valid only as **funding-excluded** results.

A sample funding event is available for NEARUSDT:

- Position: LONG, entry 2026-12-17 15:45 UTC at 2.3186954.
- Funding settlement: 2026-12-17 16:00 UTC.
- Returned funding rate: -0.000021981844232168.
- Returned mark price: 2.31.
- Theoretical funding PnL on entry notional: approximately +0.00219% (a credit to the long).

This single event is not enough to validate funding costs for the full 120-day trade set. Older trade intervals fall outside the currently observed funding-history window.

## Required engineering decision

1. Keep the 120-day report labelled funding-excluded; do not silently substitute Binance or another venue's funding rates for TheTrueTrade.
2. Persist each new TheTrueTrade funding record prospectively, keyed by symbol and settlement timestamp, including the actual rate, mark price and interval.
3. Build funding-inclusive backtests only for periods with complete settlement coverage for every traded symbol. Report missing-event coverage explicitly.
4. For a position crossing a funding timestamp, apply the signed funding cashflow to the position notional at that timestamp. Positive rates debit LONG and credit SHORT; negative rates credit LONG and debit SHORT.
5. Where OHLC bars cannot determine whether a stop/target exit occurred before a funding timestamp inside the same bar, report the event as ambiguous and provide conservative bounds rather than choosing an unverified fill order.
6. Re-run the 120-day strategy validation only after a complete funding archive is available, or use a shorter fully covered period as a separately labelled recent-window study.

## Release status

No strategy or exit settings are changed by this audit. No signal publishing or exchange order execution is enabled. Funding-inclusive performance remains unverified until a complete TheTrueTrade archive exists.
