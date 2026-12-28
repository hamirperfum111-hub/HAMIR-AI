"""Automatic, evidence-bounded stop-loss attribution for historical reports.

This module classifies observable stop mechanics and separates them from
hypotheses that require candle-level review. It never changes strategy rules.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def classify_stop(trade: dict[str, Any]) -> dict[str, Any]:
    risk = float(trade.get("stop_distance_pct") or 0.0)
    mae = float(trade.get("mae_before_exit_pct") or 0.0)
    mfe = float(trade.get("mfe_before_exit_pct") or 0.0)
    bars = int(trade.get("bars_to_exit") or 0)
    mfe_r = mfe / risk if risk > 0 else None
    mae_r = mae / risk if risk > 0 else None

    if trade.get("stop_gap"):
        category = "STOP_GAP"
        evidence = "Stop was crossed by the candle opening price; modeled fill uses the worse open."
        next_check = "Review spread, liquidity and event volatility around the stop timestamp."
    elif trade.get("same_bar_stop_target_collision"):
        category = "SAME_BAR_AMBIGUITY"
        evidence = "OHLC data touched both stop and target in one candle; path order is unknowable."
        next_check = "Inspect lower-timeframe trades/ticks; retain conservative stop-first accounting."
    elif bars <= 1 and (mfe_r is None or mfe_r < 0.25):
        category = "IMMEDIATE_ADVERSE_INVALIDATION"
        evidence = "Stop was reached within one execution bar with less than 0.25R favorable excursion."
        next_check = "Inspect entry timing, retest rejection quality, trigger-candle range and stop buffer."
    elif bars <= 2 and (mfe_r is None or mfe_r < 0.25):
        category = "EARLY_ENTRY_NO_FOLLOW_THROUGH"
        evidence = "Stop was reached within two execution bars and price never achieved 0.25R favorable excursion."
        next_check = "Review signal-to-entry delay, trigger candle close location, breakout/retest confirmation, higher-timeframe alignment and local volatility. Do not widen the stop without evidence."
    elif mfe_r is not None and mfe_r >= 0.5:
        category = "FAVORABLE_THEN_REVERSAL"
        evidence = "Price first moved at least 0.5R favorably, then reversed to the stop."
        next_check = "Review continuation failure, nearby liquidity and whether a tested time/partial-exit rule helps."
    else:
        category = "NO_FOLLOW_THROUGH"
        evidence = "Stop was touched without a meaningful favorable move before exit."
        next_check = "Review setup confirmation and market-regime alignment; do not widen the stop by default."

    flags = []
    if risk and risk <= 0.25:
        flags.append("TIGHT_STOP_REVIEW: stop distance <= 0.25%; compare with local 15m noise before any change.")
    if mae_r is not None and mae_r > 1.0:
        flags.append("ADVERSE_EXCURSION_OVER_1R: verify candle timestamp and stop-touch simulation.")
    if trade.get("same_bar_stop_target_collision"):
        flags.append("OHLC_PATH_UNRESOLVED: intrabar data needed for definitive ordering.")

    return {
        "symbol": trade.get("symbol"),
        "side": trade.get("side"),
        "signal_time": trade.get("signal_time"),
        "entry_time": trade.get("entry_time"),
        "timeframe": trade.get("timeframe", "15m"),
        "category": category,
        "stop_distance_pct": round(risk, 6),
        "mae_before_exit_pct": round(mae, 6),
        "mfe_before_exit_pct": round(mfe, 6),
        "mae_r": round(mae_r, 4) if mae_r is not None else None,
        "mfe_r": round(mfe_r, 4) if mfe_r is not None else None,
        "bars_to_exit": bars,
        "stop_reason": trade.get("stop_reason") or (
            "GAP_AND_SAME_BAR_COLLISION" if trade.get("stop_gap") and trade.get("same_bar_stop_target_collision")
            else "GAP_STOP" if trade.get("stop_gap")
            else "SAME_BAR_STOP_TARGET_COLLISION" if trade.get("same_bar_stop_target_collision")
            else "PLAIN_STOP_TOUCH"
        ),
        "stop_gap": bool(trade.get("stop_gap")),
        "same_bar_stop_target_collision": bool(trade.get("same_bar_stop_target_collision")),
        # Raw closed OHLCV context is retained so the stop can be reviewed
        # rather than treating an excursion label as a proven root cause.
        "candle_context": trade.get("candle_context") or [],
        "evidence": evidence,
        "next_check": next_check,
        "review_flags": flags,
        "root_cause_status": "PROVISIONAL_REQUIRES_CANDLE_LEVEL_REVIEW",
    }


def build_stop_audit(report: dict[str, Any]) -> dict[str, Any]:
    sources: dict[str, list[dict[str, Any]]] = {
        "production": report.get("trades") or [],
    }
    # Audit every engine output, not just the two legacy research branches.
    for name, value in report.items():
        if name == "production" or not (name.startswith("research_") or name == "super_risky_5m"):
            continue
        if isinstance(value, dict) and isinstance(value.get("trades"), list):
            sources[name] = value["trades"]

    stopped_by_source = {
        name: [trade for trade in trades if trade.get("tp1_outcome") == "SL"]
        for name, trades in sources.items()
    }
    audits = [
        {**classify_stop(trade), "source": source}
        for source, trades in stopped_by_source.items()
        for trade in trades
    ]
    counts: dict[str, int] = {}
    reason_counts: dict[str, int] = {}
    for item in audits:
        counts[item["category"]] = counts.get(item["category"], 0) + 1
        reason = item["stop_reason"]
        reason_counts[reason] = reason_counts.get(reason, 0) + 1

    # Negative strategy families are held out of live release after a
    # meaningful sample. This is a release safeguard, not an optimizer.
    all_trades = [
        (source, trade)
        for source, trades in sources.items()
        for trade in trades
    ]
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for source, trade in all_trades:
        key = (source, str(trade.get("setup_type") or "UNKNOWN"), str(trade.get("timeframe") or "UNKNOWN"))
        grouped.setdefault(key, []).append(trade)
    health_actions = []
    for (source, setup, timeframe), items in sorted(grouped.items()):
        returns = [float(t.get("tp1_net_return_pct") or 0.0) for t in items]
        wins = sum(t.get("tp1_outcome") == "TP" for t in items)
        stops = sum(t.get("tp1_outcome") == "SL" for t in items)
        n = len(items)
        expectancy = sum(returns) / n if n else 0.0
        if n >= 30 and expectancy < 0:
            action = "HOLD_OUT_OF_LIVE_RELEASE_NEGATIVE_EXPECTANCY"
        elif n < 30:
            action = "KEEP_PAPER_INSUFFICIENT_SAMPLE"
        else:
            action = "ELIGIBLE_FOR_FURTHER_OOS_REVIEW_NOT_AUTO_PROMOTED"
        health_actions.append({
            "source": source, "setup_type": setup, "timeframe": timeframe,
            "trades": n, "stops": stops, "take_profits": wins,
            "stop_rate_pct": round(100 * stops / n, 2) if n else 0.0,
            "net_expectancy_pct_per_trade": round(expectancy, 5),
            "automatic_release_action": action,
        })

    production_count = len(sources["production"])
    research_count = sum(len(v) for k, v in sources.items() if k != "production")
    return {
        "generated_from": report.get("generated_at_utc"),
        "signals": sum(len(trades) for trades in sources.values()),
        "production_signals": production_count,
        "research_signals": research_count,
        "stops": len(audits),
        "stops_by_source": {name: len(items) for name, items in stopped_by_source.items()},
        "categories": counts,
        "stop_reason_counts": reason_counts,
        "strategy_health_actions": health_actions,
        "cases": audits,
        "policy": (
            "Every production and research engine stop is audited separately with its candle context. "
            "A setup with at least 30 observations and negative net expectancy is automatically held out of live release. "
            "No single stop causes a parameter rewrite; changes require a new hypothesis and untouched forward validation."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Build an automatic stop-loss audit from a backtest JSON report.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    source = json.loads(Path(args.input).read_text(encoding="utf-8"))
    audit = build_stop_audit(source)
    source["automatic_stop_audit"] = audit
    Path(args.output).write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    Path(args.input).write_text(json.dumps(source, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
