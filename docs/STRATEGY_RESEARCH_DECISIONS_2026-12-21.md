# Hamir Sniper — strategy research decisions (2026-12-21)

## Current release decision

**No strategy is approved for public signal publishing.** The Telegram scan and paper-monitor paths remain read-only. Do not enable `TELEGRAM_STRATEGY_APPROVED` or order execution on the basis of these results.

## Latest TheTrueTrade historical run

Run: [50820182832](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50820182832)  
Artifact: [hsltc-historical-backtest](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50820182832/artifacts/17447937115)

The completed historical run used 90 days of candles, 6 bps fee and 3 bps slippage per side, next-bar-open entries, closed higher-timeframe candles only, and stop-first same-bar handling. The report actually evaluated **11 eligible symbols**, not the full top-60 universe. This selector has now been corrected in the research branch to include all eligible members of the top-volume 60.

Results from the 11-symbol sample:

| Engine | Trades | TP1 hits | Stops | Time exits | Net expectancy/trade | Profit factor |
|---|---:|---:|---:|---:|---:|---:|
| Production Sweep + Displacement + FVG | 2 | 0 | 0 | 2 | -0.0718% | 0.708 |
| Structure Pullback research | 196 | 11 | 47 | 138 | -0.2976% | 0.472 |
| 5m Impulse research | 39 | 8 | 22 | 9 | -0.2386% | 0.616 |

These sample sizes and the limited symbol coverage are not sufficient for a deployment decision. Pullback and 5m impulse are negative on this sample and stay research-only. The production engine has only two observations, so it is unproven rather than validated.

## Stop and timeout diagnostics

The structure-pullback research sample recorded 47 stops; only 11 showed at least 0.5R favorable movement before stopping. The dominant timeout classes in the broader report include adverse pressure/no follow-through, mixed price action, and no follow-through. This points to weak post-entry continuation and setup quality as well as stop placement; simply widening stops is not justified.

## External research comparison

1. **Short-horizon crypto mean reversion** — [arXiv:2608.21888](https://arxiv.org/abs/2608.21888). The paper reports a small 15m directional reversal signal, but gross edge peaks near 1.3 bp/trade while even its cited cheapest round-trip benchmark cost is about 5 bp. Decision: do not add a standalone countertrend reversal engine; its reported gross edge is below cost.
2. **Crypto order-book microstructure** — [arXiv:2602.00776](https://arxiv.org/abs/2602.00776). This study uses Binance perpetual order books/trades at 1-second frequency and a 3-second mid-price target. Its order-flow imbalance, spread, depth and VWAP features are not directly validated for 15m/30m setups on TheTrueTrade. Decision: use book imbalance only as an execution-quality/short-horizon confirmation research feature; do not treat it as a 15m direction signal.
3. **RegimeNAS** — [arXiv:2508.11338](https://arxiv.org/abs/2508.11338). The reported gains are forecast-error results from a neural architecture study, not verified net futures PnL. Decision: adopt the design principle of routing specialized engines by regime, not the neural architecture or its claimed profitability.
4. **Double out-of-sample walk-forward** — [arXiv:2602.10785](https://arxiv.org/abs/2602.10785). The paper emphasizes that frequency and cost assumptions materially change results and that a final unseen period must remain untouched. Decision: use chronological, purged OOS evaluation and cost sensitivity as promotion gates.

## Research priorities

- Expand historical coverage to all eligible contracts in the top-volume 60; report symbols requested, loaded, missing and excluded.
- Build independent, causal Breakout + Retest and Range Rejection engines; compare each with the Sweep/FVG baseline by asset and regime.
- Keep 15m and 30m as independent execution candidates; use only fully closed 1h context. A neutral 1h must not automatically suppress independently valid lower-timeframe setups.
- Record entry quote, spread, slippage, order-book state, MAE/MFE, target hits, time exits and failure labels.
- Require positive net expectancy after realistic costs, adequate sample size, stable walk-forward OOS results, and no material degradation across asset groups before promotion.

## Scope and limitations

All results are simulated from OHLCV history, not live fills. The sequential drawdown metric is not portfolio drawdown; concurrent positions, margin, funding, capacity and full depth-based market impact are not modeled. No outcome is a promise of future performance.
