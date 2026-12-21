# Hamir Sniper — validation report

Snapshot: 21 December 2026. Only verified workflow results and artifacts are reported here.

## Infrastructure and Mini App
- Cloudflare Worker and D1 deployments have succeeded.
- Telegram webhook registration and webhook path verification succeed.
- The Mini App is deployed from webapp/; Aurora is default and Snowa remains selectable.
- The signal chart shows Entry, SL, TP1, TP2 and TP3.
- PR #57 adds a provisional current candle for chart display only. Closed bars remain separate and are the only candles used for strategy/backtest decisions.
- Deployment run 50841383754 passed the authenticated candle smoke test: 80 closed BTCUSDT 15m candles, zero gaps.

## Telegram channel publishing
- The public channel target is @Hamir_Ai_signal.
- Deployment run 50841383754 deployed the Worker, registered the webhook and passed the candle API smoke test.
- The read-only getChatMember check reports member list is inaccessible; bot channel-admin/posting permission is therefore NOT verified.
- PR #65 adds a preflight: gold-news and signal publishing are skipped until the bot is an administrator/creator with posting permission. The Worker deployment and paper scan remain operational.
- Required user action: add @Gold_signal_Hai_Bot as channel administrator with permission to post in @Hamir_Ai_signal.
- Public trading-signal approval remains locked independently of channel permission.

## Latest scheduled paper scan
Run 50839384754 completed successfully:
- 71 TheTrueTrade contracts returned.
- 60 order books usable.
- 55 symbols passed spread eligibility and were evaluated.
- Zero order-book errors, stale candles, quote-refresh failures or final-entry rejections.
- Zero strategy candidates and zero paper trades.
- Main rejection families: 30m sweep without qualifying displacement (33), 15m displacement without valid FVG (29), 15m sweep without qualifying displacement (9), no 15m liquidity sweep (6), and 30m FVG without current midpoint rejection (6).

This points to setup criteria, not a market-data outage. The scanner must not invent a signal to increase frequency.

## Strategy evidence
Latest completed 90-day artifact, run 50820182832, covered 11 eligible symbols, not 60. Assumptions included 6 bps fee and 3 bps slippage per side, next-bar-open entries, 15m decision close, four-bar maximum hold, funding excluded and stop-first same-bar handling.

| Engine | Trades | TP1 | SL | TIME | Net expectancy | PF |
|---|---:|---:|---:|---:|---:|---:|
| Sweep + displacement + FVG | 2 | 0 | 0 | 2 | -0.0718% | 0.708 |
| 15m structure pullback research | 196 | 11 | 47 | 138 | -0.2976% | 0.472 |
| 5m impulse research | 39 | 8 | 22 | 9 | -0.2386% | 0.616 |

These samples do not establish a profitable edge. The 5m and structure-pullback engines remain research-only.

Canonical expanded-universe run 50837455521 was still processing its historical-data/backtest step at the last status check; no artifact was available. PR #63 proposes limiting each backtest run to three in-flight history requests and a 500ms request-start interval; it remains a draft pending the current run.

PR #60 adds an isolated relaxed-HSLTC sensitivity profile (0.65 ATR displacement / 0.40 FVG reclaim). Production defaults remain 0.80 ATR / 0.50 reclaim. It is draft and has no historical result yet.

## Gold news and macro calendar
- Official Federal Reserve and BLS RSS endpoints returned HTTP 200 in the publisher smoke checks.
- No qualifying gold-relevant item was present in the last checked window, so the publisher correctly sent zero messages.
- The TRADING_ECONOMICS_API_KEY repository secret is empty. Gold entries therefore fail closed until the user adds it; this prevents XAU/PAXG analysis from bypassing the macro-calendar check.
- Gold-news publishing is additionally blocked by the missing Telegram channel-admin permission described above.

## Replit
The Replit connector returned requires_active_subscription; app discovery was empty and no Replit prototype was created.

## Release decision
NOT approved for public trading-signal publishing. The infrastructure and paper scanner run, but the latest scan found no candidates, prior completed backtests are negative or too small, the expanded top-60 artifact is pending, Telegram channel admin permission is missing, and the gold calendar key is empty. Exchange order execution remains disabled.