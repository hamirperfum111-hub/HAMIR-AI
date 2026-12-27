from hamir_ai.asset_selection import rank_contracts
from hamir_ai.exchange.models import Contract


def test_rank_contracts_prefers_liquid_tight_low_carry_contracts():
    contracts = [
        Contract(ticker_id="LOW", last_price=100, index_price=99, bid=99, ask=101,
                 target_volume=100, open_interest_usd=1000, funding_rate=0.01),
        Contract(ticker_id="HIGH", last_price=100, index_price=100, bid=99.99, ask=100.01,
                 target_volume=1_000_000, open_interest_usd=5_000_000, funding_rate=0.0001),
        Contract(ticker_id="MID", last_price=100, index_price=100, bid=99.9, ask=100.1,
                 target_volume=10_000, open_interest_usd=100_000, funding_rate=0.001),
    ]
    ranked = rank_contracts(contracts)
    assert [item.contract.ticker_id for item in ranked] == ["HIGH", "MID", "LOW"]
    assert ranked[0].score > ranked[-1].score


def test_rank_contracts_does_not_drop_contracts_with_missing_optional_features():
    contracts = [
        Contract(ticker_id="A", last_price=10, bid=9.99, ask=10.01, target_volume=100),
        Contract(ticker_id="B", last_price=20, bid=19.99, ask=20.01, target_volume=200),
    ]
    ranked = rank_contracts(contracts)
    assert len(ranked) == len(contracts)
    assert all(item.components["open_interest"] == 50 for item in ranked)
    assert all(item.components["funding_cost"] == 50 for item in ranked)
    assert all(item.basis_pct is None for item in ranked)
    assert all(item.basis_rank_score is None for item in ranked)


def test_basis_is_separate_alpha_rank_not_mixed_into_quality_score():
    contracts = [
        Contract(ticker_id="PREMIUM", last_price=100, mark_price=101, index_price=100,
                 bid=99.99, ask=100.01, target_volume=1000),
        Contract(ticker_id="DISCOUNT", last_price=100, mark_price=99, index_price=100,
                 bid=99.99, ask=100.01, target_volume=1000),
        Contract(ticker_id="PAR", last_price=100, mark_price=100, index_price=100,
                 bid=99.99, ask=100.01, target_volume=1000),
    ]
    ranked = {item.contract.ticker_id: item for item in rank_contracts(contracts)}
    assert ranked["PREMIUM"].basis_pct == 1.0
    assert ranked["DISCOUNT"].basis_pct == -1.0
    assert ranked["DISCOUNT"].basis_rank_score > ranked["PAR"].basis_rank_score
    assert ranked["PAR"].basis_rank_score > ranked["PREMIUM"].basis_rank_score
    assert len({item.score for item in ranked.values()}) == 1


def test_rank_contracts_empty_and_singleton():
    assert rank_contracts([]) == []
    one = rank_contracts([Contract(ticker_id="ONE", last_price=1, bid=.999, ask=1.001, target_volume=10)])
    assert len(one) == 1
    assert one[0].score == 50.0



def test_basis_uses_exchange_mark_price_instead_of_last_trade_when_available():
    contracts = [
        Contract(ticker_id="MARK", last_price=101, mark_price=100, index_price=100,
                 bid=100.99, ask=101.01, target_volume=1000),
        Contract(ticker_id="LAST", last_price=99, index_price=100,
                 bid=98.99, ask=99.01, target_volume=1000),
    ]
    ranked = {item.contract.ticker_id: item for item in rank_contracts(contracts)}
    assert ranked["MARK"].basis_pct == 0.0
    assert ranked["LAST"].basis_pct == -1.0


def test_funding_quality_is_normalized_to_a_24_hour_cost_across_intervals():
    contracts = [
        Contract(
            ticker_id="EIGHT_HOUR", last_price=100, bid=99.99, ask=100.01,
            target_volume=1000, funding_rate=0.0001, funding_interval_hours=8,
        ),
        Contract(
            ticker_id="TWENTY_FOUR_HOUR", last_price=100, bid=99.99, ask=100.01,
            target_volume=1000, funding_rate=0.0003, funding_interval_hours=24,
        ),
        Contract(
            ticker_id="LOWER_COST", last_price=100, bid=99.99, ask=100.01,
            target_volume=1000, funding_rate=0.0001, funding_interval_hours=24,
        ),
    ]

    ranked = {item.contract.ticker_id: item for item in rank_contracts(contracts)}

    assert ranked["EIGHT_HOUR"].funding_cost_24h == 0.0003
    assert ranked["TWENTY_FOUR_HOUR"].funding_cost_24h == 0.0003
    assert ranked["LOWER_COST"].funding_cost_24h == 0.0001
    assert ranked["LOWER_COST"].components["funding_cost"] > ranked["EIGHT_HOUR"].components["funding_cost"]


def test_funding_without_a_valid_interval_is_not_assumed_to_be_eight_hourly():
    contracts = [
        Contract(ticker_id="UNKNOWN", last_price=100, bid=99.99, ask=100.01,
                 target_volume=1000, funding_rate=0.0001),
        Contract(ticker_id="KNOWN", last_price=100, bid=99.99, ask=100.01,
                 target_volume=1000, funding_rate=0.0002, funding_interval_hours=8),
    ]

    ranked = {item.contract.ticker_id: item for item in rank_contracts(contracts)}

    assert ranked["UNKNOWN"].funding_cost_24h is None
    assert ranked["UNKNOWN"].components["funding_cost"] == 50.0
    assert ranked["KNOWN"].funding_cost_24h == 0.0006


