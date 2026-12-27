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


def test_actual_exchange_ticker_volume_aliases():
    row = TheTrueTradeClient._normalize_market_row({
        "symbol": "BTCUSDT",
        "lastPrice": "50000",
        "turnover24hQuote": "1234567",
        "volume24hBase": "24.5",
        "openValue": "7654321",
    })
    from hamir_ai.exchange.models import Contract
    market = Contract.model_validate(row)
    assert market.target_volume == 1234567
    assert market.base_volume == 24.5
    assert market.open_interest_usd == 7654321


def test_orderbook_accepts_object_levels():
    from hamir_ai.exchange.models import OrderBook
    book = OrderBook.model_validate({
        "bids": [{"price": "99.5", "size": "2"}],
        "asks": [{"p": "100.5", "q": "3"}],
    })
    assert book.bids == [[99.5, 2.0]]
    assert book.asks == [[100.5, 3.0]]


def test_closed_candle_filter_excludes_forming_bar():
    from hamir_ai.exchange.client import TheTrueTradeClient
    from hamir_ai.exchange.models import Candle
    candles = [
        Candle(timestamp=900, open=1, high=2, low=1, close=2, volume=10),
        Candle(timestamp=1800, open=2, high=3, low=2, close=3, volume=10),
    ]
    closed = TheTrueTradeClient.closed_candles(candles, "15", now=2600)
    assert [c.timestamp for c in closed] == [900]


def test_candle_series_rejects_missing_intervals():
    candles = [
        Candle(timestamp=900, open=1, high=2, low=1, close=2, volume=10),
        Candle(timestamp=2700, open=2, high=3, low=2, close=3, volume=10),
    ]
    with pytest.raises(ValueError, match="missing intervals"):
        TheTrueTradeClient.validate_candle_series(candles, "15", minimum=2)


def test_candle_series_accepts_aligned_contiguous_history():
    candles = [
        Candle(timestamp=900, open=1, high=2, low=1, close=2, volume=10),
        Candle(timestamp=1800, open=2, high=3, low=2, close=3, volume=10),
    ]
    TheTrueTradeClient.validate_candle_series(candles, "15", minimum=2)



def test_market_alias_normalization_includes_mark_and_funding_schedule():
    from hamir_ai.exchange.client import TheTrueTradeClient
    from hamir_ai.exchange.models import Contract

    row = TheTrueTradeClient._normalize_market_row({
        "symbol": "XRPUSDT",
        "lastPrice": "0.7484",
        "markPrice": "0.7481",
        "indexPrice": "0.7481",
        "fundingRate": "0.00006",
        "fundingIntervalHours": 8,
        "nextFundingTime": "2026-12-22T16:00:00Z",
    })
    market = Contract.model_validate(row)
    assert market.mark_price == 0.7481
    assert market.index_price == 0.7481
    assert market.funding_interval_hours == 8
    assert market.next_funding_time == "2026-12-22T16:00:00Z"



def test_get_orderbook_uses_documented_timestamped_public_route():
    import asyncio
    import httpx

    requests = []

    async def handler(request):
        requests.append(request.url.path)
        return httpx.Response(200, json={
            "ticker_id": "BTCUSDT-PERP",
            "timestamp": 1_798_044_292_100,
            "bids": [[99.0, 2.0]],
            "asks": [[101.0, 3.0]],
        })

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = TheTrueTradeClient(http_client=http, request_interval=0)
            return await client.get_orderbook("BTCUSDT")

    book = asyncio.run(run())
    assert requests == ["/futures/coinmarketcap/orderbook/BTCUSDT-PERP"]
    assert book.timestamp == 1_798_044_292_100
    assert book.bids == [[99.0, 2.0]]
    assert book.asks == [[101.0, 3.0]]


def test_get_orderbook_falls_back_only_on_unknown_ticker_and_keeps_missing_timestamp():
    import asyncio
    import httpx

    requests = []

    async def handler(request):
        requests.append(request.url.path)
        if request.url.path.startswith("/futures/coinmarketcap/orderbook/"):
            return httpx.Response(404, json={"message": "unknown ticker"})
        return httpx.Response(200, json={
            "symbol": "OLDUSDT",
            "bids": [{"price": "99.0", "size": "2.0"}],
            "asks": [{"price": "101.0", "size": "3.0"}],
        })

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            client = TheTrueTradeClient(http_client=http, request_interval=0)
            return await client.get_orderbook("OLDUSDT")

    book = asyncio.run(run())
    assert requests == [
        "/futures/coinmarketcap/orderbook/OLDUSDT-PERP",
        "/futures/markets/orderbook",
    ]
    assert book.timestamp is None


def test_contract_normalizes_venue_margin_and_leverage_tiers():
    row = TheTrueTradeClient._normalize_market_row({
        "symbol": "1000PEPEUSDT",
        "maintenanceMarginRate": "0.1",
        "maxLeverage": 75,
        "defaultLeverage": 10,
        "leverageTiers": [
            {"minNotional": "0", "maxNotional": "20000", "maxLeverage": 75},
            {"minNotional": "20000", "maxNotional": "200000", "maxLeverage": 50},
        ],
    })
    from hamir_ai.exchange.models import Contract

    market = Contract.model_validate(row)
    assert market.maintenance_margin_rate == 0.1
    assert market.max_leverage == 75
    assert market.default_leverage == 10
    assert market.leverage_tiers[0]["maxNotional"] == "20000"
