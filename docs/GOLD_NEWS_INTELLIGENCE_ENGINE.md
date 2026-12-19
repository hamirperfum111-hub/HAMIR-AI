# Gold + Macro News Intelligence Engine — Hamir Sniper

Updated: 2026-12-19
Status: instrument-confirmed from user screenshots; research/implementation specification. No trading signal or profitability claim.

## 1. Verified instrument universe from the user's screenshots

The user provided two TheTrueTrade perpetual market screenshots:
- PAXGUSDT Perp
- XAUUSDT Perp

The exchange's TradFi launch notice independently lists XAUUSDT as a gold-linked perpetual and PAXGUSDT as a PAXG (gold-backed) perpetual. They must be treated as two distinct instruments, not silently merged into one gold price series:
https://thetruetrade2.zendesk.com/hc/en-us/articles/50635337030673-TradFi-Is-Now-on-TheTrueTrade-10-New-Markets-Are-Live

The exchange says contract-specific tick size, minimum size, leverage, margin, funding, open interest and risk limits are available on each contract detail page:
https://www.thetruetrade.io/help-center/article/contract-details-overview

### Screenshot observations (historical snapshot only; not live quotes)

PAXGUSDT, 1h chart:
- displayed price: 3633.67
- MA20: 3635.84
- MA50: 3644.70
- MA200: 3671.24
- visible prior high: 3697.97
- visible swing low: 3609.64
- MACD histogram positive on the displayed recovery, while DIF (-3.90) remained below zero and price remained below MA50/MA200.

XAUUSDT, 1h chart:
- displayed price: 3663.00
- MA20: 3663.87
- MA50: 3670.80
- MA200: 3696.28
- visible prior high: 3721.64
- visible swing low: 3634.16
- MACD histogram positive on the displayed recovery, while DIF (-2.63) remained below zero and price remained below MA50/MA200.

Both screenshots show a strong preceding decline, then a rebound/consolidation under MA50 and MA200. The MACD histogram recovery alone does not establish a trend reversal. A robust reading is: short-term bearish context with a corrective rebound at the time of those screenshots; wait for structure reclaim/hold or a failed rebound before considering continuation. These are screenshot observations only, not current market conditions.

Displayed prices differ by about 29.33 USDT (~0.8%). That is enough to prohibit combining the two price histories or sharing absolute support/resistance levels without a basis/contract study. PAXG is a tokenized gold-backed asset while XAUUSDT is a gold-linked perpetual; contract mechanics, price reference, liquidity, funding and trading hours may differ.

## 2. Iranian local time and global sessions

Use IANA timezone `Asia/Tehran` for all user-facing times. Iran is UTC+03:30 and does not currently observe seasonal daylight saving time. Do not hardcode a fixed conversion for London/New York: use `Europe/London` and `America/New_York` timezone databases, then convert each event/session timestamp to `Asia/Tehran`. This handles the non-synchronized DST transitions.

Approximate examples (must be computed from timezone databases for each date):
- London 08:00 local: 11:30 Iran during UK winter (GMT); 10:30 Iran during UK summer (BST).
- New York 08:00 local: 16:30 Iran during US winter (EST); 15:30 Iran during US summer (EDT).
- US 08:30 ET macro releases: 17:00 Iran during EST; 16:00 Iran during EDT.
- FOMC statement 14:00 ET: 22:30 Iran during EST; 21:30 Iran during EDT.

These are reference conversions, not trading instructions. Market session definitions should be configurable per instrument and venue, and should not imply every perpetual contract follows the exact exchange hours of spot or COMEX futures.

## 3. Gold macro-news intelligence engine

Build this as a dedicated service with separate capabilities, not a single LLM prompt that guesses direction.

### A. Event calendar ingestion (deterministic source of truth)

Prioritize official sources:
- BLS releases: https://www.bls.gov/schedule/
- BEA releases (PCE, GDP, income/outlays): https://www.bea.gov/news/schedule
- Federal Reserve/FOMC calendar: https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
- For broader international events, a licensed calendar provider may supplement official feeds. Trading Economics documents actual, consensus, previous and point-in-time calendar data: https://tradingeconomics.com/calendar/api

Every event record must store:
- event_id, country, currency, event_name, category, scheduled_at_utc, scheduled_at_tehran
- source_url, source_provider, retrieved_at, last_verified_at
- impact_level, actual, consensus, previous, revision, units
- status: scheduled / released / delayed / cancelled / unverified
- confidence and provenance.

Never fabricate a calendar event, release time, consensus or actual value. If sources disagree or timestamp is unverified, mark it unverified and do not use it as a precise trading blackout.

