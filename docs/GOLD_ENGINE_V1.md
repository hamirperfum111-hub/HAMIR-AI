# Hamir Sniper Gold Engine — Research Specification v1

Status: existing gold macro/news plumbing is present; this document defines a separate gold-only strategy track. Strategy release remains gated pending tests.
Instrument: only the verified TheTrueTrade gold contract(s), each symbol independently mapped. Never assume XAUUSDT and PAXGUSDT are equivalent or interchangeable.

## Separation
- Gold has its own symbol map, session clock, news calendar, volatility model, signal template, paper ledger and approval gate.
- No crypto HSLTC or super-risky signal logic is reused as a gold direction rule.
- Official macro/news messages are informational; news alone never produces LONG/SHORT.

## Market model
- 15m structure is the primary setup context; 5m is entry timing; 1h is broad context only and may be neutral or opposite during a local reversal.
- EMA200 is context only, not a hard direction veto. A local setup must show a sweep/reclaim or break/retest and a confirmed 5m execution trigger.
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
- Backtest 5m/15m with point-in-time news timestamps and no post-release leakage.
- Evaluate pre-event, release, post-event and ordinary sessions separately; include spread, fees, slippage and funding where applicable.
- Report event-type and session breakdown, MAE/MFE, stop-outs, time exits, net expectancy and block-bootstrap CI.
- Paper-forward on TheTrueTrade, with separate gold ledger and channel format before approval.

## Current implementation notes
- Existing `gold_news_publisher.py` fetches official Fed/BLS/BEA RSS and optional Trading Economics calendar. It sends informational notices only and deduplicates messages.
- Existing publisher formats XAUUSDT/PAXGUSDT differently from crypto signals, but the strategy evaluator and contract identity must be audited before enabling any gold trade signals.
- Existing calendar display uses Tehran time; all internal event timestamps must remain timezone-aware UTC.
