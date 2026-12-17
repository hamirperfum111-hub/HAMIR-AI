"""Deterministic, strategy-neutral technical indicators.

These functions calculate descriptive features only. They do not issue LONG/SHORT
signals or make trade decisions. Input candles must be chronological and closed.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite, sqrt

from hamir_ai.exchange.models import Candle


@dataclass(frozen=True)
class IndicatorSnapshot:
    ema20: float
    ema50: float
    ema200: float
    rsi14: float
    macd: float
    macd_signal: float
    macd_histogram: float
    atr14: float
    adx14: float
    bollinger_upper20: float
    bollinger_middle20: float
    bollinger_lower20: float
    vwap: float


def _validate(candles: list[Candle], minimum: int) -> None:
    if len(candles) < minimum:
        raise ValueError(f"at least {minimum} candles are required")
    times = [c.timestamp for c in candles]
    if times != sorted(times) or len(times) != len(set(times)):
        raise ValueError("candles must be strictly chronological without duplicates")
    if any(not all(isfinite(v) for v in (c.open, c.high, c.low, c.close, c.volume)) for c in candles):
        raise ValueError("candle data must be finite")
    if any(
        c.open <= 0 or c.high <= 0 or c.low <= 0 or c.close <= 0 or c.volume < 0
        or c.high < max(c.open, c.close, c.low)
        or c.low > min(c.open, c.close, c.high)
        for c in candles
    ):
        raise ValueError("candles contain invalid OHLCV relationships")


def ema(values: list[float], period: int) -> float:
    if period < 1 or len(values) < period:
        raise ValueError("not enough values for EMA")
    alpha = 2.0 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = alpha * value + (1 - alpha) * result
    return result


def _ema_series(values: list[float], period: int) -> list[float]:
    if period < 1 or len(values) < period:
        raise ValueError("not enough values for EMA series")
    alpha = 2.0 / (period + 1)
    current = sum(values[:period]) / period
    result = [current]
    for value in values[period:]:
        current = alpha * value + (1 - alpha) * current
        result.append(current)
    return result


def rsi(values: list[float], period: int = 14) -> float:
    if period < 1 or len(values) <= period:
        raise ValueError("not enough values for RSI")
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = ((period - 1) * avg_gain + gain) / period
        avg_loss = ((period - 1) * avg_loss + loss) / period
    if avg_loss == 0:
        return 100.0 if avg_gain > 0 else 50.0
    if avg_gain == 0:
        return 0.0
    return 100.0 - (100.0 / (1.0 + avg_gain / avg_loss))


def _true_ranges(candles: list[Candle]) -> list[float]:
    result = []
    for i, candle in enumerate(candles):
        previous_close = candles[i - 1].close if i else candle.close
        result.append(max(
            candle.high - candle.low,
            abs(candle.high - previous_close),
            abs(candle.low - previous_close),
        ))
    return result


def atr(candles: list[Candle], period: int = 14) -> float:
    if period < 1 or len(candles) < period:
        raise ValueError("not enough candles for ATR")
    values = _true_ranges(candles)
    current = sum(values[:period]) / period
    for value in values[period:]:
        current = ((period - 1) * current + value) / period
    return current


def adx(candles: list[Candle], period: int = 14) -> float:
    if period < 2 or len(candles) < (2 * period):
        raise ValueError("not enough candles for ADX")
    plus_dm: list[float] = []
    minus_dm: list[float] = []
    tr: list[float] = []
    for i, candle in enumerate(candles):
        if i == 0:
            up = down = 0.0
            prev_close = candle.close
        else:
            prev = candles[i - 1]
            up = candle.high - prev.high
            down = prev.low - candle.low
            prev_close = prev.close
        plus_dm.append(up if up > down and up > 0 else 0.0)
        minus_dm.append(down if down > up and down > 0 else 0.0)
        tr.append(max(candle.high - candle.low, abs(candle.high - prev_close), abs(candle.low - prev_close)))

    smooth_tr = sum(tr[1:period + 1])
    smooth_plus = sum(plus_dm[1:period + 1])
    smooth_minus = sum(minus_dm[1:period + 1])
    dx_values = []
    for i in range(period, len(candles)):
        if i > period:
            smooth_tr = smooth_tr - smooth_tr / period + tr[i]
            smooth_plus = smooth_plus - smooth_plus / period + plus_dm[i]
            smooth_minus = smooth_minus - smooth_minus / period + minus_dm[i]
        if smooth_tr == 0:
            dx_values.append(0.0)
            continue
        plus_di = 100.0 * smooth_plus / smooth_tr
        minus_di = 100.0 * smooth_minus / smooth_tr
        denominator = plus_di + minus_di
        dx_values.append(0.0 if denominator == 0 else 100.0 * abs(plus_di - minus_di) / denominator)
    if len(dx_values) < period:
        raise ValueError("not enough directional movement values for ADX")
    current = sum(dx_values[:period]) / period
    for value in dx_values[period:]:
        current = ((period - 1) * current + value) / period
    return current


def bollinger(values: list[float], period: int = 20, deviations: float = 2.0) -> tuple[float, float, float]:
    if period < 2 or len(values) < period or deviations <= 0:
        raise ValueError("invalid Bollinger inputs")
    window = values[-period:]
    middle = sum(window) / period
    variance = sum((value - middle) ** 2 for value in window) / period
    width = deviations * sqrt(variance)
    return middle + width, middle, middle - width


def vwap(candles: list[Candle]) -> float:
    total_volume = sum(c.volume for c in candles)
    if total_volume <= 0:
        raise ValueError("positive volume is required for VWAP")
    return sum(((c.high + c.low + c.close) / 3) * c.volume for c in candles) / total_volume


def calculate_indicators(candles: list[Candle]) -> IndicatorSnapshot:
    _validate(candles, 200)
    closes = [c.close for c in candles]
    fast = ema(closes, 12)
    slow = ema(closes, 26)
    macd_line = fast - slow
    # Signal line is computed from the full historical MACD series to avoid
    # treating only the final point as a complete signal history.
    ema12_series = _ema_series(closes, 12)
    ema26_series = _ema_series(closes, 26)
    macd_series = [
        fast_value - slow_value
        for fast_value, slow_value in zip(ema12_series[-len(ema26_series):], ema26_series)
    ]
    signal = ema(macd_series, 9)
    upper, middle, lower = bollinger(closes, 20, 2.0)
    return IndicatorSnapshot(
        ema20=ema(closes, 20),
        ema50=ema(closes, 50),
        ema200=ema(closes, 200),
        rsi14=rsi(closes, 14),
        macd=macd_line,
        macd_signal=signal,
        macd_histogram=macd_line - signal,
        atr14=atr(candles, 14),
        adx14=adx(candles, 14),
        bollinger_upper20=upper,
        bollinger_middle20=middle,
        bollinger_lower20=lower,
        vwap=vwap(candles[-96:]),
    )
