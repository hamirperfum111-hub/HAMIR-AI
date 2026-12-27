# Smart Universe Discovery

Status: merged to main; forward evaluation and holdout validation pending. Not a strategy release approval.

## Purpose

Run a periodic scan of the TheTrueTrade USDT perpetual universe and rank candidates for deeper analysis. Discovery ranking is not a trading signal and cannot bypass strategy, candle-freshness, spread, executable-quote, or per-engine release checks.

The scheduled market scan already runs every 15 minutes. The Smart Selection action uses the same discovery process on demand.

## Candidate universe

- Start from the exchange's current futures contract catalogue and 24-hour quote turnover.
- Screen the top 60 crypto contracts for usable two-sided order books and the configured maximum spread.
- Keep XAUUSDT and PAXGUSDT in the separate gold engine even when their reported turnover is below the crypto top-60.
- Require contiguous, fully closed 15m and 1h history for deep strategy analysis. Missing history is recorded as incomplete coverage, not as a bearish signal.

## Discovery score

For crypto candidates, calculate separate LONG and SHORT ranks. Percentile ranks are cross-sectional within the current eligible universe.

- 30%: 1h directional path efficiency over the latest six hourly returns. This measures how cleanly price has travelled, not how large the return was.
- 25%: 6h cross-sectional relative strength/weakness.
- 20%: latest four 15m bars' directional impulse normalized by 15m ATR(14).
- 25%: existing market-quality score (quote turnover, executable spread, USD open interest, and normalized funding burden).

Missing optional inputs are neutral in the composite and reduce the reported coverage. Flat, fully observed history is direction-neutral. The score is a prioritization hypothesis, not a probability of profit and not a signal-strength score.

## Smart Selection behavior

- Rank the eligible crypto universe using historical price behavior and market quality.
- Deep-analyze the top 15 candidates in rank order as the first latency-bounded batch.
- If a batch produces no independently valid signal, expand to the next 15 ranked candidates, repeating until a valid candidate is found or the eligible history-ready universe is exhausted (up to 60).
- Stop after the first batch containing a valid candidate; return the highest-ranked candidate in that batch that independently passes the current strategy and fresh executable quote checks.
- If the full eligible universe produces no valid setup, report no valid setup and show the ranking/funnel diagnostics; do not manufacture a signal.
- Record the number of batches and actual candidates evaluated so a failed scan cannot silently hide unexamined ranked candidates.
- Scheduled publishing performs independent smart scans for crypto and gold so one engine's unapproved or unsuitable candidate cannot suppress the other engine's approved candidate.
- Gold is not ranked with the crypto cross-section; it keeps its dedicated gold strategy.

## Validation still required

- Unit tests and static checks must pass in CI.
- Run a read-only live scan and inspect the ranking, coverage, rejection funnel, and actual latency.
- Compare ranking outcomes against a point-in-time historical universe using chronological out-of-sample folds, fees, spread, slippage, and funding.
- Measure whether the top-ranked set improves the rate of valid setups and net expectancy versus the existing top-volume ordering.
- Freeze weights before holdout evaluation; do not tune weights on the final holdout.
- Do not change crypto, gold, or super-risky publishing approval flags based on discovery scores.


## Eligible-universe backfill

- Begin with the top 60 crypto futures contracts by reported quote turnover. If order-book or spread checks reject some, backfill from the next highest-volume contracts in bounded batches until 60 eligible symbols are available or the exchange catalogue is exhausted. Dedicated gold contracts remain separately eligible.
The funnel separately reports the number of backfill contracts checked and the number of additional eligible symbols added. The scan does not silently treat the first 60 volume-ranked tickers as 60 eligible instruments.


## Component overlap and weight policy

The directional score uses three price-derived features on overlapping horizons: 1h path efficiency, 6h cross-sectional return, and the most recent 1h impulse measured on 15m bars. These are different properties (path cleanliness, medium-horizon magnitude, and near-term acceleration), but they are not statistically independent and can double-count the same directional move. Therefore they remain prioritization inputs only, not three independent signal confirmations. The scan report exposes each component separately. Weight changes require chronological out-of-sample ablation and correlation/stability checks; do not increase the number of price-derived votes. Order-book imbalance/microprice and basis remain shadow diagnostics until same-venue, horizon-matched net-of-cost evidence supports promotion.
