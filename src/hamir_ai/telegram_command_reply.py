"""Reply to an authenticated Telegram admin command from a GitHub Actions run."""
from __future__ import annotations

import asyncio
import json
import os

import httpx

from hamir_ai.paper_ledger import PaperLedger
from hamir_ai.telegram_bot import _paper_report_text, _scan_market


async def _send(chat_id: str, text: str) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    async with httpx.AsyncClient(timeout=20.0) as client:
        response = await client.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": text[:4000],
                "disable_web_page_preview": True,
            },
        )
        response.raise_for_status()
        result = response.json()
        if not result.get("ok"):
            raise RuntimeError(f"Telegram sendMessage failed: {result.get('description', 'unknown error')}")


async def main() -> None:
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    command = os.environ.get("TELEGRAM_COMMAND", "").strip().lower()
    if not chat_id or command not in {"scan", "gold_scan", "report"}:
        raise ValueError("TELEGRAM_CHAT_ID and a supported TELEGRAM_COMMAND are required")

    if command in {"scan", "gold_scan"}:
        try:
            raw_symbols = os.environ.get("TELEGRAM_SELECTED_SYMBOLS", "[]")
            try:
                selected_symbols = json.loads(raw_symbols)
            except json.JSONDecodeError as exc:
                raise ValueError("TELEGRAM_SELECTED_SYMBOLS must be a JSON array") from exc
            if not isinstance(selected_symbols, list):
                raise ValueError("TELEGRAM_SELECTED_SYMBOLS must be a JSON array")
            smart_scan = os.environ.get("TELEGRAM_SCAN_MODE", "manual").strip().lower() == "smart"
            _, message = await _scan_market(
                selected_symbols or None, smart=smart_scan,
                engine="gold" if command == "gold_scan" else "crypto" if smart_scan else None,
            )
        except Exception:
            message = ("اسکن اختصاصی طلا ناموفق بود؛ داده بازار یا تقویم خبری در دسترس نبود. هیچ سفارشی ارسال نشده است."
                       if command == "gold_scan" else
                       "اسکن ناموفق بود؛ اتصال یا داده‌های بازار در این اجرا در دسترس نبود. هیچ سفارشی ارسال نشده است.")
    else:
        db_path = os.environ.get("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3")
        try:
            message = _paper_report_text(PaperLedger(db_path).report())
        except Exception:
            message = "تهیه گزارش معاملات آزمایشی در این اجرا ناموفق بود. هیچ سفارشی ارسال نشده است."

    await _send(chat_id, message)


if __name__ == "__main__":
    asyncio.run(main())
