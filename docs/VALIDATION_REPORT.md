# Hamir Sniper — validation report

Snapshot: 21 December 2026. Only verified workflow results and artifacts are reported here.

## Infrastructure and Mini App
- Cloudflare Worker and D1 deployments have succeeded.
- Telegram webhook registration and webhook path verification succeed.
- The Mini App is deployed from webapp/; Aurora is default and Snowa remains selectable.
- The signal chart shows Entry, SL, TP1, TP2 and TP3.
- PR #57 adds a provisional current candle for chart display only. Closed bars remain separate and are the only candles used for strategy/backtest decisions.
- Deployment run 50844231335 passed the authenticated candle smoke test: 80 closed BTCUSDT 15m candles, zero gaps. The webhook registration and path checks also passed.

## Telegram channel publishing
- The public channel target is @Hamir_Ai_signal.
- Deployment run 50844231335 deployed the Worker, registered the webhook and passed the candle API smoke test.
- The read-only getChatMember check reports member list is inaccessible; bot channel-admin/posting permission is therefore NOT verified.
- PR #65 adds a preflight: gold-news and signal publishing are skipped until the bot is an administrator/creator with posting permission. The Worker deployment and paper scan remain operational.
- Required user action: add @Gold_signal_Hai_Bot as channel administrator with permission to post in @Hamir_Ai_signal.
- Public trading-signal approval remains locked independently of channel permission.

## Latest scheduled paper scan
Run 50856844704 completed successfully:
- 71 TheTrueTrade contracts returned.
- 60 order books usable.
- 56 symbols passed spread eligibility and were evaluated.
- Zero order-book errors, stale candles, quote-refresh failures or final-entry rejections.
- Zero strategy candidates and zero paper trades; 54 strategy rejections were recorded.
- Main rejection families: 30m sweep without qualifying displacement (35), 15m displacement without valid FVG (29), no 15m liquidity sweep (8), 15m sweep without qualifying displacement (8), and 30m FVG filled before a valid retest (6).

This points to setup criteria, not a market-data outage. The scanner must not invent a signal to increase frequency.

## Strategy evidence
### Completed expanded-universe baseline — run 50834448307

The run requested the top 60 contracts; 54 passed order-book/spread eligibility and all 54 were backtested. No eligible symbol was omitted. The 90-day assumptions included 6 bps fee and 3 bps slippage per side, next-bar-open entries, 15m decision close, four-bar standard hold, funding excluded and stop-first same-bar handling.

| Engine | Trades | TP1 | SL | TIME | Net expectancy | PF |
|---|---:|---:|---:|---:|---:|---:|
| Strict HSLTC baseline | 25 | 0 | 1 | 24 | -0.1848% | 0.497 |
| Structure Pullback research | 1,029 | 46 | 192 | 791 | -0.2369% | 0.543 |
| Range-edge Rejection research | 1,443 | 94 | 671 | 678 | -0.1711% | 0.587 |

Chronological holdout results were also negative:
- Strict HSLTC: 8 trades, 0 TP1, 1 SL, 7 TIME; expectancy -0.1423%, PF 0.621.
- Structure Pullback: 302 trades, 14 TP1, 42 SL, 246 TIME; expectancy -0.1827%, PF 0.599.
- Range-edge Rejection: 447 trades, 25 TP1, 199 SL, 223 TIME; expectancy -0.1536%, PF 0.645.

The strict HSLTC 16-bar horizon sensitivity improved TP1 expectancy to -0.0471% (3 TP1, 5 SL, 17 TIME; PF 0.916). TP2/TP3 scenarios were slightly positive (+0.0066% / +0.0606%) but each recorded only one target hit among 25 trades. This is too small to justify changing production exits or targets.

The trend-detection audit covered next four closed 1h candles. Combined directional accuracy was 43.32% for ALTCOIN, 41.35% for MAJOR and 43.59% for MEMECOIN. These results do not support a standalone EMA/structure directional fallback; PR #32 was closed.

A preliminary offline replay of the adaptive time-exit hypothesis on the 25 strict-HSLTC trades produced 2 TP, 3 SL, 11 early exits and 9 max-hold TIME outcomes; net expectancy -0.1132%, PF 0.770. The 8-trade holdout was +0.0041%, PF 1.011. The sample is too small and the full result remains negative, so adaptive exit is research-only.

All baseline results are research evidence, not proof of a profitable edge. The drawdown metric is a sequential-trade proxy, funding is excluded, and the historical model does not simulate portfolio concurrency/margin.

