"""Official gold-relevant news and macro-calendar notifications for Telegram.

Free official RSS sources are the baseline. An authenticated Trading Economics
calendar is an optional add-on for scheduled reminders and actual/consensus data.
All notifications are informational, deduplicated and converted to Tehran time.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx
from telegram import Bot

from hamir_ai.gold_context import TEHRAN

log = logging.getLogger("hamir_ai.gold_news_publisher")
MAX_RSS_NOTIFICATIONS_PER_RUN = 4
STATE_PATH = Path(os.getenv("HAMIR_NEWS_STATE", "published_gold_news.json"))
BASE_URL = "https://api.tradingeconomics.com/calendar/country/All"
OFFICIAL_FEEDS = (
    ("Federal Reserve — Monetary Policy", "https://www.federalreserve.gov/feeds/press_monetary.xml",
     ("fomc", "monetary policy", "interest rate", "federal funds", "inflation", "powell", "economic projections")),
    ("Bureau of Labor Statistics", "https://www.bls.gov/feed/bls_latest.rss",
     ("consumer price", "cpi", "employment situation", "payroll", "unemployment", "producer price", "ppi", "wages")),
    ("Bureau of Economic Analysis", "https://apps.bea.gov/rss/rss.xml",
     ("gross domestic product", "gdp", "personal income and outlays", "pce", "personal consumption expenditures")),
)


def _load_state() -> set[str]:
    try:
        raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return set(raw) if isinstance(raw, list) else set()
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def _save_state(keys: set[str]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(sorted(keys)[-5000:], ensure_ascii=False), encoding="utf-8")


def _parse_utc(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            parsed = datetime.strptime(value, "%m/%d/%Y %I:%M:%S %p").replace(tzinfo=timezone.utc)
        except ValueError:
            parsed = datetime.strptime(value, "%m/%d/%Y %I:%M %p").replace(tzinfo=timezone.utc)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _gold_relevant(event: dict) -> bool:
    country = str(event.get("Country", "")).strip().lower()
    name = " ".join(str(event.get(k, "")) for k in ("Category", "Event")).lower()
    countries = {
        "united states", "united kingdom", "euro area", "china", "japan",
        "switzerland", "canada", "australia",
    }
    terms = (
        "interest rate", "fed", "fomc", "powell", "consumer price", "cpi", "inflation",
        "pce", "non farm", "nonfarm", "unemployment", "payroll", "wage",
        "retail sales", "gross domestic product", "gdp", "ism", "pmi",
        "treasury", "central bank", "monetary policy",
    )
    return country in countries and any(term in name for term in terms)


def _format_event(event: dict, phase: str, event_time: datetime) -> str:
    local = event_time.astimezone(TEHRAN).strftime("%Y-%m-%d %H:%M")
    name = str(event.get("Event") or event.get("Category") or "رویداد اقتصادی")
    country = str(event.get("Country") or "نامشخص")
    source = str(event.get("Source") or "Trading Economics calendar")
    source_url = str(event.get("SourceURL") or "")
    importance = "زیاد" if str(event.get("Importance")) == "3" else "متوسط"
    lines = [
        "🟡 رویداد مهم اقتصادی | رصد طلا", "",
        f"📌 رویداد: {name}", f"🌍 کشور: {country}",
        f"🕒 زمان ایران: {local}", f"⚠️ اهمیت تقویم: {importance}",
    ]
    if phase == "UPCOMING":
        lines.extend(["", "⏳ رویداد پیش‌رو است؛ این پیام سیگنال خرید یا فروش نیست."])
    else:
        lines.extend([
            "", "📊 نتیجه انتشار:",
            f"واقعی: {event.get('Actual') or 'منتشر نشده/در دسترس نیست'}",
            f"پیش‌بینی: {event.get('Forecast') or 'در دسترس نیست'}",
            f"قبلی: {event.get('Previous') or 'در دسترس نیست'}", "",
            "جهت اثر بر طلا از این اعداد به‌تنهایی نتیجه‌گیری نمی‌شود؛ واکنش دلار، بازده اوراق و قیمت طلا باید بررسی شود.",
        ])
    lines.extend(["", f"منبع داده: {source}"])
    if source_url.startswith("https://"):
        lines.append(f"منبع رسمی: {source_url}")
    lines.append("ℹ️ اطلاع‌رسانی اقتصادی Hamir Sniper | زمان‌ها به وقت ایران")
    return "\n".join(lines)


def _rss_items(xml_text: str, source: str, keywords: tuple[str, ...], now: datetime) -> list[dict]:
    root = ET.fromstring(xml_text)
    found: list[dict] = []
    cutoff = now - timedelta(hours=6)
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        guid = (item.findtext("guid") or link or title).strip()
        pub_date = (item.findtext("pubDate") or "").strip()
        description = (item.findtext("description") or "").strip()
        if not title or not any(word in title.lower() for word in keywords):
            continue
        try:
            published = parsedate_to_datetime(pub_date)
            if published.tzinfo is None:
                published = published.replace(tzinfo=timezone.utc)
            published = published.astimezone(timezone.utc)
        except (TypeError, ValueError, OverflowError):
            continue
        if not cutoff <= published <= now + timedelta(minutes=5):
            continue
        found.append({
            "id": guid, "title": title, "link": link, "description": description,
            "source": source, "published": published,
        })
    return found


def _limit_rss_notifications(items: list[dict], limit: int = MAX_RSS_NOTIFICATIONS_PER_RUN) -> list[dict]:
    """Keep only the newest bounded set so first enablement cannot flood the channel."""
    if limit < 1:
        return []
    return sorted(items, key=lambda item: item["published"], reverse=True)[:limit]


def _format_rss_news(item: dict) -> str:
    local = item["published"].astimezone(TEHRAN).strftime("%Y-%m-%d %H:%M")
    summary = " ".join(str(item.get("description", "")).split())
    if len(summary) > 500:
        summary = summary[:497] + "..."
    lines = [
        "🚨 خبر اقتصادی رسمی | رصد طلا", "",
        f"📰 عنوان: {item['title']}",
        f"🕒 زمان انتشار (تهران): {local}",
        f"🏛 منبع: {item['source']}",
    ]
    if summary:
        lines.extend(["", f"خلاصه منبع: {summary}"])
    if str(item.get("link", "")).startswith("https://"):
        lines.extend(["", f"🔗 متن کامل: {item['link']}"])
    lines.extend(["", "این خبر به‌تنهایی سیگنال LONG/SHORT نیست؛ واکنش قیمت و بازارهای مرتبط باید جداگانه بررسی شوند."])
    return "\n".join(lines)


async def _fetch_official_news(client: httpx.AsyncClient, now: datetime) -> list[dict]:
    async def fetch_one(source: str, url: str, keywords: tuple[str, ...]) -> list[dict]:
        response = await client.get(url, headers={"User-Agent": "HamirSniper/1.0"})
        response.raise_for_status()
        return _rss_items(response.text, source, keywords, now)
    results = await asyncio.gather(
        *(fetch_one(source, url, keywords) for source, url, keywords in OFFICIAL_FEEDS),
        return_exceptions=True,
    )
    items: list[dict] = []
    for result in results:
        if isinstance(result, Exception):
            log.warning("Official macro RSS source unavailable: %s", result)
        else:
            items.extend(result)
    return items


async def _fetch_calendar(client: httpx.AsyncClient, now: datetime) -> list[dict]:
    api_key = os.getenv("TRADING_ECONOMICS_API_KEY", "").strip()
    if not api_key:
        return []
    start = (now - timedelta(minutes=25)).date().isoformat()
    end = (now + timedelta(days=1)).date().isoformat()
    response = await client.get(
        f"{BASE_URL}/{start}/{end}",
        params={"c": api_key, "importance": 3, "f": "json"},
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("Unexpected Trading Economics calendar response")
    return payload


async def publish_gold_news_once(bot: Bot, channel_id: str) -> int:
    if os.getenv("TELEGRAM_NEWS_ENABLED", "false").strip().lower() != "true":
        return 0
    now = datetime.now(timezone.utc)
    seen = _load_state()
    sent = 0
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as client:
        rss_items = await _fetch_official_news(client, now)
        calendar_items: list[dict] = []
        try:
            calendar_items = await _fetch_calendar(client, now)
        except Exception:
            log.exception("Trading Economics calendar unavailable; official RSS news remains usable")

    for item in sorted(_limit_rss_notifications(rss_items), key=lambda x: x["published"]):
        key = f"RSS|{item['source']}|{item['id']}"
        if key in seen:
            continue
        await bot.send_message(chat_id=channel_id, text=_format_rss_news(item), disable_web_page_preview=True)
        seen.add(key)
        sent += 1

    pending: list[tuple[str, dict, str, datetime]] = []
    for event in calendar_items:
        if not isinstance(event, dict) or not _gold_relevant(event):
            continue
        try:
            event_time = _parse_utc(str(event["Date"]))
        except (KeyError, TypeError, ValueError):
            continue
        delta = (event_time - now).total_seconds()
        event_id = str(event.get("CalendarId") or f"{event.get('Event')}|{event.get('Date')}")
        phase = "UPCOMING" if 0 <= delta <= 3600 else (
            "RELEASED" if -1200 <= delta < 0 and str(event.get("Actual") or "").strip() else ""
        )
        key = f"CAL|{event_id}|{phase}"
        if phase and key not in seen:
            pending.append((key, event, phase, event_time))

    for key, event, phase, event_time in sorted(pending, key=lambda row: row[3]):
        await bot.send_message(
            chat_id=channel_id, text=_format_event(event, phase, event_time),
            disable_web_page_preview=True,
        )
        seen.add(key)
        sent += 1

    _save_state(seen)
    log.info("Published %s official gold-relevant news/calendar notifications", sent)
    return sent



async def _main_async() -> None:
    from telegram import Bot

    from hamir_ai.config import settings

    if os.getenv("TELEGRAM_NEWS_ENABLED", "false").strip().lower() != "true":
        log.info("Gold news publishing is disabled")
        return
    if not settings.telegram_bot_token or not settings.telegram_channel_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID are required for news publishing")
    async with Bot(settings.telegram_bot_token) as bot:
        await publish_gold_news_once(bot, settings.telegram_channel_id)


def main() -> None:
    import asyncio

    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    asyncio.run(_main_async())


if __name__ == "__main__":
    main()
