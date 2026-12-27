"""Publish outcome replies for previously published Telegram channel signals."""
from __future__ import annotations

import logging
import os

import httpx

log = logging.getLogger("hamir_ai.channel_outcomes")


def _format_outcome(row: dict) -> str:
    status = str(row.get("status") or "").upper()
    stage = max(1, min(3, int(row.get("target_stage") or 1))) if status == "TP" else 0
    label = (f"🎯 تارگت {stage} ثبت شد" if status == "TP" else "🛑 حد ضرر فعال شد" if status == "SL" else "نتیجه معامله")
    pnl = row.get("net_return_pct")
    pnl_text = "نامشخص" if pnl is None else f"{float(pnl):+.3f}%"
    exit_price = row.get("exit_price")
    exit_text = "نامشخص" if exit_price is None else f"{float(exit_price):.10g}"
    signal_id = str(row.get("signal_id") or row.get("signal_key") or "—")
    return (
        "🏁 HAMIR SNIPER | نتیجه سیگنال منتشرشده\n"
        f"{row.get('symbol', '—')} · {row.get('side', '—')}\n"
        f"نتیجه: {label}\n"
        f"قیمت خروج: {exit_text}\n"
        f"بازده خالص پس از هزینه‌ها: {pnl_text}\n"
        f"شناسه سیگنال: {signal_id}\n"
        "این نتیجه از دفتر معاملات آزمایشی و قیمت‌های ثبت‌شده استخراج شده است."
    )


async def publish_channel_outcomes_once() -> int:
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    channel = os.getenv("TELEGRAM_CHANNEL_ID", "").strip()
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    worker = os.getenv(
        "TELEGRAM_PANEL_API_URL",
        "https://hamir-sniper-telegram-webhook.hamirperfum111.workers.dev",
    ).rstrip("/")
    if not token or not channel or not secret:
        log.info("Channel outcome publishing skipped: Telegram or Worker credentials are not configured")
        return 0

    headers = {"X-Hamir-Internal-Token": secret}
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.get(f"{worker}/internal/channel-outcomes", headers=headers)
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok") or not isinstance(payload.get("outcomes"), list):
            raise RuntimeError("Worker returned an invalid channel outcome snapshot")
        published = 0
        for row in payload["outcomes"]:
            event_id = str(row.get("event_id") or "")
            original_message_id = row.get("message_id")
            if not event_id or not str(original_message_id or "").isdigit():
                log.warning("Skipping channel outcome with missing event/message identity")
                continue
            sent = await client.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={
                    "chat_id": channel,
                    "text": _format_outcome(row),
                    "disable_web_page_preview": True,
                    "reply_parameters": {
                        "message_id": int(original_message_id),
                        "allow_sending_without_reply": True,
                    },
                },
            )
            sent.raise_for_status()
            sent_data = sent.json()
            if not sent_data.get("ok"):
                raise RuntimeError(f"Telegram outcome send failed: {sent_data.get('description', 'unknown')}")
            result_message_id = sent_data.get("result", {}).get("message_id")
            receipt = await client.post(
                f"{worker}/internal/channel-outcome",
                headers=headers,
                json={"event_id": event_id, "message_id": result_message_id},
            )
            receipt.raise_for_status()
            receipt_data = receipt.json()
            if not receipt_data.get("ok") or not receipt_data.get("updated"):
                raise RuntimeError(f"Channel outcome receipt was not stored for event {event_id}")
            published += 1
        log.info("Published %s channel outcome replies", published)
        return published


if __name__ == "__main__":
    import asyncio
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    asyncio.run(publish_channel_outcomes_once())
