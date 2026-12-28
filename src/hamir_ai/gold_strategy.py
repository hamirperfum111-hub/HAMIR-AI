"""Separate 15m gold-only sweep/reclaim strategy.

Research and paper mode only. It is intentionally not the crypto HSLTC engine
and does not use the Super-Risky 5m EMA200 evaluator.
"""
from __future__ import annotations

from math import isfinite

from hamir_ai.exchange.models import Candle
from hamir_ai.indicators import atr
from hamir_ai.strategy import SignalCandidate


def _valid(candles: list[Candle], interval_seconds: int, minimum: int) -> bool:
    if len(candles) < minimum:
        return False
    times = [c.timestamp for c in candles]
    if times != sorted(times) or len(times) != len(set(times)):
        return False
    if any(b - a != interval_seconds for a, b in zip(times, times[1:])):
        return False
    return all(
        all(isfinite(v) for v in (c.open, c.high, c.low, c.close, c.volume))
        and min(c.open, c.high, c.low, c.close) > 0
        and c.volume >= 0
        and c.high >= max(c.open, c.close, c.low)
        and c.low <= min(c.open, c.close, c.high)
        for c in candles
    )


def _evaluate_gold_timeframe(
    candles: list[Candle], candles_1h: list[Candle], *,
    interval_seconds: int, timeframe: str,
    diagnostics: list[str] | None = None,
) -> SignalCandidate | None:
    """Evaluate the same price-action setup independently on 15m or 30m bars.

    The engine needs 100 execution bars for ATR/structure and only a small
    validated 1h context sample; requiring 200 hourly bars here was redundant
    because this evaluator never uses an hourly EMA or hourly direction veto.
    """
    def reject(reason: str) -> None:
        if diagnostics is not None:
            diagnostics.append(f"GOLD_{timeframe.upper()}_{reason}")

    if len(candles) < 100:
        reject("INSUFFICIENT_EXECUTION_HISTORY")
        return None
    if not _valid(candles, interval_seconds, 100):
        reject("INVALID_EXECUTION_CANDLE_SERIES")
        return None
    # 1h is descriptive context for this technical engine, not a directional
    # veto. If present it must be well-formed; if absent, local 15m/30m
    # structure may still qualify. News-confirmed macro entries separately
    # require the full 200-hour confirmation history in assess_gold_macro.
    if candles_1h and not _valid(candles_1h, 3600, 3):
        reject("INVALID_OPTIONAL_1H_CONTEXT")
        return None
    last = candles[-1]
    prior = candles[-15:-3]
    micro = candles[-3:-1]
    if len(prior) != 12 or len(micro) != 2:
        return None
    atr_value = atr(candles[-100:], 14)
    if atr_value <= 0:
        reject("ATR_UNAVAILABLE")
        return None
    prior_low = min(c.low for c in prior)
    prior_high = max(c.high for c in prior)
    micro_high = max(c.high for c in micro)
    micro_low = min(c.low for c in micro)
    pad = max(0.15 * atr_value, last.close * 0.0003)

    if (last.low < prior_low and last.close > prior_low
            and last.close > last.open and last.close > micro_high):
        side = "LONG"
        entry = last.close
        stop = last.low - pad
        target1 = prior_high
        risk = entry - stop
        reward = target1 - entry
    elif (last.high > prior_high and last.close < prior_high
            and last.close < last.open and last.close < micro_low):
        side = "SHORT"
        entry = last.close
        stop = last.high + pad
        target1 = prior_low
        risk = stop - entry
        reward = entry - target1
    else:
        reject("NO_SWEEP_RECLAIM_MICRO_BREAK")
        return None
    if risk <= 0 or reward <= 0:
        reject("INVALID_STRUCTURAL_RISK_OR_REWARD")
        return None
    if reward / risk < 1.2:
        reject("TP1_NET_RR_BELOW_1_2")
        return None
    if risk >= entry * 0.015:
        reject("STRUCTURAL_STOP_EXCEEDS_1_5_PERCENT")
        return None

    direction = 1 if side == "LONG" else -1
    target2 = entry + direction * 2.5 * risk
    target3 = entry + direction * 3.5 * risk
    if side == "LONG":
        targets = (target1, max(target2, target1 + 0.25 * risk), max(target3, target2 + 0.25 * risk))
    else:
        targets = (target1, min(target2, target1 - 0.25 * risk), min(target3, target2 - 0.25 * risk))
    return SignalCandidate(
        side=side,
        score=1,
        entry_reference=entry,
        stop=stop,
        targets=targets,
        setup_type=f"GOLD_{timeframe.upper()}_SWEEP_RECLAIM",
        reasons=(
            f"gold-only {timeframe} liquidity sweep and reclaim",
            f"{timeframe} close breaks the preceding two-bar micro structure",
            "ATR-normalized stop beyond the sweep extreme",
            "1h context is descriptive and does not veto a confirmed local reversal",
            "official macro blackout and price-reaction overlay evaluated separately",
        ),
        timeframe=timeframe,
    )


def evaluate_gold_15m(
    candles_15m: list[Candle], candles_1h: list[Candle],
    *, diagnostics: list[str] | None = None,
) -> SignalCandidate | None:
    return _evaluate_gold_timeframe(
        candles_15m, candles_1h, interval_seconds=900, timeframe="15m",
        diagnostics=diagnostics,
    )


def evaluate_gold_30m(
    candles_30m: list[Candle], candles_1h: list[Candle],
    *, diagnostics: list[str] | None = None,
) -> SignalCandidate | None:
    return _evaluate_gold_timeframe(
        candles_30m, candles_1h, interval_seconds=1800, timeframe="30m",
        diagnostics=diagnostics,
    )



