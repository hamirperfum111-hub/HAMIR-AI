from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import _find_liquidity_setup, _structure_targets, evaluate_hsltc


def make_candles(rows, step=900):
    return [
        Candle(timestamp=1_700_000_000 + i * step, open=o, high=h, low=l, close=c, volume=100)
        for i, (o, h, l, c) in enumerate(rows)
    ]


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
    assert diagnostics and diagnostics[0].startswith('INSUFFICIENT_HISTORY')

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

def _pivot_wave_rows(count=48, expanding=False):
    rows = []
    for i in range(count):
        phase = i % 6
        drift = (0.12 * i if not expanding or phase != 5 else -0.12 * i)
        swing = 1.8 if phase == 2 else (-1.8 if phase == 5 else 0.0)
        center = 100.0 + drift + swing
        rows.append((center, center + 0.25, center - 0.25, center))
    return rows


def test_directional_bias_uses_confirmed_structure_when_ema_is_neutral(monkeypatch):
    import hamir_ai.strategy as strategy

    rows = [(100.0, 100.5, 99.5, 100.1) for _ in range(190)]
    rows.extend(_pivot_wave_rows())
    bars = make_candles(rows, step=3600)
    monkeypatch.setattr(strategy, "ema", lambda _values, _period: 101.0)
    assert strategy._directional_bias(bars) == "LONG"


def test_structure_fallback_rejects_expanding_range_without_higher_lows():
    from hamir_ai.strategy import _structure_directional_bias

    rows = [(100.0, 100.5, 99.5, 100.1) for _ in range(20)]
    rows.extend(_pivot_wave_rows(expanding=True))
    assert _structure_directional_bias(make_candles(rows, step=3600)) == "NEUTRAL"


def test_structure_fallback_requires_confirmed_pivots():
    from hamir_ai.strategy import _structure_directional_bias

    rows = [(100.0 + i, 100.5 + i, 99.5 + i, 100.1 + i) for i in range(50)]
    assert _structure_directional_bias(make_candles(rows, step=3600)) == "NEUTRAL"
