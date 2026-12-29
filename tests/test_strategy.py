from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import _bounded_magic_cat_targets, _find_liquidity_setup, _structure_targets, evaluate_hsltc


def make_candles(rows, step=900):
    return [
        Candle(timestamp=1_700_000_000 + i * step, open=o, high=h, low=l, close=c, volume=100)
        for i, (o, h, l, c) in enumerate(rows)
    ]



def test_magic_cat_targets_preserve_structure_without_fixed_percentage_clamps():
    from hamir_ai.strategy import _bounded_magic_cat_targets
    structural = (100.9, 103.2, 108.5)
    assert _bounded_magic_cat_targets(100.0, "LONG", structural) == structural


def test_magic_cat_targets_preserve_directional_structure_for_shorts():
    from hamir_ai.strategy import _bounded_magic_cat_targets
    structural = (99.1, 96.8, 91.5)
    assert _bounded_magic_cat_targets(100.0, "SHORT", structural) == structural


def test_magic_cat_targets_reject_only_invalid_direction_or_order():
    from hamir_ai.strategy import _bounded_magic_cat_targets
    assert _bounded_magic_cat_targets(100.0, "LONG", (99.0, 101.0, 102.0)) is None
    assert _bounded_magic_cat_targets(100.0, "SHORT", (101.0, 99.0, 98.0)) is None
    assert _bounded_magic_cat_targets(100.0, "LONG", (101.0, 100.9, 102.0)) is None
    assert _bounded_magic_cat_targets(100.0, "INVALID", (101.0, 102.0, 103.0)) is None


def test_rejects_invalid_target_order():
    rows = [(100+i*.02, 100.2+i*.02, 99.8+i*.02, 100.05+i*.02) for i in range(230)]
    bars15 = make_candles(rows)
    bars1h = make_candles(rows, step=3600)
    try:
        evaluate_hsltc(bars15, [], bars1h, tp1_pct=.02, tp2_pct=.01)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid target ordering must fail closed")


def test_liquidity_sweep_displacement_fvg_retest_long():
    rows = []
    # Stable range establishes liquidity pool.
    for i in range(30):
        rows.append((100, 100.3, 99.7, 100.05))
    # Sweep below range low, then bullish displacement with FVG.
    rows += [
        (99.9, 100.0, 99.2, 99.85),
        (99.9, 100.1, 99.8, 100.0),
        (100.9, 102.2, 100.8, 102.1),
        (101.0, 101.5, 100.95, 101.3),
        (100.65, 100.90, 100.30, 100.80),
    ]
    bars = make_candles(rows)
    setup = _find_liquidity_setup(bars, 0.5, sweep_lookback=20, max_age=10)
    assert setup is not None
    assert setup.side == "LONG"
    assert setup.fvg_high > setup.fvg_low


def test_sweep_window_research_profile_changes_only_declared_sweep_window(monkeypatch):
    import hamir_ai.strategy as strategy

    captured = {}
    def fake_find(bars, atr_value, **kwargs):
        captured.update(kwargs)
        return None

    monkeypatch.setattr(strategy, "_find_liquidity_setup", fake_find)
    rows = [(100, 100.3, 99.7, 100.05) for _ in range(230)]
    bars15 = make_candles(rows)
    bars1h = make_candles(rows, step=3600)
    strategy.evaluate_hsltc_sweep_window_research(
        bars15, [], bars1h, _prevalidated=True,
    )
    assert captured["sweep_lookback"] == 12
    assert captured["max_age"] == 14
    assert captured["min_displacement_atr"] == 0.8
    assert captured["reclaim_fraction"] == 0.5


def test_no_sweep_means_no_setup():
    rows = [(100, 100.2, 99.8, 100.05) for _ in range(40)]
    assert _find_liquidity_setup(make_candles(rows), .5) is None

def test_no_setup_diagnostics_identify_missing_liquidity_sweep():
    rows = [(100, 100.2, 99.8, 100.05) for _ in range(40)]
    diagnostics = []
    assert _find_liquidity_setup(make_candles(rows), .5, diagnostics=diagnostics) is None
    assert diagnostics == ["NO_LIQUIDITY_SWEEP_IN_LOOKBACK"]


