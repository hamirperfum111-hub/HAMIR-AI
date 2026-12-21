"""Event-aware gold macro overlay.

Calendar surprise is a hypothesis, never a trade signal by itself. A fresh
high-impact release can only tilt the gold setup after closed-candle price
confirmation agrees with the 1h trend. Missing calendar data fails neutral.
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import logging
import os
import re
from zoneinfo import ZoneInfo

import httpx

from hamir_ai.exchange.models import Candle
from hamir_ai.indicators import atr, ema

CALENDAR_URL = "https://api.tradingeconomics.com/calendar/country/All"
BLS_ICS_URL = "https://www.bls.gov/schedule/news_release/bls.ics"
BEA_SCHEDULE_URLS = (
    "https://www.bea.gov/news/schedule",
    "https://www.bea.gov/news/schedule/next-year",
)
FED_FOMC_URL = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
logger = logging.getLogger(__name__)
_EASTERN = ZoneInfo("America/New_York")
_MONTHS = {name.lower(): index for index, name in enumerate(
    ("January", "February", "March", "April", "May", "June",
     "July", "August", "September", "October", "November", "December"), 1
)}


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
    if any(x in name for x in ("non farm", "nonfarm", "payroll", "retail sales", "gdp", "ism", "pmi",
                               "employment cost", "import price index", "import and export price")):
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
        post_release_wait = max(15, int(event.get("PostReleaseBlackoutMinutes", 15)))
        if -post_release_wait * 60 < delta < 0:
            return GoldMacroAssessment(
                "NEUTRAL", "POST_RELEASE_WAIT", str(event.get("Event", "")),
                reason=f"خبر تازه منتشر شده؛ تا {post_release_wait} دقیقه پس از خبر ورود متوقف است.",
            )
        if -120 * 60 <= delta <= -post_release_wait * 60:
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


class _TableRows(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag.lower() == "tr":
            self._row = []
        elif tag.lower() in {"td", "th"} and self._row is not None:
            self._cell = []

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append(" ".join(" ".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None
            self._cell = None


class _PlainText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def text(self) -> str:
        return " ".join(" ".join(self.parts).split())


def _official_event(
    event_name: str, category: str, event_time: datetime, source: str,
    post_release_blackout_minutes: int = 30,
) -> dict:
    return {
        "Country": "United States",
        "Importance": "3",
        "Category": category,
        "Event": event_name,
        "Date": event_time.astimezone(timezone.utc).isoformat(),
        "Actual": None,
        "Forecast": None,
        "Source": source,
        "CalendarMode": "OFFICIAL_SCHEDULE_ONLY",
        "PostReleaseBlackoutMinutes": post_release_blackout_minutes,
    }


def _parse_bls_ics(payload: str) -> list[dict]:
    normalized = payload.replace("\r\n", "\n").replace("\r", "\n")
    unfolded = re.sub(r"\n[ \t]", "", normalized)
    events: list[dict] = []
    for block in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", unfolded, flags=re.S):
        summary_match = re.search(r"(?m)^SUMMARY(?:;[^:]*)?:(.+)$", block)
        start_match = re.search(r"(?m)^DTSTART(?:;TZID=([^:;]+))?(?:;[^:]*)?:(\d{8}T\d{4,6}Z?)$", block)
        if not summary_match or not start_match:
            continue
        summary = summary_match.group(1).replace(r"\,", ",").replace(r"\;", ";").strip()
        lower = summary.lower()
        if "consumer price index" in lower:
            category = "CPI Inflation"
        elif "producer price index" in lower:
            category = "PPI Inflation"
        elif "employment situation" in lower:
            category = "Nonfarm Payrolls"
        elif "employment cost index" in lower:
            category = "Employment Cost Inflation"
        elif "import and export price" in lower:
            category = "Import Price Inflation"
        else:
            continue
        value = start_match.group(2)
        tzid = start_match.group(1) or "America/New_York"
        try:
            if value.endswith("Z"):
                event_time = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            else:
                fmt = "%Y%m%dT%H%M%S" if len(value) == 15 else "%Y%m%dT%H%M"
                event_time = datetime.strptime(value, fmt).replace(tzinfo=ZoneInfo(tzid))
        except (ValueError, KeyError):
            continue
        events.append(_official_event(summary, category, event_time, "BLS"))
    return events


def _parse_bea_schedule(payload: str, year: int) -> list[dict]:
    parser = _TableRows()
    parser.feed(payload)
    events: list[dict] = []
    for row in parser.rows:
        if len(row) < 3:
            continue
        date_text, release_type = row[0], row[1].lower()
        name = " ".join(row[2:])
        if "news" not in release_type:
            continue
        lower = name.lower()
        if "personal income and outlays" in lower:
            category = "PCE Inflation"
        elif "gdp" in lower or "gross domestic product" in lower:
            if "by county" in lower or "by state" in lower:
                continue
            category = "GDP"
        else:
            continue
        match = re.search(
            r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2})\s+(\d{1,2}:\d{2})\s*(AM|PM)",
            date_text, flags=re.I,
        )
        if not match:
            continue
        month = _MONTHS[match.group(1).lower()]
        day = int(match.group(2))
        hour, minute = (int(x) for x in match.group(3).split(":"))
        if match.group(4).upper() == "PM" and hour != 12:
            hour += 12
        if match.group(4).upper() == "AM" and hour == 12:
            hour = 0
        try:
            event_time = datetime(year, month, day, hour, minute, tzinfo=_EASTERN)
        except ValueError:
            continue
        events.append(_official_event(name, category, event_time, "BEA"))
    return events


def _parse_fomc_calendar(payload: str, years: set[int]) -> list[dict]:
    parser = _PlainText()
    parser.feed(payload)
    plain = parser.text()
    events: list[dict] = []
    month_pattern = "|".join(_MONTHS)
    for year in years:
        header = f"{year} FOMC Meetings"
        start = plain.find(header)
        if start < 0:
            continue
        next_header = re.search(r"\d{4} FOMC Meetings", plain[start + len(header):])
        end = start + len(header) + next_header.start() if next_header else len(plain)
        section = plain[start:end]
        for match in re.finditer(
            rf"({month_pattern})\s+(\d{{1,2}})\s*[-–]\s*(\d{{1,2}})\*?",
            section, flags=re.I,
        ):
            month = _MONTHS[match.group(1).lower()]
            meeting_day = int(match.group(3))
            try:
                event_time = datetime(year, month, meeting_day, 14, 0, tzinfo=_EASTERN)
            except ValueError:
                continue
            events.append(_official_event(
                "FOMC policy statement", "Federal Funds Rate", event_time, "Federal Reserve",
                post_release_blackout_minutes=60,
            ))
    return events


async def _fetch_official_calendar(now: datetime | None = None) -> list[dict]:
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    async with httpx.AsyncClient(timeout=15.0, headers={"User-Agent": "HamirSniper/1.0"}) as client:
        bls_response, bea_current_response, bea_next_response, fed_response = await asyncio.gather(
            client.get(BLS_ICS_URL),
            client.get(BEA_SCHEDULE_URLS[0]),
            client.get(BEA_SCHEDULE_URLS[1]),
            client.get(FED_FOMC_URL),
        )
        for response in (bls_response, bea_current_response, bea_next_response, fed_response):
            response.raise_for_status()
    events = _parse_bls_ics(bls_response.text)
    events.extend(_parse_bea_schedule(bea_current_response.text, instant.year))
    events.extend(_parse_bea_schedule(bea_next_response.text, instant.year + 1))
    events.extend(_parse_fomc_calendar(fed_response.text, {instant.year, instant.year + 1}))
    if not events:
        raise ValueError("Official BLS/BEA/Federal Reserve calendar parsers returned no events")
    start = instant - timedelta(hours=2)
    end = instant + timedelta(minutes=15)
    return [
        event for event in events
        if start <= _event_time(event["Date"]) <= end
    ]


async def fetch_gold_calendar(now: datetime | None = None) -> list[dict]:
    api_key = os.getenv("TRADING_ECONOMICS_API_KEY", "").strip()
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if api_key:
        start = (instant - timedelta(hours=2)).date().isoformat()
        end = (instant + timedelta(hours=2)).date().isoformat()
        try:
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
        except Exception:
            logger.exception("Trading Economics calendar unavailable; using official schedule fallback")
    else:
        logger.info("Trading Economics key missing; using free official BLS/BEA/Federal Reserve schedule fallback")
    return await _fetch_official_calendar(instant)
