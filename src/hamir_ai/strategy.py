"""Conservative, closed-candle HSLTC candidate signal rules.

Research candidates only: this module never places orders or publishes signals.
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
    """Evaluate the latest closed 15m bar against closed 30m/1h context."""
    if not candles_15m or not candles_30m or not candles_1h:
        return None
    if not (0 < tp1_pct < tp2_pct <= tp3_pct < 0.1) or atr_stop_multiple <= 0:
        raise ValueError("invalid target or stop parameters")
    s15, s30, s60 = map(_snapshot, (candles_15m, candles_30m, candles_1h))
    if s15 is None or s30 is None or s60 is None:
        return None
    last = candles_15m[-1]
    if last.close <= 0 or s15.atr14 <= 0:
        return None

    long_regime = s60.ema50 > s60.ema200 and candles_1h[-1].close > s60.ema200
    short_regime = s60.ema50 < s60.ema200 and candles_1h[-1].close < s60.ema200
    long_confirm = s30.ema20 >= s30.ema50 and candles_30m[-1].close > s30.ema50
    short_confirm = s30.ema20 <= s30.ema50 and candles_30m[-1].close < s30.ema50
    if long_regime and long_confirm:
        side = "LONG"
    elif short_regime and short_confirm:
        side = "SHORT"
    else:
        return None

    volume_window = candles_15m[-21:-1]
    average_volume = sum(c.volume for c in volume_window) / len(volume_window) if volume_window else 0
    volume_confirm = average_volume > 0 and last.volume >= average_volume
    if side == "LONG":
        checks = (
            (25, long_regime, "1h bullish regime"),
            (20, long_confirm, "30m bullish confirmation"),
            (10, last.close > s15.ema20, "15m close above EMA20"),
            (10, last.close > s15.vwap, "15m close above VWAP"),
            (10, s15.macd_histogram > 0, "positive MACD histogram"),
            (10, 45 <= s15.rsi14 <= 70, "RSI in bullish operating band"),
            (10, s15.adx14 >= min_adx, "ADX trend-strength filter"),
            (5, volume_confirm, "volume at/above 20-bar average"),
        )
    else:
        checks = (
            (25, short_regime, "1h bearish regime"),
            (20, short_confirm, "30m bearish confirmation"),
            (10, last.close < s15.ema20, "15m close below EMA20"),
            (10, last.close < s15.vwap, "15m close below VWAP"),
            (10, s15.macd_histogram < 0, "negative MACD histogram"),
            (10, 30 <= s15.rsi14 <= 55, "RSI in bearish operating band"),
            (10, s15.adx14 >= min_adx, "ADX trend-strength filter"),
            (5, volume_confirm, "volume at/above 20-bar average"),
        )
    score = sum(weight for weight, passed, _ in checks if passed)
    reasons = tuple(label for _, passed, label in checks if passed)
    if score < min_score or s15.adx14 < min_adx:
        return None

    entry = last.close
    risk = max(s15.atr14 * atr_stop_multiple, entry * 0.0025)
    if side == "LONG":
        stop = entry - risk
        targets = tuple(entry * (1 + p) for p in (tp1_pct, tp2_pct, tp3_pct))
    else:
        stop = entry + risk
        targets = tuple(entry * (1 - p) for p in (tp1_pct, tp2_pct, tp3_pct))
    if stop <= 0:
        return None
    return SignalCandidate(side, score, entry, stop, targets, reasons)