def test_setup_diagnostics_identify_sweep_without_displacement():
    rows = [(100, 100.3, 99.7, 100.05) for _ in range(30)]
    rows += [
        (99.9, 100.0, 99.2, 99.85),
        (99.9, 100.1, 99.8, 100.0),
        (100.0, 100.1, 99.9, 100.02),
        (100.0, 100.1, 99.9, 100.01),
        (100.0, 100.1, 99.9, 100.02),
    ]
    diagnostics = []
    assert _find_liquidity_setup(make_candles(rows), .5, diagnostics=diagnostics) is None
    assert diagnostics == ["SWEEP_WITHOUT_QUALIFYING_DISPLACEMENT"]


def test_bad_ohlc_rejected():
    from hamir_ai.strategy import _valid_series
    invalid = Candle.model_construct(
        timestamp=1_700_000_000, open=100, high=99, low=98, close=100, volume=100
    )
    assert not _valid_series([invalid, invalid.model_copy(update={"timestamp": 1_700_000_900})])


def test_liquidity_sweep_displacement_fvg_retest_short():
    rows = []
    for _ in range(30):
        rows.append((100, 100.3, 99.7, 100.05))
    # Sweep above the range, bearish displacement, then FVG retest rejection.
    rows += [
        (100.1, 100.8, 100.0, 100.2),
        (100.2, 100.4, 99.9, 100.0),
        (99.1, 99.2, 97.8, 97.9),
        (98.0, 98.3, 97.7, 97.85),
        (99.7, 99.8, 98.9, 99.0),
    ]
    bars = make_candles(rows)
    setup = _find_liquidity_setup(bars, 0.5, sweep_lookback=20, max_age=10)
    assert setup is not None
    assert setup.side == "SHORT"
    assert setup.fvg_high > setup.fvg_low



def test_structure_targets_adapt_to_confirmed_long_liquidity():
    rows = [(100, 100.5, 99.5, 100) for _ in range(20)]
    rows[8] = (100, 103, 99.8, 102)
    bars = make_candles(rows)
    targets = _structure_targets(bars, "LONG", 100, 1)
    assert targets[0] == 103
    assert 100 < targets[0] < targets[1] < targets[2]
    assert all(1.2 <= (target - 100) <= 4.0 for target in targets)


def test_structure_targets_adapt_to_confirmed_short_liquidity():
    rows = [(100, 100.5, 99.5, 100) for _ in range(20)]
    rows[8] = (98, 100.2, 97, 98)
    bars = make_candles(rows)
    targets = _structure_targets(bars, "SHORT", 100, 1)
    assert targets[0] == 97
    assert 100 > targets[0] > targets[1] > targets[2]
    assert all(1.2 <= (100 - target) <= 4.0 for target in targets)


def test_momentum_expansion_requires_breakout_and_volume():
    from hamir_ai.strategy import _momentum_breakout
    rows = [(100, 100.2, 99.8, 100.05) for _ in range(30)]
    rows[-1] = (100.1, 100.55, 100.05, 100.5)
    bars = make_candles(rows)
    bars[-1] = bars[-1].model_copy(update={"volume": 200})
    candidate = _momentum_breakout(bars, "LONG", 0.4)
    assert candidate is not None
    assert candidate.setup_type == "MOMENTUM_EXPANSION_BREAKOUT"
    assert candidate.side == "LONG"
    assert candidate.stop < candidate.entry_reference < candidate.targets[0]


def test_momentum_expansion_rejects_weak_volume():
    from hamir_ai.strategy import _momentum_breakout
    rows = [(100, 100.2, 99.8, 100.05) for _ in range(30)]
    rows[-1] = (100.1, 100.55, 100.05, 100.5)
    bars = make_candles(rows)
    assert _momentum_breakout(bars, "LONG", 0.4) is None


def test_reversal_structure_break_uses_only_pre_sweep_levels():
    from hamir_ai.strategy import _Setup, _has_post_sweep_structure_break
    rows = [(100, 100.3, 99.7, 100.0) for _ in range(12)]
    rows[10] = (99.5, 99.8, 99.0, 99.6)
    rows[11] = (99.7, 101.2, 99.6, 101.0)
    bars = make_candles(rows)
    setup = _Setup('LONG', 10, 11, 100.0, 100.5, 99.0)
    assert _has_post_sweep_structure_break(bars, setup)

