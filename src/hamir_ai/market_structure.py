"""Compact multi-timeframe market-structure summary for manual symbol analysis."""
from __future__ import annotations

from dataclasses import dataclass

from hamir_ai.exchange.models import Candle


@dataclass(frozen=True)
class StructureSnapshot:
    timeframe: str
    price: float
    range_high: float
    range_low: float
    support: tuple[float, ...]
    resistance: tuple[float, ...]
    structure: str


def _confirmed_pivots(bars: list[Candle], side: str, width: int = 2) -> list[float]:
    pivots: list[float] = []
    if len(bars) < width * 2 + 5:
        return pivots
    start = max(width, len(bars) - 120)
    end = len(bars) - width
    for i in range(start, end):
        value = bars[i].high if side == "high" else bars[i].low
        neighbors = bars[i - width:i] + bars[i + 1:i + width + 1]
        if side == "high" and all(value > item.high for item in neighbors):
            pivots.append(value)
        elif side == "low" and all(value < item.low for item in neighbors):
            pivots.append(value)
    return pivots


def _cluster_nearby(levels: list[float], tolerance: float) -> list[float]:
    clusters: list[list[float]] = []
    for value in sorted(levels):
        if not clusters or abs(value - sum(clusters[-1]) / len(clusters[-1])) > tolerance:
            clusters.append([value])
        else:
            clusters[-1].append(value)
    return [sum(group) / len(group) for group in clusters]


def analyze_structure(bars: list[Candle], timeframe: str) -> StructureSnapshot | None:
    """Return recent range, confirmed swing S/R, and a simple HH/HL or LH/LL label."""
    if len(bars) < 30:
        return None
    price = float(bars[-1].close)
    if price <= 0:
        return None
    window = bars[-100:]
    range_high = max(item.high for item in window)
    range_low = min(item.low for item in window)
    tolerance = max((range_high - range_low) * 0.008, price * 0.0005)
    highs = _cluster_nearby(_confirmed_pivots(window, "high"), tolerance)
    lows = _cluster_nearby(_confirmed_pivots(window, "low"), tolerance)
    supports = sorted((value for value in lows if value < price), reverse=True)[:3]
    resistances = sorted(value for value in highs if value > price)[:3]
    recent_highs = _confirmed_pivots(window, "high")[-2:]
    recent_lows = _confirmed_pivots(window, "low")[-2:]
    structure = "RANGE/UNCONFIRMED"
    if len(recent_highs) == 2 and len(recent_lows) == 2:
        if recent_highs[-1] > recent_highs[0] and recent_lows[-1] > recent_lows[0]:
            structure = "HH/HL (bullish)"
        elif recent_highs[-1] < recent_highs[0] and recent_lows[-1] < recent_lows[0]:
            structure = "LH/LL (bearish)"
    return StructureSnapshot(
        timeframe=timeframe,
        price=price,
        range_high=range_high,
        range_low=range_low,
        support=tuple(supports),
        resistance=tuple(resistances),
        structure=structure,
    )


def format_manual_structure(symbol: str, snapshots: list[StructureSnapshot]) -> str:
    lines = [f"🔎 ساختار بازار {symbol} | تحلیل دستی"]
    for item in snapshots:
        support = " / ".join(f"{value:.8g}" for value in item.support) or "سطح تأییدشده‌ای پایین قیمت پیدا نشد"
        resistance = " / ".join(f"{value:.8g}" for value in item.resistance) or "سطح تأییدشده‌ای بالای قیمت پیدا نشد"
        lines.extend((
            f"{item.timeframe}: قیمت {item.price:.8g} | ساختار {item.structure}",
            f"حمایت‌ها: {support}",
            f"مقاومت‌ها: {resistance}",
            f"سقف/کف ۱۰۰ کندل: {item.range_high:.8g} / {item.range_low:.8g}",
        ))
    lines.append("این گزارش نقشه ساختار است؛ جهت و ورود فقط پس از بررسی شکست/بازآزمایی، نقدشوندگی و قیمت اجرایی تعیین می‌شود.")
    return "\n".join(lines)
