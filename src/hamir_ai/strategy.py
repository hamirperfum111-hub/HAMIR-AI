"""Simple, price-action-first liquidity sweep + displacement + FVG setup.

Research only. The setup is intentionally minimal:
1) 1h directional bias from EMA50/EMA200 and price location.
2) 15m sweep of a recent range extreme and close back inside.
3) Directional displacement creating a three-candle FVG.
4) Retest/rejection of the FVG midpoint.
No indicator score stacking, Bollinger veto, RSI/MACD/VWAP/ADX voting,
or synthetic order-flow proxies.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from hamir_ai.exchange.models import Candle
from hamir_ai.indicators import atr, ema


@dataclass(frozen=True)
class SignalCandidate:
    side: str
    score: int
    entry_reference: float
    stop: float
    targets: tuple[float, float, float]
    setup_type: str
    reasons: tuple[str, ...]
    timeframe: str = "15m"


@dataclass(frozen=True)
class MarketRegime:
    """Compact regime label used to route research setup families."""

    label: str
    direction: str = "NEUTRAL"
    source_timeframe: str | None = None
    efficiency_ratio: float | None = None
    range_atr: float | None = None


@dataclass(frozen=True)
class _Setup:
    side: str
    sweep_index: int
    displacement_index: int
    fvg_low: float
    fvg_high: float
    sweep_extreme: float


def _valid_series(candles: list[Candle]) -> bool:
    if len(candles) < 3:
        return False
    times = [c.timestamp for c in candles]
    return (
        times == sorted(times)
        and len(times) == len(set(times))
        and all(
            all(isfinite(v) for v in (c.open, c.high, c.low, c.close, c.volume))
            and c.open > 0 and c.close > 0 and c.high >= max(c.open, c.close, c.low)
            and c.low <= min(c.open, c.close, c.high) and c.volume >= 0
            for c in candles
        )
    )


def _find_liquidity_setup(candles: list[Candle], atr_value: float,
                          sweep_lookback: int = 20, max_age: int = 10,
                          diagnostics: list[str] | None = None,
                          min_displacement_atr: float = 0.8,
                          reclaim_fraction: float = 0.5) -> _Setup | None:
    """Find the newest valid sweep -> displacement-middle -> 3-candle FVG -> retest.

    FVG is defined canonically: candle i-1 is displacement, and the gap is
    between candle i-2 and i. ATR used to qualify displacement is computed
    only from candles available at the displacement timestamp.
    """
    if len(candles) < sweep_lookback + 5 or atr_value <= 0:
        return None

    last_index = len(candles) - 1
    saw_sweep = False
    saw_displacement = False
    saw_fvg = False
    saw_invalidated_fvg = False
    # Prefer the freshest sweep, then the freshest qualifying displacement.
    # The newest possible complete sequence is sweep, displacement, FVG completion, then current-bar retest.
    for sweep_i in range(last_index - 3, max(sweep_lookback, last_index - max_age - 3) - 1, -1):
        sweep = candles[sweep_i]
        prior = candles[sweep_i - sweep_lookback:sweep_i]
        if len(prior) != sweep_lookback:
            continue
        prior_low = min(c.low for c in prior)
        prior_high = max(c.high for c in prior)

        if sweep.low < prior_low and sweep.close > prior_low:
            side = "LONG"
        elif sweep.high > prior_high and sweep.close < prior_high:
            side = "SHORT"
        else:
            continue
        saw_sweep = True

        # middle_i is the displacement candle; third_i completes the FVG.
        for middle_i in range(sweep_i + 1, min(last_index - 2, sweep_i + 5) + 1):
            third_i = middle_i + 1
            if third_i >= last_index:
                continue
            middle = candles[middle_i]
            atr_asof = atr(candles[max(0, middle_i - 99):middle_i + 1], 14)
            if atr_asof <= 0 or abs(middle.close - middle.open) < min_displacement_atr * atr_asof:
                continue

            if side == "LONG":
                if middle.close <= middle.open:
                    continue
                saw_displacement = True
                fvg_low, fvg_high = candles[middle_i - 1].high, candles[third_i].low
                if fvg_high <= fvg_low:
                    continue
                saw_fvg = True
                # A complete fill before the final retest invalidates this FVG.
                if any(c.low <= fvg_low for c in candles[third_i + 1:last_index]):
                    saw_invalidated_fvg = True
                    continue
                midpoint = (fvg_low + fvg_high) / 2
                last = candles[last_index]
                if (fvg_low <= last.low <= midpoint
                        and last.close > fvg_low + reclaim_fraction * (fvg_high - fvg_low) and last.close > last.open):
                    return _Setup(side, sweep_i, middle_i, fvg_low, fvg_high, sweep.low)
            else:
                if middle.close >= middle.open:
                    continue
                saw_displacement = True
                fvg_low, fvg_high = candles[third_i].high, candles[middle_i - 1].low
                if fvg_high <= fvg_low:
                    continue
                saw_fvg = True
                if any(c.high >= fvg_high for c in candles[third_i + 1:last_index]):
                    saw_invalidated_fvg = True
                    continue
                midpoint = (fvg_low + fvg_high) / 2
                last = candles[last_index]
                if (midpoint <= last.high <= fvg_high
                        and last.close < fvg_high - reclaim_fraction * (fvg_high - fvg_low) and last.close < last.open):
                    return _Setup(side, sweep_i, middle_i, fvg_low, fvg_high, sweep.high)
    if diagnostics is not None:
        if not saw_sweep:
            diagnostics.append("NO_LIQUIDITY_SWEEP_IN_LOOKBACK")
        elif not saw_displacement:
            diagnostics.append("SWEEP_WITHOUT_QUALIFYING_DISPLACEMENT")
        elif not saw_fvg:
            diagnostics.append("DISPLACEMENT_WITHOUT_VALID_FVG")
        elif saw_invalidated_fvg:
            diagnostics.append("FVG_FILLED_BEFORE_VALID_RETEST")
        else:
            diagnostics.append("FVG_WITHOUT_CURRENT_MIDPOINT_REJECTION")
    return None

def _structure_targets(
    candles: list[Candle], side: str, entry: float, risk: float,
    *, lookback: int = 160,
) -> tuple[float, float, float]:
    """Map targets to confirmed swing liquidity; use R-multiples if structure is sparse."""
    if risk <= 0:
        raise ValueError("risk must be positive")
    window = candles[-lookback:]
    pivots: list[float] = []
    for i in range(2, len(window) - 2):
        bar = window[i]
        left, right = window[i - 2:i], window[i + 1:i + 3]
        if side == "LONG" and all(bar.high > x.high for x in (*left, *right)):
            if entry + 1.2 * risk <= bar.high <= entry + 3.5 * risk:
                pivots.append(bar.high)
        elif side == "SHORT" and all(bar.low < x.low for x in (*left, *right)):
            if entry - 3.5 * risk <= bar.low <= entry - 1.2 * risk:
                pivots.append(bar.low)
    pivots = sorted(set(pivots), reverse=(side == "SHORT"))
    direction = 1.0 if side == "LONG" else -1.0
    targets: list[float] = []
    for level in pivots:
        if not targets or direction * (level - targets[-1]) >= 0.25 * risk:
            targets.append(level)
        if len(targets) == 3:
            break
    fallback_r = (1.5, 2.5, 3.5)
    while len(targets) < 3:
        candidate = entry + direction * fallback_r[len(targets)] * risk
        if targets and direction * (candidate - targets[-1]) <= 0:
            candidate = targets[-1] + direction * 0.25 * risk
        targets.append(candidate)
    return (targets[0], targets[1], targets[2])




def _bounded_magic_cat_targets(
    entry: float, side: str, structural_targets: tuple[float, float, float],
) -> tuple[float, float, float] | None:
    """Preserve market-structure targets instead of forcing fixed percentage bands.

    The former narrow percentage clamps could move a target away from the next
    real liquidity level or reject a valid setup when the three fixed bands
    could not be ordered. The strategy now uses confirmed swing/liquidity
    levels (or its explicit R-multiple fallback); executable net-RR is checked
    separately after the live bid/ask refresh.
    """
    if entry <= 0 or side not in {"LONG", "SHORT"} or len(structural_targets) != 3:
        return None
    targets = tuple(float(value) for value in structural_targets)
    if not all(isfinite(value) and value > 0 for value in targets):
        return None
    if side == "LONG" and not (entry < targets[0] < targets[1] < targets[2]):
        return None
    if side == "SHORT" and not (entry > targets[0] > targets[1] > targets[2]):
        return None
    return targets

def _momentum_breakout(
    candles: list[Candle], side: str, atr_value: float
) -> SignalCandidate | None:
    """Catch a fresh range expansion without chasing an already-extended candle.

    This is a separate, testable continuation setup, not an indicator vote:
    20-bar range break + strong close + relative volume expansion.
    """
    if len(candles) < 30 or atr_value <= 0:
        return None
    last = candles[-1]
    prior = candles[-21:-1]
    median_volume = sorted(c.volume for c in prior)[len(prior) // 2]
    if median_volume <= 0 or last.volume < 1.5 * median_volume:
        return None
    candle_range = last.high - last.low
    body = abs(last.close - last.open)
    if candle_range < 1.2 * atr_value or body < 0.9 * atr_value:
        return None
    if side == "LONG":
        breakout = max(c.high for c in prior)
        if (last.close <= breakout or last.close <= last.open
                or (last.high - last.close) / candle_range > 0.25
                or last.close - breakout > 0.8 * atr_value):
            return None
        stop = last.low - max(0.15 * atr_value, last.close * 0.0005)
        risk = last.close - stop
    else:
        breakout = min(c.low for c in prior)
        if (last.close >= breakout or last.close >= last.open
                or (last.close - last.low) / candle_range > 0.25
                or breakout - last.close > 0.8 * atr_value):
            return None
        stop = last.high + max(0.15 * atr_value, last.close * 0.0005)
        risk = stop - last.close
    if risk <= 0 or risk >= last.close * 0.02:
        return None
    targets = _structure_targets(candles, side, last.close, risk)
    reward_r = [abs(target - last.close) / risk for target in targets]
    if reward_r[0] < 1.2 or any(b <= a for a, b in zip(reward_r, reward_r[1:])):
        return None
    return SignalCandidate(
        side=side,
        score=88,
        entry_reference=last.close,
        stop=stop,
        targets=targets,
        setup_type="MOMENTUM_EXPANSION_BREAKOUT",
        reasons=(
            "1h directional EMA50/EMA200 regime",
            "15m close beyond the prior 20-candle range",
            "15m displacement range and body expansion versus ATR",
            "relative volume at least 1.5x prior 20-candle median",
            "close in outer 25% of candle with limited breakout extension",
            "stop beyond the impulse candle; targets mapped to swing liquidity",
        ),
    )


def evaluate_5m_impulse_research(
    candles_5m: list[Candle], higher_timeframe_bias: str
) -> SignalCandidate | None:
    """Research-only 5m impulse detector; never called by the live publisher.

    The higher-timeframe bias is supplied by the caller so 5m candles only
    determine execution timing, not the broader market direction.
    """
    if higher_timeframe_bias not in {"LONG", "SHORT"}:
        return None
    if len(candles_5m) < 220 or not _valid_series(candles_5m):
        return None
    atr_value = atr(candles_5m[-100:], 14)
    candidate = _momentum_breakout(candles_5m, higher_timeframe_bias, atr_value)
    if candidate is None:
        return None
    return SignalCandidate(
        side=candidate.side,
        score=candidate.score,
        entry_reference=candidate.entry_reference,
        stop=candidate.stop,
        targets=candidate.targets,
        setup_type="M5_IMPULSE_BREAKOUT_RESEARCH",
        reasons=(
            "research-only 5m execution setup; higher-timeframe directional bias required",
            "5m range expansion and candle body qualified against ATR",
            "5m relative volume expansion and close-location confirmation",
            "entry must be refreshed against live bid/ask before any paper evaluation",
        ),
        timeframe="5m",
    )


def evaluate_structure_pullback_research(
    candles: list[Candle], higher_timeframe_bias: str, *, timeframe: str = "15m",
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Research-only BOS/retest continuation setup, independent of liquidity sweeps/FVG.

    A confirmed range break is followed by a controlled retest of the broken
    level and a fresh micro-structure close in the trend direction. The caller
    supplies a bias from fully closed higher-timeframe candles. This detector
    is deliberately excluded from the production publisher pending OOS tests.
    """
    if higher_timeframe_bias not in {"LONG", "SHORT"}:
        return None
    if timeframe not in {"5m", "15m", "30m"}:
        return None
    if len(candles) < 220 or not _valid_series(candles):
        return None

    last_index = len(candles) - 1
    last = candles[last_index]
    # Search recent, fully formed breakouts with at least two subsequent bars.
    for breakout_i in range(last_index - 2, max(199, last_index - 9) - 1, -1):
        prior = candles[breakout_i - 20:breakout_i]
        if len(prior) != 20:
            continue
        breakout = candles[breakout_i]
        atr_asof = atr(candles[max(0, breakout_i - 99):breakout_i + 1], 14)
        if atr_asof <= 0:
            continue
        candle_range = breakout.high - breakout.low
        body = abs(breakout.close - breakout.open)
        if candle_range <= 0 or body < 0.5 * atr_asof:
            continue

        retest_bars = candles[breakout_i + 1:last_index]
        if not 1 <= len(retest_bars) <= 7:
            continue
        trigger_prior = candles[max(breakout_i + 1, last_index - 2):last_index]
        if len(trigger_prior) < 1:
            continue

        if higher_timeframe_bias == "LONG":
            level = max(bar.high for bar in prior)
            if (
                breakout.close <= level + 0.05 * atr_asof
                or breakout.close <= breakout.open
                or (breakout.high - breakout.close) / candle_range > 0.35
                or breakout.close - level > 1.2 * atr_asof
            ):
                continue
            # Retest may wick slightly through the level, but must close above
            # the invalidation band. Final candle must reclaim micro structure.
            if not any(bar.low <= level + 0.25 * atr_asof for bar in retest_bars):
                continue
            if any(bar.close < level - 0.30 * atr_asof for bar in retest_bars):
                continue
            if last.close <= level or last.close <= last.open:
                continue
            if last.close <= max(bar.high for bar in trigger_prior):
                continue
            stop = min(bar.low for bar in candles[breakout_i + 1:last_index + 1]) - max(
                0.15 * atr_asof, last.close * 0.0005
            )
            risk = last.close - stop
            side = "LONG"
        else:
            level = min(bar.low for bar in prior)
            if (
                breakout.close >= level - 0.05 * atr_asof
                or breakout.close >= breakout.open
                or (breakout.close - breakout.low) / candle_range > 0.35
                or level - breakout.close > 1.2 * atr_asof
            ):
                continue
            if not any(bar.high >= level - 0.25 * atr_asof for bar in retest_bars):
                continue
            if any(bar.close > level + 0.30 * atr_asof for bar in retest_bars):
                continue
            if last.close >= level or last.close >= last.open:
                continue
            if last.close >= min(bar.low for bar in trigger_prior):
                continue
            stop = max(bar.high for bar in candles[breakout_i + 1:last_index + 1]) + max(
                0.15 * atr_asof, last.close * 0.0005
            )
            risk = stop - last.close
            side = "SHORT"

        if risk <= 0 or risk >= last.close * 0.02:
            continue
        targets = _structure_targets(candles[:last_index + 1], side, last.close, risk)
        reward_r = [abs(target - last.close) / risk for target in targets]
        if reward_r[0] < 1.2 or any(b <= a for a, b in zip(reward_r, reward_r[1:])):
            continue
        return SignalCandidate(
            side=side,
            score=86,
            entry_reference=last.close,
            stop=stop,
            targets=targets,
            setup_type="STRUCTURE_BREAK_RETEST_RESEARCH",
            reasons=(
                f"research-only {timeframe} range break and retest; no liquidity-sweep dependency",
                "breakout candle qualified against ATR and close location",
                "broken structure level held during the pullback",
                "final candle confirmed a directional micro-structure reclaim",
                "higher-timeframe directional bias supplied from fully closed candles",
                "stop beyond the retest swing; targets mapped to swing liquidity",
            ),
            timeframe=timeframe,
        )
    return None