def test_5m_impulse_research_requires_aligned_higher_timeframe_bias():
    from hamir_ai.strategy import evaluate_5m_impulse_research
    rows = [(100, 100.2, 99.8, 100.05) for _ in range(230)]
    bars = make_candles(rows, step=300)
    bars[-1] = bars[-1].model_copy(update={
        "open": 100.1, "high": 100.65, "low": 100.0,
        "close": 100.5, "volume": 200,
    })
    assert evaluate_5m_impulse_research(bars, "NEUTRAL") is None
    candidate = evaluate_5m_impulse_research(bars, "LONG")
    assert candidate is not None
    assert candidate.timeframe == "5m"
    assert candidate.setup_type == "M5_IMPULSE_BREAKOUT_RESEARCH"
    assert candidate.side == "LONG"
    assert candidate.stop < candidate.entry_reference < candidate.targets[0]


def test_5m_impulse_research_rejects_insufficient_or_invalid_history():
    from hamir_ai.strategy import evaluate_5m_impulse_research
    rows = [(100, 100.2, 99.8, 100.05) for _ in range(100)]
    assert evaluate_5m_impulse_research(make_candles(rows, step=300), "LONG") is None


def test_strategy_reports_insufficient_history_reason():
    rows = [(100+i*.02, 100.2+i*.02, 99.8+i*.02, 100.05+i*.02) for i in range(100)]
    diagnostics = []
    candidate = evaluate_hsltc(make_candles(rows), [], make_candles(rows, step=3600), diagnostics=diagnostics)
    assert candidate is None
    assert diagnostics and diagnostics[0].startswith('INSUFFICIENT_PRIMARY_15M_HISTORY')

def test_strategy_keeps_unvalidated_momentum_and_countertrend_branches_disabled(monkeypatch):
    import hamir_ai.strategy as strategy
    rows = [(100+i*.02, 100.2+i*.02, 99.8+i*.02, 100.05+i*.02) for i in range(230)]
    bars15 = make_candles(rows)
    bars1h = make_candles(rows, step=3600)
    monkeypatch.setattr(strategy, "_find_liquidity_setup", lambda *_args, **_kwargs: None)
    def momentum_must_not_run(*_args, **_kwargs):
        raise AssertionError("unvalidated momentum branch must remain disabled")
    monkeypatch.setattr(strategy, "_momentum_breakout", momentum_must_not_run)
    diagnostics = []
    assert strategy.evaluate_hsltc(bars15, [], bars1h, diagnostics=diagnostics) is None
    assert diagnostics == ["NO_VALID_LIQUIDITY_SWEEP_FVG_RETEST"]



def test_neutral_1h_falls_back_to_directional_30m_regime(monkeypatch):
    import hamir_ai.strategy as strategy
    from hamir_ai.strategy import _Setup

    rows = [(100+i*.02, 100.2+i*.02, 99.8+i*.02, 100.05+i*.02) for i in range(230)]
    bars15 = make_candles(rows)
    bars30 = make_candles(rows, step=1800)
    bars1h = make_candles(rows, step=3600)
    monkeypatch.setattr(
        strategy, "_directional_bias",
        lambda bars, **kwargs: "NEUTRAL" if bars is bars1h else ("LONG" if bars is bars30 else "NEUTRAL"),
    )
    setup = _Setup("LONG", 220, 221, 104.0, 104.2, bars15[-1].close - 0.3)
    monkeypatch.setattr(
        strategy, "_find_liquidity_setup",
        lambda bars, *_args, **_kwargs: setup if bars is bars15 else None,
    )
    monkeypatch.setattr(strategy, "_has_post_sweep_structure_break", lambda *_args: True)

    diagnostics = []
    candidate = strategy.evaluate_hsltc(bars15, bars30, bars1h, diagnostics=diagnostics)
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.timeframe == "15m"
    assert any("30m regime=long" in reason for reason in candidate.reasons)



