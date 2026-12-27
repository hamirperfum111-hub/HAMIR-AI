"""Scheduled Telegram channel publisher for signals and informational gold news."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from telegram import Bot

from hamir_ai.config import settings
from hamir_ai.telegram_bot import _scan_market, _scan_super_risky_market
from hamir_ai.gold_news_publisher import publish_gold_news_once
from hamir_ai.release_policy import engine_release_approved

log = logging.getLogger("hamir_ai.publisher")
STATE_PATH = Path(os.getenv("HAMIR_PUBLISH_STATE", "published_signals.json"))


def signal_key(signal: str) -> str:
    lines = signal.splitlines()
    symbol_side = lines[0].strip() if lines else signal[:80]
    candle = next((line for line in lines if line.startswith("Signal candle:")), "")
    return f"{symbol_side}|{candle}"


def _load_state() -> set[str]:
    try:
        data = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        return set(data if isinstance(data, list) else [])
    except FileNotFoundError:
        return set()


def _save_state(keys: set[str]) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(sorted(keys)[-5000:], ensure_ascii=False), encoding="utf-8")



def _signal_engine(signal: str) -> str:
    lines = signal.splitlines()
    first = lines[0].split("|", 1) if lines else ["", ""]
    symbol = first[0].strip().upper()
    if symbol in {"XAUUSDT", "PAXGUSDT"}:
        return "gold"
    setup = next(
        (line.split(":", 1)[1].strip().upper() for line in lines[1:] if line.startswith("Setup:")),
        "",
    )
    if setup.startswith("M5_") or "SUPER_RISKY" in setup:
        return "super_risky"
    return "crypto"


def _approved_signals(
    signals: list[str], *, crypto: bool, gold: bool, super_risky: bool
) -> list[str]:
    approved = {"crypto": crypto, "gold": gold, "super_risky": super_risky}
    return [signal for signal in signals if approved[_signal_engine(signal)]]


def _log_channel_event(
    *,
    event_type: str,
    status: str,
    signal_key_value: str | None = None,
    symbol: str | None = None,
    side: str | None = None,
    message_id: int | str | None = None,
    error: str | None = None,
    details: dict | None = None,
) -> None:
    base_url = os.getenv("TELEGRAM_PANEL_API_URL", "").strip().rstrip("/")
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not base_url or not secret:
        log.warning("Channel event ledger is not configured; publication event was not persisted")
        return
    payload = {
        "event_id": str(uuid.uuid4()),
        "event_type": event_type,
        "status": status,
        "signal_key": signal_key_value,
        "symbol": symbol,
        "side": side,
        "message_id": str(message_id) if message_id is not None else None,
        "error": (error or "")[:500] or None,
        "details": details or {},
    }
    request = urllib.request.Request(
        base_url + "/internal/channel-event",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Hamir-Internal-Token": secret,
            "User-Agent": "Hamir-Sniper-Publisher",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            if response.status >= 300:
                raise RuntimeError(f"channel event ledger HTTP {response.status}")
    except (urllib.error.URLError, TimeoutError, RuntimeError) as exc:
        log.warning("Could not persist Telegram channel event: %s", str(exc)[:240])


def _signal_event_details(signal: str) -> dict:
    lines = signal.splitlines()
    first = lines[0].split("|", 1) if lines else ["", ""]
    values: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            values[key.strip()] = value.strip()
    try:
        candle = values.get("Signal candle", "")
        from datetime import datetime, timezone
        signal_time = int(datetime.strptime(candle, "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc).timestamp())
        entry = float(values["Entry (order book)"])
        stop = float(values["SL"])
        targets = [float(value.strip()) for value in values["TP1/2/3"].split("/")]
        if len(targets) != 3:
            raise ValueError("expected three targets")
    except (KeyError, TypeError, ValueError):
        return {}
    setup_line = next((line.split(":", 1)[1].strip() for line in lines if line.startswith("Setup:")), "")
    setup_parts = setup_line.split("|")
    setup_type = setup_parts[0].strip()
    timeframe = next(
        (part.split(":", 1)[1].strip().lower() for part in setup_parts[1:] if part.strip().lower().startswith("tf:")),
        "15m",
    )
    return {
        "signal_time": signal_time, "entry": entry, "stop": stop,
        "tp1": targets[0], "tp2": targets[1], "tp3": targets[2],
        "setup_type": setup_type, "timeframe": timeframe,
    }


def _format_signal_message(signal: str) -> str:
    lines = signal.splitlines()
    first = lines[0].split("|", 1) if lines else ["UNKNOWN", "UNKNOWN"]
    symbol = first[0].strip().upper()
    side = first[1].strip().upper() if len(first) > 1 else "UNKNOWN"
    values: dict[str, str] = {}
    for line in lines[1:]:
        if ":" in line:
            key, value = line.split(":", 1)
            values[key.strip()] = value.strip()

    if symbol not in {"XAUUSDT", "PAXGUSDT"}:
        if any(line.startswith("Setup: M5_") for line in lines[1:]):
            return "⚡ HAMIR SNIPER | سوپرریسکی ۵ دقیقه‌ای\n━━━━━━━━━━━━━━━━━━\n" + signal + "\n⚠️ فقط پس از تأیید مستقل موتور و بررسی قیمت اجرایی معتبر است؛ سفارش خودکار انجام نمی‌شود."
        return "🎯 Hamir Sniper | سیگنال ارز دیجیتال\n\n" + signal

    instrument = "انس طلا (XAUUSDT)" if symbol == "XAUUSDT" else "طلای پشتوانه‌دار PAXG (PAXGUSDT)"
    direction = "خرید (LONG)" if side == "LONG" else "فروش (SHORT)"
    return (
        "🟡 HAMIR SNIPER | سیگنال تخصصی طلا\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🥇 نماد: {instrument}\n"
        f"📍 جهت: {direction}\n"
        f"⏱ ستاپ و تایم‌فریم: {values.get('Setup', 'نامشخص')}\n"
        f"🌍 سشن بازار (تهران): {values.get('Gold session (Tehran)', 'نامشخص')}\n"
        f"🧭 ارزیابی خبر: {values.get('Gold macro', 'تقویم خبری تأییدشده در دسترس نیست')}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🎯 ورود معتبر در لحظه صدور: {values.get('Entry (order book)', 'نامشخص')}\n"
        f"🛑 حد ضرر: {values.get('SL', 'نامشخص')}\n"
        f"🏁 تارگت‌ها: {values.get('TP1/2/3', 'نامشخص')}\n"
        "━━━━━━━━━━━━━━━━━━\n"
        f"🕒 زمان کندل سیگنال: {values.get('Signal candle', 'نامشخص')}\n"
        "⚠️ ورود فقط تا زمانی معتبر است که قیمت اجرایی، اسپرد و ساختار بازار تغییر نکرده باشند.\n"
        "این پیام توصیه مالی یا تضمین اجرای سفارش نیست."
    )


async def publish_once() -> int:
    news_enabled = os.getenv("TELEGRAM_NEWS_ENABLED", "false").strip().lower() == "true"
    crypto_approved = engine_release_approved("crypto")
    gold_approved = engine_release_approved("gold")
    # Reserved independent release gate; the super-risky evaluator is not yet
    # connected to _scan_market and therefore cannot publish any signal.
    super_risky_approved = engine_release_approved("super_risky")
    # Super-Risky has its own future gate, but is not part of the scan output yet.
    signals_enabled = settings.telegram_publish_enabled and (crypto_approved or gold_approved or super_risky_approved)
    if not news_enabled and not signals_enabled:
        log.info("News disabled and signal publishing is locked")
        return 0
    if not settings.telegram_bot_token or not settings.telegram_channel_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID are required")

    published = 0
    async with Bot(settings.telegram_bot_token) as bot:
        if news_enabled:
            try:
                await publish_gold_news_once(bot, settings.telegram_channel_id)
            except Exception:
                log.exception("Gold macro news publishing failed")
        if not signals_enabled:
            log.info("All signal engines remain locked; informational news may still be sent")
            return 0

        signals: list[str] = []
        # Keep each release gate independent: an unapproved gold candidate
        # must not hide an approved crypto candidate (or the reverse).
        if crypto_approved:
            crypto_signals, _ = await _scan_market(smart=True, engine="crypto")
            signals.extend(crypto_signals)
        if gold_approved:
            gold_signals, _ = await _scan_market(smart=True, engine="gold")
            signals.extend(gold_signals)
        if super_risky_approved:
            risky_signals, _ = await _scan_super_risky_market()
            signals.extend(risky_signals)
        approved_signals = _approved_signals(
            signals,
            crypto=crypto_approved,
            gold=gold_approved,
            super_risky=super_risky_approved,
        )
        seen = _load_state()
        for signal in approved_signals:
            key = signal_key(signal)
            if key in seen:
                continue
            first = signal.splitlines()[0].split("|", 1) if signal.splitlines() else ["", ""]
            symbol = first[0].strip().upper() if first else None
            side = first[1].strip().upper() if len(first) > 1 else None
            try:
                message = await bot.send_message(
                    chat_id=settings.telegram_channel_id,
                    text=_format_signal_message(signal),
                    disable_web_page_preview=True,
                )
            except Exception as exc:
                await asyncio.to_thread(
                    _log_channel_event,
                    event_type="signal",
                    status="failed",
                    signal_key_value=key,
                    symbol=symbol,
                    side=side,
                    error=str(exc),
                )
                raise
            await asyncio.to_thread(
                _log_channel_event,
                event_type="signal",
                status="sent",
                signal_key_value=key,
                symbol=symbol,
                side=side,
                message_id=getattr(message, "message_id", None),
                details=_signal_event_details(signal),
            )
            seen.add(key)
            published += 1
        _save_state(seen)

    log.info("Published %s approved signals; %s candidates scanned", published, len(signals))
    return published


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    asyncio.run(publish_once())


if __name__ == "__main__":
    main()
