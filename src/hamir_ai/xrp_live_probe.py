"""One-symbol, read-only live strategy probe for XRPUSDT."""
from __future__ import annotations

import asyncio
import logging
import time

from hamir_ai.config import settings
from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.indicators import ema
from hamir_ai.strategy import evaluate_hsltc
from hamir_ai.scanner import spread_pct, best_executable_quotes
from hamir_ai.telegram_bot import _decision_candle_is_fresh, _rebase_candidate_to_orderbook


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
        bid, ask = best_executable_quotes(book)
        if bid is None or ask is None:
            raise RuntimeError("XRPUSDT order book has no valid positive-size two-sided quote")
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
        if not _decision_candle_is_fresh(c15, now):
            print("XRPUSDT | NO SIGNAL | rejection=STALE_15M_DECISION_CANDLE")
            return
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
            reasons = " | ".join(diagnostics) if diagnostics else "UNSPECIFIED_STRATEGY_REJECTION"
            print(f"XRPUSDT | NO SIGNAL | rejection={reasons}")
            return

        executable = _rebase_candidate_to_orderbook(candidate, bid, ask)
        if executable is None:
            print("XRPUSDT | NO SIGNAL | stale entry, structural levels, risk or net-RR validation failed")
            return
        entry, stop, targets = executable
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
