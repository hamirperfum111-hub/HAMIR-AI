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



def test_orderbook_pressure_uses_notional_weighted_depth_and_microprice():
    from hamir_ai.exchange.models import OrderBook
    from hamir_ai.scanner import orderbook_pressure

    book = OrderBook(
        bids=[[99.0, 5.0], [98.0, 2.0], [97.0, 1.0]],
        asks=[[101.0, 1.0], [102.0, 1.0], [103.0, 1.0]],
    )
    result = orderbook_pressure(book, depth=3)
    expected_bid = 99 * 5 + 98 * 2 + 97
    expected_ask = 101 + 102 + 103
    assert result.bid_notional_5 == expected_bid
    assert result.ask_notional_5 == expected_ask
    assert result.imbalance_5 == (expected_bid - expected_ask) / (expected_bid + expected_ask)
    assert result.microprice_delta_bps > 0


def test_orderbook_pressure_is_neutral_for_balanced_best_queue_and_depth():
    from hamir_ai.exchange.models import OrderBook
    from hamir_ai.scanner import orderbook_pressure

    book = OrderBook(
        bids=[[99.0, 1.0], [98.0, 104.0 / 98.0]],
        asks=[[101.0, 1.0], [102.0, 1.0]],
    )
    result = orderbook_pressure(book, depth=2)
    assert result.imbalance_5 == 0
    assert result.microprice_delta_bps == 0


def test_orderbook_pressure_fails_closed_for_missing_or_crossed_book():
    from hamir_ai.exchange.models import OrderBook
    from hamir_ai.scanner import orderbook_pressure

    assert orderbook_pressure(OrderBook(bids=[], asks=[])).imbalance_5 is None
    crossed = OrderBook(bids=[[101, 2]], asks=[[100, 2]])
    assert orderbook_pressure(crossed).microprice_delta_bps is None



def test_orderbook_pressure_ignores_stale_or_future_timestamp():
    from hamir_ai.exchange.models import OrderBook
    from hamir_ai.scanner import orderbook_pressure

    levels = dict(bids=[[99, 2]], asks=[[101, 1]])
    stale = OrderBook(timestamp=1_700_000_000_000, **levels)
    future = OrderBook(timestamp=1_700_000_020_000, **levels)
    assert orderbook_pressure(stale, now=1_700_000_030, max_age_seconds=15).imbalance_5 is None
    assert orderbook_pressure(future, now=1_700_000_000, max_age_seconds=15).imbalance_5 is None


def test_orderbook_pressure_requires_timestamp_when_freshness_is_requested():
    from hamir_ai.exchange.models import OrderBook
    from hamir_ai.scanner import orderbook_pressure

    book = OrderBook(bids=[[99, 2]], asks=[[101, 1]])
    assert orderbook_pressure(book, now=1_700_000_000, max_age_seconds=15).imbalance_5 is None


def test_orderbook_is_fresh_rejects_missing_stale_and_future_timestamps():
    from hamir_ai.exchange.models import OrderBook
    from hamir_ai.scanner import orderbook_is_fresh

    levels = {"bids": [[99, 2]], "asks": [[101, 1]]}
    assert orderbook_is_fresh(OrderBook(timestamp=1_700_000_000_000, **levels),
                              now=1_700_000_010, max_age_seconds=15)
    assert orderbook_is_fresh(OrderBook(timestamp=1_700_000_000, **levels),
                              now=1_700_000_010, max_age_seconds=15)
    assert not orderbook_is_fresh(OrderBook(**levels), now=1_700_000_010)
    assert not orderbook_is_fresh(OrderBook(timestamp=1_700_000_000_000, **levels),
                                  now=1_700_000_030, max_age_seconds=15)
    assert not orderbook_is_fresh(OrderBook(timestamp=1_700_000_020_000, **levels),
                                  now=1_700_000_010, max_age_seconds=15)
