from hamir_ai.exchange.models import Candle
from hamir_ai.super_risky_strategy import _safe_leverage, _valid_5m, evaluate_super_risky_5m


def test_leverage_requires_margin_headroom_and_caps_at_50():
    assert _safe_leverage(0.001, 0.005, 10) == 50
    # The leverage selector can step down below 30x when a wider stop or
    # higher maintenance margin requires more liquidation headroom.
    assert _safe_leverage(0.02, 0.005, 10) == 21
    assert _safe_leverage(0.001, 0.04, 10) == 22
    # A 10% MMR caps the example at a much lower 9x tier.
    assert _safe_leverage(0.001, 0.10, 10) == 9


def test_5m_series_rejects_gaps_and_duplicates():
    candles = [Candle(timestamp=1_800_000_000 + i * 300, open=100, high=101, low=99, close=100, volume=1) for i in range(220)]
    assert _valid_5m(candles)
    assert not _valid_5m(candles[:-1] + [candles[-1].model_copy(update={"timestamp": candles[-1].timestamp + 600})])


def test_candidate_is_not_suppressed_when_venue_margin_metadata_is_unavailable():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    candles[-15] = candles[-15].model_copy(update={"high": 101.5})
    candles[-3] = candles[-3].model_copy(update={"high": 100.2})
    candles[-2] = candles[-2].model_copy(update={"high": 100.2})
    candles[-1] = Candle(
        timestamp=candles[-1].timestamp,
        open=100.1, high=100.8, low=99.79, close=100.5, volume=200,
    )
    candidate = evaluate_super_risky_5m(
        candles, asof_timestamp=candles[-1].timestamp + 300,
        maintenance_margin_rate=None, contract_max_leverage=None,
        round_trip_cost_bps=10,
    )
    assert candidate is not None
    assert candidate.leverage is None
    assert candidate.estimated_margin_roi_pct is None
    assert any("leverage intentionally omitted" in reason for reason in candidate.reasons)


def test_long_candidate_uses_ema200_and_returns_one_structural_target():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    candles[-15] = candles[-15].model_copy(update={"high": 101.5})
    candles[-3] = candles[-3].model_copy(update={"high": 100.2})
    candles[-2] = candles[-2].model_copy(update={"high": 100.2})
    candles[-1] = Candle(
        timestamp=candles[-1].timestamp,
        open=100.1, high=100.8, low=99.79, close=100.5, volume=200,
    )
    candidate = evaluate_super_risky_5m(
        candles, asof_timestamp=candles[-1].timestamp + 300, maintenance_margin_rate=0.005, contract_max_leverage=50, round_trip_cost_bps=10,
    )
    assert candidate is not None
    assert candidate.side == "LONG"
    assert 30 <= candidate.leverage <= 50
    assert candidate.stop < candidate.entry_reference < candidate.target
    assert candidate.timeframe == "5m"
    assert not hasattr(candidate, "max_holding_bars")


def test_short_candidate_is_symmetric_and_uses_one_target():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    candles[-15] = candles[-15].model_copy(update={"low": 98.5})
    candles[-3] = candles[-3].model_copy(update={"low": 99.8})
    candles[-2] = candles[-2].model_copy(update={"low": 99.8})
    candles[-1] = Candle(
        timestamp=candles[-1].timestamp,
        open=99.9, high=100.21, low=99.0, close=99.5, volume=200,
    )
    candidate = evaluate_super_risky_5m(
        candles, asof_timestamp=candles[-1].timestamp + 300, maintenance_margin_rate=0.005, contract_max_leverage=50, round_trip_cost_bps=10,
    )
    assert candidate is not None
    assert candidate.side == "SHORT"
    assert 30 <= candidate.leverage <= 50
    assert candidate.target < candidate.entry_reference < candidate.stop


def test_candidate_rejects_unfinished_or_stale_signal_candle():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    assert evaluate_super_risky_5m(
        candles,
        asof_timestamp=candles[-1].timestamp + 299,
        maintenance_margin_rate=0.005,
        contract_max_leverage=50,
        round_trip_cost_bps=10,
    ) is None
    assert evaluate_super_risky_5m(
        candles,
        asof_timestamp=candles[-1].timestamp + 601,
        maintenance_margin_rate=0.005,
        contract_max_leverage=50,
        round_trip_cost_bps=10,
    ) is None


def test_local_long_reversal_is_allowed_below_ema200():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    candles[-15] = candles[-15].model_copy(update={"high": 101.0, "low": 98.8})
    candles[-3] = Candle(
        timestamp=candles[-3].timestamp,
        open=99.0, high=99.3, low=98.9, close=99.2, volume=100,
    )
    candles[-2] = Candle(
        timestamp=candles[-2].timestamp,
        open=99.0, high=99.4, low=98.9, close=99.2, volume=100,
    )
    candles[-1] = Candle(
        timestamp=candles[-1].timestamp,
        open=99.2, high=99.6, low=98.79, close=99.5, volume=200,
    )
    candidate = evaluate_super_risky_5m(
        candles,
        asof_timestamp=candles[-1].timestamp + 300,
        maintenance_margin_rate=0.005,
        contract_max_leverage=50,
        round_trip_cost_bps=10,
    )
    assert candidate is not None
    assert candidate.side == "LONG"
    assert any("price closed below" in reason for reason in candidate.reasons)

