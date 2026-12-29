"""Conservative lifecycle for future-price limit signals.

This module models signals only. It never submits or manages exchange orders.
A candle touch is not treated as a fill; a fresh executable quote is required.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from math import isfinite


@dataclass(frozen=True)
class PendingEntry:
    symbol: str
    side: str
    entry: float
    stop: float
    targets: tuple[float, float, float]
    setup_type: str
    timeframe: str
    issued_at: int
    expires_at: int
    status: str = "WAITING"
    touched_at: int | None = None
    fill_price: float | None = None
    reason: str | None = None


@dataclass(frozen=True)
class CandleRange:
    timestamp: int
    open: float
    high: float
    low: float
    close: float


def validate_pending_entry(order: PendingEntry) -> bool:
    values = (order.entry, order.stop, *order.targets)
    if not all(isfinite(float(value)) and float(value) > 0 for value in values):
        return False
    if order.side == "LONG":
        levels_valid = order.stop < order.entry < order.targets[0] < order.targets[1] < order.targets[2]
    elif order.side == "SHORT":
        levels_valid = order.stop > order.entry > order.targets[0] > order.targets[1] > order.targets[2]
    else:
        return False
    return (
        levels_valid
        and order.issued_at > 0
        and order.expires_at > order.issued_at
        and order.timeframe in {"5m", "15m", "30m"}
        and bool(order.symbol.strip())
        and bool(order.setup_type.strip())
    )


def advance_pending_entry(order: PendingEntry, bar: CandleRange, *, now: int) -> PendingEntry:
    """Advance WAITING using a closed OHLC bar; ambiguous bars fail conservatively."""
    if order.status != "WAITING":
        return order
    if not validate_pending_entry(order):
        return replace(order, status="CANCELLED_INVALIDATION", reason="INVALID_ORDER_LEVELS")
    if now >= order.expires_at:
        return replace(order, status="EXPIRED", reason="ENTRY_WINDOW_EXPIRED")
    if not all(isfinite(float(v)) for v in (bar.open, bar.high, bar.low, bar.close)):
        return replace(order, status="CANCELLED_INVALIDATION", reason="INVALID_CANDLE")
    if bar.low <= 0 or bar.high < max(bar.open, bar.close, bar.low) or bar.low > min(bar.open, bar.close, bar.high):
        return replace(order, status="CANCELLED_INVALIDATION", reason="INVALID_CANDLE")

    if order.side == "LONG":
        touched = bar.low <= order.entry
        invalidated = bar.low <= order.stop
    else:
        touched = bar.high >= order.entry
        invalidated = bar.high >= order.stop

    if invalidated and touched:
        return replace(order, status="CANCELLED_INVALIDATION", reason="ENTRY_STOP_ORDER_AMBIGUOUS_WITHIN_BAR")
    if invalidated:
        return replace(order, status="CANCELLED_INVALIDATION", reason="STRUCTURE_INVALIDATED_BEFORE_ENTRY")
    if touched:
        return replace(order, status="TOUCHED_UNCONFIRMED", touched_at=int(bar.timestamp), reason="WAITING_FOR_FRESH_EXECUTABLE_QUOTE")
    return order


def confirm_pending_fill(
    order: PendingEntry,
    *,
    bid: float,
    ask: float,
    quote_timestamp: int,
    now: int,
    max_quote_age_seconds: int = 5,
    max_spread_pct: float = 0.15,
) -> PendingEntry:
    """Confirm a simulated fill only from a fresh, executable two-sided quote."""
    if order.status != "TOUCHED_UNCONFIRMED":
        return order
    if now >= order.expires_at:
        return replace(order, status="EXPIRED", reason="ENTRY_WINDOW_EXPIRED_BEFORE_FILL_CONFIRMATION")
    if not all(isfinite(float(v)) for v in (bid, ask, max_spread_pct)) or bid <= 0 or ask <= bid:
        return replace(order, status="CANCELLED_INVALIDATION", reason="INVALID_EXECUTABLE_QUOTE")
    if quote_timestamp > now or now - quote_timestamp > max_quote_age_seconds:
        return replace(order, status="CANCELLED_INVALIDATION", reason="STALE_EXECUTABLE_QUOTE")
    spread_pct = (ask - bid) / ((ask + bid) / 2) * 100
    if spread_pct > max_spread_pct:
        return replace(order, status="CANCELLED_INVALIDATION", reason="SPREAD_EXCEEDS_ENTRY_BUDGET")
    if order.side == "LONG":
        if ask > order.entry:
            return replace(order, status="CANCELLED_INVALIDATION", reason="LIMIT_PRICE_NOT_EXECUTABLE")
        fill = min(order.entry, ask)
        if fill <= order.stop:
            return replace(order, status="CANCELLED_INVALIDATION", reason="QUOTE_ALREADY_BEYOND_STOP")
    else:
        if bid < order.entry:
            return replace(order, status="CANCELLED_INVALIDATION", reason="LIMIT_PRICE_NOT_EXECUTABLE")
        fill = max(order.entry, bid)
        if fill >= order.stop:
            return replace(order, status="CANCELLED_INVALIDATION", reason="QUOTE_ALREADY_BEYOND_STOP")
    return replace(order, status="FILLED_SIMULATED", fill_price=fill, reason="FRESH_QUOTE_CONFIRMED")
