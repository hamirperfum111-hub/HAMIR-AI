import pytest

from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import SignalCandidate


def _series(count=260, step=900, drift=0.15):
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

    c15 = _series(1000, 900)
    c30 = _series(500, 1800)
    c60 = _series(260, 3600)
    bias_calls = []

    def bias(bars):
        bias_calls.append(bars[-1].timestamp if bars else None)
        return "LONG"

    def candidate(bars, side, *, timeframe):
        assert side == "LONG"
        price = bars[-1].close
        return SignalCandidate(
            side="LONG", score=86, entry_reference=price,
            stop=price - 0.8, targets=(price + 1.5, price + 2.5, price + 3.5),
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
    assert all(any(row["role"] == "signal" for row in t.candle_context) for t in trades)
    assert bias_calls
    first_decision = c15[800].timestamp + 900
    expected_last_closed_1h = max(
        bar.timestamp for bar in c60 if bar.timestamp + 3600 <= first_decision
    )
    assert bias_calls[0] == expected_last_closed_1h


def test_structure_pullback_research_simulator_rejects_negative_costs():
    import hamir_ai.backtest as module
    with pytest.raises(ValueError):
        module.simulate_structure_pullback_research(
            "TEST", _series(), _series(step=1800), _series(step=3600),
            fee_bps=-1,
        )
