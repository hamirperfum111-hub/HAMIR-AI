"""Transparent cross-sectional quality ranking for the futures universe.

This is a prioritization layer, not a directional alpha model and not a hard
eligibility filter. It never removes a contract: execution safety remains the
responsibility of the existing spread/order-book gates. Missing optional
features receive a neutral score rather than being treated as zero quality.
"""
from __future__ import annotations

from dataclasses import dataclass

from hamir_ai.exchange.models import Candle, Contract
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
            funding_cost_24h=(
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



@dataclass(frozen=True)
class DiscoveryRankedContract:
    """Candidate discovery rank: directional market potential, not a signal."""

    contract: Contract
    score: float
    direction: str
    coverage: float
    components: dict[str, float | None]
    quality_score: float


def _safe_percentile(values: list[float | None], *, higher_is_better: bool) -> list[float | None]:
    observed = [value for value in values if value is not None]
    if not observed:
        return [None] * len(values)
    n = len(observed)
    result: list[float | None] = []
    for value in values:
        if value is None:
            result.append(None)
            continue
        less = sum(item < value for item in observed)
        equal = sum(item == value for item in observed)
        pct = 100.0 * (less + 0.5 * equal) / n
        result.append(pct if higher_is_better else 100.0 - pct)
    return result


def _history_features(
    candles_15m: list[Candle] | None,
    candles_1h: list[Candle] | None,
) -> tuple[float | None, float | None, float | None]:
    """Return 1h directional persistence, 6h return, and 15m impulse/ATR.

    Each feature has one role: path efficiency, medium-horizon direction, and
    near-term impulse. No RSI/MACD/ADX or duplicate moving-average votes.
    """
    trend_persistence = None
    return_6h = None
    impulse_15m = None

    if candles_1h and len(candles_1h) >= 7:
        closes = [float(c.close) for c in candles_1h[-7:]]
        path = sum(abs(b - a) for a, b in zip(closes, closes[1:]))
        net = closes[-1] - closes[0]
        if path > 0:
            trend_persistence = (1.0 if net > 0 else -1.0 if net < 0 else 0.0) * abs(net) / path
        else:
            trend_persistence = 0.0
        if closes[0] > 0:
            return_6h = closes[-1] / closes[0] - 1.0
    elif candles_15m and len(candles_15m) >= 25:
        # Preserve the six-hour cross-sectional feature when the 1h feed is
        # unavailable: 24 fully closed 15m bars cover the same horizon.
        first, last = float(candles_15m[-25].close), float(candles_15m[-1].close)
        if first > 0:
            return_6h = last / first - 1.0

    if candles_15m and len(candles_15m) >= 20:
        recent = candles_15m[-20:]
        true_ranges = []
        for previous, current in zip(recent, recent[1:]):
            true_ranges.append(max(
                current.high - current.low,
                abs(current.high - previous.close),
                abs(current.low - previous.close),
            ))
        atr14 = sum(true_ranges[-14:]) / 14 if len(true_ranges) >= 14 else 0.0
        # One fully closed 15m bar only. The previous [-5] anchor measured
        # four intervals (60 minutes) while the feature was labelled IMP15,
        # duplicating much of the 1h persistence feature.
        reference = candles_15m[-2].close
        if atr14 > 0 and reference > 0:
            impulse_15m = (candles_15m[-1].close - reference) / atr14

    return trend_persistence, return_6h, impulse_15m


def rank_discovery_contracts(
    contracts: list[Contract],
    histories: dict[str, tuple[list[Candle] | None, list[Candle] | None]],
) -> list[DiscoveryRankedContract]:
    """Rank the full eligible universe for deeper analysis, never issue a signal.

    100-point directional scores combine four distinct roles:
    30% clean 1h directional persistence, 25% 6h cross-sectional strength,
    20% 15m impulse relative to ATR, and 25% existing market-quality score.
    Missing history is explicitly neutral and lowers the reported coverage;
    it is never interpreted as a negative market signal or hidden hard veto.
    """
    if not contracts:
        return []
    quality = {item.contract.market_symbol: item for item in rank_contracts(contracts)}
    features = {
        contract.market_symbol: _history_features(
            *(histories.get(contract.market_symbol, (None, None)))
        )
        for contract in contracts
    }
    returns = [features[c.market_symbol][1] for c in contracts]
    impulses = [features[c.market_symbol][2] for c in contracts]
    long_strength = _safe_percentile(returns, higher_is_better=True)
    short_strength = _safe_percentile(returns, higher_is_better=False)
    long_impulse = _safe_percentile(impulses, higher_is_better=True)
    short_impulse = _safe_percentile(impulses, higher_is_better=False)

    weights = {"trend_persistence": 0.30, "relative_strength_6h": 0.25,
               "impulse_15m": 0.20, "market_quality": 0.25}
    ranked: list[DiscoveryRankedContract] = []
    for index, contract in enumerate(contracts):
        trend, return_6h, impulse_15m_value = features[contract.market_symbol]
        trend_long = None if trend is None else (100.0 * max(0.0, trend))
        trend_short = None if trend is None else (100.0 * max(0.0, -trend))
        quality_score = quality[contract.market_symbol].score
        if (
            trend is None or abs(trend) < 1e-12
        ) and (
            return_6h is None or abs(return_6h) < 1e-12
        ) and (
            impulse_15m_value is None or abs(impulse_15m_value) < 1e-12
        ):
            ranked.append(DiscoveryRankedContract(
                contract=contract,
                score=round(50.0 * 0.75 + quality_score * 0.25, 2),
                direction="NEUTRAL",
                coverage=round(
                    0.25
                    + (0.25 if return_6h is not None else 0.0)
                    + (0.20 if impulse_15m_value is not None else 0.0)
                    + (0.30 if trend is not None else 0.0),
                    3,
                ),
                components={
                    "trend_persistence": None,
                    "relative_strength_6h": None,
                    "impulse_15m": None,
                    "market_quality": quality_score,
                },
                quality_score=quality_score,
            ))
            continue
        for side, trend_score, strength_score, impulse_score in (
            ("LONG", trend_long, long_strength[index], long_impulse[index]),
            ("SHORT", trend_short, short_strength[index], short_impulse[index]),
        ):
            parts = {
                "trend_persistence": trend_score,
                "relative_strength_6h": strength_score,
                "impulse_15m": impulse_score,
                "market_quality": quality_score,
            }
            score = sum(
                (50.0 if value is None else value) * weights[name]
                for name, value in parts.items()
            )
            coverage = sum(
                weights[name] for name, value in parts.items() if value is not None
            )
            ranked.append(DiscoveryRankedContract(
                contract=contract,
                score=round(score, 2),
                direction=side,
                coverage=round(coverage, 3),
                components={name: None if value is None else round(value, 2)
                            for name, value in parts.items()},
                quality_score=quality_score,
            ))

    # One row per contract: keep its stronger directional opportunity.
    best_by_symbol: dict[str, DiscoveryRankedContract] = {}
    for item in ranked:
        current = best_by_symbol.get(item.contract.market_symbol)
        if current is None or (item.score, item.coverage, item.direction == "LONG") > (
            current.score, current.coverage, current.direction == "LONG"
        ):
            best_by_symbol[item.contract.market_symbol] = item
    return sorted(
        best_by_symbol.values(),
        key=lambda item: (-item.score, -item.coverage,
                          item.contract.market_symbol),
    )
