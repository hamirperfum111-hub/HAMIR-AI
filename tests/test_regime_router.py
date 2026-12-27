from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import (
    MarketRegime,
    SignalCandidate,
    classify_market_regime,
    evaluate_regime_router_research,
)


def candles(rows=230):
    return [
        Candle(
            timestamp=1_700_000_000 + i * 900,
            open=100.0,
            high=103.0,
            low=97.0,
            close=100.0,
            volume=100.0,
        )
        for i in range(rows)
    ]


def test_regime_classifier_prefers_first_non_neutral_higher_timeframe(monkeypatch):
    bars15, bars30, bars1h = candles(), candles(), candles()
    monkeypatch.setattr(
        "hamir_ai.strategy._directional_bias",
        lambda bars, **kwargs: "LONG" if bars is bars30 else "NEUTRAL",
    )

    regime = classify_market_regime(bars15, bars30, bars1h, _prevalidated=True)

    assert regime == MarketRegime(label="TREND", direction="LONG", source_timeframe="30m")


def test_regime_classifier_detects_low_efficiency_range(monkeypatch):
    bars = candles()
    monkeypatch.setattr("hamir_ai.strategy._directional_bias", lambda *args, **kwargs: "NEUTRAL")
    monkeypatch.setattr("hamir_ai.strategy.atr", lambda *args, **kwargs: 1.0)

    regime = classify_market_regime(bars, [], [], _prevalidated=True)

    assert regime.label == "RANGE"
    assert regime.direction == "NEUTRAL"
    assert regime.efficiency_ratio == 0.0
    assert regime.range_atr == 6.0


def test_regime_router_abstains_in_transition_instead_of_forcing_a_setup(monkeypatch):
    bars = candles()
    monkeypatch.setattr(
        "hamir_ai.strategy.classify_market_regime",
        lambda *args, **kwargs: MarketRegime(label="TRANSITION"),
    )
    diagnostics = []

    candidate = evaluate_regime_router_research(bars, [], bars, diagnostics=diagnostics)

    assert candidate is None
    assert "TRANSITION_REGIME_ABSTAIN" in diagnostics


def test_regime_router_sends_trend_only_to_trend_pullback_engine(monkeypatch):
    bars15, bars30, bars1h = candles(), candles(), candles()
    expected = SignalCandidate(
        side="LONG", score=80, entry_reference=100.0, stop=99.0,
        targets=(102.0, 103.0, 104.0), setup_type="TEST_TREND",
        reasons=("test",), timeframe="15m",
    )
    calls = []
    monkeypatch.setattr(
        "hamir_ai.strategy.classify_market_regime",
        lambda *args, **kwargs: MarketRegime(label="TREND", direction="LONG", source_timeframe="1h"),
    )
    monkeypatch.setattr(
        "hamir_ai.strategy.evaluate_trend_pullback_research",
        lambda bars, bias, **kwargs: calls.append((bars, bias)) or expected,
    )
    monkeypatch.setattr(
        "hamir_ai.strategy.evaluate_range_edge_rejection_research",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("range engine must not run")),
    )

    candidate = evaluate_regime_router_research(bars15, bars30, bars1h)

    assert candidate is expected
    assert calls == [(bars15, "LONG")]



def test_regime_classifier_can_detect_a_30m_range_when_15m_history_is_short(monkeypatch):
    bars15, bars30 = candles(219), candles(230)
    monkeypatch.setattr("hamir_ai.strategy._directional_bias", lambda *args, **kwargs: "NEUTRAL")
    monkeypatch.setattr("hamir_ai.strategy.atr", lambda *args, **kwargs: 1.0)

    regime = classify_market_regime(bars15, bars30, [], _prevalidated=True)

    assert regime.label == "RANGE"
    assert regime.source_timeframe == "30m"


def test_regime_router_uses_the_timeframe_that_established_the_range(monkeypatch):
    bars15, bars30, bars1h = candles(), candles(), candles()
    expected = SignalCandidate(
        side="SHORT", score=80, entry_reference=100.0, stop=101.0,
        targets=(98.0, 97.0, 96.0), setup_type="TEST_RANGE",
        reasons=("test",), timeframe="30m",
    )
    calls = []
    monkeypatch.setattr(
        "hamir_ai.strategy.classify_market_regime",
        lambda *args, **kwargs: MarketRegime(label="RANGE", source_timeframe="30m"),
    )
    def fake_range(bars, *, timeframe, **kwargs):
        calls.append(timeframe)
        return expected if timeframe == "30m" else None
    monkeypatch.setattr("hamir_ai.strategy.evaluate_range_edge_rejection_research", fake_range)

    candidate = evaluate_regime_router_research(bars15, bars30, bars1h)

    assert candidate is expected
    assert calls == ["30m"]



