from hamir_ai.exchange.models import Candle
from hamir_ai.super_risky_strategy import _safe_leverage, _valid_5m, evaluate_super_risky_5m


def test_leverage_requires_margin_headroom_and_caps_at_50():
    assert _safe_leverage(0.001, 0.005, 10) == 50
    assert _safe_leverage(0.02, 0.005, 10) is None
    assert _safe_leverage(0.001, 0.04, 10) is None


def test_5m_series_rejects_gaps_and_duplicates():
    candles = [Candle(timestamp=1_800_000_000 + i * 300, open=100, high=101, low=99, close=100, volume=1) for i in range(220)]
    assert _valid_5m(candles)
    assert not _valid_5m(candles[:-1] + [candles[-1].model_copy(update={"timestamp": candles[-1].timestamp + 600})])


def test_candidate_requires_venue_margin_rate():
    candles = [Candle(timestamp=1_800_000_000 + i * 300, open=100, high=101, low=99, close=100, volume=1) for i in range(220)]
    assert evaluate_super_risky_5m(candles, maintenance_margin_rate=None, round_trip_cost_bps=10) is None
