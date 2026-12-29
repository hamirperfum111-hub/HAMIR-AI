# Hamir Sniper — Operational Acceptance Checklist

Date: 2026-12-29
Repository: hamirperfum111-hub/HAMIR-AI

This checklist is evidence-based. A code merge, green test suite, successful bot identity lookup, or scheduled scan is not equivalent to a live channel signal. No item may be marked complete without the evidence listed below.

## 1. Fix the no-signal / signal-discovery problem

- [x] The scheduled scan runs against TheTrueTrade read-only data.
- [x] The scanner evaluates the eligible universe (latest observed run: 61 symbols) and returns timeframe-specific rejection diagnostics.
- [x] Independent research families are routed separately from the original sweep/displacement/FVG setup.
- [x] SP2L V2 gap-confirmed second-leg research detector is implemented and covered by unit tests.
- [ ] Add independent setup families to a production-candidate funnel only after their own walk-forward and out-of-sample validation.
- [ ] Fix or replace any setup whose net expectancy remains negative; do not lower universal filters or bypass release quarantine just to force a signal.
- [ ] Validate that every eligible symbol/timeframe receives the appropriate family evaluation, and expose family-by-family candidate and rejection counts in the panel.
- [ ] Verify manual symbol scan and smart selection each return useful diagnostics, even when no signal is valid.
- [ ] Verify live bid/ask refresh, spread, slippage, entry drift, structural SL/TP ordering, and expiry for every candidate.

Latest evidence: scan run 52476262239 evaluated 61 symbols; original production strategy produced 0 candidates. Adaptive research produced 19 shadow candidates but 0 paper records because the shadow router is quarantined after negative historical expectancy. Paper history in this run: Magic Cat shadow 73 closed, mean net return -0.9645%; Super-Risky 96 closed, mean net return -0.2519%; original live baseline 2 closed, mean net return -0.6537%. These samples do not justify live release. This is a strategy-discovery/validation blocker, not evidence that the data feed is down.

## 2. Prepare and validate the strategy engines

- [x] Keep the three engines isolated: Magic Cat, Gold, and Super-Risky.
- [x] Keep exchange execution disabled; all research and signal tracking remain advisory/paper only.
- [x] Add SP2L V2 as an isolated Magic Cat research family; do not make FVG mandatory for unrelated setup families.
- [ ] Complete per-family chronological train/validation/test and walk-forward reports with realistic fees, spread, slippage and funding.
- [ ] Complete asset/timeframe breakdowns and compare against simple baselines.
- [ ] Rework the negative Super-Risky 5m baseline and retest its entry confirmation and profit-protection rules.
- [ ] Validate Gold separately with XAU-specific session, spread and macro-event context; do not pool PAXG results with XAU.
- [ ] Promote only strategies with sufficient out-of-sample evidence and stable forward-paper results.
- [ ] Keep all unvalidated release switches closed.

## 3. Make the Telegram channel operational

- [x] Telegram API verifies bot identity: @Gold_signal_Hai_Bot, ID 9135366542.
- [x] Telegram API verifies destination: @Hamir_Ai_signal, ID -1004323412269.
- [ ] Add @Gold_signal_Hai_Bot to @Hamir_Ai_signal as an administrator with permission to post messages.
- [ ] Re-run the one-time [channel-test] diagnostic and record a successful Telegram message_id.
- [ ] Confirm a genuine approved signal can be sent and that the publisher records message_id and delivery status in the panel ledger.
- [ ] Confirm duplicate suppression, outcome replies and error reporting after successful delivery.

Latest delivery evidence: run 52476262239 returned Forbidden: bot is not a member of the channel chat. Identity verification succeeded, but delivery did not. Channel delivery is therefore NOT operational.

Workflow hardening: PR #143 changes the membership-hidden fallback to fail closed. Identity verification alone will no longer be treated as posting permission; only a recent successful sendMessage proof for the exact bot and channel can open that fallback.

## 4. Prepare the bot for signal issuance and end-to-end testing

- [x] Full Python test suite passed in run 52476262239: 389 passed.
- [x] Undefined-name check passed.
- [x] TheTrueTrade read-only market-data smoke test passed.
- [x] Panel integration test and Mini App JavaScript syntax validation passed in run 52476262269.
- [ ] Resolve Telegram channel membership and prove delivery with message_id.
- [ ] Finish strategy validation and separately approve any engine intended for production.
- [ ] Test manual and smart signal requests end-to-end through the Telegram panel.
- [ ] Verify signal formatting, setup label, timeframe, entry, SL, TP levels, chart and expiry.
- [ ] Verify signal outcome tracking and reporting after actual channel publication.
- [ ] Run a final acceptance scan and confirm all required workflows are green.

## Release rule

The project is not declared operational until the channel delivery probe succeeds, the selected strategy has passed its own evidence-based release gate, and an end-to-end panel-to-channel signal test is observed. No API key, token, or strategy approval is to be pasted into source code or committed to the repository.