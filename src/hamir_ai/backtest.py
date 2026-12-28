"""Historical no-lookahead paper backtest for HSLTC.

Each target (TP1/TP2/TP3) is evaluated as an independent full-exit scenario.
Stop wins same-bar collisions. No orders are sent to the exchange.
"""
from __future__ import annotations

import asyncio
from bisect import bisect_right
from collections.abc import Callable
import json
import logging
import os
import random
import time
from dataclasses import asdict, dataclass, field

from hamir_ai.config import settings
from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import evaluate_hsltc, evaluate_hsltc_relaxed_research, evaluate_hsltc_sweep_window_research, evaluate_5m_impulse_research, evaluate_structure_pullback_research, evaluate_range_edge_rejection_research, evaluate_modular_research, evaluate_regime_router_research, evaluate_adaptive_best_research, evaluate_sp2l_research, _directional_bias, _valid_series
from hamir_ai.strategy_research import (
    evaluate_sweep_lookback_12, evaluate_sweep_max_age_14,
    evaluate_displacement_065, evaluate_fvg_reclaim_040,
)
from hamir_ai.gold_strategy import evaluate_gold_15m, evaluate_gold_30m, evaluate_gold_breakout_retest_research
from hamir_ai.super_risky_strategy import evaluate_super_risky_5m
from hamir_ai.indicators import ema
from hamir_ai.scanner import ScannerConfig, eligible_contracts, best_executable_quotes


def sp2l_backtest_evaluator(c15, c30, c60, diagnostics=None, _prevalidated=False):
    """Select an as-of SP2L candidate without depending on EMA, sweep, or FVG."""
    candidates = []
    for bars, timeframe in ((c15, "15m"), (c30, "30m")):
        candidate = evaluate_sp2l_research(
            bars, timeframe=timeframe, _prevalidated=_prevalidated,
        )
        if candidate is not None:
            candidates.append(candidate)
    directions = {candidate.side for candidate in candidates}
    if len(directions) > 1:
        if diagnostics is not None:
            diagnostics.append("SP2L_15M_30M_DIRECTION_CONFLICT")
        return None
    if not candidates:
        if diagnostics is not None:
            diagnostics.append("SP2L_NO_SPIKE_PULLBACK_SECOND_LEG")
        return None
    return max(candidates, key=lambda item: (item.score, item.timeframe == "15m"))


@dataclass
class Trade:
    symbol: str
    side: str
    score: int
    setup_type: str
    reasons: tuple[str, ...]
    signal_time: int
    entry_time: int
    entry: float
    stop: float
    tp1: float
    tp2: float
    tp3: float
    tp1_outcome: str
    tp1_net_return_pct: float
    tp2_outcome: str
    tp2_net_return_pct: float
    tp3_outcome: str
    tp3_net_return_pct: float
    mae_pct: float = 0.0
    mfe_pct: float = 0.0
    stop_distance_pct: float = 0.0
    stop_gap: bool = False
    stop_gap_excess_pct: float = 0.0
    stop_reason: str = ""
    same_bar_stop_target_collision: bool = False
    bars_to_exit: int = 0
    exit_price: float = 0.0
    mae_before_exit_pct: float = 0.0
    mfe_before_exit_pct: float = 0.0
    # OHLCV evidence around production stops for candle-level root-cause review.
    candle_context: list[dict] = field(default_factory=list)
    timeframe: str = "15m"
    horizon_scenarios: dict = field(default_factory=dict)
    adaptive_exit_scenario: dict = field(default_factory=dict)
    leverage: int = 0
    margin_roi_net_pct: float | None = None


def closed_asof(
    candles: list[Candle], resolution: str, asof_timestamp: int, *,
    timestamps: list[int] | None = None, max_bars: int | None = None,
) -> list[Candle]:
    """Return fully closed bars; optional precomputed timestamps make repeated as-of lookups O(log n)."""
    interval = int(resolution) * 60
    if timestamps is None:
        result = [c for c in candles if c.timestamp + interval <= asof_timestamp]
        return result[-max_bars:] if max_bars is not None else result
    end = bisect_right(timestamps, asof_timestamp - interval)
    start = max(0, end - max_bars) if max_bars is not None else 0
    return candles[start:end]


def _simulate_target_details(
    bars: list[Candle], start_index: int, side: str, entry: float, stop: float, target: float,
    *, fee_bps: float, slippage_bps: float, max_hold_bars: int,
    break_even_trigger_r: float | None = None,
) -> dict:
    direction = 1 if side == "LONG" else -1
    if break_even_trigger_r is not None and break_even_trigger_r <= 0:
        raise ValueError("break-even trigger must be positive")
    end = min(len(bars), start_index + max_hold_bars)
    complete_horizon = start_index + max_hold_bars <= len(bars)
    outcome = "TIME"
    exit_price = bars[end - 1].close
    bars_to_exit = end - start_index
    same_bar_collision = False
    stop_gap = False
    stop_gap_excess_pct = 0.0
    stop_reason = ""
    break_even_active = False
    favorable_r = 0.0
    for offset, bar in enumerate(bars[start_index:end], start=1):
        active_stop = entry if break_even_active else stop
        stop_hit = bar.low <= active_stop if side == "LONG" else bar.high >= active_stop
        target_hit = bar.high >= target if side == "LONG" else bar.low <= target
        if stop_hit:
            same_bar_collision = target_hit
            stop_gap = bar.open < active_stop if side == "LONG" else bar.open > active_stop
            if stop_gap:
                stop_gap_excess_pct = abs(bar.open - active_stop) / entry * 100
            exit_price = min(active_stop, bar.open) if side == "LONG" else max(active_stop, bar.open)
            if break_even_active and not stop_gap:
                outcome = "BE"
                stop_reason = f"BREAK_EVEN_PROTECTED_AFTER_{break_even_trigger_r:g}R"
            else:
                outcome = "SL"
                stop_reason = (
                    "BREAK_EVEN_GAP" if break_even_active and stop_gap else
                    "GAP_AND_SAME_BAR_COLLISION" if stop_gap and same_bar_collision else
                    "GAP_STOP" if stop_gap else
                    "SAME_BAR_STOP_TARGET_COLLISION" if same_bar_collision else
                    "PLAIN_STOP_TOUCH"
                )
            bars_to_exit = offset
            break
        if target_hit:
            outcome, exit_price, bars_to_exit = "TP", target, offset
            break
        # A completed candle must first reach the trigger. Protection is active
        # only from the next candle, avoiding any assumption about intrabar path.
        favorable_r = max(favorable_r, (
            (bar.high - entry) / abs(entry - stop) if side == "LONG"
            else (entry - bar.low) / abs(entry - stop)
        ))
        if break_even_trigger_r is not None and favorable_r >= break_even_trigger_r:
            break_even_active = True
    if outcome == "TIME" and not complete_horizon:
        outcome = "CENSORED"
    exit_fill = exit_price * (
        1 - slippage_bps / 10000 if side == "LONG" else 1 + slippage_bps / 10000
    )
    gross_pct = direction * (exit_fill - entry) / entry * 100
    net_pct = gross_pct - (2 * fee_bps) / 100
    return {
        "outcome": outcome,
        "net_return_pct": net_pct,
        "exit_price": exit_price,
        "bars_to_exit": bars_to_exit,
        "same_bar_stop_target_collision": same_bar_collision,
        "stop_gap": stop_gap,
        "stop_gap_excess_pct": stop_gap_excess_pct,
        "stop_reason": stop_reason,
    }


def _simulate_adaptive_time_exit(
    bars: list[Candle], start_index: int, side: str, entry: float, stop: float, target: float,
    *, fee_bps: float, slippage_bps: float, checkpoint_bars: int = 4,
    max_hold_bars: int = 16, no_progress_r: float = 0.25,
    adverse_close_r: float = 0.25, required_mfe_r: float = 0.5,
) -> dict:
    """Research-only adaptive exit; never changes production/live exit rules."""
    if side not in {"LONG", "SHORT"}:
        raise ValueError("invalid adaptive exit side")
    if checkpoint_bars < 1 or max_hold_bars < checkpoint_bars or entry <= 0:
        raise ValueError("invalid adaptive exit parameters")
    if start_index < 0 or start_index >= len(bars):
        raise ValueError("adaptive exit requires at least one post-entry candle")
    if min(no_progress_r, adverse_close_r, required_mfe_r) <= 0:
        raise ValueError("adaptive exit R thresholds must be positive")
    risk = abs(entry - stop)
    if risk <= 0:
        raise ValueError("adaptive exit requires positive initial risk")
    direction = 1 if side == "LONG" else -1
    end = min(len(bars), start_index + max_hold_bars)
    complete_horizon = start_index + max_hold_bars <= len(bars)
    outcome, reason = "TIME", "MAX_HOLD_REACHED"
    exit_price = bars[end - 1].close
    bars_to_exit = end - start_index
    favorable = 0.0
    for offset, bar in enumerate(bars[start_index:end], start=1):
        stop_hit = bar.low <= stop if side == "LONG" else bar.high >= stop
        target_hit = bar.high >= target if side == "LONG" else bar.low <= target
        if stop_hit:
            exit_price = min(stop, bar.open) if side == "LONG" else max(stop, bar.open)
            outcome, reason, bars_to_exit = "SL", "INITIAL_STOP", offset
            break
        if target_hit:
            exit_price, outcome, reason, bars_to_exit = target, "TP", "TP1_HIT", offset
            break
        favorable = max(favorable, (
            (bar.high - entry) / risk if side == "LONG" else (entry - bar.low) / risk
        ))
        if offset % checkpoint_bars == 0:
            adverse_close = direction * (bar.close - entry) / risk <= -adverse_close_r
            if favorable < no_progress_r:
                exit_price, outcome, reason, bars_to_exit = bar.close, "EXIT", "NO_FAVORABLE_PROGRESS", offset
                break
            if adverse_close and favorable < required_mfe_r:
                exit_price, outcome, reason, bars_to_exit = bar.close, "EXIT", "ADVERSE_CLOSE_WITHOUT_PROGRESS", offset
                break
    if outcome == "TIME" and not complete_horizon:
        outcome, reason = "CENSORED", "INCOMPLETE_POST_ENTRY_HISTORY"
    fill = exit_price * (1 - slippage_bps / 10000 if side == "LONG" else 1 + slippage_bps / 10000)
    gross = direction * (fill - entry) / entry * 100
    net = gross - (2 * fee_bps) / 100
    return {
        "outcome": outcome, "reason": reason, "net_return_pct": net,
        "exit_price": exit_price, "bars_to_exit": bars_to_exit,
        "favorable_excursion_r": round(favorable, 4),
        "checkpoint_bars": checkpoint_bars, "max_hold_bars": max_hold_bars,
        "initial_risk_pct": round(risk / entry * 100, 5),
    }


def _simulate_target(
    bars: list[Candle], start_index: int, side: str, entry: float, stop: float, target: float,
    *, fee_bps: float, slippage_bps: float, max_hold_bars: int,
) -> tuple[str, float]:
    details = _simulate_target_details(
        bars, start_index, side, entry, stop, target,
        fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
    )
    return details["outcome"], details["net_return_pct"]


def _executable_backtest_levels(
    candidate, entry: float, *, fee_bps: float, slippage_bps: float,
    max_entry_move_r: float = 0.20,
) -> tuple[float, tuple[float, float, float]] | None:
    """Match live quote validation: preserve structural levels and reject stale entries."""
    if candidate.side not in {"LONG", "SHORT"} or entry <= 0:
        return None
    if len(candidate.targets) != 3 or max_entry_move_r <= 0:
        return None
    reference_risk = (
        candidate.entry_reference - candidate.stop
        if candidate.side == "LONG"
        else candidate.stop - candidate.entry_reference
    )
    if reference_risk <= 0:
        return None
    if abs(entry - candidate.entry_reference) > max_entry_move_r * reference_risk:
        return None
    stop, targets = candidate.stop, tuple(candidate.targets)
    if candidate.side == "LONG":
        valid_order = stop < entry < targets[0] < targets[1] < targets[2]
        risk, reward = entry - stop, targets[0] - entry
    else:
        valid_order = stop > entry > targets[0] > targets[1] > targets[2]
        risk, reward = stop - entry, entry - targets[0]
    if not valid_order or risk <= 0 or risk >= entry * 0.02:
        return None
    friction_fraction = 2 * (fee_bps + slippage_bps) / 10000
    net_reward_fraction = reward / entry - friction_fraction
    effective_risk_fraction = risk / entry + friction_fraction
    if net_reward_fraction / effective_risk_fraction < 1.2:
        return None
    return stop, targets


