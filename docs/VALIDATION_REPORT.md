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

### Enhanced research run

Run 50843729901 is processing the same eligible universe with PR #60's isolated relaxed-HSLTC profile, adaptive time-exit reporting and separate GOLD/SILVER grouping, plus PR #63's per-request semaphore (three in-flight history requests), 500ms request pacing and 60-minute timeout. Its artifact is not yet available.

## Gold news and macro calendar
- Official Federal Reserve and BLS RSS endpoints returned HTTP 200 in the publisher smoke checks.
- No qualifying gold-relevant item was present in the last checked window, so the publisher correctly sent zero messages.
- The TRADING_ECONOMICS_API_KEY repository secret is empty. Gold entries therefore fail closed until the user adds it; this prevents XAU/PAXG analysis from bypassing the macro-calendar check.
- Gold-news publishing is additionally blocked by the missing Telegram channel-admin permission described above.

## Replit
The Replit connector returned requires_active_subscription; app discovery was empty and no Replit prototype was created.

## Release decision
NOT approved for public trading-signal publishing. The infrastructure and paper scanner run, but the latest scan found no candidates, prior completed backtests are negative or too small, the expanded top-60 artifact is pending, Telegram channel admin permission is missing, and the gold calendar key is empty. Exchange order execution remains disabled.