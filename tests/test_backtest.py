import pytest
from hamir_ai.backtest import Trade, closed_asof, metrics, simulate_symbol, _simulate_target, _simulate_target_details, _simulate_adaptive_time_exit, _excursions
from hamir_ai.exchange.models import Candle


def series(count=260, step=900, drift=0.15, base=100):
    result = []
    for i in range(count):
        close = base + i * drift
        result.append(Candle(
            timestamp=1_700_000_000 + i * step,
            open=close - 0.02, high=close + 0.2, low=close - 0.2,
            close=close, volume=100,
        ))
    return result


def test_5m_research_simulator_uses_next_bar_and_keeps_context_causal(monkeypatch):
    import hamir_ai.backtest as module
    from hamir_ai.strategy import SignalCandidate

    c5 = series(count=300, step=300)
    c15 = series(count=260, step=900)
    c30 = series(count=260, step=1800)
    c60 = series(count=260, step=3600)
    bias_calls = []

    def directional_bias(bars):
        bias_calls.append(bars[-1].timestamp if bars else None)
        return "LONG"

    def candidate(bars, bias):
        assert bias == "LONG"
        price = bars[-1].close
        return SignalCandidate(
            side="LONG", score=88, entry_reference=price,
            stop=price - 0.8, targets=(price + 1.5, price + 2.5, price + 3.5),
            setup_type="M5_IMPULSE_BREAKOUT_RESEARCH",
            reasons=("test",), timeframe="5m",
        )

    monkeypatch.setattr(module, "_directional_bias", directional_bias)
    monkeypatch.setattr(module, "evaluate_5m_impulse_research", candidate)
    trades = module.simulate_5m_research(
        "TEST", c5, c15, c30, c60, fee_bps=0, slippage_bps=0,
        max_hold_bars=12,
    )
    assert trades
    assert all(t.setup_type == "M5_IMPULSE_BREAKOUT_RESEARCH" for t in trades)
    assert all(t.entry_time == t.signal_time + 300 for t in trades)
    # Structural levels must not be translated to disguise a next-bar price gap.
    first_reference = c5[220].close
    assert trades[0].stop == pytest.approx(first_reference - 0.8)
    assert trades[0].tp1 == pytest.approx(first_reference + 1.5)
    assert bias_calls
    first_decision = c5[220].timestamp + 300
    expected_last_closed_1h = max(
        bar.timestamp for bar in c60 if bar.timestamp + 3600 <= first_decision
    )
    assert bias_calls[0] == expected_last_closed_1h


def test_5m_research_simulator_rejects_negative_costs():
    import hamir_ai.backtest as module
    with pytest.raises(ValueError):
        module.simulate_5m_research(
            "TEST", series(count=300, step=300), [], [], [], fee_bps=-1
        )


def test_metrics_empty_is_not_zero_win_rate():
    result = metrics([])
    assert result["signals"] == 0
    assert "not estimable" in result["tp1_scenario"]["message"]


def test_backtest_rejects_negative_costs():
    with pytest.raises(ValueError):
        simulate_symbol("X", series(), series(step=1800), series(step=3600), fee_bps=-1)


def test_closed_asof_excludes_unfinished_higher_timeframe_bars():
    bars = series(count=3, step=1800)
    visible = closed_asof(bars, "30", bars[1].timestamp + 900)
    assert [bar.timestamp for bar in visible] == [bars[0].timestamp]


def test_stop_wins_same_bar_target_collision():
    bars = [Candle(
        timestamp=1_700_000_000, open=100, high=102, low=98, close=101, volume=100
    )]
    outcome, net = _simulate_target(
        bars, 0, "LONG", 100, 99, 101,
        fee_bps=0, slippage_bps=0, max_hold_bars=1,
    )
    assert outcome == "SL"
    assert net == pytest.approx(-1.0)


def test_empty_flat_history_does_not_create_false_signal():
    flat = [
        Candle(timestamp=1_700_000_000 + i * 900, open=100, high=100.1,
               low=99.9, close=100, volume=100)
        for i in range(260)
    ]
    h30 = [
        Candle(timestamp=1_700_000_000 + i * 1800, open=100, high=100.1,
               low=99.9, close=100, volume=100)
        for i in range(260)
    ]
    h60 = [
        Candle(timestamp=1_700_000_000 + i * 3600, open=100, high=100.1,
               low=99.9, close=100, volume=100)
        for i in range(260)
    ]
    assert simulate_symbol("FLAT", flat, h30, h60) == []


def test_chronological_split_keeps_simultaneous_signals_together():
    def trade(ts, symbol):
        return Trade(
            symbol=symbol, side="LONG", score=80, setup_type="BREAKOUT", reasons=(), signal_time=ts,
            entry_time=ts + 900, entry=100, stop=99, tp1=101, tp2=102, tp3=103,
            tp1_outcome="TP", tp1_net_return_pct=0.5,
            tp2_outcome="SL", tp2_net_return_pct=-1.0,
            tp3_outcome="SL", tp3_net_return_pct=-1.0,
        )
    sample = [
        trade(100, "A"), trade(100, "B"),
        trade(200, "A"), trade(200, "B"),
        trade(300, "A"), trade(300, "B"),
        trade(400, "A"), trade(400, "B"),
        trade(500, "A"), trade(500, "B"),
    ]
    result = metrics(sample)["chronological_validation"]
    assert result["cutoff_timestamp"] == 400
    assert result["in_sample"]["signals"] == 6
    assert result["out_of_sample"]["signals"] == 4
    assert result["in_sample"]["signals"] + result["out_of_sample"]["signals"] == 10



def test_backtest_collects_strategy_rejection_reasons(monkeypatch):
    import hamir_ai.backtest as module
    c15 = series(count=1000, step=900)
    c60 = series(count=300, step=3600)

    def rejected(b15, b30, b60, diagnostics=None, **kwargs):
        assert diagnostics is not None
        diagnostics.append("NO_VALID_LIQUIDITY_SWEEP_FVG_RETEST")
        return None

    monkeypatch.setattr(module, "evaluate_hsltc", rejected)
    counts = {}
    trades = simulate_symbol(
        "TEST", c15, [], c60, rejection_counts=counts
    )
    assert trades == []
    assert counts["EVALUATIONS"] > 0
    assert counts["NO_VALID_LIQUIDITY_SWEEP_FVG_RETEST"] == counts["EVALUATIONS"]


