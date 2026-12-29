# Hamir Sniper — operational work queue

Status snapshot: 21 December 2026. This is the ordered checklist for safely moving the repository from read-only paper/research mode to a public signal service.

## Safety boundaries
- TheTrueTrade access remains read-only. No order placement, transfer, withdrawal or trade scope is enabled.
- Public Telegram trading-signal publishing remains locked. Do not remove the approval gate to make the bot appear active.
- No synthetic signals, demo PnL or invented performance statistics.
- Research engines remain isolated until they pass chronological OOS and forward-paper gates.
- A green infrastructure workflow is not evidence of trading edge.

## Verified deployed components
- [x] Cloudflare Worker and D1 schema deployed.
- [x] Telegram webhook registered on the Worker; webhook path verified.
- [x] GitHub Pages Mini App deployed from webapp/.
- [x] Aurora is the default theme; Snowa remains available.
- [x] Signal chart displays Entry, SL, TP1, TP2 and TP3.
- [x] Worker returns closed candles separately from a provisional current candle; the provisional candle is display-only and refreshes with the 60-second chart poll (PR #57).
- [x] Authenticated Worker smoke test passed: 80 closed BTCUSDT 15m candles, zero gaps (deployment run 50844231335).
- [x] Scheduled paper scan and durable signal/news deduplication workflow are active.
- [x] Official Federal Reserve and BLS RSS news sources are fetched successfully.
- [x] Telegram channel posting preflight skips publishers safely when bot admin permission is not verified (PR #65).

## User actions required
1. Telegram channel permission: add @Gold_signal_Hai_Bot as an administrator of @Hamir_Ai_signal and enable permission to post messages. Telegram currently returns member list is inaccessible; until permission is verified, both gold-news and signal publishers are skipped.
2. Gold macro calendar: add repository secret TRADING_ECONOMICS_API_KEY in GitHub Settings → Secrets and variables → Actions. The secret is currently empty. XAU/PAXG candidates fail closed rather than bypassing the required macro check.
3. Telegram acceptance test: open https://t.me/Gold_signal_Hai_Bot, send /start, open the Mini App and verify the Aurora panel, coin grid, chart and signal request flow from a real Telegram account.

## Work queue
### P0 — finish Telegram reachability
- [x] Deploy Worker, D1 and webhook.
- [x] Deploy Aurora/Snowa Mini App and live read-only candle chart.
- [x] Verify authenticated candle endpoint and webhook path.
- [x] Add channel-permission preflight; skip publishing when permission is missing.
- [ ] Complete the user actions above and verify /start, Mini App authentication, /status, /scan and /report end-to-end.
- [ ] Verify channel admin permission turns the preflight green and permits informational gold-news delivery.

### P1 — market data and scan observability
- [x] Read-only TheTrueTrade contracts, order-book, quote and closed-candle integration.
- [x] Scheduled scan completes successfully.
- [x] Latest completed scheduled scan (run 50856844704): 71 contracts returned, 60 order books usable, 56 symbols passed spread eligibility and were evaluated; zero order-book errors, stale candles, quote-refresh failures or final-entry rejections; zero strategy candidates.
- [x] Expanded top-volume baseline run 50834448307 completed: 60 contracts requested, 54 eligible after order-book/spread filters, 54 backtested, zero eligible symbols omitted.
- [ ] Review enhanced run 50843729901: 56 eligible symbols backtested; relaxed HSLTC and adaptive exits remained negative overall and are not promoted.
- [ ] Add alerting for stale scans, API failures, partial universe and repeated empty scans.
- [ ] Verify volume units, contract mapping and symbol eligibility for every supported asset.

### P1 — strategy validation (research before promotion)
- [x] Keep strict HSLTC as the production baseline; production thresholds remain unchanged.
- [x] Implement isolated Structure Pullback and Range-edge Rejection research detectors.
- [x] Add no-signal funnel diagnostics and per-symbol universe coverage.
- [x] Complete baseline expanded-universe backtest run 50834448307 (54 eligible symbols; see validation report).
- [ ] Complete enhanced run 50843729901 with relaxed-HSLTC and adaptive-exit research metrics; neither profile passed the OOS/expectancy gates.
- [ ] Complete 120-day validation run 50864470746, automatically triggered after PR #70; compare against the 90-day result.
- [ ] Compare all engines on identical symbols, dates, fees, slippage, funding, entry timing and stop/target collision assumptions.
- [ ] Run purged rolling walk-forward and one untouched chronological holdout.
- [ ] Report per-symbol/per-regime expectancy, PF, drawdown, MAE/MFE, TP/SL/TIME and cost contribution.
- [ ] Promote no engine unless sample size, net expectancy, PF, drawdown, stability and forward-paper gates pass.

Research and maintenance decisions:
- PR #60 merged: isolated relaxed HSLTC profile (0.65 ATR / 0.40 reclaim), adaptive time-exit scenario, and separate GOLD/SILVER asset groups. All remain research-only; enhanced run 50843729901 completed with negative full-sample and holdout expectancy.
- PR #63 merged: per-request history semaphore, 500ms request pacing, 60-minute backtest timeout; run 50843729901 uses these safeguards.
- PR #32 closed: structure-only directional fallback was not supported by the 54-symbol trend-detection audit (directional accuracy below 50% across the broad asset groups).
- PR #4 closed: adaptive time-exit research was ported into PR #60; no production exit rule changed.
- PR #33 closed and superseded by the isolated PR #60 profile.

### P1 — forward paper and lifecycle
- [x] Scheduled paper monitor and persistent cache/D1 sync exist.
- [x] Signal deduplication and outcome/stop diagnostics exist.
- [ ] Produce valid paper candidates; latest scheduled scan 50856844704 evaluated 56 symbols, found zero candidates and recorded zero paper trades.
- [ ] Verify live bid/ask refresh, spread, drift, entry expiry and order-book checks at signal time.
- [ ] Track open signals to TP1/TP2/TP3, SL or TIME; keep TIME distinct from target hits.
- [ ] Diagnose every stop and timeout; change rules only after a reproducible root cause and retest.
- [ ] Complete a forward-paper sample across multiple market regimes before considering channel release.

### P2 — Gold/XAU
- [x] Official Fed/BLS RSS publishing code enabled with deduplication and a bounded first-run burst.
- [x] Gold entries fail closed when the Trading Economics calendar key is missing or calendar retrieval fails.
- [ ] Add the Trading Economics key and verify the live calendar lookup.
- [ ] Add bot admin permission and verify an informational news post when a qualifying official item exists.
- [ ] Validate both TheTrueTrade gold contracts and track gold paper outcomes separately.
- Latest publisher check fetched official feeds successfully but found zero qualifying gold-relevant items; it correctly sent no message.

### P2 — Replit
- [ ] Retry app discovery only after the connected Replit account grants access.
- Current status: Replit connector returned requires_active_subscription; no Replit app was created.

## Release gate
- [ ] Telegram /start and authenticated Mini App round-trip passes.
- [ ] Channel admin permission is verified.
- [ ] Gold calendar is available when gold symbols are evaluated.
- [ ] Expanded backtest coverage is verified from the artifact.
- [ ] At least one independent engine passes predeclared OOS and forward-paper gates.
- [ ] Signal deduplication, expiry, TP/SL/TIME lifecycle and panel reporting are verified end-to-end.
- [ ] Public channel publishing is enabled only after explicit release approval and a successful dry-run.
- [x] Exchange order execution remains disabled.

## Current decision
Infrastructure and the read-only scanner are operating, but the service is NOT approved for public trading-signal publishing. The latest scheduled scan found zero candidates; prior completed 11-symbol backtests were negative or too small; the expanded top-60 result is still pending. The Telegram bot also lacks verified channel-admin permission, and the Trading Economics calendar key is missing. Keep both publishing and gold-entry gates closed until these blockers and the strategy evidence gates are resolved. Enhanced 90-day results: strict HSLTC 27 trades, expectancy -0.0925%, PF 0.717; relaxed HSLTC 29 trades, expectancy -0.1043%, PF 0.677; adaptive exit expectancy -0.1263%, PF 0.752. The 16-bar hold sensitivity was positive in the 9-trade holdout (+0.2503%, PF 1.472) but negative across the full 27 trades (-0.0798%, PF 0.864), so it is not promoted.


## Latest verified checkpoint — 28 December 2026

The latest inspected market-scan run is #1401 (GitHub Actions run ID 52286491263), completed successfully. Unit tests, undefined-name lint, read-only exchange smoke test, XRP probe, scheduled paper monitor, Worker/D1 sync, and report artifact upload succeeded. The paper scan evaluated 60 symbols and found zero valid baseline candidates; this is a no-setup result, not a software error. It evaluated SP2L on both 15m and 30m for 58 symbols each, but the adaptive research router produced zero valid candidates. Do not treat evaluation counts as SP2L validation metrics.

The ledger synced 128 records (80 closed, 48 open). Super-Risky had 64 closed outcomes (14 TP, 50 SL) and 13 open, with -0.3182% mean net return; it remains out of live release. Magic Cat shadow had 14 closed and 35 open, with -0.9804% mean net return on closed shadow records. Baseline live had only 2 closed (1 TP, 1 SL), insufficient for any performance claim. The aggregate ledger mean was -0.4424% across 80 closed records, mixing engines and not representing a single strategy.

SP2L standalone historical-validation PR #133 merged, but its backtest workflow run #120 was cancelled; no historical SP2L result is yet verified. Super-Risky historical-validation run #84 was also cancelled. The channel identity check verified the bot and channel names/IDs, but Telegram returned “member list is inaccessible”; actual post permission remains unproven. The publisher step was skipped on this push run, and zero outcome/advice replies were sent. Gold official feeds were reachable but had no qualifying item; no news message was sent.

Next required work: rerun/complete SP2L and Super-Risky historical validation with artifacts; inspect per-engine outcomes and stop causes; verify channel posting using a real approved informational/test event rather than a fabricated trading signal; and keep all public signal release gates closed until independent OOS and forward-paper criteria pass.




## 28 December 2026 — eight-item execution status

The eight remaining workstreams are tracked in the validation report. Implemented in code: private Mini App scan can request clearly marked PAPER ONLY candidates, and the reply distinguishes publishable signals from research candidates; the channel publisher helper now includes the independent Super-Risky gate. Implemented in workflow: long Super-Risky historical validation is no longer configured to cancel in-progress runs, and stop-audit validates the report JSON before parsing it.

Current blockers: latest main scan produced zero primary candidates and zero adaptive candidates across the observed 60-symbol cycle; all three source-controlled engine approvals remain false; gold has no completed independent profitability approval; Super-Risky forward paper results are negative; Telegram post permission remains unproven by an actual successful send; channel outcome replies were zero in the last inspected cycle. A Super-Risky historical rerun is in progress (run 52261655396, job 161707155755 at last check). The cancelled SP2L historical run has no report and needs a fresh manual workflow dispatch or new qualifying source push from an authorized workflow runner; no SP2L result is claimed.

Do not promote any engine or publish research-only candidates. Continue with per-engine chronological validation, stop-cause attribution, gold validation, and an approved real-message channel send once an engine independently clears its release criteria.




## Latest operational checkpoint — 28 December 2026

Confirmed: panel deployment succeeded; 378 Python tests and JavaScript syntax validation passed; Cloudflare webhook tests passed; the 20-second scan benchmark passed (crypto 15.568s, gold 1.320s, Super-Risky 6.502s); the market scan completed and synchronized 129 records to D1. No strategy candidate was found in the latest 60-symbol scan; this is not a data/API failure. Main rejection counts and zero-candidate SP2L/Momentum/Structure findings are recorded in the validation report.

Critical channel blocker is now proven rather than assumed: Telegram sendMessage returned “Forbidden: bot is not a member of the channel chat.” The configured bot and channel identities are correct, but the bot is not a channel member. A channel owner/admin must add @Gold_signal_Hai_Bot as an administrator and grant Post Messages. The workflow now checks the administrator list and fails closed unless that permission is verifiable. No trading signal has been fabricated or posted.

SP2L 120-day strategy backtest and Super-Risky historical validation are still queued/running; do not mark either complete until the report artifacts exist and are reviewed. Keep all source-controlled engine approvals closed pending cost-aware out-of-sample and forward-paper evidence.


## 2026-12-29 operational gate update

- The channel publisher loop is enabled in the scheduled workflow. This does not release a strategy: the source-controlled crypto, gold, and Super-Risky engine approvals remain false, and each also requires its separate runtime approval secret.
- Telegram membership inspection may return "member list is inaccessible" for this channel. The workflow now checks the administrator list and, when Telegram denies both inspection methods, runs a one-time harmless delivery probe on an explicitly tagged push. Only a successful Telegram send proves the channel can receive messages.
- Smart discovery uses public read-only market requests when no API credentials are configured; if only one credential is present, it fails clearly as misconfigured. It does not need trading permissions and never places orders.
- The panel, Worker, and chart endpoints remain read-only. Signal issuance remains a separate explicit user action after the smart shortlist is shown.


## Channel connectivity verification trigger — 2026-12-29

A single harmless Telegram delivery probe is requested by this tagged documentation commit. It contains no trading recommendation, entry, stop, target, or execution instruction. The publisher must remain fail-closed for unapproved engines.


## 2026-12-29 root-cause fixes

- Fast smart discovery now loads up to 60 liquid USDT perpetuals from the market catalogue and checks 15m candles for a bounded top-20 shortlist. It returns the best-ranked directional symbol plus the top-five shortlist and coverage counts. This is a discovery ranking only; the selected symbol still goes through the full independent signal analysis and executable quote checks.
- Discovery's direction dead-zone was reduced for ranking only. This does not relax entry, stop, target, spread, or release validation.
- The Mini App chart bug was a null-signal dereference: market-only chart calls intentionally passed signal=null, but the SVG footer still read signal.symbol. The footer now uses optional access. The authenticated Worker candle API smoke test and Mini App integration regression test passed.
- Magic Cat's shadow research router now evaluates the independent trend-pullback setup as a fifth family alongside sweep-reclaim, momentum breakout, SP2L, and structure-break/retest. It remains research/paper-only pending the running historical backtest and forward validation; it does not bypass the live engine approval.
- The latest under-20s benchmark completed: crypto 60-symbol scan 16.567s, gold 2-symbol scan 1.282s, and Super-Risky 60-symbol scan 6.865s. The crypto scan found 8 adaptive shadow candidates and recorded 1 paper candidate; it did not produce an approved live signal.


## Telegram delivery recheck

A one-time, non-trading channel connectivity probe is requested by this tagged commit. It contains no market recommendation, entry, stop, target, or trade instruction. A successful send is the only confirmation of current channel posting access when Telegram hides membership inspection.


## Telegram permission check latency correction

- Telegram's membership-list denial is deterministic, but the workflow previously caught and retried it several times. The membership check now stops retrying deterministic 4xx and 'member list is inaccessible' responses immediately, then proceeds to the administrator-list check and the explicitly tagged, one-time non-trading delivery probe. The probe result is the deciding evidence when Telegram hides membership inspection.


## Telegram channel probe result — 2026-12-29

- The one-time direct sendMessage probe was executed against the verified destination @Hamir_Ai_signal using the verified @Gold_signal_Hai_Bot token. Telegram returned the explicit error: `Forbidden: bot is not a member of the channel chat`.
- The probe step uses continue-on-error so diagnostics do not interrupt market analysis; its outcome must be checked, not its final conclusion. The workflow now checks the step outcome and remains fail-closed when the probe fails.
- Current external action required: add @Gold_signal_Hai_Bot to @Hamir_Ai_signal as an administrator with Post Messages permission. A previous membership state does not override Telegram's current API response.
