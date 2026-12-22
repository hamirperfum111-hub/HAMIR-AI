# Hamir Sniper — 120-day validation and external research update

Snapshot: 22 December 2026  
Evidence source: GitHub Actions run [50866604511](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50866604511), artifact `hamir-sniper-strategy-backtest-50866604511`, generated 2026-12-21 18:14:41 UTC.  
Code revision: `f9f25143895a624d5098d9afb5d4bfbed85e85d6`.

## Release decision

**No strategy is promoted to public signal publishing.** The exchange integration remains read-only. Signal publishing and real order execution remain disabled. The positive fixed-R sensitivity cells below are research observations, not permission to change production exits.

## 120-day universe and assumptions

- Top-volume contracts requested: 60.
- Contracts passing order-book and spread eligibility: 57.
- Symbols backtested: 57; eligible symbols omitted: 0.
- Historical fetch errors: 0.
- Entry: next 15-minute candle open with adverse entry slippage.
- Decision: 15-minute close; only already-closed 30-minute and 1-hour candles visible.
- Costs: 6 bps fee and 3 bps adverse slippage per side.
- Same-bar stop/target ambiguity: stop first.
- Funding excluded; no cross-symbol portfolio concurrency or margin model.
- Drawdown is a sequential-trade proxy, not portfolio drawdown.

## Baseline outcome

| Measure | Result |
|---|---:|
| Trades | 36 |
| TP1 | 0 |
| SL | 1 |
| TIME | 35 |
| Net expectancy per trade | -0.1318% |
| Profit factor | 0.622 |
| Win rate | 38.89% |

Chronological split groups simultaneous signal timestamps and assigns the first 70% to in-sample and latest 30% to out-of-sample:

| Segment | Trades | TP1 | SL | TIME | Net expectancy | PF |
|---|---:|---:|---:|---:|---:|---:|
| In-sample | 25 | 0 | 0 | 25 | -0.2149% | 0.437 |
| Out-of-sample | 11 | 0 | 1 | 10 | +0.0569% | 1.209 |

The holdout contains only 11 trades. Its modest positive baseline result is too small to establish an edge, especially with no TP1 hits and funding excluded.

## Exit sensitivity — research only

A grid of independent full-exit fixed-R targets was evaluated over 4, 8, 12 and 16 bars. The strongest full-sample cell was 0.75R over 16 bars:

- Full sample: 36 trades, 15 target hits, 6 stops, 15 time exits; net expectancy +0.1042%, PF 1.246.
- In-sample: 25 trades; net expectancy -0.0764%, PF 0.845.
- Out-of-sample: 11 trades, 7 target hits, 2 stops, 2 time exits; net expectancy +0.5146%, PF 2.934.

This is **not a production recommendation**. The in-sample result is negative, the out-of-sample count is only 11, and many horizon/target combinations were examined on the same chronological holdout. The grid creates selection-bias risk. A new untouched period and durable forward-paper evidence are required before considering any exit change.

## Independent engine comparison

| Engine | Full trades | Full net expectancy | Full PF | OOS trades | OOS net expectancy | OOS PF |
|---|---:|---:|---:|---:|---:|---:|
| Relaxed HSLTC | 38 | -0.1388% | 0.596 | 12 | -0.0607% | 0.833 |
| Structure Pullback | 1,459 | -0.2239% | 0.578 | 469 | -0.2957% | 0.447 |
| Range Rejection | 1,976 | -0.1702% | 0.595 | 660 | -0.2165% | 0.517 |
| 5m Impulse | disabled | — | — | 0 | not estimable | — |

None passes the promotion gate. Higher trade count did not translate into positive net expectancy.

## Trend-detection audit

Combined directional accuracy over the next four closed 1-hour candles:

| Asset group | Accuracy |
|---|---:|
| Altcoins | 44.40% |
| Major coins | 40.43% |
| Memecoins | 43.27% |
| Gold | 27.05% |
| Silver | 35.14% |

These results do not support EMA/structure consensus as a standalone directional engine. Higher-timeframe context may remain descriptive, but it must not automatically veto a separately valid 15m/30m setup.

## Latest scheduled live scan

Run [51002532515](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/51002532515) completed successfully on 22 December 2026:

- 71 contracts returned; 60 usable order books; 57 spread-eligible symbols evaluated.
- Zero order-book errors, stale candles, quote-refresh failures, invalid quotes, wide final spreads or entry rejections.
- Zero strategy candidates and zero paper records.
- Main rejection families: 15m sweep without qualifying displacement (31), 30m FVG without current midpoint rejection (20), 15m FVG without current midpoint rejection (14), and missing 30m liquidity sweep (14).