def test_super_risky_backtest_uses_one_target_and_three_bar_horizon():
    from hamir_ai.backtest import simulate_super_risky_5m, super_risky_metrics

    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(224)
    ]
    candles[206] = candles[206].model_copy(update={"high": 102.5})
    candles[218] = candles[218].model_copy(update={"high": 100.2})
    candles[219] = candles[219].model_copy(update={"high": 100.2})
    candles[220] = Candle(
        timestamp=candles[220].timestamp,
        open=100.1, high=100.8, low=99.79, close=100.5, volume=200,
    )
    for index in (221, 222, 223):
        candles[index] = Candle(
            timestamp=candles[index].timestamp,
            open=100.5, high=102.6, low=100.4, close=102.0, volume=200,
        )
    trades = simulate_super_risky_5m("BTCUSDT", candles)
    assert len(trades) == 1
    trade = trades[0]
    assert trade.setup_type == "M5_EMA200_SWEEP_RECLAIM"
    assert trade.timeframe == "5m"
    assert trade.tp1 == trade.tp2 == trade.tp3
    assert trade.tp1_outcome == "TP"
    assert trade.bars_to_exit == 1
    # Venue max leverage alone is insufficient: MMR units and notional tier
    # are not yet verified, so the 5m candidate must not invent leverage.
    assert trade.leverage is None
    report = super_risky_metrics(trades)
    assert report["single_target_outcomes"]["TP"] == 1
    assert report["signals_in_requested_12_to_25pct_margin_roi_band"] in (0, 1)


def test_leverage_uses_lower_contract_maximum_instead_of_requiring_30x():
    assert _safe_leverage(
        0.001, 0.005, 10, min_leverage=1, max_leverage=10,
    ) == 10


def test_super_risky_candidate_accepts_safe_contract_max_below_30x():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    candles[-15] = candles[-15].model_copy(update={"high": 101.5})
    candles[-3] = candles[-3].model_copy(update={"high": 100.2})
    candles[-2] = candles[-2].model_copy(update={"high": 100.2})
    candles[-1] = Candle(
        timestamp=candles[-1].timestamp,
        open=100.1, high=100.8, low=99.79, close=100.5, volume=200,
    )
    candidate = evaluate_super_risky_5m(
        candles, asof_timestamp=candles[-1].timestamp + 300,
        maintenance_margin_rate=0.005, contract_max_leverage=10,
        round_trip_cost_bps=10,
    )
    assert candidate is not None
    assert candidate.leverage == 10
    assert candidate.risk_reward >= 1.0


def test_super_risky_rejects_gross_rr_that_fails_after_costs():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    candles[-15] = candles[-15].model_copy(update={"high": 101.5})
    candles[-3] = candles[-3].model_copy(update={"high": 100.2})
    candles[-2] = candles[-2].model_copy(update={"high": 100.2})
    candles[-1] = Candle(
        timestamp=candles[-1].timestamp,
        open=100.1, high=100.8, low=99.79, close=100.5, volume=200,
    )
    candidate = evaluate_super_risky_5m(
        candles, asof_timestamp=candles[-1].timestamp + 300,
        maintenance_margin_rate=0.005, contract_max_leverage=50,
        round_trip_cost_bps=100,
    )
    assert candidate is None


def test_super_risky_accepts_recent_sweep_followed_by_separate_micro_break():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    # The sweep/reclaim occurs three closed bars before the decision candle.
    candles[-15] = candles[-15].model_copy(update={"high": 103.0})
    candles[-4] = Candle(timestamp=candles[-4].timestamp, open=100.0, high=100.1, low=99.4, close=100.1, volume=180)
    candles[-3] = Candle(timestamp=candles[-3].timestamp, open=100.0, high=100.2, low=99.9, close=100.1, volume=100)
    candles[-2] = Candle(timestamp=candles[-2].timestamp, open=100.1, high=100.3, low=100.0, close=100.2, volume=100)
    candles[-1] = Candle(timestamp=candles[-1].timestamp, open=100.2, high=101.0, low=100.1, close=100.8, volume=220)
    candidate = evaluate_super_risky_5m(
        candles, asof_timestamp=candles[-1].timestamp + 300,
        maintenance_margin_rate=None, contract_max_leverage=None,
        round_trip_cost_bps=10,
    )
    assert candidate is not None
    assert candidate.side == "LONG"
    assert candidate.stop < candles[-4].low


