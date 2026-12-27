"""Isolated, research-only HSLTC parameter ablations.

Each evaluator changes exactly one parameter from the frozen production profile.
These wrappers are deliberately excluded from the live scanner.
"""
from __future__ import annotations

from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import SignalCandidate, evaluate_hsltc


def evaluate_sweep_lookback_12(
    candles_15m: list[Candle], candles_30m: list[Candle], candles_1h: list[Candle],
    *, diagnostics: list[str] | None = None, _prevalidated: bool = False,
) -> SignalCandidate | None:
    return evaluate_hsltc(
        candles_15m, candles_30m, candles_1h,
        diagnostics=diagnostics, _prevalidated=_prevalidated,
        sweep_lookback=12, sweep_max_age=10,
        setup_type="HSLTC_SWEEP_LOOKBACK_12_RESEARCH",
    )


def evaluate_sweep_max_age_14(
    candles_15m: list[Candle], candles_30m: list[Candle], candles_1h: list[Candle],
    *, diagnostics: list[str] | None = None, _prevalidated: bool = False,
) -> SignalCandidate | None:
    return evaluate_hsltc(
        candles_15m, candles_30m, candles_1h,
        diagnostics=diagnostics, _prevalidated=_prevalidated,
        sweep_lookback=20, sweep_max_age=14,
        setup_type="HSLTC_SWEEP_MAX_AGE_14_RESEARCH",
    )


def evaluate_displacement_065(
    candles_15m: list[Candle], candles_30m: list[Candle], candles_1h: list[Candle],
    *, diagnostics: list[str] | None = None, _prevalidated: bool = False,
) -> SignalCandidate | None:
    return evaluate_hsltc(
        candles_15m, candles_30m, candles_1h,
        diagnostics=diagnostics, _prevalidated=_prevalidated,
        min_displacement_atr=0.65, fvg_reclaim_fraction=0.50,
        setup_type="HSLTC_DISPLACEMENT_065_RESEARCH",
    )


def evaluate_fvg_reclaim_040(
    candles_15m: list[Candle], candles_30m: list[Candle], candles_1h: list[Candle],
    *, diagnostics: list[str] | None = None, _prevalidated: bool = False,
) -> SignalCandidate | None:
    return evaluate_hsltc(
        candles_15m, candles_30m, candles_1h,
        diagnostics=diagnostics, _prevalidated=_prevalidated,
        min_displacement_atr=0.80, fvg_reclaim_fraction=0.40,
        setup_type="HSLTC_FVG_RECLAIM_040_RESEARCH",
    )
