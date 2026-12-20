"""One-symbol, read-only live strategy probe for XRPUSDT."""
from __future__ import annotations

import asyncio
import logging
import time

from hamir_ai.config import settings
from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.indicators import ema
from hamir_ai.strategy import evaluate_hsltc
from hamir_ai.scanner import spread_pct


async def run() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    client = TheTrueTradeClient(
        base_url=settings.t3_api_base_url,
        api_key=settings.t3_api_key,
        api_secret=settings.t3_api_secret,
    )
    now = int(time.time())
    try:
        contracts = await client.get_contracts()
        contract = next((c for c in contracts if c.market_symbol.upper() == "XRPUSDT"), None)
        if contract is None:
            raise RuntimeError("XRPUSDT perpetual contract is not listed by the exchange")

        book = await client.get_orderbook("XRPUSDT")
        if not book.bids or not book.asks:
            raise RuntimeError("XRPUSDT order book is missing one side")
        bid = max(level[0] for level in book.bids)
        ask = min(level[0] for level in book.asks)
        contract = contract.model_copy(update={"bid": bid, "ask": ask})
        spread = spread_pct(contract)
        if spread is None or spread > settings.scanner_max_spread_pct:
            print(f"XRPUSDT | NO SIGNAL | order-book spread rejected: {spread}%")
            return

        async def candles(resolution: str, count: int):
            seconds = int(resolution) * 60
            raw = await client.get_candles(
                "XRPUSDT", resolution, now - seconds * count * 2, now, count
            )
            closed = client.closed_candles(raw, resolution, now)
            client.validate_candle_series(closed, resolution, minimum=200)
            return closed

        c15, c30, c60, c240 = await asyncio.gather(
            candles("15", 260), candles("30", 260),
            candles("60", 260), candles("240", 220)
        )
        diagnostics: list[str] = []
        candidate = evaluate_hsltc(c15, c30, c60, diagnostics=diagnostics)
        e50_4h = ema([c.close for c in c240], 50)
        e200_4h = ema([c.close for c in c240], 200)
        last4h = c240[-1].close
        trend4h = "BULLISH" if e50_4h > e200_4h and last4h > e50_4h else (
            "BEARISH" if e50_4h < e200_4h and last4h < e50_4h else "NEUTRAL"
        )
        print(
            f"XRPUSDT LIVE PROBE | bid={bid:.8g} ask={ask:.8g} "
            f"spread={spread:.5f}% | 4h_trend={trend4h} "
            f"(EMA50={e50_4h:.8g}, EMA200={e200_4h:.8g}, close={last4h:.8g})"
        )
        print(
            f"CLOSED CANDLES | 15m={len(c15)} latest={c15[-1].timestamp} "
            f"| 30m={len(c30)} latest={c30[-1].timestamp} "
            f"| 1h={len(c60)} latest={c60[-1].timestamp} "
            f"| 4h={len(c240)} latest={c240[-1].timestamp}"
        )
        if candidate is None:
            reason = diagnostics[0] if diagnostics else "UNSPECIFIED_STRATEGY_REJECTION"
            print(f"XRPUSDT | NO SIGNAL | rejection={reason}")
            return

        entry = ask if candidate.side == "LONG" else bid
        risk0 = candidate.entry_reference - candidate.stop if candidate.side == "LONG" else candidate.stop - candidate.entry_reference
        if risk0 <= 0 or abs(entry - candidate.entry_reference) > 0.20 * risk0:
            print("XRPUSDT | NO SIGNAL | setup became stale versus executable order-book price")
            return
        shift = entry - candidate.entry_reference
        stop = candidate.stop + shift
        targets = tuple(x + shift for x in candidate.targets)
        if candidate.side == "LONG":
            valid = stop < entry < targets[0] < targets[1] < targets[2]
        else:
            valid = stop > entry > targets[0] > targets[1] > targets[2]
        if not valid:
            print("XRPUSDT | NO SIGNAL | rebased levels failed risk/order validation")
            return
        print(
            f"XRPUSDT | {candidate.side} | ENTRY={entry:.8g} | SL={stop:.8g} "
            f"| TP1={targets[0]:.8g} | TP2={targets[1]:.8g} | TP3={targets[2]:.8g}"
        )
        print(f"SETUP={candidate.setup_type} | SCORE={candidate.score}/100")
        print("REASONS=" + " ; ".join(candidate.reasons))
        print("READ_ONLY_TEST | no order placed and no Telegram publication")
    except Exception:
        logging.exception("XRPUSDT live strategy probe failed")
        raise


if __name__ == "__main__":
    asyncio.run(run())
