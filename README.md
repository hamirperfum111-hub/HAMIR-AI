# Hamir Sniper

Operational status and acceptance checklist: [docs/OPERATIONALIZATION_PLAN.md](docs/OPERATIONALIZATION_PLAN.md). Current evidence: [docs/VALIDATION_REPORT.md](docs/VALIDATION_REPORT.md).

Read-only crypto futures market scanner foundation for TheTrueTrade.

## Current status

This repository currently provides a **read-only market scanner, Telegram control/panel integration, scheduled paper monitoring, and research/backtesting**. The Telegram bot can perform read-only scans, and the scheduled/manual GitHub scan workflow contains a channel-publishing step; however, publication requires both `TELEGRAM_PUBLISH_ENABLED=true` and the separate hard approval gate `TELEGRAM_STRATEGY_APPROVED=true`. That approval gate must remain false until independent out-of-sample, walk-forward, and paper-forward validation demonstrate robust positive net expectancy. No exchange orders are submitted. GitHub Actions runs unit tests, a read-only live market-data smoke test, and a historical HSLTC backtest. The strategy has been simplified to a single price-action setup: 1h EMA50/EMA200 directional context, 15m liquidity sweep and reclaim, displacement, three-candle FVG, then midpoint retest/rejection. Correlated RSI/MACD/ADX/VWAP/Bollinger/volume voting and the old multi-trigger score stack have been removed from the signal decision. This is a research candidate only; it is NOT APPROVED for live signals until fresh backtests, walk-forward and paper-forward tests establish positive net expectancy after costs. See `docs/STRATEGY_REVIEW.md` for exact rules and limitations, and `docs/VALIDATION_REPORT.md` for the latest verified historical metrics and automatic stop audit.

## Data integration

The exchange client supports the documented routes:

- `GET /futures/markets` (legacy CoinGecko contracts route is only a 404/405 fallback)
- `GET /futures/markets/stats`
- `GET /futures/markets/orderbook?symbol=...`
- `GET /futures/markets/trades?symbol=...`
- `GET /futures/markets/funding-history?symbol=...&page=...`
- `GET /futures/udf/history?symbol=...&resolution=...&from=...&to=...&countback=...`

The candle parser accepts TradingView UDF columnar responses and common list/envelope responses, validates OHLCV, sorts timestamps, and removes duplicate timestamps. The live smoke test has verified 15m, 30m, and 1h history with 499 returned bars per timeframe for BTCUSDT in the latest successful run. Closed-candle filtering and strict interval alignment/continuity checks run before indicator calculation. This is a point-in-time integration check, not a guarantee of future API availability.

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

GitHub Actions runs unit tests, read-only market/candle checks, and historical backtests. The market-scan workflow may publish to the Telegram channel only on scheduled/manual runs when both publishing and strategy-approval secrets are explicitly enabled. The current strategy approval gate remains locked. Neither workflow submits exchange orders.

## Mandatory gates before strategy activation

1. Confirm live response schemas and supported candle resolutions.
2. Validate candle completeness, timezone, timestamp units, and duplicate handling.
3. Add deterministic indicator and multi-timeframe tests.
4. Add risk sizing, fee/slippage/funding-aware backtests, and conservative TP/SL collision handling.
5. Run paper-only forward tests and review metrics before any signal publication.


## Telegram bot (read-only deployment)

A polling bot is available with `python -m hamir_ai.telegram_bot` (or `hamir-telegram`). It provides /start, /status, /scan and /report, plus a Telegram Mini App dashboard. The Mini App is served from GitHub Pages at `https://hamirperfum111-hub.github.io/HAMIR-AI/`; the `Deploy HAMIR Telegram Mini App` workflow publishes `webapp/`. If Pages has not been enabled automatically, set Repository Settings → Pages → Build and deployment → Source to GitHub Actions. The bot's default `TELEGRAM_WEBAPP_URL` points to this page. Mini App actions are passed back to the bot and privileged actions are restricted to Telegram user IDs listed in `TELEGRAM_ADMIN_IDS`. Market scan remains read-only. The bot and webhook never place exchange orders. A separate scheduled GitHub Actions publisher can post to the channel only when `TELEGRAM_PUBLISH_ENABLED=true` and `TELEGRAM_STRATEGY_APPROVED=true`; both gates remain disabled pending strategy validation.

### Free webhook deployment (no paid worker)

For a free Telegram command endpoint, use the Cloudflare Worker webhook in [cloudflare/README.md](cloudflare/README.md). It serves `/start`, `/status`, the Telegram Mini App actions, and admin-only `/scan` and `/report` by dispatching GitHub Actions. Cloudflare advertises a free Workers signup without a credit card; current Free limits are 100,000 requests/day and 10 ms CPU per invocation. The webhook does not run the strategy or place orders.

The Worker requires a Cloudflare KV namespace, a scoped Cloudflare API token, and a fine-grained GitHub token with Actions write permission. The GitHub Actions deployment and webhook-registration workflows are included. No token values should be committed or shared in chat.

### Deploy as a persistent worker

The repository includes a Dockerfile and Render Blueprint for a persistent polling worker; Render's background-worker deployment is not the free/no-card path. Prefer the Cloudflare webhook option above when staying on the free tier. If a polling worker is used, set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_ADMIN_IDS` in its secret environment. Configure TheTrueTrade API credentials only if required for read-only market-data routes. Do not enable trade or withdrawal permissions. A successful GitHub Actions run does not mean the persistent Telegram worker has been deployed; deployment health must be verified separately.


## Telegram gold news

Setup instructions: [Telegram Gold News Setup](docs/TELEGRAM_GOLD_NEWS_SETUP.md).
