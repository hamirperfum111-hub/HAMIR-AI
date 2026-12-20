import pytest

from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import SignalCandidate


def _series(count=1000, step=900, drift=0.15):
    bars = []
    for i in range(count):
        close = 100 + i * drift
        bars.append(Candle(
            timestamp=1_700_000_000 + i * step,
            open=close - 0.02,
            high=close + 0.2,
            low=close - 0.2,
            close=close,
            volume=100,
        ))
    return bars


def test_structure_pullback_research_simulator_uses_next_bar_and_closed_context(monkeypatch):
    import hamir_ai.backtest as module

    c15, c30, c60 = _series(), _series(500, 1800), _series(260, 3600)
    bias_calls = []

    def bias(bars):
        bias_calls.append(bars[-1].timestamp if bars else None)
        return "LONG"

    def candidate(bars, side, *, timeframe):
        assert 220 <= len(bars) <= 500
        price = bars[-1].close
        return SignalCandidate(
            side="LONG", score=86, entry_reference=price,
            stop=price - 1, targets=(price + 2, price + 3, price + 4),
            setup_type="STRUCTURE_BREAK_RETEST_RESEARCH",
            reasons=("test",), timeframe=timeframe,
        )

    monkeypatch.setattr(module, "_directional_bias", bias)
    monkeypatch.setattr(module, "evaluate_structure_pullback_research", candidate)
    trades = module.simulate_structure_pullback_research(
        "TEST", c15, c30, c60, fee_bps=0, slippage_bps=0,
        max_hold_bars=4,
    )
    assert trades
    assert all(t.setup_type == "STRUCTURE_BREAK_RETEST_RESEARCH" for t in trades)
    assert all(t.entry_time == t.signal_time + 900 for t in trades)
    assert all(t.candle_context for t in trades)
    assert trades[0].stop == pytest.approx(c15[800].close - 1)
    assert trades[0].tp1 == pytest.approx(c15[800].close + 2)
    assert bias_calls
    first_decision = c15[800].timestamp + 900
    expected_last_closed_1h = max(
        bar.timestamp for bar in c60 if bar.timestamp + 3600 <= first_decision
    )
    assert bias_calls[0] == expected_last_closed_1h


def test_structure_pullback_research_rejects_stale_next_bar_gap(monkeypatch):
    import hamir_ai.backtest as module

    c15, c30, c60 = _series(), _series(500, 1800), _series(260, 3600)
    monkeypatch.setattr(module, "_directional_bias", lambda bars: "LONG")

    def candidate(bars, side, *, timeframe):
        price = bars[-1].close
        return SignalCandidate(
            side="LONG", score=86, entry_reference=price,
            stop=price - 0.2, targets=(price + 1, price + 2, price + 3),
            setup_type="STRUCTURE_BREAK_RETEST_RESEARCH",
            reasons=("test",), timeframe=timeframe,
        )

    monkeypatch.setattr(module, "evaluate_structure_pullback_research", candidate)
    trades = module.simulate_structure_pullback_research(
        "TEST", c15, c30, c60, fee_bps=0, slippage_bps=0,
        max_hold_bars=4,
    )
    assert trades == []


def test_structure_pullback_research_rejects_negative_costs():
    import hamir_ai.backtest as module
    with pytest.raises(ValueError):
        module.simulate_structure_pullback_research(
            "TEST", _series(), _series(500, 1800), _series(260, 3600),
            fee_bps=-1,
        )


def test_structure_pullback_detector_finds_long_break_retest_without_liquidity_sweep():
    from hamir_ai.strategy import evaluate_structure_pullback_research

    rows = [(100.0, 100.3, 99.7, 100.05) for _ in range(230)]
    rows[227] = (100.0, 101.0, 99.9, 100.8)   # bullish range break
    rows[228] = (100.45, 100.55, 100.25, 100.4)  # controlled retest
    rows[229] = (100.45, 100.9, 100.35, 100.8)  # reclaim trigger
    bars = [
        Candle(timestamp=1_700_000_000 + i * 900, open=o, high=h, low=l, close=c, volume=100)
        for i, (o, h, l, c) in enumerate(rows)
    ]
    candidate = evaluate_structure_pullback_research(bars, "LONG")
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.setup_type == "STRUCTURE_BREAK_RETEST_RESEARCH"


def test_structure_pullback_detector_finds_short_break_retest_without_liquidity_sweep():
    from hamir_ai.strategy import evaluate_structure_pullback_research

    rows = [(100.0, 100.3, 99.7, 100.05) for _ in range(230)]
    rows[227] = (100.0, 100.1, 99.0, 99.2)   # bearish range break
    rows[228] = (99.55, 99.75, 99.45, 99.6)  # controlled retest
    rows[229] = (99.55, 99.65, 99.2, 99.3)   # breakdown trigger
    bars = [
        Candle(timestamp=1_700_000_000 + i * 900, open=o, high=h, low=l, close=c, volume=100)
        for i, (o, h, l, c) in enumerate(rows)
    ]
    candidate = evaluate_structure_pullback_research(bars, "SHORT")
    assert candidate is not None
    assert candidate.side == "SHORT"
    assert candidate.setup_type == "STRUCTURE_BREAK_RETEST_RESEARCH"
