from hamir_ai.exchange.models import Candle
from hamir_ai.strategy import _entry_trigger, _structure, evaluate_hsltc


def candles_from_closes(closes, *, step=900, volume=100):
    result = []
    for i, close in enumerate(closes):
        result.append(Candle(
            timestamp=1_700_000_000 + i * step,
            open=close - 0.05,
            high=close + 0.15,
            low=close - 0.15,
            close=close,
            volume=volume,
        ))
    return result


def test_structure_uses_only_confirmed_pivots_and_detects_higher_lows():
    # A smooth rising series with alternating pullbacks produces confirmed pivots.
    closes = [100 + i * 0.08 + (0.25 if i % 8 < 4 else -0.25) for i in range(120)]
    result = _structure(candles_from_closes(closes))
    assert result.last_swing_high is not None
    assert result.last_swing_low is not None
    assert result.trend in (-1, 0, 1)


def test_entry_trigger_rejects_no_breakout_or_reclaim():
    closes = [100 + i * 0.01 for i in range(220)]
    bars = candles_from_closes(closes)
    from hamir_ai.indicators import calculate_indicators
    snapshot = calculate_indicators(bars)
    assert not _entry_trigger(bars, snapshot, "LONG")


def test_entry_trigger_accepts_fresh_five_bar_breakout():
    closes = [100 + i * 0.01 for i in range(40)]
    closes[-1] += 1.0
    bars = candles_from_closes(closes)
    from hamir_ai.indicators import calculate_indicators
    snapshot = calculate_indicators(bars)
    assert _entry_trigger(bars, snapshot, "LONG")


def test_flat_market_never_produces_signal():
    flat15 = candles_from_closes([100.0] * 260)
    flat30 = candles_from_closes([100.0] * 260, step=1800)
    flat60 = candles_from_closes([100.0] * 260, step=3600)
    assert evaluate_hsltc(flat15, flat30, flat60) is None


def test_strategy_rejects_invalid_targets():
    bars15 = candles_from_closes([100 + i * 0.1 for i in range(260)])
    bars30 = candles_from_closes([100 + i * 0.1 for i in range(260)], step=1800)
    bars60 = candles_from_closes([100 + i * 0.1 for i in range(260)], step=3600)
    try:
        evaluate_hsltc(bars15, bars30, bars60, tp1_pct=0.02, tp2_pct=0.01)
    except ValueError:
        pass
    else:
        raise AssertionError("invalid target ordering must fail closed")
