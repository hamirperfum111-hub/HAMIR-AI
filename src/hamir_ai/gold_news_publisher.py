"""Gold macro-calendar notifications for the Telegram channel.

Trading Economics is an optional authenticated data provider. No calendar data
is fabricated: when credentials/feed data are unavailable, this module sends
nothing and logs the reason. Notifications are informational, never trade calls.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import httpx
from telegram import Bot

from hamir_ai.gold_context import TEHRAN

log = logging.getLogger("hamir_ai.gold_news_publisher")
STATE_PATH = Path(os.getenv("HAMIR_NEWS_STATE", "published_gold_news.json"))
BASE_URL = "https://api.tradingeconomics.com/calendar/country"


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
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        # Trading Economics calendar API documents event timestamps in UTC.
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
        "interest rate", "fed", "fomc", "powell", "consumer price", "inflation",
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
        "🟡 رویداد مهم اقتصادی | رصد طلا",
        "",
        f"📌 رویداد: {name}",
        f"🌍 کشور: {country}",
        f"🕒 زمان ایران: {local}",
        f"⚠️ اهمیت تقویم: {importance}",
    ]
    if phase == "UPCOMING":
        lines.extend(["", "⏳ رویداد پیش‌رو است؛ این پیام سیگنال خرید یا فروش نیست."])
    else:
        actual = str(event.get("Actual") or "منتشر نشده/در دسترس نیست")
        forecast = str(event.get("Forecast") or "در دسترس نیست")
        previous = str(event.get("Previous") or "در دسترس نیست")
        lines.extend([
            "", "📊 نتیجه انتشار:",
            f"واقعی: {actual}",
            f"پیش‌بینی: {forecast}",
            f"قبلی: {previous}",
            "",
            "اثر جهت‌دار بر طلا هنوز از این اعداد به‌تنهایی نتیجه‌گیری نمی‌شود؛ واکنش دلار، بازده اوراق و قیمت طلا باید بررسی شود.",
        ])
    lines.extend(["", f"منبع داده: {source}"])
    if source_url.startswith("https://"):
        lines.append(f"منبع رسمی: {source_url}")
    lines.append("ℹ️ اطلاع‌رسانی اقتصادی Hamir Sniper | زمان‌ها به وقت ایران")
    return "\n".join(lines)


async def publish_gold_news_once(bot: Bot, channel_id: str) -> int:
    if os.getenv("TELEGRAM_NEWS_ENABLED", "false").strip().lower() != "true":
        return 0
    api_key = os.getenv("TRADING_ECONOMICS_API_KEY", "").strip()
    if not api_key:
        log.warning("Gold news disabled: TRADING_ECONOMICS_API_KEY is not configured")
        return 0

    now = datetime.now(timezone.utc)
    start = (now - timedelta(minutes=25)).date().isoformat()
    end = (now + timedelta(days=1)).date().isoformat()
    url = f"{BASE_URL}/united%20states/{start}/{end}"
    params = {"c": api_key, "importance": 3, "f": "json"}
    # Fetch US high-impact calendar and retain other relevant countries only
    # when returned by the provider's all-country endpoint in a future adapter.
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.get(url, params=params)
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("Unexpected Trading Economics calendar response")

    seen = _load_state()
    pending: list[tuple[str, dict, str, datetime]] = []
    for event in payload:
        if not isinstance(event, dict) or not _gold_relevant(event):
            continue
        try:
            event_time = _parse_utc(str(event["Date"]))
        except (KeyError, TypeError, ValueError):
            continue
        delta = (event_time - now).total_seconds()
        event_id = str(event.get("CalendarId") or f"{event.get('Event')}|{event.get('Date')}")
        if 0 <= delta <= 60 * 60:
            phase = "UPCOMING"
        elif -20 * 60 <= delta < 0 and str(event.get("Actual") or "").strip():
            phase = "RELEASED"
        else:
            continue
        key = f"{event_id}|{phase}"
        if key not in seen:
            pending.append((key, event, phase, event_time))

    sent = 0
    for key, event, phase, event_time in sorted(pending, key=lambda row: row[3]):
        await bot.send_message(
            chat_id=channel_id,
            text=_format_event(event, phase, event_time),
            disable_web_page_preview=True,
        )
        seen.add(key)
        sent += 1
    _save_state(seen)
    log.info("Published %s gold macro event notifications", sent)
    return sent
