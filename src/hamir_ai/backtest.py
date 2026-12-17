"""Historical no-lookahead paper backtest for the HSLTC candidate rules.

Assumptions are explicit and configurable. Stop wins same-bar TP/SL collisions.
One position at a time; entries occur at the next 15m candle open.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import math
import time
from dataclasses import asdict, dataclass

from hamir_ai.config import settings
from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.exchange.models import Candle
from hamir_ai.scanner import ScannerConfig, eligible_contracts
from hamir_ai.strategy import evaluate_hsltc


@dataclass
class Trade:
    symbol: str
    side: str
    entry_time: int
    exit_time: int
    entry: float
    exit: float
    stop: float
    tp1: float
    tp2_hit: bool
    tp3_hit: bool
    outcome: str
    gross_return_pct: float
    net_return_pct: float


def _closed(candles: list[Candle], resolution: str, now: int) -> list[Candle]:
    return TheTrueTradeClient.closed_candles(candles, resolution, now=now)


def simulate_symbol(
    symbol: str,
    c15: list[Candle],
    c30: list[Candle],
    c60: list[Candle],
    *,
    fee_bps: float = 6.0,
    slippage_bps: float = 3.0,
    max_hold_bars: int = 4,
) -> list[Trade]:
    if fee_bps < 0 or slippage_bps < 0 or max_hold_bars < 1:
        raise ValueError("invalid backtest cost or holding parameters")
    trades: list[Trade] = []
    i = 200
    while i < len(c15) - 1:
        signal_bar = c15[i]
        # At signal close, only higher-timeframe bars already closed are visible.
        available30 = [c for c in c30 if c.timestamp + 1800 <= signal_bar.timestamp + 900]
        available60 = [c for c in c60 if c.timestamp + 3600 <= signal_bar.timestamp + 900]
        if len(available30) < 200 or len(available60) < 200:
            i += 1
            continue
        candidate = evaluate_hsltc(c15[: i + 1], available30, available60)
        if candidate is None:
            i += 1
            continue

        entry_bar = c15[i + 1]
        entry = entry_bar.open * (1 + slippage_bps / 10000 if candidate.side == "LONG" else 1 - slippage_bps / 10000)
        direction = 1 if candidate.side == "LONG" else -1
        # Scale the stop/targets from the signal close to the actual next-open fill.
        shift = entry - candidate.entry_reference
        stop = candidate.stop + shift
        targets = tuple(t + shift for t in candidate.targets)
        if (candidate.side == "LONG" and (stop >= entry or targets[0] <= entry)) or (
            candidate.side == "SHORT" and (stop <= entry or targets[0] >= entry)
        ):
            i += 1
            continue

        end = min(len(c15), i + 2 + max_hold_bars)
        exit_price = c15[end - 1].close
        exit_time = c15[end - 1].timestamp + 900
        outcome = "TIME"
        tp2_hit = tp3_hit = False
        gross = 0.0
        for bar in c15[i + 1:end]:
            if candidate.side == "LONG":
                stop_hit = bar.low <= stop
                tp1_hit = bar.high >= targets[0]
                tp2_hit = bar.high >= targets[1]
                tp3_hit = bar.high >= targets[2]
            else:
                stop_hit = bar.high >= stop
                tp1_hit = bar.low <= targets[0]
                tp2_hit = bar.low <= targets[1]
                tp3_hit = bar.low <= targets[2]
            tp2_this_bar = bar.high >= targets[1] if candidate.side == "LONG" else bar.low <= targets[1]
            tp3_this_bar = bar.high >= targets[2] if candidate.side == "LONG" else bar.low <= targets[2]
            # Conservative ambiguity rule: stop takes precedence if both touched.
            if stop_hit:
                exit_price, exit_time, outcome = stop, bar.timestamp + 900, "SL"
                break
            if tp1_hit:
                exit_price, exit_time, outcome = targets[0], bar.timestamp + 900, "TP1"
                # Higher target flags are same-bar excursion diagnostics only.
                tp2_hit = tp2_this_bar
                tp3_hit = tp3_this_bar
                break
        # Apply adverse exit slippage; entry slippage was already included in entry fill.
        exit_fill = exit_price * (1 - slippage_bps / 10000 if candidate.side == "LONG" else 1 + slippage_bps / 10000)
        gross = direction * (exit_fill - entry) / entry * 100
        net = gross - (2 * fee_bps) / 100
        trades.append(Trade(
            symbol, candidate.side, entry_bar.timestamp, exit_time, entry, exit_price,
            stop, targets[0], tp2_hit, tp3_hit, outcome, gross, net
        ))
        # No overlapping trades.
        i = next((j for j in range(i + 1, len(c15)) if c15[j].timestamp >= exit_time), i + 1)
    return trades


def metrics(trades: list[Trade]) -> dict:
    if not trades:
        return {"trades": 0, "message": "No qualifying trades; performance is not estimable."}
    returns = [t.net_return_pct for t in trades]
    wins = [x for x in returns if x > 0]
    losses = [x for x in returns if x <= 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    equity = peak = 0.0
    max_dd = 0.0
    for value in returns:
        equity += value
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    return {
        "trades": len(trades),
        "win_rate_pct": round(100 * len(wins) / len(trades), 2),
        "net_expectancy_pct_per_trade": round(sum(returns) / len(returns), 4),
        "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss else None,
        "max_drawdown_pct": round(max_dd, 3),
        "tp1_or_better": sum(t.outcome in ("TP1", "TP2", "TP3") for t in trades),
        "tp2_or_better": sum(t.outcome in ("TP2", "TP3") for t in trades),
        "tp3": sum(t.outcome == "TP3" for t in trades),
        "stop_losses": sum(t.outcome == "SL" for t in trades),
        "timeouts": sum(t.outcome == "TIME" for t in trades),
        "longs": sum(t.side == "LONG" for t in trades),
        "shorts": sum(t.side == "SHORT" for t in trades),
        "gross_profit_pct": round(gross_profit, 3),
        "gross_loss_pct": round(gross_loss, 3),
    }


async def fetch_history(
    client: TheTrueTradeClient, symbol: str, resolution: str, target_bars: int, now: int
) -> list[Candle]:
    """Fetch longer histories in bounded windows rather than assuming one page is enough."""
    interval = int(resolution) * 60
    chunk_size = 400
    earliest = now - interval * target_bars
    all_candles: dict[int, Candle] = {}
    cursor = earliest
    while cursor < now:
        window_end = min(now, cursor + interval * chunk_size)
        batch = await client.get_candles(symbol, resolution, cursor, window_end, chunk_size)
        for candle in batch:
            all_candles[candle.timestamp] = candle
        cursor = window_end
    closed = _closed(sorted(all_candles.values(), key=lambda item: item.timestamp), resolution, now)
    client.validate_candle_series(closed, resolution, minimum=200)
    return closed[-target_bars:]


async def run_live_historical_backtest() -> dict:
    client = TheTrueTradeClient(
        base_url=settings.t3_api_base_url,
        api_key=settings.t3_api_key,
        api_secret=settings.t3_api_secret,
    )
    contracts = await client.get_contracts()
    candidates = sorted(
        (c for c in contracts if c.target_volume and c.target_volume > 0),
        key=lambda c: c.target_volume or 0, reverse=True
    )[:5]
    now = int(time.time())
    all_trades: list[Trade] = []
    errors = []
    for contract in candidates:
        symbol = contract.market_symbol
        try:
            histories = {}
            target_history = {"15": 1200, "30": 600, "60": 300}
            for resolution in ("15", "30", "60"):
                histories[resolution] = await fetch_history(
                    client, symbol, resolution, target_history[resolution], now
                )
            trades = simulate_symbol(symbol, histories["15"], histories["30"], histories["60"])
            all_trades.extend(trades)
        except Exception as exc:
            errors.append({"symbol": symbol, "error": str(exc)[:300]})
    result = {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
        "mode": "historical_read_only_paper_backtest",
        "symbols_requested": [c.market_symbol for c in candidates],
        "symbols_tested": sorted({t.symbol for t in all_trades}),
        "errors": errors,
        "assumptions": {
            "entry": "next 15m candle open",
            "max_holding_bars": 4,
            "fee_bps_per_side": 6,
            "slippage_bps_per_side": 3,
            "same_bar_stop_target": "stop first",
            "position_overlap": "disabled",
            "tp_policy": "100% exit at TP1; TP2/TP3 flags only count if crossed in the same 15m bar as TP1; no partial exits assumed",
            "returns": "unleveraged net price return approximation; funding excluded",
        },
        "metrics": metrics(all_trades),
        "trades": [asdict(t) for t in all_trades],
    }
    return result


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    report = await run_live_historical_backtest()
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
