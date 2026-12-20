from types import SimpleNamespace

import pytest

from hamir_ai.paper_ledger import PaperLedger


def candle(ts, o, h, l, c):
    return SimpleNamespace(timestamp=ts, open=o, high=h, low=l, close=c)


def ledger(tmp_path):
    return PaperLedger(tmp_path / "paper.sqlite3")


def test_signal_is_deduplicated_and_persisted(tmp_path):
    db = ledger(tmp_path)
    args = dict(symbol="BTCUSDT", side="LONG", setup_type="SWEEP_FVG",
                signal_time=900, entry=100, stop=99, targets=(101.5, 102.5, 103.5))
    assert db.record_signal(**args) is True
    assert db.record_signal(**args) is False
    assert db.report()["open"] == 1


def test_stop_first_on_same_bar_and_gap_is_recorded(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(symbol="BTCUSDT", side="LONG", setup_type="SWEEP_FVG",
                     signal_time=900, entry=100, stop=99, targets=(101, 102, 103))
    changed = db.process_candles("BTCUSDT", [candle(1800, 98.8, 101.2, 98.5, 100)])
    report = db.report()
    assert changed == 1
    assert report["sl"] == 1
    assert report["stop_gaps"] == 1
    assert report["same_bar_collisions"] == 1


def test_tp_and_time_are_separate_and_time_can_be_profitable(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(symbol="ETHUSDT", side="LONG", setup_type="SWEEP_FVG",
                     signal_time=900, entry=100, stop=98, targets=(101, 102, 103))
    db.process_candles("ETHUSDT", [candle(1800,100,101.2,99.8,101.1)])
    assert db.report()["tp"] == 1

    db.record_signal(symbol="SOLUSDT", side="LONG", setup_type="SWEEP_FVG",
                     signal_time=900, entry=100, stop=98, targets=(105, 106, 107))
    bars = [candle(1800,100,100.5,99.5,100.2), candle(2700,100.2,100.7,99.8,100.4),
            candle(3600,100.4,100.8,100.0,100.6), candle(4500,100.6,100.9,100.1,100.8)]
    db.process_candles("SOLUSDT", bars)
    report = db.report()
    assert report["time"] == 1
    assert report["net_positive"] >= 1


def test_candles_are_not_processed_twice(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(symbol="XRPUSDT", side="SHORT", setup_type="SWEEP_FVG",
                     signal_time=900, entry=100, stop=102, targets=(99, 98, 97))
    bars = [candle(1800,100,100.5,99.5,100.2)]
    assert db.process_candles("XRPUSDT", bars) == 0
    assert db.process_candles("XRPUSDT", bars) == 0
    assert db.report()["open"] == 1


def test_invalid_levels_rejected(tmp_path):
    db = ledger(tmp_path)
    with pytest.raises(ValueError):
        db.record_signal(symbol="BTCUSDT", side="LONG", setup_type="X",
                         signal_time=900, entry=100, stop=101, targets=(102,103,104))



def test_gold_paper_trades_are_reported_separately_by_instrument(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(symbol="XAUUSDT", side="LONG", setup_type="GOLD_SWEEP_FVG",
                     signal_time=900, entry=2600, stop=2590, targets=(2615, 2625, 2635))
    db.process_candles("XAUUSDT", [candle(1800, 2600, 2616, 2598, 2612)])
    report = db.report()
    assert report["tp"] == 1
    assert report["by_symbol"]["XAUUSDT"]["tp"] == 1
    assert report["by_symbol"]["XAUUSDT"]["sl"] == 0
    assert report["by_symbol"]["XAUUSDT"]["time"] == 0

def test_30m_signal_does_not_replay_15m_bar_closed_before_entry(tmp_path):
    db = ledger(tmp_path)
    # A 30m signal candle opened at 0 and closed at 1800. The 15m
    # candle at 900 is inside that signal candle and predates the entry.
    db.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="SWEEP_FVG_30M",
        signal_time=1800, entry=100, stop=99, targets=(101, 102, 103),
    )
    changed = db.process_candles("BTCUSDT", [
        candle(900, 100, 100.5, 98.5, 99),  # pre-entry stop touch: must be ignored
        candle(1800, 100, 101.2, 99.5, 101.1),  # first eligible 15m candle: TP
    ])
    report = db.report()
    assert changed == 1
    assert report["open"] == 0
    assert report["tp"] == 1
    assert report["sl"] == 0


def test_export_records_returns_json_safe_open_and_closed_signal_snapshots(tmp_path):
    db = ledger(tmp_path)
    db.record_signal(
        symbol="BTCUSDT", side="LONG", setup_type="SWEEP_FVG",
        signal_time=900, entry=100, stop=99, targets=(101, 102, 103),
    )
    records = db.export_records()
    assert len(records) == 1
    assert records[0]["signal_id"] == "BTCUSDT:LONG:900"
    assert records[0]["status"] == "OPEN"
    assert records[0]["entry"] == 100.0
    assert records[0]["exit_time"] is None
