import hashlib
import hmac

from hamir_ai.exchange.client import TheTrueTradeClient


def test_exchange_signature_matches_documented_payload():
    client = TheTrueTradeClient(api_key="key", api_secret="secret")
    headers = client._headers("get", "/users/profile")
    timestamp = headers["X-Timestamp"]
    expected = hmac.new(
        b"secret", f"{timestamp}GET/users/profile".encode(), hashlib.sha256
    ).hexdigest()
    assert headers["X-Signature"] == expected
