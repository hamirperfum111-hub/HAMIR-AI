"""Initial contract discovery and basic market-quality checks."""

from dataclasses import dataclass

from hamir_ai.exchange.models import Contract


@dataclass(frozen=True)
class ScannerConfig:
    min_quote_volume: float = 0.0
    max_spread_pct: float = 0.50


def spread_pct(contract: Contract) -> float | None:
    if not contract.bid or not contract.ask or contract.bid <= 0:
        return None
    mid = (contract.bid + contract.ask) / 2
    return ((contract.ask - contract.bid) / mid) * 100


def eligible_contracts(
    contracts: list[Contract],
    config: ScannerConfig | None = None,
) -> list[Contract]:
    """Return contracts passing basic liquidity/spread checks.

    A zero volume threshold is intentionally conservative until the exchange's
    volume units and symbol coverage are validated against live responses.
    """
    cfg = config or ScannerConfig()
    eligible: list[Contract] = []

    for contract in contracts:
        if contract.last_price is None or contract.last_price <= 0:
            continue
        if (
            contract.target_volume is not None
            and contract.target_volume < cfg.min_quote_volume
        ):
            continue
        spread = spread_pct(contract)
        if spread is not None and spread > cfg.max_spread_pct:
            continue
        eligible.append(contract)

    return sorted(
        eligible,
        key=lambda item: item.target_volume or item.base_volume or 0,
        reverse=True,
    )
