import asyncio

import httpx
import pytest

from hamir_ai.exchange.toobit_client import ToobitClient


def test_toobit_symbol_mapping_is_usdt_perpetual_specific():
    assert ToobitClient.toobit_symbol("BTCUSDT") == "BTC-SWAP-USDT"
    assert ToobitClient.toobit_symbol("BTC-SWAP-USDT") == "BTC-SWAP-USDT"
    assert ToobitClient.canonical_symbol("BTC-SWAP-USDT") == "BTCUSDT"
    with pytest.raises(ValueError):
        ToobitClient.toobit_symbol("BTCUSD")
    with pytest.raises(ValueError):
        ToobitClient.toobit_symbol("BTC-PERP-USDT")


def test_toobit_contracts_include_only_live_usdt_linear_perpetuals():
    payload = {
        "contracts": [
            {
                "symbol": "BTC-SWAP-USDT", "status": "TRADING",
                "inverse": False, "marginToken": "USDT", "underlying": "BTC",
            },
            {
                "symbol": "BTC-SWAP", "status": "TRADING",
                "inverse": True, "marginToken": "BTC", "underlying": "BTC",
            },
            {
                "symbol": "ETH-SWAP-USDT", "status": "OFFLINE",
                "inverse": False, "marginToken": "USDT", "underlying": "ETH",
            },
        ]
    }

    async def handler(request):
        if request.url.path == "/api/v1/exchangeInfo":
            return httpx.Response(200, json=payload)
        assert request.url.path == "/quote/v1/contract/ticker/24hr"
        return httpx.Response(200, json=[{
            "s": "BTC-SWAP-USDT", "c": "45435.1", "v": "146303416.2",
            "qv": "6595525008.58017", "b": "45435", "a": "45435.1",
            "h": "45886.9", "l": "44436.4",
        }])

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as transport:
            client = ToobitClient(http_client=transport, request_interval=0)
            return await client.get_contracts()

    contracts = asyncio.run(run())
    assert len(contracts) == 1
    assert contracts[0].ticker_id == "BTCUSDT"
    assert contracts[0].market_symbol == "BTC-SWAP-USDT"
    assert contracts[0].target_currency == "USDT"
    assert contracts[0].last_price == 45435.1
    assert contracts[0].target_volume == 6595525008.58017
    assert contracts[0].bid == 45435
    assert contracts[0].ask == 45435.1


def test_toobit_orderbook_normalizes_public_depth_response():
    async def handler(request):
        assert request.url.path == "/quote/v1/depth"
        assert request.url.params["symbol"] == "BTC-SWAP-USDT"
        assert request.url.params["limit"] == "5"
        return httpx.Response(200, json={
            "t": 1797928824980,
            "b": [["45514.7", "2.0"]],
            "a": [["45514.8", "3.0"]],
        })

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as transport:
            client = ToobitClient(http_client=transport, request_interval=0)
            return await client.get_orderbook("BTCUSDT", limit=5)

    book = asyncio.run(run())
    assert book.timestamp == 1797928824980
    assert book.bids == [[45514.7, 2.0]]
    assert book.asks == [[45514.8, 3.0]]


def test_toobit_candles_convert_milliseconds_and_preserve_ohlcv():
    async def handler(request):
        assert request.url.path == "/quote/v1/klines"
        assert request.url.params["symbol"] == "BTC-SWAP-USDT"
        assert request.url.params["interval"] == "15m"
        assert request.url.params["startTime"] == str(1797900000 * 1000)
        assert request.url.params["endTime"] == str(1797927000 * 1000)
        assert request.url.params["limit"] == "400"
        return httpx.Response(200, json=[
            [1797900000000, "100", "102", "99", "101", "12.5", 0, "1262.5", 8, "7", "700"],
        ])

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as transport:
            client = ToobitClient(http_client=transport, request_interval=0)
            return await client.get_candles(
                "BTCUSDT", "15", 1797900000, 1797927000, 400
            )

    candles = asyncio.run(run())
    assert len(candles) == 1
    assert candles[0].timestamp == 1797900000
    assert (candles[0].open, candles[0].high, candles[0].low, candles[0].close) == (100, 102, 99, 101)
    assert candles[0].volume == 12.5


def test_toobit_funding_history_uses_settlement_id_pagination():
    async def handler(request):
        assert request.url.path == "/api/v1/futures/historyFundingRate"
        assert request.url.params["symbol"] == "BTC-SWAP-USDT"
        assert request.url.params["fromId"] == "100"
        assert request.url.params["endId"] == "200"
        assert request.url.params["limit"] == "1000"
        return httpx.Response(200, json=[{
            "id": "150", "symbol": "BTC-SWAP-USDT",
            "settleTime": "1797926400000", "settleRate": "0.0001", "period": "8H",
        }])

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as transport:
            client = ToobitClient(http_client=transport, request_interval=0)
            return await client.get_funding_history(
                "BTCUSDT", from_id=100, end_id=200, limit=1000
            )

    rows = asyncio.run(run())
    assert rows[0]["settleTime"] == "1797926400000"
    assert rows[0]["settleRate"] == "0.0001"
