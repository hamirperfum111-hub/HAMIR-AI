# Hamir Sniper — current validation and operational evidence

**Snapshot date:** 2026-12-21 UTC  
**Repository:** [HAMIR-AI](https://github.com/hamirperfum111-hub/HAMIR-AI)

## Current verified system status

- The scheduled market-scan workflow runs every 15 minutes.
- Latest successful scan: [run 50828826154](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50828826154). It retrieved 71 contracts, successfully read 60 order books, and evaluated 57 spread-eligible symbols.
- The scan had zero order-book errors, stale candles, quote-refresh failures, invalid final quotes, wide final spreads, or entry rejections. It found **zero strategy candidates**, created no paper records, and published no signal.
- The same run's forward-paper artifact reported 0 open, 0 TP, 0 SL, 0 TIME, and no closed trades.
- Cloudflare Worker deployment and Telegram webhook registration passed in [run 50778889244](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50778889244). This verifies deployment and webhook registration, not a complete user interaction from every Telegram account.
- The Telegram Mini App is deployed from `webapp/`. Aurora/Snowa support was added to that deployed directory in PR #42; its pull-request tests passed and the merge triggered a new Pages deployment. Verify that deployment before treating the visual update as live.

## Latest completed historical backtest

Source: [run 50820182832](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50820182832), artifact generated 2026-12-21 14:26 UTC. This run covered **11 symbols**, not 60.

Assumptions: 15m decision close; only closed 30m/1h context; next 15m open with adverse slippage; 6 bps fee and 3 bps slippage per side; four 15m bars maximum holding; stop-first same-bar handling; funding excluded; cross-symbol concurrency, margin and portfolio sizing not modeled.

| Engine / scenario | Trades | TP1 | SL | TIME | Net expectancy / trade | PF |
|---|---:|---:|---:|---:|---:|---:|
| Production HSLTC baseline | 2 | 0 | 0 | 2 | -0.0718% | 0.708 |
| 15m structure-pullback research | 196 | 11 | 47 | 138 | -0.2976% | 0.472 |
| 5m impulse research | 39 | 8 | 22 | 9 | -0.2386% | 0.616 |

The production sample is far too small to estimate an edge. Both research engines were negative on the full sample and remain research-only.

## Expanded-universe backtest

The selector now requests up to the top 60 eligible contracts after order-book and spread filters. [Run 50826309075](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50826309075) was processing its historical data step at the last status check and had no artifact. [Run 50829623841](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50829623841) remained pending behind the serialized strategy-backtest concurrency group. Do not claim a 60-symbol result until an artifact reports actual `universe_coverage.symbols_backtested`.

## Release decision

**NOT APPROVED for public signal publication.** The completed baseline had only two trades and negative net expectancy; the research alternatives were negative on their full samples; the forward-paper ledger had no candidate sample.

Required before opening the public signal gate:
1. Complete the expanded-universe report and verify actual coverage, data errors and per-symbol results.
2. Develop independent setup engines and route them only by a causal, testable regime classifier.
3. Compare engines with identical data, fees, slippage, funding assumptions and entry/exit conventions.
4. Use rolling walk-forward plus a final untouched chronological holdout; declare sample and risk thresholds before inspecting results.
5. Forward-paper test accepted candidates with persistent deduplication, fresh bid/ask checks, and complete TP/SL/TIME outcome tracking.
6. Verify no-lookahead, entry freshness, spread, drift, target ordering and conflict handling.
7. Only then consider enabling channel publication. Exchange order execution remains disabled for this project scope.

## Operational boundary

A green infrastructure workflow is not evidence that the strategy is profitable or that public signals are enabled. Scheduled paper checks are active, but the latest scan produced no candidate and therefore no paper trade.
