"""Synchronize the forward paper ledger to Cloudflare D1 for the authenticated panel."""
from __future__ import annotations

import asyncio
import os

import httpx

from hamir_ai.paper_ledger import PaperLedger


async def restore_panel() -> int:
    """Restore the durable D1 snapshot before processing the next paper scan."""
    token = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    if not token:
        raise RuntimeError("TELEGRAM_WEBHOOK_SECRET is required for panel restoration")
    worker_url = os.environ.get(
        "HAMIR_PANEL_API_URL",
        "https://hamir-sniper-telegram-webhook.hamirperfum111.workers.dev",
    ).rstrip("/")
    db_path = os.environ.get("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3")
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(
            f"{worker_url}/internal/paper-ledger",
            headers={"X-Hamir-Internal-Token": token},
        )
        response.raise_for_status()
        payload = response.json()
    if not isinstance(payload, dict) or not payload.get("ok") or not isinstance(payload.get("signals"), list):
        raise RuntimeError("Cloudflare durable paper ledger returned an invalid snapshot")
    return PaperLedger(db_path).import_records(payload["signals"])


async def sync_panel() -> int:
    token = os.environ.get("TELEGRAM_WEBHOOK_SECRET", "").strip()
    worker_url = os.environ.get(
        "HAMIR_PANEL_API_URL",
        "https://hamir-sniper-telegram-webhook.hamirperfum111.workers.dev",
    ).rstrip("/")
    db_path = os.environ.get("HAMIR_PAPER_DB_PATH", "data/hamir_paper.sqlite3")
    if not token:
        raise RuntimeError("TELEGRAM_WEBHOOK_SECRET is required for panel synchronization")
    records = PaperLedger(db_path).export_records()
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            f"{worker_url}/internal/paper-ledger",
            headers={"X-Hamir-Internal-Token": token},
            json={"signals": records},
        )
        response.raise_for_status()
        result = response.json()
    if not result.get("ok"):
        raise RuntimeError("Cloudflare panel synchronization failed")
    return int(result.get("synced", 0))


async def main() -> None:
    synced = await sync_panel()
    print(f"Panel ledger synchronized: {synced} records")


if __name__ == "__main__":
    asyncio.run(main())
