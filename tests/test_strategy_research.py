from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import evaluate_structure_pullback_research


def _pullback_series(side: str):
    bars = [
        Candle(
            timestamp=1_700_000_000 + i * 900,
            open=100.0, high=100.2, low=99.8, close=100.0, volume=100,
        )
        for i in range(221)
    ]
    if side == "LONG":
        bars.append(Candle(
            timestamp=1_700_000_000 + 221 * 900,
            open=100.0, high=100.7, low=99.95, close=100.65, volume=180,
        ))
        for i in range(222, 229):
            bars.append(Candle(
                timestamp=1_700_000_000 + i * 900,
                open=100.25, high=100.45, low=100.15, close=100.30, volume=100,
            ))
        bars.append(Candle(
            timestamp=1_700_000_000 + 229 * 900,
            open=100.45, high=100.9, low=100.35, close=100.8, volume=140,
        ))
    else:
        bars.append(Candle(
            timestamp=1_700_000_000 + 221 * 900,
            open=100.0, high=100.05, low=99.3, close=99.35, volume=180,
        ))
        for i in range(222, 229):
            bars.append(Candle(
                timestamp=1_700_000_000 + i * 900,
                open=99.75, high=99.85, low=99.55, close=99.70, volume=100,
            ))
        bars.append(Candle(
            timestamp=1_700_000_000 + 229 * 900,
            open=99.55, high=99.65, low=99.1, close=99.2, volume=140,
        ))
    return bars


def test_structure_pullback_research_detects_long_without_sweep():
    bars = _pullback_series("LONG")
    candidate = evaluate_structure_pullback_research(bars, "LONG")
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.setup_type == "STRUCTURE_BREAK_RETEST_RESEARCH"
    assert candidate.timeframe == "15m"
    assert candidate.stop < candidate.entry_reference < candidate.targets[0]


def test_structure_pullback_research_detects_short_without_sweep():
    bars = _pullback_series("SHORT")
    candidate = evaluate_structure_pullback_research(bars, "SHORT")
    assert candidate is not None
    assert candidate.side == "SHORT"
    assert candidate.setup_type == "STRUCTURE_BREAK_RETEST_RESEARCH"
    assert candidate.targets[0] < candidate.entry_reference < candidate.stop


def test_structure_pullback_research_requires_higher_timeframe_bias():
    assert evaluate_structure_pullback_research(_pullback_series("LONG"), "NEUTRAL") is None
    assert evaluate_structure_pullback_research(_pullback_series("LONG"), "SHORT") is None


def test_structure_pullback_research_rejects_flat_no_breakout():
    bars = _pullback_series("LONG")
    bars[220:] = [
        Candle(
            timestamp=bar.timestamp, open=100.0, high=100.2,
            low=99.8, close=100.0, volume=100,
        )
        for bar in bars[220:]
    ]
    assert evaluate_structure_pullback_research(bars, "LONG") is None


def test_structure_pullback_research_rejects_invalid_timeframe_or_history():
    bars = _pullback_series("LONG")
    assert evaluate_structure_pullback_research(bars, "LONG", timeframe="1h") is None
    assert evaluate_structure_pullback_research(bars[:100], "LONG") is None


def test_structure_pullback_research_is_not_called_by_production_strategy(monkeypatch):
    import hamir_ai.strategy as strategy

    flat15 = [
        Candle(
            timestamp=1_700_000_000 + i * 900,
            open=100, high=100.2, low=99.8, close=100, volume=100,
        )
        for i in range(230)
    ]
    flat30 = [
        Candle(
            timestamp=1_700_000_000 + i * 1800,
            open=100, high=100.2, low=99.8, close=100, volume=100,
        )
        for i in range(230)
    ]
    flat1h = [
        Candle(
            timestamp=1_700_000_000 + i * 3600,
            open=100, high=100.2, low=99.8, close=100, volume=100,
        )
        for i in range(230)
    ]

    def research_must_not_run(*args, **kwargs):
        raise AssertionError("research-only structure branch entered production")

    monkeypatch.setattr(strategy, "evaluate_structure_pullback_research", research_must_not_run)
    diagnostics = []
    assert strategy.evaluate_hsltc(flat15, flat30, flat1h, diagnostics=diagnostics) is None


def test_structure_pullback_research_rejects_retest_that_loses_broken_level():
    bars = _pullback_series("LONG")
    bar = bars[224]
    bars[224] = Candle(
        timestamp=bar.timestamp, open=100.15, high=100.25,
        low=99.9, close=99.95, volume=bar.volume,
    )
    assert evaluate_structure_pullback_research(bars, "LONG") is None


def test_structure_pullback_research_rejects_overextended_breakout():
    bars = _pullback_series("LONG")
    breakout = bars[221]
    bars[221] = Candle(
        timestamp=breakout.timestamp, open=100.0, high=102.0,
        low=99.95, close=101.8, volume=breakout.volume,
    )
    assert evaluate_structure_pullback_research(bars, "LONG") is None
