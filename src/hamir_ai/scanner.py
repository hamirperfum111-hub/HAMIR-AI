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
