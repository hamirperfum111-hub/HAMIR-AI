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
    assert diagnostics == ["TRANSITION_REGIME_ABSTAIN"]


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
