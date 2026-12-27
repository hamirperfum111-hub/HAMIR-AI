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