def test_short_optional_1h_and_30m_history_falls_back_to_15m(monkeypatch):
    import hamir_ai.strategy as strategy
    rows = [(100+i*.02, 100.2+i*.02, 99.8+i*.02, 100.05+i*.02) for i in range(230)]
    bars15 = make_candles(rows)
    short30 = make_candles(rows[:80], step=1800)
    short1h = make_candles(rows[:80], step=3600)
    monkeypatch.setattr(
        strategy, "_directional_bias",
        lambda bars, **kwargs: "LONG" if bars is bars15 else "NEUTRAL",
    )
    monkeypatch.setattr(strategy, "_find_liquidity_setup", lambda *_args, **_kwargs: None)
    diagnostics = []
    assert strategy.evaluate_hsltc(bars15, short30, short1h, diagnostics=diagnostics) is None
    assert diagnostics == ["NO_VALID_LIQUIDITY_SWEEP_FVG_RETEST"]


def test_neutral_all_timeframes_is_still_rejected(monkeypatch):
    import hamir_ai.strategy as strategy
    rows = [(100+i*.02, 100.2+i*.02, 99.8+i*.02, 100.05+i*.02) for i in range(230)]
    bars15 = make_candles(rows)
    bars30 = make_candles(rows, step=1800)
    bars1h = make_candles(rows, step=3600)
    monkeypatch.setattr(strategy, "_directional_bias", lambda _bars, **kwargs: "NEUTRAL")
    diagnostics = []
    assert strategy.evaluate_hsltc(bars15, bars30, bars1h, diagnostics=diagnostics) is None
    assert diagnostics == ["NEUTRAL_ALL_AVAILABLE_TIMEFRAME_REGIMES"]


def test_long_fvg_exact_lower_boundary_touch_invalidates_before_retest():
    rows = [(100, 100.3, 99.7, 100.05) for _ in range(30)]
    rows += [
        (99.9, 100.0, 99.2, 99.85),
        (99.9, 100.1, 99.8, 100.0),
        (100.9, 102.2, 100.8, 102.1),
        (101.0, 101.5, 100.95, 101.3),
        (100.5, 100.7, 100.1, 100.4),  # exact FVG lower boundary fill
        (100.65, 100.90, 100.30, 100.80),
    ]
    diagnostics = []
    assert _find_liquidity_setup(
        make_candles(rows), 0.5, sweep_lookback=20, max_age=10,
        diagnostics=diagnostics,
    ) is None
    assert diagnostics == ["FVG_FILLED_BEFORE_VALID_RETEST"]


def test_short_fvg_exact_upper_boundary_touch_invalidates_before_retest():
    rows = [(100, 100.3, 99.7, 100.05) for _ in range(30)]
    rows += [
        (100.1, 100.8, 100.0, 100.2),
        (100.2, 100.4, 99.9, 100.0),
        (99.1, 99.2, 97.8, 97.9),
        (98.0, 98.3, 97.7, 97.85),
        (99.5, 99.9, 99.2, 99.7),  # exact FVG upper boundary fill
        (99.7, 99.8, 98.9, 99.0),
    ]
    diagnostics = []
    assert _find_liquidity_setup(
        make_candles(rows), 0.5, sweep_lookback=20, max_age=10,
        diagnostics=diagnostics,
    ) is None
    assert diagnostics == ["FVG_FILLED_BEFORE_VALID_RETEST"]


def _range_series(count=220, step=900, phase=0.0):
    import math
    rows = []
    previous = 100.0
    for i in range(count):
        close = 100.0 + 0.8 * math.sin((i + phase) * 2 * math.pi / 16)
        open_price = previous
        high = max(open_price, close) + 0.15
        low = min(open_price, close) - 0.15
        rows.append((open_price, high, low, close))
        previous = close
    return make_candles(rows, step=step)


def test_range_edge_rejection_research_detects_long_and_maps_range_targets():
    from hamir_ai.strategy import evaluate_range_edge_rejection_research

    bars = _range_series()
    prior_low = min(bar.low for bar in bars[-33:-1])
    last = bars[-1].model_copy(update={
        "open": prior_low + 0.04,
        "high": prior_low + 0.18,
        "low": prior_low - 0.20,
        "close": prior_low + 0.10,
    })
    bars[-1] = last
    candidate = evaluate_range_edge_rejection_research(bars)
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.setup_type == "RANGE_EDGE_REJECTION_RESEARCH"
    assert candidate.stop < candidate.entry_reference < candidate.targets[0] < candidate.targets[1] < candidate.targets[2]