def test_backtest_does_not_require_unused_30m_history(monkeypatch):
    import hamir_ai.backtest as module
    c15 = series(count=1000, step=900)
    c60 = series(count=300, step=3600)
    calls = []
    def no_signal(b15, b30, b60, diagnostics=None, **kwargs):
        calls.append((len(b15), len(b30), len(b60)))
        assert b30 == []
        return None
    monkeypatch.setattr(module, "evaluate_hsltc", no_signal)
    assert simulate_symbol("TEST", c15, [], c60) == []
    assert calls and all(n30 == 0 and n60 >= 200 for _, n30, n60 in calls)



def test_excursions_measure_long_and_short_in_percent():
    bars = [Candle(
        timestamp=1_700_000_000, open=100, high=103, low=98, close=101, volume=100
    )]
    long_mae, long_mfe = _excursions(bars, "LONG", 100)
    short_mae, short_mfe = _excursions(bars, "SHORT", 100)
    assert long_mae == pytest.approx(2.0)
    assert long_mfe == pytest.approx(3.0)
    assert short_mae == pytest.approx(3.0)
    assert short_mfe == pytest.approx(2.0)



def test_stop_gap_fills_at_worse_opening_price():
    bars = [Candle(
        timestamp=1_700_000_000, open=97, high=100, low=96, close=98, volume=100
    )]
    outcome, net = _simulate_target(
        bars, 0, "LONG", 100, 99, 102,
        fee_bps=0, slippage_bps=0, max_hold_bars=1,
    )
    assert outcome == "SL"
    assert net == pytest.approx(-3.0)


def test_metrics_separates_profitable_trades_from_target_hits():
    def trade(ts, outcome, net):
        return Trade(
            symbol="TEST", side="LONG", score=80, setup_type="TEST", reasons=(),
            signal_time=ts, entry_time=ts + 900, entry=100, stop=99,
            tp1=101, tp2=102, tp3=103,
            tp1_outcome=outcome, tp1_net_return_pct=net,
            tp2_outcome=outcome, tp2_net_return_pct=net,
            tp3_outcome=outcome, tp3_net_return_pct=net,
        )

    result = metrics([
        trade(100, "TP", 0.8),
        trade(200, "TIME", 0.2),
        trade(300, "SL", -1.0),
    ])["tp1_scenario"]
    assert result["target_hit_rate_pct"] == pytest.approx(33.33)
    assert result["win_rate_pct"] == pytest.approx(66.67)
    assert result["loss_rate_pct"] == pytest.approx(33.33)



def test_chronological_validation_reports_oos_direction_setup_and_symbol():
    def trade(ts, side, setup, symbol, net):
        return Trade(
            symbol=symbol, side=side, score=88, setup_type=setup, reasons=(),
            signal_time=ts, entry_time=ts + 900, entry=100, stop=99,
            tp1=101, tp2=102, tp3=103,
            tp1_outcome="TIME", tp1_net_return_pct=net,
            tp2_outcome="TIME", tp2_net_return_pct=net,
            tp3_outcome="TIME", tp3_net_return_pct=net,
        )

    sample = [
        trade(100, "LONG", "SWEEP", "BTC", 0.2),
        trade(200, "SHORT", "BREAKOUT", "ETH", -0.3),
        trade(300, "LONG", "SWEEP", "BTC", 0.1),
        trade(400, "SHORT", "BREAKOUT", "ETH", -0.5),
        trade(500, "SHORT", "BREAKOUT", "BTC", -0.4),
    ]
    oos = metrics(sample)["chronological_validation"]
    assert oos["out_of_sample_by_direction"]["SHORT"]["tp1"]["trades"] == 2
    assert oos["out_of_sample_by_setup_type"]["BREAKOUT"]["tp1"]["trades"] == 2
    assert oos["out_of_sample_by_symbol"]["ETH"]["tp1"]["trades"] == 1


def test_trend_detection_uses_past_only_and_scores_four_hour_direction():
    from hamir_ai.backtest import _trend_detection_metrics
    rising = []
    for i in range(260):
        close = 100 + i * 0.2
        rising.append(Candle(
            timestamp=1_700_000_000 + i * 3600,
            open=close - 0.05, high=close + 0.1, low=close - 0.1,
            close=close, volume=100,
        ))
    result = _trend_detection_metrics(rising)
    assert result["samples"] == 56
    assert result["horizon"] == "next 4 closed 1h candles (4 hours)"
    assert result["coverage_pct"] == 100
    assert result["directional_accuracy_pct"] == 100


def test_asset_group_identifies_major_meme_and_altcoin():
    from hamir_ai.backtest import _asset_group
    assert _asset_group("BTCUSDT") == "MAJOR"
    assert _asset_group("1000PEPEUSDT") == "MEMECOIN"
    assert _asset_group("ARBUSDT") == "ALTCOIN"


def test_structure_trend_uses_only_confirmed_pivots_available_at_index():
    from hamir_ai.backtest import _confirmed_structure_bias
    closes = [10, 11, 12, 11, 10, 11, 13, 12, 11, 12, 14, 13, 12, 13, 15]
    bars = [
        Candle(
            timestamp=1_700_000_000 + i * 3600,
            open=close, high=close + 0.2, low=close - 0.2,
            close=close, volume=100,
        )
        for i, close in enumerate(closes)
    ]
    # At index 10, highs at 2/6 and lows at 4/8 are confirmed HH/HL.
    assert _confirmed_structure_bias(bars, 10, left=1, right=1) == "UP"
    # Later candles cannot change the prediction made at index 10.
    extended = bars + [
        Candle(
            timestamp=1_700_000_000 + i * 3600,
            open=9, high=9.2, low=8.8, close=9, volume=100,
        )
        for i in range(len(bars), len(bars) + 5)
    ]
    assert _confirmed_structure_bias(extended, 10, left=1, right=1) == "UP"


def test_trend_report_compares_ema_structure_and_consensus_oos():
    from hamir_ai.backtest import _trend_detection_metrics
    rising = []
    for i in range(260):
        close = 100 + i * 0.2
        rising.append(Candle(
            timestamp=1_700_000_000 + i * 3600,
            open=close - 0.05, high=close + 0.1, low=close - 0.1,
            close=close, volume=100,
        ))
    result = _trend_detection_metrics(rising)
    assert set(result["classifiers"]) == {"EMA", "STRUCTURE", "CONSENSUS"}
    assert result["classifiers"]["EMA"]["out_of_sample"]["samples"] > 0
    assert result["classifiers"]["STRUCTURE"]["all"]["coverage_pct"] == 0


