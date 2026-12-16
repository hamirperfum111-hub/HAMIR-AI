"""Normalized models for The True Trade public market-data API."""

from pydantic import BaseModel, ConfigDict, Field


class Contract(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    ticker_id: str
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
    funding_rate: float | None = None
    next_funding_rate: float | None = None


class OrderBook(BaseModel):
    model_config = ConfigDict(extra="allow")

    timestamp: int | float | None = None
    bids: list[list[float]] = Field(default_factory=list)
    asks: list[list[float]] = Field(default_factory=list)