def evaluate_range_edge_rejection_research(
    candles: list[Candle], *, timeframe: str = "15m",
    diagnostics: list[str] | None = None, _prevalidated: bool = False,
    _regime_validated: bool = False,
) -> SignalCandidate | None:
    """Research-only fade of a confirmed range-edge sweep; never used in production.

    The detector requires a low-efficiency range before the signal candle,
    a bounded sweep beyond one range edge, and a close back inside the range.
    Targets are the range midpoint, opposite edge, then a small range extension.
    """
    def reject(reason: str) -> None:
        if diagnostics is not None:
            diagnostics.append(reason)

    if timeframe not in {"15m", "30m"}:
        reject("RANGE_REJECTION_UNSUPPORTED_TIMEFRAME")
        return None
    if len(candles) < 220 or (not _prevalidated and not _valid_series(candles)):
        reject("RANGE_REJECTION_INSUFFICIENT_OR_INVALID_HISTORY")
        return None

    prior = candles[-33:-1]
    last = candles[-1]
    if len(prior) != 32:
        reject("RANGE_REJECTION_INSUFFICIENT_RANGE_WINDOW")
        return None
    atr_value = atr(candles[-100:], 14)
    if atr_value <= 0:
        reject("RANGE_REJECTION_INVALID_ATR")
        return None

    range_high = max(bar.high for bar in prior)
    range_low = min(bar.low for bar in prior)
    range_width = range_high - range_low
    if not _regime_validated and not (2.0 * atr_value <= range_width <= 8.0 * atr_value):
        reject("RANGE_REJECTION_RANGE_WIDTH_OUTSIDE_VOLATILITY_BAND")
        return None

    closes = [bar.close for bar in prior]
    path = sum(abs(right - left) for left, right in zip(closes, closes[1:]))
    efficiency = abs(closes[-1] - closes[0]) / path if path > 0 else 0.0
    if not _regime_validated and efficiency >= 0.28:
        reject("RANGE_REJECTION_DIRECTIONAL_EFFICIENCY_TOO_HIGH")
        return None

    candle_range = last.high - last.low
    if candle_range <= 0:
        reject("RANGE_REJECTION_INVALID_SIGNAL_CANDLE")
        return None
    close_location = (last.close - last.low) / candle_range
    lower_sweep = range_low - last.low
    upper_sweep = last.high - range_high
    long_rejection = (
        0.10 * atr_value <= lower_sweep <= 0.80 * atr_value
        and last.close > range_low
        and last.close > last.open
        and close_location >= 0.65
    )
    short_rejection = (
        0.10 * atr_value <= upper_sweep <= 0.80 * atr_value
        and last.close < range_high
        and last.close < last.open
        and close_location <= 0.35
    )
    if long_rejection == short_rejection:
        reject("RANGE_REJECTION_NO_UNAMBIGUOUS_EDGE_RECLAIM")
        return None

    side = "LONG" if long_rejection else "SHORT"
    entry = last.close
    buffer = max(0.12 * atr_value, entry * 0.0003)
    midpoint = (range_high + range_low) / 2.0
    if side == "LONG":
        stop = last.low - buffer
        targets = (midpoint, range_high, range_high + 0.5 * atr_value)
        risk = entry - stop
    else:
        stop = last.high + buffer
        targets = (midpoint, range_low, range_low - 0.5 * atr_value)
        risk = stop - entry

    if risk <= 0 or risk >= entry * 0.02:
        reject("RANGE_REJECTION_RISK_OUTSIDE_ALLOWED_RANGE")
        return None
    reward_r = [abs(target - entry) / risk for target in targets]
    if (side == "LONG" and not entry < targets[0] < targets[1] < targets[2]) or (
        side == "SHORT" and not entry > targets[0] > targets[1] > targets[2]
    ):
        reject("RANGE_REJECTION_TARGETS_NOT_DIRECTIONAL")
        return None
    if reward_r[0] < 1.2:
        reject("RANGE_REJECTION_MIDPOINT_REWARD_R_TOO_LOW")
        return None

    return SignalCandidate(
        side=side,
        score=80,
        entry_reference=entry,
        stop=stop,
        targets=targets,
        setup_type="RANGE_EDGE_REJECTION_RESEARCH",
        reasons=(
            f"research-only {timeframe} low-efficiency range; no trend/sweep-FVG dependency",
            f"32-bar range efficiency {efficiency:.3f} below 0.28",
            f"range width {range_width / atr_value:.2f} ATR; volatility normalized",
            "bounded liquidity-edge sweep reclaimed by a directional rejection close",
            "TP1 at range midpoint, TP2 at opposite edge, TP3 at modest range extension",
            "must clear live spread, drift and net-cost gates before any paper entry",
        ),
        timeframe=timeframe,
    )