### Enhanced research run — completed 50843729901

The run completed successfully with 56 eligible symbols from the top-volume 60; all 56 were backtested and no eligible symbol was omitted. It included relaxed-HSLTC, adaptive time-exit, Structure Pullback and Range-edge Rejection research. Baseline assumptions remained 6 bps fee and 3 bps slippage per side, next-bar-open entry, 15m decision close, stop-first same-bar handling, funding excluded and no portfolio concurrency/margin model.

| Research profile | Trades | TP1 | SL | TIME / early exit | Net expectancy | PF |
|---|---:|---:|---:|---:|---:|---:|
| Strict HSLTC baseline | 27 | 0 | 1 | 26 | -0.0925% | 0.717 |
| Relaxed HSLTC | 29 | 0 | 1 | 28 | -0.1043% | 0.677 |
| Structure Pullback | 1,082 | 47 | 200 | 835 | -0.2429% | 0.534 |
| Range-edge Rejection | 1,515 | 96 | 707 | 712 | -0.1783% | 0.572 |

Chronological holdout:
- Strict HSLTC: 9 trades, 0 TP1, 1 SL, 8 TIME; expectancy -0.0036%, PF 0.989.
- Relaxed HSLTC: 9 trades, 0 TP1, 1 SL, 8 TIME; expectancy -0.0036%, PF 0.989.
- Structure Pullback: 320 trades; expectancy -0.1821%, PF 0.599.
- Range-edge Rejection: 475 trades; expectancy -0.1554%, PF 0.641.

Exit sensitivity is not a production change:
- Strict HSLTC 16-bar hold: full sample 27 trades, 3 TP1, 7 SL, 17 TIME; expectancy -0.0798%, PF 0.864.
- Same 16-bar scenario in the 9-trade holdout: 2 TP1, 3 SL, 4 TIME; expectancy +0.2503%, PF 1.472. The holdout is too small and the full sample is still negative.
- Adaptive exit rule: 27 trades, 2 TP, 4 SL, 10 early exits and 11 max-hold exits; expectancy -0.1263%, PF 0.752. The 9-trade holdout was also negative (-0.131%, PF 0.754).

No independent engine passed the release gate. The relaxed thresholds do not solve the expectancy problem; extending the holding period is only a hypothesis requiring a larger sample and forward-paper test.

### 120-day validation

PR #70 adds a validated 90/120-day history selector and a 90-minute workflow timeout. Its merge triggered run 50864470746 against the latest main commit. This run is the next required evidence step; no result is assumed until its artifact is uploaded and inspected.
## Gold news and macro calendar
- Official Federal Reserve and BLS RSS endpoints returned HTTP 200 in the publisher smoke checks.
- No qualifying gold-relevant item was present in the last checked window, so the publisher correctly sent zero messages.
- The TRADING_ECONOMICS_API_KEY repository secret is empty. Gold entries therefore fail closed until the user adds it; this prevents XAU/PAXG analysis from bypassing the macro-calendar check.
- Gold-news publishing is additionally blocked by the missing Telegram channel-admin permission described above.

## Replit
The Replit connector returned requires_active_subscription; app discovery was empty and no Replit prototype was created.

## Release decision
NOT approved for public trading-signal publishing. The infrastructure and paper scanner run, but the latest scan found no candidates, prior completed backtests are negative or too small, the expanded top-60 artifact is pending, Telegram channel admin permission is missing, and the gold calendar key is empty. Exchange order execution remains disabled.


## Verified addendum — 28 December 2026 (latest inspected main workflow)

