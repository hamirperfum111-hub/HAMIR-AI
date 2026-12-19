# Asset-Adaptive Strategy Research — Hamir Sniper

Updated: 2026-12-19
Status: research decision and implementation specification; no profitability claim.

## Executive decision

Do not deploy one universal entry pattern to every market. Keep a small, regime-aware strategy router with three isolated hypotheses:

1. **Trend continuation / pullback** — primary candidate for directional markets.
2. **Range breakout + retest** — candidate when a well-defined session or consolidation range resolves with participation.
3. **Liquidity sweep + displacement / reclaim** — candidate at meaningful range extremes or prior swing liquidity, not as a universal setup.

The router first classifies market state using price structure and volatility. It then evaluates only the relevant setup. It must not combine all three into a single indicator score. If the regime is ambiguous, liquidity is poor, the entry is stale, or target space is inadequate, return NO SIGNAL.

The current production-candidate code remains Sweep + Displacement + FVG Retest aligned with 1h EMA regime. The historical evidence is insufficient and chronological OOS performance was negative. Therefore none of these strategies is approved for public signal publishing. This document selects research priorities, not a proven profitable strategy.

## Evidence review

### Trend following and momentum

- Szakmary, Shen & Sharma (2010), 28 commodity futures over 48 years: dual-moving-average and channel trend rules showed positive mean excess returns net of transaction costs in at least 22 markets in their sample. This is long-horizon futures evidence; it does not establish a 15m/30m crypto or gold intraday edge.
  https://doi.org/10.1016/j.jbankfin.2009.08.004
- Currency technical-rule results are mixed and time-varying. Hsu, Taylor & Wang (2016) studied 30 currencies, 45 years and more than 21,000 rules, with evidence of period-dependent profitability.
  https://doi.org/10.1016/j.jinteco.2016.03.012
- Hutchinson et al. (2022) report that currency technical-rule performance fell sharply out of sample from 1999–2020, with mean portfolio Sharpe falling from 0.66 in-sample to 0.06 out-of-sample; modest costs eliminated the out-of-sample returns and time-series momentum explained the common factor.
  https://doi.org/10.1016/j.ribaf.2022.101779
- Intraday FX technical rules selected by optimization showed no excess returns after realistic transaction costs and trading hours in one 2003 study.
  https://doi.org/10.1016/S0261-5606(02)00101-8

Decision: test a simple structure-led trend-pullback and a Donchian/range breakout baseline. Do not assume a famous moving-average combination works intraday. Treat EMA as a context descriptor, not a pile of directional votes.

### Support, resistance and market structure

Carol Osler's Federal Reserve Bank of New York study of support/resistance levels supplied by six FX firms found evidence that these levels helped predict intraday trend interruptions, but predictive power varied by currency and provider.
https://www.newyorkfed.org/research/epr/00v06n2/0007osle.html

Decision: represent prior confirmed swing highs/lows, prior day high/low, session high/low and repeated reaction areas as zones. Use them for context, invalidation and target space. Do not treat every pivot as equally important, and do not use future candles to confirm a swing.

### Gold: sessions, market structure and instrument differences

- A 2018 Journal of Commodity Markets study of gold and platinum futures found intraday differences in efficiency, liquidity, volatility and volume. Its results indicate more uninformed trading during Tokyo hours and stronger informed-trading evidence in New York hours. The market and venue matter.
  https://www.rieti.go.jp/en/publications/summary/17110007.html
- A 2026 research note using 121,823 hourly XAUUSD bars from 2004–2025 found the widest average hourly range around 13:00–14:00 UTC, with the New York session accounting for a large share of daily range. The data are broker-style XAUUSD bars and session boundaries are fixed UTC approximations; this is a useful hypothesis, not a universal schedule or guarantee.
  https://quantex.com.sg/research/2026-10-18-gold-range-by-hour/
- COMEX Gold futures (GC) are a specific exchange-traded deliverable contract with a 100 troy ounce unit and a daily Globex maintenance break. Spot XAUUSD, a broker CFD, and a crypto-exchange XAUUSDT perpetual are not interchangeable feeds or contracts. Their trading hours, spreads, funding, price basis, volume and execution rules differ.
  https://www.cmegroup.com/markets/metals/precious/gold/specs

