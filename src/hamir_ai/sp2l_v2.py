"""SP2L V2 research detector.

This is a deliberately isolated, paper-only formalization of the supplied
SP2L lesson: a real pressure/imbalance gap, a directional spike, a first
controlled pullback, and a separately confirmed second leg. It is not a
production release and never places orders.
"""
from __future__ import annotations

from math import isfinite

from hamir_ai.exchange.models import Candle
from hamir_ai.indicators import atr
from hamir_ai.strategy import SignalCandidate, _bounded_magic_cat_targets, _structure_targets, _valid_series


def evaluate_sp2l_v2_research(
    candles: list[Candle], *, timeframe: str = "15m",
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    interval = 900 if timeframe == "15m" else 1800 if timeframe == "30m" else 0
    if not interval or len(candles) < 60:
        return None
    if any(b.timestamp - a.timestamp != interval for a, b in zip(candles, candles[1:])):
        return None
    if not _prevalidated and not _valid_series(candles):
        return None

    # Last five closed bars: pre-spike, spike, gap completion, pullback, trigger.
    pre, spike, gap_bar, pullback, trigger = candles[-5:]
    atr_value = atr(candles[-100:], 14) if len(candles) >= 100 else atr(candles, 14)
    if not isfinite(atr_value) or atr_value <= 0:
        return None

    span = spike.high - spike.low
    body = abs(spike.close - spike.open)
    if span <= 0 or body < 1.2 * atr_value or body / span < 0.62:
        return None

    pad = max(0.15 * atr_value, trigger.close * 0.0003)
    if spike.close > spike.open:
        side = "LONG"
        gap_low, gap_high = pre.high, gap_bar.low
        gap_valid = gap_high > gap_low
        close_location = (spike.close - spike.low) / span
        retracement = (spike.close - pullback.low) / body
        pullback_valid = (
            close_location >= 0.75
            and 0.15 <= retracement <= 0.65
            and pullback.low > spike.low
            and pullback.close > spike.open
            and pullback.low <= gap_high
        )
        second_leg = (
            trigger.close > trigger.open
            and trigger.close > pullback.high
            and trigger.close - spike.close <= atr_value
        )
        stop = min(spike.low, pullback.low) - pad
    elif spike.close < spike.open:
        side = "SHORT"
        gap_low, gap_high = gap_bar.high, pre.low
        gap_valid = gap_high > gap_low
        close_location = (spike.high - spike.close) / span
        retracement = (pullback.high - spike.close) / body
        pullback_valid = (
            close_location >= 0.75
            and 0.15 <= retracement <= 0.65
            and pullback.high < spike.high
            and pullback.close < spike.open
            and pullback.high >= gap_low
        )
        second_leg = (
            trigger.close < trigger.open
            and trigger.close < pullback.low
            and spike.close - trigger.close <= atr_value
        )
        stop = max(spike.high, pullback.high) + pad
    else:
        return None

    if not (gap_valid and pullback_valid and second_leg):
        return None

    entry = trigger.close
    risk = entry - stop if side == "LONG" else stop - entry
    if risk <= 0 or risk >= entry * 0.015:
        return None
    structural_targets = _structure_targets(candles, side, entry, risk)
    # A missing nearby swing target must not erase an otherwise valid research
    # setup. Use conservative R-multiple fallback levels, still bounded by the
    # shared target validator; production promotion requires OOS validation.
    fallback_targets = (
        [entry + risk * multiple for multiple in (1.5, 2.0, 3.0)]
        if side == "LONG"
        else [entry - risk * multiple for multiple in (1.5, 2.0, 3.0)]
    )
    targets = _bounded_magic_cat_targets(
        entry, side, structural_targets or fallback_targets,
    )
    if targets is None:
        targets = _bounded_magic_cat_targets(entry, side, fallback_targets)
    if targets is None:
        return None
    rr = [abs(level - entry) / risk for level in targets]
    if rr[0] < 1.2 or any(b <= a for a, b in zip(rr, rr[1:])):
        return None

    return SignalCandidate(
        side=side, score=84, entry_reference=entry, stop=stop,
        targets=targets,
        setup_type=f"SP2L_V2_GAP_SECOND_LEG_{timeframe.upper()}_RESEARCH",
        reasons=(
            "SP2L V2 research: directional spike body >=1.2 ATR and >=62% of candle range",
            "three-candle pressure gap is present; gap is mandatory for this SP2L variant only",
            "first pullback respects spike origin and retraces 15%-65% of impulse body",
            "second leg is confirmed by a separate closed-candle break of pullback structure",
            "stop is beyond spike-origin invalidation; targets use structure and TP1 >=1.2R",
            "paper-only: live quote, spread, expiry and fill checks are still required",
        ),
        timeframe=timeframe,
    )
