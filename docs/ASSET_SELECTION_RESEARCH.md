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
