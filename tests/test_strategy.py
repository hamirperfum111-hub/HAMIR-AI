from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import _find_liquidity_setup, evaluate_hsltc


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
        (98.0, 98.2, 97.9, 97.95),
    ]
    bars = make_candles(rows)
    setup = _find_liquidity_setup(bars, 0.5, sweep_lookback=20, max_age=10)
    assert setup is not None
    assert setup.side == "SHORT"
    assert setup.fvg_high > setup.fvg_low
