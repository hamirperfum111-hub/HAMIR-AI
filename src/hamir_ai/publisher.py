"""Scheduled Telegram channel publisher for GitHub Actions (no always-on server)."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from pathlib import Path

from telegram import Bot

from hamir_ai.config import settings
from hamir_ai.telegram_bot import _scan_market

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


async def publish_once() -> int:
    # Research backtest is currently negative out of sample. Keep the channel hard-locked
    # until a human explicitly enables this separate approval gate after paper validation.
    approved = os.getenv("TELEGRAM_STRATEGY_APPROVED", "false").strip().lower() == "true"
    if not approved:
        log.warning("Strategy is not approved for live channel publication; no messages sent")
        return 0
    if not settings.telegram_publish_enabled:
        log.info("Publishing disabled; scan will not post to the channel")
        return 0
    if not settings.telegram_bot_token or not settings.telegram_channel_id:
        raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHANNEL_ID are required")
    signals, _ = await _scan_market()
    seen = _load_state()
    new_signals = [(signal_key(item), item) for item in signals]
    published = 0
    async with Bot(settings.telegram_bot_token) as bot:
        for key, signal in new_signals:
            if key in seen:
                continue
            await bot.send_message(
                chat_id=settings.telegram_channel_id,
                text="🎯 Hamir Sniper | سیگنال جدید\n\n" + signal,
                disable_web_page_preview=True,
            )
            seen.add(key)
            published += 1
    _save_state(seen)
    log.info("Published %s new signals; %s candidates scanned", published, len(signals))
    return published


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    asyncio.run(publish_once())


if __name__ == "__main__":
    main()