def test_detailed_stop_simulation_flags_gap_and_same_bar_collision():
    from hamir_ai.backtest import _simulate_target_details
    gap = [Candle(
        timestamp=1_700_000_000, open=97, high=100, low=96, close=98, volume=100
    )]
    details = _simulate_target_details(
        gap, 0, "LONG", 100, 99, 101,
        fee_bps=0, slippage_bps=0, max_hold_bars=1,
    )
    assert details["outcome"] == "SL"
    assert details["stop_gap"] is True
    assert details["stop_gap_excess_pct"] == pytest.approx(2.0)
    assert details["bars_to_exit"] == 1
    assert details["stop_reason"] == "GAP_STOP"

    collision = [Candle(
        timestamp=1_700_000_000, open=100, high=102, low=98, close=101, volume=100
    )]
    details = _simulate_target_details(
        collision, 0, "LONG", 100, 99, 101,
        fee_bps=0, slippage_bps=0, max_hold_bars=1,
    )
    assert details["outcome"] == "SL"
    assert details["same_bar_stop_target_collision"] is True
    assert details["stop_reason"] == "SAME_BAR_STOP_TARGET_COLLISION"


def test_stop_diagnostics_separate_gaps_collisions_and_plain_touches():
    from hamir_ai.backtest import _stop_diagnostics
    def trade(symbol, gap, collision):
        return Trade(
            symbol=symbol, side="SHORT", score=80, setup_type="TEST", reasons=(),
            signal_time=100, entry_time=200, entry=100, stop=101, tp1=99, tp2=98, tp3=97,
            tp1_outcome="SL", tp1_net_return_pct=-1,
            tp2_outcome="SL", tp2_net_return_pct=-1,
            tp3_outcome="SL", tp3_net_return_pct=-1,
            stop_distance_pct=1, stop_gap=gap,
            same_bar_stop_target_collision=collision, bars_to_exit=1,
        )
    result = _stop_diagnostics([
        trade("A", True, False), trade("B", False, True), trade("C", False, False)
    ])
    assert result["stops"] == 3
    assert result["gap_stops"] == 1
    assert result["same_bar_stop_target_collisions"] == 1
    assert result["plain_stop_touches"] == 1



def test_backtest_passes_only_closed_30m_context_to_adaptive_strategy(monkeypatch):
    import hamir_ai.backtest as module
    c15 = series(count=1000, step=900)
    c30 = series(count=500, step=1800)
    c60 = series(count=300, step=3600)
    observed = []

    def no_signal(b15, b30, b60, diagnostics=None, **kwargs):
        observed.append((b15[-1].timestamp + 900, [bar.timestamp for bar in b30], [bar.timestamp for bar in b60]))
        assert all(ts + 1800 <= observed[-1][0] for ts in observed[-1][1])
        assert all(ts + 3600 <= observed[-1][0] for ts in observed[-1][2])
        return None

    monkeypatch.setattr(module, "evaluate_hsltc", no_signal)
    assert simulate_symbol("TEST", c15, c30, c60) == []
    assert any(len(b30) >= 220 for _, b30, _ in observed)



def test_production_stop_trade_retains_candle_level_context(monkeypatch):
    import hamir_ai.backtest as module
    from hamir_ai.strategy import SignalCandidate

    c15 = series(count=1000, step=900, drift=0.05)
    c30 = series(count=500, step=1800)
    c60 = series(count=300, step=3600)
    calls = {"count": 0}

    def one_short_setup(b15, b30, b60, diagnostics=None, **kwargs):
        calls["count"] += 1
        if calls["count"] > 1:
            return None
        price = b15[-1].close
        return SignalCandidate(
            side="SHORT", score=90, entry_reference=price,
            stop=price + 0.20,
            targets=(price - 1.0, price - 2.0, price - 3.0),
            setup_type="LIQUIDITY_SWEEP_DISPLACEMENT_FVG_RETEST",
            reasons=("test",), timeframe="15m",
        )

    monkeypatch.setattr(module, "evaluate_hsltc", one_short_setup)
    trades = simulate_symbol(
        "TEST", c15, c30, c60, fee_bps=0, slippage_bps=0, max_hold_bars=4
    )
    stopped = [trade for trade in trades if trade.tp1_outcome == "SL"]
    assert stopped
    context = stopped[0].candle_context
    assert context
    assert sum(row["role"] == "pre_signal" for row in context) == 8
    assert sum(row["role"] == "signal" for row in context) == 1
    assert sum(row["role"] == "post_entry" for row in context) == stopped[0].bars_to_exit
    assert sum(row["role"] == "post_exit" for row in context) == 16 - stopped[0].bars_to_exit
    assert set(stopped[0].horizon_scenarios) == {"4", "8", "12", "16"}
    assert all(stopped[0].horizon_scenarios[h]["tp1"]["outcome"] == "SL"
               for h in ("4", "8", "12", "16"))
    assert all({"timestamp", "open", "high", "low", "close", "volume"} <= row.keys()
               for row in context)



def test_metrics_reports_results_by_execution_timeframe():
    def trade(ts, timeframe, outcome, net):
        return Trade(
            symbol="TEST", side="SHORT", score=90, setup_type="SWEEP", reasons=(),
            signal_time=ts, entry_time=ts + 900, entry=100, stop=101,
            tp1=99, tp2=98, tp3=97,
            tp1_outcome=outcome, tp1_net_return_pct=net,
            tp2_outcome=outcome, tp2_net_return_pct=net,
            tp3_outcome=outcome, tp3_net_return_pct=net,
            timeframe=timeframe,
        )
    result = metrics([
        trade(100, "15m", "TIME", 0.2),
        trade(200, "30m", "SL", -1.0),
    ])
    assert result["by_timeframe"]["15m"]["signals"] == 1
    assert result["by_timeframe"]["30m"]["signals"] == 1
    assert result["chronological_validation"]["out_of_sample_by_timeframe"]["30m"]["signals"] == 1



def test_horizon_research_can_distinguish_four_bar_timeout_from_eight_bar_target(monkeypatch):
    import hamir_ai.backtest as module
    from hamir_ai.strategy import SignalCandidate

    c15 = series(count=1000, step=900)
    c30 = series(count=500, step=1800)
    c60 = series(count=300, step=3600)
    calls = {"count": 0}

    def one_long_setup(b15, b30, b60, diagnostics=None, **kwargs):
        calls["count"] += 1
        if calls["count"] > 1:
            return None
        price = b15[-1].close
        return SignalCandidate(
            side="LONG", score=90, entry_reference=price,
            stop=price - 0.8,
            targets=(price + 1.35, price + 2.0, price + 3.0),
            setup_type="LIQUIDITY_SWEEP_DISPLACEMENT_FVG_RETEST",
            reasons=("test",), timeframe="15m",
        )

    monkeypatch.setattr(module, "evaluate_hsltc", one_long_setup)
    trades = simulate_symbol(
        "TEST", c15, c30, c60, fee_bps=0, slippage_bps=0, max_hold_bars=4
    )
    assert len(trades) == 1
    trade = trades[0]
    assert trade.tp1_outcome == "TIME"
    assert trade.horizon_scenarios["4"]["tp1"]["outcome"] == "TIME"
    assert trade.horizon_scenarios["8"]["tp1"]["outcome"] == "TP"