def _excursions(bars: list[Candle], side: str, entry: float) -> tuple[float, float]:
    """Return maximum adverse and favorable excursion in percent of entry."""
    if not bars or entry <= 0:
        return 0.0, 0.0
    if side == "LONG":
        mae = max(0.0, (entry - min(bar.low for bar in bars)) / entry * 100)
        mfe = max(0.0, (max(bar.high for bar in bars) - entry) / entry * 100)
    else:
        mae = max(0.0, (max(bar.high for bar in bars) - entry) / entry * 100)
        mfe = max(0.0, (entry - min(bar.low for bar in bars)) / entry * 100)
    return round(mae, 5), round(mfe, 5)


def simulate_symbol(
    symbol: str, c15: list[Candle], c30: list[Candle], c60: list[Candle],
    *, fee_bps: float = 6.0, slippage_bps: float = 3.0, max_hold_bars: int = 4,
    rejection_counts: dict[str, int] | None = None,
    strategy_evaluator: Callable | None = None,
) -> list[Trade]:
    if fee_bps < 0 or slippage_bps < 0 or max_hold_bars < 1:
        raise ValueError("invalid backtest cost or holding parameters")
    if len(c15) < 220 or len(c60) < 200:
        return []
    # Validate each complete history once. Every per-decision input below is a
    # chronological prefix/subset of these immutable histories; revalidating
    # thousands of growing prefixes made the 60-day backtest quadratic.
    if not _valid_series(c15) or not _valid_series(c60):
        raise ValueError("invalid 15m or 1h backtest candle history")
    if len(c30) >= 3 and not _valid_series(c30):
        raise ValueError("invalid 30m backtest candle history")
    timestamps30 = [bar.timestamp for bar in c30]
    timestamps60 = [bar.timestamp for bar in c60]
    trades: list[Trade] = []
    evaluator = strategy_evaluator or evaluate_hsltc
    i = 200
    # Full 16-bar forward window is required for every horizon comparison.
    while i + 1 + max(16, max_hold_bars) <= len(c15):
        signal_bar = c15[i]
        decision_time = signal_bar.timestamp + 900
        # Match the live adaptive hierarchy: only fully closed 30m and 1h
        # candles may inform a 15m decision. Missing 30m remains optional.
        # The evaluator only consumes the most recent 500 bars for EMA bias
        # and much shorter windows for structure/targets. Keep those bounded.
        available30 = closed_asof(
            c30, "30", decision_time, timestamps=timestamps30, max_bars=500
        )
        available60 = closed_asof(
            c60, "60", decision_time, timestamps=timestamps60, max_bars=500
        )
        if len(available60) < 200:
            i += 1
            continue
        if available30 and len(available30) < 220:
            available30 = []
        strategy_reasons: list[str] = []
        if rejection_counts is not None:
            rejection_counts["EVALUATIONS"] = rejection_counts.get("EVALUATIONS", 0) + 1
        c15_window = c15[max(0, i + 1 - 500):i + 1]
        candidate = evaluator(
            c15_window, available30, available60,
            diagnostics=strategy_reasons, _prevalidated=True,
        )
        if candidate is None:
            if rejection_counts is not None:
                reasons = strategy_reasons or ["NO_DIAGNOSTIC_REASON"]
                for reason in reasons:
                    rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
            i += 1
            continue
        entry_bar = c15[i + 1]
        slip = slippage_bps / 10000
        entry = entry_bar.open * (1 + slip if candidate.side == "LONG" else 1 - slip)
        levels = _executable_backtest_levels(
            candidate, entry, fee_bps=fee_bps, slippage_bps=slippage_bps
        )
        if levels is None:
            if rejection_counts is not None:
                reason = "BACKTEST_ENTRY_OR_RR_VALIDATION_REJECTED"
                rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
            i += 1
            continue
        stop, targets = levels
        tp1_details = _simulate_target_details(
            c15, i + 1, candidate.side, entry, stop, targets[0],
            fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
        )
        results = [
            (tp1_details["outcome"], tp1_details["net_return_pct"]),
            _simulate_target(
                c15, i + 1, candidate.side, entry, stop, targets[1],
                fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
            ),
            _simulate_target(
                c15, i + 1, candidate.side, entry, stop, targets[2],
                fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
            ),
        ]
        excursion_end = i + 1 + tp1_details["bars_to_exit"]
        excursion_bars = c15[i + 1:excursion_end]
        mae_pct, mfe_pct = _excursions(
            c15[i + 1:min(len(c15), i + 1 + max_hold_bars)], candidate.side, entry
        )
        mae_before_exit, mfe_before_exit = _excursions(
            excursion_bars, candidate.side, entry
        )
        # Compare 1h/2h/3h/4h holding windows on the exact same entry,
        # stop, targets, fees and slippage. These are research-only outcomes;
        # production remains on max_hold_bars until OOS evidence supports a change.
        horizons = sorted({4, 8, 12, 16, max_hold_bars})
        horizon_scenarios: dict[str, dict] = {}
        for horizon in horizons:
            horizon_scenarios[str(horizon)] = {
                f"tp{target_index}": _simulate_target_details(
                    c15, i + 1, candidate.side, entry, stop, targets[target_index - 1],
                    fee_bps=fee_bps, slippage_bps=slippage_bps,
                    max_hold_bars=horizon,
                )
                for target_index in (1, 2, 3)
            }
        adaptive_exit = _simulate_adaptive_time_exit(
            c15, i + 1, candidate.side, entry, stop, targets[0],
            fee_bps=fee_bps, slippage_bps=slippage_bps,
            checkpoint_bars=4, max_hold_bars=16,
        )
        candle_context: list[dict] = []
        context_start = max(0, i - 8)
        context_end = min(len(c15), i + 1 + max(horizons))
        for context_index in range(context_start, context_end):
            bar = c15[context_index]
            if context_index < i:
                role = "pre_signal"
            elif context_index == i:
                role = "signal"
            elif (
                tp1_details["outcome"] in {"SL", "TP"}
                and context_index - i > tp1_details["bars_to_exit"]
            ):
                role = "post_exit"
            else:
                role = "post_entry"
            candle_context.append({
                "timestamp": bar.timestamp,
                "role": role,
                "index_from_signal": context_index - i,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume,
            })
        trades.append(Trade(
            symbol, candidate.side, candidate.score, candidate.setup_type, candidate.reasons,
            signal_bar.timestamp, entry_bar.timestamp, entry, stop,
            targets[0], targets[1], targets[2],
            results[0][0], results[0][1], results[1][0], results[1][1],
            results[2][0], results[2][1], mae_pct, mfe_pct,
            stop_distance_pct=abs(entry - stop) / entry * 100,
            stop_gap=tp1_details["stop_gap"],
            stop_gap_excess_pct=tp1_details["stop_gap_excess_pct"],
            stop_reason=tp1_details["stop_reason"],
            same_bar_stop_target_collision=tp1_details["same_bar_stop_target_collision"],
            bars_to_exit=tp1_details["bars_to_exit"],
            exit_price=tp1_details["exit_price"],
            mae_before_exit_pct=mae_before_exit,
            mfe_before_exit_pct=mfe_before_exit,
            candle_context=candle_context,
            timeframe=candidate.timeframe,
            horizon_scenarios=horizon_scenarios,
            adaptive_exit_scenario=adaptive_exit,
        ))
        i += max_hold_bars + 1
    return trades




def simulate_super_risky_5m(
    symbol: str,
    c5: list[Candle],
    *,
    fee_bps: float = 6.0,
    slippage_bps: float = 3.0,
    max_hold_bars: int = 3,
    assumed_mmr: float | None = None,
    assumed_contract_max_leverage: int | None = None,
    break_even_trigger_r: float | None = None,
    no_progress_exit: bool = False,
) -> list[Trade]:
    """Research-only one-target super-risky scalper.

    Leverage remains unset by default. TheTrueTrade exposes raw MMR and
    notional-based max-leverage tiers, but MMR units and the user's intended
    position notional must be verified before producing a leverage estimate.
    """
    if fee_bps < 0 or slippage_bps < 0 or max_hold_bars != 3:
        raise ValueError("invalid super-risky research parameters")
    if break_even_trigger_r is not None and not 0.1 <= break_even_trigger_r <= 2.0:
        raise ValueError("break-even trigger must be between 0.1R and 2R")
    if break_even_trigger_r is not None and no_progress_exit:
        raise ValueError("choose one Super-Risky management experiment at a time")
    if len(c5) < 221:
        return []
    trades: list[Trade] = []
    i = 220
    round_trip_cost_bps = 2 * fee_bps + 2 * slippage_bps
    while i + 1 + max_hold_bars <= len(c5):
        decision_time = c5[i].timestamp + 300
        candidate = evaluate_super_risky_5m(
            c5[max(0, i - 299):i + 1],
            asof_timestamp=decision_time,
            maintenance_margin_rate=assumed_mmr,
            contract_max_leverage=assumed_contract_max_leverage,
            round_trip_cost_bps=round_trip_cost_bps,
        )
        if candidate is None:
            i += 1
            continue
        entry_bar = c5[i + 1]
        slip = slippage_bps / 10_000
        entry = entry_bar.open * (1 + slip if candidate.side == "LONG" else 1 - slip)
        initial_risk = abs(candidate.entry_reference - candidate.stop)
        if initial_risk <= 0 or abs(entry - candidate.entry_reference) > 0.20 * initial_risk:
            i += 1
            continue
        direction = 1 if candidate.side == "LONG" else -1
        risk = direction * (entry - candidate.stop)
        reward = direction * (candidate.target - entry)
        friction = entry * round_trip_cost_bps / 10_000
        if risk <= 0 or reward <= 0 or (reward - friction) / (risk + friction) < 1.0:
            i += 1
            continue
        if no_progress_exit:
            details = _simulate_adaptive_time_exit(
                c5, i + 1, candidate.side, entry, candidate.stop, candidate.target,
                fee_bps=fee_bps, slippage_bps=slippage_bps,
                checkpoint_bars=1, max_hold_bars=max_hold_bars,
                no_progress_r=0.25, adverse_close_r=0.25, required_mfe_r=0.5,
            )
        else:
            details = _simulate_target_details(
                c5, i + 1, candidate.side, entry, candidate.stop, candidate.target,
                fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
                break_even_trigger_r=break_even_trigger_r,
            )
        before_exit = c5[i + 1:i + 1 + details["bars_to_exit"]]
        # Excursion metrics must stop at the actual exit candle; never include
        # later bars after a closed trade.
        mae, mfe = _excursions(before_exit, candidate.side, entry)
        mae_exit, mfe_exit = mae, mfe
        net_margin_roi = (
            details["net_return_pct"] * candidate.leverage
            if candidate.leverage is not None else None
        )
        trades.append(Trade(
            symbol=symbol,
            side=candidate.side,
            score=1,
            setup_type=(
                candidate.setup_type + f"_BE{break_even_trigger_r:g}R_RESEARCH"
                if break_even_trigger_r is not None else
                candidate.setup_type + "_NO_PROGRESS_EXIT_RESEARCH"
                if no_progress_exit else candidate.setup_type
            ),
            reasons=candidate.reasons + ("hypothetical 0.5% MMR sensitivity; not a verified venue tier",) + (
                (f"paper-only break-even stop after a completed candle reaches +{break_even_trigger_r:g}R; effective next candle",)
                if break_even_trigger_r is not None else
                ("paper-only early exit after one completed candle without sufficient favorable progress",)
                if no_progress_exit else ()
            ),
            signal_time=c5[i].timestamp,
            entry_time=entry_bar.timestamp,
            entry=entry,
            stop=candidate.stop,
            tp1=candidate.target,
            tp2=candidate.target,
            tp3=candidate.target,
            tp1_outcome=details["outcome"],
            tp1_net_return_pct=details["net_return_pct"],
            tp2_outcome=details["outcome"],
            tp2_net_return_pct=details["net_return_pct"],
            tp3_outcome=details["outcome"],
            tp3_net_return_pct=details["net_return_pct"],
            mae_pct=mae,
            mfe_pct=mfe,
            stop_distance_pct=abs(entry - candidate.stop) / entry * 100,
            stop_gap=details.get("stop_gap", False),
            stop_gap_excess_pct=details.get("stop_gap_excess_pct", 0.0),
            same_bar_stop_target_collision=details.get("same_bar_stop_target_collision", False),
            bars_to_exit=details["bars_to_exit"],
            exit_price=details["exit_price"],
            mae_before_exit_pct=mae_exit,
            mfe_before_exit_pct=mfe_exit,
            stop_reason=details.get("stop_reason", details.get("reason", "")),
            candle_context=[
                {
                    "timestamp": bar.timestamp,
                    "role": "signal" if index == i else (
                        "entry" if index == i + 1 else "post_entry"
                    ),
                    "open": bar.open, "high": bar.high, "low": bar.low,
                    "close": bar.close, "volume": bar.volume,
                }
                for index, bar in enumerate(
                    c5[max(0, i - 2):i + 1 + details["bars_to_exit"]],
                    start=max(0, i - 2),
                )
            ],
            timeframe="5m",
            leverage=candidate.leverage,
            margin_roi_net_pct=net_margin_roi,
        ))
        i += max_hold_bars + 1
    return trades


