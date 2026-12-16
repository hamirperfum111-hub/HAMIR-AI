import pytest

from hamir_ai.exchange.client import TheTrueTradeClient
from hamir_ai.exchange.models import Candle


def test_parse_udf_candles_sorts_and_deduplicates():
    payload = {
        "s": "ok",
        "t": [120, 60, 60],
        "o": [2, 1, 1],
        "h": [3, 2, 2],
        "l": [1.5, 0.5, 0.5],
        "c": [2.5, 1.5, 1.5],
        "v": [10, 5, 5],
    }
    candles = TheTrueTradeClient._parse_candles(payload)
    assert [c.timestamp for c in candles] == [60, 120]


def test_parse_udf_no_data():
    assert TheTrueTradeClient._parse_candles({"s": "no_data"}) == []


def test_parse_rejects_inconsistent_columns():
    with pytest.raises(ValueError):
        TheTrueTradeClient._parse_candles({"s": "ok", "t": [1], "o": [], "h": [1], "l": [1], "c": [1]})


def test_candle_rejects_impossible_ohlc():
    with pytest.raises(ValueError):
        Candle(timestamp=1, open=10, high=9, low=8, close=9, volume=1)


def test_market_alias_normalization():
    row = TheTrueTradeClient._normalize_market_row({
        "symbol": "BTCUSDT",
        "lastPrice": "50000",
        "quoteVolume24h": "1200000",
        "bidPrice": "49990",
        "askPrice": "50010",
    })
    from hamir_ai.exchange.models import Contract
    market = Contract.model_validate(row)
    assert market.market_symbol == "BTCUSDT"
    assert market.last_price == 50000
    assert market.target_volume == 1200000
    assert market.bid == 49990
    assert market.ask == 50010