def test_timeout_diagnostics_classify_progress_and_adverse_pressure():
    from hamir_ai.backtest import _timeout_classification, _timeout_diagnostics

    def trade(symbol, net, mae, mfe):
        return Trade(
            symbol=symbol, side="SHORT", score=85, setup_type="SWEEP", reasons=(),
            signal_time=100, entry_time=200, entry=100, stop=101,
            tp1=99, tp2=98, tp3=97,
            tp1_outcome="TIME", tp1_net_return_pct=net,
            tp2_outcome="TIME", tp2_net_return_pct=net,
            tp3_outcome="TIME", tp3_net_return_pct=net,
            stop_distance_pct=1.0,
            mae_before_exit_pct=mae,
            mfe_before_exit_pct=mfe,
            timeframe="15m",
        )

    profitable = trade("BTCUSDT", 0.2, 0.1, 0.6)
    adverse = trade("ETHUSDT", -0.5, 0.7, 0.1)
    stalled = trade("XRPUSDT", -0.1, 0.2, 0.1)
    partial = trade("BNBUSDT", -0.2, 0.3, 0.6)

    assert _timeout_classification(profitable) == "PROFITABLE_TIMEOUT"
    assert _timeout_classification(adverse) == "ADVERSE_PRESSURE_NO_FOLLOW_THROUGH"
    assert _timeout_classification(stalled) == "NO_FOLLOW_THROUGH"
    assert _timeout_classification(partial) == "PARTIAL_FAVORABLE_PROGRESS"

    report = _timeout_diagnostics([profitable, adverse, stalled, partial])
    assert report["timeouts"] == 4
    assert report["by_classification"]["PROFITABLE_TIMEOUT"]["profitable_count"] == 1
    assert report["by_classification"]["ADVERSE_PRESSURE_NO_FOLLOW_THROUGH"]["trades"] == 1


def test_timeout_diagnostics_keeps_tp_and_sl_out_of_timeout_groups():
    from hamir_ai.backtest import _timeout_diagnostics

    sample = Trade(
        symbol="TEST", side="LONG", score=80, setup_type="TEST", reasons=(),
        signal_time=100, entry_time=200, entry=100, stop=99,
        tp1=101, tp2=102, tp3=103,
        tp1_outcome="TP", tp1_net_return_pct=0.8,
        tp2_outcome="TP", tp2_net_return_pct=0.8,
        tp3_outcome="TP", tp3_net_return_pct=0.8,
    )
    assert _timeout_diagnostics([sample])["timeouts"] == 0


def test_target_simulation_marks_incomplete_forward_window_as_censored():
    from hamir_ai.backtest import _simulate_target_details
    bars = [
        Candle(timestamp=1000+i*900, open=100, high=100.1, low=99.9, close=100, volume=10)
        for i in range(3)
    ]
    result = _simulate_target_details(
        bars, 0, "LONG", 100, 98, 102,
        fee_bps=0, slippage_bps=0, max_hold_bars=4,
    )
    assert result["outcome"] == "CENSORED"


def test_backtest_preserves_structural_levels_and_rejects_stale_entry():
    from hamir_ai.backtest import _executable_backtest_levels
    from hamir_ai.strategy import SignalCandidate
    candidate = SignalCandidate(
        side="LONG", score=90, entry_reference=100.0, stop=99.0,
        targets=(102.0, 103.0, 104.0), setup_type="TEST", reasons=(),
    )
    assert _executable_backtest_levels(
        candidate, 100.1, fee_bps=6, slippage_bps=3
    ) == (99.0, (102.0, 103.0, 104.0))
    assert _executable_backtest_levels(
        candidate, 100.3, fee_bps=6, slippage_bps=3
    ) is None


def test_metrics_disclose_that_drawdown_is_not_a_portfolio_estimate():
    sample = Trade(
        symbol="TEST", side="LONG", score=80, setup_type="TEST", reasons=(),
        signal_time=100, entry_time=200, entry=100, stop=99,
        tp1=101, tp2=102, tp3=103,
        tp1_outcome="TIME", tp1_net_return_pct=-0.1,
        tp2_outcome="TIME", tp2_net_return_pct=-0.1,
        tp3_outcome="TIME", tp3_net_return_pct=-0.1,
        horizon_scenarios={"4": {"tp1": {"outcome": "TIME", "net_return_pct": -0.1}}},
    )
    report = metrics([sample])
    assert "not portfolio drawdown" in report["drawdown_interpretation"]
    assert report["tp1_scenario"]["drawdown_is_sequential_trade_proxy"] is True
    assert report["holding_horizon_research"]["4"]["tp1"]["drawdown_is_sequential_trade_proxy"] is True


def test_backtest_net_rr_includes_costs_in_risk_denominator():
    from hamir_ai.backtest import _executable_backtest_levels
    from hamir_ai.strategy import SignalCandidate

    candidate = SignalCandidate(
        side="LONG", score=90, entry_reference=100.0, stop=99.0,
        targets=(101.55, 102.5, 103.5), setup_type="TEST", reasons=(),
    )
    assert _executable_backtest_levels(
        candidate, 100.05, fee_bps=6, slippage_bps=3
    ) is None


def test_closed_asof_precomputed_tail_matches_full_closed_prefix():
    from hamir_ai.backtest import closed_asof
    bars = series(count=700, step=1800)
    asof = bars[-1].timestamp + 1800
    expected = closed_asof(bars, "30", asof)
    actual = closed_asof(
        bars, "30", asof,
        timestamps=[bar.timestamp for bar in bars], max_bars=500,
    )
    assert actual == expected[-500:]


