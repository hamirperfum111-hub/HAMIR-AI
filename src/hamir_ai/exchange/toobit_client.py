"""Read-only public market-data adapter for Toobit USDT-M perpetuals."""

from __future__ import annotations

import asyncio
import time
from typing import Any
from urllib.parse import urlparse

import httpx

from hamir_ai.exchange.models import Candle, Contract, OrderBook


class ToobitClient:
    """Toobit public USDT-M market-data client; deliberately has no order methods."""

    def __init__(
        self,
        base_url: str = "https://api.toobit.com",
        timeout: float = 15.0,
        http_client: httpx.AsyncClient | None = None,
        max_retries: int = 3,
        request_interval: float = 0.15,
    ) -> None:
        parsed = urlparse(base_url)
        if parsed.scheme != "https" or parsed.hostname not in {"api.toobit.com"}:
            raise ValueError("Toobit base_url must use https://api.toobit.com")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if max_retries < 1:
            raise ValueError("max_retries must be at least one")
        if request_interval < 0:
            raise ValueError("request_interval cannot be negative")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.request_interval = request_interval
        self._http_client = http_client
        self._request_lock = asyncio.Lock()
        self._last_request_at = 0.0

    @staticmethod
    def toobit_symbol(symbol: str) -> str:
        value = str(symbol).strip().upper()
        if value.endswith("-SWAP-USDT"):
            base = value[:-len("-SWAP-USDT")]
            if base and base.isalnum():
                return value
            raise ValueError("invalid Toobit USDT-M perpetual symbol")
        if value.endswith("USDT"):
            base = value[:-4]
            if base and base.isalnum():
                return f"{base}-SWAP-USDT"
        raise ValueError("only USDT-M linear perpetual symbols are supported")

    @staticmethod
    def canonical_symbol(symbol: str) -> str:
        value = str(symbol).strip().upper()
        if value.endswith("-SWAP-USDT"):
            base = value[:-len("-SWAP-USDT")]
            if base and base.isalnum():
                return f"{base}USDT"
        if value.endswith("USDT"):
            base = value[:-4]
            if base and base.isalnum():
                return value
        raise ValueError("only USDT-M linear perpetual symbols are supported")

    @staticmethod
    def _interval(resolution: str) -> str:
        value = str(resolution).strip().lower()
        aliases = {
            "1": "1m", "3": "3m", "5": "5m", "10": "10m",
            "15": "15m", "30": "30m", "60": "1h",
            "120": "2h", "240": "4h", "360": "6h",
            "720": "12h", "1440": "1d",
        }
        if value in aliases:
            return aliases[value]
        if value in set(aliases.values()):
            return value
        raise ValueError(f"unsupported Toobit candle interval: {resolution}")

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        for attempt in range(self.max_retries):
            async with self._request_lock:
                delay = self.request_interval - (time.monotonic() - self._last_request_at)
                if delay > 0:
                    await asyncio.sleep(delay)
                self._last_request_at = time.monotonic()
            try:
                if self._http_client is not None:
                    response = await self._http_client.get(
                        f"{self.base_url}{path}", params=params, timeout=self.timeout
                    )
                else:
                    async with httpx.AsyncClient(timeout=self.timeout) as client:
                        response = await client.get(f"{self.base_url}{path}", params=params)
            except httpx.TransportError:
                if attempt == self.max_retries - 1:
                    raise
                await asyncio.sleep(min(2 ** attempt, 8))
                continue
            if response.status_code == 429 or response.status_code in (500, 502, 503, 504):
                if attempt == self.max_retries - 1:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After")
                try:
                    wait = float(retry_after) if retry_after else min(2 ** attempt, 8)
                except ValueError:
                    wait = min(2 ** attempt, 8)
                await asyncio.sleep(max(0.25, min(wait, 15)))
                continue
            response.raise_for_status()
            return response.json()
        raise RuntimeError("Toobit request retry loop exhausted")

    @staticmethod
    def _rows(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            if any(not isinstance(item, dict) for item in payload):
                raise ValueError("Toobit response rows must be objects")
            return payload
        if isinstance(payload, dict):
            for key in ("data", "items", "result"):
                rows = payload.get(key)
                if isinstance(rows, list) and all(isinstance(item, dict) for item in rows):
                    return rows
        raise ValueError("Toobit response does not contain a recognized row list")

    async def get_market_stats(self) -> list[dict[str, Any]]:
        """Return Toobit's 24h contract ticker rows, including quote volume."""
        return self._rows(await self._get("/quote/v1/contract/ticker/24hr"))

    async def get_contracts(self) -> list[Contract]:
        payload, stats = await asyncio.gather(
            self._get("/api/v1/exchangeInfo"),
            self.get_market_stats(),
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("contracts"), list):
            raise ValueError("Toobit exchangeInfo has no contracts list")
        stats_by_symbol = {
            str(row.get("s") or row.get("symbol") or "").upper(): row
            for row in stats
        }
        contracts: list[Contract] = []
        for row in payload["contracts"]:
            if not isinstance(row, dict):
                continue
            symbol = str(row.get("symbol") or "").upper()
            if (
                row.get("status") != "TRADING"
                or row.get("inverse") is not False
                or str(row.get("marginToken") or row.get("quoteAsset") or "").upper() != "USDT"
                or not symbol.endswith("-SWAP-USDT")
            ):
                continue
            try:
                canonical = self.canonical_symbol(symbol)
                base = str(row.get("underlying") or symbol.split("-", 1)[0]).upper()
                ticker = stats_by_symbol.get(symbol, {})
                contracts.append(Contract(
                    ticker_id=canonical,
                    symbol=symbol,
                    base_currency=base,
                    target_currency="USDT",
                    product_type="USDT-M",
                    last_price=ticker.get("c"),
                    base_volume=ticker.get("v"),
                    target_volume=ticker.get("qv"),
                    bid=ticker.get("b"),
                    ask=ticker.get("a"),
                    high=ticker.get("h"),
                    low=ticker.get("l"),
                ))
            except (TypeError, ValueError):
                continue
        return contracts

    async def get_orderbook(self, symbol: str, limit: int = 100) -> OrderBook:
        if limit not in {5, 10, 20, 50, 100, 500, 1000}:
            raise ValueError("Toobit order-book limit must be one of 5,10,20,50,100,500,1000")
        payload = await self._get(
            "/quote/v1/depth", {"symbol": self.toobit_symbol(symbol), "limit": limit}
        )
        if not isinstance(payload, dict):
            raise ValueError("unexpected Toobit order-book response")
        return OrderBook(timestamp=payload.get("t"), bids=payload.get("b"), asks=payload.get("a"))

    async def get_candles(
        self, symbol: str, resolution: str, start: int, end: int, countback: int
    ) -> list[Candle]:
        if start <= 0 or end <= start:
            raise ValueError("invalid candle time range")
        if countback < 1 or countback > 1000:
            raise ValueError("Toobit candle limit must be between 1 and 1000")
        payload = await self._get(
            "/quote/v1/klines",
            {
                "symbol": self.toobit_symbol(symbol),
                "interval": self._interval(resolution),
                "startTime": start * 1000,
                "endTime": end * 1000,
                "limit": countback,
            },
        )
        if isinstance(payload, dict):
            payload = payload.get("data")
        if not isinstance(payload, list):
            raise ValueError("unexpected Toobit candle response")
        candles: list[Candle] = []
        for row in payload:
            if not isinstance(row, (list, tuple)) or len(row) < 6:
                raise ValueError("unrecognized Toobit candle row")
            candles.append(Candle(
                timestamp=int(row[0]) // 1000,
                open=row[1],
                high=row[2],
                low=row[3],
                close=row[4],
                volume=row[5],
            ))
        return sorted(candles, key=lambda candle: candle.timestamp)

    async def get_funding_rate(self, symbol: str | None = None) -> list[dict[str, Any]]:
        params = {"symbol": self.toobit_symbol(symbol)} if symbol else None
        return self._rows(await self._get("/api/v1/futures/fundingRate", params))

    async def get_funding_history(
        self,
        symbol: str,
        from_id: int | None = None,
        end_id: int | None = None,
        limit: int = 1000,
    ) -> list[dict[str, Any]]:
        if limit < 1 or limit > 1000:
            raise ValueError("Toobit funding-history limit must be between 1 and 1000")
        if from_id is not None and from_id < 0:
            raise ValueError("from_id cannot be negative")
        if end_id is not None and end_id < 0:
            raise ValueError("end_id cannot be negative")
        params: dict[str, Any] = {"symbol": self.toobit_symbol(symbol), "limit": limit}
        if from_id is not None:
            params["fromId"] = from_id
        if end_id is not None:
            params["endId"] = end_id
        return self._rows(await self._get("/api/v1/futures/historyFundingRate", params))
