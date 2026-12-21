# Hamir Sniper — operationalization plan

This is the single ordered work queue for moving the repository from its current read-only research/paper state to a safely operational signal service. Update status only from a workflow result, deployed endpoint check, or verified paper record.

## Non-negotiable boundaries
- TheTrueTrade access remains read-only. Never add order placement, transfer, withdrawal or trade scopes.
- Public Telegram signal publishing remains closed until strategy evidence passes the release gate.
- No synthetic signals, demo PnL or invented performance statistics.
- Every setup engine remains research-only until it passes the same OOS and forward-paper tests.
- A successful CI/deployment job is not proof of trading edge.

## Work queue, in dependency order

### P0 — Telegram product reachability and reliability
- [x] Deploy Cloudflare Worker and D1 schema.
- [x] Register Telegram webhook on the Worker and verify the expected `/webhook` path in deployment workflow.
- [x] Publish the Telegram Mini App from `webapp/` through GitHub Pages.
- [x] Pass panel integration tests and JavaScript syntax checks.
- [x] Correct the theme deployment path: Aurora/Snowa must be in `webapp/`, because the deployment workflow uploads only that directory.
- [x] Deploy Aurora as the Mini App default with a persistent Snowa alternative (PR #42; Pages deployment succeeded).
- [x] Add an authenticated read-only TheTrueTrade candle proxy and real 15m candlestick chart with Entry/SL/TP1/TP2/TP3 lines, refreshed every 60 seconds (PRs #44 and #51; Worker and Pages deployments succeeded).
- [x] Deployment smoke test authenticates to the live Worker and retrieves 80 closed BTCUSDT 15m candles with zero gaps (PR #48).
- [ ] Verify a real Telegram user can complete `/start`, open the Mini App, load authenticated panel data and receive live candles from TheTrueTrade.
- [ ] Verify admin-only `/status`, `/scan`, `/report` and panel actions end-to-end.
- [ ] Verify D1 persistence, webhook retry/idempotency and recovery after a failed update.
- [ ] Verify the deployed Pages revision uses Aurora by default and allows switching to Snowa.

### P1 — Broad, reproducible market-data coverage
- [x] Read-only TheTrueTrade contracts, order-book, quote and closed-candle integration exists.
- [x] Scheduled scan runs every 15 minutes.
- [x] Latest scan evaluated 57 spread-eligible symbols with zero quote/order-book/candle errors.
- [ ] Complete the expanded top-60 historical backtest and record actual coverage from the artifact. Current run 50834448307 is processing; no report artifact yet.
- [x] Bound historical API retries to 8-second timeout / two attempts and move the canonical strategy backtest to an unblocked concurrency group (PRs #47, #49 and #50).
- [x] Keep the extended 5m/stop-audit workflow weekly/manual instead of duplicating every main push (PR #52).
- [ ] Verify missing history, delisted contracts, volume units, contract mapping and symbol eligibility by asset.
- [ ] Add alerting for stale scans, API failures, incomplete candles and empty/partial universe.

### P1 — Adaptive strategy (research before promotion)
- [x] Preserve HSLTC as the baseline; do not loosen it globally to force more signals.
- [x] Document regime routing and no-signal diagnosis in PR #35.
- [x] Implement isolated Structure Break + Retest research engine; latest completed 11-symbol full-sample result was negative (196 trades, -0.2976% expectancy, PF 0.472), so keep it research-only.
- [x] Implement isolated Range-edge Rejection detector and next-bar historical simulator (PR #45); expanded-universe metrics are pending.
- [ ] Keep Trend Pullback and 5m Impulse research-only unless new evidence overturns their negative full-sample results.
- [ ] Test regime classification using only information available at decision time.
- [ ] Run all engines on identical data, universe, fees, slippage, funding and stop/target collision assumptions.
- [ ] Add purged rolling walk-forward, final untouched chronological holdout, parameter sensitivity and per-symbol/per-regime reporting.
- [ ] Promote no engine unless predeclared sample, net expectancy, PF, drawdown and stability gates pass.

### P1 — Forward paper and signal lifecycle
- [x] Scheduled paper monitor and persistent cache/D1 sync workflow exist.
- [x] Signal deduplication and outcome/stop diagnostics exist.
- [ ] Produce valid paper candidates; latest scan had zero candidates and the ledger had zero records.
- [ ] Verify live bid/ask refresh, spread, drift, entry expiry and order-book checks at signal time.
- [ ] Track open signals to TP1/TP2/TP3, SL or TIME; keep TIME distinct from target hits.
- [ ] Diagnose every stop and timeout; change rules only after a reproducible root cause and retest.
- [ ] Complete a forward-paper sample over multiple market regimes before considering channel release.

### P2 — Gold/XAU
- [ ] Confirm TheTrueTrade's actual gold contract symbols and quote conventions.
- [ ] Validate market data and order-book support for each gold instrument.
- [ ] Add an independent gold risk/format engine; do not assume crypto thresholds apply.
- [x] Integrate official Fed/BLS RSS and optional Trading Economics calendar with Persian labels, source links, Iran-local timestamps and persistent deduplication.
- [x] Enable scheduled informational gold-news publishing with a bounded first-run RSS burst (PR #53); this is separate from trading-signal approval.
- [x] Require a verified Trading Economics calendar for XAU/PAXG scans; missing key or failed calendar now blocks new gold entries.
- [ ] Verify the first scheduled news delivery and confirm the Trading Economics API key is present.
- [ ] Track gold paper signals and outcomes separately.
- Current verified status: news publishing is enabled in the scheduled workflow; the first post-merge scheduled delivery has not yet been verified.

### P2 — Replit design prototype
- [ ] Retry app discovery only after the connected Replit account grants access.
- [ ] Build a UI-only prototype using the existing Aurora layout and controls; do not fork strategy/backend logic.
- Current verified status: connector returned `requires_active_subscription`; no Replit app exists.

## Final release checklist
- [ ] Telegram `/start` and Mini App authenticated round-trip passes.
- [ ] Market scan and scheduled paper ledger are stable and observable.
- [ ] Expanded backtest coverage is verified from the artifact.
- [ ] At least one independent engine passes predeclared OOS and forward-paper release gates.
- [ ] Signal deduplication, expiry, TP/SL/TIME lifecycle and panel reporting are verified end-to-end.
- [ ] Public channel publisher is enabled only after explicit release approval and a successful dry-run.
- [x] Exchange order execution remains disabled.

## Current decision
Infrastructure is partly deployed and the read-only scanner is functioning. The strategy is **not approved for public signal publishing**: the latest completed baseline had only two trades and negative net expectancy, the research alternatives were negative on their full samples, and the latest forward-paper ledger had no trades. Do not remove these gates merely to make the bot appear operational.
