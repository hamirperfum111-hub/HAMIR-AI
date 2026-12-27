"""Validated normalized models for TheTrueTrade market data."""

from __future__ import annotations

import math
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _optional_float(value):
    if value is None or value == "":
        return None
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("numeric value must be finite")
    return result


class Contract(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    ticker_id: str | None = None
    symbol: str | None = None
    base_currency: str | None = None
    target_currency: str | None = None
    last_price: float | None = None
    base_volume: float | None = None
    target_volume: float | None = None
    bid: float | None = None
    ask: float | None = None
    high: float | None = None
    low: float | None = None
    product_type: str | None = None
    open_interest: float | None = None
    open_interest_usd: float | None = None
    index_price: float | None = None
    mark_price: float | None = None
    funding_interval_hours: float | None = None
    next_funding_time: str | None = None
    book_imbalance_5: float | None = None
    microprice_delta_bps: float | None = None
    funding_rate: float | None = None
    next_funding_rate: float | None = None
    maintenance_margin_rate: float | None = None
    max_leverage: int | None = None
    default_leverage: int | None = None
    leverage_tiers: list[dict] = Field(default_factory=list)

    @field_validator(
        "last_price", "base_volume", "target_volume", "bid", "ask", "high",
        "low", "open_interest", "open_interest_usd", "index_price", "mark_price",
        "funding_interval_hours", "funding_rate", "next_funding_rate", "maintenance_margin_rate", mode="before"
    )
    @classmethod
    def parse_numeric(cls, value):
        return _optional_float(value)

    @model_validator(mode="after")
    def require_symbol(self):
        if not (self.ticker_id or self.symbol):
            raise ValueError("contract must include ticker_id or symbol")
        return self

    @property
    def market_symbol(self) -> str:
        return self.symbol or self.ticker_id or ""


class OrderBook(BaseModel):
    model_config = ConfigDict(extra="allow")

    timestamp: int | float | None = None
    bids: list[list[float]] = Field(default_factory=list)
    asks: list[list[float]] = Field(default_factory=list)

    @field_validator("bids", "asks", mode="before")
    @classmethod
    def normalize_levels(cls, value):
        if value is None:
            return []
        if not isinstance(value, list):
            raise ValueError("order book side must be a list")
        normalized = []
        for level in value:
            if isinstance(level, dict):
                price = level.get("price", level.get("p"))
                quantity = level.get("quantity", level.get("size", level.get("amount", level.get("qty", level.get("q")))))
                if price is None or quantity is None:
                    raise ValueError("order book level is missing price or quantity")
                normalized.append([float(price), float(quantity)])
            elif isinstance(level, (list, tuple)) and len(level) >= 2:
                normalized.append([float(level[0]), float(level[1])])
            else:
                raise ValueError("unrecognized order book level")
        return normalized

    @model_validator(mode="after")
    def validate_sides(self):
        for side in (self.bids, self.asks):
            for price, quantity in side:
                if not math.isfinite(price) or not math.isfinite(quantity) or price <= 0 or quantity < 0:
                    raise ValueError("invalid order book price or quantity")
        return self


class Candle(BaseModel):
    """OHLCV candle. timestamp is Unix seconds at candle open."""
    model_config = ConfigDict(extra="forbid")

    timestamp: int
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0

    @field_validator("open", "high", "low", "close", "volume", mode="before")
    @classmethod
    def parse_number(cls, value):
        result = float(value)
        if not math.isfinite(result):
            raise ValueError("candle values must be finite")
        return result

    @model_validator(mode="after")
    def validate_ohlcv(self):
        if self.timestamp <= 0:
            raise ValueError("candle timestamp must be positive")
        if min(self.open, self.high, self.low, self.close) <= 0:
            raise ValueError("OHLC prices must be positive")
        if self.volume < 0:
            raise ValueError("volume cannot be negative")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("high is inconsistent with OHLC")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("low is inconsistent with OHLC")
        return self