def super_risky_metrics(trades: list[Trade]) -> dict:
    ordered = sorted(trades, key=lambda trade: trade.signal_time)
    core = _core_metrics(ordered)
    rois = [t.margin_roi_net_pct for t in ordered if t.margin_roi_net_pct is not None]
    tp = [t for t in ordered if t.tp1_outcome == "TP"]
    return {
        "signals": len(ordered),
        "longs": sum(t.side == "LONG" for t in ordered),
        "shorts": sum(t.side == "SHORT" for t in ordered),
        "single_target_outcomes": {
            "TP": len(tp),
            "SL": sum(t.tp1_outcome == "SL" for t in ordered),
            "TIME": sum(t.tp1_outcome == "TIME" for t in ordered),
            "CENSORED": sum(t.tp1_outcome == "CENSORED" for t in ordered),
            "BE": sum(t.tp1_outcome == "BE" for t in ordered),
            "EXIT": sum(t.tp1_outcome == "EXIT" for t in ordered),
        },
        "net_underlying_expectancy_pct": core["tp1_scenario"].get("net_expectancy_pct_per_trade"),
        "underlying_profit_factor": core["tp1_scenario"].get("profit_factor"),
        "underlying_metrics_status": core["tp1_scenario"].get("message", "ESTIMABLE"),
        "block_bootstrap_expectancy_ci_95": _block_bootstrap_expectancy_ci(ordered),
        "average_hypothetical_margin_roi_pct": round(sum(rois) / len(rois), 5) if rois else None,
        "median_hypothetical_margin_roi_pct": round(sorted(rois)[len(rois) // 2], 5) if rois else None,
        "signals_in_requested_12_to_25pct_margin_roi_band": sum(12 <= roi <= 25 for roi in rois),
        "leverage_distribution": {
            str(level): sum(t.leverage == level for t in ordered)
            for level in sorted({t.leverage for t in ordered})
        },
        "stop_diagnostics": _stop_diagnostics(ordered),
        "limitations": [
            "The 0.5% MMR and 50x contract cap are hypothetical sensitivity inputs, not verified TheTrueTrade tiers.",
            "Historical spread and funding are not modeled; fees and adverse slippage are modeled.",
            "The leverage ROI is a linear approximation and excludes liquidation/maintenance-margin dynamics.",
            "Single target only; the three legacy target columns are identical solely for shared report compatibility.",
            "Research-only; no live signal publishing or order execution."
        ],
    }


def simulate_5m_research(
    symbol: str, c5: list[Candle], c15: list[Candle], c30: list[Candle], c60: list[Candle],
    *, fee_bps: float = 6.0, slippage_bps: float = 3.0, max_hold_bars: int = 12,
) -> list[Trade]:
    """Isolated 5m impulse research; never contributes to production signals."""
    if fee_bps < 0 or slippage_bps < 0 or max_hold_bars < 1:
        raise ValueError("invalid backtest cost or holding parameters")
    if len(c5) < 221:
        return []
    t15 = [bar.timestamp for bar in c15]
    t30 = [bar.timestamp for bar in c30]
    t60 = [bar.timestamp for bar in c60]
    trades: list[Trade] = []
    i = 220
    # Only include entries with a complete forward holding window.
    while i + 1 + max_hold_bars <= len(c5):
        decision_time = c5[i].timestamp + 300

        def closed_tail(bars: list[Candle], timestamps: list[int], interval: int) -> list[Candle]:
            end = bisect_right(timestamps, decision_time - interval)
            return bars[max(0, end - 500):end]

        bias = _directional_bias(closed_tail(c60, t60, 3600))
        bias_source = "1h"
        if bias == "NEUTRAL":
            bias = _directional_bias(closed_tail(c30, t30, 1800))
            bias_source = "30m"
        if bias == "NEUTRAL":
            bias = _directional_bias(closed_tail(c15, t15, 900))
            bias_source = "15m"
        if bias == "NEUTRAL":
            i += 1
            continue

        candidate = evaluate_5m_impulse_research(c5[max(0, i - 299):i + 1], bias)
        if candidate is None:
            i += 1
            continue

        entry_bar = c5[i + 1]
        slip = slippage_bps / 10000
        entry = entry_bar.open * (1 + slip if candidate.side == "LONG" else 1 - slip)
        # Apply the same executable-entry rules as the production 15m/30m
        # backtest: preserve the structural stop/targets, reject stale next-bar
        # gaps, and include round-trip friction in the minimum net-R check.
        levels = _executable_backtest_levels(
            candidate, entry, fee_bps=fee_bps, slippage_bps=slippage_bps
        )
        if levels is None:
            i += 1
            continue
        stop, targets = levels

        details = _simulate_target_details(
            c5, i + 1, candidate.side, entry, stop, targets[0],
            fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
        )
        results = [
            (details["outcome"], details["net_return_pct"]),
            _simulate_target(
                c5, i + 1, candidate.side, entry, stop, targets[1],
                fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
            ),
            _simulate_target(
                c5, i + 1, candidate.side, entry, stop, targets[2],
                fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
            ),
        ]
        window = c5[i + 1:min(len(c5), i + 1 + max_hold_bars)]
        before_exit = c5[i + 1:i + 1 + details["bars_to_exit"]]
        mae, mfe = _excursions(window, candidate.side, entry)
        mae_exit, mfe_exit = _excursions(before_exit, candidate.side, entry)
        reasons = (*candidate.reasons, f"higher-timeframe bias source: {bias_source}")
        trades.append(Trade(
            symbol, candidate.side, candidate.score, candidate.setup_type, reasons,
            c5[i].timestamp, entry_bar.timestamp, entry, stop,
            targets[0], targets[1], targets[2],
            results[0][0], results[0][1], results[1][0], results[1][1],
            results[2][0], results[2][1], mae, mfe,
            stop_distance_pct=abs(entry - stop) / entry * 100,
            stop_gap=details["stop_gap"],
            stop_gap_excess_pct=details["stop_gap_excess_pct"],
            same_bar_stop_target_collision=details["same_bar_stop_target_collision"],
            bars_to_exit=details["bars_to_exit"],
            exit_price=details["exit_price"],
            mae_before_exit_pct=mae_exit,
            mfe_before_exit_pct=mfe_exit,
            timeframe=candidate.timeframe,
        ))
        i += max_hold_bars + 1
    return trades


def simulate_structure_pullback_research(
    symbol: str, c15: list[Candle], c30: list[Candle], c60: list[Candle],
    *, fee_bps: float = 6.0, slippage_bps: float = 3.0, max_hold_bars: int = 4,
) -> list[Trade]:
    """Isolated 15m BOS/retest research; does not contribute to production signals."""
    if fee_bps < 0 or slippage_bps < 0 or max_hold_bars < 1:
        raise ValueError("invalid backtest cost or holding parameters")
    # Align with production's minimum 200 fully closed 1h candles.
    if len(c15) < 801:
        return []
    timestamps30 = [bar.timestamp for bar in c30]
    timestamps60 = [bar.timestamp for bar in c60]
    trades: list[Trade] = []
    i = 800
    while i + 1 + max_hold_bars <= len(c15):
        decision_time = c15[i].timestamp + 900
        available30 = closed_asof(
            c30, "30", decision_time,
            timestamps=timestamps30, max_bars=500,
        ) if c30 else []
        available60 = closed_asof(
            c60, "60", decision_time,
            timestamps=timestamps60, max_bars=500,
        )
        # Bound all repeated decision inputs to avoid quadratic history validation.
        c15_window = c15[max(0, i + 1 - 500):i + 1]
        bias = _directional_bias(available60)
        bias_source = "1h"
        if bias == "NEUTRAL" and available30:
            bias = _directional_bias(available30)
            bias_source = "30m"
        if bias == "NEUTRAL":
            bias = _directional_bias(c15_window)
            bias_source = "15m"
        if bias == "NEUTRAL":
            i += 1
            continue
        candidate = evaluate_structure_pullback_research(
            c15_window, bias, timeframe="15m"
        )
        if candidate is None:
            i += 1
            continue

        entry_bar = c15[i + 1]
        slip = slippage_bps / 10000
        entry = entry_bar.open * (1 + slip if candidate.side == "LONG" else 1 - slip)
        levels = _executable_backtest_levels(
            candidate, entry, fee_bps=fee_bps, slippage_bps=slippage_bps
        )
        if levels is None:
            i += 1
            continue
        stop, targets = levels

        details = _simulate_target_details(
            c15, i + 1, candidate.side, entry, stop, targets[0],
            fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
        )
        results = [
            (details["outcome"], details["net_return_pct"]),
            _simulate_target(
                c15, i + 1, candidate.side, entry, stop, targets[1],
                fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
            ),
            _simulate_target(
                c15, i + 1, candidate.side, entry, stop, targets[2],
                fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
            ),
        ]
        window = c15[i + 1:min(len(c15), i + 1 + max_hold_bars)]
        before_exit = c15[i + 1:i + 1 + details["bars_to_exit"]]
        mae, mfe = _excursions(window, candidate.side, entry)
        mae_exit, mfe_exit = _excursions(before_exit, candidate.side, entry)
        reasons = (*candidate.reasons, f"higher-timeframe bias source: {bias_source}")
        candle_context = [
            {
                "timestamp": bar.timestamp,
                "role": (
                    "pre_signal" if index < i else
                    "signal" if index == i else
                    "post_exit" if details["outcome"] in {"SL", "TP"}
                    and index - i > details["bars_to_exit"] else "post_entry"
                ),
                "index_from_signal": index - i,
                "open": bar.open,
                "high": bar.high,
                "low": bar.low,
                "close": bar.close,
                "volume": bar.volume,
            }
            for index, bar in enumerate(
                c15[max(0, i - 8):min(len(c15), i + 1 + max_hold_bars)],
                start=max(0, i - 8),
            )
        ]
        trades.append(Trade(
            symbol, candidate.side, candidate.score, candidate.setup_type, reasons,
            c15[i].timestamp, entry_bar.timestamp, entry, stop,
            targets[0], targets[1], targets[2],
            results[0][0], results[0][1], results[1][0], results[1][1],
            results[2][0], results[2][1], mae, mfe,
            stop_distance_pct=abs(entry - stop) / entry * 100,
            stop_gap=details["stop_gap"],
            stop_gap_excess_pct=details["stop_gap_excess_pct"],
            same_bar_stop_target_collision=details["same_bar_stop_target_collision"],
            bars_to_exit=details["bars_to_exit"],
            exit_price=details["exit_price"],
            mae_before_exit_pct=mae_exit,
            mfe_before_exit_pct=mfe_exit,
            candle_context=candle_context,
            timeframe=candidate.timeframe,
        ))
        i += max_hold_bars + 1
    return trades





def simulate_range_rejection_research(
    symbol: str, c15: list[Candle], *,
    fee_bps: float = 6.0, slippage_bps: float = 3.0, max_hold_bars: int = 4,
    rejection_counts: dict[str, int] | None = None,
) -> list[Trade]:
    """Isolated range-edge rejection backtest; never contributes to live signals."""
    if fee_bps < 0 or slippage_bps < 0 or max_hold_bars < 1:
        raise ValueError("invalid backtest cost or holding parameters")
    if len(c15) < 220 or not _valid_series(c15):
        return []
    trades: list[Trade] = []
    i = 219
    while i + 1 + max_hold_bars <= len(c15):
        window = c15[max(0, i + 1 - 500):i + 1]
        diagnostics: list[str] = []
        candidate = evaluate_range_edge_rejection_research(
            window, timeframe="15m", diagnostics=diagnostics,
        )
        if rejection_counts is not None:
            rejection_counts["EVALUATIONS"] = rejection_counts.get("EVALUATIONS", 0) + 1
            if candidate is None:
                for reason in diagnostics:
                    rejection_counts[reason] = rejection_counts.get(reason, 0) + 1
            else:
                rejection_counts["VALID_CANDIDATE"] = rejection_counts.get("VALID_CANDIDATE", 0) + 1
        if candidate is None:
            i += 1
            continue

        entry_bar = c15[i + 1]
        slip = slippage_bps / 10000
        entry = entry_bar.open * (1 + slip if candidate.side == "LONG" else 1 - slip)
        levels = _executable_backtest_levels(
            candidate, entry, fee_bps=fee_bps, slippage_bps=slippage_bps,
        )
        if levels is None:
            if rejection_counts is not None:
                rejection_counts["ENTRY_OR_NET_COST_REJECTED"] = rejection_counts.get("ENTRY_OR_NET_COST_REJECTED", 0) + 1
            i += 1
            continue
        stop, targets = levels
        details = _simulate_target_details(
            c15, i + 1, candidate.side, entry, stop, targets[0],
            fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
        )
        results = [
            (details["outcome"], details["net_return_pct"]),
            _simulate_target(
                c15, i + 1, candidate.side, entry, stop, targets[1],
                fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
            ),
            _simulate_target(
                c15, i + 1, candidate.side, entry, stop, targets[2],
                fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=max_hold_bars,
            ),
        ]
        window_after_entry = c15[i + 1:min(len(c15), i + 1 + max_hold_bars)]
        before_exit = c15[i + 1:i + 1 + details["bars_to_exit"]]
        mae, mfe = _excursions(window_after_entry, candidate.side, entry)
        mae_exit, mfe_exit = _excursions(before_exit, candidate.side, entry)
        trades.append(Trade(
            symbol, candidate.side, candidate.score, candidate.setup_type, candidate.reasons,
            c15[i].timestamp, entry_bar.timestamp, entry, stop,
            targets[0], targets[1], targets[2],
            results[0][0], results[0][1], results[1][0], results[1][1],
            results[2][0], results[2][1], mae, mfe,
            stop_distance_pct=abs(entry - stop) / entry * 100,
            stop_gap=details["stop_gap"],
            stop_gap_excess_pct=details["stop_gap_excess_pct"],
            same_bar_stop_target_collision=details["same_bar_stop_target_collision"],
            bars_to_exit=details["bars_to_exit"],
            exit_price=details["exit_price"],
            mae_before_exit_pct=mae_exit,
            mfe_before_exit_pct=mfe_exit,
            timeframe=candidate.timeframe,
        ))
        i += max_hold_bars + 1
    return trades


def _target_metrics(trades: list[Trade], target: int) -> dict:
    outcomes = [getattr(t, f"tp{target}_outcome") for t in trades]
    returns = [getattr(t, f"tp{target}_net_return_pct") for t in trades]
    if not trades:
        return {"trades": 0, "message": "No qualifying signals; target performance is not estimable."}
    winners = [value for value in returns if value > 0]
    losers = [value for value in returns if value <= 0]
    gross_profit = sum(winners)
    gross_loss = abs(sum(losers))
    equity = peak = 1.0
    max_dd = 0.0
    for value in returns:
        equity *= 1.0 + value / 100.0
        peak = max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak * 100.0)
    return {
        "trades": len(trades),
        "tp_hit_count": outcomes.count("TP"),
        "stop_count": outcomes.count("SL"),
        "timeout_count": outcomes.count("TIME"),
        "target_hit_rate_pct": round(100 * outcomes.count("TP") / len(trades), 2),
        # A profitable TIME exit is a win even if the named target was not touched.
        "win_rate_pct": round(100 * sum(value > 0 for value in returns) / len(returns), 2),
        "loss_rate_pct": round(100 * sum(value < 0 for value in returns) / len(returns), 2),
        "net_expectancy_pct_per_trade": round(sum(returns) / len(returns), 4),
        "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss else None,
        "max_drawdown_pct": round(max_dd, 3),
        "drawdown_is_sequential_trade_proxy": True,
    }


def _group_metrics(trades: list[Trade], group_key: str) -> dict:
    groups: dict[str, list[Trade]] = {}
    for trade in trades:
        key = str(getattr(trade, group_key))
        groups.setdefault(key, []).append(trade)
    return {
        key: {
            "signals": len(group),
            "tp1": _target_metrics(group, 1),
            "tp2": _target_metrics(group, 2),
            "tp3": _target_metrics(group, 3),
        }
        for key, group in sorted(groups.items())
    }


def _block_bootstrap_expectancy_ci(
    trades: list[Trade], *, replicates: int = 1000, block_days: int = 7,
    seed: int = 20261223,
) -> dict:
    """Moving-block bootstrap of net expectancy, preserving nearby calendar-day clusters."""
    if replicates < 100 or block_days < 1:
        raise ValueError("bootstrap requires at least 100 replicates and a positive block length")
    if len(trades) < 30:
        return {
            "status": "INSUFFICIENT_SAMPLE",
            "trades": len(trades),
            "minimum_trades": 30,
            "method": "seven-day moving-block bootstrap of chronological net trade returns",
        }

    ordered = sorted(trades, key=lambda trade: (trade.signal_time, trade.symbol))
    first_day = ordered[0].signal_time // 86400
    last_day = ordered[-1].signal_time // 86400
    day_count = last_day - first_day + 1
    if day_count < 2:
        return {
            "status": "INSUFFICIENT_TIME_SPAN",
            "trades": len(ordered),
            "calendar_days": day_count,
            "method": "seven-day moving-block bootstrap of chronological net trade returns",
        }

    by_day: dict[int, list[float]] = {}
    for trade in ordered:
        by_day.setdefault(trade.signal_time // 86400, []).append(
            float(trade.tp1_net_return_pct)
        )
    daily = [by_day.get(first_day + offset, []) for offset in range(day_count)]
    rng = random.Random(seed)
    block_length = min(block_days, day_count)
    estimates: list[float] = []
    sample_size = len(ordered)

    for _ in range(replicates):
        sampled: list[float] = []
        while len(sampled) < sample_size:
            start = rng.randrange(day_count)
            for offset in range(block_length):
                sampled.extend(daily[(start + offset) % day_count])
                if len(sampled) >= sample_size:
                    break
        estimates.append(sum(sampled[:sample_size]) / sample_size)

    estimates.sort()
    lower = estimates[int(0.025 * (replicates - 1))]
    upper = estimates[int(0.975 * (replicates - 1))]
    return {
        "status": "OK",
        "trades": sample_size,
        "calendar_days": day_count,
        "replicates": replicates,
        "block_days": block_length,
        "net_expectancy_ci_95_pct": [round(lower, 5), round(upper, 5)],
        "point_estimate_pct": round(
            sum(float(trade.tp1_net_return_pct) for trade in ordered) / sample_size, 5
        ),
        "seed": seed,
        "method": "circular seven-day moving-block bootstrap; resamples chronological calendar-day blocks and preserves same-day cross-symbol clusters",
        "interpretation": "Descriptive uncertainty interval; does not correct for strategy selection, universe survivorship, omitted funding, or unmodeled portfolio concurrency.",
    }


def _core_metrics(trades: list[Trade]) -> dict:
    return {
        "signals": len(trades),
        "longs": sum(t.side == "LONG" for t in trades),
        "shorts": sum(t.side == "SHORT" for t in trades),
        "excursions": {
            "mean_mae_pct": round(sum(t.mae_pct for t in trades) / len(trades), 5) if trades else None,
            "median_mae_pct": round(sorted(t.mae_pct for t in trades)[len(trades) // 2], 5) if trades else None,
            "mean_mfe_pct": round(sum(t.mfe_pct for t in trades) / len(trades), 5) if trades else None,
            "median_mfe_pct": round(sorted(t.mfe_pct for t in trades)[len(trades) // 2], 5) if trades else None,
            "mfe_at_least_1r_count": sum(
                t.mfe_pct >= abs(t.entry - t.stop) / t.entry * 100 for t in trades
            ),
        },
        "tp1_scenario": _target_metrics(trades, 1),
        "tp2_scenario": _target_metrics(trades, 2),
        "tp3_scenario": _target_metrics(trades, 3),
    }



def _chronological_segments(trades: list[Trade], folds: int = 3) -> dict:
    """Describe performance in equal-duration chronological slices.

    These are stability diagnostics for a frozen rule, not train/test OOS folds:
    no parameters are fitted on any segment. Empty and low-count slices remain
    visible rather than being silently dropped.
    """
    if folds < 2:
        raise ValueError("at least two chronological segments are required")
    if not trades:
        return {
            "method": "equal_duration_calendar_slices_frozen_parameters",
            "trade_count": 0,
            "segments": [
                {"segment": index + 1, "signals": 0, "tp1": _target_metrics([], 1),
                 "tp2": _target_metrics([], 2), "tp3": _target_metrics([], 3)}
                for index in range(folds)
            ],
        }

    ordered = sorted(trades, key=lambda trade: (trade.signal_time, trade.symbol))
    first_time = min(trade.signal_time for trade in ordered)
    last_time = max(trade.signal_time for trade in ordered)
    span = max(1, last_time - first_time + 1)
    buckets: list[list[Trade]] = [[] for _ in range(folds)]
    for trade in ordered:
        index = min(folds - 1, int((trade.signal_time - first_time) * folds / span))
        buckets[index].append(trade)

    segments = []
    for index, bucket in enumerate(buckets):
        segments.append({
            "segment": index + 1,
            "start_signal_time": min((trade.signal_time for trade in bucket), default=None),
            "end_signal_time": max((trade.signal_time for trade in bucket), default=None),
            "signals": len(bucket),
            "censored_tp1": sum(trade.tp1_outcome == "CENSORED" for trade in bucket),
            "tp1": _target_metrics(bucket, 1),
            "tp2": _target_metrics(bucket, 2),
            "tp3": _target_metrics(bucket, 3),
        })
    return {
        "method": "equal_duration_calendar_slices_frozen_parameters",
        "trade_count": len(ordered),
        "segments": segments,
    }


def _asset_group(symbol: str) -> str:
    """Classify a venue symbol after removing common contract and quote suffixes."""
    base = symbol.upper().strip()
    for suffix in ("-PERP", "_PERP", "/PERP", "-SWAP", "_SWAP", "/SWAP"):
        if base.endswith(suffix):
            base = base[:-len(suffix)]
            break
    base = base.replace("/", "").replace("-", "").replace("_", "")
    for quote in ("USDT", "USDC", "USD"):
        if base.endswith(quote):
            base = base[:-len(quote)]
            break

    memes = {
        "PEPE", "1000PEPE", "DOGE", "SHIB", "BONK", "WIF", "FLOKI",
        "NOT", "BOME", "MEME", "BRETT", "POPCAT", "NEIRO", "TURBO",
        "1000SATS", "1000BONK", "1000FLOKI", "1000SHIB",
    }
    if base in {"XAU", "XAUT", "PAXG"}:
        return "GOLD"
    if base == "XAG":
        return "SILVER"
    if base in {"BTC", "ETH"}:
        return "MAJOR"
    if base in memes:
        return "MEMECOIN"
    return "ALTCOIN"

def _confirmed_structure_bias(
    candles: list[Candle], index: int, *, left: int = 2, right: int = 2, lookback: int = 160
) -> str:
    """Causal HH/HL vs LH/LL trend from pivots confirmed by the requested index."""
    if index >= len(candles):
        index = len(candles) - 1
    if index < left + right + 3:
        return "NEUTRAL"
    start = max(left, index - lookback)
    highs: list[float] = []
    lows: list[float] = []
    # A pivot is visible only after its full right-hand confirmation window.
    for pivot in range(start, index - right + 1):
        high = candles[pivot].high
        low = candles[pivot].low
        left_bars = candles[pivot - left:pivot]
        right_bars = candles[pivot + 1:pivot + right + 1]
        if len(left_bars) != left or len(right_bars) != right:
            continue
        if all(high > bar.high for bar in (*left_bars, *right_bars)):
            highs.append(high)
        if all(low < bar.low for bar in (*left_bars, *right_bars)):
            lows.append(low)
    if len(highs) < 2 or len(lows) < 2:
        return "NEUTRAL"
    higher_highs = highs[-1] > highs[-2]
    higher_lows = lows[-1] > lows[-2]
    lower_highs = highs[-1] < highs[-2]
    lower_lows = lows[-1] < lows[-2]
    if higher_highs and higher_lows:
        return "UP"
    if lower_highs and lower_lows:
        return "DOWN"
    return "NEUTRAL"


def _score_trend_predictions(predictions: list[str], labels: list[str]) -> dict:
    def score(indices: list[int]) -> dict:
        if not indices:
            return {"samples": 0, "coverage_pct": None, "directional_accuracy_pct": None}
        directional = [i for i in indices if predictions[i] != "NEUTRAL"]
        correct = sum(predictions[i] == labels[i] for i in directional)
        return {
            "samples": len(indices),
            "coverage_pct": round(100 * len(directional) / len(indices), 2),
            "directional_accuracy_pct": round(100 * correct / len(directional), 2) if directional else None,
        }
    split = int(len(labels) * 0.70)
    return {
        "all": score(list(range(len(labels)))),
        "in_sample": score(list(range(split))),
        "out_of_sample": score(list(range(split, len(labels)))),
    }


def _trend_detection_metrics(candles: list[Candle], horizon_bars: int = 4) -> dict:
    # Predictions use only candles available at index i; future bars are labels only.
    if len(candles) < 205 + horizon_bars:
        return {"samples": 0, "message": "Insufficient 1h history for trend validation."}
    predictions = {"EMA": [], "STRUCTURE": [], "CONSENSUS": []}
    labels: list[str] = []
    for i in range(200, len(candles) - horizon_bars):
        history = [c.close for c in candles[max(0, i - 499):i + 1]]
        fast, slow, close = ema(history, 50), ema(history, 200), candles[i].close
        ema_bias = "UP" if fast > slow and close > fast else (
            "DOWN" if fast < slow and close < fast else "NEUTRAL"
        )
        structure_bias = _confirmed_structure_bias(candles, i)
        consensus = ema_bias if ema_bias == structure_bias else "NEUTRAL"
        future_return = (candles[i + horizon_bars].close / close - 1) * 100
        actual = "UP" if future_return > 0.15 else (
            "DOWN" if future_return < -0.15 else "NEUTRAL"
        )
        predictions["EMA"].append(ema_bias)
        predictions["STRUCTURE"].append(structure_bias)
        predictions["CONSENSUS"].append(consensus)
        labels.append(actual)
    classifiers = {
        name: _score_trend_predictions(values, labels)
        for name, values in predictions.items()
    }
    ema_values = predictions["EMA"]
    ema_all = classifiers["EMA"]["all"]
    return {
        "samples": len(labels),
        "horizon": f"next {horizon_bars} closed 1h candles ({horizon_bars} hours)",
        "neutral_deadband_pct": 0.15,
        "coverage_pct": ema_all["coverage_pct"],
        "directional_accuracy_pct": ema_all["directional_accuracy_pct"],
        "predicted_up": ema_values.count("UP"),
        "predicted_down": ema_values.count("DOWN"),
        "predicted_neutral": ema_values.count("NEUTRAL"),
        "actual_up": labels.count("UP"),
        "actual_down": labels.count("DOWN"),
        "actual_neutral": labels.count("NEUTRAL"),
        "classifiers": classifiers,
    }


def _trend_report_by_group(items: dict[str, list[Candle]]) -> dict:
    grouped: dict[str, list[dict]] = {}
    for symbol, candles in items.items():
        grouped.setdefault(_asset_group(symbol), []).append({
            "symbol": symbol, **_trend_detection_metrics(candles)
        })
    result = {}
    for group, reports in grouped.items():
        valid = [r for r in reports if r.get("samples", 0) > 0]
        samples = sum(r["samples"] for r in valid)
        directional = sum(round(r["samples"] * r["coverage_pct"] / 100) for r in valid)
        correct = sum(round(
            r["samples"] * r["coverage_pct"] / 100
            * (r["directional_accuracy_pct"] or 0) / 100
        ) for r in valid)
        classifier_groups = {}
        for classifier in ("EMA", "STRUCTURE", "CONSENSUS"):
            classifier_groups[classifier] = {}
            for period in ("all", "in_sample", "out_of_sample"):
                reports_with = [
                    r["classifiers"][classifier][period]
                    for r in valid if classifier in r.get("classifiers", {})
                ]
                n = sum(x["samples"] for x in reports_with)
                covered = sum(
                    round(x["samples"] * (x["coverage_pct"] or 0) / 100)
                    for x in reports_with
                )
                hits = sum(
                    round(
                        x["samples"] * (x["coverage_pct"] or 0) / 100
                        * (x["directional_accuracy_pct"] or 0) / 100
                    )
                    for x in reports_with
                )
                classifier_groups[classifier][period] = {
                    "samples": n,
                    "coverage_pct": round(100 * covered / n, 2) if n else None,
                    "directional_accuracy_pct": round(100 * hits / covered, 2) if covered else None,
                }
        result[group] = {
            "symbols": reports,
            "combined_samples": samples,
            "combined_directional_coverage_pct": round(100 * directional / samples, 2) if samples else None,
            "combined_directional_accuracy_pct": round(100 * correct / directional, 2) if directional else None,
            "classifiers": classifier_groups,
        }
    return result


def _stop_diagnostics(trades: list[Trade]) -> dict:
    stopped = [t for t in trades if t.tp1_outcome == "SL"]
    if not stopped:
        return {"stops": 0, "message": "No stop-loss exits in this sample."}

    def summarize(items: list[Trade]) -> dict:
        count = len(items)
        return {
            "stops": count,
            "gap_stops": sum(t.stop_gap for t in items),
            "same_bar_stop_target_collisions": sum(t.same_bar_stop_target_collision for t in items),
            "stop_reason_counts": {
                reason: sum(t.stop_reason == reason for t in items)
                for reason in (
                    "GAP_AND_SAME_BAR_COLLISION", "GAP_STOP",
                    "SAME_BAR_STOP_TARGET_COLLISION", "PLAIN_STOP_TOUCH",
                )
            },
            "plain_stop_touches": sum(
                not t.stop_gap and not t.same_bar_stop_target_collision for t in items
            ),
            "mean_stop_distance_pct": round(sum(t.stop_distance_pct for t in items) / count, 4),
            "mean_gap_excess_pct": round(sum(t.stop_gap_excess_pct for t in items) / count, 4),
            "mean_mae_before_exit_pct": round(sum(t.mae_before_exit_pct for t in items) / count, 4),
            "mean_mfe_before_exit_pct": round(sum(t.mfe_before_exit_pct for t in items) / count, 4),
            "favorable_move_at_least_half_r_before_stop": sum(
                t.mfe_before_exit_pct >= 0.5 * t.stop_distance_pct for t in items
            ),
            "mean_bars_to_exit": round(sum(t.bars_to_exit for t in items) / count, 2),
        }

    def grouped(key: str) -> dict:
        groups: dict[str, list[Trade]] = {}
        for trade in stopped:
            groups.setdefault(str(getattr(trade, key)), []).append(trade)
        return {name: summarize(items) for name, items in sorted(groups.items())}

    return {
        **summarize(stopped),
        "by_setup_type": grouped("setup_type"),
        "by_direction": grouped("side"),
        "by_symbol": grouped("symbol"),
        "classification_note": (
            "Same-bar collisions are ambiguous with OHLC candles and are conservatively counted as stops; "
            "gap stops fill at the worse bar open. Plain touches are distinct from these cases."
        ),
    }



def _timeout_classification(trade: Trade) -> str:
    """Research-only label for why a TP1 scenario reached its time limit.

    Thresholds are expressed in initial-risk units (R); they diagnose the
    sample and do not alter production exits or stop placement.
    """
    if trade.tp1_outcome != "TIME":
        return "NOT_A_TIMEOUT"
    risk_pct = trade.stop_distance_pct or (
        abs(trade.entry - trade.stop) / trade.entry * 100 if trade.entry > 0 else 0.0
    )
    if trade.tp1_net_return_pct > 0:
        return "PROFITABLE_TIMEOUT"
    if risk_pct <= 0:
        return "UNCLASSIFIED_MISSING_RISK"
    mae_r = trade.mae_before_exit_pct / risk_pct
    mfe_r = trade.mfe_before_exit_pct / risk_pct
    if mae_r >= 0.5 and mfe_r < 0.25:
        return "ADVERSE_PRESSURE_NO_FOLLOW_THROUGH"
    if mfe_r >= 0.5:
        return "PARTIAL_FAVORABLE_PROGRESS"
    if mfe_r < 0.25 and mae_r < 0.5:
        return "NO_FOLLOW_THROUGH"
    return "MIXED_PRICE_ACTION"


def _timeout_diagnostics(trades: list[Trade]) -> dict:
    timed_out = [trade for trade in trades if trade.tp1_outcome == "TIME"]
    if not timed_out:
        return {
            "timeouts": 0,
            "message": "No time-based exits in this sample.",
            "classification_thresholds_r": {
                "adverse_pressure_mae_at_least": 0.5,
                "adverse_pressure_mfe_below": 0.25,
                "no_follow_through_mfe_below": 0.25,
                "no_follow_through_mae_below": 0.5,
                "partial_progress_mfe_at_least": 0.5,
            },
            "by_classification": {},
        }
    groups: dict[str, list[Trade]] = {}
    for trade in timed_out:
        groups.setdefault(_timeout_classification(trade), []).append(trade)
    by_classification = {}
    for name, items in sorted(groups.items()):
        count = len(items)
        by_classification[name] = {
            "trades": count,
            "share_pct": round(100 * count / len(timed_out), 2),
            "profitable_count": sum(t.tp1_net_return_pct > 0 for t in items),
            "mean_net_return_pct": round(
                sum(t.tp1_net_return_pct for t in items) / count, 4
            ),
            "mean_mae_before_exit_pct": round(
                sum(t.mae_before_exit_pct for t in items) / count, 5
            ),
            "mean_mfe_before_exit_pct": round(
                sum(t.mfe_before_exit_pct for t in items) / count, 5
            ),
            "symbols": sorted({t.symbol for t in items}),
            "directions": sorted({t.side for t in items}),
            "timeframes": sorted({t.timeframe for t in items}),
        }
    return {
        "timeouts": len(timed_out),
        "message": (
            "Diagnostic labels only; they do not change live exits. "
            "R is initial entry-to-stop distance. A profitable TIME is not "
            "classified as a loss or as a TP target hit."
        ),
        "classification_thresholds_r": {
            "adverse_pressure_mae_at_least": 0.5,
            "adverse_pressure_mfe_below": 0.25,
            "no_follow_through_mfe_below": 0.25,
            "no_follow_through_mae_below": 0.5,
            "partial_progress_mfe_at_least": 0.5,
        },
        "by_classification": by_classification,
    }


def _horizon_target_metrics(trades: list[Trade], horizon: str, target: int) -> dict:
    candidates = [
        (trade, trade.horizon_scenarios.get(horizon, {}).get(f"tp{target}"))
        for trade in trades
    ]
    candidates = [(trade, item) for trade, item in candidates if item is not None]
    if not candidates:
        return {"trades": 0, "candidate_trades": 0, "message": "No holding-horizon research observations."}

    # A longer holding scenario must not count overlapping positions in the
    # same symbol as independent sequential trades. Filter each target/horizon
    # independently using its actual simulated exit time. All these scenarios
    # use the 15m execution candles from simulate_symbol.
    selected = []
    last_exit_by_symbol: dict[str, int] = {}
    overlap_skipped = 0
    for trade, item in sorted(candidates, key=lambda pair: (pair[0].entry_time, pair[0].symbol)):
        previous_exit = last_exit_by_symbol.get(trade.symbol)
        if previous_exit is not None and trade.entry_time < previous_exit:
            overlap_skipped += 1
            continue
        selected.append(item)
        bars_held = max(1, int(item.get("bars_to_exit", int(horizon))))
        last_exit_by_symbol[trade.symbol] = trade.entry_time + bars_held * 900

    scenarios = selected
    outcomes = [item["outcome"] for item in scenarios]
    returns = [item["net_return_pct"] for item in scenarios]
    winners = [value for value in returns if value > 0]
    losers = [value for value in returns if value <= 0]
    equity = peak = 1.0
    max_dd = 0.0
    for value in returns:
        equity *= 1.0 + value / 100.0
        peak = max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak * 100.0)
    return {
        "trades": len(scenarios),
        "candidate_trades": len(candidates),
        "overlap_skipped_count": overlap_skipped,
        "overlap_policy": "non-overlapping per symbol; each target/horizon is filtered independently",
        "tp_hit_count": outcomes.count("TP"),
        "stop_count": outcomes.count("SL"),
        "timeout_count": outcomes.count("TIME"),
        "target_hit_rate_pct": round(100 * outcomes.count("TP") / len(scenarios), 2),
        "win_rate_pct": round(100 * sum(value > 0 for value in returns) / len(returns), 2),
        "loss_rate_pct": round(100 * sum(value < 0 for value in returns) / len(returns), 2),
        "net_expectancy_pct_per_trade": round(sum(returns) / len(returns), 4),
        "profit_factor": round(sum(winners) / abs(sum(losers)), 3) if losers and sum(losers) else None,
        "max_drawdown_pct": round(max_dd, 3),
        "drawdown_is_sequential_trade_proxy": True,
    }


def _holding_horizon_research(trades: list[Trade]) -> dict:
    horizons = sorted({h for trade in trades for h in trade.horizon_scenarios}, key=int)
    return {
        horizon: {
            f"tp{target}": _horizon_target_metrics(trades, horizon, target)
            for target in (1, 2, 3)
        }
        for horizon in horizons
    }


def _fixed_r_target_metrics(
    trades: list[Trade], *, horizon: int, target_r: float,
    fee_bps: float = 6.0, slippage_bps: float = 3.0,
) -> dict:
    candidates = []
    for trade in sorted(trades, key=lambda item: (item.entry_time, item.symbol)):
        risk = abs(trade.entry - trade.stop)
        if risk <= 0 or trade.side not in {"LONG", "SHORT"}:
            continue
        direction = 1 if trade.side == "LONG" else -1
        target = trade.entry + direction * target_r * risk
        # Use every post-signal candle, including bars after the baseline exit:
        # alternative target scenarios must not inherit the baseline's censoring.
        rows = [
            row for row in trade.candle_context
            if row.get("role") in {"post_entry", "post_exit"}
        ]
        bars = [
            Candle(
                timestamp=int(row["timestamp"]), open=float(row["open"]),
                high=float(row["high"]), low=float(row["low"]),
                close=float(row["close"]), volume=float(row.get("volume", 0)),
            )
            for row in rows[:horizon]
        ]
        if not bars:
            continue
        details = _simulate_target_details(
            bars, 0, trade.side, trade.entry, trade.stop, target,
            fee_bps=fee_bps, slippage_bps=slippage_bps, max_hold_bars=horizon,
        )
        candidates.append((trade, details))

    # As with TP horizon comparisons, do not treat same-symbol overlapping
    # fixed-R outcomes as independent sequential positions.
    selected = []
    last_exit_by_symbol: dict[str, int] = {}
    overlap_skipped = 0
    for trade, item in candidates:
        previous_exit = last_exit_by_symbol.get(trade.symbol)
        if previous_exit is not None and trade.entry_time < previous_exit:
            overlap_skipped += 1
            continue
        selected.append(item)
        bars_held = max(1, int(item.get("bars_to_exit", horizon)))
        last_exit_by_symbol[trade.symbol] = trade.entry_time + bars_held * 900

    scenarios = selected
    complete = [item for item in scenarios if item["outcome"] != "CENSORED"]
    if not complete:
        return {
            "trades": 0, "candidate_trades": len(candidates),
            "overlap_skipped_count": overlap_skipped,
            "censored_count": len(scenarios),
            "message": "No complete fixed-R target observations.",
        }
    returns = [float(item["net_return_pct"]) for item in complete]
    winners = [value for value in returns if value > 0]
    losers = [value for value in returns if value < 0]
    equity = peak = 1.0
    max_dd = 0.0
    for value in returns:
        equity *= 1.0 + value / 100.0
        peak = max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak * 100.0)
    outcomes = [item["outcome"] for item in complete]
    return {
        "trades": len(complete),
        "candidate_trades": len(candidates),
        "overlap_skipped_count": overlap_skipped,
        "overlap_policy": "non-overlapping per symbol; fixed-R target scenarios filtered independently",
        "censored_count": len(scenarios) - len(complete),
        "tp_hit_count": outcomes.count("TP"),
        "stop_count": outcomes.count("SL"),
        "timeout_count": outcomes.count("TIME"),
        "target_hit_rate_pct": round(100 * outcomes.count("TP") / len(complete), 2),
        "net_expectancy_pct_per_trade": round(sum(returns) / len(returns), 4),
        "profit_factor": round(sum(winners) / abs(sum(losers)), 3) if losers and sum(losers) else None,
        "max_drawdown_pct": round(max_dd, 3),
        "drawdown_is_sequential_trade_proxy": True,
    }


def _fixed_r_target_research(
    trades: list[Trade], *, horizons: tuple[int, ...] = (4, 8, 12, 16),
    target_rs: tuple[float, ...] = (0.5, 0.65, 0.75, 1.0, 1.25, 1.5),
) -> dict:
    return {
        "status": "RESEARCH_ONLY_NOT_LIVE",
        "method": (
            "Independent full-exit fixed-R target scenarios; next-bar entry uses the "
            "recorded executable fill; stop-first OHLC handling; 6 bps fee and 3 bps "
            "adverse exit slippage per side; no partial exits or portfolio concurrency."
        ),
        "scenarios": {
            str(horizon): {
                str(target_r): _fixed_r_target_metrics(
                    trades, horizon=horizon, target_r=target_r,
                )
                for target_r in target_rs
            }
            for horizon in horizons
        },
    }


def _adaptive_exit_research(trades: list[Trade]) -> dict:
    all_scenarios = [t.adaptive_exit_scenario for t in trades if t.adaptive_exit_scenario]
    censored = [item for item in all_scenarios if item.get("outcome") == "CENSORED"]
    scenarios = [item for item in all_scenarios if item.get("outcome") != "CENSORED"]
    if not scenarios:
        return {"trades": 0, "censored_count": len(censored), "message": "No complete adaptive-exit observations."}
    returns = [float(item["net_return_pct"]) for item in scenarios]
    outcomes = [item["outcome"] for item in scenarios]
    winners = sum(value > 0 for value in returns)
    gross_profit = sum(value for value in returns if value > 0)
    gross_loss = abs(sum(value for value in returns if value < 0))
    reasons: dict[str, int] = {}
    for item in scenarios:
        reasons[item["reason"]] = reasons.get(item["reason"], 0) + 1
    return {
        "status": "RESEARCH_ONLY_NOT_LIVE",
        "rule": "At 4-bar checkpoints, exit if MFE<0.25R, or close is <=-0.25R with MFE<0.5R; otherwise continue up to 16 bars. Stop/TP take priority.",
        "trades": len(scenarios), "tp_count": outcomes.count("TP"),
        "sl_count": outcomes.count("SL"), "early_exit_count": outcomes.count("EXIT"),
        "max_hold_time_count": outcomes.count("TIME"), "censored_count": len(censored),
        "profitable_count": winners, "loss_count": sum(value < 0 for value in returns),
        "net_expectancy_pct_per_trade": round(sum(returns) / len(returns), 4),
        "profit_factor": round(gross_profit / gross_loss, 3) if gross_loss else None,
        "reason_counts": reasons,
        "mean_bars_held": round(sum(item["bars_to_exit"] for item in scenarios) / len(scenarios), 2),
    }


def _group_trades(trades: list[Trade], field_name: str) -> dict[str, list[Trade]]:
    groups: dict[str, list[Trade]] = {}
    for trade in trades:
        groups.setdefault(str(getattr(trade, field_name)), []).append(trade)
    return groups


def _group_trades_by_asset_group(trades: list[Trade]) -> dict[str, list[Trade]]:
    groups: dict[str, list[Trade]] = {}
    for trade in trades:
        groups.setdefault(_asset_group(trade.symbol), []).append(trade)
    return groups


def metrics(trades: list[Trade]) -> dict:
    ordered = sorted(trades, key=lambda trade: trade.signal_time)
    # Keep every symbol's signals from the same timestamp on the same side
    # of the chronological boundary; never split a simultaneous market snapshot.
    unique_times = sorted({trade.signal_time for trade in ordered})
    split_index = int(len(unique_times) * 0.70)
    cutoff = unique_times[split_index] if split_index < len(unique_times) else None
    in_sample = [trade for trade in ordered if cutoff is not None and trade.signal_time < cutoff]
    out_of_sample = [trade for trade in ordered if cutoff is not None and trade.signal_time >= cutoff]
    if cutoff is None:
        in_sample = ordered
    return {
        **_core_metrics(ordered),
        "block_bootstrap_expectancy_ci_95": _block_bootstrap_expectancy_ci(ordered),
        "drawdown_interpretation": (
            "max_drawdown_pct is a sequential trade-return proxy, not portfolio drawdown. "
            "Cross-symbol concurrency, position sizing, margin, and overlapping extended-horizon "
            "scenarios are not modeled."
        ),
        "stop_diagnostics": _stop_diagnostics(ordered),
        "timeout_diagnostics": _timeout_diagnostics(ordered),
        "holding_horizon_research": _holding_horizon_research(ordered),
        "adaptive_exit_research": _adaptive_exit_research(ordered),
        "fixed_r_target_research": _fixed_r_target_research(ordered),
        "adaptive_exit_by_symbol": {key: _adaptive_exit_research(group) for key, group in _group_trades(ordered, "symbol").items()},
        "adaptive_exit_by_direction": {key: _adaptive_exit_research(group) for key, group in _group_trades(ordered, "side").items()},
        "adaptive_exit_by_timeframe": {key: _adaptive_exit_research(group) for key, group in _group_trades(ordered, "timeframe").items()},
        "chronological_validation": {
            "split": "first 70% of unique signal timestamps in-sample; latest 30% out-of-sample; simultaneous timestamps stay together",
            "cutoff_timestamp": cutoff,
            "in_sample": _core_metrics(in_sample),
            "out_of_sample": _core_metrics(out_of_sample),
            "out_of_sample_block_bootstrap_expectancy_ci_95": _block_bootstrap_expectancy_ci(out_of_sample),
            "out_of_sample_by_direction": _group_metrics(out_of_sample, "side"),
            "out_of_sample_by_setup_type": _group_metrics(out_of_sample, "setup_type"),
            "out_of_sample_by_symbol": _group_metrics(out_of_sample, "symbol"),
            "out_of_sample_by_timeframe": _group_metrics(out_of_sample, "timeframe"),
            "out_of_sample_by_asset_group": {key: _core_metrics(group) for key, group in _group_trades_by_asset_group(out_of_sample).items()},
            "in_sample_by_timeframe": _group_metrics(in_sample, "timeframe"),
            "in_sample_holding_horizon_research": _holding_horizon_research(in_sample),
            "out_of_sample_holding_horizon_research": _holding_horizon_research(out_of_sample),
            "in_sample_adaptive_exit_research": _adaptive_exit_research(in_sample),
            "in_sample_fixed_r_target_research": _fixed_r_target_research(in_sample),
            "out_of_sample_adaptive_exit_research": _adaptive_exit_research(out_of_sample),
            "out_of_sample_fixed_r_target_research": _fixed_r_target_research(out_of_sample),
            "out_of_sample_adaptive_exit_by_symbol": {key: _adaptive_exit_research(group) for key, group in _group_trades(out_of_sample, "symbol").items()},
            "out_of_sample_adaptive_exit_by_direction": {key: _adaptive_exit_research(group) for key, group in _group_trades(out_of_sample, "side").items()},
            "out_of_sample_adaptive_exit_by_timeframe": {key: _adaptive_exit_research(group) for key, group in _group_trades(out_of_sample, "timeframe").items()},
            "out_of_sample_stop_diagnostics": _stop_diagnostics(out_of_sample),
        },
        "by_symbol": _group_metrics(trades, "symbol"),
        "by_direction": _group_metrics(trades, "side"),
        "by_setup_type": _group_metrics(trades, "setup_type"),
        "by_timeframe": _group_metrics(trades, "timeframe"),
        "by_asset_group": {key: _core_metrics(group) for key, group in _group_trades_by_asset_group(ordered).items()},
        "by_score": {
            "75-84": _group_metrics([t for t in trades if 75 <= t.score <= 84], "symbol"),
            "85-100": _group_metrics([t for t in trades if 85 <= t.score <= 100], "symbol"),
        },
    }


async def fetch_history(
    client: TheTrueTradeClient, symbol: str, resolution: str, target_bars: int, now: int
) -> list[Candle]:
    """Fetch longer histories in bounded windows instead of assuming one page is enough."""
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
    closed = TheTrueTradeClient.closed_candles(
        sorted(all_candles.values(), key=lambda item: item.timestamp), resolution, now=now
    )
    TheTrueTradeClient.validate_candle_series(closed, resolution, minimum=200)
    return closed[-target_bars:]


def _backtest_symbol_limit() -> int:
    try:
        limit = int(os.getenv("HAMIR_BACKTEST_SYMBOL_LIMIT", "60").strip())
    except ValueError as exc:
        raise ValueError("HAMIR_BACKTEST_SYMBOL_LIMIT must be an integer from 1 to 60") from exc
    if not 1 <= limit <= 60:
        raise ValueError("HAMIR_BACKTEST_SYMBOL_LIMIT must be between 1 and 60")
    return limit


def _backtest_history_targets(days: int) -> dict[str, int]:
    """Return closed-candle history targets for supported chronological runs."""
    if days not in {90, 120}:
        raise ValueError("backtest history must be either 90 or 120 days")
    return {"15": days * 96, "30": days * 48, "60": days * 24}


def _select_backtest_universe(liquid_contracts, limit: int = 60):
    """Keep top-volume coverage while reserving room for every eligible gold contract."""
    if limit < 1:
        raise ValueError("backtest universe limit must be positive")
    ordered = list(liquid_contracts)
    selected = ordered[:limit]
    selected_ids = {id(contract) for contract in selected}
    gold_contracts = [
        contract for contract in ordered
        if _asset_group(contract.market_symbol) == "GOLD"
    ]
    for gold in gold_contracts:
        if id(gold) in selected_ids:
            continue
        replace_index = next(
            (
                index for index in range(len(selected) - 1, -1, -1)
                if _asset_group(selected[index].market_symbol) != "GOLD"
            ),
            None,
        )
        if replace_index is None:
            break
        selected_ids.discard(id(selected[replace_index]))
        selected[replace_index] = gold
        selected_ids.add(id(gold))
    order_index = {id(contract): index for index, contract in enumerate(ordered)}
    return sorted(selected, key=lambda contract: order_index[id(contract)])


async def run_live_historical_backtest() -> dict:
    # Historical top-60 runs make many read-only requests. Use a bounded
    # retry budget here so one slow market endpoint cannot consume the entire
    # GitHub Actions timeout; live scanner clients keep the safer default.
    client = TheTrueTradeClient(
        base_url=settings.t3_api_base_url, timeout=8.0, max_retries=2, request_interval=0.5,
        api_key=settings.t3_api_key, api_secret=settings.t3_api_secret,
    )
    contracts = await client.get_contracts()
    top_volume = _select_backtest_universe(
        sorted(
            (c for c in contracts if c.target_volume and c.target_volume > 0),
            key=lambda c: c.target_volume or 0, reverse=True,
        ),
        limit=60,
    )
    semaphore = asyncio.Semaphore(3)

    async def enrich(contract):
        async with semaphore:
            book = await client.get_orderbook(contract.market_symbol)
        bid, ask = best_executable_quotes(book)
        return contract.model_copy(update={"bid": bid, "ask": ask})

    enriched_results = await asyncio.gather(
        *(enrich(contract) for contract in top_volume), return_exceptions=True
    )
    enriched = [result for result in enriched_results if not isinstance(result, Exception)]
    liquid = eligible_contracts(
        enriched,
        ScannerConfig(max_spread_pct=settings.scanner_max_spread_pct, require_two_sided_book=True),
    )
    # Default production research still covers the full eligible top 60.
    # A narrower explicit limit is permitted only for focused CI validation
    # runs; the report records the selected sample size.
    backtest_symbol_limit = _backtest_symbol_limit()
    candidates = _select_backtest_universe(liquid, limit=backtest_symbol_limit)
    now = int(time.time())
    try:
        history_days = int(os.getenv("HAMIR_BACKTEST_DAYS", "90").strip())
    except ValueError as exc:
        raise ValueError("HAMIR_BACKTEST_DAYS must be 90 or 120") from exc
    target_history = _backtest_history_targets(history_days)
    research_5m_enabled = os.getenv("HAMIR_BACKTEST_5M_RESEARCH", "").strip().lower() in {"1", "true", "yes", "on"}
    # A 60-day 5m history requires 44 API pages per contract. Keep this
    # exploratory pass to the 12 highest-ranked eligible symbols so it can
    # finish within the workflow budget; 15m/30m/1h still cover the full top 60.
    research_5m_symbol_set = {
        contract.market_symbol for contract in candidates[:12]
    } if research_5m_enabled else set()
    all_trades: list[Trade] = []
    research_5m_trades: list[Trade] = []
    research_5m_baseline_trades: list[Trade] = []
    super_risky_5m_trades: list[Trade] = []
    super_risky_5m_be_trades: list[Trade] = []
    super_risky_5m_no_progress_trades: list[Trade] = []
    research_5m_symbols: list[str] = []
    research_gold_trades: list[Trade] = []
    research_structure_trades: list[Trade] = []
    research_range_rejection_trades: list[Trade] = []
    research_hsltc_relaxed_trades: list[Trade] = []
    research_hsltc_sweep_window_trades: list[Trade] = []
    sweep_window_diagnostics_by_symbol: dict[str, dict[str, int]] = {}
    parameter_ablation_evaluators = {
        "sweep_lookback_12": evaluate_sweep_lookback_12,
        "sweep_max_age_14": evaluate_sweep_max_age_14,
        "displacement_065": evaluate_displacement_065,
        "fvg_reclaim_040": evaluate_fvg_reclaim_040,
    }
    parameter_ablation_trades: dict[str, list[Trade]] = {
        key: [] for key in parameter_ablation_evaluators
    }
    parameter_ablation_diagnostics: dict[str, dict[str, dict[str, int]]] = {
        key: {} for key in parameter_ablation_evaluators
    }
    research_modular_trend_trades: list[Trade] = []
    research_regime_router_trades: list[Trade] = []
    research_adaptive_multiengine_trades: list[Trade] = []
    research_sp2l_trades: list[Trade] = []
    sp2l_diagnostics_by_symbol: dict[str, dict[str, int]] = {}
    relaxed_hsltc_diagnostics_by_symbol: dict[str, dict[str, int]] = {}
    range_rejection_diagnostics_by_symbol: dict[str, dict[str, int]] = {}
    rejection_diagnostics_by_symbol: dict[str, dict[str, int]] = {}
    errors = []
    histories_loaded = {}
    trend_histories: dict[str, list[Candle]] = {}
    research_5m_errors: list[dict[str, str]] = []
    history_semaphore = asyncio.Semaphore(3)

    async def fetch_limited_history(symbol: str, resolution: str, countback: int):
        async with history_semaphore:
            return await fetch_history(client, symbol, resolution, countback, now)

    async def load_symbol_history(contract):
        symbol = contract.market_symbol
        try:
            resolutions = ("15", "30", "60")
            values = await asyncio.gather(*(
                fetch_limited_history(symbol, resolution, target_history[resolution])
                for resolution in resolutions
            ))
            histories = dict(zip(resolutions, values))
        except Exception as exc:
            return symbol, None, exc, None

        # The optional 5m research fetch must never remove an otherwise valid
        # symbol from the production-path 15m/30m/1h backtest.
        research_5m_error = None
        if research_5m_enabled and symbol in research_5m_symbol_set:
            try:
                histories["5"] = await fetch_limited_history(symbol, "5", 17280)
            except Exception as exc:
                research_5m_error = str(exc)[:300]
        return symbol, histories, None, research_5m_error

    def gold_backtest_evaluator(c15, c30, c60, diagnostics=None, _prevalidated=False):
        # The point-in-time macro calendar is not archived in this backtest;
        # evaluate the gold price-action engine separately and report this limit.
        # Test both execution timeframes; prefer 15m but let 30m act as the
        # independent fallback when no 15m sweep/reclaim is present.
        return (
            evaluate_gold_15m(c15, c60)
            or evaluate_gold_30m(c30, c60)
            or evaluate_gold_breakout_retest_research(c15, c30)
        )


    loaded_results = await asyncio.gather(
        *(load_symbol_history(contract) for contract in candidates)
    )
    for symbol, histories, error, research_5m_error in loaded_results:
        if error is not None:
            errors.append({"symbol": symbol, "error": str(error)[:300]})
            continue
        if research_5m_error is not None:
            research_5m_errors.append({"symbol": symbol, "error": research_5m_error})
        trend_histories[symbol] = histories["60"]
        histories_loaded[symbol] = {
            key: {
                "bars": len(value),
                "first_timestamp": value[0].timestamp,
                "last_timestamp": value[-1].timestamp,
            }
            for key, value in histories.items()
        }
        if _asset_group(symbol) == "GOLD":
            research_gold_trades.extend(simulate_symbol(
                symbol, histories["15"], histories["30"], histories["60"],
                strategy_evaluator=gold_backtest_evaluator,
            ))
        symbol_rejections: dict[str, int] = {}
        all_trades.extend(simulate_symbol(
            symbol, histories["15"], histories["30"], histories["60"],
            rejection_counts=symbol_rejections,
        ))
        relaxed_rejections: dict[str, int] = {}
        research_hsltc_relaxed_trades.extend(simulate_symbol(
            symbol, histories["15"], histories["30"], histories["60"],
            rejection_counts=relaxed_rejections,
            strategy_evaluator=evaluate_hsltc_relaxed_research,
        ))
        relaxed_hsltc_diagnostics_by_symbol[symbol] = relaxed_rejections
        sweep_window_rejections: dict[str, int] = {}
        research_hsltc_sweep_window_trades.extend(simulate_symbol(
            symbol, histories["15"], histories["30"], histories["60"],
            rejection_counts=sweep_window_rejections,
            strategy_evaluator=evaluate_hsltc_sweep_window_research,
        ))
        sweep_window_diagnostics_by_symbol[symbol] = sweep_window_rejections
        for variant, evaluator in parameter_ablation_evaluators.items():
            variant_rejections: dict[str, int] = {}
            parameter_ablation_trades[variant].extend(simulate_symbol(
                symbol, histories["15"], histories["30"], histories["60"],
                rejection_counts=variant_rejections,
                strategy_evaluator=evaluator,
            ))
            parameter_ablation_diagnostics[variant][symbol] = variant_rejections
        research_modular_trend_trades.extend(simulate_symbol(
            symbol, histories["15"], histories["30"], histories["60"],
            strategy_evaluator=evaluate_modular_research,
        ))
        research_regime_router_trades.extend(simulate_symbol(
            symbol, histories["15"], histories["30"], histories["60"],
            strategy_evaluator=evaluate_regime_router_research,
        ))
        research_adaptive_multiengine_trades.extend(simulate_symbol(
            symbol, histories["15"], histories["30"], histories["60"],
            strategy_evaluator=evaluate_adaptive_best_research,
        ))
        if _asset_group(symbol) != "GOLD":
            sp2l_rejections: dict[str, int] = {}
            research_sp2l_trades.extend(simulate_symbol(
                symbol, histories["15"], histories["30"], histories["60"],
                rejection_counts=sp2l_rejections,
                strategy_evaluator=sp2l_backtest_evaluator,
            ))
            sp2l_diagnostics_by_symbol[symbol] = sp2l_rejections
        research_structure_trades.extend(simulate_structure_pullback_research(
            symbol, histories["15"], histories["30"], histories["60"]
        ))
        range_rejections: dict[str, int] = {}
        research_range_rejection_trades.extend(simulate_range_rejection_research(
            symbol, histories["15"], rejection_counts=range_rejections,
        ))
        range_rejection_diagnostics_by_symbol[symbol] = range_rejections
        rejection_diagnostics_by_symbol[symbol] = symbol_rejections
        if research_5m_enabled and "5" in histories:
            # Compare the 5m research against HSLTC on the exact same 60-day
            # window and symbol set, not against the 90/120-day baseline.
            research_5m_symbols.append(symbol)
            research_5m_baseline_trades.extend(simulate_symbol(
                symbol,
                histories["15"][-60 * 96:],
                histories["30"][-60 * 48:],
                histories["60"][-60 * 24:],
            ))
            research_5m_trades.extend(simulate_5m_research(
                symbol, histories["5"], histories["15"], histories["30"], histories["60"]
            ))
            super_risky_5m_trades.extend(simulate_super_risky_5m(
                symbol, histories["5"]
            ))
            super_risky_5m_be_trades.extend(simulate_super_risky_5m(
                symbol, histories["5"], break_even_trigger_r=0.5
            ))
            super_risky_5m_no_progress_trades.extend(simulate_super_risky_5m(
                symbol, histories["5"], no_progress_exit=True
            ))
    rejection_totals: dict[str, int] = {}
    for symbol_counts in rejection_diagnostics_by_symbol.values():
        for reason, count in symbol_counts.items():
            if reason == "EVALUATIONS":
                continue
            rejection_totals[reason] = rejection_totals.get(reason, 0) + count

    return {
        "generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
        "mode": "historical_read_only_paper_backtest",
        "symbols_requested": [c.market_symbol for c in candidates],
        "universe_coverage": {
            "top_volume_contracts_requested": len(top_volume),
            "eligible_after_orderbook_and_spread_filters": len(liquid),
            "symbols_backtested": len(candidates),
            "selection_limit": 60,
            "eligible_symbols_not_backtested": max(0, len(liquid) - len(candidates)),
        },
        "asset_group_by_symbol": {c.market_symbol: _asset_group(c.market_symbol) for c in candidates},
        "trend_detection_test": _trend_report_by_group(trend_histories),
        "history_bars_loaded": histories_loaded,
        "errors": errors,
        "strategy_rejection_diagnostics": {
            "evaluations": sum(
                counts.get("EVALUATIONS", 0)
                for counts in rejection_diagnostics_by_symbol.values()
            ),
            "rejection_totals": dict(sorted(rejection_totals.items())),
            "by_symbol": {
                symbol: dict(sorted(counts.items()))
                for symbol, counts in sorted(rejection_diagnostics_by_symbol.items())
            },
            "note": (
                "Counts are historical closed-candle evaluation outcomes, not live scan totals. "
                "A no-setup evaluation may emit one stage-specific rejection reason per execution timeframe, so diagnostic reason totals can exceed the evaluation count."
            ),
        },
        "assumptions": {
            "history_days_requested": history_days,
            "decision": "15m candle close; only already-closed 30m and 1h candles are visible",
            "entry": "next 15m candle open with adverse entry slippage",
            "max_holding_bars": 4,
            "excursion_window": "MAE/MFE measured from next-bar entry across the same maximum holding window; gross price excursion before fees",
            "fee_bps_per_side": 6,
            "slippage_bps_per_side": 3,
            "same_bar_stop_target": "stop first",
            "position_overlap": (
                "disabled only within each symbol for the baseline holding window; "
                "cross-symbol concurrency and overlapping extended-horizon scenarios are not modeled"
            ),
            "universe": "all eligible contracts among the top 60 by reported quote volume after order-book and spread screening; actual coverage is reported in universe_coverage",
            "target_scenarios": "TP1, TP2 and TP3 are independent full-exit scenarios; no partial allocation assumed",
            "returns": "unleveraged net price-return approximation; funding excluded; drawdown is a sequential trade-return proxy, not a portfolio estimate",
        },
        "metrics": metrics(all_trades),
        "chronological_stability": {
            "interpretation": "Equal-duration chronological slices of frozen rules; descriptive stability only, NOT walk-forward out-of-sample validation.",
            "required_minimum_signals_per_segment_for_review": 25,
            "hsltc": _chronological_segments(all_trades),
            "modular_trend_pullback": _chronological_segments(research_modular_trend_trades),
            "regime_router": _chronological_segments(research_regime_router_trades),
            "structure_pullback": _chronological_segments(research_structure_trades),
            "range_rejection": _chronological_segments(research_range_rejection_trades),
            "five_minute_impulse": _chronological_segments(research_5m_trades),
            "sp2l": _chronological_segments(research_sp2l_trades),
        },
        "trades": [asdict(t) for t in all_trades],
        "research_hsltc_relaxed": {
            "enabled": True,
            "status": "research_only_not_used_for_live_signals",
            "parameters": {
                "min_displacement_atr": 0.65,
                "fvg_reclaim_fraction": 0.40,
                "production_baseline_displacement_atr": 0.80,
                "production_baseline_fvg_reclaim_fraction": 0.50,
            },
            "entry": "next 15m candle open with the same adverse slippage and executable-level validation as production",
            "max_holding_bars": 4,
            "fee_bps_per_side": 6,
            "slippage_bps_per_side": 3,
            "diagnostics": {
                "evaluations": sum(v.get("EVALUATIONS", 0) for v in relaxed_hsltc_diagnostics_by_symbol.values()),
                "by_symbol": {k: dict(sorted(v.items())) for k, v in sorted(relaxed_hsltc_diagnostics_by_symbol.items())},
            },
            "metrics": metrics(research_hsltc_relaxed_trades),
            "trades": [asdict(t) for t in research_hsltc_relaxed_trades],
        },
        "research_hsltc_parameter_ablations": {
            "enabled": True,
            "status": "research_only_not_used_for_live_signals",
            "baseline": {
                "sweep_lookback": 20,
                "sweep_max_age": 10,
                "min_displacement_atr": 0.80,
                "fvg_reclaim_fraction": 0.50,
            },
            "comparison_policy": "Each variant changes exactly one parameter; all use identical histories, next-bar entry, stop-first fills, fees, slippage and holding horizon.",
            "variants": {
                key: {
                    "changed_parameter": key,
                    "metrics": metrics(parameter_ablation_trades[key]),
                    "diagnostics": {
                        "evaluations": sum(
                            values.get("EVALUATIONS", 0)
                            for values in parameter_ablation_diagnostics[key].values()
                        ),
                        "by_symbol": {
                            symbol: dict(sorted(values.items()))
                            for symbol, values in sorted(parameter_ablation_diagnostics[key].items())
                        },
                    },
                    "trades": [asdict(trade) for trade in parameter_ablation_trades[key]],
                }
                for key in parameter_ablation_evaluators
            },
        },
        "research_hsltc_sweep_window": {
            "enabled": True,
            "status": "research_only_not_used_for_live_signals",
            "parameters": {
                "sweep_lookback": 12,
                "sweep_max_age": 14,
                "production_sweep_lookback": 20,
                "production_sweep_max_age": 10,
                "min_displacement_atr": 0.80,
                "fvg_reclaim_fraction": 0.50,
            },
            "entry": "next 15m candle open with the same adverse slippage and executable-level validation as production",
            "max_holding_bars": 4,
            "fee_bps_per_side": 6,
            "slippage_bps_per_side": 3,
            "diagnostics": {
                "evaluations": sum(v.get("EVALUATIONS", 0) for v in sweep_window_diagnostics_by_symbol.values()),
                "by_symbol": {k: dict(sorted(v.items())) for k, v in sorted(sweep_window_diagnostics_by_symbol.items())},
            },
            "metrics": metrics(research_hsltc_sweep_window_trades),
            "chronological_stability": _chronological_segments(research_hsltc_sweep_window_trades),
            "trades": [asdict(t) for t in research_hsltc_sweep_window_trades],
        },
        "research_modular_trend_pullback": {
            "enabled": True,
            "status": "research_only_not_used_for_live_signals",
            "context": "fully closed 1h bias, fallback to 30m then 15m; EMA20 pullback reference and two-bar reclaim",
            "entry": "next 15m candle open with adverse slippage; same cost and stop-first conventions",
            "max_holding_bars": 4,
            "metrics": metrics(research_modular_trend_trades),
            "trades": [asdict(t) for t in research_modular_trend_trades],
        },
        "research_regime_router": {
            "enabled": True,
            "status": "research_only_not_used_for_live_signals",
            "routing": "TREND -> EMA20 pullback/reclaim; RANGE -> range-edge rejection; TRANSITION -> abstain",
            "metrics": metrics(research_regime_router_trades),
            "trades": [asdict(t) for t in research_regime_router_trades],
        },
        "research_adaptive_multiengine": {
            "enabled": True,
            "status": "research_only_not_used_for_live_signals",
            "method": (
                "Independent Sweep-Reclaim, Momentum Breakout, SP2L, and Structure Break-Retest "
                "candidate families; unresolved directional conflicts abstain; highest score wins "
                "with 15m preferred on exact ties. Next-bar entry, adverse slippage, fee, stop-first "
                "same-bar handling, and the same 1.2 net-RR floor as the baseline."
            ),
            "max_holding_bars": 4,
            "fee_bps_per_side": 6,
            "slippage_bps_per_side": 3,
            "metrics": metrics(research_adaptive_multiengine_trades),
            "by_setup_type": _group_metrics(research_adaptive_multiengine_trades, "setup_type"),
            "chronological_stability": _chronological_segments(research_adaptive_multiengine_trades),
            "trades": [asdict(t) for t in research_adaptive_multiengine_trades],
        },
        "research_sp2l": {
            "enabled": True,
            "status": "research_only_not_used_for_live_signals",
            "strategy": "SP2L_SPIKE_PULLBACK_SECOND_LEG",
            "timeframes": ["15m", "30m"],
            "entry": "next 15m candle open after the as-of decision; adverse slippage and executable-level validation",
            "max_holding_bars": 4,
            "fee_bps_per_side": 6,
            "slippage_bps_per_side": 3,
            "same_bar_stop_target": "stop first",
            "independence": "No EMA200, liquidity sweep, FVG, or sweep-reclaim prerequisite.",
            "diagnostics": {
                "evaluations": sum(v.get("EVALUATIONS", 0) for v in sp2l_diagnostics_by_symbol.values()),
                "by_symbol": {k: dict(sorted(v.items())) for k, v in sorted(sp2l_diagnostics_by_symbol.items())},
            },
            "metrics": metrics(research_sp2l_trades),
            "by_setup_type": _group_metrics(research_sp2l_trades, "setup_type"),
            "chronological_stability": _chronological_segments(research_sp2l_trades),
            "trades": [asdict(trade) for trade in research_sp2l_trades],
        },
        "research_structure_pullback": {
            "enabled": True,
            "status": "research_only_not_used_for_live_signals",
            "context": "fully closed 1h bias, fallback to 30m then 15m",
            "entry": "next 15m candle open with adverse slippage; structural levels preserved",
            "max_holding_bars": 4,
            "metrics": metrics(research_structure_trades),
            "trades": [asdict(t) for t in research_structure_trades],
        },
        "research_range_rejection": {
            "enabled": True,
            "status": "research_only_not_used_for_live_signals",
            "context": "15m low-directional-efficiency range; bounded sweep beyond one range edge and close back inside",
            "entry": "next 15m candle open with adverse slippage",
            "targets": "range midpoint, opposite range edge, then a 0.5 ATR extension",
            "max_holding_bars": 4,
            "fee_bps_per_side": 6,
            "slippage_bps_per_side": 3,
            "same_bar_stop_target": "stop first",
            "diagnostics": {
                "evaluations": sum(v.get("EVALUATIONS", 0) for v in range_rejection_diagnostics_by_symbol.values()),
                "by_symbol": {k: dict(sorted(v.items())) for k, v in sorted(range_rejection_diagnostics_by_symbol.items())},
            },
            "metrics": metrics(research_range_rejection_trades),
            "trades": [asdict(t) for t in research_range_rejection_trades],
        },
        "research_gold_15m": {
            "enabled": True,
            "status": "research_only_separate_from_crypto_hsltc",
            "strategy": "GOLD_15M_PRIMARY_30M_FALLBACK_SWEEP_RECLAIM",
            "max_holding_bars": 4,
            "fee_bps_per_side": 6,
            "slippage_bps_per_side": 3,
            "limitations": [
                "point-in-time macro news calendar is not archived or applied to historical entries",
                "historical spread and funding are not modeled; live spread must be checked separately",
                "results are technical-engine research only and do not approve live gold signals"
            ],
            "metrics": metrics(research_gold_trades),
            "by_symbol": _group_metrics(research_gold_trades, "symbol"),
            "trades": [asdict(t) for t in research_gold_trades],
        },
        "super_risky_5m": {
            "enabled": research_5m_enabled,
            "status": "research_only_not_live_approved",
            "strategy": "M5_EMA200_SWEEP_RECLAIM",
            "timeframe": "5m",
            "max_holding_bars": 3,
            "one_target_one_stop": True,
            "leverage_assumptions": {
                "status": "LEVERAGE_WITHHELD_MMR_UNIT_AND_POSITION_NOTIONAL_REQUIRED",
                "maintenance_margin_rate": None,
                "contract_max_leverage": None,
                "warning": "TheTrueTrade market metadata exposes raw maintenanceMarginRate, maxLeverage and notional-based leverageTiers. Raw MMR unit and user position notional are not yet verified; no leverage/ROI is inferred.",
            },
            "contract_margin_metadata": {
                contract.market_symbol: {
                    "maintenance_margin_rate_raw": contract.maintenance_margin_rate,
                    "max_leverage": contract.max_leverage,
                    "default_leverage": contract.default_leverage,
                    "leverage_tiers": contract.leverage_tiers,
                    "mmr_unit_verified": False,
                }
                for contract in candidates
                if contract.market_symbol in research_5m_symbols
            },
            "metrics": super_risky_metrics(super_risky_5m_trades),
            "break_even_management_experiment": {
                "status": "research_only_not_used_for_live_or_paper_execution",
                "rule": "After a fully closed 5m candle first reaches +0.5R, move stop to entry for subsequent candles only; gaps through entry remain losses; stop-first on same-bar collisions.",
                "metrics": super_risky_metrics(super_risky_5m_be_trades),
                "stop_diagnostics": _stop_diagnostics(super_risky_5m_be_trades),
                "trades": [asdict(t) for t in super_risky_5m_be_trades],
            },
            "no_progress_exit_experiment": {
                "status": "research_only_not_used_for_live_or_paper_execution",
                "rule": "After each fully closed 5m candle, exit at close if favorable excursion is below 0.25R, or if close is adverse by 0.25R while MFE remains below 0.5R; stop/target checks occur first.",
                "metrics": super_risky_metrics(super_risky_5m_no_progress_trades),
                "stop_diagnostics": _stop_diagnostics(super_risky_5m_no_progress_trades),
                "trades": [asdict(t) for t in super_risky_5m_no_progress_trades],
            },
            "trades": [asdict(t) for t in super_risky_5m_trades],
        },
        "research_5m": {
            "status": "research_only_not_used_for_live_signals" if research_5m_enabled else "disabled_by_default_enable_with_HAMIR_BACKTEST_5M_RESEARCH=true",
            "enabled": research_5m_enabled,
            "history_errors": research_5m_errors,
            "history_bars_per_symbol": 17280 if research_5m_enabled else 0,
            "approximate_history_days": 60,
            "entry": "next 5m candle open with adverse slippage",
            "context": "latest fully closed 1h bias, fallback to 30m then 15m",
            "max_holding_bars": 12,
            "max_holding_minutes": 60,
            "fee_bps_per_side": 6,
            "slippage_bps_per_side": 3,
            "same_bar_stop_target": "stop first",
            "target_scenarios": "TP1, TP2 and TP3 are independent full-exit scenarios",
            "limitations": [
                "5m sample covers approximately 60 days; it remains research-only and requires robust out-of-sample and forward-paper validation",
                "historical spread and funding are not modeled; live spread must be checked separately",
                "this research branch does not publish signals or place orders"
            ],
            "symbols_requested_for_5m": sorted(research_5m_symbol_set),
            "symbols_with_5m_history": research_5m_symbols,
            "same_window_60d_comparison": {
                "baseline_hsltc_15m_30m": metrics(research_5m_baseline_trades),
                "five_minute_impulse": metrics(research_5m_trades),
                "note": "Both strategies cover the same symbols with available 5m history and the same final 60 calendar days."
            },
            "metrics": metrics(research_5m_trades),
            "trades": [asdict(t) for t in research_5m_trades],
        },
    }


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    report = await run_live_historical_backtest()
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