def _trend_candles(start: float, step: float, count: int, interval: int):
    from hamir_ai.exchange.models import Candle

    rows = []
    for i in range(count):
        close = start + step * i
        open_price = close - step * 0.2
        rows.append(Candle(
            timestamp=(i + 1) * interval,
            open=open_price,
            high=max(open_price, close) + 0.1,
            low=min(open_price, close) - 0.1,
            close=close,
            volume=100 + i,
        ))
    return rows


def test_discovery_rank_uses_history_to_separate_uptrend_and_downtrend():
    from hamir_ai.asset_selection import rank_discovery_contracts

    up = Contract(ticker_id="UPUSDT", last_price=110, bid=109.99, ask=110.01,
                  target_volume=1_000_000, open_interest_usd=5_000_000)
    down = Contract(ticker_id="DOWNUSDT", last_price=90, bid=89.99, ask=90.01,
                    target_volume=1_000_000, open_interest_usd=5_000_000)
    histories = {
        "UPUSDT": (_trend_candles(100, 0.5, 24, 900), _trend_candles(100, 1, 8, 3600)),
        "DOWNUSDT": (_trend_candles(100, -0.5, 24, 900), _trend_candles(100, -1, 8, 3600)),
    }

    ranked = rank_discovery_contracts([up, down], histories)

    by_symbol = {item.contract.market_symbol: item for item in ranked}
    assert by_symbol["UPUSDT"].direction == "LONG"
    assert by_symbol["DOWNUSDT"].direction == "SHORT"
    assert by_symbol["UPUSDT"].score > by_symbol["DOWNUSDT"].score
    assert by_symbol["UPUSDT"].coverage == 1.0


def test_discovery_rank_keeps_missing_history_visible_with_lower_coverage():
    from hamir_ai.asset_selection import rank_discovery_contracts

    contract = Contract(ticker_id="NOHISTORY", last_price=10, bid=9.99, ask=10.01,
                        target_volume=1000)
    ranked = rank_discovery_contracts([contract], {})

    assert len(ranked) == 1
    assert ranked[0].coverage == 0.25
    assert ranked[0].components["trend_persistence"] is None
    assert ranked[0].components["relative_strength_6h"] is None
    assert ranked[0].components["impulse_15m"] is None


def test_discovery_ranking_is_not_a_signal_and_never_drops_contracts():
    from hamir_ai.asset_selection import rank_discovery_contracts

    contracts = [
        Contract(ticker_id=f"C{i}USDT", last_price=10 + i, bid=9.99 + i,
                 ask=10.01 + i, target_volume=1000 + i)
        for i in range(3)
    ]
    ranked = rank_discovery_contracts(contracts, {})

    assert {item.contract.market_symbol for item in ranked} == {
        item.market_symbol for item in contracts
    }
    assert all(item.direction == "NEUTRAL" for item in ranked)



def test_discovery_rank_keeps_flat_history_direction_neutral():
    from hamir_ai.asset_selection import rank_discovery_contracts

    contract = Contract(
        ticker_id="FLAT",
        last_price=100,
        bid=99.99,
        ask=100.01,
        target_volume=1000,
    )
    flat_15m = _trend_candles(100, 0, 24, 900)
    flat_1h = _trend_candles(100, 0, 8, 3600)

    ranked = rank_discovery_contracts(
        [contract], {"FLAT": (flat_15m, flat_1h)}
    )

    assert ranked[0].direction == "NEUTRAL"
    assert ranked[0].coverage == 1.0


def test_discovery_uses_six_hour_15m_return_when_one_hour_context_is_missing():
    from hamir_ai.asset_selection import rank_discovery_contracts

    rising = Contract(ticker_id="RISING", last_price=110, bid=109.99, ask=110.01,
                      target_volume=1000)
    falling = Contract(ticker_id="FALLING", last_price=90, bid=89.99, ask=90.01,
                       target_volume=1000)
    histories = {
        "RISING": (_trend_candles(100, 0.5, 30, 900), None),
        "FALLING": (_trend_candles(100, -0.5, 30, 900), None),
    }
    ranked = rank_discovery_contracts([rising, falling], histories)
    by_symbol = {item.contract.market_symbol: item for item in ranked}
    assert by_symbol["RISING"].direction == "LONG"
    assert by_symbol["FALLING"].direction == "SHORT"
    assert by_symbol["RISING"].coverage < 1.0
    assert by_symbol["RISING"].components["trend_persistence"] is None


def test_discovery_impulse_uses_one_closed_15m_bar_not_four_bar_hourly_move():
    from hamir_ai.asset_selection import _history_features

    candles = _trend_candles(100, 1.0, 20, 900)
    # A large move occurred earlier in the hour, but the latest 15m bar is flat.
    candles[-2] = candles[-2].model_copy(update={
        "open": 118.0, "high": 118.2, "low": 117.8, "close": 118.0,
    })
    candles[-1] = candles[-1].model_copy(update={
        "open": 118.0, "high": 118.1, "low": 117.9, "close": 118.05,
    })

    _, _, impulse = _history_features(candles, None)

    assert impulse is not None
    assert 0 < impulse < 0.1
