from hamir_ai.exchange.models import Candle
from hamir_ai.gold_strategy import evaluate_gold_15m, evaluate_gold_30m, evaluate_gold_breakout_retest_research


def _series(count, interval, start, down=False):
    result = []
    for i in range(count):
        close = 100.0 - (i * 0.01 if down else 0.0)
        result.append(Candle(
            timestamp=start + i * interval,
            open=close,
            high=close + 0.2,
            low=close - 0.2,
            close=close,
            volume=100,
        ))
    return result


def test_gold_engine_is_separate_and_can_take_local_reversal_against_1h():
    c15 = _series(220, 900, 1_800_000_000)
    # The 12-bar prior range ends three candles before the signal candle.
    c15[-15] = c15[-15].model_copy(update={"high": 101.5})
    c15[-3] = c15[-3].model_copy(update={"high": 100.2})
    c15[-2] = c15[-2].model_copy(update={"high": 100.2})
    c15[-1] = Candle(
        timestamp=c15[-1].timestamp,
        open=100.1, high=100.8, low=99.79, close=100.5, volume=200,
    )
    c1h = _series(200, 3600, 1_700_000_000, down=True)
    candidate = evaluate_gold_15m(c15, c1h)
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.setup_type == "GOLD_15M_SWEEP_RECLAIM"
    assert len(candidate.targets) == 3
    assert candidate.stop < candidate.entry_reference < candidate.targets[0]


def test_gold_engine_rejects_gapped_candles():
    c15 = _series(220, 900, 1_800_000_000)
    c15[-1] = c15[-1].model_copy(update={"timestamp": c15[-1].timestamp + 1800})
    c1h = _series(200, 3600, 1_700_000_000)
    assert evaluate_gold_15m(c15, c1h) is None


def test_gold_short_can_trade_local_reversal_against_1h_uptrend():
    c15 = _series(220, 900, 1_800_000_000)
    c15[-15] = c15[-15].model_copy(update={"low": 98.5})
    c15[-3] = c15[-3].model_copy(update={"low": 99.8})
    c15[-2] = c15[-2].model_copy(update={"low": 99.8})
    c15[-1] = Candle(
        timestamp=c15[-1].timestamp,
        open=99.9, high=100.21, low=99.0, close=99.5, volume=200,
    )
    c1h = [
        Candle(
            timestamp=1_700_000_000 + i * 3600,
            open=100 + i * 0.01,
            high=100.2 + i * 0.01,
            low=99.8 + i * 0.01,
            close=100 + i * 0.01,
            volume=100,
        )
        for i in range(200)
    ]
    candidate = evaluate_gold_15m(c15, c1h)
    assert candidate is not None
    assert candidate.side == "SHORT"
    assert candidate.setup_type == "GOLD_15M_SWEEP_RECLAIM"
    assert candidate.stop > candidate.entry_reference > candidate.targets[0]


def test_gold_engine_needs_only_execution_history_not_200_unused_hourly_bars():
    c15 = _series(100, 900, 1_800_000_000)
    c15[-15] = c15[-15].model_copy(update={"high": 101.5})
    c15[-3] = c15[-3].model_copy(update={"high": 100.2})
    c15[-2] = c15[-2].model_copy(update={"high": 100.2})
    c15[-1] = Candle(
        timestamp=c15[-1].timestamp,
        open=100.1, high=100.8, low=99.79, close=100.5, volume=200,
    )
    c1h = _series(3, 3600, 1_800_000_000)
    candidate = evaluate_gold_15m(c15, c1h)
    assert candidate is not None
    assert candidate.timeframe == "15m"


def test_gold_engine_supports_independent_30m_sweep_reclaim():
    c30 = _series(100, 1800, 1_800_000_000)
    c30[-15] = c30[-15].model_copy(update={"high": 101.5})
    c30[-3] = c30[-3].model_copy(update={"high": 100.2})
    c30[-2] = c30[-2].model_copy(update={"high": 100.2})
    c30[-1] = Candle(
        timestamp=c30[-1].timestamp,
        open=100.1, high=100.8, low=99.79, close=100.5, volume=200,
    )
    c1h = _series(3, 3600, 1_800_000_000)
    candidate = evaluate_gold_30m(c30, c1h)
    assert candidate is not None
    assert candidate.timeframe == "30m"
    assert candidate.setup_type == "GOLD_30M_SWEEP_RECLAIM"