def _has_post_sweep_structure_break(candles: list[Candle], setup: _Setup, lookback: int = 8) -> bool:
    """Require displacement to close beyond pre-sweep local structure (no future bars)."""
    prior = candles[max(0, setup.sweep_index - lookback):setup.sweep_index]
    if len(prior) < 4:
        return False
    displacement = candles[setup.displacement_index]
    if setup.side == "LONG":
        return displacement.close > max(c.high for c in prior)
    return displacement.close < min(c.low for c in prior)


def _has_15m_execution_structure_break(
    candles: list[Candle], side: str, lookback: int = 3
) -> bool:
    """Require a 15m micro-structure break before executing a slower 30m setup."""
    if len(candles) < lookback + 1:
        return False
    prior = candles[-lookback - 1:-1]
    last = candles[-1]
    if side == "LONG":
        return last.close > max(c.high for c in prior)
    return last.close < min(c.low for c in prior)


def _directional_bias(candles: list[Candle], *, prevalidated: bool = False) -> str:
    """Directional regime from a fully closed timeframe; no indicator voting."""
    if len(candles) < 200 or (not prevalidated and not _valid_series(candles)):
        return "NEUTRAL"
    closes = [c.close for c in candles[-500:]]
    fast, slow = ema(closes, 50), ema(closes, 200)
    close = candles[-1].close
    if fast > slow and close > fast:
        return "LONG"
    if fast < slow and close < fast:
        return "SHORT"
    return "NEUTRAL"


