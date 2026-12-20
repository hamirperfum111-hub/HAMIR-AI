from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import _Setup, evaluate_hsltc


def _series(step, count=230):
    return [
        Candle(timestamp=1_700_000_000 + i * step, open=100+i*.03,
               high=100.2+i*.03, low=99.8+i*.03, close=100.1+i*.03, volume=100)
        for i in range(count)
    ]


def test_strategy_uses_30m_as_independent_fallback_when_15m_has_no_setup(monkeypatch):
    import hamir_ai.strategy as strategy

    bars15 = _series(900)
    bars30 = _series(1800)
    bars1h = _series(3600)
    _add_15m_structure_break(bars15, "LONG")
    fake_setup = _Setup("LONG", 210, 212, 106.0, 107.0, 105.5)
    calls = {"n": 0}

    def setup_for_timeframe(candles, _atr_value):
        calls["n"] += 1
        return None if calls["n"] == 1 else fake_setup

    monkeypatch.setattr(strategy, "_find_liquidity_setup", setup_for_timeframe)
    # This test isolates 30m fallback selection; BOS confirmation is tested separately.
    monkeypatch.setattr(strategy, "_has_post_sweep_structure_break", lambda candles, setup: True)
    result = evaluate_hsltc(bars15, bars30, bars1h)
    assert result is not None
    assert result.timeframe == "30m"
    assert any("30m liquidity sweep" in reason for reason in result.reasons)


def test_strategy_does_not_require_30m_when_not_supplied():
    bars15 = _series(900)
    bars1h = _series(3600)
    # A missing 30m series preserves backwards-compatible research callers.
    result = evaluate_hsltc(bars15, [], bars1h)
    assert result is None



def test_aligned_30m_setup_is_not_hidden_by_countertrend_15m_setup(monkeypatch):
    import hamir_ai.strategy as strategy

    bars15 = _series(900)
    bars30 = _series(1800)
    bars1h = _series(3600)
    _add_15m_structure_break(bars15, "LONG")
    short_setup = _Setup("SHORT", 210, 212, 106.0, 107.0, 107.5)
    long_setup = _Setup("LONG", 210, 212, 106.0, 107.0, 105.5)

    def setup_for_timeframe(candles, _atr_value):
        return short_setup if candles is bars15 else long_setup

    monkeypatch.setattr(strategy, "_find_liquidity_setup", setup_for_timeframe)
    monkeypatch.setattr(strategy, "_has_post_sweep_structure_break", lambda candles, setup: True)
    result = evaluate_hsltc(bars15, bars30, bars1h)
    assert result is not None
    assert result.side == "LONG"
    assert result.timeframe == "30m"


def test_30m_setup_is_used_when_15m_bos_fails(monkeypatch):
    import hamir_ai.strategy as strategy

    bars15 = _series(900)
    bars30 = _series(1800)
    bars1h = _series(3600)
    _add_15m_structure_break(bars15, "LONG")
    fake_setup = _Setup("LONG", 210, 212, 106.0, 107.0, 105.5)

    monkeypatch.setattr(strategy, "_find_liquidity_setup", lambda candles, _atr_value: fake_setup)
    monkeypatch.setattr(
        strategy, "_has_post_sweep_structure_break",
        lambda candles, setup: candles is bars30,
    )
    result = evaluate_hsltc(bars15, bars30, bars1h)
    assert result is not None
    assert result.timeframe == "30m"



def _down_series(step, count=230):
    return [
        Candle(timestamp=1_700_000_000 + i * step, open=150-i*.15+.02,
               high=150-i*.15+.2, low=150-i*.15-.2,
               close=150-i*.15, volume=100)
        for i in range(count)
    ]


def _add_15m_structure_break(bars, side):
    last = bars[-1]
    prior = bars[-5:-1]
    if side == "LONG":
        level = max(c.high for c in prior)
        bars[-1] = Candle(timestamp=last.timestamp, open=level - 0.2,
                          high=level + 0.3, low=level - 0.3,
                          close=level + 0.1, volume=last.volume)
    else:
        level = min(c.low for c in prior)
        bars[-1] = Candle(timestamp=last.timestamp, open=level + 0.2,
                          high=level + 0.3, low=level - 0.3,
                          close=level - 0.1, volume=last.volume)
    return bars



def test_30m_short_is_rejected_when_15m_structure_is_still_rising(monkeypatch):
    import hamir_ai.strategy as strategy

    bars15 = _series(900)
    bars30 = _series(1800)
    bars1h = _down_series(3600)
    fake_setup = _Setup("SHORT", 210, 212, 106.0, 107.0, 107.5)
    monkeypatch.setattr(
        strategy, "_find_liquidity_setup",
        lambda candles, _atr_value, **kwargs: fake_setup if candles is bars30 else None,
    )
    monkeypatch.setattr(strategy, "_has_post_sweep_structure_break", lambda candles, setup: True)
    diagnostics = []
    result = evaluate_hsltc(bars15, bars30, bars1h, diagnostics=diagnostics)
    assert result is None
    assert diagnostics[-1] == "NO_15M_EXECUTION_STRUCTURE_BREAK_FOR_30M_SETUP"


def test_30m_short_is_allowed_after_15m_local_break_down(monkeypatch):
    import hamir_ai.strategy as strategy

    bars15 = _series(900)
    bars30 = _series(1800)
    bars1h = _down_series(3600)
    _add_15m_structure_break(bars15, "SHORT")
    fake_setup = _Setup("SHORT", 210, 212, 106.0, 107.0, 107.5)
    monkeypatch.setattr(
        strategy, "_find_liquidity_setup",
        lambda candles, _atr_value: fake_setup if candles is bars30 else None,
    )
    monkeypatch.setattr(strategy, "_has_post_sweep_structure_break", lambda candles, setup: True)
    result = evaluate_hsltc(bars15, bars30, bars1h)
    assert result is not None
    assert result.side == "SHORT"
    assert result.timeframe == "30m"



def test_15m_execution_confirmation_uses_three_bar_micro_structure():
    from hamir_ai.strategy import _has_15m_execution_structure_break

    bars = _series(900)
    last = bars[-1]
    prior_three_low = min(c.low for c in bars[-4:-1])
    prior_four_low = min(c.low for c in bars[-5:-1])
    assert prior_four_low < prior_three_low
    close = (prior_three_low + prior_four_low) / 2
    bars[-1] = Candle(
        timestamp=last.timestamp,
        open=close + 0.2,
        high=close + 0.3,
        low=close - 0.3,
        close=close,
        volume=last.volume,
    )
    assert _has_15m_execution_structure_break(bars, "SHORT")
    assert not _has_15m_execution_structure_break(bars, "SHORT", lookback=4)
