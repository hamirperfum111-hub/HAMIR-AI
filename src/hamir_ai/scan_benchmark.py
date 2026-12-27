"""Read-only wall-clock benchmark for the three independent Hamir Sniper scan engines."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Awaitable, Callable

from hamir_ai.telegram_bot import _scan_market, _scan_super_risky_market

MAX_SCAN_SECONDS = 20.0


async def _measure(name: str, operation: Callable[[], Awaitable[tuple[list[str], str]]]) -> dict:
    started = time.perf_counter()
    signals, summary = await operation()
    elapsed = time.perf_counter() - started
    if name == "crypto":
        match = re.search(r"symbols_evaluated=(\\d+)", summary)
        evaluated = int(match.group(1)) if match else 0
    elif name == "gold":
        match = re.search(r"symbols_evaluated=(\\d+)", summary)
        evaluated = int(match.group(1)) if match else 0
    else:
        match = re.search(r"قراردادهای واجد شرایط:\\s*(\\d+)", summary)
        evaluated = int(match.group(1)) if match else 0
    result = {
        "engine": name,
        "elapsed_seconds": round(elapsed, 3),
        "symbols_evaluated": evaluated,
        "signals": len(signals),
        "within_20s": elapsed <= MAX_SCAN_SECONDS,
    }
    print("PANEL_SCAN_BENCHMARK " + json.dumps(result, ensure_ascii=False, sort_keys=True))
    if evaluated <= 0:
        raise RuntimeError(f"{name} benchmark did not evaluate any symbols; refusing to count an empty scan as fast.")
    if elapsed > MAX_SCAN_SECONDS:
        raise TimeoutError(f"{name} scan exceeded the hard {MAX_SCAN_SECONDS:.0f}s budget: {elapsed:.3f}s")
    return result


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    results = []
    results.append(await _measure("crypto", lambda: _scan_market(smart=True, engine="crypto")))
    results.append(await _measure("gold", lambda: _scan_market(smart=True, engine="gold")))
    results.append(await _measure("super_risky", _scan_super_risky_market))
    print("PANEL_SCAN_BENCHMARK_SUMMARY " + json.dumps(results, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
