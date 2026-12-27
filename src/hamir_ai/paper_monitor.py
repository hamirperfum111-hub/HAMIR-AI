"""Scheduled forward paper-monitor cycle; never publishes or submits orders."""
from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from hamir_ai.paper_ledger import PaperLedger
from hamir_ai.panel_sync import restore_panel, sync_panel
from hamir_ai.channel_outcomes import publish_channel_outcomes_once
from hamir_ai.telegram_bot import _scan_market, _scan_super_risky_market

log = logging.getLogger("hamir_ai.paper_monitor")


async def run_once() -> dict:
    if os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip():
        restored = await restore_panel()
        log.info("Restored %s durable paper records from Cloudflare D1", restored)
    else:
        log.warning("Cloudflare D1 restore skipped: TELEGRAM_WEBHOOK_SECRET is not configured")
    signals, summary = await _scan_market()
    try:
        risky_signals, risky_summary = await _scan_super_risky_market()
    except Exception as exc:
        risky_signals = []
        risky_summary = f"Super-Risky 5m research cycle unavailable: {type(exc).__name__}"
        log.exception("Scheduled Super-Risky 5m research cycle failed")
    synced_records = 0
    published_outcomes = 0
    if os.getenv("TELEGRAM_WEBHOOK_SECRET", "").strip():
        try:
            synced_records = await sync_panel()
            published_outcomes = await publish_channel_outcomes_once()
            log.info("Synced %s paper records and published %s channel outcome replies", synced_records, published_outcomes)
        except Exception:
            log.exception("Durable panel sync or Telegram channel outcome publishing failed")
    ledger = PaperLedger(os.getenv("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3"))
    report = ledger.report()
    report["scan"] = {
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "candidate_signals": len(signals),
        "super_risky_paper_candidates": len(risky_signals),
        "summary": summary,
        "super_risky_summary": risky_summary,
        "panel_records_synced": synced_records,
        "channel_outcome_messages_published": published_outcomes,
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
