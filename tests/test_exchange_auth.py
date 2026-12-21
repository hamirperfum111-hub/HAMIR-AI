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


@pytest.mark.asyncio
async def test_exchange_client_honors_bounded_retry_budget():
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
        await client._get("/futures/udf/history", {"symbol": "BTCUSDT"})
    assert unavailable.calls == 2


def test_exchange_client_rejects_zero_retry_budget():
    with pytest.raises(ValueError, match="max_retries"):
        TheTrueTradeClient(max_retries=0)
