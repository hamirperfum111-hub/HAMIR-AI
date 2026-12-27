"""TheTrueTrade REST client: documented market-data routes only.

No order-placement methods are implemented. Auth is optional for deployments
where the exchange requires the documented api-keys.readonly scope.
"""

from __future__ import annotations

import hashlib
import hmac
import time
import asyncio
from typing import Any
from urllib.parse import quote, urlencode

import httpx

from hamir_ai.exchange.models import Candle, Contract, OrderBook


class TheTrueTradeClient:
    def __init__(
        self,
        base_url: str = "https://apiv2.thetruetrade.io",
        timeout: float = 15.0,
        api_key: str | None = None,
        api_secret: str | None = None,
        http_client: httpx.AsyncClient | None = None,
        max_retries: int = 5,
        request_interval: float = 0.10,
    ) -> None:
        if max_retries < 1:
            raise ValueError("max_retries must be at least one")
        if request_interval < 0:
            raise ValueError("request_interval cannot be negative")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.request_interval = request_interval
        self.api_key = api_key
        self.api_secret = api_secret
        self._http_client = http_client
        self._request_lock = asyncio.Lock()
        self._last_request_at = 0.0
        if bool(api_key) != bool(api_secret):
            raise ValueError("API key and secret must be configured together")

    def _headers(self, method: str, uri: str) -> dict[str, str]:
        if not self.api_key:
            return {}
        timestamp = str(int(time.time() * 1000))
        payload = f"{timestamp}{method.upper()}{uri}"
        signature = hmac.new(
            self.api_secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        return {
            "X-API-Key": self.api_key,
            "X-Timestamp": timestamp,
            "X-Signature": signature,
        }

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        query = urlencode([(k, v) for k, v in (params or {}).items() if v is not None])
        uri = f"{path}?{query}" if query else path
        for attempt in range(self.max_retries):
            headers = self._headers("GET", uri)
            # Serialize request starts to respect the exchange rate limit, but
            # never hold the lock while waiting for network I/O.
            async with self._request_lock:
                delay = self.request_interval - (time.monotonic() - self._last_request_at)
                if delay > 0:
                    await asyncio.sleep(delay)
                self._last_request_at = time.monotonic()
            try:
                if self._http_client is not None:
                    response = await self._http_client.get(
                        f"{self.base_url}{uri}", headers=headers, timeout=self.timeout
                    )
                else:
                    async with httpx.AsyncClient(timeout=self.timeout) as client:
                        response = await client.get(f"{self.base_url}{uri}", headers=headers)
            except httpx.TransportError:
                if attempt == self.max_retries - 1:
                    raise
                await asyncio.sleep(min(2 ** attempt, 12))
                continue
            if response.status_code == 429 or response.status_code in (500, 502, 503, 504):
                if attempt == self.max_retries - 1:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After")
                try:
                    wait = float(retry_after) if retry_after else min(2 ** attempt, 12)
                except ValueError:
                    wait = min(2 ** attempt, 12)
                await asyncio.sleep(max(0.5, min(wait, 30)))
                continue
            response.raise_for_status()
            return response.json()
        raise RuntimeError("Exchange request retry loop exhausted")

    @staticmethod
    def _rows(payload: Any) -> list[dict[str, Any]]:
        if isinstance(payload, list):
            return payload
        if not isinstance(payload, dict):
            raise ValueError("Unexpected list response from exchange")
        for key in ("items", "data", "markets", "contracts", "result"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
            if isinstance(value, dict):
                for nested in ("items", "data", "markets", "contracts"):
                    if isinstance(value.get(nested), list):
                        return value[nested]
        raise ValueError("Exchange response does not contain a recognized item list")

    @staticmethod
    def _normalize_market_row(row: dict[str, Any]) -> dict[str, Any]:
        aliases = {
            "ticker_id": ("ticker_id", "tickerId", "symbol", "market"),
            "last_price": ("last_price", "lastPrice", "price", "last"),
            "base_volume": ("base_volume", "baseVolume", "volume", "volume24hBase"),
            "target_volume": ("target_volume", "targetVolume", "quoteVolume", "quoteVolume24h", "turnover", "turnover24hQuote", "volume24hQuote"),
            "bid": ("bid", "bidPrice", "bestBid"),
            "ask": ("ask", "askPrice", "bestAsk"),
            "open_interest": ("open_interest", "openInterest"),
            "open_interest_usd": ("open_interest_usd", "openInterestUsd", "openInterestUSD", "openValue"),
            "funding_rate": ("funding_rate", "fundingRate"),
            "maintenance_margin_rate": ("maintenance_margin_rate", "maintenanceMarginRate"),
            "max_leverage": ("max_leverage", "maxLeverage"),
            "default_leverage": ("default_leverage", "defaultLeverage"),
            "leverage_tiers": ("leverage_tiers", "leverageTiers"),
            "index_price": ("index_price", "indexPrice"),
            "mark_price": ("mark_price", "markPrice"),
            "funding_interval_hours": ("funding_interval_hours", "fundingIntervalHours"),
            "next_funding_time": ("next_funding_time", "nextFundingTime"),
            "base_currency": ("base_currency", "baseCurrency"),
            "target_currency": ("target_currency", "quoteCurrency", "targetCurrency"),
            "product_type": ("product_type", "productType", "type"),
        }
        normalized = dict(row)
        for target, candidates in aliases.items():
            for candidate in candidates:
                if candidate in row and row[candidate] is not None:
                    normalized[target] = row[candidate]
                    break
        return normalized

    async def get_contracts(self) -> list[Contract]:
        # Join the documented market catalogue with 24h ticker statistics.
        try:
            market_rows = self._rows(await self._get("/futures/markets"))
            stats_rows = self._rows(await self._get("/futures/markets/stats"))
            stats_by_symbol = {}
            for row in stats_rows:
                normalized = self._normalize_market_row(row)
                symbol = normalized.get("ticker_id")
                if symbol:
                    stats_by_symbol[str(symbol)] = normalized
            contracts = []
            for row in market_rows:
                market = self._normalize_market_row(row)
                symbol = market.get("ticker_id")
                stats = stats_by_symbol.get(str(symbol), {}) if symbol else {}
                contracts.append(Contract.model_validate({**market, **stats}))
            return contracts
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (404, 405):
                raise
            legacy_rows = self._rows(await self._get("/futures/coingecko/contracts"))
            return [
                Contract.model_validate(self._normalize_market_row(row))
                for row in legacy_rows
            ]

    async def get_market_stats(self) -> list[dict[str, Any]]:
        return self._rows(await self._get("/futures/markets/stats"))

    async def get_orderbook(self, symbol: str) -> OrderBook:
        # Prefer the documented public CoinMarketCap-compatible order-book
        # route: unlike the legacy market route, it supplies an exchange-side
        # millisecond timestamp required by the 15-second freshness guard.
        ticker_id = f"{symbol}-PERP"
        path = f"/futures/coinmarketcap/orderbook/{quote(ticker_id, safe='')}"
        try:
            payload = await self._get(path)
        except httpx.HTTPStatusError as exc:
            # Keep compatibility with contracts not exposed on the public
            # ticker_id route. The legacy response may lack a source timestamp;
            # downstream freshness checks must then fail closed.
            if exc.response.status_code != 404:
                raise
            payload = await self._get("/futures/markets/orderbook", {"symbol": symbol})
        if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
            payload = payload["data"]
        return OrderBook.model_validate(payload)

    async def get_recent_trades(self, symbol: str) -> list[dict[str, Any]]:
        return self._rows(await self._get("/futures/markets/trades", {"symbol": symbol}))

    async def get_funding_history(
        self, symbol: str, page: int = 1, start: str | None = None, end: str | None = None
    ) -> list[dict[str, Any]]:
        if page < 1:
            raise ValueError("page must be >= 1")
        params = {"symbol": symbol, "page": page, "start": start, "end": end}
        return self._rows(await self._get("/futures/markets/funding-history", params))

    async def get_candles(
        self, symbol: str, resolution: str, start: int, end: int, countback: int
    ) -> list[Candle]:
        if not symbol.strip():
            raise ValueError("symbol is required")
        if not resolution.strip():
            raise ValueError("resolution is required")
        if start <= 0 or end <= start:
            raise ValueError("invalid candle time range")
        if countback < 2:
            raise ValueError("countback must be at least 2")
        payload = await self._get(
            "/futures/udf/history",
            {"symbol": symbol, "resolution": resolution, "from": start, "to": end, "countback": countback},
        )
        return self._parse_candles(payload)

    @staticmethod
    def closed_candles(candles: list[Candle], resolution: str, now: int | None = None) -> list[Candle]:
        """Return only fully closed candles for supported minute resolutions."""
        minutes = int(resolution)
        if minutes not in (1, 3, 5, 10, 15, 30, 60, 120, 240, 360, 720, 1440):
            raise ValueError(f"unsupported candle resolution: {resolution}")
        current = int(time.time()) if now is None else now
        interval = minutes * 60
        return [
            candle for candle in candles
            if candle.timestamp + interval <= current
        ]

    @staticmethod
    def validate_candle_series(
        candles: list[Candle], resolution: str, minimum: int = 2
    ) -> None:
        """Fail closed on insufficient, misaligned, or gapped closed-candle data."""
        interval = int(resolution) * 60
        if len(candles) < minimum:
            raise ValueError(f"need at least {minimum} candles; received {len(candles)}")
        timestamps = [c.timestamp for c in candles]
        if timestamps != sorted(timestamps) or len(timestamps) != len(set(timestamps)):
            raise ValueError("candle timestamps must be strictly increasing")
        if any(timestamp % interval != 0 for timestamp in timestamps):
            raise ValueError("candle timestamps are not aligned to the requested interval")
        if any((right - left) != interval for left, right in zip(timestamps, timestamps[1:])):
            raise ValueError("candle history contains missing intervals")

    @staticmethod
    def _parse_candles(payload: Any) -> list[Candle]:
        if not isinstance(payload, dict):
            raise ValueError("Unexpected candle response")
        status = payload.get("s")
        if status and status != "ok":
            if status == "no_data":
                return []
            raise ValueError(f"Exchange candle status: {status}")
        # TradingView UDF columnar format.
        if all(isinstance(payload.get(k), list) for k in ("t", "o", "h", "l", "c")):
            columns = [payload[k] for k in ("t", "o", "h", "l", "c")]
            if len({len(c) for c in columns}) != 1:
                raise ValueError("Candle columns have inconsistent lengths")
            volumes = payload.get("v", [0] * len(payload["t"]))
            if not isinstance(volumes, list) or len(volumes) != len(payload["t"]):
                raise ValueError("Candle volume column has inconsistent length")
            rows = [
                {"timestamp": t, "open": o, "high": h, "low": l, "close": c, "volume": v}
                for t, o, h, l, c, v in zip(*columns, volumes)
            ]
        else:
            rows = payload.get("items", payload.get("data", payload.get("candles")))
            if not isinstance(rows, list):
                raise ValueError("Unrecognized candle response format")
            rows = [
                {
                    "timestamp": row.get("timestamp", row.get("time", row.get("t"))),
                    "open": row.get("open", row.get("o")),
                    "high": row.get("high", row.get("h")),
                    "low": row.get("low", row.get("l")),
                    "close": row.get("close", row.get("c")),
                    "volume": row.get("volume", row.get("v", 0)),
                }
                for row in rows
            ]
        candles = [Candle.model_validate(row) for row in rows]
        candles.sort(key=lambda candle: candle.timestamp)
        unique: dict[int, Candle] = {}
        for candle in candles:
            unique[candle.timestamp] = candle
        return list(unique.values())