### B. Gold relevance classifier

Score event relevance to gold, not just generic calendar impact:
- US monetary policy: FOMC decision, statement, minutes, Powell press conference, Fed speakers.
- US inflation: CPI, core CPI, PCE/core PCE, PPI (secondary).
- US labour: NFP, unemployment rate, average hourly earnings, jobless claims, JOLTS.
- US growth: GDP, ISM manufacturing/services, retail sales.
- Rates/FX: Treasury yields and USD/DXY movement where a reliable data feed exists.
- Other regions: ECB/BoE/PBoC decisions and key inflation/growth releases, weighted by demonstrated gold impact.
- Unscheduled geopolitical, sanctions, conflict and central-bank headlines: only when source credibility and timestamp can be verified.

Do not map "strong data = gold down" as a hard rule. Market reaction depends on surprise versus consensus, revisions, real yields, USD, positioning and risk regime. The event engine should describe scenarios and uncertainty; price confirmation remains separate.

### C. News surprise and cross-market context

When data is released:
1. Compare actual vs consensus and previous; retain revisions.
2. Normalize surprise by historical release dispersion where available.
3. Classify the release as positive/negative/neutral surprise for the relevant macro variable, not directly bullish/bearish gold.
4. Observe gold response, USD/DXY, US yields/real yields if reliable data is connected.
5. Detect whether price confirms, fades or contradicts the initial reaction.
6. If cross-market inputs are missing, explicitly lower confidence; never infer missing values.

### D. News risk state machine

Suggested initial states, to be calibrated by event type and measured spread/volatility:
- NORMAL: no imminent high-impact event; normal technical engine allowed.
- PRE_EVENT: high-impact event approaching; no fresh market entry inside a configurable pre-event window.
- RELEASE_SHOCK: event timestamp reached; block fresh entries while spread/volatility are abnormal.
- PRICE_DISCOVERY: after release, wait for spread normalization and a closed 5m/15m structure; no blind first-candle chase.
- POST_EVENT_CONFIRMED: technical setup may resume only after quotes normalize and a valid structure/entry exists.
- DATA_UNAVAILABLE: calendar stale, source unavailable or event timestamp uncertain; gold news-sensitive strategy is restricted or disabled according to policy.

Initial research windows can be tested (not hardcoded as validated): 15–30 minutes before tier-1 releases, and a post-release pause until at least one or more closed 5m/15m bars plus normal spread. FOMC decision and press conference should be treated as separate event windows. Tune per event class using historical spread and volatility, not intuition alone.

### E. News summarizer / analyst

LLM can:
- summarize official release text and credible news,
- extract named entities, event time and affected macro variables,
- identify conflicting reports and source quality,
- explain possible transmission channels to gold,
- produce bullish/base/bearish scenarios with evidence and uncertainty.

LLM must not:
- invent missing facts or exact event times,
- make a trade decision from a headline alone,
- override execution, spread, stop or risk checks,
- turn sentiment into a directional signal without price confirmation,
- present unverified social posts as facts.

Keep source text, URL, publication time, retrieval time, model output and confidence for audit. Use source hierarchy: official agencies/central banks first; established wire services second; other sources only corroboratively. For breaking geopolitical news require corroboration from independent credible sources.

## 4. Gold-specific technical strategy profiles

Keep XAUUSDT and PAXGUSDT as independent symbols and test them separately.

### Profile XAUUSDT (gold-linked perpetual)
Candidate setups:
1. Asia range sweep → reclaim → displacement/structure shift → retest.
2. London/NY opening range breakout → close outside → retest/hold.
3. Trend pullback in 1h structure direction during liquid sessions.

Features:
- prior day high/low, Asia high/low, London opening range, confirmed 1h swing zones
- 1h/4h structure, 30m setup, 15m trigger (or 15m setup/trigger when validated)
- ATR-normalized stop distance and next opposing structure target
- current bid/ask, spread, depth, funding, mark/index price basis and quote age
- news risk state from the dedicated event engine.

### Profile PAXGUSDT (PAXG-backed perpetual)
Start with the same candidate hypotheses but independently validate:
- price basis against XAUUSDT and, if available, external spot gold/PAXG reference
- liquidity, depth, spread, trading hours, funding and gap behaviour
- whether session patterns are stable on this venue
- whether the token's underlying market/reference differs when traditional gold markets are closed.

Do not copy XAUUSDT absolute price levels, volatility thresholds, session windows or stops to PAXGUSDT.

## 5. Gold entry contract