Gold-specific decision:
- First verify the actual instrument offered by the connected exchange and its historical candle quality. Do not assume XAUUSDT is equivalent to COMEX GC or spot XAUUSD.
- Use timezone-aware session boundaries (Europe/London and America/New_York), not fixed UTC hours, because daylight-saving transitions are not synchronized.
- Track Asia range, London opening range, London/NY overlap, prior day high/low, and session VWAP only if volume is genuine and venue-consistent.
- Research two separate gold hypotheses: (a) sweep/reclaim of Asia or prior-session extremes followed by displacement and retest; (b) London/NY opening-range breakout followed by retest and continuation.
- Avoid blind entries at scheduled high-impact US releases (CPI, NFP, FOMC, PCE, jobs data). A calendar/news filter is not active until a reliable, timestamped economic-calendar data source exists. Backtests must model spread widening and slippage around releases.
- Do not use the historical average session range as a fixed stop or target. Normalize by recent realized volatility/ATR and current spread.

### Futures-specific context

For crypto perpetuals, funding, open interest, liquidation data and order-book depth can describe positioning or execution risk, but they are not independent directional confirmations by default. Their usefulness must be demonstrated per venue and symbol with point-in-time historical data. Do not add them if only current snapshots are available or if historical data are incomplete. A top-of-book imbalance can be very short-lived and its predicted move may be smaller than spread/fees; never treat it as a standalone 15m signal.

## Selected strategy architecture

### A. Market-state classifier (context only)

Use confirmed closed candles and a small set of non-duplicative features:

- Structure: HH/HL, LH/LL, or range; pivots must be confirmed using only candles available at the decision time.
- Location: distance to prior day/session highs and lows and nearest opposing swing zone.
- Volatility: ATR percentile or normalized true range; this classifies quiet/normal/expanding conditions, not direction.
- Execution quality: current two-sided bid/ask, spread, depth where available, and quote timestamp.

The 1h chart describes broad regime; 4h is optional context. 30m and 15m are both valid setup/trigger charts. Do not mechanically require all timeframes to agree. Store the chosen setup timeframe and use that interval for paper monitoring and timeout.

### B. Trend continuation / pullback (candidate A)

Applicable only when structure is directional (LONG: HH/HL; SHORT: LH/LL) and there is room to the next opposing structure zone.

1. Establish direction from confirmed 1h structure; EMA50/200 may remain a baseline comparator, not an additional vote.
2. Wait for a pullback into a prior broken swing zone or a well-defined value area.
3. Require a closed 15m or 30m rejection/continuation candle that takes out the pullback's local trigger level.
4. Entry is evaluated at fresh executable Ask for LONG or Bid for SHORT.
5. Stop is beyond the structural invalidation swing, with a volatility/spread sanity check. Never widen the stop solely to improve win rate.
6. TP1 should be the next meaningful liquidity/structure zone; later targets can use subsequent zones or predeclared R multiples. Reject if net reward after fees, spread and slippage is inadequate.

### C. Range breakout + retest (candidate B)

Applicable only after a measurable consolidation or session range exists.

1. Define range from confirmed bars (e.g. previous 20 bars or session opening range); do not optimize the lookback per symbol without out-of-sample evidence.
2. Require a candle close beyond the range boundary, not a wick-only poke.
3. Participation can be tested using relative volume when volume is reliable for that venue; otherwise do not fabricate volume confirmation.
4. Prefer a retest that holds the broken boundary; avoid chasing an extended breakout candle.
5. Stop beyond the retest/invalidation structure; target next swing/liquidity zone.
6. Compare a simple close-break baseline against breakout-plus-retest to measure whether retest adds value.

### D. Sweep + displacement / FVG retest (candidate C)

Keep as a separate hypothesis. It is most coherent near meaningful prior highs/lows or range edges. Require a real sweep and close back through the level, displacement that changes local structure, a fresh unmitigated imbalance/retest, and an executable quote. Do not require a fixed FVG width or add multiple overlapping oscillators without evidence.

### E. Regime router

- Directional trend: evaluate A first; B only on a fresh breakout.
- Range: evaluate C at range extremes; otherwise NO SIGNAL.
- Volatility shock/news: pause or require a separately validated event-specific model.
- Poor liquidity, excessive spread, stale quote, insufficient room, or ambiguous structure: NO SIGNAL.
- If two strategies conflict, do not average them. Record the conflict and skip unless a conflict-resolution rule is validated.

## Asset-specific profiles: hypotheses, not hardcoded assumptions

| Asset group | Distinctive data to learn | Candidate priority |
|---|---|---|
| BTC | broad market regime, prior day/week levels, funding/OI if historical and venue-consistent | trend pullback, range breakout; sweep at major levels |
| ETH | BTC-relative strength, ETH structure, own volatility and liquidity | same candidate families; independently validate |
| Large-cap alts | relative strength vs BTC/ETH, liquidity, spread, trend persistence | trend pullback and breakout-retest |
| Meme coins | extreme volatility, depth/spread, gap/slippage, volume reliability | only liquid names; breakout/sweep tested separately; strict execution cost model |
| XAUUSD / GC / XAUUSDT | actual instrument, session clock, session ranges, macro calendar, venue basis and spread | gold session sweep/reclaim and opening-range breakout; separate gold profile |