def evaluate_gold_breakout_retest_research(
    candles_15m: list[Candle], candles_30m: list[Candle],
    *, diagnostics: list[str] | None = None,
) -> SignalCandidate | None:
    """Independent gold breakout-and-retest detector; never requires a sweep or FVG.

    It is research-only until the gold-specific chronological validation gate
    is passed. ATR is used only to normalize breakout clearance and stop width.
    """
    def reject(reason: str) -> None:
        if diagnostics is not None:
            diagnostics.append(f"GOLD_BREAKOUT_RETEST_{reason}")

    candidates: list[SignalCandidate] = []
    for candles, timeframe, interval in (
        (candles_15m, "15m", 900), (candles_30m, "30m", 1800),
    ):
        if len(candles) < 100:
            reject(f"{timeframe.upper()}_INSUFFICIENT_HISTORY")
            continue
        if not _valid(candles, interval, 100):
            reject(f"{timeframe.upper()}_INVALID_CANDLES")
            continue
        base = candles[-23:-3]
        breakout = candles[-3]
        retest = candles[-1]
        if len(base) != 20:
            reject(f"{timeframe.upper()}_INVALID_RANGE_WINDOW")
            continue
        atr_value = atr(candles[-100:], 14)
        if atr_value <= 0:
            reject(f"{timeframe.upper()}_ATR_UNAVAILABLE")
            continue
        range_high = max(bar.high for bar in base)
        range_low = min(bar.low for bar in base)
        breakout_range = breakout.high - breakout.low
        if breakout_range <= 0:
            reject(f"{timeframe.upper()}_ZERO_BREAKOUT_RANGE")
            continue
        body_ratio = abs(breakout.close - breakout.open) / breakout_range
        clearance = 0.15 * atr_value
        pad = max(0.12 * atr_value, retest.close * 0.00025)

        if (
            breakout.close > range_high + clearance
            and breakout.close > breakout.open
            and body_ratio >= 0.55
            and retest.low <= range_high + 0.20 * atr_value
            and retest.low >= range_high - 0.50 * atr_value
            and retest.close > range_high
            and retest.close > retest.open
        ):
            side = "LONG"
            entry = retest.close
            stop = min(retest.low, range_high - 0.25 * atr_value) - pad
        elif (
            breakout.close < range_low - clearance
            and breakout.close < breakout.open
            and body_ratio >= 0.55
            and retest.high >= range_low - 0.20 * atr_value
            and retest.high <= range_low + 0.50 * atr_value
            and retest.close < range_low
            and retest.close < retest.open
        ):
            side = "SHORT"
            entry = retest.close
            stop = max(retest.high, range_low + 0.25 * atr_value) + pad
        else:
            reject(f"{timeframe.upper()}_NO_VALID_BREAKOUT_RETEST")
            continue

        risk = entry - stop if side == "LONG" else stop - entry
        if risk <= 0 or risk >= entry * 0.015:
            reject(f"{timeframe.upper()}_STRUCTURAL_RISK_INVALID")
            continue
        direction = 1.0 if side == "LONG" else -1.0
        historical_levels = sorted(
            {
                float(bar.high if side == "LONG" else bar.low)
                for bar in candles[-83:-3]
                if direction * ((bar.high if side == "LONG" else bar.low) - entry) >= 1.2 * risk
            },
            reverse=side == "SHORT",
        )
        fallback = (
            (entry + direction * 1.5 * risk, entry + direction * 2.5 * risk, entry + direction * 3.5 * risk)
        )
        selected = []
        for level in historical_levels:
            if not selected or direction * (level - selected[-1]) >= 0.25 * risk:
                selected.append(level)
            if len(selected) == 3:
                break
        for level in fallback:
            if len(selected) == 3:
                break
            if not selected or direction * (level - selected[-1]) >= 0.25 * risk:
                selected.append(level)
        if len(selected) != 3 or direction * (selected[0] - entry) / risk < 1.2:
            reject(f"{timeframe.upper()}_STRUCTURAL_TARGETS_INVALID")
            continue
        candidates.append(SignalCandidate(
            side=side,
            score=82,
            entry_reference=entry,
            stop=stop,
            targets=(selected[0], selected[1], selected[2]),
            setup_type=f"GOLD_SHADOW_{timeframe.upper()}_BREAKOUT_RETEST_RESEARCH",
            reasons=(
                f"gold-only {timeframe} 20-bar range breakout",
                "breakout candle has directional body and ATR-normalized clearance",
                "subsequent retest holds the broken range boundary",
                "stop is beyond the retest structure; targets use next structural levels or R-multiple fallback",
                "independent of liquidity-sweep and FVG requirements",
            ),
            timeframe=timeframe,
        ))
    if not candidates:
        return None
    return max(candidates, key=lambda candidate: candidate.score)


def choose_gold_entry_instruction(
    side: str, bid: float | None, ask: float | None, *,
    market_max_spread_bps: float = 2.0,
) -> tuple[str, float, float] | None:
    """Choose market or a price-capped marketable limit from live top-of-book.

    LIMIT here is explicitly marketable at best ask (LONG) / best bid (SHORT),
    not a resting passive order. It caps the acceptable execution price and
    therefore needs no unfilled-order state in the paper ledger.
    """
    if side not in {"LONG", "SHORT"} or bid is None or ask is None:
        return None
    if not all(isfinite(v) for v in (bid, ask, market_max_spread_bps)):
        return None
    if bid <= 0 or ask <= bid or market_max_spread_bps < 0:
        return None
    mid = (bid + ask) / 2
    spread_bps = (ask - bid) / mid * 10_000
    order_type = "MARKET" if spread_bps <= market_max_spread_bps else "LIMIT"
    price = ask if side == "LONG" else bid
    return order_type, price, spread_bps
