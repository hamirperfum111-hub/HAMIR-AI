from hamir_ai.exchange.models import Candle
from hamir_ai.indicators import adx, atr, bollinger, calculate_indicators, ema, rsi, vwap


def make_candles(count=220):
    return [
        Candle(
            timestamp=1_700_000_000 + i * 900,
            open=100 + i * 0.1,
            high=101 + i * 0.1,
            low=99 + i * 0.1,
            close=100.5 + i * 0.1,
            volume=10 + i % 5,
        )
        for i in range(count)
    ]


def test_ema_and_rsi_basic_ranges():
    values = [float(i) for i in range(1, 31)]
    assert ema(values, 10) > ema(values, 20)
    assert 0 <= rsi(values, 14) <= 100
    assert rsi(values, 14) == 100


def test_atr_adx_and_bollinger_are_finite():
    candles = make_candles()
    assert atr(candles, 14) > 0
    assert 0 <= adx(candles, 14) <= 100
    upper, middle, lower = bollinger([c.close for c in candles], 20)
    assert upper > middle > lower


def test_vwap_requires_volume():
    candles = make_candles()
    assert vwap(candles) > 0
    no_volume = [c.model_copy(update={"volume": 0}) for c in candles]
    try:
        vwap(no_volume)
    except ValueError:
        pass
    else:
        raise AssertionError("VWAP must reject zero volume")


def test_indicator_snapshot_is_strategy_neutral_and_complete():
    snapshot = calculate_indicators(make_candles())
    assert snapshot.ema20 > 0
    assert 0 <= snapshot.rsi14 <= 100
    assert 0 <= snapshot.adx14 <= 100
    assert snapshot.atr14 > 0
    assert snapshot.bollinger_upper20 > snapshot.bollinger_lower20


def test_optimized_ema_series_matches_scalar_ema():
    from hamir_ai.indicators import _ema_series
    values = [float((i * 7) % 19) for i in range(250)]
    assert _ema_series(values, 26)[-1] == ema(values, 26)


def test_indicator_validation_rejects_malformed_ohlcv():
    from hamir_ai.indicators import calculate_indicators
    import pytest
    candles = make_candles()
    malformed = candles[-1].model_copy(update={"high": candles[-1].low - 1})
    with pytest.raises(ValueError, match="invalid OHLCV"):
        calculate_indicators(candles[:-1] + [malformed])
