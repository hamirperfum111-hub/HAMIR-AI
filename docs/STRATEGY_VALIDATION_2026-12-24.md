# Hamir Sniper — 24 December 2026 validation report

Repository: hamirperfum111-hub/HAMIR-AI  
Historical source: https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/51391823203  
Artifact: hamir-sniper-strategy-backtest-51391823203  
Generated: 2026-12-23 17:16:22 UTC  
Mode: read-only TheTrueTrade historical paper backtest; no exchange orders.

## Executive decision

**HSLTC-1.0 remains research-only. Do not unlock Telegram signal publication.** The 120-day run completed with 32 baseline trades, negative net expectancy and a confidence interval crossing zero. It does not satisfy the minimum OOS sample, three-fold, funding, friction-stress or prospective paper-forward requirements.

## Baseline results

| Measure | Result |
|---|---:|
| Requested history | 120 days |
| Eligible / backtested symbols | 57 / 57 |
| Closed-candle evaluations | 550,766 |
| Completed baseline trades | 32 |
| 15m / 30m trades | 31 / 1 |
| Long / short | 15 / 17 |
| TP1 / TP2 / TP3 hits (4-bar baseline) | 0 / 0 / 0 |
| Stops / time exits | 1 / 31 |
| Profitable time exits included in win rate | 43.75% |
| Net expectancy per trade | -0.1061% |
| Profit factor | 0.684 |
| Sequential-trade drawdown proxy | 5.281% |
| 7-day block-bootstrap 95% CI | [-0.32904%, +0.09636%] |

The interval includes zero and the point estimate is negative. The 95% interval is descriptive and does not correct for strategy selection, omitted funding, survivorship or portfolio concurrency.

## Chronological and OOS evidence

The chronological 70/30 split produced 22 in-sample and only 10 latest-period OOS trades.

| Segment | Trades | Net expectancy / trade | Profit factor |
|---|---:|---:|---:|
| Calendar segment 1 | 8 | -0.1249% | 0.645 |
| Calendar segment 2 | 11 | -0.0959% | 0.690 |
| Calendar segment 3 | 13 | -0.1032% | 0.703 |
| In-sample 70% | 22 | -0.1848% | 0.506 |
| Latest 30% OOS | 10 | +0.0672% | 1.268 |

The OOS point estimate is positive but based on 10 trades; the bootstrap correctly marks its confidence interval as insufficient. The three descriptive calendar segments are all negative. These segments are not independent walk-forward folds and do not satisfy the approval requirement of three OOS folds with at least 25 trades each.

## Exit-horizon diagnostics

The 4-bar default is visibly short for the current structural targets: it produced no target hits. Longer holding scenarios improve some metrics but do not yet justify a production change.

| Max hold | TP1 net expectancy / PF | TP2 net expectancy / PF | TP3 net expectancy / PF |
|---|---:|---:|---:|
| 4 bars | -0.1061% / 0.684 | -0.1061% / 0.684 | -0.1061% / 0.684 |
| 8 bars | -0.0826% / 0.805 | -0.0826% / 0.805 | -0.0826% / 0.805 |
| 12 bars | -0.1185% / 0.750 | -0.0615% / 0.870 | -0.0115% / 0.976 |
| 16 bars | -0.0791% / 0.864 | +0.0091% / 1.016 | +0.1013% / 1.174 |

The 16-bar TP3 scenario is exploratory: 32 trades only, with 22 in-sample trades (+0.0452%, PF 1.072) and 10 OOS trades (+0.2247%, PF 1.471). It does not meet the overall PF >1.20 gate, lacks a dedicated confidence interval and friction-stress proof, and excludes historical funding. It must remain research-only. Do not silently change the live holding rule based on this small sample.

**Root-cause clue:** TP1 sat at a median 1.46R from entry (range 1.42R–2.43R). During the baseline four-bar observation window, only 1 of 32 trades reached a favorable excursion of at least 1R. This helps explain why none reached the current structural targets before the four-bar timeout. The 8/12/16-bar scenarios are useful follow-up hypotheses, but extending time alone is not validated alpha.

Timeout attribution: 31 baseline time exits comprised 14 profitable time exits, 6 adverse-pressure/no-follow-through, 5 no-follow-through, 5 mixed-price-action, and 1 partial-favorable-progress case. These are diagnostic labels only, not a validated new exit rule.

## Alternative engines — rejected for now

| Research branch | Trades | Net expectancy / trade | PF | Latest 30% OOS expectancy |
|---|---:|---:|---:|---:|
| Regime router (trend/range/transition) | 1,613 | -0.2271% | 0.480 | -0.2411% |
| Modular EMA20 trend pullback | 8,125 | -0.1392% | 0.648 | -0.1456% |
| Range-edge rejection | 1,909 | -0.1752% | 0.588 | -0.2220% |
| Structure pullback | 1,448 | -0.2264% | 0.572 | -0.2729% |
| Relaxed HSLTC | 35 | -0.0554% | 0.828 | -0.0621% |

These branches create substantially more trades in some cases, but their net expectancy and bootstrap intervals remain negative. More signals or looser filters are not a solution by themselves. None is promoted to the live publisher.

## 5-minute research

The 5m branch was **disabled** in this run: zero 5m bars were requested and there are no 5m trades or metrics. This is not a negative result about 5m; it is an unrun experiment. The 5m detector remains research-only and cannot create or publish signals.

## Data, execution and accounting limitations

- Historical cost assumptions: 6 bps fee per side and 3 bps adverse slippage per side.
- Returns are unleveraged price-return approximations.
- Historical funding is excluded because complete 120-day TheTrueTrade settlement coverage has not been verified.
- Historical spread is not included in this backtest's full return simulation; live entry checks separately validate current bid/ask, freshness, spread and drift.
- Cross-symbol concurrency, portfolio sizing, margin and liquidation are not modeled.
- Same-bar stop/target collisions are conservatively stop-first; incomplete forward windows are censored.
- The 57 eligible contracts were all backtested; no eligible symbol was omitted for missing history in this run.

## Next validation work

1. Keep HSLTC-1.0 frozen and the Telegram approval lock enabled.
2. Run the separate 5m workflow input explicitly (research_5m=true) and inspect coverage, trade count, costs and chronological OOS results. Until then, label it untested.
3. Pre-register a new later holdout for 8/12/16-bar exits and report all tested cells, not only the best one. Include 25% friction stress and symbol/regime concentration.
4. Verify or reconstruct actual historical TheTrueTrade funding settlements and include them before any profitability claim.
5. Continue TheTrueTrade forward-paper logging with quote, spread, entry drift, fees, funding, exit and reason.
6. Keep Telegram publication disabled until all frozen acceptance criteria pass and the channel bot's administrator/posting permission is confirmed.

No live trading or exchange order execution is enabled.
