from hamir_ai.exchange.models import Candle
from hamir_ai.trade_advisory import build_trade_advice


def bars(rows):
    return [
        Candle(timestamp=1_800_000_000 + i * 900, open=o, high=h, low=l, close=c, volume=100)
        for i, (o, h, l, c) in enumerate(rows)
    ]


def test_advisory_warns_when_executable_price_breaches_stop():
    trade = {
        "symbol": "BTCUSDT", "side": "LONG", "entry": 100,
        "stop": 98, "tp1": 103, "tp2": 106, "tp3": 110,
    }
    advice = build_trade_advice(trade, 97.9, bars([(100, 101, 99, 100)] * 7))
    assert advice is not None
    assert advice.code == "STOP_BREACHED"
    assert advice.severity == "critical"


def test_advisory_marks_tp1_continuation_only_with_aligned_momentum():
    trade = {
        "symbol": "SOLUSDT", "side": "LONG", "entry": 100,
        "stop": 98, "tp1": 103, "tp2": 106, "tp3": 110,
        "target_stage": 0,
    }
    rising = bars([
        (100, 101, 99.8, 100.5), (100.5, 101.5, 100.2, 101.2),
        (101.2, 102, 101, 101.8), (101.8, 102.2, 101.5, 102.0),
        (102.0, 102.5, 101.8, 102.4), (102.4, 102.8, 102.1, 102.6),
        (102.6, 102.9, 102.3, 102.7),
    ])
    advice = build_trade_advice(trade, 102.7, rising)
    assert advice is not None
    assert advice.code == "TP1_NEAR_CONTINUATION"
    assert "TP2" in advice.text


def test_advisory_identifies_short_structure_invalidation():
    trade = {
        "symbol": "XAUUSDT", "side": "SHORT", "entry": 2000,
        "stop": 2010, "tp1": 1990, "tp2": 1980, "tp3": 1970,
    }
    falling_then_break = bars([
        (1999, 1999.5, 1998, 1998.5), (1998.5, 1999, 1995, 1996),
        (1996, 1997, 1993, 1994), (1994, 1995, 1991, 1992),
        (1992, 1993, 1989, 1990), (1990, 1991, 1987, 1988),
        (1988, 2001, 1986, 2000),
    ])
    advice = build_trade_advice(trade, 1998, falling_then_break)
    assert advice is not None
    assert advice.code == "STRUCTURE_INVALIDATED"
    assert "XAUUSDT" in advice.text


def test_advisory_is_quiet_when_no_material_change_exists():
    trade = {
        "symbol": "BTCUSDT", "side": "LONG", "entry": 100,
        "stop": 90, "tp1": 110, "tp2": 120, "tp3": 130,
    }
    flat = bars([(100, 101, 99, 100)] * 7)
    assert build_trade_advice(trade, 100.5, flat) is None


def test_advisory_detects_live_tp_touch_before_next_candle_closes():
    trade = {
        "symbol": "BTCUSDT", "side": "LONG", "entry": 100,
        "stop": 98, "tp1": 103, "tp2": 106, "tp3": 110,
        "target_stage": 0,
    }
    flat = bars([(100, 101, 99, 100)] * 7)
    advice = build_trade_advice(trade, 103.2, flat)
    assert advice is not None
    assert advice.code == "TP1_TOUCHED_LIVE"
    assert "پایش ۱۰ دقیقه‌ای" in advice.text


def test_advisory_reports_highest_live_target_reached_without_duplicate_tp1():
    trade = {
        "symbol": "ETHUSDT", "side": "SHORT", "entry": 100,
        "stop": 102, "tp1": 98, "tp2": 96, "tp3": 94,
        "target_stage": 1,
    }
    flat = bars([(100, 101, 99, 100)] * 7)
    advice = build_trade_advice(trade, 95.5, flat)
    assert advice is not None
    assert advice.code == "TP2_TOUCHED_LIVE"


def test_advisory_suggests_exact_next_liquidity_target_after_tp1():
    trade = {
        "symbol": "BTCUSDT", "side": "LONG", "entry": 100,
        "stop": 98, "tp1": 102, "tp2": 104, "tp3": 106,
        "target_stage": 1,
    }
    structure = bars([
        (100, 101, 99.8, 100.5), (100.5, 102, 100, 101.5),
        (101.5, 103, 101, 102.5), (102.5, 108, 102, 105),
        (105, 106, 104, 105.5), (105.5, 106.5, 105, 106),
        (106, 106.8, 105.8, 106.4), (106.4, 107, 106.2, 106.8),
        (106.8, 107.2, 106.5, 107.0),
    ])
    advice = build_trade_advice(trade, 103.8, structure)
    assert advice is not None
    assert advice.code == "TP2_SCENARIO_STRENGTHENED"
    assert "108" in advice.text
    assert "100" in advice.text


def test_advisory_does_not_extend_tp3_without_a_confirmed_next_swing():
    trade = {
        "symbol": "BTCUSDT", "side": "LONG", "entry": 100,
        "stop": 98, "tp1": 102, "tp2": 104, "tp3": 106,
        "target_stage": 2,
    }
    flat_rise = bars([
        (100, 101, 99.8, 100.5), (100.5, 102, 100, 101.5),
        (101.5, 103, 101, 102.5), (102.5, 103, 102, 102.8),
        (102.8, 103.2, 102.5, 103.0), (103, 103.5, 102.8, 103.3),
        (103.3, 103.7, 103.0, 103.5), (103.5, 104, 103.2, 103.8),
        (103.8, 104.2, 103.5, 104.0),
    ])
    advice = build_trade_advice(trade, 106.9, flat_rise)
    assert advice is not None
    assert advice.code == "TP3_TOUCHED_LIVE"
    assert "تمدید TP3" not in advice.text
