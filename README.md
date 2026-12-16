# HAMIR AI

Read-only crypto futures market scanner foundation for TheTrueTrade.

## Current status

This repository is **not a live signal bot and does not place trades**. The current workflow validates code, reads documented market data, and probes the 15-minute candle endpoint. Strategy, signal publishing, trade lifecycle tracking, and performance reporting remain disabled until separately implemented and tested.

## Data integration

The exchange client supports the documented routes:

- `GET /futures/markets` (legacy CoinGecko contracts route is only a 404/405 fallback)
- `GET /futures/markets/stats`
- `GET /futures/markets/orderbook?symbol=...`
- `GET /futures/markets/trades?symbol=...`
- `GET /futures/markets/funding-history?symbol=...&page=...`
- `GET /futures/udf/history?symbol=...&resolution=...&from=...&to=...&countback=...`

The candle parser accepts TradingView UDF columnar responses and common list/envelope responses, validates OHLCV, sorts timestamps, and removes duplicate timestamps.

## Authentication

If TheTrueTrade requires authenticated read-only access for a route, configure repository Actions secrets:

- `T3_API_KEY`
- `T3_API_SECRET`

The client signs requests as `timestamp_ms + UPPERCASE_METHOD + URI` using HMAC-SHA256, matching the supplied API reference. Never place secrets in source files, commits, logs, or chat. Use only `api-keys.readonly`; no trade, transfer, or withdrawal scopes are needed.

## Conservative scanner

A market is rejected if its last price or positive quote volume is missing, if its two-sided bid/ask quote is missing or invalid, or if spread exceeds the configured maximum. The volume units and thresholds still require verification against live exchange responses before they can be used as strategy filters.

## Run locally

```bash
python -m pip install -e ".[dev]"
pytest -q
python -m hamir_ai.main
```

## GitHub Actions

The workflow runs tests and a read-only market/candle smoke test manually or every 15 minutes. It does not publish Telegram messages or submit orders.

## Planned gates before strategy activation

1. Confirm live response schemas and supported candle resolutions.
2. Validate candle completeness, timezone, timestamp units, and duplicate handling.
3. Add deterministic indicator and multi-timeframe tests.
4. Add risk sizing, fee/slippage/funding-aware backtests, and conservative TP/SL collision handling.
5. Run paper-only forward tests and review metrics before any signal publication.
