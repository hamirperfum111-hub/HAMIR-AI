# Hamir Sniper — Frozen strategy specification

Version: HSLTC-1.0  
Decision date: 23 December 2026  
Primary venue: TheTrueTrade perpetual futures  
Mode: read-only analysis and paper validation; no order execution

## Release decision

**The strategy definition is frozen for the next validation cycle, but it is not approved as a profitable live-publishing strategy.** The current baseline has negative 120-day net expectancy and a low profit factor. A specification freeze prevents moving thresholds after seeing each test result; it does not turn weak evidence into approval.

Telegram signal publication remains locked behind the existing `TELEGRAM_STRATEGY_APPROVED` gate. Do not enable that secret until the acceptance criteria below are met on a new, prospective TheTrueTrade-only sample.

## Strategy architecture

The engine is price-action-first. Each tool has one job; no indicator voting stack is used.

| Layer | Sole responsibility | Rule |
|---|---|---|
| Regime | Directional context | EMA50/EMA200 and price location on fully closed candles; hierarchy 1h, then 30m, then 15m if the higher interval is neutral |
| Liquidity event | Identify a meaningful stop run | Sweep of the prior 20-bar high/low followed by a close back inside |
| Displacement | Confirm directional repricing | Body at least 0.8 × ATR(14), calculated using data available at that candle |
| Imbalance | Define a retracement area | Canonical three-candle fair value gap created by the displacement |
| Entry trigger | Avoid entering merely because a gap exists | Current closed candle retests the FVG midpoint area and reclaims in the setup direction |
| Structure confirmation | Confirm that the sweep led to a break | Displacement closes beyond pre-sweep local structure; a 30m setup additionally needs a 15m execution-structure break |
| Risk | Define invalidation | Stop beyond the sweep extreme / signal swing with ATR and price buffer |
| Exit map | Define realistic objectives | Confirmed swing-liquidity targets; 1.5R, 2.5R, 3.5R fallback only when structure is sparse |
| Execution | Reject untradeable prices | Refresh same-venue bid/ask; reject stale, crossed, wide-spread or >0.20R entry drift; enforce net reward/risk after friction |

### Timeframe policy

- 15m and 30m are both valid setup timeframes.
- 1h supplies broader directional context when it has a clear regime.
- A neutral 1h is not by itself a veto: 30m and then 15m may supply the local directional regime.
- 5m impulse is research-only. It may be evaluated as an execution-timing hypothesis, but it cannot create or publish a live signal until a complete, separate historical and forward validation passes.
- Only fully closed candles may inform a decision. A signal's entry is refreshed against the current TheTrueTrade quote immediately before publication/paper acceptance.

## Explicitly excluded from the production decision

- RSI, MACD, ADX, VWAP, Bollinger and multiple moving-average votes: redundant or not demonstrated to add net edge to this setup.
- Blind previous-candle reversal: detectable statistical effect does not establish net tradability after costs.
- Relaxed sweep/FVG thresholds, BOS/retest continuation, range-edge rejection, and adaptive exits: remain separate research variants because prior results were negative or too small/unstable.
- Order-book five-level imbalance and microprice displacement: shadow diagnostics only. They do not determine direction, candidate eligibility, entry, stop, target or publication.
- Cross-venue data blending: prohibited. TheTrueTrade candles, quotes, fees and funding are the source of truth for this strategy. Toobit remains separately tagged and independently validated; no silent failover.

## Cost and backtest conventions

- Default historical assumptions currently used by the backtester: 6 bps fee per side and 3 bps adverse slippage per side.
- Include spread and actual funding settlements when verified historical coverage is available. If funding is incomplete, report the omission prominently and do not claim fully cost-complete profitability.
- Entry is the next executable bar/quote after the signal, not the signal candle close.
- Stop takes priority when stop and target are both touched in one OHLC bar.
- Incomplete forward windows are censored, not counted as wins or losses.
- TP1, TP2 and TP3 full-exit scenarios are reported separately; do not describe them as a partial-exit portfolio unless a partial allocation model is actually implemented.
- Report by timeframe, symbol, direction, market regime and chronological fold. A pooled average must not hide concentrated losses or a single-asset result.

## Acceptance criteria for strategy approval

All criteria are mandatory. Unit tests and API smoke tests are necessary but do not prove profitability.

1. At least 100 completed, non-overlapping out-of-sample trades across a frozen, point-in-time eligible universe; report each symbol's coverage and missing history.
2. At least three chronological evaluation folds, with at least 25 OOS trades in each fold; no random shuffling.
3. Positive net expectancy after venue-specific fees, spread, slippage and funding. If funding cannot be reconstructed, approval remains blocked.
4. Profit factor above 1.20 overall and positive net expectancy in at least two of three folds.
5. A block-bootstrap 95% confidence interval for mean net trade return whose lower bound is above zero.
6. No single symbol contributes more than 25% of total net profit; publish symbol and regime breakdowns.
7. Positive results survive a disclosed 25% increase in estimated friction and reasonable one-parameter sensitivity checks; thresholds are not selected from the best holdout cell.
8. No lookahead, unfinished candles, survivorship-only universe, future-filled missing data, cross-exchange mixing or unverified fill assumptions.
9. Prospective paper-forward validation on TheTrueTrade confirms the same frozen rules and records signal-time quote, spread, entry drift, fees, funding, exit and reason.
10. Stop audit and signal deduplication pass; only then may a separate release review unlock Telegram publication. Exchange order execution remains disabled.