def test_range_edge_rejection_research_detects_short():
    from hamir_ai.strategy import evaluate_range_edge_rejection_research

    bars = _range_series()
    prior_high = max(bar.high for bar in bars[-33:-1])
    bars[-1] = bars[-1].model_copy(update={
        "open": prior_high - 0.04,
        "high": prior_high + 0.20,
        "low": prior_high - 0.18,
        "close": prior_high - 0.10,
    })
    candidate = evaluate_range_edge_rejection_research(bars)
    assert candidate is not None
    assert candidate.side == "SHORT"
    assert candidate.stop > candidate.entry_reference > candidate.targets[0] > candidate.targets[1] > candidate.targets[2]


def test_range_edge_rejection_research_rejects_directional_market_and_bad_timeframe():
    from hamir_ai.strategy import evaluate_range_edge_rejection_research

    trending = make_candles([
        (100+i*.03, 100+i*.03+.2, 100+i*.03-.2, 100+i*.03+.1)
        for i in range(220)
    ])
    diagnostics = []
    assert evaluate_range_edge_rejection_research(trending, diagnostics=diagnostics) is None
    assert "RANGE_REJECTION_DIRECTIONAL_EFFICIENCY_TOO_HIGH" in diagnostics
    assert evaluate_range_edge_rejection_research(_range_series(), timeframe="5m") is None


def test_relaxed_hsltc_profile_is_separate_and_uses_only_declared_threshold_changes(monkeypatch):
    import hamir_ai.strategy as strategy_module

    captured = {}

    def fake_evaluate(*args, **kwargs):
        captured.update(kwargs)
        return None

    monkeypatch.setattr(strategy_module, "evaluate_hsltc", fake_evaluate)
    assert strategy_module.evaluate_hsltc_relaxed_research([], [], []) is None
    assert captured["min_displacement_atr"] == 0.65
    assert captured["fvg_reclaim_fraction"] == 0.40
    assert captured["setup_type"] == "HSLTC_RELAXED_RESEARCH"
    assert strategy_module.evaluate_hsltc.__defaults__ is None


def test_relaxed_hsltc_profile_accepts_40_percent_fvg_reclaim_without_changing_strict_default():
    rows = [(100, 100.3, 99.7, 100.05) for _ in range(30)]
    rows += [
        (99.9, 100.0, 99.2, 99.85),
        (99.9, 100.1, 99.8, 100.0),
        (100.9, 102.2, 100.8, 102.1),
        (101.0, 101.5, 100.95, 101.3),
        (100.40, 100.55, 100.30, 100.45),
    ]
    bars = make_candles(rows)
    assert _find_liquidity_setup(bars, 0.5) is None
    relaxed = _find_liquidity_setup(
        bars, 0.5, min_displacement_atr=0.65, reclaim_fraction=0.40
    )
    assert relaxed is not None
    assert relaxed.side == "LONG"


def test_relaxed_hsltc_profile_uses_research_only_thresholds(monkeypatch):
    import inspect
    import hamir_ai.strategy as strategy_module

    production = strategy_module.evaluate_hsltc
    defaults = inspect.signature(production).parameters
    assert defaults["min_displacement_atr"].default == 0.8
    assert defaults["fvg_reclaim_fraction"].default == 0.5

    captured = {}

    def fake_evaluate(*args, **kwargs):
        captured.update(kwargs)
        return None

    monkeypatch.setattr(strategy_module, "evaluate_hsltc", fake_evaluate)
    assert strategy_module.evaluate_hsltc_relaxed_research([], [], []) is None
    assert captured["min_displacement_atr"] == 0.65
    assert captured["fvg_reclaim_fraction"] == 0.40
    assert captured["setup_type"] == "HSLTC_RELAXED_RESEARCH"


