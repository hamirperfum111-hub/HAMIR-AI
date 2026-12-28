"""Scheduled forward paper-monitor cycle; never publishes or submits orders."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import httpx

from hamir_ai.paper_ledger import PaperLedger
from hamir_ai.config import settings
from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.scanner import best_executable_quotes, orderbook_is_fresh
from hamir_ai.trade_advisory import build_trade_advice
from hamir_ai.panel_sync import restore_panel, sync_panel
from hamir_ai.channel_outcomes import publish_channel_outcomes_once
from hamir_ai.telegram_bot import _scan_market, _scan_super_risky_market

log = logging.getLogger("hamir_ai.paper_monitor")


async def refresh_all_open_paper_trades(ledger: PaperLedger) -> int:
    """Refresh every open paper trade, including symbols outside the current scan universe."""
    open_trades = ledger.open_trades(limit=1000)
    if not open_trades:
        return 0
    now = int(datetime.now(timezone.utc).timestamp())
    async with httpx.AsyncClient(timeout=10.0) as http:
        exchange = TheTrueTradeClient(
            base_url=settings.t3_api_base_url,
            api_key=settings.t3_api_key,
            api_secret=settings.t3_api_secret,
            http_client=http,
            timeout=8.0,
            request_interval=0.08,
        )
        groups: dict[tuple[str, str], list[dict]] = {}
        for trade in open_trades:
            timeframe = str(trade.get("timeframe") or "15m").lower()
            if timeframe not in {"15m", "30m"}:
                continue
            groups.setdefault((str(trade["symbol"]).upper(), timeframe), []).append(trade)
        updated = 0
        for (symbol, timeframe), trades in groups.items():
            resolution = "30" if timeframe == "30m" else "15"
            interval = 1800 if resolution == "30" else 900
            last_processed = min(int(row.get("last_processed_time") or 0) for row in trades)
            start = max(now - interval * 100, last_processed - interval)
            try:
                raw = await exchange.get_candles(symbol, resolution, start, now, 100)
                closed = exchange.closed_candles(raw, resolution, now)
                exchange.validate_candle_series(closed, resolution, minimum=1)
                updated += ledger.process_candles(symbol, closed, timeframe=timeframe)
            except Exception:
                log.exception("Could not independently refresh open paper trades for %s %s", symbol, timeframe)
        log.info("Independently refreshed %s open paper trades across %s symbol/timeframe groups", updated, len(groups))
        return updated


async def publish_open_trade_advice_once() -> int:
    """Refresh active channel trades and reply only when the market state changes materially."""
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    channel = os.getenv("TELEGRAM_CHANNEL_ID", settings.telegram_channel_id or "").strip()
    secret = os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip()
    worker = os.getenv(
        "TELEGRAM_PANEL_API_URL",
        "https://hamir-sniper-telegram-webhook.hamirperfum111.workers.dev",
    ).rstrip("/")
    if not token or not channel or not secret:
        log.info("Live trade advice skipped: Telegram or Worker credentials are not configured")
        return 0

    headers = {"X-Hamir-Internal-Token": secret}
    async with httpx.AsyncClient(timeout=20.0) as http:
        response = await http.get(f"{worker}/internal/channel-open-signals", headers=headers)
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok") or not isinstance(payload.get("signals"), list):
            raise RuntimeError("Worker returned an invalid open-signal snapshot")
        open_signals = payload["signals"]
        if not open_signals:
            return 0

        exchange = TheTrueTradeClient(
            base_url=settings.t3_api_base_url,
            api_key=settings.t3_api_key,
            api_secret=settings.t3_api_secret,
            http_client=http,
            timeout=8.0,
            request_interval=0.08,
        )
        sent_count = 0
        now = int(datetime.now(timezone.utc).timestamp())
        for row in open_signals:
            event_id = str(row.get("event_id") or "")
            message_id = row.get("message_id")
            symbol = str(row.get("symbol") or "").upper()
            side = str(row.get("side") or "").upper()
            if not event_id or not str(message_id or "").isdigit() or not symbol or side not in {"LONG", "SHORT"}:
                continue
            try:
                details = json.loads(row.get("details_json") or "{}")
                timeframe = str(details.get("timeframe") or "15m").lower()
                resolution = "30" if timeframe == "30m" else "15"
                interval = 1800 if resolution == "30" else 900
                raw = await exchange.get_candles(symbol, resolution, now - interval * 40, now, 40)
                candles = exchange.closed_candles(raw, resolution, now)
                exchange.validate_candle_series(candles, resolution, minimum=7)
                book = await exchange.get_orderbook(symbol)
                if not orderbook_is_fresh(book, now=now, max_age_seconds=20):
                    continue
                bid, ask = best_executable_quotes(book)
                if bid is None or ask is None:
                    continue
                current_price = bid if side == "LONG" else ask
                trade = {
                    "symbol": symbol, "side": side,
                    "entry": row.get("entry"), "stop": row.get("stop"),
                    "tp1": row.get("tp1"), "tp2": row.get("tp2"), "tp3": row.get("tp3"),
                    "target_stage": row.get("target_stage", 0),
                }
                advice = build_trade_advice(trade, current_price, candles)
                if advice is None:
                    continue
                previous_fingerprint = str(details.get("advice_fingerprint") or "")
                previous_at = int(details.get("advice_sent_at") or 0) // 1000
                if advice.fingerprint == previous_fingerprint:
                    continue
                if previous_at and now - previous_at < 20 * 60 and advice.severity != "critical":
                    continue
                sent = await http.post(
                    f"https://api.telegram.org/bot{token}/sendMessage",
                    json={
                        "chat_id": channel,
                        "text": advice.text,
                        "disable_web_page_preview": True,
                        "reply_parameters": {
                            "message_id": int(message_id),
                            "allow_sending_without_reply": True,
                        },
                    },
                )
                sent.raise_for_status()
                result = sent.json()
                if not result.get("ok"):
                    raise RuntimeError(f"Telegram advice send failed: {result.get('description', 'unknown')}")
                advice_message_id = result.get("result", {}).get("message_id")
                receipt = await http.post(
                    f"{worker}/internal/channel-advice",
                    headers=headers,
                    json={
                        "event_id": event_id,
                        "fingerprint": advice.fingerprint,
                        "advice_code": advice.code,
                        "advice_text": advice.text,
                        "message_id": int(advice_message_id),
                    },
                )
                receipt.raise_for_status()
                receipt_data = receipt.json()
                if not receipt_data.get("ok") or not receipt_data.get("updated"):
                    raise RuntimeError(f"Advice receipt was not stored for event {event_id}")
                sent_count += 1
            except Exception:
                log.exception("Open-trade advice failed for %s", symbol)
        log.info("Published %s material live-trade advice replies", sent_count)
        return sent_count


async def run_once() -> dict:
    if os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip():
        restored = await restore_panel()
        log.info("Restored %s durable paper records from Cloudflare D1", restored)
    else:
        log.warning("Cloudflare D1 restore skipped: TELEGRAM_WEBHOOK_SECRET is not configured")
    ledger = PaperLedger(os.getenv("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3"))
    independently_updated = await refresh_all_open_paper_trades(ledger)
    signals, summary = await _scan_market()
    try:
        risky_signals, risky_summary = await _scan_super_risky_market()
    except Exception as exc:
        risky_signals = []
        risky_summary = f"Super-Risky 5m research cycle unavailable: {type(exc).__name__}"
        log.exception("Scheduled Super-Risky 5m research cycle failed")
    synced_records = 0
    published_outcomes = 0
    published_advice = 0
    if os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip():
        try:
            synced_records = await sync_panel()
            published_outcomes = await publish_channel_outcomes_once()
            published_advice = await publish_open_trade_advice_once()
            log.info("Synced %s paper records; published %s outcome replies and %s live advice replies", synced_records, published_outcomes, published_advice)
        except Exception:
            log.exception("Durable panel sync or Telegram channel outcome publishing failed")
    report = ledger.report()
    report["scan"] = {
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_signals": len(signals),
        "independently_refreshed_open_trades": independently_updated,
        "super_risky_paper_candidates": len(risky_signals),
        "summary": summary,
        "super_risky_summary": risky_summary,
        "panel_records_synced": synced_records,
        "channel_outcome_messages_published": published_outcomes,
        "channel_advice_messages_published": published_advice,
    }
    log.info("Forward paper scan summary:\n%s", summary)
    log.info("Forward paper ledger:\n%s", json.dumps(report, ensure_ascii=False, sort_keys=True))
    report_path = Path("reports/latest-paper-report.json")
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    asyncio.run(run_once())


if __name__ == "__main__":
    main()
