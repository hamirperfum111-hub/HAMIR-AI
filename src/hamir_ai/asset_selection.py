"""Transparent cross-sectional quality ranking for the futures universe.

This is a prioritization layer, not a directional alpha model and not a hard
eligibility filter. It never removes a contract: execution safety remains the
responsibility of the existing spread/order-book gates. Missing optional
features receive a neutral score rather than being treated as zero quality.
"""
from __future__ import annotations

from dataclasses import dataclass

from hamir_ai.exchange.models import Contract
from hamir_ai.scanner import spread_pct


@dataclass(frozen=True)
class RankedContract:
    contract: Contract
    score: float
    components: dict[str, float]
    basis_pct: float | None
    basis_rank_score: float | None
    funding_rate: float | None
    funding_cost_24h: float | None
    spread_pct: float | None


_WEIGHTS = {
    "liquidity": 0.35,
    "spread": 0.30,
    "open_interest": 0.20,
    "funding_cost": 0.15,
}


def _percentile(values: list[float | None], *, higher_is_better: bool) -> list[float]:
    """Cross-sectional mid-rank percentile; unavailable observations stay neutral."""
    observed = [value for value in values if value is not None]
    if not observed:
        return [50.0] * len(values)
    result: list[float] = []
    n = len(observed)
    for value in values:
        if value is None:
            result.append(50.0)
            continue
        less = sum(item < value for item in observed)
        equal = sum(item == value for item in observed)
        pct = 100.0 * (less + 0.5 * equal) / n
        result.append(pct if higher_is_better else 100.0 - pct)
    return result


def rank_contracts(contracts: list[Contract]) -> list[RankedContract]:
    """Rank contracts by observable market quality without suppressing candidates.

    Components are deliberately non-overlapping:
    - liquidity: 24h quote turnover;
    - spread: executable top-of-book spread;
    - open_interest: USD open interest, when supplied by the venue;
    - funding_cost: lower absolute funding burden normalized to 24h using the contract interval;
    - basis: separate signed alpha feature; excluded from quality score.

    Signed basis is exposed as a separate cross-sectional rank, not a quality
    score component. Neither basis nor funding is a standalone LONG/SHORT vote;
    their predictive direction must be tested on the same exchange and horizon.
    """
    if not contracts:
        return []

    liquidity_raw = [
        None if c.target_volume is None or c.target_volume <= 0 else float(c.target_volume)
        for c in contracts
    ]
    spread_raw = [spread_pct(c) for c in contracts]
    oi_raw = [
        None if c.open_interest_usd is None or c.open_interest_usd <= 0
        else float(c.open_interest_usd)
        for c in contracts
    ]
    # Normalize funding by each contract's actual settlement interval.
    # Unknown intervals stay neutral; assuming a universal 8h schedule can
    # materially mis-rank contracts and must not be used as a hidden gate.
    funding_24h_raw = [
        None
        if c.funding_rate is None or c.funding_interval_hours is None
        or c.funding_interval_hours <= 0
        else abs(float(c.funding_rate)) * 24.0 / float(c.funding_interval_hours)
        for c in contracts
    ]
    funding_raw = funding_24h_raw
    basis_raw = [
        None
        if c.index_price is None or c.index_price <= 0
        or (c.mark_price is None and c.last_price is None)
        else (
            float(c.mark_price if c.mark_price is not None else c.last_price)
            - float(c.index_price)
        ) / float(c.index_price) * 100
        for c in contracts
    ]

    columns = {
        "liquidity": _percentile(liquidity_raw, higher_is_better=True),
        "spread": _percentile(spread_raw, higher_is_better=False),
        "open_interest": _percentile(oi_raw, higher_is_better=True),
        "funding_cost": _percentile(funding_raw, higher_is_better=False),
    }
    # Basis is an alpha characteristic, not an execution-quality cost. Keep it
    # as a separate cross-sectional research rank and never blend it into the
    # market-quality score.
    basis_rank_scores = _percentile(basis_raw, higher_is_better=False)

    ranked: list[RankedContract] = []
    for index, contract in enumerate(contracts):
        components = {name: values[index] for name, values in columns.items()}
        score = sum(components[name] * weight for name, weight in _WEIGHTS.items())
        basis_reference = (
            contract.mark_price if contract.mark_price is not None
            else contract.last_price
        )
        basis = None if basis_raw[index] is None else (
            (float(basis_reference) - float(contract.index_price))
            / float(contract.index_price) * 100
        )
        ranked.append(RankedContract(
            contract=contract,
            score=round(score, 2),
            components={name: round(value, 2) for name, value in components.items()},
            basis_pct=None if basis is None else round(basis, 5),
            basis_rank_score=None if basis is None else round(basis_rank_scores[index], 2),
            funding_rate=contract.funding_rate,
            funding_cost_24h_pct=(
                None if funding_24h_raw[index] is None
                else round(funding_24h_raw[index], 10)
            ),
            spread_pct=spread_raw[index],
        ))

    # Stable deterministic tie-breaks: score, quote turnover, then symbol.
    ranked.sort(
        key=lambda item: (
            -item.score,
            -(item.contract.target_volume or 0.0),
            item.contract.market_symbol,
        )
    )
    return ranked