def test_trend_pullback_research_detects_simple_reclaim(monkeypatch):
    import hamir_ai.strategy as strategy

    rows = [(100.0, 100.2, 99.8, 100.0) for _ in range(226)]
    rows += [
        (100.05, 100.10, 99.95, 100.00),
        (100.04, 100.10, 99.94, 100.01),
        (100.03, 100.10, 99.95, 100.02),
        (100.00, 100.40, 99.98, 100.30),
    ]
    bars = make_candles(rows)
    monkeypatch.setattr(strategy, "ema", lambda _values, _period: 100.0)
    monkeypatch.setattr(
        strategy, "_structure_targets",
        lambda _bars, _side, _entry, _risk: (100.9, 101.3, 101.7),
    )

    candidate = strategy.evaluate_trend_pullback_research(bars, "LONG")
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.setup_type == "TREND_EMA20_PULLBACK_RECLAIM_RESEARCH"
    assert candidate.stop < candidate.entry_reference < candidate.targets[0]


def test_trend_pullback_research_rejects_neutral_bias_and_wrong_timeframe():
    from hamir_ai.strategy import evaluate_trend_pullback_research

    rows = [(100, 100.2, 99.8, 100.0) for _ in range(230)]
    bars = make_candles(rows)
    assert evaluate_trend_pullback_research(bars, "NEUTRAL") is None
    assert evaluate_trend_pullback_research(bars, "LONG", timeframe="5m") is None


def test_prevalidated_range_router_candidate_keeps_efficiency_for_explanation(monkeypatch):
    import hamir_ai.strategy as strategy

    bars = make_candles([
        (100.5, 107.0, 99.0, 100.5)
        for _ in range(219)
    ] + [
        (99.5, 100.2, 98.5, 100.1)
    ])
    monkeypatch.setattr(strategy, "atr", lambda *_args, **_kwargs: 1.0)

    candidate = strategy.evaluate_range_edge_rejection_research(
        bars,
        _prevalidated=True,
        _regime_validated=True,
    )

    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.setup_type == "RANGE_EDGE_REJECTION_RESEARCH"
    assert any("range efficiency 0.000" in reason for reason in candidate.reasons)


def test_liquidity_sweep_detector_includes_freshest_valid_long_sequence():
    rows = [(100, 100.3, 99.7, 100.05) for _ in range(30)]
    rows += [
        (99.9, 100.0, 99.2, 99.85),       # sweep
        (99.9, 101.9, 99.8, 101.8),       # displacement
        (101.6, 101.9, 101.1, 101.7),     # FVG completion
        (100.5, 100.95, 100.4, 100.8),   # current-bar FVG retest/reclaim
    ]

    setup = _find_liquidity_setup(make_candles(rows), 0.5)

    assert setup is not None
    assert setup.side == "LONG"
    assert setup.sweep_index == len(rows) - 4
    assert setup.displacement_index == len(rows) - 3


def test_liquidity_sweep_detector_includes_freshest_valid_short_sequence():
    rows = [(100, 100.3, 99.7, 100.05) for _ in range(30)]
    rows += [
        (100.1, 100.8, 100.0, 100.2),     # sweep
        (100.1, 100.2, 98.1, 98.2),       # displacement
        (98.3, 98.7, 98.1, 98.5),         # FVG completion
        (99.5, 99.7, 98.9, 99.1),         # current-bar FVG retest/rejection
    ]

    setup = _find_liquidity_setup(make_candles(rows), 0.5)

    assert setup is not None
    assert setup.side == "SHORT"
    assert setup.sweep_index == len(rows) - 4
    assert setup.displacement_index == len(rows) - 3


def test_sp2l_long_is_independent_of_sweep_and_fvg():
    from hamir_ai.strategy import evaluate_sp2l_research

    rows = [(100.0, 100.02, 99.98, 100.0) for _ in range(40)]
    rows += [
        (100.0, 100.13, 99.99, 100.12),  # directional spike
        (100.11, 100.13, 100.06, 100.08),  # first pullback
        (100.10, 100.16, 100.09, 100.15),  # second-leg break
    ]
    candidate = evaluate_sp2l_research(make_candles(rows))
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.setup_type.startswith("SP2L_")
    assert candidate.stop < candidate.entry_reference < candidate.targets[0]
    assert "FVG" not in candidate.setup_type


