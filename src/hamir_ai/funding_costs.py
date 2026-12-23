"""Point-in-time funding-cost helpers for read-only perpetual backtests.

Funding records are settlement observations from TheTrueTrade. Positive rates
charge longs and credit shorts; negative rates do the reverse. Costs are
expressed as a percentage of entry notional and are kept separate from price
returns so incomplete history is never silently treated as zero cost.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Any, Iterable


@dataclass(frozen=True)
class FundingRecord:
    timestamp: int
    rate: float
    mark_price: float
    interval_hours: float


def _number(value: Any, field: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid funding {field}") from exc
    if not isfinite(result):
        raise ValueError(f"invalid funding {field}")
    return result


def _timestamp(value: Any) -> int:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("funding calcTime must be a non-empty ISO-8601 string")
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("invalid funding calcTime") from exc
    if parsed.tzinfo is None:
        raise ValueError("funding calcTime must include a timezone")
    return int(parsed.astimezone(timezone.utc).timestamp())


def normalize_funding_records(rows: Iterable[dict[str, Any]]) -> list[FundingRecord]:
    """Parse, validate, sort and deduplicate exchange funding observations."""
    by_timestamp: dict[int, FundingRecord] = {}
    for row in rows:
        record = FundingRecord(
            timestamp=_timestamp(row.get("calcTime")),
            rate=_number(row.get("lastFundingRate"), "rate"),
            mark_price=_number(row.get("markPrice"), "mark price"),
            interval_hours=_number(row.get("fundingIntervalHours"), "interval"),
        )
        if record.mark_price <= 0 or record.interval_hours <= 0:
            raise ValueError("funding mark price and interval must be positive")
        previous = by_timestamp.get(record.timestamp)
        if previous is not None and previous != record:
            raise ValueError("conflicting funding records share the same timestamp")
        by_timestamp[record.timestamp] = record
    return [by_timestamp[key] for key in sorted(by_timestamp)]


def funding_cost_pct(
    records: Iterable[FundingRecord],
    side: str,
    entry_price: float,
    entry_time: int,
    exit_time: int,
) -> tuple[float, int]:
    """Return signed funding cost (% of entry notional) and settlements counted.

    Positive cost means paid; negative cost means received. Entry-time
    settlements are excluded, exit-time settlements are included.
    """
    if side not in {"LONG", "SHORT"}:
        raise ValueError("side must be LONG or SHORT")
    if not isfinite(entry_price) or entry_price <= 0 or exit_time < entry_time:
        raise ValueError("invalid funding trade interval or entry price")
    direction = 1.0 if side == "LONG" else -1.0
    cost_pct = 0.0
    count = 0
    for record in records:
        if entry_time < record.timestamp <= exit_time:
            cost_pct += direction * record.rate * (record.mark_price / entry_price) * 100.0
            count += 1
    return round(cost_pct, 8), count


def funding_coverage_complete(
    records: list[FundingRecord], entry_time: int, exit_time: int
) -> bool:
    """Fail closed when the trade interval crosses an unobserved funding slot."""
    if not records or exit_time < entry_time:
        return False
    first, last = records[0], records[-1]
    first_interval = first.interval_hours * 3600.0
    last_interval = last.interval_hours * 3600.0
    if entry_time < first.timestamp - first_interval:
        return False
    if exit_time > last.timestamp + last_interval:
        return False

    for left, right in zip(records, records[1:]):
        interval = left.interval_hours * 3600.0
        # A normal adjacent settlement may reflect either the old or new
        # interval when the exchange changes cadence.
        allowed_gap = max(interval, right.interval_hours * 3600.0) * 1.5
        if right.timestamp - left.timestamp <= allowed_gap:
            continue
        expected = left.timestamp + int(interval)
        while expected < right.timestamp:
            if entry_time < expected <= exit_time:
                return False
            expected += int(interval)
    return True