Latest inspected market-scan workflow: run 52286491263 (run #1401), completed successfully. Unit tests, Ruff undefined-name check, read-only exchange smoke test, live XRPUSDT probe, paper monitor, D1 panel sync, and artifact upload all completed successfully. The successful infrastructure run is not a strategy release approval.

- Telegram bot identity was verified as @Gold_signal_Hai_Bot (ID 9135366542), and destination identity as @Hamir_Ai_signal (ID -1004323412269). Telegram getChatMember returned “member list is inaccessible”; the workflow fallback allowed the publisher preflight to proceed, but actual channel posting permission remains unproven because no approved trading signal was published. The signal-publishing step was skipped on this push-triggered run. Official gold-news feeds (Federal Reserve, BLS, BEA) returned HTTP 200; zero qualifying gold-relevant notices were found and zero news messages were sent.
- The latest 60-symbol paper scan completed with zero strategy candidates and zero new paper records. No candle/analysis errors, stale candles, order-book errors, quote refresh failures, or final-entry rejections were reported. The diagnostic summary recorded 58 evaluations each for SP2L 15m and 30m, but zero adaptive valid candidates. This is not a historical performance result for SP2L.
- The synced paper ledger contained 128 records: 80 closed and 48 open overall; 16 positive and 64 negative closed records, mean net return -0.4424% per trade across the aggregate ledger. This aggregate mixes engines and must not be presented as a single strategy win rate.
- Super-Risky paper ledger: 64 closed (14 TP, 50 SL), 13 open, mean net return -0.3182%; it remains out of live release. Magic Cat shadow ledger: 14 closed and 35 open, mean net return -0.9804% for the closed shadow records; the sample is not sufficient for promotion. Baseline live ledger: 2 closed (1 TP, 1 SL), mean net return -0.6537%; far too small for an edge claim.
- SP2L standalone historical-validation PR #133 was merged, but the associated strategy-backtest workflow run #120 (ID 52261655461) was cancelled. No SP2L historical metrics or OOS approval can therefore be claimed from that run. The separate Super-Risky historical-validation run #84 (ID 52261655396) was also cancelled.
- Paper monitor published zero channel outcome replies and zero live-trade advice replies in this cycle. The Worker/D1 panel sync succeeded and synchronized 128 records.

Release decision remains NOT APPROVED. Keep all public trading-signal engine gates closed until actual channel posting permission is proven, independent cost-aware chronological validation completes, and forward-paper evidence supports promotion. No exchange execution is enabled.




## 28 December 2026 — eight-item audit and no-signal/channel root cause

1. **Independent Sweep-Reclaim, Momentum Breakout and SP2L selection:** these remain research/paper families, not approved live alternatives. The private panel scan path was changed to optionally return clearly labelled PAPER ONLY candidates; channel and scheduled scans keep the default fail-closed behavior.
2. **Historical/OOS and forward paper validation:** the prior SP2L historical workflow run was cancelled before a report was produced. Super-Risky validation run 52261655396 was cancelled while its long backtest was running; the stop-audit then failed because it attempted to parse an empty report. The job was re-queued as a new attempt (job 161707155755), currently in progress at the latest check. The Super-Risky workflow was corrected to preserve active historical runs and skip stop-audit safely when JSON is empty or incomplete.
3. **Independent gold validation:** not yet passed. Gold remains separately gated; the latest scan had no qualifying gold news item and no public gold signal.
4. **Super-Risky after costs/slippage:** current forward paper ledger is negative (64 closed: 14 TP, 50 SL; mean net -0.3182%). No live release. Historical run must finish and its stop audit must be inspected.
5. **Per-engine release gates:** all source-controlled engine approvals remain false. This is the immediate reason no engine can publish an approved trading signal. Runtime secrets alone cannot override source approval.
6. **Magic Cat dependency on sweep + FVG:** the current primary evaluator still requires sweep, displacement, FVG retest and post-sweep BOS. SP2L and other candidates are not yet validated replacements. No thresholds were loosened just to inflate signal count.
7. **Publisher configuration and channel permission:** fixed the in-process publisher helper so Super-Risky is included in its master enablement check. The destination identity was verified previously, but Telegram's member-list response was inaccessible; actual post permission is still not proven by a successful real message. The publisher must remain gated until strategy approval and a successful send receipt.
8. **TP/SL and result tracking:** paper ledger/D1 synchronization previously succeeded with 128 records. Last inspected cycle sent zero channel outcome replies and zero trade-advice replies. The end-to-end live channel result path is therefore not verified.

**No-signal diagnosis:** there are two separate blockers, not one. First, the production Magic Cat evaluator is structurally narrow (sweep → displacement → FVG reclaim → BOS) and the latest 60-symbol scan found zero valid candidates. Second, even a candidate is hidden from the normal signal list unless its engine passes the source-controlled release gate. The private panel path now distinguishes and can show PAPER ONLY candidates without turning them into actionable or public signals. A research candidate count of zero remains a genuine no-setup result, not a reason to bypass risk controls.

**Channel diagnosis:** channel publishing is not simply failing because of a wrong chat ID. The bot and channel identities were previously verified, but source release approvals are false and no approved signal was sent; therefore Telegram's actual send permission has not been proven. Do not send fabricated trading signals as permission tests.




## 28 December 2026 — verified execution after panel/publisher fixes

- Main market-scan run #1416 completed successfully: unit tests, undefined-name check, read-only exchange smoke test, XRP probe, paper monitor, channel identity check, D1 sync and artifact upload all passed. It synchronized 129 paper-ledger records. The latest 60-symbol scan still produced zero eligible signal candidates and zero adaptive candidates. Main rejection reasons: 15m no liquidity sweep in lookback (43), 30m sweep without qualifying displacement (29), 30m displacement without valid FVG (11). SP2L was evaluated on 58 symbols for each of 15m and 30m; no valid candidate was returned. No candle/analysis errors, stale data, quote refresh failures or order-book errors were reported.
- Panel/worker integration run #584/#585/#586/#587 passed; full Python test suite reported 378 passed and Mini App JavaScript syntax validation passed. Cloudflare webhook integration run #317 passed. Deployment run #60 succeeded. Under-20s benchmark run #96 passed: crypto 60-symbol scan 15.568s, gold 2-symbol scan 1.320s, Super-Risky 60-symbol scan 6.502s.
- A one-time informational channel send probe was executed. Telegram verified the configured bot @Gold_signal_Hai_Bot and destination @Hamir_Ai_signal (channel ID -1004323412269), but sendMessage returned: Forbidden: bot is not a member of the channel chat. This is the definitive channel delivery blocker. The bot must be added to the channel as an administrator with Post Messages permission by a channel owner/admin. No trading signal was sent.
- The channel identity workflow now fails closed when getChatMember cannot expose membership: it falls back to getChatAdministrators and only marks the channel ready if the bot is actually an administrator with post permission. This prevents false-ready status and repeated failed publish attempts.
- SP2L historical validation run #125 and Super-Risky historical validation rerun #84 are still pending/in progress respectively at this checkpoint; no historical metrics are claimed. Super-Risky forward paper remains negative: 64 closed, 14 TP, 50 SL, mean net return -0.3182%. Magic Cat shadow: 14 closed, 1 TP, 13 SL, mean net return -0.9804%. Baseline live: 2 closed, 1 TP, 1 SL, mean net return -0.6537%. These are reasons to keep release gates closed.


## 2026-12-28 panel discovery and chart fixes

- Smart discovery now has a direct authenticated Cloudflare endpoint; it ranks a compact liquid-market shortlist from fresh closed 15m candles and returns the selected symbol without waiting for a GitHub Actions scan queue. The client request has a 5.5-second deadline and falls back to the full research discovery path if the quick path times out.
- The selected symbol is highlighted in the existing coin list; the user must explicitly press signal issuance to start full strategy validation.
- Live candlestick panels are now present in crypto analysis, gold, and 5m high-risk modules. Chart retrieval remains read-only and uses TheTrueTrade UDF history.
- Cloudflare integration tests: 42 passed. Panel integration tests: 378 passed.
- A one-time non-trading Telegram channel delivery probe is requested by this commit; its result must be checked before declaring channel delivery operational.


## 2026-12-29 strategy release gate review

Historical artifacts completed and were inspected. No research engine is eligible for live release:

- Primary liquidity-sweep/displacement/FVG-retest baseline: 28 trades; net expectancy -0.1633% per trade; profit factor 0.548; 0 TP1 hits and 27 timeouts under the recorded TP1 scenario. This is insufficient and negative.
- SP2L 15m research: 329 trades; net expectancy -0.1320%; profit factor 0.691; 36.47% win rate. SP2L 30m: 206 trades; net expectancy -0.1811%; profit factor 0.523. Both remain research-only.
- Gold 15m research: PAXG 7 trades, net expectancy -0.0864%, PF 0.449; XAU 9 trades, net expectancy -0.1562%, PF 0.293. Gold remains paper-only.
- Super-Risky 5m: 1,179 trades; net underlying expectancy -0.1732%; PF/CI evidence remains negative; 270 SL, 20 TP and 889 time exits. It remains locked.
- Main strategy artifact contains 28 trades and no data errors, but only 2 baseline forward-paper closes are present in the latest ledger. No release decision can be based on that tiny live-forward sample.

Channel review: latest workflow verified bot identity and destination identity but Telegram's getChatMember response said the member list was inaccessible. A stricter getChatAdministrators fallback was added; a new push-triggered diagnostic probe will test actual post permission. The normal publisher also reported that signal/news publishing was disabled by repository secret configuration in the inspected run. Do not treat identity verification as proof of message delivery.

Release policy remains fail-closed. No threshold was relaxed and no engine was promoted merely to increase signal count.
