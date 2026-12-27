# Cross-sectional asset selection research

## Purpose

This layer ranks the eligible TheTrueTrade USDT perpetual universe for scan
priority. It is not a trade signal and does not replace hard execution checks.
Every eligible contract remains in the scan; ranking only changes evaluation
order. Missing optional data is neutral, never a zero-quality veto.

## Factors and non-overlapping roles

| Factor | Weight | Role |
|---|---:|---|
| 24h quote turnover | 30% | Market capacity / liquidity |
| executable bid-ask spread | 25% | Immediate entry/exit friction |
| USD open interest | 20% | Derivatives participation / capacity |
| absolute funding rate | 15% | Carry cost / crowding risk |
| absolute perp-index basis | 10% | Contract dislocation / basis risk |

The engine exposes signed mark/index basis and its cross-sectional rank separately from market quality. Basis is not a liquidity or execution-cost measure, so it is excluded from the quality score. It is not converted into a 15m/30m LONG/SHORT decision until its predictive effect is validated on the same venue, period and execution assumptions.

Cao et al. (2026), *PERP3: Funding-anchored asset pricing for cryptocurrency perpetual futures*, find basis is a dominant negative pricing characteristic in fixed-design out-of-sample cross-sectional tests. This is a strong reason to test signed basis as a separate alpha factor, not to penalize large absolute basis in the quality score. Their result is a cross-sectional asset-pricing result, not proof of an intraday entry edge.
https://doi.org/10.1016/j.iref.2026.105967

## Research implications

- Hao, Hu and Ran (2023), *An empirical investigation on risk factors in
  cryptocurrency futures*, report basis as a stronger cross-sectional factor
  than momentum in their sample; shorter holding horizons matter.
  https://doi.org/10.1002/fut.22425
- Mercik et al. (2025), *Cross-sectional interactions in cryptocurrency
  returns*, find interactions between liquidity, risk and past returns; costs
  can materially constrain low-liquidity opportunities.
  https://doi.org/10.1016/j.irfa.2024.103809
- Zaremba et al. (2021), *Up or down? Short-term reversal, momentum, and
  liquidity effects in cryptocurrency markets*, show that reversal/momentum
  behavior depends on liquidity and coin size.
  https://doi.org/10.1016/j.frl.2021.102170
- Han, Kang and Ryu, *Time-Series and Cross-Sectional Momentum in the
  Cryptocurrency Market: A Comprehensive Analysis under Realistic
  Assumptions*, emphasize that costs, intrabar price paths and liquidation
  constraints can erase apparent momentum profits.
  https://acfr.aut.ac.nz/__data/assets/pdf_file/0009/918729/Time_Series_and_Cross_Sectional_Momentum_in_the_Cryptocurrency_Market_with_IA.pdf

## Release policy

1. Run this score in shadow mode across all eligible contracts.
2. Compare its top-ranked cohort with volume-only and random baselines.
3. Evaluate the signed basis/funding features separately from market-quality
   ranking; do not double-count turnover and open interest as independent alpha.
4. Require walk-forward and untouched out-of-sample results after fees,
   spread, slippage and funding before using the ranking to suppress or select
   signals.
5. Keep TheTrueTrade and Toobit data, costs and labels isolated by venue.


## Live order-book pressure: shadow-only diagnostic

The live scanner now calculates two additional features from the same
TheTrueTrade order book used for executable quote validation:

- Five-level notional depth imbalance: (bid notional - ask notional) divided by
  total bid-plus-ask notional.
- Queue-weighted microprice displacement from midpoint, in basis points.

These features are logged separately from the market-quality rank and the
signed perp/index basis. They are **not** directional votes, signal filters or
proof of executable liquidity. Displayed depth can cancel, replenish or be
spoofed. Historical L2 coverage is not yet available in the validated
backtest dataset, so no performance claim or live gate is allowed until a
prospective shadow sample is joined to subsequent same-venue returns and
compared with a no-order-book baseline.


## Additional empirical checks before adding reversal or clock-time setups

- Kitron and Wengrowicz (2026, arXiv preprint), *Short-horizon mean reversion in cryptocurrency markets: a matched cross-market measurement*, report a 15-minute reversal pattern across Binance pairs, but estimate the most selective gross edge at only about 1.3 bp per trade versus a 5 bp cheapest round-trip benchmark cost; 5-minute bars are weaker still. Their flow-conditioned results are not a license to add a blind contrarian candle rule. The practical decision is to keep mean-reversion as a research hypothesis and require TheTrueTrade-specific net-cost evidence before enabling it. https://arxiv.org/abs/2608.21888
- Kim and Hansen (2026, arXiv preprint), *The Quarter-Hour Effect*, find predictable opening returns and order-imbalance relationships at quarter-hour boundaries on six Binance perpetuals, but the reported average gross return is about 0.5 bp per boundary, below a typical taker fee. It supports measuring clock phase and data availability, not adding a standalone 15-minute boundary trade. https://arxiv.org/abs/2607.09426
- Bieganowski and Ślepaczuk (2026, arXiv preprint), *Explainable Patterns in Cryptocurrency Microstructure*, study order-book and trade features with time-series validation and conservative taker/maker execution tests. Their approach motivates the shadow-only top-of-book and depth features above, but their Binance 1-second results are not transferable as a live TheTrueTrade edge. https://arxiv.org/abs/2602.00776

The common lesson is that statistical predictability and net tradability are separate tests. Do not add a reversal, clock-boundary or order-book direction rule because it appears in a paper. First verify field semantics, same-venue availability, point-in-time timing, and net edge after TheTrueTrade's actual fees, spread, slippage and funding.


## One-factor HSLTC parameter ablation

The production baseline remains sweep_lookback=20, sweep_max_age=10, min_displacement_atr=0.80, and fvg_reclaim_fraction=0.50. Research profiles are isolated so each experiment changes one parameter only:

- Sweep range: sweep_lookback=12, with freshness held at 10.
- Sweep freshness: sweep_max_age=14, with lookback held at 20.
- Displacement: min_displacement_atr=0.65, with FVG reclaim held at 0.50.
- FVG reclaim: fvg_reclaim_fraction=0.40, with displacement held at 0.80.

Compare trade count and rejection-reason changes alongside net expectancy, profit factor, drawdown, and chronological stability under identical next-bar entry, fee, slippage, funding, and stop-first assumptions. More trades alone is not an improvement. These variants remain research-only until the full release gate is met.


## Order-flow research boundary (December 2026)

A December 2026 open-access study in *International Review of Economics & Finance* (DOI: 10.1016/j.iref.2026.105876) tests lagged second-level order-book and trade-flow features for adverse-selection/toxicity risk on BTC/USDT and ETH/USDT perpetuals on Bybit. Its target is short-horizon (seconds) adverse price impact, not 15m/30m directional trade alpha. It therefore supports using order-flow features as an execution-risk / adverse-selection monitor, but does not justify adding order-book imbalance or microprice as another directional vote in the 15m/30m discovery score. Keep same-venue, timestamp-aligned imbalance, microprice and spread observations in shadow diagnostics; promote only after TheTrueTrade-specific walk-forward evidence shows incremental net benefit beyond the existing price-action setup and executable-spread checks.

The study's venue, assets, frequency and label horizon differ from Hamir Sniper. No claimed transfer of its reported effect size to TheTrueTrade is valid without local validation.