def evaluate_hsltc(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    min_score: int = 75,
    tp1_pct: float | None = None,
    tp2_pct: float | None = None,
    tp3_pct: float | None = None,
    atr_stop_multiple: float = 1.2,
    min_adx: float = 18.0,
    diagnostics: list[str] | None = None,
    _prevalidated: bool = False,
    min_displacement_atr: float = 0.8,
    fvg_reclaim_fraction: float = 0.5,
    sweep_lookback: int = 20,
    sweep_max_age: int = 10,
    setup_type: str = "LIQUIDITY_SWEEP_DISPLACEMENT_FVG_RETEST",
) -> SignalCandidate | None:
    """Evaluate closed candles; profit targets adapt to structure and trade risk.

    Legacy percentage arguments remain accepted for API compatibility but do
    not impose fixed-distance targets.
    """
    del min_score, min_adx
    def reject(reason: str) -> None:
        if diagnostics is not None:
            diagnostics.append(reason)

    if not candles_15m:
        reject("MISSING_15M_CANDLES")
        return None
    if atr_stop_multiple <= 0:
        raise ValueError("invalid stop parameter")
    if min_displacement_atr <= 0 or not 0 < fvg_reclaim_fraction < 1:
        raise ValueError("invalid research setup thresholds")
    if sweep_lookback < 5 or sweep_max_age < 4:
        raise ValueError("invalid sweep window parameters")
    legacy_targets = (tp1_pct, tp2_pct, tp3_pct)
    if any(value is not None for value in legacy_targets):
        if any(value is None for value in legacy_targets) or not (
            0 < tp1_pct < tp2_pct <= tp3_pct < 0.1
        ):
            raise ValueError("invalid legacy target ordering")
    if not _prevalidated and (
        not _valid_series(candles_15m)
        or (candles_1h and not _valid_series(candles_1h))
    ):
        reject("INVALID_CANDLE_SERIES")
        return None
    if len(candles_15m) < 220:
        reject(f"INSUFFICIENT_PRIMARY_15M_HISTORY:{len(candles_15m)}")
        return None
    # Short/missing context feeds are not fatal: use only fully formed
    # 200-bar regimes, otherwise continue down the 30m -> 15m hierarchy.
    if candles_30m and not _prevalidated and not _valid_series(candles_30m):
        reject("INVALID_OPTIONAL_30M_CONTEXT")
        candles_30m = []
    if candles_1h and not _prevalidated and not _valid_series(candles_1h):
        reject("INVALID_OPTIONAL_1H_CONTEXT")
        candles_1h = []

    # Adaptive regime hierarchy: 1h first, then 30m, then 15m.
    # A neutral higher timeframe is not an automatic veto; a lower timeframe
    # may provide a valid local regime, but the setup must still align with it.
    bias = (
        _directional_bias(candles_1h, prevalidated=_prevalidated)
        if len(candles_1h) >= 200 else "NEUTRAL"
    )
    bias_timeframe = "1h" if bias != "NEUTRAL" else "NEUTRAL"
    if bias == "NEUTRAL" and len(candles_30m) >= 200:
        bias = _directional_bias(candles_30m, prevalidated=_prevalidated)
        if bias != "NEUTRAL":
            bias_timeframe = "30m"
    if bias == "NEUTRAL":
        bias = _directional_bias(candles_15m, prevalidated=_prevalidated)
        if bias != "NEUTRAL":
            bias_timeframe = "15m"

    # Search both valid execution timeframes independently. A countertrend or
    # weak 15m setup must not hide a separate aligned 30m setup. Prefer 15m
    # when both paths independently pass direction and BOS confirmation.
    setup_candidates: list[tuple[_Setup, list[Candle], float, str]] = []

    def find_setup(bars: list[Candle], atr_value: float, setup_diagnostics: list[str]) -> _Setup | None:
        # Keep the strict production call shape unchanged for existing callers
        # and test doubles. Only research profiles pass the extra thresholds.
        if (min_displacement_atr == 0.8 and fvg_reclaim_fraction == 0.5
                and sweep_lookback == 20 and sweep_max_age == 10):
            if diagnostics is not None:
                return _find_liquidity_setup(bars, atr_value, diagnostics=setup_diagnostics)
            return _find_liquidity_setup(bars, atr_value)
        if diagnostics is not None:
            return _find_liquidity_setup(
                bars, atr_value, diagnostics=setup_diagnostics,
                min_displacement_atr=min_displacement_atr, reclaim_fraction=fvg_reclaim_fraction,
                sweep_lookback=sweep_lookback, max_age=sweep_max_age,
            )
        return _find_liquidity_setup(
            bars, atr_value,
            min_displacement_atr=min_displacement_atr, reclaim_fraction=fvg_reclaim_fraction,
            sweep_lookback=sweep_lookback, max_age=sweep_max_age,
        )

    atr_15m = atr(candles_15m[-100:], 14)
    setup_diag_15m: list[str] = []
    setup_15m = find_setup(candles_15m, atr_15m, setup_diag_15m)
    if setup_15m is not None:
        setup_candidates.append((setup_15m, candles_15m, atr_15m, "15m"))
    setup_diag_30m: list[str] = []
    if candles_30m:
        atr_30m = atr(candles_30m[-100:], 14)
        setup_30m = find_setup(candles_30m, atr_30m, setup_diag_30m)
        if setup_30m is not None:
            setup_candidates.append((setup_30m, candles_30m, atr_30m, "30m"))

    # Momentum breakouts and countertrend reversals produced the overwhelming
    # majority of historical stops and failed OOS validation. Keep their
    # detectors available for research, but do not publish them as trade signals
    # until a separately tested replacement proves positive OOS expectancy.
    if bias == "NEUTRAL":
        reject("NEUTRAL_ALL_AVAILABLE_TIMEFRAME_REGIMES")
        return None
    if not setup_candidates:
        # Keep the no-signal cause observable at each execution timeframe.
        # These are diagnostic categories only; they do not relax entry rules.
        if diagnostics is not None:
            diagnostics.extend(f"15M_{reason}" for reason in setup_diag_15m)
            if candles_30m:
                diagnostics.extend(f"30M_{reason}" for reason in setup_diag_30m)
            if not setup_diag_15m and (not candles_30m or not setup_diag_30m):
                reject("NO_VALID_LIQUIDITY_SWEEP_FVG_RETEST")
        else:
            reject("NO_VALID_LIQUIDITY_SWEEP_FVG_RETEST")
        return None
    aligned_candidates = [item for item in setup_candidates if item[0].side == bias]
    if not aligned_candidates:
        reject("COUNTERTREND_SWEEP_DISABLED_PENDING_OOS_VALIDATION")
        return None
    confirmed_candidates = [
        item for item in aligned_candidates
        if _has_post_sweep_structure_break(item[1], item[0])
    ]
    if not confirmed_candidates:
        reject("NO_POST_SWEEP_BOS_CONFIRMATION")
        return None
    setup, setup_bars, atr_value, setup_timeframe = confirmed_candidates[0]

    # A 30m setup has a slower trigger. Require a separate 15m execution
    # structure break so a higher-timeframe bearish bias cannot sell directly
    # into a still-rising local 15m structure (and vice versa).
    if setup_timeframe == "30m" and not _has_15m_execution_structure_break(candles_15m, setup.side):
        reject("NO_15M_EXECUTION_STRUCTURE_BREAK_FOR_30M_SETUP")
        return None

    side = bias
    last = setup_bars[-1]
    entry = last.close
    buffer = max(0.10 * atr_value * atr_stop_multiple, entry * 0.0005)
    if side == "LONG":
        stop = min(setup.sweep_extreme, last.low) - buffer
        risk = entry - stop
        structural_targets = _structure_targets(setup_bars, side, entry, risk)
    else:
        stop = max(setup.sweep_extreme, last.high) + buffer
        risk = stop - entry
        structural_targets = _structure_targets(setup_bars, side, entry, risk)

    if risk <= 0 or risk >= entry * 0.02:
        reject("RISK_OUTSIDE_ALLOWED_RANGE")
        return None
    targets = _bounded_magic_cat_targets(entry, side, structural_targets)
    if targets is None:
        reject("TARGET_BANDS_CANNOT_BE_ORDERED_WITH_CURRENT_STRUCTURE")
        return None
    reward_r = [abs(target - entry) / risk for target in targets]
    if reward_r[0] < 1.2 or any(b <= a for a, b in zip(reward_r, reward_r[1:])):
        reject("TARGETS_FAIL_MINIMUM_RR_OR_ORDERING")
        return None

    reasons = (
        f"{bias_timeframe} regime={bias.lower()} (EMA50/EMA200); setup direction aligned",
        f"{setup_timeframe} liquidity sweep at candle {setup.sweep_index}",
        f"{setup_timeframe} displacement and fair value gap at candle {setup.displacement_index}",
        f"FVG retest/reclaim; displacement threshold={min_displacement_atr:.2f} ATR; reclaim={fvg_reclaim_fraction:.2f}",
        f"{bias_timeframe} directional regime aligned with liquidity sweep setup",
        "stop placed beyond sweep extreme",
        "targets follow confirmed swing/liquidity levels or explicit R-multiple fallback; 1.2R minimum TP1",
    )
    return SignalCandidate(
        side=side,
        score=90,
        entry_reference=entry,
        stop=stop,
        targets=targets,
        setup_type=setup_type,
        reasons=reasons,
        timeframe=setup_timeframe,
    )


