from hamir_ai.exchange.models import Contract
from hamir_ai.scanner import eligible_contracts, spread_pct


def test_spread_percentage() -> None:
    contract = Contract(ticker_id="BTC_USDT", bid=99.0, ask=101.0)
    assert spread_pct(contract) == 2.0


def test_scanner_rejects_invalid_price_and_wide_spread() -> None:
    contracts = [
        Contract(ticker_id="GOOD", last_price=100, bid=99.9, ask=100.1),
        Contract(ticker_id="WIDE", last_price=100, bid=90, ask=110),
        Contract(ticker_id="BAD", last_price=0, bid=99, ask=100),
    ]
    result = eligible_contracts(contracts)
    assert [item.ticker_id for item in result] == ["GOOD"]