def test_super_risky_rejects_recent_sweep_if_later_bar_breaks_sweep_extreme():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    candles[-4] = Candle(timestamp=candles[-4].timestamp, open=100.0, high=100.1, low=99.4, close=100.1, volume=180)
    candles[-3] = Candle(timestamp=candles[-3].timestamp, open=100.0, high=100.2, low=99.3, close=100.1, volume=100)
    candles[-2] = Candle(timestamp=candles[-2].timestamp, open=100.1, high=100.3, low=100.0, close=100.2, volume=100)
    candles[-1] = Candle(timestamp=candles[-1].timestamp, open=100.2, high=101.0, low=100.1, close=100.8, volume=220)
    assert evaluate_super_risky_5m(
        candles, asof_timestamp=candles[-1].timestamp + 300,
        maintenance_margin_rate=None, contract_max_leverage=None,
        round_trip_cost_bps=10,
    ) is None


def test_super_risky_accepts_recent_short_sweep_with_separate_bearish_break():
    candles = [
        Candle(timestamp=1_800_000_000 + i * 300, open=100, high=100.2, low=99.8, close=100, volume=100)
        for i in range(220)
    ]
    candles[-15] = candles[-15].model_copy(update={"low": 97.0})
    candles[-4] = Candle(timestamp=candles[-4].timestamp, open=100.1, high=100.6, low=99.9, close=99.9, volume=180)
    candles[-3] = Candle(timestamp=candles[-3].timestamp, open=100.0, high=100.2, low=99.8, close=99.9, volume=100)
    candles[-2] = Candle(timestamp=candles[-2].timestamp, open=99.9, high=100.1, low=99.7, close=99.8, volume=100)
    candles[-1] = Candle(timestamp=candles[-1].timestamp, open=99.8, high=99.9, low=98.8, close=99.2, volume=220)
    candidate = evaluate_super_risky_5m(
        candles, asof_timestamp=candles[-1].timestamp + 300,
        maintenance_margin_rate=None, contract_max_leverage=None,
        round_trip_cost_bps=10,
    )
    assert candidate is not None
    assert candidate.side == "SHORT"
    assert candidate.stop > candles[-4].high


def _downtrend_5m_with_long_sweep(*, strong_trigger: bool):
    candles = []
    start = 1_800_000_000
    for i in range(260):
        close = 110.0 - i * 0.05
        open_price = close + 0.02
        candles.append(Candle(
            timestamp=start + i * 300,
            open=open_price, high=open_price + 0.03,
            low=close - 0.03, close=close, volume=100,
        ))
    sweep_index = len(candles) - 15
    prior = candles[sweep_index - 14:sweep_index - 2]
    prior_low = min(bar.low for bar in prior)
    # Preserve a meaningful structural target above the sweep while the
    # broader 15m/1h regime remains bearish.
    target_bar = sweep_index - 10
    candles[target_bar] = candles[target_bar].model_copy(update={"high": prior_low + 1.0})
    candles[sweep_index] = Candle(
        timestamp=candles[sweep_index].timestamp,
        open=prior_low + 0.05, high=prior_low + 0.20,
        low=prior_low - 0.10, close=prior_low + 0.10, volume=150,
    )
    for index in range(len(candles) - 14, len(candles) - 3):
        candles[index] = Candle(
            timestamp=candles[index].timestamp,
            open=prior_low + 0.08, high=prior_low + 0.12,
            low=prior_low + 0.05, close=prior_low + 0.10, volume=100,
        )
    for index in (-3, -2):
        candles[index] = Candle(
            timestamp=candles[index].timestamp,
            open=prior_low + 0.07, high=prior_low + 0.12,
            low=prior_low + 0.05, close=prior_low + 0.10, volume=100,
        )
    if strong_trigger:
        candles[-1] = Candle(
            timestamp=candles[-1].timestamp,
            open=prior_low + 0.08, high=prior_low + 0.22,
            low=prior_low + 0.07, close=prior_low + 0.20, volume=220,
        )
    else:
        candles[-1] = Candle(
            timestamp=candles[-1].timestamp,
            open=prior_low + 0.17, high=prior_low + 0.22,
            low=prior_low + 0.07, close=prior_low + 0.20, volume=100,
        )
    return candles


def test_higher_timeframe_context_identifies_downtrend_from_closed_5m_bars():
    from hamir_ai.super_risky_strategy import _higher_timeframe_bias
    candles = _downtrend_5m_with_long_sweep(strong_trigger=False)
    assert _higher_timeframe_bias(candles) == "SHORT"


def test_weak_countertrend_long_is_rejected_but_strong_displacement_reversal_is_allowed():
    weak = _downtrend_5m_with_long_sweep(strong_trigger=False)
    strong = _downtrend_5m_with_long_sweep(strong_trigger=True)
    kwargs = dict(
        asof_timestamp=weak[-1].timestamp + 300,
        maintenance_margin_rate=None,
        contract_max_leverage=None,
        round_trip_cost_bps=10,
    )
    assert evaluate_super_risky_5m(weak, **kwargs) is None
    candidate = evaluate_super_risky_5m(strong, **kwargs)
    assert candidate is not None
    assert candidate.side == "LONG"
    assert any("15m/1h directional context: SHORT" in reason for reason in candidate.reasons)