def test_5m_research_rejects_stale_next_bar_gap_instead_of_shifting_levels(monkeypatch):
    import hamir_ai.backtest as module
    from hamir_ai.strategy import SignalCandidate

    c5 = series(count=300, step=300)
    c15 = series(count=260, step=900)
    c30 = series(count=260, step=1800)
    c60 = series(count=260, step=3600)

    monkeypatch.setattr(module, "_directional_bias", lambda bars: "LONG")

    def candidate(bars, bias):
        price = bars[-1].close
        return SignalCandidate(
            side="LONG", score=88, entry_reference=price,
            stop=price - 0.2, targets=(price + 0.5, price + 0.8, price + 1.1),
            setup_type="M5_IMPULSE_BREAKOUT_RESEARCH",
            reasons=("test",), timeframe="5m",
        )

    monkeypatch.setattr(module, "evaluate_5m_impulse_research", candidate)
    trades = module.simulate_5m_research(
        "TEST", c5, c15, c30, c60, fee_bps=0, slippage_bps=0,
        max_hold_bars=12,
    )
    assert trades == []


def test_backtest_universe_keeps_all_eligible_top_volume_contracts():
    from hamir_ai.backtest import _select_backtest_universe

    contracts = [
        type("Contract", (), {"market_symbol": f"COIN{i}USDT"})()
        for i in range(60)
    ]
    selected = _select_backtest_universe(contracts)
    assert len(selected) == 60
    assert selected == contracts


def test_backtest_universe_caps_at_requested_limit_without_asset_group_bias():
    from hamir_ai.backtest import _select_backtest_universe

    contracts = [
        type("Contract", (), {"market_symbol": f"COIN{i}USDT"})()
        for i in range(75)
    ]
    assert _select_backtest_universe(contracts, limit=60) == contracts[:60]
    assert _select_backtest_universe(contracts, limit=10) == contracts[:10]


def test_backtest_universe_rejects_non_positive_limit():
    from hamir_ai.backtest import _select_backtest_universe

    with pytest.raises(ValueError):
        _select_backtest_universe([], limit=0)


def test_range_rejection_simulator_uses_next_bar_entry_and_isolated_candidate(monkeypatch):
    import hamir_ai.backtest as module
    from hamir_ai.strategy import SignalCandidate

    candles = series(count=225, drift=0.01)
    seen = []

    def candidate(bars, *, timeframe, diagnostics):
        seen.append((bars[-1].timestamp, timeframe))
        price = bars[-1].close
        return SignalCandidate(
            side="LONG", score=80, entry_reference=price,
            stop=price - 1.0, targets=(price + 1.5, price + 2.5, price + 3.5),
            setup_type="RANGE_EDGE_REJECTION_RESEARCH",
            reasons=("test range rejection",), timeframe=timeframe,
        )

    monkeypatch.setattr(module, "evaluate_range_edge_rejection_research", candidate)
    trades = module.simulate_range_rejection_research(
        "TEST", candles, fee_bps=0, slippage_bps=0, max_hold_bars=4,
    )
    assert len(trades) == 1
    assert trades[0].setup_type == "RANGE_EDGE_REJECTION_RESEARCH"
    assert trades[0].entry_time == trades[0].signal_time + 900
    assert trades[0].entry == pytest.approx(candles[220].open)
    assert seen == [(candles[219].timestamp, "15m")]


def test_adaptive_time_exit_exits_stalled_trade_and_keeps_stop_priority():
    from hamir_ai.backtest import _simulate_adaptive_time_exit
    stalled = [
        Candle(timestamp=1000+i*900, open=100, high=100.1, low=99.9, close=100, volume=10)
        for i in range(8)
    ]
    result = _simulate_adaptive_time_exit(
        stalled, 0, "LONG", 100, 98, 102, fee_bps=0, slippage_bps=0
    )
    assert result["outcome"] == "EXIT"
    assert result["reason"] == "NO_FAVORABLE_PROGRESS"
    assert result["bars_to_exit"] == 4

    collision = [Candle(timestamp=1000, open=100, high=103, low=97, close=101, volume=10)]
    stopped = _simulate_adaptive_time_exit(
        collision, 0, "LONG", 100, 98, 102, fee_bps=0, slippage_bps=0,
        checkpoint_bars=1, max_hold_bars=4,
    )
    assert stopped["outcome"] == "SL"
    assert stopped["reason"] == "INITIAL_STOP"


def test_adaptive_time_exit_continues_after_progress_and_hits_target():
    from hamir_ai.backtest import _simulate_adaptive_time_exit
    bars = [
        Candle(timestamp=1000, open=100, high=100.2, low=99.9, close=100.1, volume=10),
        Candle(timestamp=1900, open=100.1, high=100.3, low=100, close=100.2, volume=10),
        Candle(timestamp=2800, open=100.2, high=100.4, low=100.1, close=100.3, volume=10),
        Candle(timestamp=3700, open=100.3, high=101.2, low=100.2, close=101, volume=10),
        Candle(timestamp=4600, open=101, high=102.2, low=100.9, close=102, volume=10),
    ]
    result = _simulate_adaptive_time_exit(
        bars, 0, "LONG", 100, 98, 102, fee_bps=0, slippage_bps=0,
        checkpoint_bars=4, max_hold_bars=8,
    )
    assert result["outcome"] == "TP"
    assert result["reason"] == "TP1_HIT"


def test_adaptive_exit_research_is_separate_from_live_target_metrics():
    from hamir_ai.backtest import _adaptive_exit_research
    sample = Trade(
        symbol="TEST", side="LONG", score=80, setup_type="TEST", reasons=(),
        signal_time=100, entry_time=200, entry=100, stop=99, tp1=101, tp2=102, tp3=103,
        tp1_outcome="TIME", tp1_net_return_pct=-0.1,
        tp2_outcome="TIME", tp2_net_return_pct=-0.1,
        tp3_outcome="TIME", tp3_net_return_pct=-0.1,
        adaptive_exit_scenario={"outcome":"EXIT","reason":"NO_FAVORABLE_PROGRESS",
                                "net_return_pct":-0.02,"bars_to_exit":4},
    )
    report = _adaptive_exit_research([sample])
    assert report["status"] == "RESEARCH_ONLY_NOT_LIVE"
    assert report["early_exit_count"] == 1
    assert report["trades"] == 1


