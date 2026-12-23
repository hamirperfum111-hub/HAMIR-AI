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
    assert ranked["TWENTY_FOUR_HOUR"].funding_cost_24h_pct == 0.03
    assert ranked["LOWER_COST"].funding_cost_24h_pct == 0.0001
    assert ranked["LOWER_COST"].components["funding_cost"] > ranked["EIGHT_HOUR"].components["funding_cost"]


def test_funding_without_a_valid_interval_is_not_assumed_to_be_eight_hourly():
    contracts = [
        Contract(ticker_id="UNKNOWN", last_price=100, bid=99.99, ask=100.01,
                 target_volume=1000, funding_rate=0.0001),
        Contract(ticker_id="KNOWN", last_price=100, bid=99.99, ask=100.01,
                 target_volume=1000, funding_rate=0.0002, funding_interval_hours=8),
    ]

    ranked = {item.contract.ticker_id: item for item in rank_contracts(contracts)}

    assert ranked["UNKNOWN"].funding_cost_24h_pct is None
    assert ranked["UNKNOWN"].components["funding_cost"] == 50.0
    assert ranked["KNOWN"].funding_cost_24h_pct == 0.0006