Personalization rule:
- Start with a shared simple baseline.
- Learn per-symbol parameters only after sufficient independent trades across multiple market regimes.
- Prefer hierarchical profiles: asset class defaults, then symbol-specific adjustments only when statistically justified.
- Require minimum sample counts and confidence intervals; if sample is insufficient, fall back to group defaults.
- Never claim to have discovered the "90% setup" from a handful of trades. Define 90% coverage as the fraction of recurring market regimes/setup contexts recognized, not a promised win rate.

## Execution contract (mandatory)

1. Build the candidate from closed candles.
2. Refresh bid/ask after analysis immediately before signal construction.
3. Reject missing, crossed, stale or excessively wide quotes.
4. LONG entry uses Ask; SHORT entry uses Bid.
5. Recompute stop distance, gross and net R:R, target space and max chase distance from that exact quote. Keep structural stop/target levels anchored to their actual price levels; do not shift them mechanically.
6. Include quote timestamp, spread, setup timeframe, candle timestamp, expiry and estimated friction in the signal/ledger.
7. A signal is valid only at issuance. It expires after a short configured interval or when price breaches the maximum chase/invalidation threshold; the recipient must revalidate before execution.
8. The bot is signal-only. It must not claim a market fill occurred.

## Research and validation protocol

- Benchmark: current Sweep/FVG implementation, naive trend baseline, simple range breakout baseline.
- One feature per ablation: structure vs EMA regime; breakout close vs retest; relative volume; VWAP; funding/OI; session filter.
- Chronological train/validation/test splits and rolling walk-forward; reserve a final untouched holdout.
- Prevent look-ahead: confirmed pivots only after right-side confirmation; no unfinished candles; session levels only after the session has completed; no revised/future data.
- Model bid/ask, taker/maker fees as appropriate, slippage, funding, gaps, spread widening, partial fills and conservative same-bar stop/target ambiguity.
- Report expectancy in R and net %, profit factor, max drawdown, tail loss, turnover, exposure, TP/SL/TIME outcomes, MAE/MFE, and breakdown by symbol, timeframe, session, regime and setup.
- Use bootstrap confidence intervals and track every experiment/parameter set to control data snooping and backtest overfitting.
- A strategy is not promoted because of high win rate alone. Require robust positive OOS expectancy after costs, tolerable drawdown, and sustained forward paper evidence.
- Keep publication approval false until all gates pass.

## Implementation gates / known gaps

1. **Do not yet activate a new strategy branch.** Current 22-trade evidence and 7-trade OOS sample are too small; OOS expectancy was negative.
2. Implement true 30m candle retrieval and an independent 30m evaluation path. Current strategy discards candles_30m; Telegram scanner currently fetches only 15m and 1h.
3. Add timeframe, session, instrument/venue and quote timestamp to paper-ledger identity/schema; monitor each trade using matching interval and hold duration. Current ledger only advances 15m candles.
4. Audit the paper-ledger entry/stop/target convention against the current executable-entry contract. Do not silently shift structural levels.
5. Verify the exchange contract list actually contains a gold instrument before enabling XAU analysis. If not, add a separate supported market-data source and adapter first; never mix GC, XAUUSD CFD and XAUUSDT perpetual history.
6. Build session-aware gold calendar and daylight-saving tests; do not activate news avoidance until a trustworthy event calendar is integrated.
7. Run new candidate branches in research-only mode, compare apples-to-apples, then chronological OOS and forward paper tests.
8. Keep Telegram strategy approval and channel publishing locked.

## Research sources

- Szakmary, Shen & Sharma (2010), commodity futures trend following: https://doi.org/10.1016/j.jbankfin.2009.08.004
- Hsu, Taylor & Wang (2016), technical trading and FX: https://doi.org/10.1016/j.jinteco.2016.03.012
- Hutchinson et al. (2022), currency technical rules and momentum: https://doi.org/10.1016/j.ribaf.2022.101779
- Intraday FX technical trading (2003): https://doi.org/10.1016/S0261-5606(02)00101-8
- Osler (2006), support/resistance and intraday FX: https://www.newyorkfed.org/research/epr/00v06n2/0007osle.html
- Iwatsubo, Watkins & Xu (2018), gold futures intraday seasonality: https://doi.org/10.1016/j.jcomm.2018.05.001
- XAUUSD hourly range/session study (2026; broker-style data): https://quantex.com.sg/research/2026-10-18-gold-range-by-hour/
- CME Group Gold futures specifications: https://www.cmegroup.com/markets/metals/precious/gold/specs
- Bailey et al., Probability of Backtest Overfitting: https://doi.org/10.21314/jcf.2016.322