def test_sp2l_short_is_directionally_symmetric():
    from hamir_ai.strategy import evaluate_sp2l_research

    rows = [(100.0, 100.02, 99.98, 100.0) for _ in range(40)]
    rows += [
        (100.12, 100.13, 99.99, 100.0),  # directional spike down
        (100.01, 100.06, 99.99, 100.04),  # first pullback
        (100.00, 100.01, 99.94, 99.97),  # second-leg break
    ]
    candidate = evaluate_sp2l_research(make_candles(rows))
    assert candidate is not None
    assert candidate.side == "SHORT"
    assert candidate.stop > candidate.entry_reference > candidate.targets[0]


def test_sp2l_rejects_spike_without_confirmed_second_leg():
    from hamir_ai.strategy import evaluate_sp2l_research

    rows = [(100.0, 100.02, 99.98, 100.0) for _ in range(40)]
    rows += [
        (100.0, 100.13, 99.99, 100.12),
        (100.11, 100.13, 100.06, 100.08),
        (100.10, 100.12, 100.07, 100.09),
    ]
    assert evaluate_sp2l_research(make_candles(rows)) is None


def test_adaptive_research_evaluates_independent_engines_without_short_circuit(monkeypatch):
    from hamir_ai.strategy import MarketRegime, SignalCandidate, evaluate_adaptive_candidates_research

    bars15, bars30, bars1h = make_candles([(100, 100.2, 99.8, 100.05)] * 230), make_candles([(100, 100.2, 99.8, 100.05)] * 230, step=1800), make_candles([(100, 100.2, 99.8, 100.05)] * 230, step=3600)
    candidate = SignalCandidate(
        side="LONG", score=80, entry_reference=100.0, stop=99.0,
        targets=(100.5, 100.7, 101.0), setup_type="TEST_ENGINE",
        reasons=("test",), timeframe="15m",
    )
    calls = []
    monkeypatch.setattr("hamir_ai.strategy.classify_market_regime", lambda *args, **kwargs: MarketRegime(label="TRANSITION"))
    monkeypatch.setattr("hamir_ai.strategy.evaluate_sweep_reclaim_research", lambda *args, **kwargs: calls.append("sweep") or candidate)
    monkeypatch.setattr("hamir_ai.strategy.evaluate_momentum_breakout_research", lambda *args, **kwargs: calls.append("momentum") or candidate)
    monkeypatch.setattr("hamir_ai.strategy.evaluate_sp2l_research", lambda *args, **kwargs: calls.append("sp2l") or candidate)

    diagnostics = []
    candidates = evaluate_adaptive_candidates_research(bars15, bars30, bars1h, diagnostics=diagnostics)

    assert len(candidates) == 6
    assert calls.count("sweep") == 2
    assert calls.count("momentum") == 2
    assert calls.count("sp2l") == 2
    assert "TREND_PULLBACK_15M_EVALUATED" in diagnostics
    assert "TREND_PULLBACK_30M_EVALUATED" in diagnostics
    assert "ADAPTIVE_VALID_CANDIDATES:6" in diagnostics


def test_adaptive_research_rejects_conflicting_engine_directions(monkeypatch):
    from hamir_ai.strategy import MarketRegime, SignalCandidate, evaluate_adaptive_candidates_research

    bars = make_candles([(100, 100.2, 99.8, 100.05)] * 230)
    long_candidate = SignalCandidate("LONG", 80, 100, 99, (101, 102, 103), "LONG", ("test",))
    short_candidate = SignalCandidate("SHORT", 80, 100, 101, (99, 98, 97), "SHORT", ("test",))
    monkeypatch.setattr("hamir_ai.strategy.classify_market_regime", lambda *args, **kwargs: MarketRegime(label="TRANSITION"))
    monkeypatch.setattr("hamir_ai.strategy.evaluate_sweep_reclaim_research", lambda *args, **kwargs: long_candidate)
    monkeypatch.setattr("hamir_ai.strategy.evaluate_momentum_breakout_research", lambda *args, **kwargs: short_candidate)
    monkeypatch.setattr("hamir_ai.strategy.evaluate_sp2l_research", lambda *args, **kwargs: None)

    diagnostics = []
    candidates = evaluate_adaptive_candidates_research(bars, [], [], diagnostics=diagnostics)
    assert candidates == [long_candidate, short_candidate]
    assert "ADAPTIVE_ENGINE_DIRECTION_CONFLICT_REQUIRES_ARBITRATION" in diagnostics
    assert "ADAPTIVE_VALID_CANDIDATES:2" in diagnostics


