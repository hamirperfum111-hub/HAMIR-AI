# Hamir Sniper — Strategy Rebuild Blueprint

Date: 2026-12-29

## Non-negotiable architecture

The three production engines are independent. They may share market-data transport, candle validation, chart rendering, quote freshness checks, cost models, and outcome storage, but they must not share entry detectors, stop/target construction, timeframes, risk rules, release switches, or performance aggregates.

No exchange order execution is permitted. All entries are Telegram trade instructions and paper-ledger events only.

## 1. Magic Cat — crypto core

Purpose: analyze a manually selected symbol or the smart-selected symbol and produce the best valid 15m/30m opportunity.

Independent setup families:
- RTM supply/demand reaction: confirmed base + impulsive departure + first/qualified return; zone invalidation beyond the base.
- ICT liquidity reversal: confirmed swing sweep + close back through the level + displacement/MSS; FVG is an entry refinement, not a mandatory global veto.
- Trend continuation: directional structure + range break/close + pullback/retest that holds the broken level.
- Range rotation: only when market regime is demonstrably ranging; trade range edges, not the middle.

Router:
1. Classify trend/range/transition from price structure and volatility.
2. Run only the matching setup families, independently.
3. Score candidates using structural clarity, distance to invalidation, available target liquidity, expected net R after fees/spread/slippage, and quote freshness.
4. Choose the highest-quality executable or pending-limit candidate. Do not average incompatible votes.
5. Manual symbol selection must run all suitable families for that symbol; it must not be blocked by a global smart-universe rank.

## 2. Gold — separate engine

Use XAU-specific session, macro-event and spread/volatility handling. Technical setup families are gold-specific sweep/reclaim, supply-demand return, and breakout/retest. Macro news is context/risk scheduling, not a direction oracle. Do not mix PAXG crypto behavior with XAU spot/CFD behavior. Separate outcome statistics and release switch.

## 3. Super-Risky — separate 5m engine

Use a distinct 5m momentum/expansion + pullback/retest model, with liquidity and volume confirmation. Require explicit spread/slippage/funding cost modelling, structural invalidation and a smaller risk budget. Do not inherit Magic Cat filters or use its validation statistics. It remains a separate high-risk engine and can be disabled independently.

## Pending limit-entry lifecycle (all engines)

A candidate may be either MARKET_NOW (entry is executable at current fresh bid/ask) or LIMIT_WAITING (a structurally justified future price/zone is not yet touched).

A pending limit signal must contain entry price or zone, stop, targets, setup name, timeframe, issue time, expiry time, and invalidation condition. It is not a filled trade and must not enter win/loss statistics before a price touch is observed. Track states WAITING, PARTIAL/TOUCHED (if tick/quote evidence supports it), FILLED_SIMULATED, CANCELLED_INVALIDATION, EXPIRED, and MISSED_GAP. If price gaps through the limit, do not assume a fill; require an executable quote/tick or conservative candle fill model. Cancel when structure invalidates, the setup expires, or costs/spread exceed the configured budget. Refresh price and levels before marking filled. No real exchange order is submitted.

Example: current price 10; validated short supply/FVG retest zone at 15. Publish SHORT LIMIT 15 with structural SL above invalidation and targets below. Mark WAITING until price reaches 15 within expiry and all validity checks still pass.

## Smart coin selection

Smart selection is a fast ranking step, not a signal. Rank tradable symbols by trend persistence, relative strength, volume expansion, volatility suitability, liquidity/spread, and proximity to a usable setup. Return a highlighted symbol within the UI latency budget. The user's separate Signal button then runs the full selected-symbol analysis. Never publish from ranking alone.

## Whale / smart-money intelligence

Do not treat a large transfer as a trade. Separate:
- On-chain transfers and exchange inflow/outflow;
- Identified wallet/entity and confidence of attribution;
- Actual DEX/perpetual fills and open positions;
- Wallet's historical realized PnL and repeated behavior;
- Token price/volume/liquidity response after the activity.

Initial integration candidate: Nansen API for Smart Money labels/netflows, DEX trades, wallet profiling and Hyperliquid perp activity. It requires a user-created API key and usage credits; do not hardcode a key. Arkham is an alternative for entity attribution and fund flows but its API access starts with a paid/custom plan. Hyperliquid's public Info API can inspect known public addresses' fills, positions and open orders without trading permissions; it does not discover profitable whales by itself.

Whale signals are corroboration, not copy-trading: infer direction only from verified trade fills/positions, remove exchange/bridge/custody movements, check wallet performance and entry recency, then require price-action confirmation. Never infer intent from a transfer alone.

## Validation / release gates

For every setup family, run chronological train/validation/test splits, walk-forward tests, out-of-sample tests, realistic fee + spread + slippage + funding costs, symbol/timeframe breakdowns, and forward paper tracking. Include pending-order fill probability, missed gaps, expiry and cancellation rates. Compare against simple baselines. Do not release a family on a handful of trades or negative expectancy.

## Current blockers confirmed from Actions run 1572

- Bot identity and channel identity were verified by Telegram API.
- Telegram membership inspection endpoints were hidden; the publisher check was changed so only actual approved content may be attempted and Telegram's send response is authoritative.
- The delivery probe was skipped because the commit was not tagged [channel-test].
- The publisher completed but logged that all signal engines remain locked. Source approvals for crypto, gold and super_risky are all false; runtime approval secrets are empty. Therefore no trading signal can be sent even if the bot is an administrator.
- Latest scan: 61 symbols, zero production candidates; 5 adaptive research candidates surfaced (BCH, CL, ETC, GRAM, XLM) but are paper-only. No final order books were requested because no production candidate reached the execution-validation stage.
- Forward paper results are negative: overall 169 closed trades, 136 net-negative; Magic Cat shadow 73 closed at -0.9645% mean net return; Super-Risky 94 closed at -0.2587%; original live baseline 2 closed at -0.6537%. Keep release gates closed pending new independent validation.

## Acceptance criteria

1. Manual symbol scan returns a structured explanation and candidate families evaluated; no silent "no signal".
2. Smart selection highlights a coin separately from signal issuance.
3. Pending limit signals have a tested state machine and never count as filled before touch evidence.
4. Each engine has independent tests, reports, paper ledger partitions and release switch.
5. Charts render historical candles and all relevant entry/SL/TP or pending-zone levels.
6. Telegram delivery has a successful message_id recorded for a genuine approved signal; identity verification alone is not delivery proof.
7. No trading execution API or exchange write permission is introduced.


## Channel delivery probe

A one-time, non-trading Telegram connectivity probe is triggered by the tagged commit [channel-test]. This is only a delivery diagnostic and does not unlock any strategy engine.


## Telegram delivery verification

A tagged commit [channel-test] requests one non-trading diagnostic send. The probe must record Telegram message_id before channel delivery is marked verified; it does not unlock signal-engine release gates.
