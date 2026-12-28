"""Research-only, single-target 5m super-risky scalper.

This module is isolated behind its own release gate in the channel publisher.
It separates the 5m setup from leverage suitability: venue-specific margin
inputs determine the leverage tier, but a contract below 30x is not rejected
when a lower, safer leverage can support the setup. It never submits orders.
"""
from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from hamir_ai.exchange.models import Candle
from hamir_ai.indicators import atr, ema


@dataclass(frozen=True)
class SuperRiskyCandidate:
    side: str
    entry_reference: float
    stop: float
    target: float
    risk_reward: float
    leverage: int | None
    estimated_margin_roi_pct: float | None
    setup_type: str = "M5_EMA200_SWEEP_RECLAIM"
    timeframe: str = "5m"
    reasons: tuple[str, ...] = ()


def _valid_5m(candles: list[Candle], minimum: int = 220) -> bool:
    if len(candles) < minimum:
        return False
    times = [c.timestamp for c in candles]
    if times != sorted(times) or len(times) != len(set(times)):
        return False
    if any(timestamp % 300 != 0 for timestamp in times):
        return False
    if any(b - a != 300 for a, b in zip(times, times[1:])):
        return False
    for c in candles:
        if not all(isfinite(v) for v in (c.open, c.high, c.low, c.close, c.volume)):
            return False
        if (min(c.open, c.high, c.low, c.close) <= 0 or c.volume < 0
                or c.high < max(c.open, c.close, c.low)
                or c.low > min(c.open, c.close, c.high)):
            return False
    return True



