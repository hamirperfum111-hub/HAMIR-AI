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


def evaluate_gold_15m(
    candles_15m: list[Candle], candles_1h: list[Candle]
) -> SignalCandidate | None:
    """Find a gold-specific 15m sweep/reclaim with local structure break.

    The 1h series is required for context/data-quality audit but is not a hard
    directional veto: a valid local reversal may form against the 1h regime.
    Macro blackout/confirmation is handled by the separate gold macro engine.
    """
    if not _valid(candles_15m, 900, 220) or not _valid(candles_1h, 3600, 200):
        return None
    last = candles_15m[-1]
    prior = candles_15m[-15:-3]
    micro = candles_15m[-3:-1]
    if len(prior) != 12 or len(micro) != 2:
        return None
    atr15 = atr(candles_15m[-100:], 14)
    if atr15 <= 0:
        return None
    prior_low = min(c.low for c in prior)
    prior_high = max(c.high for c in prior)
    micro_high = max(c.high for c in micro)
    micro_low = min(c.low for c in micro)
    pad = max(0.15 * atr15, last.close * 0.0003)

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
        return None
    if risk <= 0 or reward <= 0 or reward / risk < 1.2 or risk >= entry * 0.015:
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
        setup_type="GOLD_15M_SWEEP_RECLAIM",
        reasons=(
            "gold-only 15m liquidity sweep and reclaim",
            "15m close breaks the preceding two-bar micro structure",
            "ATR-normalized stop beyond the sweep extreme",
            "1h context is descriptive and does not veto a confirmed local reversal",
            "official macro blackout and price-reaction overlay evaluated separately",
        ),
        timeframe="15m",
    )
