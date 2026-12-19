"""Deterministic gold macro-event risk assessment.

This module consumes verified event records from a future calendar adapter.
It does not fetch news, infer missing consensus values, or issue trade direction.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum


class NewsRiskState(StrEnum):
    NORMAL = "NORMAL"
    PRE_EVENT = "PRE_EVENT"
    RELEASE_SHOCK = "RELEASE_SHOCK"
    PRICE_DISCOVERY = "PRICE_DISCOVERY"
    DATA_UNAVAILABLE = "DATA_UNAVAILABLE"


@dataclass(frozen=True)
class MacroEvent:
    event_id: str
    name: str
    scheduled_at_utc: int
    impact: str
    verified: bool
    source: str


@dataclass(frozen=True)
class NewsRiskAssessment:
    state: NewsRiskState
    event_id: str | None
    event_name: str | None
    minutes_to_event: int | None
    reason: str
    price_confirmation_required: bool


def assess_gold_news_risk(
    now_utc: int,
    events: list[MacroEvent],
    *,
    calendar_updated_at_utc: int | None,
    max_calendar_age_seconds: int = 6 * 60 * 60,
    pre_event_minutes: int = 30,
    release_shock_minutes: int = 5,
    price_discovery_minutes: int = 30,
) -> NewsRiskAssessment:
    """Fail closed on stale/unverified calendar; prioritize nearest verified high-impact event."""
    if min(max_calendar_age_seconds, pre_event_minutes, release_shock_minutes,
           price_discovery_minutes) < 0:
        raise ValueError("news-risk windows must be non-negative")
    if (calendar_updated_at_utc is None or calendar_updated_at_utc > now_utc
            or now_utc - calendar_updated_at_utc > max_calendar_age_seconds):
        return NewsRiskAssessment(
            NewsRiskState.DATA_UNAVAILABLE, None, None, None,
            "calendar missing, future-dated, or stale", True,
        )

    relevant = sorted(
        (event for event in events
         if event.verified and event.impact.upper() in {"HIGH", "CRITICAL"}
         and event.scheduled_at_utc > 0 and event.source.strip()),
        key=lambda event: event.scheduled_at_utc,
    )
    for event in relevant:
        delta = event.scheduled_at_utc - now_utc
        if 0 <= delta <= pre_event_minutes * 60:
            return NewsRiskAssessment(
                NewsRiskState.PRE_EVENT, event.event_id, event.name,
                int(delta // 60), "high-impact event approaching", True,
            )
        elapsed = -delta
        if 0 <= elapsed <= release_shock_minutes * 60:
            return NewsRiskAssessment(
                NewsRiskState.RELEASE_SHOCK, event.event_id, event.name, 0,
                "release shock window; block fresh entries", True,
            )
        if 0 <= elapsed <= price_discovery_minutes * 60:
            return NewsRiskAssessment(
                NewsRiskState.PRICE_DISCOVERY, event.event_id, event.name, 0,
                "wait for closed-bar price confirmation and normal execution conditions", True,
            )

    return NewsRiskAssessment(
        NewsRiskState.NORMAL, None, None, None,
        "no verified high-impact event in configured risk window", False,
    )
