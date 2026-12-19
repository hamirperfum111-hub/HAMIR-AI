"""Event-aware gold macro overlay.

Calendar surprise is a hypothesis, never a trade signal by itself. A fresh
high-impact release can only tilt the gold setup after closed-candle price
confirmation agrees with the 1h trend. Missing calendar data fails neutral.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import os
import re

import httpx

from hamir_ai.exchange.models import Candle
from hamir_ai.indicators import atr, ema

CALENDAR_URL = "https://api.tradingeconomics.com/calendar/country/All"


@dataclass(frozen=True)
class GoldMacroAssessment:
    bias: str
    status: str
    event_name: str = ""
    surprise: str = ""
    reason: str = ""


def _event_time(value: str) -> datetime:
    raw = value.strip()
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        try:
            try:
                dt = datetime.strptime(raw, "%m/%d/%Y %I:%M:%S %p").replace(tzinfo=timezone.utc)
            except ValueError:
                dt = datetime.strptime(raw, "%m/%d/%Y %I:%M %p").replace(tzinfo=timezone.utc)
        except ValueError:
            dt = parsedate_to_datetime(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _number(value: object) -> float | None:
    if value is None:
        return None
    raw = str(value).strip().replace(",", "").replace("%", "")
    match = re.search(r"[-+]?\d+(?:\.\d+)?", raw)
    if not match:
        return None
    number = float(match.group())
    suffix = raw[match.end():].strip().upper()
    if suffix.startswith("K"):
        number *= 1_000
    elif suffix.startswith("M"):
        number *= 1_000_000
    elif suffix.startswith("B"):
        number *= 1_000_000_000
    return number


def _event_polarity(event: dict) -> int:
    name = " ".join(str(event.get(k, "")) for k in ("Category", "Event")).lower()
    if any(x in name for x in ("unemployment rate", "jobless claims", "initial claims")):
        return 1  # Higher unemployment/claims generally weighs on USD; not deterministic.
    if any(x in name for x in ("interest rate", "federal funds", "policy rate")):
        return -1  # A higher-than-expected policy rate is usually USD-positive.
    if any(x in name for x in ("cpi", "consumer price", "pce", "ppi", "inflation")):
        return -1
    if any(x in name for x in ("non farm", "nonfarm", "payroll", "retail sales", "gdp", "ism", "pmi")):
        return -1
    return 0


def _gold_relevant_high_impact(event: dict) -> bool:
    country = str(event.get("Country", "")).strip().lower()
    if country != "united states" or str(event.get("Importance", "")) != "3":
        return False
    return _event_polarity(event) != 0


def _event_bias(event: dict) -> tuple[str, str] | None:
    polarity = _event_polarity(event)
    actual, forecast = _number(event.get("Actual")), _number(event.get("Forecast"))
    if not polarity or actual is None or forecast is None:
        return None
    delta = actual - forecast
    scale = max(abs(forecast), 1.0)
    surprise_pct = abs(delta) / scale * 100
    if surprise_pct < 0.05:
        return "NEUTRAL", "نتیجه تقریباً مطابق پیش‌بینی"
    # polarity=-1 means stronger/higher data is generally gold-negative.
    direction = "SHORT" if delta * polarity < 0 else "LONG"
    if polarity == 1:
        direction = "LONG" if delta > 0 else "SHORT"
    return direction, f"Actual={actual:g}, Forecast={forecast:g}, surprise={delta:+g}"


def assess_gold_macro(
    events: list[dict], candles_15m: list[Candle], candles_1h: list[Candle],
    now: datetime | None = None,
) -> GoldMacroAssessment:
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    relevant: list[tuple[datetime, dict]] = []
    for event in events:
        if not isinstance(event, dict) or not _gold_relevant_high_impact(event):
            continue
        try:
            event_time = _event_time(str(event.get("Date", "")))
        except (TypeError, ValueError, OverflowError):
            continue
        delta = (event_time - instant).total_seconds()
        if 0 <= delta <= 15 * 60:
            return GoldMacroAssessment("NEUTRAL", "NEWS_BLACKOUT", str(event.get("Event", "")),
                                       reason="خبر پرریسک در ۱۵ دقیقه آینده؛ ورود جدید متوقف است.")
        # Do not let a just-released event disappear from the gate. The first
        # 15 minutes after release are a separate no-entry window while price
        # discovery and fully closed candles are still forming.
        if -15 * 60 < delta < 0:
            return GoldMacroAssessment("NEUTRAL", "POST_RELEASE_WAIT", str(event.get("Event", "")),
                                       reason="خبر تازه منتشر شده؛ تا تشکیل کندل‌های بسته‌شده پس از خبر ورود متوقف است.")
        if -120 * 60 <= delta <= -15 * 60:
            relevant.append((event_time, event))
    if not relevant:
        return GoldMacroAssessment("NEUTRAL", "NO_FRESH_HIGH_IMPACT_RELEASE",
                                   reason="خبر مهم تازه و قابل سنجش در دسترس نیست؛ فقط تحلیل تکنیکال.")
    recent = sorted(relevant, key=lambda x: x[0])[-3:]
    scored = []
    for event_time, event in recent:
        result = _event_bias(event)
        if result and result[0] != "NEUTRAL":
            scored.append((result[0], event, result[1]))
    if not scored:
        return GoldMacroAssessment("NEUTRAL", "NO_MEASURABLE_SURPRISE",
                                   reason="عدد واقعی/پیش‌بینی برای تعیین غافلگیری معتبر موجود نیست.")
    directions = {x[0] for x in scored}
    if len(directions) != 1:
        return GoldMacroAssessment("NEUTRAL", "CONFLICTING_MACRO_SURPRISES",
                                   reason="خبرهای اخیر اثر متناقض دارند؛ جهت‌گیری خبری صادر نمی‌شود.")
    event_bias, event, surprise = scored[-1]
    event_time = next(ts for ts, row in recent if row is event)
    closed_15m = [c for c in candles_15m if c.timestamp + 15 * 60 <= int(instant.timestamp())]
    closed_1h = [c for c in candles_1h if c.timestamp + 60 * 60 <= int(instant.timestamp())]
    if len(closed_15m) < 5 or len(closed_1h) < 200:
        return GoldMacroAssessment("NEUTRAL", "INSUFFICIENT_PRICE_CONFIRMATION",
                                   str(event.get("Event", "")), surprise,
                                   "برای تأیید واکنش خبر، کندل بسته‌شده کافی نیست.")
    post_event_bars = [
        c for c in closed_15m if c.timestamp >= int(event_time.timestamp())
    ]
    if len(post_event_bars) < 2:
        return GoldMacroAssessment("NEUTRAL", "INSUFFICIENT_POST_NEWS_CANDLES",
                                   str(event.get("Event", "")), surprise,
                                   "پس از خبر هنوز دو کندل ۱۵دقیقه‌ای کامل برای تأیید واکنش تشکیل نشده است.")
    atr15 = atr(closed_15m[-100:], 14)
    move = post_event_bars[-1].close - post_event_bars[0].open
    price_direction = "LONG" if move > 0 else "SHORT" if move < 0 else "NEUTRAL"
    closes = [c.close for c in closed_1h[-500:]]
    e50, e200 = ema(closes, 50), ema(closes, 200)
    # Use the latest fully closed 1h candle; never read an in-progress bar.
    last_hour = closed_1h[-1].close
    trend = "LONG" if e50 > e200 and last_hour > e50 else (
        "SHORT" if e50 < e200 and last_hour < e50 else "NEUTRAL"
    )
    if atr15 <= 0 or abs(move) < 0.25 * atr15 or price_direction != event_bias or trend != event_bias:
        return GoldMacroAssessment("NEUTRAL", "NEWS_NOT_PRICE_CONFIRMED",
                                   str(event.get("Event", "")), surprise,
                                   "غافلگیری خبر با واکنش قیمت و روند یک‌ساعته هم‌جهت نیست.")
    return GoldMacroAssessment(event_bias, "NEWS_AND_PRICE_CONFIRMED",
                               str(event.get("Event", "")), surprise,
                               "غافلگیری خبر، حرکت کندل‌های ۱۵دقیقه و روند ۱ساعته هم‌جهت‌اند.")


async def fetch_gold_calendar(now: datetime | None = None) -> list[dict]:
    api_key = os.getenv("TRADING_ECONOMICS_API_KEY", "").strip()
    if not api_key:
        return []
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    start = (instant - timedelta(hours=2)).date().isoformat()
    end = (instant + timedelta(hours=2)).date().isoformat()
    async with httpx.AsyncClient(timeout=12.0) as client:
        response = await client.get(
            f"{CALENDAR_URL}/{start}/{end}",
            params={"c": api_key, "importance": 3, "f": "json"},
        )
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("Unexpected economic-calendar response")
    return payload
