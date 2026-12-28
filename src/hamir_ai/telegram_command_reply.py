"""Reply to an authenticated Telegram admin command from a GitHub Actions run."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time

import httpx

from hamir_ai.paper_ledger import PaperLedger
from hamir_ai.telegram_bot import _paper_report_text, _scan_market, _scan_super_risky_market
from hamir_ai.release_policy import engine_release_approved

log = logging.getLogger("hamir_ai.telegram_command_reply")


async def _send(chat_id: str, text: str, *, signals: list[str] | None = None) -> None:
    request_id = os.environ.get("TELEGRAM_PANEL_REQUEST_ID", "").strip()
    if request_id:
        worker_url = os.environ.get("TELEGRAM_PANEL_API_URL", "").rstrip("/")
        internal_token = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
        if not worker_url or not internal_token:
            raise RuntimeError("Panel result callback configuration is missing")
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                f"{worker_url}/internal/scan-result",
                headers={"X-Hamir-Internal-Token": internal_token},
                json={"request_id": request_id, "status": "failed" if text.startswith("❌") else "completed", "summary": text,
                      "signals": signals or []},
            )
            response.raise_for_status()
            result = response.json()
            if not result.get("ok") or not result.get("updated"):
                raise RuntimeError("Panel scan result was not stored")
        log.info("Panel scan result stored: request_id=%s chars=%s", request_id, len(text))
        return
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
        message_id = result.get("result", {}).get("message_id")
        log.info("Telegram final reply delivered: chat_id=%s message_id=%s chars=%s",
                 chat_id, message_id, len(text))


async def main() -> None:
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    command = os.environ.get("TELEGRAM_COMMAND", "").strip().lower()
    request_id = os.environ.get("TELEGRAM_PANEL_REQUEST_ID", "").strip()
    if (not chat_id and not request_id) or command not in {"scan", "gold_scan", "super_risky_scan", "discover", "report"}:
        raise ValueError("A Telegram chat ID or panel request ID and a supported command are required")

    if command in {"scan", "gold_scan", "super_risky_scan", "discover"}:
        started = time.perf_counter()
        try:
            raw_symbols = os.environ.get("TELEGRAM_SELECTED_SYMBOLS", "[]")
            try:
                selected_symbols = json.loads(raw_symbols)
            except json.JSONDecodeError as exc:
                raise ValueError("TELEGRAM_SELECTED_SYMBOLS must be a JSON array") from exc
            if not isinstance(selected_symbols, list):
                raise ValueError("TELEGRAM_SELECTED_SYMBOLS must be a JSON array")
            smart_scan = os.environ.get("TELEGRAM_SCAN_MODE", "manual").strip().lower() == "smart"
            if command == "super_risky_scan":
                signals, summary = await _scan_super_risky_market(selected_symbols or None)
                if not engine_release_approved("super_risky"):
                    signals = [
                        "🧪 PAPER ONLY — موتور سوپرریسکی هنوز مجوز انتشار زنده ندارد.\n"
                        "این نامزد صرفاً برای بررسی و ثبت نتیجه آزمایشی است؛ معامله نکنید.\n\n"
                        + signal
                        for signal in signals
                    ]
            else:
                signals, summary = await _scan_market(
                    selected_symbols or None, smart=smart_scan,
                    engine="gold" if command == "gold_scan" else "crypto" if smart_scan else None,
                    discovery_only=command == "discover",
                    include_unapproved=command != "discover",
                )
            elapsed = time.perf_counter() - started
            mode_label = "هوشمند" if smart_scan else "انتخاب نماد"
            engine_label = "طلا" if command == "gold_scan" else "سوپرریسکی ۵ دقیقه‌ای" if command == "super_risky_scan" else "کشف بازار" if command == "discover" else "کریپتو"
            paper_only_count = sum(
                signal.startswith("🧪 PAPER ONLY") for signal in signals
            )
            publishable_count = len(signals) - paper_only_count
            message = (
                f"📡 نتیجه نهایی اسکن Hamir Sniper | {engine_label}\n"
                f"حالت: {mode_label} | زمان تحلیل و صدور: {elapsed:.1f} ثانیه\n"
                f"قابل انتشار: {publishable_count} | نامزد آزمایشی: {paper_only_count}\n\n{summary}"
            )
            log.info("Scan completed: command=%s mode=%s signals=%s elapsed=%.1fs summary=%s",
                     command, mode_label, len(signals), elapsed, summary[:1200])
        except Exception:
            log.exception("Telegram requested market scan failed: command=%s", command)
            message = ("❌ نتیجه نهایی: اسکن اختصاصی طلا ناموفق بود؛ دریافت داده بازار یا تقویم خبری با خطا روبه‌رو شد. هیچ سفارش واقعی ارسال نشده است."
                       if command == "gold_scan" else
                       "❌ نتیجه نهایی: اسکن ناموفق بود؛ اتصال یا داده‌های بازار در این اجرا با خطا روبه‌رو شد. هیچ سفارش واقعی ارسال نشده است.")
    else:
        db_path = os.environ.get("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3")
        try:
            message = _paper_report_text(PaperLedger(db_path).report())
        except Exception:
            log.exception("Telegram paper report generation failed")
            message = "❌ تهیه گزارش معاملات آزمایشی ناموفق بود. هیچ سفارش واقعی ارسال نشده است."

    await _send(chat_id, message, signals=signals if command in {"scan", "gold_scan", "super_risky_scan", "discover"} and "signals" in locals() else [])


if __name__ == "__main__":
    asyncio.run(main())
