"""Conservative, closed-candle HSLTC setup evaluator.

Research candidates only. Requires multi-timeframe trend, a 15m trigger,
confirmed market structure, room to the next swing level and viable R/R.
No order placement or signal publication occurs here.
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
    setup_type: str
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class _Structure:
    trend: int  # +1 bullish HH/HL, -1 bearish LH/LL, 0 mixed/unknown
    last_swing_high: float | None
    last_swing_low: float | None
    next_resistance: float | None
    next_support: float | None


def _snapshot(candles: list[Candle]) -> IndicatorSnapshot | None:
    if len(candles) < 200:
        return None
    try:
        return calculate_indicators(candles[-500:])
    except ValueError:
        return None


def _structure(candles: list[Candle], lookback: int = 80) -> _Structure:
    """Find only confirmed 5-bar pivots (two bars to the right are available)."""
    sample = candles[-lookback:]
    highs: list[tuple[int, float]] = []
    lows: list[tuple[int, float]] = []
    for i in range(2, len(sample) - 2):
        bar = sample[i]
        if all(bar.high > sample[j].high for j in (i - 2, i - 1, i + 1, i + 2)):
            highs.append((i, bar.high))
        if all(bar.low < sample[j].low for j in (i - 2, i - 1, i + 1, i + 2)):
            lows.append((i, bar.low))

    last_highs = highs[-2:]
    last_lows = lows[-2:]
    trend = 0
    if len(last_highs) == 2 and len(last_lows) == 2:
        higher_high = last_highs[-1][1] > last_highs[-2][1]
        lower_high = last_highs[-1][1] < last_highs[-2][1]
        higher_low = last_lows[-1][1] > last_lows[-2][1]
        lower_low = last_lows[-1][1] < last_lows[-2][1]
        if higher_high and higher_low:
            trend = 1
        elif lower_high and lower_low:
            trend = -1

    close = sample[-1].close
    resistance = min((value for _, value in highs if value > close), default=None)
    support = max((value for _, value in lows if value < close), default=None)
    return _Structure(
        trend=trend,
        last_swing_high=last_highs[-1][1] if last_highs else None,
        last_swing_low=last_lows[-1][1] if last_lows else None,
        next_resistance=resistance,
        next_support=support,
    )


def _entry_trigger(candles: list[Candle], snapshot: IndicatorSnapshot, side: str) -> str | None:
    """Require a fresh five-bar break or a pullback/reclaim around EMA20."""
    if len(candles) < 6 or snapshot.atr14 <= 0:
        return False
    last = candles[-1]
    previous = candles[-2]
    prior = candles[-6:-1]
    if side == "LONG":
        breakout = last.close > max(c.high for c in prior)
        reclaim = (
            previous.close <= snapshot.ema20
            and last.close > snapshot.ema20
            and last.low <= snapshot.ema20 + 0.20 * snapshot.atr14
        )
        pullback_hold = (
            last.close > snapshot.ema20
            and min(c.low for c in candles[-4:-1]) <= snapshot.ema20 + 0.20 * snapshot.atr14
            and previous.close > snapshot.ema20
        )
    else:
        breakout = last.close < min(c.low for c in prior)
        reclaim = (
            previous.close >= snapshot.ema20
            and last.close < snapshot.ema20
            and last.high >= snapshot.ema20 - 0.20 * snapshot.atr14
        )
        pullback_hold = (
            last.close < snapshot.ema20
            and max(c.high for c in candles[-4:-1]) >= snapshot.ema20 - 0.20 * snapshot.atr14
            and previous.close < snapshot.ema20
        )
    if breakout:
        return "BREAKOUT"
    if reclaim:
        return "EMA20_RECLAIM"
    if pullback_hold:
        return "EMA20_PULLBACK_HOLD"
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

    structure = _structure(candles_15m)
    if structure.trend == (-1 if side == "LONG" else 1):
        return None
    setup_type = _entry_trigger(candles_15m, s15, side)
    if setup_type is None:
        return None

    # Reject late entries that have already expanded beyond the Bollinger envelope.
    if side == "LONG" and last.close > s15.bollinger_upper20:
        return None
    if side == "SHORT" and last.close < s15.bollinger_lower20:
        return None

    volume_window = candles_15m[-21:-1]
    average_volume = sum(c.volume for c in volume_window) / len(volume_window) if volume_window else 0
    volume_confirm = average_volume > 0 and last.volume >= average_volume * 1.05

    if side == "LONG":
        checks = (
            (25, long_regime, "1h bullish regime"),
            (20, long_confirm, "30m bullish confirmation"),
            (10, last.close > s15.ema20, "15m close above EMA20"),
            (8, last.close > s15.vwap, "15m close above rolling 24h VWAP"),
            (8, s15.macd_histogram > 0, "positive MACD histogram"),
            (8, 45 <= s15.rsi14 <= 70, "RSI in bullish operating band"),
            (8, s15.adx14 >= min_adx, "ADX trend-strength filter"),
            (4, volume_confirm, "15m volume expansion"),
            (5, structure.trend == 1, "15m higher-high / higher-low structure"),
            (4, True, f"15m {setup_type.lower()} trigger"),
        )
        swing = structure.last_swing_low
        obstacle = structure.next_resistance
    else:
        checks = (
            (25, short_regime, "1h bearish regime"),
            (20, short_confirm, "30m bearish confirmation"),
            (10, last.close < s15.ema20, "15m close below EMA20"),
            (8, last.close < s15.vwap, "15m close below rolling 24h VWAP"),
            (8, s15.macd_histogram < 0, "negative MACD histogram"),
            (8, 30 <= s15.rsi14 <= 55, "RSI in bearish operating band"),
            (8, s15.adx14 >= min_adx, "ADX trend-strength filter"),
            (4, volume_confirm, "15m volume expansion"),
            (5, structure.trend == -1, "15m lower-high / lower-low structure"),
            (4, True, f"15m {setup_type.lower()} trigger"),
        )
        swing = structure.last_swing_high
        obstacle = structure.next_support

    score = sum(weight for weight, passed, _ in checks if passed)
    reasons = tuple(label for _, passed, label in checks if passed)
    if score < min_score or s15.adx14 < min_adx:
        return None

    entry = last.close
    atr_risk = max(s15.atr14 * atr_stop_multiple, entry * 0.0025)
    # Use a nearby confirmed swing for invalidation; fall back to ATR if it is
    # stale or too distant, rather than placing an oversized structural stop.
    if side == "LONG":
        swing_risk = entry - (swing - 0.15 * s15.atr14) if swing is not None else float("inf")
    else:
        swing_risk = (swing + 0.15 * s15.atr14) - entry if swing is not None else float("inf")
    if entry * 0.0025 <= swing_risk <= s15.atr14 * 1.8:
        risk = max(entry * 0.0025, swing_risk)
    else:
        risk = atr_risk

    if side == "LONG":
        stop = entry - risk
        targets = tuple(entry * (1 + p) for p in (tp1_pct, tp2_pct, tp3_pct))
        if obstacle is not None and obstacle < targets[0] + 0.10 * s15.atr14:
            return None
    else:
        stop = entry + risk
        targets = tuple(entry * (1 - p) for p in (tp1_pct, tp2_pct, tp3_pct))
        if obstacle is not None and obstacle > targets[0] - 0.10 * s15.atr14:
            return None

    if stop <= 0:
        return None
    risk_distance = abs(entry - stop)
    reward_distance = abs(targets[0] - entry)
    if reward_distance / risk_distance < 1.25:
        return None

    return SignalCandidate(side, score, entry, stop, targets, setup_type, reasons)