def test_adaptive_exit_report_has_chronological_oos_and_group_breakdowns():
    from hamir_ai.backtest import metrics
    sample = []
    for index in range(10):
        sample.append(Trade(
            symbol="BTCUSDT" if index % 2 == 0 else "ETHUSDT",
            side="LONG" if index % 2 == 0 else "SHORT",
            score=80, setup_type="TEST", reasons=(),
            signal_time=100 + index * 100, entry_time=200 + index * 100,
            entry=100, stop=99, tp1=101, tp2=102, tp3=103,
            tp1_outcome="TIME", tp1_net_return_pct=-0.1,
            tp2_outcome="TIME", tp2_net_return_pct=-0.1,
            tp3_outcome="TIME", tp3_net_return_pct=-0.1,
            timeframe="15m" if index % 2 == 0 else "30m",
            adaptive_exit_scenario={
                "outcome": "EXIT", "reason": "NO_FAVORABLE_PROGRESS",
                "net_return_pct": 0.05 if index >= 7 else -0.02,
                "bars_to_exit": 4,
            },
        ))
    report = metrics(sample)
    validation = report["chronological_validation"]
    assert validation["out_of_sample_adaptive_exit_research"]["trades"] == 3
    assert set(validation["out_of_sample_adaptive_exit_by_symbol"]) == {"BTCUSDT", "ETHUSDT"}
    assert set(validation["out_of_sample_adaptive_exit_by_direction"]) == {"LONG", "SHORT"}
    assert set(validation["out_of_sample_adaptive_exit_by_timeframe"]) == {"15m", "30m"}


def test_adaptive_time_exit_rejects_missing_post_entry_candles():
    from hamir_ai.backtest import _simulate_adaptive_time_exit
    with pytest.raises(ValueError, match="post-entry candle"):
        _simulate_adaptive_time_exit(
            [], 0, "LONG", 100, 99, 101, fee_bps=0, slippage_bps=0
        )


def test_adaptive_exit_marks_incomplete_forward_window_as_censored():
    from hamir_ai.backtest import _simulate_adaptive_time_exit
    bars = [
        Candle(timestamp=1000+i*900, open=100, high=100.1, low=99.9, close=100, volume=10)
        for i in range(5)
    ]
    result = _simulate_adaptive_time_exit(
        bars, 0, "LONG", 100, 98, 102,
        fee_bps=0, slippage_bps=0, checkpoint_bars=8, max_hold_bars=8,
    )
    assert result["outcome"] == "CENSORED"
    assert result["reason"] == "INCOMPLETE_POST_ENTRY_HISTORY"


def test_asset_group_separates_gold_and_silver_from_crypto_altcoins():
    from hamir_ai.backtest import _asset_group
    assert _asset_group("XAUUSDT") == "GOLD"
    assert _asset_group("PAXGUSDT") == "GOLD"
    assert _asset_group("XAGUSDT") == "SILVER"
    assert _asset_group("BTCUSDT") == "MAJOR"


def test_metrics_reports_precious_metals_separately():
    from hamir_ai.backtest import metrics
    sample = []
    for index, symbol in enumerate(("XAUUSDT", "PAXGUSDT", "XAGUSDT", "BTCUSDT")):
        sample.append(Trade(
            symbol=symbol, side="LONG", score=80, setup_type="TEST", reasons=(),
            signal_time=100 + index * 100, entry_time=200 + index * 100,
            entry=100, stop=99, tp1=101, tp2=102, tp3=103,
            tp1_outcome="TIME", tp1_net_return_pct=-0.1,
            tp2_outcome="TIME", tp2_net_return_pct=-0.1,
            tp3_outcome="TIME", tp3_net_return_pct=-0.1,
        ))
    report = metrics(sample)
    assert set(report["by_asset_group"]) == {"GOLD", "SILVER", "MAJOR"}
    assert set(report["chronological_validation"]["out_of_sample_by_asset_group"]) <= {"GOLD", "SILVER", "MAJOR"}


def test_backtest_history_targets_support_90_and_120_days():
    from hamir_ai.backtest import _backtest_history_targets

    assert _backtest_history_targets(90) == {"15": 8640, "30": 4320, "60": 2160}
    assert _backtest_history_targets(120) == {"15": 11520, "30": 5760, "60": 2880}


def test_backtest_history_targets_reject_unsupported_periods():
    from hamir_ai.backtest import _backtest_history_targets

    with pytest.raises(ValueError, match="90 or 120"):
        _backtest_history_targets(365)


def test_fixed_r_target_research_uses_stop_first_and_costs():
    from hamir_ai.backtest import Trade, _fixed_r_target_research

    trade = Trade(
        symbol="TESTUSDT", side="LONG", score=80, setup_type="TEST",
        reasons=(), signal_time=1_700_000_000, entry_time=1_700_000_900,
        entry=100.0, stop=99.0, tp1=102.0, tp2=103.0, tp3=104.0,
        tp1_outcome="TIME", tp1_net_return_pct=0.0,
        tp2_outcome="TIME", tp2_net_return_pct=0.0,
        tp3_outcome="TIME", tp3_net_return_pct=0.0,
        candle_context=[
            {"role": "post_entry", "timestamp": 1_700_000_900, "open": 100.0,
             "high": 100.8, "low": 99.5, "close": 100.6, "volume": 10},
            {"role": "post_exit", "timestamp": 1_700_001_800, "open": 100.6,
             "high": 101.2, "low": 98.8, "close": 100.0, "volume": 10},
        ],
    )
    report = _fixed_r_target_research(
        [trade], horizons=(1, 2), target_rs=(0.5, 1.0),
    )
    # First bar reaches 0.5R but not 1R; second bar touches both stop and 1R,
    # and conservative same-bar handling must count the stop first.
    first = report["scenarios"]["1"]
    assert first["0.5"]["tp_hit_count"] == 1
    assert first["1.0"]["timeout_count"] == 1
    second = report["scenarios"]["2"]
    assert second["1.0"]["stop_count"] == 1
    assert second["1.0"]["tp_hit_count"] == 0
    assert second["1.0"]["censored_count"] == 0


def test_asset_group_normalizes_perpetual_and_delimited_symbols():
    from hamir_ai.backtest import _asset_group

    assert _asset_group("XAUUSDT-PERP") == "GOLD"
    assert _asset_group("PAXG-USDT-SWAP") == "GOLD"
    assert _asset_group("XAUTUSD") == "GOLD"
    assert _asset_group("BTCUSDT-PERP") == "MAJOR"
    assert _asset_group("1000PEPE-USDT-PERP") == "MEMECOIN"


def test_backtest_universe_reserves_all_eligible_gold_contracts_within_limit():
    from hamir_ai.backtest import _select_backtest_universe

    contracts = [
        type("Contract", (), {"market_symbol": f"COIN{i}USDT"})()
        for i in range(65)
    ]
    gold_one = type("Contract", (), {"market_symbol": "XAUUSDT-PERP"})()
    gold_two = type("Contract", (), {"market_symbol": "PAXG-USDT-SWAP"})()
    contracts.extend([gold_one, gold_two])

    selected = _select_backtest_universe(contracts, limit=60)

    assert len(selected) == 60
    assert gold_one in selected
    assert gold_two in selected
    assert selected[:58] == contracts[:58]
    assert selected[-2:] == [gold_one, gold_two]


