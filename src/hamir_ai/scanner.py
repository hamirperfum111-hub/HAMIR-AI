"""Conservative market-quality screening; this module does not generate signals."""

from dataclasses import dataclass

from hamir_ai.exchange.models import Contract, OrderBook


@dataclass(frozen=True)
class ScannerConfig:
    min_quote_volume: float = 0.0
    max_spread_pct: float = 0.50
    require_two_sided_book: bool = True


def spread_pct(contract: Contract) -> float | None:
    if contract.bid is None or contract.ask is None:
        return None
    if contract.bid <= 0 or contract.ask <= 0 or contract.ask < contract.bid:
        return None
    mid = (contract.ask + contract.bid) / 2
    if mid <= 0:
        return None
    return ((contract.ask - contract.bid) / mid) * 100


def eligible_contracts(
    contracts: list[Contract], config: ScannerConfig | None = None
) -> list[Contract]:
    cfg = config or ScannerConfig()
    if cfg.min_quote_volume < 0 or cfg.max_spread_pct < 0:
        raise ValueError("scanner thresholds cannot be negative")
    eligible: list[Contract] = []
    for contract in contracts:
        if contract.last_price is None or contract.last_price <= 0:
            continue
        if contract.target_volume is None or contract.target_volume <= 0:
            continue
        if contract.target_volume < cfg.min_quote_volume:
            continue
        spread = spread_pct(contract)
        if cfg.require_two_sided_book and spread is None:
            continue
        if spread is not None and spread > cfg.max_spread_pct:
            continue
        eligible.append(contract)
    return sorted(eligible, key=lambda item: item.target_volume or 0, reverse=True)



def orderbook_is_fresh(
    book: OrderBook, *, now: float, max_age_seconds: float = 15.0
) -> bool:
    """Require a timestamped, non-future order book within the allowed age."""
    if max_age_seconds < 0 or book.timestamp is None:
        return False
    timestamp = float(book.timestamp)
    timestamp_seconds = timestamp / 1000 if timestamp > 10_000_000_000 else timestamp
    age = now - timestamp_seconds
    return 0 <= age <= max_age_seconds


def best_executable_quotes(book: OrderBook) -> tuple[float | None, float | None]:
    """Return best bid/ask only from positive-size levels; reject locked/crossed books."""
    bids = [(price, quantity) for price, quantity in book.bids if quantity > 0]
    asks = [(price, quantity) for price, quantity in book.asks if quantity > 0]
    if not bids or not asks:
        return None, None
    best_bid = max(bids, key=lambda level: level[0])[0]
    best_ask = min(asks, key=lambda level: level[0])[0]
    if best_ask <= best_bid:
        return None, None
    return best_bid, best_ask



@dataclass(frozen=True)
class OrderBookPressure:
    """Shadow-only top-of-book pressure metrics; never a signal by themselves."""

    imbalance_5: float | None
    microprice_delta_bps: float | None
    bid_notional_5: float | None
    ask_notional_5: float | None


def orderbook_pressure(
    book: OrderBook,
    depth: int = 5,
    *,
    now: float | None = None,
    max_age_seconds: float | None = None,
) -> OrderBookPressure:
    """Compute depth-notional imbalance and microprice from one venue's live book.

    Positive imbalance means more displayed bid notional than ask notional in
    the first N levels. Positive microprice delta means queue-weighted microprice
    sits above the midpoint. These are diagnostic features only: displayed
    liquidity can cancel, replenish, or spoof and is not executable depth.
    """
    if depth < 1:
        raise ValueError("depth must be positive")
    if max_age_seconds is not None and max_age_seconds < 0:
        raise ValueError("maximum order-book age cannot be negative")
    if now is not None and max_age_seconds is not None:
        if not orderbook_is_fresh(book, now=now, max_age_seconds=max_age_seconds):
            return OrderBookPressure(None, None, None, None)

    bids = sorted(
        ((float(p), float(q)) for p, q in book.bids if p > 0 and q > 0),
        key=lambda level: level[0],
        reverse=True,
    )[:depth]
    asks = sorted(
        ((float(p), float(q)) for p, q in book.asks if p > 0 and q > 0),
        key=lambda level: level[0],
    )[:depth]

    if not bids or not asks or asks[0][0] <= bids[0][0]:
        return OrderBookPressure(None, None, None, None)

    bid_notional = sum(price * quantity for price, quantity in bids)
    ask_notional = sum(price * quantity for price, quantity in asks)
    total = bid_notional + ask_notional
    imbalance = (bid_notional - ask_notional) / total if total > 0 else None

    best_bid, bid_size = bids[0]
    best_ask, ask_size = asks[0]
    queue_total = bid_size + ask_size
    midpoint = (best_bid + best_ask) / 2
    microprice = (
        (best_ask * bid_size + best_bid * ask_size) / queue_total
        if queue_total > 0 else None
    )
    microprice_delta = (
        (microprice - midpoint) / midpoint * 10000
        if microprice is not None and midpoint > 0 else None
    )
    return OrderBookPressure(
        imbalance_5=imbalance,
        microprice_delta_bps=microprice_delta,
        bid_notional_5=bid_notional,
        ask_notional_5=ask_notional,
    )
