"""Professional Magic Cat V2 candidate selector (research-only).

This module composes independently evaluated setup families, applies common
structural risk checks, and selects one candidate. It is intentionally not
wired to the live publisher pending cost-aware walk-forward validation.
"""
from __future__ import annotations

from math import isfinite

from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import (
    SignalCandidate,
    evaluate_adaptive_candidates_research,
)


def _candidate_quality(candidate: SignalCandidate) -> tuple[float, float, float, bool]:
    """Rank valid candidates by reward/risk quality, then setup score and freshness."""
    risk = (
        candidate.entry_reference - candidate.stop
        if candidate.side == "LONG"
        else candidate.stop - candidate.entry_reference
    )
    tp1_r = abs(candidate.targets[0] - candidate.entry_reference) / risk
    tp3_r = abs(candidate.targets[2] - candidate.entry_reference) / risk
    return (
        min(tp1_r, 3.0) * 20.0 + min(tp3_r, 6.0) * 3.0,
        float(candidate.score),
        float(candidate.timeframe == "15m"),
        candidate.timeframe == "15m",
    )


def _structurally_valid(candidate: SignalCandidate, *, min_tp1_r: float) -> bool:
    if candidate.side not in {"LONG", "SHORT"}:
        return False
    values = (candidate.entry_reference, candidate.stop, *candidate.targets)
    if not all(isfinite(value) and value > 0 for value in values):
        return False
    entry, stop = candidate.entry_reference, candidate.stop
    if candidate.side == "LONG":
        if not stop < entry < candidate.targets[0] < candidate.targets[1] < candidate.targets[2]:
            return False
        risk = entry - stop
    else:
        if not stop > entry > candidate.targets[0] > candidate.targets[1] > candidate.targets[2]:
            return False
        risk = stop - entry
    if risk <= 0 or risk >= entry * 0.02:
        return False
    return abs(candidate.targets[0] - entry) / risk >= min_tp1_r


def evaluate_magic_cat_v2_research(
    candles_15m: list[Candle],
    candles_30m: list[Candle],
    candles_1h: list[Candle],
    *,
    diagnostics: list[str] | None = None,
    _prevalidated: bool = False,
    min_tp1_r: float = 1.5,
) -> SignalCandidate | None:
    """Return the best structurally valid Magic Cat V2 research candidate.

    Candidate families are evaluated independently by the existing research
    funnel. Previously negative trend-pullback candidates are quarantined here.
    Direction conflicts are already removed by the funnel when a regime bias
    exists. Live bid/ask, fees, spread and slippage must still be checked by the
    execution boundary; this function never authorizes publication.
    """
    if not isfinite(min_tp1_r) or min_tp1_r <= 0:
        raise ValueError("min_tp1_r must be a positive finite number")

    candidates = evaluate_adaptive_candidates_research(
        candles_15m,
        candles_30m,
        candles_1h,
        diagnostics=diagnostics,
        _prevalidated=_prevalidated,
    )
    eligible: list[SignalCandidate] = []
    for candidate in candidates:
        if candidate.setup_type.startswith("TREND_EMA20_PULLBACK_RECLAIM"):
            if diagnostics is not None:
                diagnostics.append("MAGIC_CAT_V2_QUARANTINED_NEGATIVE_TREND_PULLBACK")
            continue
        if not _structurally_valid(candidate, min_tp1_r=min_tp1_r):
            if diagnostics is not None:
                diagnostics.append(
                    f"MAGIC_CAT_V2_REJECTED_STRUCTURAL_RISK:{candidate.setup_type}"
                )
            continue
        eligible.append(candidate)

    if not eligible:
        if diagnostics is not None:
            diagnostics.append("MAGIC_CAT_V2_NO_ELIGIBLE_CANDIDATE")
        return None

    selected = max(
        eligible,
        key=lambda item: (
            _candidate_quality(item)[0],
            _candidate_quality(item)[1],
            _candidate_quality(item)[2],
        ),
    )
    if diagnostics is not None:
        diagnostics.append(f"MAGIC_CAT_V2_SELECTED:{selected.setup_type}:{selected.timeframe}")
    return selected
