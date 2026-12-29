from hamir_ai.exchange.models import Candle
from hamir_ai.market_structure import analyze_structure, format_manual_structure


def make_wave(count=45):
    levels = [100.0, 102.0, 100.0, 98.0, 100.0] * (count // 5)
    return [
        Candle(
            timestamp=1_700_000_000 + i * 900,
            open=level,
            high=level + 0.2,
            low=level - 0.2,
            close=level,
            volume=100,
        )
        for i, level in enumerate(levels)
    ]


def test_manual_structure_finds_confirmed_support_resistance_and_range():
    snapshot = analyze_structure(make_wave(), "15m")
    assert snapshot is not None
    assert snapshot.timeframe == "15m"
    assert snapshot.support
    assert snapshot.resistance
    assert snapshot.range_high > snapshot.price
    assert snapshot.range_low < snapshot.price


def test_manual_structure_report_labels_timeframe_and_levels():
    snapshot = analyze_structure(make_wave(), "15m")
    report = format_manual_structure("BTCUSDT", [snapshot])
    assert "BTCUSDT" in report
    assert "حمایت‌ها" in report
    assert "مقاومت‌ها" in report
    assert "سقف/کف" in report


def test_manual_structure_returns_none_for_insufficient_history():
    assert analyze_structure(make_wave(20), "15m") is None