def test_local_range_is_not_hidden_by_higher_timeframe_direction(monkeypatch):
    bars15, bars30, bars1h = candles(), candles(), candles()
    monkeypatch.setattr(
        "hamir_ai.strategy._directional_bias",
        lambda bars, **kwargs: "LONG" if bars is bars1h else "NEUTRAL",
    )
    monkeypatch.setattr("hamir_ai.strategy.atr", lambda *args, **kwargs: 1.0)

    regime = classify_market_regime(bars15, bars30, bars1h, _prevalidated=True)

    assert regime.label == "RANGE"
    assert regime.direction == "LONG"
    assert regime.source_timeframe == "15m"


def test_range_router_rejects_countertrend_edge_fade_when_context_exists(monkeypatch):
    bars15, bars30, bars1h = candles(), candles(), candles()
    countertrend = SignalCandidate(
        side="SHORT", score=80, entry_reference=100.0, stop=101.0,
        targets=(98.0, 97.0, 96.0), setup_type="TEST_COUNTERTREND",
        reasons=("test",), timeframe="15m",
    )
    diagnostics = []
    monkeypatch.setattr(
        "hamir_ai.strategy.classify_market_regime",
        lambda *args, **kwargs: MarketRegime(
            label="RANGE", direction="LONG", source_timeframe="15m",
        ),
    )
    monkeypatch.setattr(
        "hamir_ai.strategy.evaluate_range_edge_rejection_research",
        lambda *args, **kwargs: countertrend,
    )

    candidate = evaluate_regime_router_research(
        bars15, bars30, bars1h, diagnostics=diagnostics,
    )

    assert candidate is None
    assert "RANGE_REJECTION_COUNTERTREND_TO_HIGHER_TIMEFRAME_CONTEXT" in diagnostics


def test_transition_router_tries_sweep_reclaim_before_abstaining(monkeypatch):
    bars = candles()
    expected = SignalCandidate(
        side="LONG", score=78, entry_reference=100.0, stop=99.0,
        targets=(102.0, 103.0, 104.0), setup_type="TEST_SWEEP_RECLAIM",
        reasons=("test",), timeframe="15m",
    )
    calls = []
    monkeypatch.setattr(
        "hamir_ai.strategy.classify_market_regime",
        lambda *args, **kwargs: MarketRegime(label="TRANSITION"),
    )
    monkeypatch.setattr(
        "hamir_ai.strategy.evaluate_sweep_reclaim_research",
        lambda bars, **kwargs: calls.append("sweep") or expected,
    )
    monkeypatch.setattr(
        "hamir_ai.strategy.evaluate_momentum_breakout_research",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("breakout should not run")),
    )
    candidate = evaluate_regime_router_research(bars, [], [], diagnostics=[])
    assert candidate is expected
    assert calls == ["sweep"]


def test_trend_router_uses_aligned_sweep_reclaim_after_pullback_fails(monkeypatch):
    bars15, bars30, bars1h = candles(), candles(), candles()
    expected = SignalCandidate(
        side="SHORT", score=78, entry_reference=100.0, stop=101.0,
        targets=(98.0, 97.0, 96.0), setup_type="TEST_SWEEP_RECLAIM",
        reasons=("test",), timeframe="15m",
    )
    calls = []
    monkeypatch.setattr(
        "hamir_ai.strategy.classify_market_regime",
        lambda *args, **kwargs: MarketRegime(label="TREND", direction="SHORT", source_timeframe="1h"),
    )
    monkeypatch.setattr("hamir_ai.strategy.evaluate_trend_pullback_research", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        "hamir_ai.strategy.evaluate_sweep_reclaim_research",
        lambda bars, **kwargs: calls.append(bars) or expected,
    )
    monkeypatch.setattr(
        "hamir_ai.strategy.evaluate_momentum_breakout_research",
        lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("breakout should not run")),
    )
    candidate = evaluate_regime_router_research(bars15, bars30, bars1h)
    assert candidate is expected
    assert calls == [bars15]