The scan path and market-data checks completed; the strategy found no setup meeting its current definition. Do not force a signal merely to increase frequency.

## Forward-paper and deployment limitations

The latest paper artifact has zero open or closed records. The GitHub Actions SQLite file is runner-local and cache-backed; the worker sync writes snapshots to Cloudflare D1, but the current monitor does not restore D1 records into SQLite before the next scan. Therefore this is not yet a fully durable, independently continuous forward-paper ledger. Add a verified D1-to-monitor restore path or a durable persistent host volume before treating the forward report as a release-quality sample.

Telegram channel preflight returned: `Bad Request: member list is inaccessible`. Publishing was correctly skipped. Required user-side step: add `@Gold_signal_Hai_Bot` as an administrator with permission to post in `@Hamir_Ai_signal`. Public signal approval remains a separate locked gate.

Replit app discovery returned no editable apps; prior connector response was `requires_active_subscription`. No Replit app was modified or published.

## External research synthesis

1. **Execution realism and funding alignment.** Deng, *AutoQuant: An Auditable Expert-System Framework for Execution-Constrained Auto-Tuning in Cryptocurrency Perpetual Futures* (arXiv:2512.22476, 2025; updated 2026). The study finds that fee-only and zero-cost backtests materially inflate performance relative to configurations including funding and slippage, and that double screening does not eliminate residual overfitting. Its practical implication for Hamir Sniper is to add timestamp-aligned realized funding costs and stress scenarios before strategy selection, and to keep optimization separate from the final untouched holdout. [Paper](https://arxiv.org/abs/2512.22476)

2. **Do not add naive 15m mean reversion.** *Short-horizon mean reversion in cryptocurrency markets: a matched cross-market measurement* (arXiv:2608.21888, 2026) reports a measurable 15-minute reversal pattern, but gross edge peaks near 1.3 bps per trade against a 5 bps round-trip benchmark cost. The signal is statistically detectable but not shown to clear that cost hurdle. Decision: no standalone fade-the-last-candle engine. [Paper](https://arxiv.org/abs/2608.21888)

3. **Order flow should initially be an execution-quality feature, not a 15m direction vote.** *Explainable Patterns in Cryptocurrency Microstructure* (arXiv:2602.00776, 2026) studies 1-second Binance perpetual order books and trades. Its horizon and venue differ from Hamir's 15m/30m TheTrueTrade setup, so its findings do not validate a directional signal here. Candidate use is limited to spread/depth/imbalance-based execution-quality research, with local out-of-sample validation. [Paper](https://arxiv.org/abs/2602.00776)

4. **Intraday predictability needs a tradability test.** *Structural Limits of OHLCV-Based Intraday Momentum Signals in MNQ Futures* (arXiv:2605.04004, 2026) found that none of 14 tested signal families passed all its out-of-sample net-return, per-fold sample, cost and stability criteria. This is a different instrument, so it is methodological evidence rather than direct crypto evidence. It supports requiring a minimum sample per fold and stability across periods, not simply positive aggregate PnL. [Paper](https://arxiv.org/abs/2605.04004)

5. **Quarter-hour seasonality is not a ready-made 15m trade.** *The Quarter-Hour Effect: Periodic Algorithmic Trading and Return Predictability in Cryptocurrency Futures* (arXiv:2607.09426, 2026) finds quarter-hour opening return predictability in a 10-second measurement design and order-imbalance effects over multi-hour horizons. It does not establish a profitable 15m/30m TheTrueTrade setup. Decision: do not convert the clock-time effect into a signal without synchronized trade-level data and a separate costed test. [Paper](https://arxiv.org/abs/2607.09426)

## Next engineering priorities

1. Add TheTrueTrade realized funding history to the historical simulator with strict point-in-time alignment; report funding-inclusive net returns and adverse funding stress.
2. Add durable D1-to-paper-ledger restore before each monitor scan, preserve last processed candle timestamp, and test idempotent restart/replay behavior.
3. Keep HSLTC, Pullback and Range Rejection isolated. Do not activate any engine until a fresh untouched holdout and persistent forward paper test both meet positive net expectancy and adequate sample gates.
4. Keep order-book imbalance confined to spread/depth/execution-quality research until 15m/30m evidence proves incremental net value.
5. Keep Telegram signal publishing gated until both bot-admin permission and strategy approval are verified.