def test_backtest_universe_keeps_top_volume_order_when_no_gold_is_present():
    from hamir_ai.backtest import _select_backtest_universe

    contracts = [
        type("Contract", (), {"market_symbol": f"COIN{i}USDT"})()
        for i in range(75)
    ]
    assert _select_backtest_universe(contracts, limit=60) == contracts[:60]


def test_horizon_research_excludes_overlapping_same_symbol_positions():
    from hamir_ai.backtest import _horizon_target_metrics

    def trade(entry_time, outcome, net, bars):
        return Trade(
            symbol="BTCUSDT", side="LONG", score=80, setup_type="TEST", reasons=(),
            signal_time=entry_time - 900, entry_time=entry_time,
            entry=100, stop=99, tp1=101, tp2=102, tp3=103,
            tp1_outcome="TIME", tp1_net_return_pct=net,
            tp2_outcome="TIME", tp2_net_return_pct=net,
            tp3_outcome="TIME", tp3_net_return_pct=net,
            horizon_scenarios={
                "8": {"tp1": {
                    "outcome": outcome, "net_return_pct": net,
                    "bars_to_exit": bars,
                }}
            },
        )

    report = _horizon_target_metrics([
        trade(1000, "TIME", -0.5, 8),
        trade(1000 + 5 * 900, "SL", -1.0, 1),
        trade(1000 + 9 * 900, "TP", 1.0, 2),
    ], "8", 1)

    assert report["candidate_trades"] == 3
    assert report["trades"] == 2
    assert report["overlap_skipped_count"] == 1
    assert report["overlap_policy"].startswith("non-overlapping per symbol")


def test_fixed_r_research_excludes_overlapping_same_symbol_positions():
    from hamir_ai.backtest import _fixed_r_target_metrics

    def trade(entry_time):
        rows = [
            {
                "timestamp": entry_time + index * 900,
                "role": "post_entry",
                "open": 100.0, "high": 100.2, "low": 99.8,
                "close": 100.0, "volume": 10.0,
            }
            for index in range(8)
        ]
        return Trade(
            symbol="ETHUSDT", side="LONG", score=80, setup_type="TEST", reasons=(),
            signal_time=entry_time - 900, entry_time=entry_time,
            entry=100, stop=99, tp1=101, tp2=102, tp3=103,
            tp1_outcome="TIME", tp1_net_return_pct=0.0,
            tp2_outcome="TIME", tp2_net_return_pct=0.0,
            tp3_outcome="TIME", tp3_net_return_pct=0.0,
            candle_context=rows,
        )

    report = _fixed_r_target_metrics([
        trade(2000),
        trade(2000 + 5 * 900),
        trade(2000 + 9 * 900),
    ], horizon=8, target_r=1.0, fee_bps=0, slippage_bps=0)

    assert report["candidate_trades"] == 3
    assert report["trades"] == 2
    assert report["overlap_skipped_count"] == 1
    assert report["overlap_policy"].startswith("non-overlapping per symbol")


def test_block_bootstrap_expectancy_ci_is_deterministic_and_reports_net_interval():
    from hamir_ai.backtest import _block_bootstrap_expectancy_ci

    trades = []
    for index in range(60):
        day = index // 3
        value = 0.2 if day % 2 == 0 else -0.05
        trades.append(Trade(
            symbol=f"COIN{index % 3}USDT", side="LONG", score=80,
            setup_type="TEST", reasons=(),
            signal_time=1_700_000_000 + day * 86400 + (index % 3) * 900,
            entry_time=1_700_000_900 + day * 86400 + (index % 3) * 900,
            entry=100, stop=99, tp1=101, tp2=102, tp3=103,
            tp1_outcome="TIME", tp1_net_return_pct=value,
            tp2_outcome="TIME", tp2_net_return_pct=value,
            tp3_outcome="TIME", tp3_net_return_pct=value,
        ))

    first = _block_bootstrap_expectancy_ci(trades, replicates=200)
    second = _block_bootstrap_expectancy_ci(trades, replicates=200)

    assert first == second
    assert first["status"] == "OK"
    assert first["trades"] == 60
    assert first["block_days"] == 7
    assert len(first["net_expectancy_ci_95_pct"]) == 2
    lower, upper = first["net_expectancy_ci_95_pct"]
    assert lower <= first["point_estimate_pct"] <= upper


def test_block_bootstrap_expectancy_ci_refuses_small_samples():
    from hamir_ai.backtest import _block_bootstrap_expectancy_ci

    assert _block_bootstrap_expectancy_ci([])["status"] == "INSUFFICIENT_SAMPLE"


def test_super_risky_metrics_handles_empty_trade_set():
    from hamir_ai.backtest import super_risky_metrics

    result = super_risky_metrics([])
    assert result["signals"] == 0
    assert result["net_underlying_expectancy_pct"] is None
    assert result["underlying_profit_factor"] is None
    assert "not estimable" in result["underlying_metrics_status"]


def test_super_risky_metrics_handles_nonempty_trade_set():
    from hamir_ai.backtest import super_risky_metrics

    trade = Trade(
        symbol="BTCUSDT", side="LONG", score=1, setup_type="TEST", reasons=(),
        signal_time=1_700_000_000, entry_time=1_700_000_300,
        entry=100, stop=99, tp1=102, tp2=102, tp3=102,
        tp1_outcome="TP", tp1_net_return_pct=1.5,
        tp2_outcome="TP", tp2_net_return_pct=1.5,
        tp3_outcome="TP", tp3_net_return_pct=1.5,
        leverage=5, margin_roi_net_pct=7.5,
    )
    result = super_risky_metrics([trade])
    assert result["signals"] == 1
    assert result["net_underlying_expectancy_pct"] == 1.5
    assert result["underlying_metrics_status"] == "ESTIMABLE"


def test_super_risky_report_exposes_unverified_leverage_assumptions():
    from pathlib import Path

    source = Path("src/hamir_ai/backtest.py").read_text(encoding="utf-8")
    start = source.index('"super_risky_5m": {')
    end = source.index('"research_5m": {', start)
    section = source[start:end]

    assert '"status": "LEVERAGE_WITHHELD_MMR_UNIT_AND_POSITION_NOTIONAL_REQUIRED"' in section
    assert '"maintenance_margin_rate": None' in section
    assert '"contract_max_leverage": None' in section
    assert '"maintenance_margin_rate_raw": contract.maintenance_margin_rate' in section
    assert '"leverage_tiers": contract.leverage_tiers' in section
    assert "no leverage/ROI is inferred" in section