Every signal must be valid at issuance:
- generate technical candidate from completed candles only;
- fetch a fresh two-sided order book after analysis;
- LONG uses Ask; SHORT uses Bid;
- reject stale/crossed/empty book, abnormal spread/depth or quote age;
- keep structural stop and targets anchored to actual swing/zone levels;
- recalculate stop distance and net R:R from the exact executable quote;
- reject if price has already run beyond the maximum chase distance, the structural invalidation is crossed, or target space is inadequate;
- include signal timestamp, quote timestamp, timezone, instrument, setup timeframe, session, event risk state, expiry and estimated friction;
- signal expiry must be short and explicit. It is not a promise of a fill.

## 6. Validation plan

- Build separate datasets for XAUUSDT and PAXGUSDT; do not merge.
- Obtain enough historical data for 15m, 30m, 1h and 4h; verify candle timezone, missing bars, venue trading breaks and symbol listing start.
- Obtain historical bid/ask/spread/depth and funding where possible. If unavailable, label backtest as incomplete and stress-test friction.
- Build event-time snapshots with point-in-time consensus/actual/revisions. Avoid look-ahead from revised calendars or news.
- Test each setup by session, event class, timeframe and regime; compare with a no-news-filter baseline and a simple event blackout baseline.
- Include event-day and non-event-day breakdown, post-release slippage, stop gaps, MAE/MFE, expectancy, PF, drawdown and confidence intervals.
- Use chronological walk-forward and a final untouched holdout. No optimization on the final holdout.
- Do not activate news-based directional scoring until it beats the simple blackout/no-news baseline out of sample.
- No live signal publishing until out-of-sample and forward paper tests are robust.

## 7. Immediate implementation sequence

1. Confirm exact XAUUSDT and PAXGUSDT contract metadata from TheTrueTrade API: contract type, index/mark source, tick size, min quantity, trading hours, funding, fees, risk limits.
2. Verify API candle history and order-book coverage for both symbols; compare exchange quotes to an external gold reference for basis monitoring.
3. [Implemented] Add `Asia/Tehran`, `Europe/London`, `America/New_York` timezone-aware session service and DST tests; gold scan output now labels the active session in Tehran time.
4. [Pending] Implement official calendar ingestion and event database; use a licensed provider only as supplementary coverage.
5. [Implemented as a pure module] Deterministic gold event risk state machine with stale-calendar fail-closed behavior; it is not connected to a live calendar feed yet.
6. Add news summarizer with source citations and uncertainty; keep it advisory, not a signal override.
7. Add independent XAU/PAXG strategy profiles and backtest separately.
8. Keep publishing approval locked.

## Sources

- TheTrueTrade TradFi launch and listed XAUUSDT/PAXGUSDT markets: https://thetruetrade2.zendesk.com/hc/en-us/articles/50635337030673-TradFi-Is-Now-on-TheTrueTrade-10-New-Markets-Are-Live
- TheTrueTrade contract details, funding, OI and risk limits: https://www.thetruetrade.io/help-center/article/contract-details-overview
- BLS official release calendar: https://www.bls.gov/schedule/
- BEA official release schedule: https://www.bea.gov/news/schedule
- Federal Reserve FOMC calendars: https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm
- Trading Economics calendar API and point-in-time data: https://tradingeconomics.com/calendar/api
- Iwatsubo, Watkins & Xu (2018), intraday seasonality in gold/platinum futures: https://doi.org/10.1016/j.jcomm.2018.05.001
- Sobti et al. (2021), macro news and round-the-clock gold price discovery: https://doi.org/10.1016/j.irfa.2021.101893
- Who sets the price of gold, London or New York?: https://doi.org/10.1002/fut.21775
- XAUUSD average hourly range/session study (2026): https://quantex.com.sg/research/2026-10-18-gold-range-by-hour/
- Intraday precious-metals seasonality: https://doi.org/10.1371/journal.pone.0174232
- Intraday technical trading in China's gold market (2022), warning on data snooping/costs/OOS: https://doi.org/10.1016/j.intfin.2021.101481


## Implementation update (2026-12-19)

