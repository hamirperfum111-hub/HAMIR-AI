# Hamir Sniper — TheTrueTrade strategy validation checkpoint

Date: 22 December 2026  
Exchange policy: TheTrueTrade is primary; Toobit is the designated secondary/fallback exchange. Each venue must use its own data, fills, costs, and separately labelled results.  
Execution policy: read-only market data and paper tracking only; no exchange orders.

## 1. Data-source and runtime audit

- The exchange adapter is `TheTrueTradeClient`, defaulting to `https://apiv2.thetruetrade.io`.
- The live GitHub Actions smoke run on 22 December successfully queried TheTrueTrade market statistics, order books, and 15m/30m/1h/4h UDF candle history.
- The XRPUSDT live probe successfully received closed candles and current bid/ask data from TheTrueTrade. The result was `NO SIGNAL` with the explicit reasons `15M_SWEEP_WITHOUT_QUALIFYING_DISPLACEMENT` and `30M_FVG_WITHOUT_CURRENT_MIDPOINT_REJECTION`; this is a valid strategy rejection, not an API failure.
- The production scanner remains wired to TheTrueTrade. A read-only Toobit USDT-M adapter is now merged and unit-tested, but automatic failover and Toobit signal publication are not enabled. The two venues remain isolated.
- A Replit search for an existing Hamir Sniper app returned no matching app. The maintained implementation remains the GitHub repository and Cloudflare Worker.

## 2. Latest 120-day historical backtest

Source: GitHub Actions run [50866604511](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/50866604511), report generated 2026-12-21 18:14:41 UTC. The workflow completed successfully and its artifact was inspected.

| Measure | Result |
|---|---:|
| Requested history | 120 days |
| Eligible symbols after order-book/spread filters | 57 |
| Eligible symbols not backtested | 0 |
| Baseline signals/trades | 36 |
| Net expectancy per trade | -0.1318% |
| Profit factor | 0.622 |
| Win rate (profitable time exits included) | 38.89% |
| TP1 / TP2 / TP3 hits | 0 / 0 / 0 |
| Stop exits | 1 |
| Time exits | 35 |

The 15m subset had 35 trades (34 time exits, one stop) and the 30m subset had one trade. All three structural target scenarios were identical because no structural target was reached. The baseline is therefore not approved for profitable live-style signal publication.

### Cost and data limitations

The report models 6 bps fees per side and 3 bps adverse slippage per side. Returns are unleveraged price-return approximations. Historical funding is excluded because TheTrueTrade's observed funding-history response did not establish complete 120-day settlement coverage. Cross-symbol portfolio concurrency, capital allocation, and liquidation are not modeled. These limitations must remain visible in every performance claim.

## 3. Candidate strategy comparison

| Candidate | Trades | Net expectancy / trade | Profit factor | OOS finding | Decision |
|---|---:|---:|---:|---|---|
| Baseline sweep + displacement + FVG retest | 36 | -0.1318% | 0.622 | 11 OOS trades, +0.0569%, PF 1.209 | Retain as research baseline only |
| Relaxed HSLTC | 38 | -0.1388% | 0.596 | 12 OOS trades, -0.0607%, PF 0.833 | Reject |
| Structure pullback | 1,459 | -0.2239% | 0.578 | OOS expectancy -0.2165%, PF 0.517 | Reject |
| Range-edge rejection | 1,976 | -0.1702% | 0.595 | OOS expectancy -0.2165%, PF 0.517 | Reject |

The two higher-frequency research branches create many more trades but materially worse net performance. They must not be enabled to solve low signal frequency.

## 4. Exit research — promising but not promoted

The baseline's four-bar holding cap is too short to give the structural targets much opportunity: it produced 35 time exits and zero target hits. A parameter sweep found some positive full-sample and holdout cells:

- 16 bars / 0.75R: 36 trades, +0.1042% net expectancy per trade, PF 1.246 overall; the 12-trade OOS segment was +0.3120%, PF 1.773, while the 25-trade in-sample segment was -0.0764%, PF 0.845.
- 8 bars / 0.75R: +0.0730%, PF 1.185 overall; OOS +0.1022%, PF 1.205; in-sample -0.0206%, PF 0.949.
- 12 bars / 0.75R: +0.0377%, PF 1.087 overall; OOS +0.3411%, PF 1.964; in-sample -0.0958%, PF 0.796.

These are exploratory cells from a small 36-trade sample and multiple tested combinations. The in-sample losses, small OOS count, incomplete funding, and absence of prospective confirmation prevent promotion. Do not select the best OOS cell and present it as validated alpha. Freeze candidates and test them on a new, later TheTrueTrade-only window.

## 5. Five-minute branch and market-structure research

- The 5m impulse branch was disabled by the workflow flag in this run, so zero bars were requested; this was not evidence of an exchange data gap. A direct read-only TheTrueTrade UDF request for XRPUSDT at resolution=5 returned 400 five-minute candle timestamps successfully. The next backtest run enables the 5m research branch over its configured 60-day window; it remains research-only and will not publish signals.
- Trend detection and structural context must be evaluated separately from trade profitability. A trend classifier's directional accuracy is not a substitute for net expectancy after costs.
- The research evidence emphasizes point-in-time availability, no unfinished bars, no backward filling, realistic costs, one-time holdouts, and reporting negative results. Relevant reference: [Point-in-Time Audit Before Alpha: Public-Archive Availability and a Negative Matched-Budget Study on BTC Perpetual Futures](https://arxiv.org/abs/2608.25348). Its Binance-specific numerical results are not transferred to TheTrueTrade; only its validation methodology is relevant.

## 6. Required next validation

1. Re-run the 120-day TheTrueTrade historical backtest against the latest main commit, including the 5m research branch.
2. Keep the 16-bar / 0.75R and 8-bar / 0.75R exits research-only; evaluate them in a predeclared later holdout and across multiple market regimes.
3. Obtain complete TheTrueTrade funding coverage or keep results explicitly funding-excluded.
4. Add a true 5m historical coverage test before enabling the 5m branch.
5. Keep live entries anchored to current TheTrueTrade bid/ask and reject stale or unexecutable entries.
6. Continue the scheduled forward paper test and reconcile its D1 ledger after each cycle.
7. Do not mix Toobit candles or funding into a TheTrueTrade backtest. Enable Toobit failover only through a separately tagged adapter with its own quote checks and venue-specific validation.
8. Do not enable automatic channel posting until the Telegram bot's admin/posting permission is confirmed. The latest workflow's permission check returned `Bad Request: member list is inaccessible`; this is not proof of posting permission.

## Release gate

The strategy remains research/paper-only. The latest 120-day baseline is net negative and the promising exit cells are too small and unstable to promote. No order execution is enabled. Toobit is the designated secondary exchange, but fallback routing and Toobit-specific signal publication remain gated on a separately validated adapter. TheTrueTrade results must never be silently combined with Toobit data.


## 7. Universe ranking and signed basis research (23 December 2026)

A cross-sectional market-quality ranking is now merged in `src/hamir_ai/asset_selection.py`. It changes scan priority only; it does not remove eligible contracts or create directional signals. Its current components have distinct roles:

- 35% 24h quote turnover: market capacity.
- 30% executable top-of-book spread: immediate friction.
- 20% USD open interest: participation/capacity.
- 15% absolute current funding: carry-cost context.

Missing optional fields are neutral, not a veto. The rank is a shadow prioritization aid and must be compared with volume-only and random baselines before it can affect which assets receive scarce analysis resources.

Signed mark/index basis is now deliberately kept outside that quality score. It is exposed as a separate cross-sectional research characteristic because basis is an asset-pricing signal, not a direct measure of execution quality. Cao et al. (2026), *PERP3: Funding-anchored asset pricing for cryptocurrency perpetual futures*, report basis as a dominant negative cross-sectional pricing characteristic in their fixed-design out-of-sample study: https://doi.org/10.1016/j.iref.2026.105967. This does not establish a 15m/30m entry edge on TheTrueTrade. Its sign, horizon and incremental value must be tested separately using point-in-time TheTrueTrade data and actual funding settlements.

The scan on 23 December evaluated 52 spread-eligible contracts with 0 order-book errors, 0 stale candles and 0 quote refresh failures. It found zero strategy candidates. Dominant rejection reasons were no liquidity sweep in lookback (35 on 30m, 25 on 15m), sweep without qualifying displacement (10), neutral available timeframe regimes (9), and displacement without valid FVG (4). This shows the current scanner's data path was healthy, but the setup model is still too restrictive or poorly matched to the observed sample. It is not evidence that the market had no tradable moves; missed-opportunity attribution and alternative setup tests are still required.

The 5m historical research run that was expected to validate the lower-timeframe branch was cancelled before producing a report. Its artifact was empty. Therefore, no 5m performance claim is approved. A new complete 120-day run is required before any 5m branch can be promoted.


## 8. Strategy research synthesis and frozen decision (23 December 2026)

The strategy definition is now frozen as HSLTC-1.0 in [STRATEGY_SPEC.md](STRATEGY_SPEC.md). The decision is to keep the current liquidity-sweep → displacement → FVG retest → post-sweep structure confirmation engine as the sole production candidate, while retaining the publication approval lock. This is a freeze for honest validation, not a claim that the strategy is profitable.

New research reviewed:
- Wang & Pang (2026), [The Cryptocurrency Trend Factor Revisited](https://arxiv.org/abs/2611.01951): comprehensive point-in-time, indicator, forecast-coverage and portfolio-accounting corrections materially reduced the reported trend factor performance. This reinforces strict timing and accounting audits.
- Bieganowski & Ślepaczuk (2026), [Explainable Patterns in Cryptocurrency Microstructure](https://arxiv.org/abs/2602.00776): order-book and trade features can carry short-horizon information, but the paper's Binance data and execution results do not prove a TheTrueTrade edge. Hamir's book imbalance and microprice stay shadow-only until venue-specific incremental net value is established.
- Kitron & Wengrowicz (2026), [Short-horizon mean reversion in cryptocurrency markets](https://arxiv.org/abs/2608.21888): a 15m reversal effect is statistically detectable, but the reported gross edge (about 1.3 bp) is below the paper's benchmark 5 bp round-trip cost. A blind previous-candle fade is therefore excluded from production.
- Zeng et al. (2026), [Point-in-Time Audit Before Alpha](https://arxiv.org/abs/2608.25348): the audit approach supports frozen rules, explicit data availability, chronological holdouts and conservative reporting. Its venue-specific numerical findings are not transferred to TheTrueTrade.

### Frozen test and approval protocol

The approval criteria are now explicit: at least 100 completed non-overlapping OOS trades; three chronological folds with at least 25 OOS trades each; positive net expectancy after fees, spread, slippage and funding; profit factor above 1.20; positive expectancy in at least two folds; positive lower bound of a block-bootstrap 95% interval; and no single symbol contributing over 25% of total net profit. Results must remain positive under a disclosed 25% friction stress. Missing funding history blocks a fully cost-complete approval claim. Prospective paper-forward validation is required before channel publication.

### Current 120-day run

GitHub Actions run [51295223720](https://github.com/hamirperfum111-hub/HAMIR-AI/actions/runs/51295223720) was checked on 23 December 2026. Unit tests and static checks had completed successfully, while the read-only TheTrueTrade historical backtest step was still running. No artifact/report was available at that check. Therefore, its 5m research results are **pending**, not successful or failed. The earlier cancelled 5m run remains non-evidence.

The workflow trigger was also corrected so changes to the strategy evaluator, indicators, scanner, asset selection and exchange data adapter automatically request a fresh historical backtest. This closes a validation gap where changes to strategy logic alone could otherwise miss the backtest workflow.