def _resample_5m(candles: list[Candle], interval_seconds: int) -> list[Candle]:
    """Build only complete, UTC-aligned higher-timeframe bars from closed 5m candles."""
    if interval_seconds not in {900, 3600}:
        raise ValueError("unsupported higher timeframe")
    required = interval_seconds // 300
    grouped: dict[int, list[Candle]] = {}
    for bar in candles:
        bucket = (int(bar.timestamp) // interval_seconds) * interval_seconds
        grouped.setdefault(bucket, []).append(bar)
    result: list[Candle] = []
    for bucket, bars in sorted(grouped.items()):
        bars = sorted(bars, key=lambda item: item.timestamp)
        if len(bars) != required:
            continue
        if [int(item.timestamp) for item in bars] != [
            bucket + index * 300 for index in range(required)
        ]:
            continue
        result.append(Candle(
            timestamp=bucket,
            open=bars[0].open,
            high=max(item.high for item in bars),
            low=min(item.low for item in bars),
            close=bars[-1].close,
            volume=sum(item.volume for item in bars),
        ))
    return result


def _higher_timeframe_bias(candles_5m: list[Candle]) -> str:
    """Require 15m structure and 1h location to agree before calling a trend directional."""
    bars15 = _resample_5m(candles_5m, 900)
    bars60 = _resample_5m(candles_5m, 3600)
    if len(bars15) < 55 or len(bars60) < 20:
        return "NEUTRAL"
    closes15 = [bar.close for bar in bars15]
    closes60 = [bar.close for bar in bars60]
    ema20_15, ema50_15 = ema(closes15, 20), ema(closes15, 50)
    ema20_60 = ema(closes60, 20)
    if closes15[-1] > ema50_15 and ema20_15 > ema50_15 and closes60[-1] > ema20_60:
        return "LONG"
    if closes15[-1] < ema50_15 and ema20_15 < ema50_15 and closes60[-1] < ema20_60:
        return "SHORT"
    return "NEUTRAL"


def _countertrend_displacement_confirmed(
    candle: Candle, atr_value: float, prior_volumes: list[float], side: str,
) -> bool:
    """Allow a countertrend reversal only when its trigger is a genuine impulse, not a weak wick break."""
    candle_range = candle.high - candle.low
    if candle_range <= 0 or atr_value <= 0 or not prior_volumes:
        return False
    median_volume = sorted(prior_volumes)[len(prior_volumes) // 2]
    body = abs(candle.close - candle.open)
    if body < 0.65 * atr_value or candle_range < 0.90 * atr_value:
        return False
    if median_volume <= 0 or candle.volume < 1.25 * median_volume:
        return False
    close_location = (
        (candle.close - candle.low) / candle_range
        if side == "LONG" else
        (candle.high - candle.close) / candle_range
    )
    return close_location >= 0.80


def _safe_leverage(
    stop_pct: float,
    maintenance_margin_rate: float,
    round_trip_cost_bps: float,
    *,
    min_leverage: int = 1,
    max_leverage: int = 50,
) -> int | None:
    if not (0 < stop_pct < 1 and 0 <= maintenance_margin_rate < 1
            and round_trip_cost_bps >= 0 and 1 <= min_leverage <= max_leverage <= 50):
        return None
    friction = round_trip_cost_bps / 10_000
    required_headroom = stop_pct + friction
    # Deliberately reserve half of theoretical margin headroom. The exact
    # exchange liquidation formula/risk tier must replace this approximation
    # before any production use.
    for leverage in range(max_leverage, min_leverage - 1, -1):
        theoretical = (1.0 / leverage) - maintenance_margin_rate
        if theoretical > 0 and required_headroom <= 0.5 * theoretical:
            return leverage
    return None


def evaluate_super_risky_5m(
    candles_5m: list[Candle],
    *,
    asof_timestamp: int,
    maintenance_margin_rate: float | None,
    contract_max_leverage: int | None,
    round_trip_cost_bps: float,
    min_risk_reward: float = 1.0,
    sweep_lookback: int = 12,
) -> SuperRiskyCandidate | None:
    """Return one single-target 5m candidate, or None; never places orders.

    The caller must pass only fully closed 5m candles from one venue. A live
    caller must replace entry_reference with a fresh executable quote and rerun
    spread, drift, precision and order-book freshness checks.
    """
    if (not _valid_5m(candles_5m)
            or not isfinite(round_trip_cost_bps)
            or not isfinite(min_risk_reward)
            or round_trip_cost_bps < 0 or min_risk_reward <= 0):
        return None
    candle_close_time = candles_5m[-1].timestamp + 300
    if candle_close_time > asof_timestamp or asof_timestamp - candle_close_time > 300:
        return None
    if sweep_lookback < 5 or len(candles_5m) < max(220, sweep_lookback + 5):
        return None

    closes = [c.close for c in candles_5m]
    ema200 = ema(closes, 200)
    atr14 = atr(candles_5m[-100:], 14)
    if atr14 <= 0:
        return None

    last = candles_5m[-1]
    micro = candles_5m[-3:-1]
    if len(micro) != 2:
        return None
    micro_high = max(c.high for c in micro)
    micro_low = min(c.low for c in micro)
    pad = max(0.10 * atr14, last.close * 0.00015)

    side: str | None = None
    sweep_extreme: float | None = None
    structural_target: float | None = None
    # A sweep may form up to three closed 5m bars before the final
    # micro-structure break. Requiring both events on one candle was an
    # accidental same-bar constraint and suppressed valid follow-through.
    first_sweep = max(sweep_lookback + 2, len(candles_5m) - 4)
    for sweep_index in range(first_sweep, len(candles_5m)):
        sweep = candles_5m[sweep_index]
        prior = candles_5m[sweep_index - sweep_lookback - 2:sweep_index - 2]
        if len(prior) != sweep_lookback:
            continue
        prior_low = min(c.low for c in prior)
        prior_high = max(c.high for c in prior)
        later = candles_5m[sweep_index + 1:]
        if (sweep.low < prior_low and sweep.close > prior_low
                and sweep.close > sweep.open
                and last.close > last.open and last.close > micro_high
                and all(c.low > sweep.low for c in later)):
            side, sweep_extreme, structural_target = "LONG", sweep.low, prior_high
            break
        if (sweep.high > prior_high and sweep.close < prior_high
                and sweep.close < sweep.open
                and last.close < last.open and last.close < micro_low
                and all(c.high < sweep.high for c in later)):
            side, sweep_extreme, structural_target = "SHORT", sweep.high, prior_low
            break
    if side is None or sweep_extreme is None or structural_target is None:
        return None

    ema_regime = "above" if last.close >= ema200 else "below"
    higher_bias = _higher_timeframe_bias(candles_5m)
    if higher_bias in {"LONG", "SHORT"} and side != higher_bias:
        if not _countertrend_displacement_confirmed(
            last, atr14, [bar.volume for bar in candles_5m[-21:-1]], side,
        ):
            return None
    entry = last.close
    if side == "LONG":
        stop = sweep_extreme - pad
        target = structural_target
        risk = entry - stop
        reward = target - entry
    else:
        stop = sweep_extreme + pad
        target = structural_target
        risk = stop - entry
        reward = entry - target
    if risk <= 0 or reward <= 0 or risk >= entry * 0.02:
        return None
    # Evaluate reward/risk after round-trip friction. Gross RR can look
    # attractive while fees and slippage consume most of the available target.
    friction = round_trip_cost_bps / 10_000
    net_reward_pct = reward / entry - friction
    net_risk_pct = risk / entry + friction
    if net_reward_pct <= 0 or net_risk_pct <= 0:
        return None
    rr = net_reward_pct / net_risk_pct
    if rr < min_risk_reward:
        return None

    # Setup discovery is independent from leverage approval. If the venue
    # does not expose verified contract/user risk tiers, keep the setup for
    # research with leverage deliberately unset rather than suppressing it or
    # inventing a 0.5% MMR / 50x limit.
    leverage: int | None = None
    margin_roi: float | None = None
    margin_inputs_verified = (
        maintenance_margin_rate is not None
        and contract_max_leverage is not None
        and isfinite(maintenance_margin_rate)
        and 0 <= maintenance_margin_rate < 1
        and contract_max_leverage >= 1
    )
    if margin_inputs_verified:
        leverage = _safe_leverage(
            risk / entry, maintenance_margin_rate, round_trip_cost_bps,
            min_leverage=1, max_leverage=min(50, contract_max_leverage),
        )
        if leverage is not None:
            margin_roi = net_reward_pct * leverage * 100
    leverage_reason = (
        "venue-specific leverage tier passed conservative margin-headroom check"
        if leverage is not None
        else "venue MMR/max leverage unavailable or insufficient; leverage intentionally omitted"
    )
    return SuperRiskyCandidate(
        side=side,
        entry_reference=entry,
        stop=stop,
        target=target,
        risk_reward=rr,
        leverage=leverage,
        estimated_margin_roi_pct=margin_roi,
        reasons=(
            "closed 5m liquidity sweep/reclaim followed by a separate micro-structure break within three bars",
            f"EMA200 local context: price closed {ema_regime} the 200-period average",
            f"15m/1h directional context: {higher_bias}",
            "countertrend setup requires 0.65 ATR body, 1.25x median volume and close in outer 20% of trigger candle",
            "two-bar micro-structure break",
            "single structural target and sweep-extreme stop",
            leverage_reason,
        ),
    )
