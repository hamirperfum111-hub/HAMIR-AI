# Hamir Sniper Gold Engine — Research Specification v1

Status: existing gold macro/news plumbing is present; this document defines a separate gold-only strategy track. Strategy release remains gated pending tests.
Instrument: only the verified TheTrueTrade gold contract(s), each symbol independently mapped. Never assume XAUUSDT and PAXGUSDT are equivalent or interchangeable.

## Separation
- Gold has its own symbol map, session clock, news calendar, volatility model, signal template, paper ledger and approval gate.
- No crypto HSLTC or super-risky signal logic is reused as a gold direction rule.
- Official macro/news messages are informational; news alone never produces LONG/SHORT.

## Market model
- Current v1 signal engine and historical test use closed 15m structure only; 5m entry refinement is a later stage and is not yet active. 1h is broad context only and may be neutral or opposite during a local reversal.
- EMA200 is context only, not a hard direction veto. Current v1 evaluator requires a 15m sweep/reclaim and a close beyond the preceding two-bar micro structure; a separate 5m execution refinement is not yet implemented.
- ATR(14) sets the stop buffer and normalizes volatility; stop beyond the actual local swing/sweep invalidation. One structural TP1/2/3 may be evaluated separately during research; no fixed percentage targets.
- Gold has distinct session/liquidity diagnostics: Asia, London, New York and overlap; all event/session times must be timezone-aware and presented in Iran time for this user, while retaining UTC internally.
- If the mapped TheTrueTrade gold market is stale, spread is wide, book is invalid, or the contract mapping is uncertain, no candidate.

## News risk engine
- Priority sources: Federal Reserve releases/FOMC, BLS CPI/employment/PPI, BEA GDP/PCE, US Treasury yields, CME economic calendar; optionally World Gold Council context for structural drivers.
- Store event time in UTC, convert for user display to Asia/Tehran. Verify event title, country, importance, actual/forecast/previous and canonical source URL.
- Pre-event quiet window and post-release volatility pause are configuration values to be calibrated by event class using TheTrueTrade data; no guessed universal fixed window. During pause, block new gold entries, not existing risk alerts.
- News impact is not mapped mechanically to gold direction. Require observed reaction in XAU, USD and rates/yields before directional inference.
- Deduplicate by stable event ID and phase; rate-limit channel messages; do not flood on first enablement. If feeds fail, label data unavailable rather than infer no news.

## Required validation
- Confirm exact exchange contract specs, tick/lot sizes, margin tiers, quote and candle continuity.
- Current v1 technical engine is backtested on 15m with next-bar execution and conservative fees/slippage. A separate 5m entry refinement requires its own historical run. Apply point-in-time news timestamps only when a reliable archived calendar is available; no post-release leakage.
- Evaluate pre-event, release, post-event and ordinary sessions separately; include spread, fees, slippage and funding where applicable.
- Report event-type and session breakdown, MAE/MFE, stop-outs, time exits, net expectancy and block-bootstrap CI.
- Paper-forward on TheTrueTrade, with separate gold ledger and channel format before approval.

## Current implementation notes
- Existing `gold_news_publisher.py` fetches official Fed/BLS/BEA RSS and optional Trading Economics calendar. It sends informational notices only and deduplicates messages.
- A separate `evaluate_gold_15m` sweep/reclaim evaluator is now wired to the gold scan path; it does not call crypto HSLTC. Its historical report deliberately excludes the macro overlay because point-in-time news history is not yet archived.
- Existing calendar display uses Tehran time; all internal event timestamps must remain timezone-aware UTC.

## Independent Telegram release control

- Gold signal release has its own `TELEGRAM_GOLD_STRATEGY_APPROVED` gate.
- Crypto HSLTC retains the existing `TELEGRAM_STRATEGY_APPROVED` gate.
- Super-Risky reserves `TELEGRAM_SUPER_RISKY_APPROVED`, but remains disconnected from the publisher until its own historical and forward-paper acceptance.
- The master `TELEGRAM_PUBLISH_ENABLED` switch remains required for all signal publication.
- Official gold news notices are a separate informational stream and do not require a gold trading-strategy approval; they never become directional signals by themselves.

## Research review note

The 2025 preprint *Forecast-to-Fill: Benchmark-Neutral Alpha and Billion-Dollar Capacity in Gold Futures* ([arXiv:2511.08571](https://arxiv.org/abs/2511.08571)) uses daily COMEX GC futures, next-day close fills, a long-only trend/momentum model and leverage capped at 2x. Its reported metrics are not evidence for a 15m/5m TheTrueTrade strategy and are not copied into this engine. The useful transferable idea is the research discipline: point-in-time signals, executable fills, explicit friction and strict walk-forward tests.


## December 27, 2026 validation updates

- Gold price-action detection runs independent 15m primary and 30m fallback evaluations.
- The technical evaluator requires 100 contiguous bars on its execution timeframe; 1h is optional descriptive context and does not veto a local structure setup.
- A fresh high-impact news event still requires the separate macro price-reaction confirmation path; missing 200h macro confirmation cannot be bypassed by the technical fallback.
- Trend-pullback/range-edge alternatives are tracked in an isolated gold shadow-paper bucket and are not publishable until their own chronological OOS gates pass.
- Gold entry guidance selects MARKET only when top-of-book spread is at or below 2 bps. Above that, but within the scanner's safety spread ceiling, it emits a price-capped marketable LIMIT at best ask (LONG) or best bid (SHORT). This is not a resting passive limit; it caps execution price. No order is executed by the bot.
- The report records timeframe-specific rejection reasons, spread, order type and price.
