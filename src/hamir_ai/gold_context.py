"""Timezone-aware session context for gold-linked instruments.

Session labels are contextual metadata, not trade signals. Times are calculated
from IANA zones so London/New York daylight-saving changes are handled.
"""
from __future__ import annotations

from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

TEHRAN = ZoneInfo("Asia/Tehran")
TOKYO = ZoneInfo("Asia/Tokyo")
LONDON = ZoneInfo("Europe/London")
NEW_YORK = ZoneInfo("America/New_York")


def _inside(value: time, start: time, end: time) -> bool:
    return start <= value < end


def session_context(timestamp: int | float | None = None) -> dict[str, str | list[str]]:
    """Return local clocks and approximate active cash-session windows.

    Tokyo: 09:00-15:00 JST; London: 08:00-17:00 local; New York:
    08:00-17:00 local. These are configurable research windows, not exchange
    opening hours for a 24/7 perpetual contract.
    """
    instant = datetime.now(timezone.utc) if timestamp is None else datetime.fromtimestamp(
        float(timestamp), tz=timezone.utc
    )
    tehran = instant.astimezone(TEHRAN)
    tokyo = instant.astimezone(TOKYO)
    london = instant.astimezone(LONDON)
    new_york = instant.astimezone(NEW_YORK)

    active: list[str] = []
    if _inside(tokyo.time(), time(9), time(15)):
        active.append("TOKYO")
    if _inside(london.time(), time(8), time(17)):
        active.append("LONDON")
    if _inside(new_york.time(), time(8), time(17)):
        active.append("NEW_YORK")

    overlap = "LONDON_NEW_YORK" if {"LONDON", "NEW_YORK"}.issubset(active) else (
        "TOKYO_LONDON" if {"TOKYO", "LONDON"}.issubset(active) else "NONE"
    )
    return {
        "tehran_time": tehran.strftime("%Y-%m-%d %H:%M:%S"),
        "tehran_timezone": "Asia/Tehran",
        "tokyo_time": tokyo.strftime("%H:%M"),
        "london_time": london.strftime("%H:%M"),
        "new_york_time": new_york.strftime("%H:%M"),
        "active_sessions": active,
        "active_label": "+".join(active) if active else "QUIET_WINDOW",
        "overlap": overlap,
    }