def evaluate_hsltc_relaxed_research(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    diagnostics: list[str] | None = None,
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Research-only HSLTC sensitivity profile; never used by the live scanner.

    It changes only two thresholds (0.8 -> 0.65 ATR displacement and 0.50 ->
    0.40 FVG reclaim). All sweep, direction, BOS, entry, stop, target and cost
    gates remain identical to the production baseline.
    """
    return evaluate_hsltc(
        candles_15m, candles_30m, candles_1h,
        diagnostics=diagnostics, _prevalidated=_prevalidated,
        min_displacement_atr=0.65, fvg_reclaim_fraction=0.40,
        setup_type="HSLTC_RELAXED_RESEARCH",
    )


def evaluate_hsltc_sweep_window_research(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    diagnostics: list[str] | None = None,
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Research-only sweep-window sensitivity; production defaults stay unchanged.

    Tests a shorter 12-bar liquidity range and 14-bar setup freshness window.
    Displacement, FVG reclaim, directional alignment, BOS, stop, targets and
    execution assumptions remain identical to the frozen baseline.
    """
    return evaluate_hsltc(
        candles_15m, candles_30m, candles_1h,
        diagnostics=diagnostics, _prevalidated=_prevalidated,
        sweep_lookback=12, sweep_max_age=14,
        setup_type="HSLTC_SWEEP_WINDOW_RESEARCH",
    )


def evaluate_trend_pullback_research(
    candles: list[Candle], higher_timeframe_bias: str, *, timeframe: str = "15m",
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Research-only, minimal trend-pullback continuation setup.

    Direction comes from a separately supplied, fully closed higher timeframe.
    EMA20 has one job: define the pullback area. The last closed candle must
    reclaim the preceding two-candle micro range. No RSI/MACD/ADX/volume vote.
    """
    if higher_timeframe_bias not in {"LONG", "SHORT"}:
        return None
    if timeframe not in {"15m", "30m"} or len(candles) < 220:
        return None
    if not _prevalidated and not _valid_series(candles):
        return None

    closes = [bar.close for bar in candles[-100:]]
    pullback_reference = ema(closes, 20)
    atr_value = atr(candles[-100:], 14)
    if pullback_reference <= 0 or atr_value <= 0:
        return None

    last = candles[-1]
    pullback = candles[-4:-1]
    if len(pullback) != 3:
        return None
    swing_low = min(bar.low for bar in pullback)
    swing_high = max(bar.high for bar in pullback)
    buffer = max(0.15 * atr_value, last.close * 0.0003)

    if higher_timeframe_bias == "LONG":
        touched = swing_low <= pullback_reference + 0.15 * atr_value
        reclaimed = last.close > max(bar.high for bar in pullback[-2:]) and last.close > last.open
        not_extended = last.close - pullback_reference <= 1.0 * atr_value
        stop = swing_low - buffer
        risk = last.close - stop
        side = "LONG"
    else:
        touched = swing_high >= pullback_reference - 0.15 * atr_value
        reclaimed = last.close < min(bar.low for bar in pullback[-2:]) and last.close < last.open
        not_extended = pullback_reference - last.close <= 1.0 * atr_value
        stop = swing_high + buffer
        risk = stop - last.close
        side = "SHORT"

    if not (touched and reclaimed and not_extended):
        return None
    if risk <= 0 or risk >= last.close * 0.02:
        return None

    targets = _structure_targets(candles, side, last.close, risk)
    reward_r = [abs(target - last.close) / risk for target in targets]
    if reward_r[0] < 1.2 or any(b <= a for a, b in zip(reward_r, reward_r[1:])):
        return None

    return SignalCandidate(
        side=side,
        score=82,
        entry_reference=last.close,
        stop=stop,
        targets=targets,
        setup_type="TREND_EMA20_PULLBACK_RECLAIM_RESEARCH",
        reasons=(
            f"research-only {timeframe} pullback continuation; higher-timeframe bias={side}",
            "EMA20 used only as the pullback reference",
            "three-bar pullback followed by a two-bar micro-range reclaim",
            "stop beyond the pullback swing; targets mapped to confirmed swing liquidity",
        ),
        timeframe=timeframe,
    )


def evaluate_modular_research(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    diagnostics: list[str] | None = None,
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Research-only router for the simple trend-pullback engine.

    The regime selector supplies direction; the setup detector itself uses only
    the pullback reference and a micro-range reclaim. This is not a live path.
    """
    bias = _directional_bias(candles_1h, prevalidated=_prevalidated)
    if bias == "NEUTRAL" and candles_30m:
        bias = _directional_bias(candles_30m, prevalidated=_prevalidated)
    if bias == "NEUTRAL":
        bias = _directional_bias(candles_15m, prevalidated=_prevalidated)
    if bias == "NEUTRAL":
        if diagnostics is not None:
            diagnostics.append("TREND_PULLBACK_NEUTRAL_REGIME")
        return None

    candidate = evaluate_trend_pullback_research(candles_15m, bias, timeframe="15m", _prevalidated=_prevalidated)
    if candidate is None and candles_30m:
        candidate = evaluate_trend_pullback_research(candles_30m, bias, timeframe="30m", _prevalidated=_prevalidated)
    if candidate is None and diagnostics is not None:
        diagnostics.append("TREND_PULLBACK_NO_RECLAIM")
    return candidate


def classify_market_regime(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    _prevalidated: bool = False,
) -> MarketRegime:
    """Classify local execution regime separately from higher-timeframe direction.

    Direction comes from the first non-neutral closed timeframe in the 1h ->
    30m -> 15m hierarchy. Independently, 15m then 30m are checked for a
    low-efficiency, ATR-bounded range. A local range can coexist with higher-
    timeframe direction; the router then requires range-edge signals to align
    with that context. If neither direction nor range is present, abstain as
    TRANSITION. This is a research router, not a trade signal.
    """
    # Directional context and local execution regime are separate facts.
    # A higher-timeframe bias must not hide a 15m/30m range.
    context_direction = "NEUTRAL"
    context_timeframe: str | None = None
    for timeframe, bars in (("1h", candles_1h), ("30m", candles_30m), ("15m", candles_15m)):
        if not bars:
            continue
        bias = _directional_bias(bars, prevalidated=_prevalidated)
        if bias in {"LONG", "SHORT"}:
            context_direction = bias
            context_timeframe = timeframe
            break

    # Classify a local range on either supported execution timeframe. Prefer
    # 15m, then 30m; never borrow one timeframe's price levels or ATR for the other.
    last_metrics: tuple[float | None, float | None, str | None] = (None, None, None)
    for timeframe, bars in (("15m", candles_15m), ("30m", candles_30m)):
        if len(bars) < 220 or (not _prevalidated and not _valid_series(bars)):
            continue
        window = bars[-33:-1]
        closes = [bar.close for bar in window]
        path = sum(abs(right - left) for left, right in zip(closes, closes[1:]))
        efficiency = abs(closes[-1] - closes[0]) / path if path > 0 else 0.0
        atr_value = atr(bars[-100:], 14)
        width = max(bar.high for bar in window) - min(bar.low for bar in window)
        range_atr = width / atr_value if atr_value > 0 else None
        last_metrics = (efficiency, range_atr, timeframe)
        if atr_value > 0 and range_atr is not None and 2.0 <= range_atr <= 8.0 and efficiency < 0.28:
            return MarketRegime(
                label="RANGE",
                direction=context_direction,
                source_timeframe=timeframe,
                efficiency_ratio=round(efficiency, 4),
                range_atr=round(range_atr, 3),
            )

    if context_direction in {"LONG", "SHORT"}:
        return MarketRegime(
            label="TREND",
            direction=context_direction,
            source_timeframe=context_timeframe,
        )

    efficiency, range_atr, _ = last_metrics
    return MarketRegime(
        label="TRANSITION",
        efficiency_ratio=None if efficiency is None else round(efficiency, 4),
        range_atr=None if range_atr is None else round(range_atr, 3),
    )


def evaluate_sweep_reclaim_research(
    candles: list[Candle], *, timeframe: str = "15m",
    diagnostics: list[str] | None = None, _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Research-only sweep/reclaim + micro-structure break without an FVG gate."""
    def reject(reason: str) -> None:
        if diagnostics is not None:
            diagnostics.append(f"SWEEP_RECLAIM_{timeframe.upper()}_{reason}")

    interval = 900 if timeframe == "15m" else 1800 if timeframe == "30m" else 0
    if not interval or len(candles) < 100:
        reject("INSUFFICIENT_HISTORY")
        return None
    if any(right.timestamp - left.timestamp != interval for left, right in zip(candles, candles[1:])):
        reject("NONCONTIGUOUS_CANDLE_SERIES")
        return None
    if not _prevalidated and not _valid_series(candles):
        reject("INVALID_CANDLE_SERIES")
        return None
    atr_value = atr(candles[-100:], 14)
    if atr_value <= 0:
        reject("ATR_UNAVAILABLE")
        return None
    last = candles[-1]
    prior, micro = candles[-15:-3], candles[-3:-1]
    if len(prior) != 12 or len(micro) != 2:
        reject("INSUFFICIENT_STRUCTURE")
        return None
    prior_low = min(bar.low for bar in prior)
    prior_high = max(bar.high for bar in prior)
    micro_high = max(bar.high for bar in micro)
    micro_low = min(bar.low for bar in micro)
    pad = max(0.15 * atr_value, last.close * 0.0003)

    if last.low < prior_low and last.close > prior_low and last.close > last.open and last.close > micro_high:
        side, entry = "LONG", last.close
        stop = last.low - pad
        target1 = prior_high
        risk, reward = entry - stop, target1 - entry
    elif last.high > prior_high and last.close < prior_high and last.close < last.open and last.close < micro_low:
        side, entry = "SHORT", last.close
        stop = last.high + pad
        target1 = prior_low
        risk, reward = stop - entry, entry - target1
    else:
        reject("NO_SWEEP_RECLAIM_MICRO_BREAK")
        return None
    if risk <= 0 or reward <= 0:
        reject("INVALID_RISK_REWARD")
        return None
    if reward / risk < 1.2:
        reject("TP1_RR_BELOW_1_2")
        return None
    if risk >= entry * 0.015:
        reject("STOP_EXCEEDS_1_5_PERCENT")
        return None
    direction = 1 if side == "LONG" else -1
    target2 = entry + direction * 2.5 * risk
    target3 = entry + direction * 3.5 * risk
    targets = (
        (target1, max(target2, target1 + 0.25 * risk), max(target3, target2 + 0.25 * risk))
        if side == "LONG"
        else (target1, min(target2, target1 - 0.25 * risk), min(target3, target2 - 0.25 * risk))
    )
    return SignalCandidate(
        side=side, score=78, entry_reference=entry, stop=stop, targets=targets,
        setup_type=f"SWEEP_RECLAIM_{timeframe.upper()}_NO_FVG_RESEARCH",
        reasons=(
            "research-only liquidity sweep and reclaim",
            "last closed candle breaks the preceding two-bar micro structure",
            "FVG is not required; stop remains beyond the sweep extreme",
            "TP1 must provide at least 1.2R before friction validation",
        ),
        timeframe=timeframe,
    )


def evaluate_momentum_breakout_research(
    candles: list[Candle], *, timeframe: str = "15m",
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Research-only 15m/30m range-expansion continuation candidate."""
    interval = 900 if timeframe == "15m" else 1800 if timeframe == "30m" else 0
    if not interval or len(candles) < 30:
        return None
    if any(right.timestamp - left.timestamp != interval for left, right in zip(candles, candles[1:])):
        return None
    if not _prevalidated and not _valid_series(candles):
        return None
    atr_value = atr(candles[-100:], 14) if len(candles) >= 100 else atr(candles, 14)
    if atr_value <= 0:
        return None
    for side in ("LONG", "SHORT"):
        candidate = _momentum_breakout(candles, side, atr_value)
        if candidate is not None:
            return SignalCandidate(
                side=candidate.side, score=candidate.score,
                entry_reference=candidate.entry_reference, stop=candidate.stop,
                targets=candidate.targets,
                setup_type=f"MOMENTUM_BREAKOUT_{timeframe.upper()}_RESEARCH",
                reasons=(
                    f"research-only {timeframe} range expansion",
                    "20-bar range break with strong ATR-normalized body",
                    "relative volume expansion and close-location confirmation",
                    "extension capped to avoid chasing an exhausted impulse",
                ),
                timeframe=timeframe,
            )
    return None



def evaluate_adaptive_best_research(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    diagnostics: list[str] | None = None,
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Choose one same-direction adaptive candidate for chronological backtests.

    The candidate families are evaluated independently. The multi-engine
    evaluator already rejects unresolved directional conflicts; this wrapper
    selects the highest-quality remaining candidate, preferring 15m on an
    exact score tie so the entry is less stale.
    """
    candidates = evaluate_adaptive_candidates_research(
        candles_15m, candles_30m, candles_1h,
        diagnostics=diagnostics, _prevalidated=_prevalidated,
    )
    if not candidates:
        return None
    return max(
        candidates,
        key=lambda item: (
            item.score,
            item.timeframe == "15m",
        ),
    )


def evaluate_regime_router_research(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    diagnostics: list[str] | None = None,
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Route only to research families not quarantined by negative pooled tests.

    Historical trend-pullback and range-edge families are excluded from this
    router after negative TheTrueTrade expectancy. TREND and RANGE now try
    aligned sweep-reclaim first, then momentum expansion. TRANSITION may use
    only an explicit sweep-reclaim or qualified momentum expansion.
    Every result remains research-only and cannot reach the publisher.
    """
    regime = classify_market_regime(
        candles_15m, candles_30m, candles_1h, _prevalidated=_prevalidated,
    )

    if regime.label == "TREND":
        if diagnostics is not None:
            diagnostics.append("TREND_PULLBACK_QUARANTINED_NEGATIVE_HISTORICAL_EXPECTANCY")
        for bars, timeframe in ((candles_15m, "15m"), (candles_30m, "30m")):
            if not bars:
                continue
            candidate = evaluate_sweep_reclaim_research(
                bars, timeframe=timeframe, diagnostics=diagnostics,
                _prevalidated=_prevalidated,
            )
            if candidate is not None and candidate.side != regime.direction:
                if diagnostics is not None:
                    diagnostics.append("SWEEP_RECLAIM_COUNTERTREND_TO_TREND_CONTEXT")
                continue
            if candidate is not None:
                return candidate
        for bars, timeframe in ((candles_15m, "15m"), (candles_30m, "30m")):
            if not bars:
                continue
            candidate = evaluate_momentum_breakout_research(
                bars, timeframe=timeframe, _prevalidated=_prevalidated,
            )
            if candidate is not None and candidate.side != regime.direction:
                if diagnostics is not None:
                    diagnostics.append("MOMENTUM_BREAKOUT_COUNTERTREND_TO_TREND_CONTEXT")
                continue
            if candidate is not None:
                return candidate
        if diagnostics is not None:
            diagnostics.append("TREND_REGIME_NO_QUALIFYING_NON_QUARANTINED_SETUP")
        return None

    if regime.label == "RANGE":
        if diagnostics is not None:
            diagnostics.append("RANGE_EDGE_REJECTION_QUARANTINED_NEGATIVE_HISTORICAL_EXPECTANCY")
        preferred = regime.source_timeframe or "15m"
        ordered = (
            ((candles_15m, "15m"), (candles_30m, "30m"))
            if preferred == "15m"
            else ((candles_30m, "30m"), (candles_15m, "15m"))
        )
        for bars, timeframe in ordered:
            if not bars:
                continue
            candidate = evaluate_sweep_reclaim_research(
                bars, timeframe=timeframe, diagnostics=diagnostics,
                _prevalidated=_prevalidated,
            )
            if candidate is not None and regime.direction in {"LONG", "SHORT"} and candidate.side != regime.direction:
                if diagnostics is not None:
                    diagnostics.append("SWEEP_RECLAIM_COUNTERTREND_TO_RANGE_CONTEXT")
                continue
            if candidate is not None:
                return candidate
        for bars, timeframe in ordered:
            if not bars:
                continue
            candidate = evaluate_momentum_breakout_research(
                bars, timeframe=timeframe, _prevalidated=_prevalidated,
            )
            if candidate is not None and regime.direction in {"LONG", "SHORT"} and candidate.side != regime.direction:
                if diagnostics is not None:
                    diagnostics.append("MOMENTUM_BREAKOUT_COUNTERTREND_TO_RANGE_CONTEXT")
                continue
            if candidate is not None:
                return candidate
        if diagnostics is not None:
            diagnostics.append("RANGE_REGIME_NO_QUALIFYING_NON_QUARANTINED_SETUP")
        return None

    # Transition is not an excuse to force a direction.
    for bars, timeframe in ((candles_15m, "15m"), (candles_30m, "30m")):
        if not bars:
            continue
        candidate = evaluate_sweep_reclaim_research(
            bars, timeframe=timeframe, diagnostics=diagnostics,
            _prevalidated=_prevalidated,
        )
        if candidate is not None:
            return candidate
    for bars, timeframe in ((candles_15m, "15m"), (candles_30m, "30m")):
        if not bars:
            continue
        candidate = evaluate_momentum_breakout_research(
            bars, timeframe=timeframe, _prevalidated=_prevalidated,
        )
        if candidate is not None:
            return candidate
    if diagnostics is not None:
        diagnostics.append("TRANSITION_REGIME_ABSTAIN")
    return None


def evaluate_sp2l_research(
    candles: list[Candle], *, timeframe: str = "15m",
    _prevalidated: bool = False,
) -> SignalCandidate | None:
    """Independent Spike -> Pullback -> Second-Leg continuation detector.

    This is deliberately separate from sweep/FVG and EMA logic. It uses only
    the impulse candle, the first pullback, the second-leg trigger, and ATR for
    volatility-scaled risk. Research-only until cost-aware OOS validation.
    """
    interval = 900 if timeframe == "15m" else 1800 if timeframe == "30m" else 0
    if not interval or len(candles) < 40:
        return None
    if any(right.timestamp - left.timestamp != interval for left, right in zip(candles, candles[1:])):
        return None
    if not _prevalidated and not _valid_series(candles):
        return None

    spike, pullback, trigger = candles[-3], candles[-2], candles[-1]
    atr_value = atr(candles[-100:], 14) if len(candles) >= 100 else atr(candles, 14)
    if atr_value <= 0:
        return None

    spike_range = spike.high - spike.low
    spike_body = abs(spike.close - spike.open)
    if spike_range <= 0 or spike_body < 1.2 * atr_value:
        return None
    if spike_body / spike_range < 0.62:
        return None

    pad = max(0.15 * atr_value, trigger.close * 0.0003)
    side: str
    if spike.close > spike.open:
        close_location = (spike.close - spike.low) / spike_range
        retracement = (spike.close - pullback.low) / spike_body
        valid_pullback = (
            close_location >= 0.75
            and 0.15 <= retracement <= 0.65
            and pullback.close > spike.open
            and pullback.low > spike.low
        )
        second_leg = (
            trigger.close > trigger.open
            and trigger.close > pullback.high
            and trigger.close - spike.close <= 1.0 * atr_value
        )
        side = "LONG"
        stop = pullback.low - pad
    else:
        close_location = (spike.high - spike.close) / spike_range
        retracement = (pullback.high - spike.close) / spike_body
        valid_pullback = (
            close_location >= 0.75
            and 0.15 <= retracement <= 0.65
            and pullback.close < spike.open
            and pullback.high < spike.high
        )
        second_leg = (
            trigger.close < trigger.open
            and trigger.close < pullback.low
            and spike.close - trigger.close <= 1.0 * atr_value
        )
        side = "SHORT"
        stop = pullback.high + pad

    if not (valid_pullback and second_leg):
        return None

    entry = trigger.close
    risk = entry - stop if side == "LONG" else stop - entry
    if risk <= 0 or risk >= entry * 0.015:
        return None
    structural = _structure_targets(candles, side, entry, risk)
    targets = _bounded_magic_cat_targets(entry, side, structural)
    if targets is None:
        return None
    reward_r = [abs(target - entry) / risk for target in targets]
    if reward_r[0] < 1.2 or any(b <= a for a, b in zip(reward_r, reward_r[1:])):
        return None

    return SignalCandidate(
        side=side,
        score=82,
        entry_reference=entry,
        stop=stop,
        targets=targets,
        setup_type=f"SP2L_SPIKE_PULLBACK_SECOND_LEG_{timeframe.upper()}_RESEARCH",
        reasons=(
            "independent SP2L: directional impulse with >=1.2 ATR body and >=62% body/range",
            "first pullback retraces 15%-65% of impulse body without invalidating its origin",
            "second leg confirms by closing beyond the pullback candle",
            "EMA, sweep and FVG are not prerequisites; stop is beyond pullback structure",
            "targets follow structure-derived levels and >=1.2R TP1",
        ),
        timeframe=timeframe,
    )


def evaluate_adaptive_candidates_research(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    diagnostics: list[str] | None = None,
    _prevalidated: bool = False,
) -> list[SignalCandidate]:
    """Evaluate independent setup families; no single engine can veto another.

    Returns every structurally valid candidate for later live-quote, friction,
    and conflict checks. This function does not publish signals and does not
    use indicator voting. Trend pullback is evaluated as a separate research
    family, not a directional vote or a live-release shortcut.
    """
    regime = classify_market_regime(
        candles_15m, candles_30m, candles_1h, _prevalidated=_prevalidated,
    )
    candidates: list[SignalCandidate] = []
    # Imported lazily to keep the SP2L V2 research module isolated from the
    # core strategy module while making it visible to the paper-only funnel.
    from hamir_ai.sp2l_v2 import evaluate_sp2l_v2_research
    engines = (
        ("SWEEP_RECLAIM", evaluate_sweep_reclaim_research),
        ("MOMENTUM_BREAKOUT", evaluate_momentum_breakout_research),
        ("SP2L", evaluate_sp2l_research),
        ("SP2L_V2", evaluate_sp2l_v2_research),
        ("STRUCTURE_BREAK_RETEST", evaluate_structure_pullback_research),
        ("TREND_PULLBACK", evaluate_trend_pullback_research),
    )
    timeframes = (("15m", candles_15m), ("30m", candles_30m))
    for engine_name, evaluator in engines:
        for timeframe, bars in timeframes:
            if not bars:
                continue
            engine_diagnostics: list[str] = []
            if engine_name == "SWEEP_RECLAIM":
                candidate = evaluator(
                    bars, timeframe=timeframe, diagnostics=engine_diagnostics,
                    _prevalidated=_prevalidated,
                )
            elif engine_name == "MOMENTUM_BREAKOUT":
                candidate = evaluator(bars, timeframe=timeframe, _prevalidated=_prevalidated)
            elif engine_name in {"STRUCTURE_BREAK_RETEST", "TREND_PULLBACK"}:
                if regime.direction in {"LONG", "SHORT"}:
                    candidate = evaluator(
                        bars, regime.direction, timeframe=timeframe,
                        _prevalidated=_prevalidated,
                    )
                else:
                    candidate = None
                    engine_diagnostics.append(f"{engine_name}_NEUTRAL_CONTEXT")
            else:
                candidate = evaluator(bars, timeframe=timeframe, _prevalidated=_prevalidated)

            if diagnostics is not None:
                diagnostics.append(f"{engine_name}_{timeframe.upper()}_EVALUATED")
                diagnostics.extend(engine_diagnostics)
            if candidate is None:
                continue
            if regime.direction in {"LONG", "SHORT"} and candidate.side != regime.direction:
                if diagnostics is not None:
                    diagnostics.append(f"{engine_name}_{timeframe.upper()}_CONTEXT_DIRECTION_CONFLICT")
                continue
            candidates.append(candidate)

    # Opposite directions from independent setup families are not a reason
    # to erase every candidate. The caller performs deterministic arbitration
    # (score, then fresher timeframe) and executable-quote validation per
    # candidate. Preserve the candidates and expose the conflict diagnostically.
    directions = {candidate.side for candidate in candidates}
    if len(directions) > 1 and diagnostics is not None:
        diagnostics.append("ADAPTIVE_ENGINE_DIRECTION_CONFLICT_REQUIRES_ARBITRATION")
    if diagnostics is not None:
        diagnostics.append(f"ADAPTIVE_VALID_CANDIDATES:{len(candidates)}")
        if not candidates:
            diagnostics.append(f"ADAPTIVE_NO_CANDIDATE_REGIME_{regime.label}")
    return candidates