def test_adaptive_shadow_includes_structure_break_retest_without_fvg_gate(monkeypatch):
    from types import SimpleNamespace
    from hamir_ai import strategy

    candidate = strategy.SignalCandidate(
        side="LONG",
        score=86,
        entry_reference=100.0,
        stop=99.0,
        targets=(102.0, 103.0, 104.0),
        setup_type="STRUCTURE_BREAK_RETEST_RESEARCH",
        reasons=("independent break and retest",),
        timeframe="15m",
    )
    monkeypatch.setattr(
        strategy, "classify_market_regime",
        lambda *args, **kwargs: SimpleNamespace(
            direction="LONG", label="TREND", source_timeframe="15m",
        ),
    )
    monkeypatch.setattr(strategy, "evaluate_sweep_reclaim_research", lambda *a, **k: None)
    monkeypatch.setattr(strategy, "evaluate_momentum_breakout_research", lambda *a, **k: None)
    monkeypatch.setattr(strategy, "evaluate_sp2l_research", lambda *a, **k: None)

    def structure_candidate(bars, bias, *, timeframe="15m", _prevalidated=False):
        assert bias == "LONG"
        return candidate if timeframe == "15m" else None

    monkeypatch.setattr(
        strategy, "evaluate_structure_pullback_research", structure_candidate,
    )
    diagnostics = []
    results = strategy.evaluate_adaptive_candidates_research(
        [object()], [object()], [object()], diagnostics=diagnostics,
        _prevalidated=True,
    )

    assert results == [candidate]
    assert "STRUCTURE_BREAK_RETEST_15M_EVALUATED" in diagnostics
    assert "ADAPTIVE_VALID_CANDIDATES:1" in diagnostics


def test_adaptive_best_research_prefers_highest_score_then_fresher_15m(monkeypatch):
    from hamir_ai import strategy

    older = strategy.SignalCandidate(
        side="LONG", score=82, entry_reference=100, stop=99,
        targets=(102, 103, 104), setup_type="SP2L", reasons=("sp2l",), timeframe="30m",
    )
    fresher = strategy.SignalCandidate(
        side="LONG", score=82, entry_reference=100, stop=99,
        targets=(102, 103, 104), setup_type="MOMENTUM_BREAKOUT", reasons=("momentum",), timeframe="15m",
    )
    monkeypatch.setattr(
        strategy, "evaluate_adaptive_candidates_research",
        lambda *args, **kwargs: [older, fresher],
    )
    selected = strategy.evaluate_adaptive_best_research([], [], [], _prevalidated=True)
    assert selected is fresher


def test_adaptive_best_research_abstains_when_no_candidate(monkeypatch):
    from hamir_ai import strategy

    monkeypatch.setattr(
        strategy, "evaluate_adaptive_candidates_research",
        lambda *args, **kwargs: [],
    )
    assert strategy.evaluate_adaptive_best_research([], [], [], _prevalidated=True) is None



def test_adaptive_research_routes_sp2l_v2_into_paper_funnel(monkeypatch):
    from hamir_ai import strategy
    from hamir_ai import sp2l_v2

    bars = make_candles([(100, 100.2, 99.8, 100.05)] * 230)
    candidate = strategy.SignalCandidate(
        side="LONG", score=84, entry_reference=100.0, stop=99.0,
        targets=(102.0, 103.0, 104.0), setup_type="SP2L_V2_TEST",
        reasons=("test",), timeframe="15m",
    )
    monkeypatch.setattr(
        strategy, "classify_market_regime",
        lambda *args, **kwargs: strategy.MarketRegime(label="TRANSITION"),
    )
    monkeypatch.setattr(
        sp2l_v2, "evaluate_sp2l_v2_research",
        lambda *args, **kwargs: candidate,
    )
    diagnostics = []
    results = strategy.evaluate_adaptive_candidates_research(
        bars, [], [], diagnostics=diagnostics,
    )
    assert candidate in results
    assert "SP2L_V2_15M_EVALUATED" in diagnostics
