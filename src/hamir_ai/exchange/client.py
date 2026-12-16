"""Small async client for documented The True Trade public endpoints.

The initial integration deliberately uses only documented public endpoints:
- GET /futures/coingecko/contracts
- GET /futures/coingecko/orderbook/{ticker_id}

Candles/trades/mark-price endpoints are not assumed until their documentation
or the user's read-only API specification is verified.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

import httpx

from hamir_ai.exchange.models import Contract, OrderBook


class TheTrueTradeClient:
    def __init__(
        self,
        base_url: str = "https://apiv2.thetruetrade.io",
        timeout: float = 15.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    async def _get(self, path: str) -> Any:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(f"{self.base_url}{path}")
            response.raise_for_status()
            return response.json()

    async def get_contracts(self) -> list[Contract]:
        payload = await self._get("/futures/coingecko/contracts")
        rows = payload if isinstance(payload, list) else payload.get("data", [])
        return [Contract.model_validate(row) for row in rows]

    async def get_orderbook(self, ticker_id: str) -> OrderBook:
        safe_ticker = quote(ticker_id, safe="")
        payload = await self._get(
            f"/futures/coingecko/orderbook/{safe_ticker}"
        )
        if isinstance(payload, dict) and "data" in payload:
            payload = payload["data"]
        return OrderBook.model_validate(payload)
