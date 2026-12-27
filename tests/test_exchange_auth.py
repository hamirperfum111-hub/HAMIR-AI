import hashlib
import hmac

import httpx
import pytest

from hamir_ai.exchange.client import TheTrueTradeClient


def test_exchange_signature_matches_documented_payload():
    client = TheTrueTradeClient(api_key="key", api_secret="secret")
    headers = client._headers("get", "/users/profile")
    timestamp = headers["X-Timestamp"]
    expected = hmac.new(
        b"secret", f"{timestamp}GET/users/profile".encode(), hashlib.sha256
    ).hexdigest()
    assert headers["X-Signature"] == expected


def test_exchange_client_honors_bounded_retry_budget():
    import asyncio
    class Unavailable:
        def __init__(self):
            self.calls = 0

        async def get(self, url, headers, timeout):
            self.calls += 1
            request = httpx.Request("GET", url)
            return httpx.Response(503, request=request)

    unavailable = Unavailable()
    client = TheTrueTradeClient(
        api_key="key", api_secret="secret",
        http_client=unavailable, max_retries=2, timeout=8.0,
    )
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(client._get("/futures/udf/history", {"symbol": "BTCUSDT"}))
    assert unavailable.calls == 2


def test_exchange_client_rejects_zero_retry_budget():
    with pytest.raises(ValueError, match="max_retries"):
        TheTrueTradeClient(max_retries=0)


def test_exchange_client_allows_overlapping_network_calls_while_rate_limiting_starts():
    import asyncio

    class SlowClient:
        def __init__(self):
            self.active = 0
            self.max_active = 0

        async def get(self, url, headers, timeout):
            self.active += 1
            self.max_active = max(self.max_active, self.active)
            await asyncio.sleep(0.6)
            self.active -= 1
            return httpx.Response(200, json={"ok": True}, request=httpx.Request("GET", url))

    slow = SlowClient()
    client = TheTrueTradeClient(http_client=slow, max_retries=1, request_interval=0.35)
    async def run():
        return await asyncio.gather(*(client._get("/futures/udf/history", {"n": i}) for i in range(3)))

    results = asyncio.run(run())
    assert all(result == {"ok": True} for result in results)
    assert slow.max_active >= 2


def test_exchange_client_retries_transient_transport_errors():
    import asyncio

    class FlakyClient:
        def __init__(self):
            self.calls = 0

        async def get(self, url, headers, timeout):
            self.calls += 1
            if self.calls == 1:
                raise httpx.ReadTimeout("temporary timeout")
            return httpx.Response(200, json={"ok": True}, request=httpx.Request("GET", url))

    flaky = FlakyClient()
    client = TheTrueTradeClient(http_client=flaky, max_retries=2, request_interval=0)
    result = asyncio.run(client._get("/futures/udf/history", {"symbol": "BTCUSDT"}))
    assert result == {"ok": True}
    assert flaky.calls == 2


def test_exchange_client_rejects_negative_request_interval():
    with pytest.raises(ValueError, match="request_interval"):
        TheTrueTradeClient(request_interval=-0.1)


def test_exchange_client_uses_latency_budgeted_default_request_spacing():
    client = TheTrueTradeClient()
    assert client.request_interval == 0.10
