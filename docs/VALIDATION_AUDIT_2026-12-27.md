# Hamir Sniper — Validation Audit 2026-12-27

## Decision

**No trading engine is approved for Telegram signal publication.** The source-controlled release policy is fail-closed for crypto, gold and Super-Risky. Runtime environment flags cannot override this decision. The read-only scanner, panel, diagnostics and Paper ledger remain available; no exchange orders are submitted.

## Evidence reviewed

The available 120-day TheTrueTrade report covers 50 eligible contracts. The historical model uses closed-candle decisions, next-bar-open entries, 6 bps fee and 3 bps adverse slippage per side. Historical funding and point-in-time spread are not fully represented, so these results are not sufficient for release even if positive.

| Engine / family | Trades | Net expectancy / trade | Profit factor | Main issue |
|---|---:|---:|---:|---|
| Magic Cat / HSLTC baseline | 29 | -0.1243% | 0.645 | 28 time exits, 0 TP hits, 1 stop |
| Sweep-window variant | 72 | -0.0429% | 0.884 | Still negative after modeled costs |
| Regime router | 1,517 | -0.2032% | 0.516 | 955 time exits, 511 stops |
| Trend-pullback research | 7,536 | -0.1449% | 0.638 | 6,148 time exits, 1,117 stops |
| Range-rejection research | 1,819 | -0.1602% | 0.616 | 871 time exits, 824 stops |
| Gold 15m sweep/reclaim | 3 | -0.6683% | 0.000 | 0 TP hits; sample far too small |
| Super-Risky 5m | 0 | Not estimable | Not estimable | No 5m historical bars in this report |

The baseline's 9-trade chronological holdout was slightly positive (+0.0311% expectancy; PF 1.107), but it is far below the required sample and confidence thresholds. A fixed 0.75R target over 8 bars looked positive in that same 9-trade holdout (+0.3667%; PF 2.167), while its 20-trade in-sample segment was negative (-0.1898%; PF 0.495). This is an unstable, small-sample observation, not a replacement strategy and not permission to change live exits.

The 5m report contained zero bars and zero trades; this is a data/activation gap, not evidence that the Super-Risky strategy works or fails.

## Corrections applied

1. Added `src/hamir_ai/release_policy.py` with source-controlled approvals set to false for all three engines.
2. Telegram bot and scheduled publisher now require both a source-controlled approval and the corresponding runtime environment flag. Setting a GitHub/Cloudflare environment variable to true can no longer bypass a failed research review.
3. Added regression tests proving crypto, gold and Super-Risky remain blocked even when all runtime flags are true, and that the publisher does not start a scan under that condition.
4. Quarantine the historically negative EMA20 trend-pullback and range-edge rejection families from the active shadow router; retain them only in offline research/backtests. The active router now evaluates sweep-reclaim and momentum expansion in trend/range regimes.\n5. Informational gold-news publishing remains a separate path and does not imply a gold trading signal is approved.

## Keep, replace, or remove

- **Magic Cat:** retain the original price-action detector for controlled research only; do not publish it. The relaxed and sweep-window variants did not establish a positive edge.
- **Regime router, trend-pullback and range-rejection:** do not promote. Their pooled net results are negative; they remain isolated research diagnostics rather than production fallbacks.
- **Gold:** retain the independent technical/news infrastructure for research and informational notices, but keep trading signals blocked. Three trades cannot validate the engine.
- **Super-Risky:** keep disconnected from publishing. No valid 5m sample and no verified position-notional-specific MMR/leverage tier means no leverage recommendation or signal release.

## Next evidence required

- A repaired and completed TheTrueTrade 5m historical-data run, with explicit bar counts and data-quality checks.
- At least 100 completed, non-overlapping OOS trades, at least three chronological folds with 25 trades each, positive net expectancy after venue fees, spread, slippage and funding, PF above 1.20, positive expectancy in at least two folds, and a positive lower 95% block-bootstrap confidence bound.
- Positive results under +25% friction stress and no excessive dependence on one symbol.
- Prospective TheTrueTrade Paper-forward evidence, including quote freshness, entry drift, stop-gap and duplicate-publication audits.

Until those checks pass, the correct behavior is to keep trading publication locked rather than manufacture a replacement or loosen filters to increase signal count.


## Post-audit operational corrections

- Paper trades now persist their timeframe and advance only on matching closed candles. The uniqueness key includes timeframe, preventing simultaneous 15m/30m records from colliding.
- Legacy 30m records are reopened and replayed using 30m candles because prior TIME outcomes may have counted 15m bars. Legacy 15m panel identifiers remain compatible; 30m identifiers carry a timeframe suffix so D1 restore can distinguish them.
- All legacy 30m D1 records without a timeframe-aware identifier are normalized for one-time replay. New timeframe-suffixed 30m records are preserved during subsequent restores.
- Production scanning has a source-controlled release lock. The historically negative EMA20 pullback and range-edge families are excluded from the revised research router; the remaining sweep-reclaim and momentum families remain offline/shadow research only and are not user-facing signals.
- Unapproved candidates may be recorded privately in Paper, but are filtered from actionable panel results and channel publication.
