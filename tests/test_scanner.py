import pytest

from hamir_ai.exchange.models import Contract, OrderBook
from hamir_ai.scanner import ScannerConfig, eligible_contracts, spread_pct, best_executable_quotes


def test_spread_percentage():
    contract = Contract(ticker_id="BTC_USDT", bid=99.0, ask=101.0)
    assert spread_pct(contract) == 2.0


def test_spread_rejects_missing_or_invalid_quotes():
    assert spread_pct(Contract(ticker_id="A", bid=None, ask=10)) is None
    assert spread_pct(Contract(ticker_id="B", bid=11, ask=10)) is None


def test_scanner_rejects_missing_quotes_volume_and_invalid_price():
    contracts = [
        Contract(ticker_id="GOOD", last_price=100, bid=99.9, ask=100.1, target_volume=1000),
        Contract(ticker_id="NO_BOOK", last_price=100, target_volume=1000),
        Contract(ticker_id="NO_VOL", last_price=100, bid=99.9, ask=100.1),
        Contract(ticker_id="WIDE", last_price=100, bid=90, ask=110, target_volume=1000),
        Contract(ticker_id="BAD", last_price=0, bid=99, ask=100, target_volume=1000),
    ]
    assert [c.ticker_id for c in eligible_contracts(contracts)] == ["GOOD"]


def test_scanner_volume_threshold():
    contracts = [Contract(ticker_id="A", last_price=10, bid=9.99, ask=10.01, target_volume=50)]
    assert eligible_contracts(contracts, ScannerConfig(min_quote_volume=100)) == []


def test_contract_requires_market_identifier():
    with pytest.raises(ValueError):
        Contract(last_price=1)


def test_contract_accepts_numeric_strings():
    c = Contract(ticker_id="BTCUSDT", last_price="100", bid="99", ask="101", target_volume="20")
    assert c.last_price == 100


def test_best_executable_quotes_ignores_zero_size_and_rejects_bad_books():
    book = OrderBook(
        bids=[[100.0, 0.0], [99.9, 2.0], [99.8, 5.0]],
        asks=[[99.8, 0.0], [100.1, 3.0], [100.2, 4.0]],
    )
    assert best_executable_quotes(book) == (99.9, 100.1)
    empty = OrderBook(bids=[[100.0, 0.0]], asks=[[101.0, 0.0]])
    crossed = OrderBook(bids=[[101.0, 2.0]], asks=[[100.0, 2.0]])
    assert best_executable_quotes(empty) == (None, None)
    assert best_executable_quotes(crossed) == (None, None)
