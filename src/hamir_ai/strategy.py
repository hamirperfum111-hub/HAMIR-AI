"""Conservative, closed-candle HSLTC candidate signal rules.

This module emits research candidates only. It never places orders or publishes signals.
"""
from __future__ import annotations

from dataclasses import dataclass
from hamir_ai.exchange.models import Candle
from hamir_ai.indicators import IndicatorSnapshot, calculate_indicators


@dataclass(frozen=True)
class SignalCandidate:
    side: str
    score: int
    entry_reference: float
    stop: float
    targets: tuple[float, float, float]
    reasons: tuple[str, ...]


def _snapshot(candles: list[Candle]) -> IndicatorSnapshot | None:
    if len(candles) < 200:
        return None
    try:
        return calculate_indicators(candles[-500:])
    except ValueError:
        return None


def evaluate_hsltc(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    min_score: int = 75,
    tp1_pct: float = 0.006,
    tp2_pct: float = 0.009,
    tp3_pct: float = 0.010,
    atr_stop_multiple: float = 1.2,
    min_adx: float = 18.0,
) -> SignalCandidate | None:
    """Evaluate the latest fully closed 15m bar against closed 30m/1h context."""
    if not candles_15m or not candles_30m or not candles_1h:
        return None
    s15, s30, s60 = map(_snapshot, (candles_15m, candles_30m, candles_1h))
    if s15 is None or s30 is None or s60 is None:
        return None
    last = candles_15m[-1]
    if last.close <= 0 or s15.atr14 <= 0:
        return None

    long_regime = s60.ema50 > s60.ema200 and last.close > s60.ema200
    short_regime = s60.ema50 < s60.ema200 and last.close < s60.ema200
    long_confirm = s30.ema20 >= s30.ema50 and candles_30m[-1].close > s30.ema50
    short_confirm = s30.ema20 <= s30.ema50 and candles_30m[-1].close < s30.ema50
    long_momentum = (
        last.close > s15.ema20 and last.close > s15.vwap
        and s15.macd_histogram > 0 and 45 <= s15.rsi14 <= 70
    )
    short_momentum = (
        last.close < s15.ema20 and last.close < s15.vwap
        and s15.macd_histogram < 0 and 30 <= s15.rsi14 <= 55
    )
    if s15.adx14 < min_adx:
        return None

    side = "LONG" if long_regime and long_confirm and long_momentum else (
        "SHORT" if short_regime and short_confirm and short_momentum else None
    )
    if side is None:
        return None

    entry = last.close
    risk = max(s15.atr14 * atr_stop_multiple, entry * 0.0025)
    if side == "LONG":
        stop = entry - risk
        targets = tuple(entry * (1 + p) for p in (tp1_pct, tp2_pct, tp3_pct))
        if stop <= 0:
            return None
        reasons = ("1h bullish regime", "30m trend confirmation", "15m momentum and VWAP confirmation", "ADX trend-strength filter")
    else:
        stop = entry + risk
        targets = tuple(entry * (1 - p) for p in (tp1_pct, tp2_pct, tp3_pct))
        reasons = ("1h bearish regime", "30m trend confirmation", "15m momentum and VWAP confirmation", "ADX trend-strength filter")

    # Score is a confluence score, never a win probability.
    score = 25 + 20 + 25 + 15 + 15
    if score < min_score:
        return None
    return SignalCandidate(side, score, entry, stop, targets, reasons)