## Current evidence and status

The 120-day baseline checkpoint recorded 36 trades, -0.1318% net expectancy per trade, profit factor 0.622, zero TP1 hits, one stop and 35 time exits. This is a **failed profitability gate**, not an approval result. Relaxed HSLTC, structure pullback and range-edge rejection also failed prior net/OOS comparisons. The small positive fixed-R exit cells are exploratory and not promoted.

The next full TheTrueTrade run includes 5m research but does not change the production evaluator. Its report must be inspected before any conclusion. Historical funding coverage remains incomplete; all results must state this limitation.

## Research basis

- Wang & Pang (2026), *The Cryptocurrency Trend Factor Revisited*: https://arxiv.org/abs/2611.01951 — point-in-time, indicator, forecast-coverage and portfolio-accounting corrections materially weakened originally reported performance.
- Bieganowski & Ślepaczuk (2026), *Explainable Patterns in Cryptocurrency Microstructure*: https://arxiv.org/abs/2602.00776 — order-book and trade features warrant time-series and execution-cost evaluation; Binance high-frequency results are not transferable as a TheTrueTrade trading edge.
- Kitron & Wengrowicz (2026), *Short-horizon mean reversion in cryptocurrency markets*: https://arxiv.org/abs/2608.21888 — 15m reversal was statistically detectable but the reported gross edge was below benchmark round-trip costs.
- Zeng et al. (2026), *Point-in-Time Audit Before Alpha*: https://arxiv.org/abs/2608.25348 — supports point-in-time data availability audits, frozen rules and historical holdout discipline; its venue-specific numerical findings are not transferred to TheTrueTrade.

## Operational invariants

- Read-only API credentials only. Never call order, transfer or withdrawal endpoints.
- TheTrueTrade is primary. A Toobit result, if separately enabled in the future, must use Toobit-only data and be clearly venue-labelled.
- No signal is preferable to a stale or structurally invalid signal.
- A signal score is a rule-quality label, not a probability of profit.
- Do not relax filters merely to increase the count of published signals.


## Modular research extension — 23 December 2026

A minimal trend-continuation hypothesis is being evaluated separately from HSLTC-1.0:

- Direction: use the latest fully closed 1h regime, falling back to 30m and then 15m only when the higher interval is neutral.
- Pullback: EMA20 is used only as a price-area reference; it is not a directional vote.
- Trigger: after a three-candle pullback near EMA20, the latest closed candle must reclaim the preceding two-candle micro range in the regime direction.
- Risk: stop beyond the pullback swing with a small ATR/price buffer; targets use confirmed swing liquidity with the existing R fallback.
- Entry: next 15m executable bar in historical simulation, with the same fee, slippage, stop-first and censoring conventions.

This is deliberately a one-setup hypothesis, not a live replacement and not a profitability claim. It is included as its own backtest section so its trade count, net expectancy, profit factor, time exits and symbol/regime concentration can be judged independently. It must not be merged into HSLTC or enabled for Telegram publication unless it independently clears the same chronological OOS, friction, funding and forward-paper approval gates. The 4-bar holding baseline is reported as-is; longer holding horizons must be compared separately rather than silently tuned to the best cell.


## 28 December 2026 — validation restart and signal-availability audit

The primary production evaluator still depends on liquidity sweep, displacement, FVG retest and post-sweep BOS. It must not be described as a general-purpose Magic Cat engine independent of those conditions. The independent Sweep-Reclaim, Momentum Breakout and SP2L evaluators are currently research-only. The latest market scan evaluated SP2L on both 15m and 30m for 58 symbols each and returned zero adaptive candidates; this is a no-candidate observation, not an SP2L historical result.

A previous SP2L historical workflow run was cancelled before a report was produced. This commit intentionally triggers a fresh chronological TheTrueTrade strategy-backtest on the current main code. The run must report baseline and each research family separately, include transaction costs, avoid lookahead, and attach its report artifact. No candidate is promoted based on trade count or scan frequency alone.

Signal visibility and release permission are separate concerns. Private panel analysis may show clearly labelled paper/research candidates and their rejection reasons; the channel publisher must continue to apply source-controlled engine approval and runtime publication flags. Never relabel a research candidate as an approved live signal. The channel posting path must record Telegram message ID and delivery outcome only after Telegram confirms a successful send.