def test_gold_entry_instruction_uses_market_when_spread_is_tight():
    from hamir_ai.gold_strategy import choose_gold_entry_instruction

    result = choose_gold_entry_instruction("LONG", 2000.0, 2000.2)
    assert result is not None
    assert result[0] == "MARKET"
    assert result[1] == 2000.2


def test_gold_entry_instruction_uses_price_capped_limit_when_spread_is_wider():
    from hamir_ai.gold_strategy import choose_gold_entry_instruction

    result = choose_gold_entry_instruction("SHORT", 2000.0, 2001.5)
    assert result is not None
    assert result[0] == "LIMIT"
    assert result[1] == 2000.0


def test_gold_entry_instruction_rejects_crossed_or_invalid_quotes():
    from hamir_ai.gold_strategy import choose_gold_entry_instruction

    assert choose_gold_entry_instruction("LONG", 2001.0, 2000.0) is None
    assert choose_gold_entry_instruction("FLAT", 2000.0, 2000.1) is None


def test_gold_technical_engine_can_run_without_hourly_history_when_macro_is_neutral():
    c15 = _series(100, 900, 1_800_000_000)
    c15[-15] = c15[-15].model_copy(update={"high": 101.5})
    c15[-3] = c15[-3].model_copy(update={"high": 100.2})
    c15[-2] = c15[-2].model_copy(update={"high": 100.2})
    c15[-1] = Candle(
        timestamp=c15[-1].timestamp,
        open=100.1, high=100.8, low=99.79, close=100.5, volume=200,
    )
    candidate = evaluate_gold_15m(c15, [])
    assert candidate is not None


def test_gold_engine_reports_timeframe_specific_rejection_reasons():
    c15 = _series(100, 900, 1_800_000_000)
    c1h = _series(3, 3600, 1_800_000_000)
    diagnostics = []
    assert evaluate_gold_15m(c15, c1h, diagnostics=diagnostics) is None
    assert diagnostics == ["GOLD_15M_NO_SWEEP_RECLAIM_MICRO_BREAK"]


def test_gold_breakout_retest_finds_setup_without_any_liquidity_sweep():
    c15 = _series(100, 900, 1_800_000_000)
    c15[-3] = Candle(
        timestamp=c15[-3].timestamp, open=100.2, high=100.9,
        low=100.1, close=100.8, volume=180,
    )
    c15[-1] = Candle(
        timestamp=c15[-1].timestamp, open=100.25, high=100.6,
        low=100.15, close=100.4, volume=140,
    )
    diagnostics = []
    candidate = evaluate_gold_breakout_retest_research(c15, [], diagnostics=diagnostics)
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.setup_type == "GOLD_SHADOW_15M_BREAKOUT_RETEST_RESEARCH"
    assert candidate.stop < candidate.entry_reference < candidate.targets[0]
    assert "independent of liquidity-sweep" in candidate.reasons[-1]


def test_gold_breakout_retest_rejects_retest_that_falls_back_inside_range():
    c15 = _series(100, 900, 1_800_000_000)
    c15[-3] = Candle(
        timestamp=c15[-3].timestamp, open=100.2, high=100.9,
        low=100.1, close=100.8, volume=180,
    )
    c15[-1] = Candle(
        timestamp=c15[-1].timestamp, open=100.1, high=100.4,
        low=99.7, close=99.9, volume=140,
    )
    diagnostics = []
    candidate = evaluate_gold_breakout_retest_research(c15, [], diagnostics=diagnostics)
    assert candidate is None
    assert "GOLD_BREAKOUT_RETEST_15M_NO_VALID_BREAKOUT_RETEST" in diagnostics