def test_backtest_gold_evaluator_includes_independent_30m_fallback():
    from pathlib import Path

    source = Path("src/hamir_ai/backtest.py").read_text(encoding="utf-8")
    assert "evaluate_gold_15m(c15, c60)" in source
    assert "evaluate_gold_30m(c30, c60)" in source
    assert "evaluate_gold_breakout_retest_research(c15, c30)" in source
    assert '"strategy": "GOLD_15M_PRIMARY_30M_FALLBACK_SWEEP_RECLAIM"' in source


def test_backtest_symbol_limit_defaults_to_full_top_60(monkeypatch):
    from hamir_ai.backtest import _backtest_symbol_limit

    monkeypatch.delenv("HAMIR_BACKTEST_SYMBOL_LIMIT", raising=False)
    assert _backtest_symbol_limit() == 60


def test_backtest_symbol_limit_accepts_focused_ci_sample(monkeypatch):
    from hamir_ai.backtest import _backtest_symbol_limit

    monkeypatch.setenv("HAMIR_BACKTEST_SYMBOL_LIMIT", "12")
    assert _backtest_symbol_limit() == 12


@pytest.mark.parametrize("value", ["0", "61", "invalid"])
def test_backtest_symbol_limit_rejects_out_of_range_values(monkeypatch, value):
    from hamir_ai.backtest import _backtest_symbol_limit

    monkeypatch.setenv("HAMIR_BACKTEST_SYMBOL_LIMIT", value)
    with pytest.raises(ValueError):
        _backtest_symbol_limit()


def test_sp2l_backtest_evaluator_prefers_fresh_15m_when_both_timeframes_agree(monkeypatch):
    import hamir_ai.backtest as module
    from hamir_ai.strategy import SignalCandidate

    def fake_sp2l(bars, *, timeframe, _prevalidated=False):
        price = bars[-1].close
        return SignalCandidate(
            side="LONG", score=82, entry_reference=price,
            stop=price - 1, targets=(price + 2, price + 3, price + 4),
            setup_type=f"SP2L_{timeframe.upper()}_RESEARCH",
            reasons=("test",), timeframe=timeframe,
        )

    monkeypatch.setattr(module, "evaluate_sp2l_research", fake_sp2l)
    result = module.sp2l_backtest_evaluator(
        series(count=260, step=900), series(count=260, step=1800),
        series(count=260, step=3600),
    )
    assert result is not None
    assert result.timeframe == "15m"
    assert result.setup_type == "SP2L_15M_RESEARCH"


def test_sp2l_backtest_evaluator_abstains_on_timeframe_direction_conflict(monkeypatch):
    import hamir_ai.backtest as module
    from hamir_ai.strategy import SignalCandidate

    def fake_sp2l(bars, *, timeframe, _prevalidated=False):
        side = "LONG" if timeframe == "15m" else "SHORT"
        price = bars[-1].close
        return SignalCandidate(
            side=side, score=82, entry_reference=price,
            stop=price - 1 if side == "LONG" else price + 1,
            targets=(price + 2, price + 3, price + 4) if side == "LONG"
                    else (price - 2, price - 3, price - 4),
            setup_type=f"SP2L_{timeframe.upper()}_RESEARCH",
            reasons=("test",), timeframe=timeframe,
        )

    monkeypatch.setattr(module, "evaluate_sp2l_research", fake_sp2l)
    diagnostics = []
    result = module.sp2l_backtest_evaluator(
        series(count=260, step=900), series(count=260, step=1800),
        series(count=260, step=3600), diagnostics=diagnostics,
    )
    assert result is None
    assert diagnostics == ["SP2L_15M_30M_DIRECTION_CONFLICT"]


def test_super_risky_break_even_activates_only_after_completed_trigger_candle():
    bars = [
        Candle(timestamp=1_800_000_000, open=100.0, high=100.7, low=99.5, close=100.6, volume=100),
        Candle(timestamp=1_800_000_300, open=100.6, high=101.2, low=99.9, close=100.2, volume=100),
    ]
    baseline = _simulate_target_details(
        bars, 0, "LONG", 100.0, 99.0, 102.0,
        fee_bps=0, slippage_bps=0, max_hold_bars=2,
    )
    protected = _simulate_target_details(
        bars, 0, "LONG", 100.0, 99.0, 102.0,
        fee_bps=0, slippage_bps=0, max_hold_bars=2,
        break_even_trigger_r=0.5,
    )
    assert baseline["outcome"] == "TIME"
    assert protected["outcome"] == "BE"
    assert protected["exit_price"] == pytest.approx(100.0)
    assert protected["stop_reason"] == "BREAK_EVEN_PROTECTED_AFTER_0.5R"


def test_super_risky_break_even_gap_remains_a_loss():
    bars = [
        Candle(timestamp=1_800_000_000, open=100.0, high=100.7, low=99.5, close=100.6, volume=100),
        Candle(timestamp=1_800_000_300, open=99.8, high=100.2, low=99.7, close=100.0, volume=100),
    ]
    result = _simulate_target_details(
        bars, 0, "LONG", 100.0, 99.0, 102.0,
        fee_bps=0, slippage_bps=0, max_hold_bars=2,
        break_even_trigger_r=0.5,
    )
    assert result["outcome"] == "SL"
    assert result["stop_reason"] == "BREAK_EVEN_GAP"
    assert result["exit_price"] == pytest.approx(99.8)


def test_super_risky_no_progress_exit_closes_after_completed_adverse_candle():
    bars = [
        Candle(timestamp=1_800_000_000, open=100.0, high=100.1, low=99.5, close=99.6, volume=100),
        Candle(timestamp=1_800_000_300, open=99.6, high=100.2, low=99.3, close=99.5, volume=100),
        Candle(timestamp=1_800_000_600, open=99.5, high=100.1, low=99.2, close=99.4, volume=100),
    ]
    result = _simulate_adaptive_time_exit(
        bars, 0, "LONG", 100.0, 99.0, 102.0,
        fee_bps=6, slippage_bps=3, checkpoint_bars=1, max_hold_bars=3,
        no_progress_r=0.25, adverse_close_r=0.25, required_mfe_r=0.5,
    )
    assert result["outcome"] == "EXIT"
    assert result["reason"] == "NO_FAVORABLE_PROGRESS"
    assert result["bars_to_exit"] == 1
    assert result["exit_price"] == pytest.approx(99.6)