- TheTrueTrade scan now requests closed 15m, 30m and 1h candle histories. The strategy independently evaluates the 30m Sweep/Displacement/FVG setup only when no valid 15m setup exists; 30m is not a second confirmation vote. The chosen timeframe is attached to the candidate and displayed in the scan result. Paper outcomes continue to be monitored on closed 15m candles, which is the finer interval.
- Added timezone-aware session labels with IANA zones for Tokyo, London and New York, converted to Tehran time. This is contextual metadata only; the windows are research approximations, not venue-specific trading-hour guarantees.
- Added a deterministic macro-event risk state machine: NORMAL, PRE_EVENT, RELEASE_SHOCK, PRICE_DISCOVERY and DATA_UNAVAILABLE. Stale or missing calendar freshness fails closed. It currently accepts verified event records but has no live calendar ingestion adapter; therefore it does not yet block live gold entries or claim news awareness.
- XAUUSDT and PAXGUSDT are recognized for session labelling only. Their independent contract metadata, basis, funding, liquidity and strategy profiles still require verification and separate validation.


## Telegram channel publishing update (2026-12-19)

- Added `gold_news_publisher.py`: polls free official Federal Reserve monetary-policy and BLS RSS feeds, filters gold-relevant headlines, converts publication times to `Asia/Tehran`, and deduplicates items in `published_gold_news.json`. If a licensed Trading Economics API key is configured, it additionally sends high-impact calendar reminders (within 60 minutes) and released-result notices (within 20 minutes when Actual is populated).
- Messages include event, country, Tehran time, calendar importance, source and (after release) actual/forecast/previous. They explicitly do not claim a bullish/bearish gold direction.
- News publication is independently gated by `TELEGRAM_NEWS_ENABLED=true`; it does not require `TELEGRAM_STRATEGY_APPROVED=true`. Signal publication remains separately locked.
- Added a dedicated XAUUSDT/PAXGUSDT Telegram signal template. Crypto signals retain their separate layout. Fixed escaped-newline output so signal fields and deduplication timestamps parse as separate lines.
- Added tests for event relevance, UTC-to-Tehran conversion, upcoming/released news messages, and separate gold/crypto signal layouts.

### Provider and activation requirements

Trading Economics documents its authenticated calendar endpoint and event fields (Date, Event, Importance, Actual, Forecast, Previous, Source, SourceURL). API access is subscription/plan dependent; see https://docs.tradingeconomics.com/economic_calendar/snapshot/ and https://tradingeconomics.com/api/pricing.aspx. No key is bundled in the repository.

To activate news delivery in GitHub Actions, configure repository Actions secrets:
- `TELEGRAM_NEWS_ENABLED=true`
- `TRADING_ECONOMICS_API_KEY=<your licensed API key>`

The existing `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHANNEL_ID` are also required. The news sender runs on the existing 15-minute scheduled workflow. Until the provider key and enable flag are configured, no news is sent; missing credentials fail closed. A 15-minute polling cadence is not a real-time breaking-news feed, and this first version covers scheduled macro calendar events rather than unscheduled geopolitical headlines.


## News-to-gold decision overlay and paper follow-up (2026-12-19)

- Added `gold_macro.py`: high-importance US calendar releases are compared with forecast (Actual vs Forecast), using event-family polarity as a research hypothesis, not a standalone directional rule.
- Hotter inflation / stronger activity or labor data is generally classified as USD-supportive and gold-negative; higher unemployment/claims is generally classified as USD-negative and gold-supportive. The result is only a provisional macro bias.
- The bias is accepted only when at least two fully closed 15m candles after the release move in the same direction by at least 0.25 ATR and the 1h EMA50/EMA200 regime and price location agree. Conflicting releases, missing actual/forecast, insufficient post-release candles, or an upcoming high-impact event inside 15 minutes return NEUTRAL / no new gold entry.
- If the calendar key is configured but the calendar request fails, new gold entries fail closed for that scan. If no calendar key is configured, news cannot be scored against consensus; technical analysis continues without claiming a news-derived direction.
- The scan explicitly includes XAUUSDT and PAXGUSDT when listed by the exchange, rather than allowing volume ranking to silently exclude them. Gold signal messages now include the macro status.
- Added a scheduled paper monitor that invokes the same scan/ledger path without publishing signals. Gold and crypto records share TP/SL/TIME handling; the Telegram `/report` output now breaks XAUUSDT and PAXGUSDT outcomes out separately.
- GitHub Actions attempts to carry the SQLite ledger between scheduled runs using cache and uploads a 30-day JSON report artifact. Cache is best-effort, not a durable database guarantee. A continuously running bot on a host with a persistent volume is still required for dependable long-term forward monitoring.

### Important limitations

The current directional macro overlay uses event surprise plus XAU/PAXG price confirmation and 1h trend. DXY and US real-yield confirmation are not yet wired because the exchange connector's verified instrument catalogue for those series has not been established. It must not fabricate those inputs. The overlay is not yet validated by a sufficiently large event-by-event historical replay; it remains paper-only.
